"""29/12/2026 — une exécution dont le BUILD a été mis en pause répondait 500 (constaté en répétant la mise en production)."""
from types import SimpleNamespace

from app.api.routes.orchestrator._helpers import build_agent_progress


def test_la_pause_n_est_pas_un_agent():
    e = SimpleNamespace(status="CANCELLED", current_agent=None, selected_agents=["pm", "ba"], agent_execution_status={
        "pm": {"state": "completed", "progress": 100}, "build_paused": True, "paused_at": "2026-05-06T09:54:10+00:00"})
    agents, total, _ = build_agent_progress(e)
    assert [a["status"] for a in agents][0] and len(agents) == 2 and total == 50
