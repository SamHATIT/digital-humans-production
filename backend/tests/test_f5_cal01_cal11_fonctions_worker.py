"""Mission F5 — CAL-01 (délai par type de tâche) et CAL-11 (jamais de relance automatique).

CAL-01. Mesure du 05/12 (lecture seule de `dh_ui_db`, `llm_interactions` de l'exécution 196, profil
`cloud`) : le job de 16:07 à 17:02 a duré environ 55 min, soit 92 % du délai cloud de 3 600 s.
Le délai était un seul chiffre pour toutes les tâches (SDS, reprise d'architecture, BUILD, purges).
Il devient propre à chaque type de tâche, surchargeable par `DH_JOB_TIMEOUT_<TYPE>_SECONDS`.

CAL-11 (revue du comité du 20/11 : « ne jamais relancer et refacturer un SDS automatiquement »).
ARQ 0.28 relance un job annulé par l'arrêt du worker (`worker.py` d'arq : « cancelled, will be run
again », `max_tries` = 5 par défaut). Au redémarrage, le job repartait tout seul : il refacturait
les appels si le job portait un `resume_from`. Les tâches du pipeline n'ont droit qu'à un essai.
"""
import asyncio

import pytest
from arq.worker import Function, Worker

from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2


# --------------------------------------------------------------------------
# CAL-01 — délai par type de tâche
# --------------------------------------------------------------------------

def _propre(monkeypatch, profil="cloud"):
    monkeypatch.setenv("DH_DEPLOYMENT_PROFILE", profil)
    for nom in ("DH_JOB_TIMEOUT_SECONDS", "DH_JOB_TIMEOUT_SDS_SECONDS",
                "DH_JOB_TIMEOUT_ARCHITECTURE_SECONDS", "DH_JOB_TIMEOUT_BUILD_SECONDS",
                "DH_JOB_TIMEOUT_MAINTENANCE_SECONDS"):
        monkeypatch.delenv(nom, raising=False)


@pytest.mark.parametrize("profil, tache, attendu", [
    ("cloud", "sds", 7200),
    ("cloud", "architecture", 7200),
    ("cloud", "build", 7200),
    ("cloud", "maintenance", 600),
    ("test_gpu_complet", "sds", 21600),
    ("gpu_local", "build", 21600),
    ("test_gpu_complet", "maintenance", 600),
])
def test_chaque_type_de_tache_a_son_delai(monkeypatch, profil, tache, attendu):
    from app.workers.job_timeout import delai_tache
    _propre(monkeypatch, profil)
    assert delai_tache(tache) == attendu


def test_une_surcharge_par_tache_ne_touche_que_sa_tache(monkeypatch):
    from app.workers.job_timeout import delai_tache
    _propre(monkeypatch)
    monkeypatch.setenv("DH_JOB_TIMEOUT_SDS_SECONDS", "90")
    assert delai_tache("sds") == 90
    assert delai_tache("build") == 7200, "la surcharge SDS a débordé sur le BUILD"


def test_la_surcharge_globale_reste_lue_et_cede_a_la_surcharge_par_tache(monkeypatch):
    from app.workers.job_timeout import delai_tache
    _propre(monkeypatch)
    monkeypatch.setenv("DH_JOB_TIMEOUT_SECONDS", "5000")
    monkeypatch.setenv("DH_JOB_TIMEOUT_BUILD_SECONDS", "300")
    assert delai_tache("sds") == 5000
    assert delai_tache("build") == 300


@pytest.mark.parametrize("valeur", ["deux heures", "0", "-5"])
def test_une_surcharge_par_tache_illisible_est_refusee(monkeypatch, valeur):
    from app.workers.job_timeout import delai_tache
    _propre(monkeypatch)
    monkeypatch.setenv("DH_JOB_TIMEOUT_SDS_SECONDS", valeur)
    with pytest.raises(ValueError):
        delai_tache("sds")


def test_un_type_de_tache_inconnu_est_refuse(monkeypatch):
    """Règle 6 : un type inconnu n'hérite pas d'un délai deviné."""
    from app.workers.job_timeout import delai_tache
    _propre(monkeypatch)
    with pytest.raises(ValueError):
        delai_tache("sdss")


def test_le_worker_declare_un_delai_par_tache(monkeypatch):
    """Sur les objets ARQ, pas sur la source : chaque tâche du pipeline est une `Function` qui
    porte son propre délai."""
    from app.workers.job_timeout import delai_tache
    from app.workers.worker import fonctions_worker
    _propre(monkeypatch)
    monkeypatch.setenv("DH_JOB_TIMEOUT_ARCHITECTURE_SECONDS", "1234")
    par_nom = {f.name: f for f in fonctions_worker()}
    attendus = {"execute_sds_task": "sds", "resume_architecture_task": "architecture",
                "execute_build_task": "build"}
    for nom, tache in attendus.items():
        assert isinstance(par_nom[nom], Function), f"{nom} n'est pas déclarée avec arq.func"
        assert par_nom[nom].timeout_s == delai_tache(tache), nom
    assert par_nom["resume_architecture_task"].timeout_s == 1234


# --------------------------------------------------------------------------
# CAL-11 — un job interrompu n'est jamais rejoué automatiquement
# --------------------------------------------------------------------------

def test_les_taches_du_pipeline_n_ont_droit_qu_a_un_essai():
    from app.workers.worker import fonctions_worker
    par_nom = {f.name: f for f in fonctions_worker()}
    for nom in ("execute_sds_task", "resume_architecture_task", "execute_build_task"):
        assert par_nom[nom].max_tries == 1, (
            f"{nom} : max_tries={par_nom[nom].max_tries} — ARQ relancerait le job après un "
            f"arrêt du worker et refacturerait les appels (CAL-11)")


@pytest.fixture
def execution_reprise(db_session):
    user = User(email="f5-cal11-essai@example.test", hashed_password="x", name="F5",
                subscription_tier="team")
    db_session.add(user)
    db_session.commit()
    projet = Project(user_id=user.id, name="F5 CAL-11")
    db_session.add(projet)
    db_session.commit()
    execution = Execution(project_id=projet.id, user_id=user.id, selected_agents=[],
                          agent_execution_status={}, status=ExecutionStatus.FAILED,
                          execution_state="failed", last_completed_phase="phase2_5_emma")
    db_session.add(execution)
    db_session.commit()
    db_session.refresh(execution)
    return execution


@pytest.mark.asyncio
async def test_arq_ne_rejoue_pas_un_job_de_reprise_interrompu(db_session, execution_reprise,
                                                             monkeypatch):
    """ARQ réel, Redis réel : un job de reprise (`resume_from='phase3'`) dont le premier essai a été
    interrompu revient avec `job_try=2`. Il ne doit rien exécuter.

    Contrôle : sans la limite d'un essai, le même job exécute le workflow (vérifié par
    `test_controle_le_meme_job_au_premier_essai_s_execute`)."""
    from app.workers import tasks as worker_tasks
    from app.workers.arq_config import get_redis_pool
    from app.workers.worker import fonctions_worker

    appels = []

    async def _workflow(self, **kwargs):
        appels.append(kwargs)
        return {"success": True}

    monkeypatch.setattr(PMOrchestratorServiceV2, "execute_workflow", _workflow)
    monkeypatch.setattr(worker_tasks, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)

    file = "f5-cal11-essai-unique"
    pool = await get_redis_pool()
    await pool.delete(file)
    job = await pool.enqueue_job("execute_sds_task", execution_id=execution_reprise.id,
                                 project_id=execution_reprise.project_id, resume_from="phase3",
                                 _queue_name=file, _job_try=2)
    worker = Worker(functions=fonctions_worker(), redis_pool=pool, queue_name=file, burst=True,
                    handle_signals=False, poll_delay=0.05)
    try:
        await worker.main()
    finally:
        await worker.close()
    assert appels == [], f"le job interrompu a été rejoué automatiquement : {appels}"
    info = await job.result_info()
    assert info is not None and info.success is False


@pytest.mark.asyncio
async def test_controle_le_meme_job_au_premier_essai_s_execute(db_session, execution_reprise,
                                                              monkeypatch):
    from app.workers import tasks as worker_tasks
    from app.workers.arq_config import get_redis_pool
    from app.workers.worker import fonctions_worker

    appels = []

    async def _workflow(self, **kwargs):
        appels.append(kwargs)
        return {"success": True}

    monkeypatch.setattr(PMOrchestratorServiceV2, "execute_workflow", _workflow)
    monkeypatch.setattr(worker_tasks, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)

    file = "f5-cal11-premier-essai"
    pool = await get_redis_pool()
    await pool.delete(file)
    await pool.enqueue_job("execute_sds_task", execution_id=execution_reprise.id,
                           project_id=execution_reprise.project_id, resume_from="phase3",
                           _queue_name=file)
    worker = Worker(functions=fonctions_worker(), redis_pool=pool, queue_name=file, burst=True,
                    handle_signals=False, poll_delay=0.05)
    try:
        await worker.main()
    finally:
        await worker.close()
    assert len(appels) == 1 and appels[0]["resume_from"] == "phase3"
