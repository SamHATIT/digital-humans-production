"""B3 b, c, d (23/12/2026) — état du projet après un BUILD, santé du worker occupé, journal long."""
import asyncio
import logging

import pytest
import redis as redis_lib

from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project, ProjectStatus
from app.utils.journal_long import TAILLE_PARTIE, decouper, journaliser
from app.workers import battement, tasks
from app.workers.arq_config import ARQ_QUEUE_NAME, REDIS_SETTINGS
from tests.test_d2_relance_build_apres_echec import _make_context
from tests.test_vague2_b_ops02_worker_health import CLE_BATTEMENT, URL, http, redis_test  # noqa: F401


# ── b. État du projet ───────────────────────────────────────────────────────

def _build(db_session, monkeypatch, resultat, autorise=True, depart="build_queued"):
    ctx = _make_context(db_session, ProjectStatus.BUILD_IN_PROGRESS, ExecutionStatus.RUNNING)
    ids = (ctx[0].id, ctx[1].id)
    ctx[1].execution_state = depart
    db_session.commit()

    class Faux:
        def __init__(self, *a): pass
        async def initialize(self): pass
        async def close(self): pass
        async def execute_build(self, t):
            if isinstance(resultat, Exception):
                raise resultat
            return resultat

    def droit(*a):
        if not autorise:
            raise PermissionError("palier Free")
    monkeypatch.setattr("app.services.phased_build_executor.PhasedBuildExecutor", Faux)
    monkeypatch.setattr("app.utils.build_guard.ensure_build_write_allowed_for_execution", droit)
    monkeypatch.setattr(tasks, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    try:
        asyncio.run(tasks.execute_build_task({}, *ids))
    except RuntimeError:
        pass
    db_session.expire_all()
    return db_session.get(Project, ids[0]).status, db_session.get(Execution, ids[1]).status


def test_build_reussi_projet_construit(db_session, monkeypatch):
    projet, _ = _build(db_session, monkeypatch, {"success": True})
    assert projet == ProjectStatus.BUILD_COMPLETED


@pytest.mark.parametrize("resultat", [{"success": False, "error": "x"}, RuntimeError("panne")])
def test_build_en_echec_projet_non_construit_et_execution_close(db_session, monkeypatch, resultat):
    """Contrôle négatif : jamais « construit » ; l'exécution close permet la relance (D2)."""
    projet, execution = _build(db_session, monkeypatch, resultat)
    assert projet == ProjectStatus.BUILD_IN_PROGRESS and execution == ExecutionStatus.FAILED


@pytest.mark.parametrize("depart", ["build_queued", "failed", "cancelled", "sds_complete"])
@pytest.mark.parametrize("succes", [True, False])
def test_l_execution_est_close_quel_que_soit_l_etat_de_depart(db_session, monkeypatch, depart, succes):
    """Relance d'un BUILD annulé (admise par D2) : l'exécution restait RUNNING après la fin du job."""
    _, execution = _build(db_session, monkeypatch, {"success": succes}, depart=depart)
    assert execution == (ExecutionStatus.COMPLETED if succes else ExecutionStatus.FAILED)


def test_un_projet_archive_pendant_le_build_le_reste(db_session, monkeypatch):
    marquer = tasks._marquer_projet_construit

    def archive_puis_marque(db, projet, execution):
        db.get(Project, projet).status = ProjectStatus.ARCHIVED
        db.commit()
        marquer(db, projet, execution)
    monkeypatch.setattr(tasks, "_marquer_projet_construit", archive_puis_marque)
    assert _build(db_session, monkeypatch, {"success": True})[0] == ProjectStatus.ARCHIVED


def test_le_motif_de_l_echec_est_au_journal(db_session, monkeypatch):
    _build(db_session, monkeypatch, {"success": False, "phase_results": {1: {"success": True}, 2: {"success": False}}})
    journal = db_session.query(Execution).one().logs
    assert "phase 2" in journal and "phase 1" not in journal


def test_build_refuse_ne_reste_pas_en_cours(db_session, monkeypatch):
    projet, execution = _build(db_session, monkeypatch, {"success": True}, autorise=False)
    assert projet == ProjectStatus.BUILD_IN_PROGRESS and execution == ExecutionStatus.FAILED


# ── c. Santé ────────────────────────────────────────────────────────────────

@pytest.fixture
def battre():
    faits = []

    def _battre(job, file=None):
        b = battement.Battement(job)
        if file:
            b._file = lambda: file
        faits.append(b.demarrer())
        return b
    yield _battre
    for b in faits:
        b.arreter()


def test_worker_occupe_est_vivant(redis_test, http, battre):  # noqa: F811
    battre("exec9-b3")
    r = http.get(URL)
    assert r.status_code == 200, r.json()
    assert r.json()["worker"] == "busy" and r.json()["jobs"] == ["exec9-b3"]


def test_job_fini_ou_d_une_autre_file_ne_prouve_rien(redis_test, http, battre):  # noqa: F811
    battre("exec9-b3-fini").arreter()
    battre("exec9-b3-ailleurs", file="autre-file")
    assert http.get(URL).status_code == 503


def test_battement_arq_present_reponse_inchangee(redis_test, http, battre):  # noqa: F811
    battre("exec9-b3")
    redis_test.psetex(CLE_BATTEMENT, 31_000, "Oct-24 12:00:00 j_complete=3 queued=0")
    assert http.get(URL).json()["worker"] == "up"


def test_reprise_sur_la_file_d_un_worker_occupe(battre):
    from types import SimpleNamespace

    from arq import create_pool

    from app.workers.enqueue import file_de_reprise

    async def lire():
        pool = await create_pool(REDIS_SETTINGS)
        try:
            return await file_de_reprise(pool, SimpleNamespace(id=1, arq_queue_name="file-b3"))
        finally:
            await pool.aclose()
    assert asyncio.run(lire()) == ARQ_QUEUE_NAME
    battre("exec9-b3-reprise", file="file-b3")
    assert asyncio.run(lire()) == "file-b3"


# ── d. Journal ──────────────────────────────────────────────────────────────

def test_texte_long_complet_en_parties_numerotees(caplog):
    texte = "é€😀a" * 30_000
    with caplog.at_level(logging.INFO):
        journaliser(logging.getLogger("b3"), logging.INFO, "résultat", texte)
    lignes = [r.getMessage() for r in caplog.records if r.name == "b3"]
    assert len(lignes) == 8 and all(len(l.encode()) < 48 * 1024 for l in lignes)
    assert "".join(l.split(" : ", 1)[1] for l in lignes) == texte
    assert lignes[0].startswith("résultat [1/8] : ") and lignes[-1].startswith("résultat [8/8] : ")


def test_aucun_caractere_coupe_quelle_que_soit_la_coupe():
    texte = "é€😀a" * 5
    for taille in range(4, 14):
        parties = decouper(texte, taille)
        assert "".join(parties) == texte and all(len(p.encode()) <= taille for p in parties)


def test_texte_court_une_seule_ligne_sans_numero(caplog):
    with caplog.at_level(logging.INFO):
        journaliser(logging.getLogger("b3"), logging.INFO, "résultat", "court")
    assert [r.getMessage() for r in caplog.records if r.name == "b3"] == ["résultat : court"]
    assert decouper("") == [""] and len(decouper("a" * TAILLE_PARTIE)) == 1


def test_le_resultat_du_build_passe_par_le_journal_long(db_session, monkeypatch, caplog):
    with caplog.at_level(logging.INFO):
        _build(db_session, monkeypatch, {"success": True, "phase_results": {"1": "x" * 100_000}})
    lignes = [r.getMessage() for r in caplog.records if "BUILD v2 completed" in r.getMessage()]
    assert len(lignes) == 3 and sum(l.count("x") for l in lignes) >= 100_000


# ── Budget d'une exécution : propriétaire seulement ─────────────────────────

def test_budget_reserve_au_proprietaire(db_session):
    from fastapi.testclient import TestClient

    from app.database import get_db
    from app.main import app
    from app.utils.dependencies import get_current_user
    from app.models.user import User
    _, execution = _make_context(db_session, ProjectStatus.SDS_APPROVED, ExecutionStatus.COMPLETED)
    autre = User(email="b3-autre@example.test", hashed_password="x", name="Autre", subscription_tier="free")
    db_session.add(autre)
    db_session.commit()
    url = f"/api/pm-orchestrator/execute/{execution.id}/budget"
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        c = TestClient(app)
        assert c.get(url).status_code in (401, 403)
        app.dependency_overrides[get_current_user] = lambda: autre
        assert c.get(url).status_code == 404
        app.dependency_overrides[get_current_user] = lambda: db_session.get(User, execution.user_id)
        assert c.get(url).status_code == 200
    finally:
        app.dependency_overrides.clear()
