"""GET /api/pm-orchestrator/executions : un statut d'exécution qui porte des clés
à plat (pause / reprise du BUILD) ne doit pas faire échouer la liste en 500.

pm_orchestrator_service_v2 écrit `build_paused` (bool), `paused_at` et `resumed_at`
(texte ISO) directement dans `agent_execution_status`, à côté des statuts par agent.
Le modèle de réponse exigeait un dictionnaire pour chaque clé : la liste tombait en
ResponseValidationError dès qu'une exécution avait été mise en pause (constaté le
06/12/2026 sur dh_ui_db).
"""
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.schemas.execution import Execution as ExecutionSchema


def _execution(agent_execution_status):
    return {
        "id": 1, "project_id": 1, "user_id": 1, "status": "completed", "progress": 100,
        "total_cost": 0.0, "created_at": datetime.now(timezone.utc),
        "agent_execution_status": agent_execution_status,
    }


def test_statut_avec_cles_de_pause_a_plat_accepte():
    statut = {
        "diego": {"state": "completed", "progress": 100},
        "build_paused": True,
        "paused_at": "2026-05-06T09:54:10.557825+00:00",
        "resumed_at": "2026-01-28T18:47:51.742497+00:00",
    }
    e = ExecutionSchema.model_validate(_execution(statut))
    assert e.agent_execution_status["build_paused"] is True
    assert e.agent_execution_status["paused_at"].startswith("2026-05-06")
    assert e.agent_execution_status["diego"]["state"] == "completed"


def test_statut_par_agent_inchange():
    statut = {"marcus": {"state": "running", "progress": 40, "message": "conception"}}
    e = ExecutionSchema.model_validate(_execution(statut))
    assert e.agent_execution_status == statut


def test_controle_negatif_statut_qui_n_est_pas_un_dictionnaire_refuse():
    # Le champ reste un dictionnaire : une liste ou un texte à la place est refusé.
    with pytest.raises(ValidationError):
        ExecutionSchema.model_validate(_execution(["build_paused"]))
