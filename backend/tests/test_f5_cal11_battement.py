"""Mission F5 — CAL-11 : ne marquer FAILED que les exécutions réellement orphelines.

Ce qui existait (vague 1 / file C, vérifié par `test_vague1_c_prod04_demarrage_worker.py`) : le
démarrage ne marque FAILED que les exécutions dont le job est absent de Redis.

Ce qui manquait, et que la fiche demande (« battement de cœur expiré ») :
- un worker tué sans se fermer (SIGKILL, OOM) laisse sa clé `arq:in-progress:` jusqu'à `délai + 10 s`,
  soit six heures en profil local. Son exécution passait pour vivante tout ce temps ;
- la réconciliation n'avait lieu qu'au démarrage. Or un redémarrage rapide (2 à 5 s avec systemd)
  arrive avant que quoi que ce soit n'expire, et l'exécution restait ensuite RUNNING sans fin.

Redis réel (base posée par le bootstrap hermétique).
"""
import asyncio
import json

import pytest
from arq.constants import in_progress_key_prefix

from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.workers import battement
from app.workers.arq_config import ARQ_QUEUE_NAME, get_redis_pool


@pytest.fixture
def projet(db_session):
    user = User(email="f5-cal11-battement@example.test", hashed_password="x", name="F5",
                subscription_tier="team")
    db_session.add(user)
    db_session.commit()
    p = Project(user_id=user.id, name="F5 CAL-11 battement")
    db_session.add(p)
    db_session.commit()
    return p


def _execution(db, projet, job_id):
    ex = Execution(project_id=projet.id, user_id=projet.user_id, selected_agents=[],
                   agent_execution_status={}, status=ExecutionStatus.RUNNING,
                   execution_state="sds_phase3_running", arq_job_id=job_id,
                   arq_queue_name=ARQ_QUEUE_NAME)
    db.add(ex)
    db.commit()
    db.refresh(ex)
    return ex


def _relire(db, ex):
    db.expire_all()
    return db.query(Execution).get(ex.id)


async def _poser(pool, job_id, *, en_cours=True, vivant=True, protocole=True):
    if en_cours:
        await pool.psetex(in_progress_key_prefix + job_id, 600_000, b"1")
    if protocole:
        await pool.set(battement.cle_protocole(job_id), b"1", ex=600)
    if vivant:
        await pool.set(battement.cle_vivant(job_id), b"1", ex=600)


async def _purger(pool, *job_ids):
    for j in job_ids:
        await pool.delete(in_progress_key_prefix + j, battement.cle_vivant(j),
                          battement.cle_protocole(j))


def test_le_battement_pose_puis_efface_ses_cles():
    import redis as redis_sync

    from app.workers.arq_config import REDIS_SETTINGS
    r = redis_sync.Redis(host=REDIS_SETTINGS.host, port=REDIS_SETTINGS.port,
                         db=REDIS_SETTINGS.database)
    job = "f5-battement-cles"
    with battement.Battement(job, intervalle=0.05, duree_de_vie=1):
        assert r.exists(battement.cle_vivant(job)) and r.exists(battement.cle_protocole(job))
        import time
        time.sleep(1.3)  # au-delà de la durée de vie : seul le renouvellement la garde
        assert r.exists(battement.cle_vivant(job)), "le battement ne se renouvelle pas"
    assert not r.exists(battement.cle_vivant(job))
    assert not r.exists(battement.cle_protocole(job))
    r.close()


@pytest.mark.asyncio
async def test_la_tache_sds_bat_pendant_son_execution(db_session, projet, monkeypatch):
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    from app.workers import tasks as worker_tasks

    ex = _execution(db_session, projet, "f5-battement-tache")
    vu = {}
    pool = await get_redis_pool()

    async def _workflow(self, **kwargs):
        vu["etat"] = await battement.etat_battement(pool, "f5-battement-tache")
        return {"success": True}

    monkeypatch.setattr(PMOrchestratorServiceV2, "execute_workflow", _workflow)
    monkeypatch.setattr(worker_tasks, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    await worker_tasks.execute_sds_task({"job_id": "f5-battement-tache"}, execution_id=ex.id,
                                        project_id=projet.id)
    assert vu["etat"] == battement.VIVANT
    assert await battement.etat_battement(pool, "f5-battement-tache") == battement.INCONNU


@pytest.mark.asyncio
async def test_demarrage_job_en_cours_mais_battement_expire_est_orphelin(db_session, projet):
    """Worker tué par SIGKILL : `arq:in-progress:` survit, le battement a cessé."""
    from app.api.routes.orchestrator._helpers import motif_echec_execution
    from app.workers.worker import startup

    ex = _execution(db_session, projet, "f5-orphelin")
    pool = await get_redis_pool()
    await _poser(pool, "f5-orphelin", vivant=False)
    try:
        await startup({"redis": pool})
        relue = _relire(db_session, ex)
        assert relue.status == ExecutionStatus.FAILED, (
            "job en cours dans Redis mais battement expiré : l'exécution reste RUNNING")
        assert json.loads(relue.logs)[-1]["code"] == "worker_disparu"
        assert motif_echec_execution(db_session, relue)["code"] == "worker_disparu"
    finally:
        await _purger(pool, "f5-orphelin")


@pytest.mark.asyncio
async def test_demarrage_battement_vivant_n_est_jamais_touche(db_session, projet):
    """Contrôle négatif : l'exécution d'un autre worker, qui bat, reste RUNNING, même si son job
    n'est pas (ou plus) visible dans la file de ce worker."""
    from app.workers.worker import startup

    vivante = _execution(db_session, projet, "f5-vivante")
    sans_cle_arq = _execution(db_session, projet, "f5-vivante-sans-cle")
    pool = await get_redis_pool()
    await _poser(pool, "f5-vivante")
    await _poser(pool, "f5-vivante-sans-cle", en_cours=False)
    try:
        await startup({"redis": pool})
        assert _relire(db_session, vivante).status == ExecutionStatus.RUNNING
        assert _relire(db_session, sans_cle_arq).status == ExecutionStatus.RUNNING
    finally:
        await _purger(pool, "f5-vivante", "f5-vivante-sans-cle")


@pytest.mark.asyncio
async def test_la_verification_periodique_rattrape_un_redemarrage_rapide(db_session, projet):
    """Redémarrage en 3 s : au démarrage, le battement du job tué vit encore (durée de vie 90 s).
    La vérification périodique, plus tard, le trouve expiré et clôt l'exécution."""
    from app.workers.worker import reconcilier_battements_task

    ex = _execution(db_session, projet, "f5-rapide")
    pool = await get_redis_pool()
    await _poser(pool, "f5-rapide", vivant=False)
    try:
        comptes = await reconcilier_battements_task({"redis": pool})
        assert comptes["echouees"] == 1
        assert _relire(db_session, ex).status == ExecutionStatus.FAILED
    finally:
        await _purger(pool, "f5-rapide")


@pytest.mark.asyncio
async def test_la_verification_periodique_ne_juge_que_sur_le_battement(db_session, projet):
    """Contrôle négatif : un job absent de Redis mais sans protocole de battement (code d'avant, ou
    enfilage en cours : l'identifiant est écrit avant l'appel à `enqueue_job`) n'est pas jugé par
    la vérification périodique. Seul le démarrage le juge, comme avant."""
    from app.workers.worker import reconcilier_battements_task

    ex = _execution(db_session, projet, "f5-sans-protocole")
    pool = await get_redis_pool()
    comptes = await reconcilier_battements_task({"redis": pool})
    assert comptes["echouees"] == 0
    assert _relire(db_session, ex).status == ExecutionStatus.RUNNING


def test_la_verification_periodique_est_planifiee():
    from app.workers.worker import WorkerSettings
    noms = [c.name for c in WorkerSettings.cron_jobs]
    assert any("reconcilier_battements" in n for n in noms), noms


@pytest.mark.asyncio
async def test_un_orphelin_clos_rend_ses_credits_reserves(db_session, projet):
    """Constat du scénario D (06/12, studio, exécution 197) : le worker tué par SIGKILL pendant un
    appel de Marcus a laissé une réservation de 39 crédits jamais réglée ni libérée ; l'exécution a
    été close (`worker_disparu`) mais le client restait débité. Une exécution orpheline close rend
    ses réservations en cours ; celles d'une autre exécution ne sont pas touchées."""
    from app.models.credit import CreditBalance, CreditTransaction
    from app.workers.worker import reconcilier_battements_task

    ex = _execution(db_session, projet, "f5-orphelin-credits")
    autre = _execution(db_session, projet, "f5-autre-credits")
    db_session.add(CreditBalance(user_id=projet.user_id, included_credits=1000, used_credits=50))
    for e, n in ((ex, 39), (autre, 11)):
        db_session.add(CreditTransaction(user_id=projet.user_id, transaction_type="reservation",
                                         model_used="nemotron-bolt", credits_consumed=n,
                                         execution_id=e.id, project_id=projet.id))
    db_session.commit()
    pool = await get_redis_pool()
    await _poser(pool, "f5-orphelin-credits", vivant=False)
    await _poser(pool, "f5-autre-credits")
    try:
        comptes = await reconcilier_battements_task({"redis": pool})
        assert comptes["echouees"] == 1
        db_session.expire_all()
        lignes = {t.execution_id: t for t in db_session.query(CreditTransaction).filter(
            CreditTransaction.user_id == projet.user_id)}
        assert lignes[ex.id].transaction_type == "release", "réservation de l'orphelin non rendue"
        assert lignes[ex.id].credits_consumed == 0
        assert lignes[autre.id].transaction_type == "reservation", "réservation d'une autre exécution rendue"
        solde = db_session.query(CreditBalance).filter(CreditBalance.user_id == projet.user_id).one()
        assert solde.used_credits == 11
    finally:
        await _purger(pool, "f5-orphelin-credits", "f5-autre-credits")
