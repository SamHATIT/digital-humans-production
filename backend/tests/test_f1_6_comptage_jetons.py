"""Mission F1 (05/12/2026) — F1.6 : `llm_interactions.tokens_output` exact.

Constat (essai du 05/12, n° 11) : la ligne 2370 (WBS de Marcus) porte
`tokens_output = 269 181` pour une réponse coupée à 64 000. Mesure :
`tokens_input = 205 181` et 205 181 + 64 000 = 269 181 — les agents passaient
`tokens_used` (entrée + sortie, `_response_to_dict`) comme `tokens_output`.
Le règlement des crédits (`_credit_settle`) lit `response.tokens_out` : il
n'était pas touché ; seul le journal l'était (et tout ce qui le lit :
`/hitl/.../metrics`, études de coûts).
"""
import re
from pathlib import Path

import pytest

from app.services import llm_logger

RACINE = Path(__file__).resolve().parents[1]


class _SessionFactice:
    def __init__(self, capture):
        self.capture = capture

    def add(self, obj):
        self.capture.append(obj)

    def commit(self):
        for obj in self.capture:
            obj.id = 1

    def close(self):
        pass


@pytest.fixture
def capture(monkeypatch):
    lignes = []
    monkeypatch.setattr(llm_logger, "SessionLocal", lambda: _SessionFactice(lignes))
    monkeypatch.setattr(llm_logger, "DB_AVAILABLE", True)
    return lignes


def test_marcus_wbs_2370_le_journal_porte_les_64000_jetons_de_sortie(capture):
    from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
    agent = SolutionArchitectAgent.__new__(SolutionArchitectAgent)
    agent._log_interaction(
        mode="wbs", prompt="p", content="c", execution_id=196,
        input_tokens=205181, tokens_used=269181,
        model_used="claude-sonnet-5-5", provider_used="anthropic",
    )
    assert len(capture) == 1
    assert capture[0].tokens_input == 205181
    assert capture[0].tokens_output == 64000


def test_lucas_le_journal_porte_la_sortie(capture):
    from agents.roles.salesforce_trainer import TrainerAgent
    agent = TrainerAgent.__new__(TrainerAgent)
    agent._log_interaction(
        mode="sds_strategy", prompt="p", content="c", execution_id=196,
        input_tokens=10758, tokens_used=26758,
        model_used="claude-sonnet-5-5", provider_used="anthropic", execution_time=1.0,
    )
    assert capture[0].tokens_output == 16000


def test_total_incoherent_refuse_pas_devine(capture):
    """Règle 6 : un total inférieur à l'entrée n'est pas « corrigé » en silence."""
    llm_logger.log_llm_interaction(agent_id="x", prompt="p", tokens_input=100, tokens_total=40)
    assert capture[0].tokens_output is None
    assert "tokens_total" in (capture[0].error_message or "")


def test_controle_negatif_sortie_explicite_inchangee(capture):
    """`agents/base.py` passe déjà la vraie sortie : elle reste telle quelle."""
    llm_logger.log_llm_interaction(agent_id="x", prompt="p", tokens_input=100, tokens_output=40)
    assert capture[0].tokens_output == 40


def test_plus_aucun_agent_ne_journalise_le_total_comme_sortie():
    fautifs = []
    for f in sorted((RACINE / "agents").rglob("*.py")):
        for n, ligne in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"tokens_output\s*=\s*tokens_used\b", ligne):
                fautifs.append(f"{f.relative_to(RACINE)}:{n}")
    assert fautifs == [], fautifs


# ─────────────────────────────────────────────────────────────────────
# Rattachement à l'exécution — l'appel « research » de 17:47 (exécution 196)
# ─────────────────────────────────────────────────────────────────────
import asyncio

from app.services import llm_router_service as routeur_mod
from app.services.execution_context import poser_execution_courante, reprendre_execution_courante
from app.services.llm_router_service import LLMRequest, LLMResponse, LLMRouterService


def test_le_redacteur_du_sds_porte_l_execution_et_journalise(monkeypatch):
    """Constat n° 21 : un appel « research » (sds_section_writer) sans execution_id,
    absent de llm_interactions de l'exécution — non tracé, Opus refusé faute d'exécution."""
    from app.services import sds_section_writer, llm_service
    appels, journal = [], []

    async def _faux(prompt, agent_type="worker", system_prompt=None, **kw):
        appels.append(kw)
        return {"success": True, "content": "UC-001 …", "tokens_used": 150, "input_tokens": 100,
                "output_tokens": 50, "stop_reason": "end_turn", "model": "m", "provider": "p"}

    monkeypatch.setattr(llm_service, "generate_llm_response_async", _faux)
    monkeypatch.setattr(sds_section_writer, "log_llm_interaction", lambda **kw: journal.append(kw), raising=False)
    res = asyncio.run(sds_section_writer.generate_uc_section_batched(
        all_ucs=[{"id": "UC-001"}], project_name="P", execution_id=196))
    assert appels and appels[0].get("execution_id") == 196
    assert journal and journal[0]["execution_id"] == 196
    assert journal[0]["tokens_output"] == 50 and journal[0]["tokens_input"] == 100
    assert res["content"]


def _routeur_simule(monkeypatch):
    async def _faux_appel(self, request, provider_str):
        return LLMResponse(content="ok", provider=provider_str, model_id="m", tokens_in=1,
                           tokens_out=1, cost_usd=0.0, latency_ms=1, success=True)
    monkeypatch.setattr(LLMRouterService, "_call_provider", _faux_appel)
    monkeypatch.setattr(LLMRouterService, "_select_provider", lambda self, r: "gpu_local/x")
    monkeypatch.setattr(routeur_mod, "_router_instance", None, raising=False)
    return routeur_mod.get_llm_router()


def test_un_appel_sans_execution_pendant_une_execution_est_refuse(monkeypatch):
    routeur = _routeur_simule(monkeypatch)
    jeton = poser_execution_courante(196)
    try:
        with pytest.raises(routeur_mod.ExecutionNonRattacheeError):
            asyncio.run(routeur.complete(LLMRequest(prompt="x", agent_type="research", sans_compte=True)))
        with pytest.raises(routeur_mod.ExecutionNonRattacheeError):
            asyncio.run(routeur.complete(LLMRequest(prompt="x", agent_type="research", sans_compte=True,
                                                    execution_id=195)))
    finally:
        reprendre_execution_courante(jeton)


def test_controle_negatif_hors_execution_ou_execution_juste(monkeypatch):
    routeur = _routeur_simule(monkeypatch)
    r = asyncio.run(routeur.complete(LLMRequest(prompt="x", agent_type="research", sans_compte=True)))
    assert r.success
    jeton = poser_execution_courante(196)
    try:
        r = asyncio.run(routeur.complete(LLMRequest(prompt="x", agent_type="research", sans_compte=True,
                                                    execution_id=196)))
        assert r.success
    finally:
        reprendre_execution_courante(jeton)
