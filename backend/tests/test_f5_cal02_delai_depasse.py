"""Mission F5 — CAL-02 : une exécution tuée par le délai est en échec, avec son motif, une alerte
admin et un message au client.

État mesuré le 05/12 sur la branche (lu, puis vérifié par ces tests) :
- `tasks._clore_en_echec` passait bien l'exécution en FAILED (vague 1 / file C), mais ajoutait le motif
  à `executions.logs` en texte brut (`logs + "\\n" + motif`). Or `logs` est une liste JSON
  (`execute_workflow`), que `motif_echec_execution` lit avec `json.loads`. Après un délai dépassé,
  le journal devenait illisible : le client ne voyait aucun motif, et le motif d'un échec antérieur
  était perdu lui aussi ;
- `motif_echec_execution` ne reconnaissait que le refus de crédits ;
- aucune alerte n'était envoyée à l'admin ;
- délai dépassé et arrêt du worker étaient confondus.
"""
import asyncio
import json

import pytest
from arq.worker import Worker

from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
from app.workers import tasks as worker_tasks

ENTREE_ANTERIEURE = {"type": "info", "message": "Phase 2 terminée", "timestamp": "2026-12-05T16:00:00"}


@pytest.fixture
def execution(db_session):
    user = User(email="f5-cal02@example.test", hashed_password="x", name="F5", subscription_tier="team")
    db_session.add(user)
    db_session.commit()
    projet = Project(user_id=user.id, name="F5 CAL-02")
    db_session.add(projet)
    db_session.commit()
    ex = Execution(project_id=projet.id, user_id=user.id, selected_agents=[], agent_execution_status={},
                   status=ExecutionStatus.RUNNING, execution_state="sds_phase3_running",
                   logs=json.dumps([ENTREE_ANTERIEURE]))
    db_session.add(ex)
    db_session.commit()
    db_session.refresh(ex)
    return ex


@pytest.fixture
def alertes(monkeypatch):
    from app.services import admin_alert_service
    recues = []
    monkeypatch.setattr(admin_alert_service, "alerter_admin",
                        lambda sujet, corps, **k: recues.append((sujet, corps, k)) or True)
    return recues


def _brancher(monkeypatch, db_session):
    monkeypatch.setattr(worker_tasks, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)


def _relire(db_session, ex):
    db_session.expire_all()
    return db_session.query(Execution).get(ex.id)


@pytest.mark.asyncio
async def test_delai_depasse_sous_arq_reel(db_session, execution, alertes, monkeypatch):
    """Le scénario de la fiche, ARQ réel et Redis réel : un délai SDS d'une seconde, un workflow qui
    en dure cinq. L'exécution doit être FAILED, avec un journal lisible, un motif servi au client et
    une alerte admin."""
    from app.api.routes.orchestrator._helpers import motif_echec_execution
    from app.workers.arq_config import get_redis_pool
    from app.workers.worker import fonctions_worker

    async def _workflow_long(self, **kwargs):
        await asyncio.sleep(5)
        return {"success": True}

    monkeypatch.setattr(PMOrchestratorServiceV2, "execute_workflow", _workflow_long)
    monkeypatch.setenv("DH_JOB_TIMEOUT_SDS_SECONDS", "1")
    _brancher(monkeypatch, db_session)

    file = "f5-cal02-delai"
    pool = await get_redis_pool()
    await pool.delete(file)
    await pool.enqueue_job("execute_sds_task", execution_id=execution.id,
                           project_id=execution.project_id, _queue_name=file)
    worker = Worker(functions=fonctions_worker(), redis_pool=pool, queue_name=file, burst=True,
                    handle_signals=False, poll_delay=0.05)
    try:
        await worker.main()
    finally:
        await worker.close()

    relue = _relire(db_session, execution)
    assert relue.status == ExecutionStatus.FAILED
    assert relue.execution_state == "failed"
    journal = json.loads(relue.logs)  # illisible avant le correctif
    assert journal[0] == ENTREE_ANTERIEURE, "l'historique du journal a été perdu"
    assert journal[-1]["type"] == "error" and journal[-1]["code"] == "job_timeout"

    motif = motif_echec_execution(db_session, relue)
    assert motif is not None, "le client ne voit aucun motif pour un délai dépassé"
    assert motif["code"] == "job_timeout"
    assert "délai" in motif["message"].lower() and "reprendre" in motif["message"].lower()

    assert len(alertes) == 1, f"alertes admin : {alertes}"
    assert alertes[0][2].get("execution_id") == execution.id


@pytest.mark.asyncio
async def test_arret_du_worker_n_est_pas_un_delai_depasse(db_session, execution, alertes, monkeypatch):
    """Contrôle négatif : une annulation immédiate (arrêt du worker) n'est pas présentée comme un
    délai dépassé."""
    from app.api.routes.orchestrator._helpers import motif_echec_execution

    async def _workflow_annule(self, **kwargs):
        raise asyncio.CancelledError()

    monkeypatch.setattr(PMOrchestratorServiceV2, "execute_workflow", _workflow_annule)
    _brancher(monkeypatch, db_session)
    with pytest.raises(asyncio.CancelledError):
        await worker_tasks.execute_sds_task({}, execution_id=execution.id,
                                            project_id=execution.project_id)
    relue = _relire(db_session, execution)
    assert relue.status == ExecutionStatus.FAILED
    motif = motif_echec_execution(db_session, relue)
    assert motif is not None and motif["code"] == "job_interrompu"
    assert "délai" not in motif["message"].lower()
    assert len(alertes) == 1


def test_un_journal_texte_d_avant_est_conserve(db_session, execution, alertes):
    """Les exécutions d'avant portent parfois un journal en texte brut : il est conservé dans une
    entrée, pas écrasé, et le journal redevient une liste JSON."""
    execution.logs = "[Worker restart] ancien motif"
    db_session.commit()
    worker_tasks._clore_en_echec(db_session, execution.id, "motif", code="job_interrompu")
    journal = json.loads(_relire(db_session, execution).logs)
    assert journal[0]["message"] == "[Worker restart] ancien motif"
    assert journal[-1]["code"] == "job_interrompu"


def test_un_code_inconnu_n_est_pas_servi_au_client(db_session, execution):
    """Règle 6 : `failure_reason` ne nomme que des causes reconnues."""
    from app.api.routes.orchestrator._helpers import motif_echec_execution
    execution.status = ExecutionStatus.FAILED
    execution.logs = json.dumps([{"type": "error", "code": "code_maison", "message": "x"}])
    db_session.commit()
    assert motif_echec_execution(db_session, _relire(db_session, execution)) is None
