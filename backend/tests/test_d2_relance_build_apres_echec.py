"""D2 — relance du BUILD apres un echec ou une annulation.

Execution 184 (smoke) : un BUILD termine en echec laisse le projet en
`build_in_progress`. `POST /projects/{id}/start-build` repond 400
« Project must be in SDS_APPROVED status. Current: build_in_progress » et le
utilisateur ne peut plus relancer — il faut qu'il recolle l'approbation SDS a la main.

Attendu : start-build (prepare_build_phase) est accepte quand le BUILD a termine
en FAILED ou CANCELLED (execution terminale). Il reste refuse pendant un BUILD en
cours (execution non terminale) et pour un projet jamais approuve. La reprise
(hors tache deja deployee) est conservee.
"""
import json

import pytest

from app.models.agent import Agent
from app.models.agent_deliverable import AgentDeliverable
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project, ProjectStatus
from app.models.user import User
from app.services.pm_orchestrator_service_v2 import BuildPhaseService


def _wbs_payload():
    return json.dumps({
        "phases": [
            {
                "name": "Apex",
                "tasks": [
                    {
                        "id": "T-2-1",
                        "name": "Class Foo",
                        "task_type": "dev_apex",
                        "assigned_agent": "diego",
                        "dependencies": [],
                    }
                ],
            }
        ]
    })


def _make_context(db, project_status, execution_status):
    user = User(
        email=f"d2-{project_status.value}-{execution_status.value}@example.test",
        hashed_password="not-a-real-hash",
        name="D2",
        subscription_tier="team",
    )
    db.add(user)
    db.commit()
    project = Project(
        user_id=user.id,
        name="D2",
        status=project_status,
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    agent = Agent(
        name=f"Marcus-D2-{project_status.value}-{execution_status.value}",
        description="Architect pour tests D2",
        icon="🏗️",
    )
    db.add(agent)
    db.commit()
    db.refresh(agent)

    execution = Execution(
        project_id=project.id,
        user_id=user.id,
        selected_agents=["pm"],
        agent_execution_status={},
        status=execution_status,
    )
    db.add(execution)
    db.commit()
    db.refresh(execution)

    deliverable = AgentDeliverable(
        execution_id=execution.id,
        agent_id=agent.id,
        deliverable_type="architect_wbs",
        content=_wbs_payload(),
        content_metadata={},
    )
    db.add(deliverable)
    db.commit()

    return project, execution


def test_build_failed_relance_acceptee(db_session):
    """(a) BUILD echec → start-build accepte."""
    project, execution = _make_context(
        db_session, ProjectStatus.BUILD_IN_PROGRESS, ExecutionStatus.FAILED
    )
    service = BuildPhaseService(db_session)
    result = service.prepare_build_phase(project.id, project.user_id)
    assert result["success"], result
    assert result["execution_id"] == execution.id

    db_session.expire_all()
    assert db_session.query(Execution).get(execution.id).status == ExecutionStatus.RUNNING
    assert db_session.query(Project).get(project.id).status == ProjectStatus.BUILD_IN_PROGRESS


def test_build_cancelled_relance_acceptee(db_session):
    """(b) BUILD annule → start-build accepte."""
    project, execution = _make_context(
        db_session, ProjectStatus.BUILD_IN_PROGRESS, ExecutionStatus.CANCELLED
    )
    service = BuildPhaseService(db_session)
    result = service.prepare_build_phase(project.id, project.user_id)
    assert result["success"], result
    assert result["execution_id"] == execution.id


def test_build_running_refusee(db_session):
    """(c) BUILD en cours → start-build refuse."""
    project, execution = _make_context(
        db_session, ProjectStatus.BUILD_IN_PROGRESS, ExecutionStatus.RUNNING
    )
    service = BuildPhaseService(db_session)
    result = service.prepare_build_phase(project.id, project.user_id)
    assert result["success"] is False
    assert result["code"] == 400
    assert "in progress" in result["error"].lower()

    db_session.expire_all()
    assert db_session.query(Execution).get(execution.id).status == ExecutionStatus.RUNNING


def test_projet_jamais_approuve_refuse(db_session):
    """(d) Projet jamais approuve (non SDS_APPROVED ni BUILD_IN_PROGRESS) → refuse."""
    project, execution = _make_context(
        db_session, ProjectStatus.DRAFT, ExecutionStatus.FAILED
    )
    service = BuildPhaseService(db_session)
    result = service.prepare_build_phase(project.id, project.user_id)
    assert result["success"] is False
    assert result["code"] == 400
    assert "SDS_APPROVED" in result["error"]


def test_projet_sans_execution_refuse(db_session):
    """Le cas sans execution reste refuse (message existant conserve)."""
    user = User(
        email="d2-noexp@example.test",
        hashed_password="not-a-real-hash",
        name="D2",
        subscription_tier="team",
    )
    db_session.add(user)
    db_session.commit()
    project = Project(user_id=user.id, name="D2-no-execution", status=ProjectStatus.SDS_APPROVED)
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    service = BuildPhaseService(db_session)
    result = service.prepare_build_phase(project.id, user.id)
    assert result["success"] is False
    assert "No execution" in result["error"]
