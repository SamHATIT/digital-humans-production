"""Mission F1 (05/12/2026) — F1.1 : aucune troncature acceptée.

Constat (essai du 05/12, n° 10 et 19) : `STREAM-001` n'était qu'un avertissement
de journal. WBS coupé à 64 000 (23 tâches, agent Agentforce absent), Lucas et
Jordan à 16 000 (sections à « 0 »), et le pipeline continuait.

Mécanisme : le routeur signale toute réponse arrêtée par la limite de sortie
(`max_tokens` Anthropic, `length` OpenAI / vLLM) dans un registre ouvert par
`_run_agent` autour de chaque appel d'agent ; à la sortie de l'agent, un registre
non vide arrête l'exécution (issue c) : la sortie n'est jamais transmise.
"""
import asyncio
from unittest.mock import MagicMock

import pytest

from app.services import llm_router_service as routeur_mod
from app.services import troncature
from app.services.llm_router_service import LLMRequest, LLMResponse, LLMRouterService


def _routeur(monkeypatch, stop_reason):
    async def _faux_appel(self, request, provider_str):
        return LLMResponse(content='{"phases": [', provider=provider_str, model_id="m",
                           tokens_in=10, tokens_out=request.max_tokens, cost_usd=0.0,
                           latency_ms=1, success=True, stop_reason=stop_reason)
    monkeypatch.setattr(LLMRouterService, "_call_provider", _faux_appel)
    monkeypatch.setattr(LLMRouterService, "_select_provider", lambda self, r: "gpu_local/x")
    monkeypatch.setattr(routeur_mod, "_router_instance", None, raising=False)
    return routeur_mod.get_llm_router()


@pytest.mark.parametrize("stop", ["max_tokens", "length"])
def test_le_routeur_signale_une_reponse_coupee(monkeypatch, stop):
    routeur = _routeur(monkeypatch, stop)
    with troncature.registre() as reg:
        asyncio.run(routeur.complete(LLMRequest(prompt="x", agent_type="architect",
                                                sans_compte=True, max_tokens=64000)))
    assert len(reg) == 1
    assert reg[0]["max_tokens"] == 64000 and reg[0]["stop_reason"] == stop


@pytest.mark.parametrize("stop", ["end_turn", "stop", None])
def test_controle_negatif_reponse_complete_non_signalee(monkeypatch, stop):
    routeur = _routeur(monkeypatch, stop)
    with troncature.registre() as reg:
        asyncio.run(routeur.complete(LLMRequest(prompt="x", agent_type="architect", sans_compte=True)))
    assert reg == []


class _AgentQuiAppelle:
    """Agent factice : un appel au routeur, puis rend un succès (comme Marcus en mode wbs)."""
    def run(self, task_data):
        r = routeur_mod.get_llm_router().complete_sync(LLMRequest(
            prompt="wbs", agent_type="architect", execution_id=task_data["execution_id"],
            sans_compte=True, max_tokens=64000))
        return {"success": True, "content": r.content, "metadata": {}}


def _service(monkeypatch):
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    from app.services import agent_executor
    monkeypatch.setitem(agent_executor.MIGRATED_AGENTS, "faux_marcus", _AgentQuiAppelle)
    service = PMOrchestratorServiceV2(MagicMock())
    monkeypatch.setattr(service, "_proprietaire_credits", lambda eid: None)
    monkeypatch.setattr(service, "_retour_client", lambda *a, **k: None)
    alertes = []
    from app.services import admin_alert_service
    monkeypatch.setattr(admin_alert_service, "alerter_admin",
                        lambda sujet, corps, **kw: alertes.append((sujet, corps, kw)) or True)
    return service, alertes


def test_une_sortie_coupee_arrete_l_execution_et_alerte(monkeypatch):
    _routeur(monkeypatch, "max_tokens")
    service, alertes = _service(monkeypatch)
    with pytest.raises(troncature.SortieTronqueeError) as exc:
        asyncio.run(service._run_agent("faux_marcus", {"x": 1}, 196, 135, mode="wbs"))
    msg = str(exc.value)
    assert "faux_marcus" in msg and "wbs" in msg and "64000" in msg
    assert "rien n'a été transmis" in msg.lower()
    assert alertes and alertes[0][2].get("execution_id") == 196


def test_controle_negatif_sortie_complete_transmise(monkeypatch):
    _routeur(monkeypatch, "end_turn")
    service, alertes = _service(monkeypatch)
    res = asyncio.run(service._run_agent("faux_marcus", {"x": 1}, 196, 135, mode="wbs"))
    assert res["success"] is True and alertes == []


def test_hors_registre_une_troncature_est_journalisee_en_erreur(monkeypatch, caplog):
    """Hors `_run_agent` (chat, outils) : pas d'étape suivante à protéger, mais jamais muet."""
    routeur = _routeur(monkeypatch, "max_tokens")
    import logging
    with caplog.at_level(logging.ERROR):
        asyncio.run(routeur.complete(LLMRequest(prompt="x", agent_type="sophie", sans_compte=True)))
    assert any("tronqu" in r.getMessage().lower() for r in caplog.records)


@pytest.mark.parametrize("parallele", [True, False])
def test_phase4_un_expert_tronque_arrete_au_lieu_d_etre_ignore(monkeypatch, parallele):
    """Avant F1.1 : `run_sds_expert` transformait toute exception en « expert en échec,
    non fatal » ; Lucas et Jordan coupés à 16 000 auraient été simplement absents."""
    from app.services import pm_orchestrator_service_v2 as orch
    service = orch.PMOrchestratorServiceV2(MagicMock())
    # Mission F5 — CAL-10 : le parallelisme de la phase 4 se regle par
    # DH_EXPERTS_CONCURRENCE (1 = serie) ; PARALLEL_MODE["sds_experts"] n'existe plus.
    monkeypatch.setenv("DH_EXPERTS_CONCURRENCE", "4" if parallele else "1")
    monkeypatch.setattr(service, "decide_sds_experts",
                        lambda execution, artifacts_source=None: {"selected": ["qa", "trainer"], "excluded": {}})
    monkeypatch.setattr(service, "_get_use_cases", lambda *a, **k: [])
    monkeypatch.setattr(service, "_update_progress", lambda *a, **k: None)
    monkeypatch.setattr(service, "_tracer_degradation", lambda *a, **k: None)
    monkeypatch.setattr(service, "_save_deliverable", lambda *a, **k: None)
    monkeypatch.setattr(orch, "ExecutionStateMachine", MagicMock())

    async def _faux_run_agent(agent_id, input_data, execution_id, project_id, mode=None):
        if agent_id == "trainer":
            raise troncature.SortieTronqueeError("trainer coupé à 16000", [{"max_tokens": 16000}])
        return {"success": True, "output": {"content": {}, "metadata": {"tokens_used": 1}}}

    monkeypatch.setattr(service, "_run_agent", _faux_run_agent)
    projet = MagicMock(); projet.name = "P"; projet.description = ""
    resultats = {"artifacts": {}, "agent_outputs": {}, "metrics": {"tokens_by_agent": {}, "total_tokens": 0}}
    with pytest.raises(troncature.SortieTronqueeError):
        asyncio.run(service._execute_from_phase4(projet, MagicMock(), 196, 135, resultats, []))


# ─────────────────────────────────────────────────────────────────────
# Limites mesurées : Lucas et Jordan coupés à 16 000 sur l'exécution 196
# (lignes 2372 et 2374 : sortie = 16 000 exactement ; 4 et 2 lignes pile à
# 16 000 sur l'historique de dh_ui_db). Plafond des modèles : 128 K en streaming.
# ─────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("module,classe,mode", [
    ("agents.roles.salesforce_trainer", "TrainerAgent", "sds_strategy"),
    ("agents.roles.salesforce_devops", "DevOpsAgent", "spec"),
])
def test_les_experts_lucas_et_jordan_ont_64000_jetons(monkeypatch, module, classe, mode):
    import importlib, json as _json
    mod = importlib.import_module(module)
    vus = []

    def _faux(prompt, agent_type="worker", **kw):
        vus.append(kw.get("max_tokens"))
        return {"content": "{}", "tokens_used": 2, "input_tokens": 1, "model": "m",
                "provider": "p", "cost_usd": 0.0, "success": True}

    monkeypatch.setattr(mod, "generate_llm_response", _faux)
    monkeypatch.setattr(mod, "LLM_SERVICE_AVAILABLE", True)
    agent = getattr(mod, classe)()
    monkeypatch.setattr(agent, "_get_rag_context", lambda *a, **k: "", raising=False)
    agent.run({"mode": mode, "input_content": _json.dumps({"architecture": {}, "project": {}}),
               "execution_id": 0, "project_id": 0})
    assert vus and vus[0] >= 64000, vus


def _redacteur(monkeypatch, stop_reason):
    from app.services import sds_section_writer, llm_service
    appels = []

    async def _faux(prompt, agent_type="worker", system_prompt=None, **kw):
        appels.append(prompt)
        return {"success": True, "content": "UC …", "tokens_used": 3, "input_tokens": 1,
                "output_tokens": 2, "stop_reason": stop_reason, "model": "m", "provider": "p"}

    monkeypatch.setattr(llm_service, "generate_llm_response_async", _faux)
    monkeypatch.setattr(sds_section_writer, "log_llm_interaction", lambda **kw: None)
    return sds_section_writer, appels


def test_redacteur_sds_57_cas_d_usage_decoupes_a_l_avance(monkeypatch):
    """Exécution 196 : 57 UC en lots de 50 ; le lot de 50 a été coupé à 32 000 (17:47)."""
    w, appels = _redacteur(monkeypatch, "end_turn")
    asyncio.run(w.generate_uc_section_batched([{"id": f"UC-{i}"} for i in range(57)], execution_id=196))
    assert len(appels) == 3  # 20 + 20 + 17


def test_redacteur_sds_un_lot_coupe_arrete(monkeypatch):
    w, _ = _redacteur(monkeypatch, "max_tokens")
    with pytest.raises(troncature.SortieTronqueeError):
        asyncio.run(w.generate_uc_section_batched([{"id": "UC-1"}], execution_id=196))
