"""D1 — une execution annulee se ferme en CANCELLED, pas en FAILED.

Execution 184 (smoke) : l'utilisateur annule un SDS pendant qu'Emma travaille.
Le job est aborde (ou une exception survient), et l'execution se ferme en FAILED :
le client y lit une panne et la UI lui propose les mauvaises actions.

Attendu : `cancel_requested_at` posé ⇒ toutes les sorties anormales (job aborde,
exception du workflow, echec d'agent) ferment en CANCELLED, avec le travail deja
produit conserve et un journal lisible. Sans demande d'annulation : rien ne change.
"""
import asyncio
from datetime import datetime, timezone

import pytest

from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
from app.workers import tasks as worker_tasks


def _make_execution(db, cancel_requested=False, etat="sds_phase3_running"):
    user = User(
        email=f"d1-{'annule' if cancel_requested else 'ok'}@example.test",
        hashed_password="not-a-real-hash",
        name="D1",
        subscription_tier="team",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    project = Project(user_id=user.id, name="D1")
    db.add(project)
    db.commit()
    db.refresh(project)
    execution = Execution(
        project_id=project.id,
        user_id=user.id,
        selected_agents=["pm", "ba"],
        agent_execution_status={},
        status=ExecutionStatus.RUNNING,
        execution_state=etat,
        arq_job_id="job-d1",
        cancel_requested_at=datetime.now(timezone.utc) if cancel_requested else None,
    )
    db.add(execution)
    db.commit()
    db.refresh(execution)
    return execution


@pytest.mark.asyncio
async def test_job_aborde_avec_annulation_demandee_ferme_en_cancelled(
    db_session, monkeypatch
):
    """(a) Job interrompu (CancelledError) avec cancel_requested_at posé."""
    execution = _make_execution(db_session, cancel_requested=True)

    async def _workflow_annule(self, **kwargs):
        raise asyncio.CancelledError()

    monkeypatch.setattr(PMOrchestratorServiceV2, "execute_workflow", _workflow_annule)
    monkeypatch.setattr(worker_tasks, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)

    with pytest.raises(asyncio.CancelledError):
        await worker_tasks.execute_sds_task(
            {}, execution_id=execution.id, project_id=execution.project_id
        )

    db_session.expire_all()
    relue = db_session.query(Execution).get(execution.id)
    assert relue.status == ExecutionStatus.CANCELLED, (
        f"execution closee en {relue.status.value} au lieu de cancelled"
    )
    assert relue.execution_state == "cancelled"
    texte = (relue.logs or "").lower()
    assert "annul" in texte, f"l'annulation n'est pas journalisee : {relue.logs!r}"
    # Le travail deja produit est conserve (pas de suppression, completed_at pose)
    assert relue.completed_at is not None


@pytest.mark.asyncio
async def test_job_aborde_sans_annulation_reste_failed(db_session, monkeypatch):
    """(b) Controle : sans demande d'annulation, le job aborde ferme en FAILED."""
    execution = _make_execution(db_session, cancel_requested=False)

    async def _workflow_annule(self, **kwargs):
        raise asyncio.CancelledError()

    monkeypatch.setattr(PMOrchestratorServiceV2, "execute_workflow", _workflow_annule)
    monkeypatch.setattr(worker_tasks, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)

    with pytest.raises(asyncio.CancelledError):
        await worker_tasks.execute_sds_task(
            {}, execution_id=execution.id, project_id=execution.project_id
        )

    db_session.expire_all()
    relue = db_session.query(Execution).get(execution.id)
    assert relue.status == ExecutionStatus.FAILED
    assert relue.execution_state == "failed"


@pytest.mark.asyncio
async def test_exception_du_workflow_apres_annulation_ferme_en_cancelled(
    db_session, monkeypatch
):
    """(c) Exception dans le workflow après demande d'annulation → CANCELLED."""
    execution = _make_execution(db_session, cancel_requested=True)

    async def _arret(self, *a, **kw):
        raise RuntimeError("arret controle : erreur pendant le workflow")

    monkeypatch.setattr(PMOrchestratorServiceV2, "_get_validated_brs", _arret)

    service = PMOrchestratorServiceV2(db_session)
    resultat = await service.execute_workflow(
        execution_id=execution.id,
        project_id=execution.project_id,
        selected_agents=["pm", "ba"],
        resume_from="phase3",
    )

    db_session.expire_all()
    relue = db_session.query(Execution).get(execution.id)
    assert relue.status == ExecutionStatus.CANCELLED, (
        f"execution closee en {relue.status.value} au lieu de cancelled"
    )
    assert relue.execution_state == "cancelled"
    texte = (relue.logs or "").lower()
    assert "annul" in texte, f"l'annulation n'est pas journalisee : {relue.logs!r}"
    assert resultat.get("cancelled") is True or resultat.get("status") == "cancelled"


@pytest.mark.asyncio
async def test_exception_du_workflow_sans_annulation_reste_failed(
    db_session, monkeypatch
):
    """Controle (c) : sans demande d'annulation, la meme exception ferme en FAILED."""
    execution = _make_execution(db_session, cancel_requested=False)

    async def _arret(self, *a, **kw):
        raise RuntimeError("arret controle : erreur pendant le workflow")

    monkeypatch.setattr(PMOrchestratorServiceV2, "_get_validated_brs", _arret)

    service = PMOrchestratorServiceV2(db_session)
    await service.execute_workflow(
        execution_id=execution.id,
        project_id=execution.project_id,
        selected_agents=["pm", "ba"],
        resume_from="phase3",
    )

    db_session.expire_all()
    relue = db_session.query(Execution).get(execution.id)
    assert relue.status == ExecutionStatus.FAILED
    assert relue.execution_state == "failed"


@pytest.mark.asyncio
async def test_job_erreur_avec_annulation_reste_cancelled(db_session, monkeypatch):
    """L'exception sort d'execute_workflow : le job ferme en CANCELLED, pas FAILED."""
    execution = _make_execution(db_session, cancel_requested=True)

    async def _workflow_erreur(self, **kwargs):
        raise RuntimeError("panne metier en plein workflow")

    monkeypatch.setattr(PMOrchestratorServiceV2, "execute_workflow", _workflow_erreur)
    monkeypatch.setattr(worker_tasks, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)

    with pytest.raises(RuntimeError):
        await worker_tasks.execute_sds_task(
            {}, execution_id=execution.id, project_id=execution.project_id
        )

    db_session.expire_all()
    relue = db_session.query(Execution).get(execution.id)
    assert relue.status == ExecutionStatus.CANCELLED
    assert relue.execution_state == "cancelled"
