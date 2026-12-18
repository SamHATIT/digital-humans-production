"""UI adaptative, lot B2 — contrôle négatif : les requêtes du PIPELINE restent identiques à l'octet.

Le lot B2 apprend au routeur à envoyer un prompt système en deux blocs (partie fixe mise
en cache, partie variable non mise en cache) pour le chat d'exécution. Les appels du
pipeline ne passent pas de partie variable : ce qu'ils envoient aux fournisseurs ne doit
pas changer d'un octet.

La référence ``fixtures/ui_lot_b2_reference_requetes_pipeline.json`` a été capturée sur le
code d'AVANT le lot (``LOTB2_ECRIRE_REFERENCE=1``, sur ``6023564``), pas recopiée du code
modifié. Seule retouche depuis : l'entrée `generate_llm_response` / `pm` porte le bloc
PLATFORM STATE `short` (mission org/version et portées, 18/12/2026 : Sophie n'en recevait aucun,
`pm` n'étant pas dans les portées ; une seule entrée modifiée, vérifiée par diff). Ce qui est capturé, pour chaque fournisseur, c'est la requête effectivement
construite (kwargs de ``messages.stream`` pour Anthropic, corps JSON pour vLLM/Bolt,
Ollama et OpenAI), et les kwargs que ``generate_llm_response`` passe au routeur.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import os
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.services.llm_router_service import LLMRequest, LLMRouterService, ProviderType

REFERENCE = Path(__file__).parent / "fixtures" / "ui_lot_b2_reference_requetes_pipeline.json"

SYSTEME_LONG = ("Tu es Marcus, architecte Salesforce. " * 140).strip()  # > 4096 caractères
SYSTEME_COURT = "Tu es Diego, développeur Apex."
PROMPT = "Rédige la section modèle de données du SDS."

# Champs de LLMRequest avant le lot B2 : la comparaison de la requête construite par
# generate() porte sur eux (un champ ajouté par le lot, à None, n'est pas un envoi).
CHAMPS_REQUETE_AVANT = [
    "prompt", "task_type", "system_prompt", "max_tokens", "temperature", "force_provider",
    "agent_type", "project_id", "execution_id", "user_id", "sans_compte",
    "subscription_tier", "cache_system", "metadata",
]


# --------------------------------------------------------------------------
# Faux transports
# --------------------------------------------------------------------------

class _FluxAnthropic:
    def __init__(self, capture, kwargs):
        capture.append(kwargs)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def __aiter__(self):
        # 09/12 (suite parallélisme SDS) : le routeur lit les événements du flux, plus `text_stream`.
        async def _gen():
            yield SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text="ok"))
        return _gen()

    async def get_final_message(self):
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="ok")],
            usage=SimpleNamespace(input_tokens=10, output_tokens=2,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0),
            stop_reason="end_turn",
        )


class _ClientAnthropic:
    def __init__(self):
        self.appels: list[dict] = []
        self.messages = SimpleNamespace(stream=lambda **kw: _FluxAnthropic(self.appels, kw))


class _ClientOpenAI:
    def __init__(self):
        self.appels: list[dict] = []

        async def _create(**kw):
            self.appels.append(kw)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="ok"), finish_reason="stop")],
                usage=SimpleNamespace(prompt_tokens=3, completion_tokens=1),
            )
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=_create))


def _routeur(monkeypatch, client_anthropic=None):
    r = LLMRouterService.__new__(LLMRouterService)
    r.profile = "cloud"
    r.config = {
        "prompt_caching": {"subscription_tiers": ["pro", "team", "enterprise"],
                           "agent_tiers": ["orchestrator", "worker"]},
        "agent_tier_map": {"architect": "orchestrator", "apex": "worker"},
    }
    r.providers = {
        "anthropic": {"models": {
            "claude-opus": {"model_id": "claude-opus-5-5", "supports_temperature": False},
            "claude-haiku": {"model_id": "claude-haiku-4-5-20251001"},
        }},
        "gpu_nemotron": {
            "type": ProviderType.LOCAL, "base_url": "http://127.0.0.1:18084/v1", "timeout_seconds": 5,
            "models": {"nemotron": {"model_id": "nemotron-bolt", "reasoning": False}},
        },
        "local": {"base_url": "http://127.0.0.1:11434", "timeout": 5},
    }
    r.async_providers = {"openai": {"client": _ClientOpenAI()}}
    monkeypatch.setattr(r, "_client_async_par_boucle", lambda nom: client_anthropic)
    monkeypatch.setattr(r, "_cout_ou_zero_journalise", lambda *a, **k: 0.0)
    return r


def _httpx_capture(monkeypatch, reponse_json):
    envoye: list[dict] = []

    class _Rep:
        status_code = 200
        text = ""

        def raise_for_status(self):
            pass

        def json(self):
            return reponse_json

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, **k):
            envoye.append({"url": url, "json": json})
            return _Rep()

    monkeypatch.setattr(httpx, "AsyncClient", _Client)
    return envoye


# --------------------------------------------------------------------------
# Capture
# --------------------------------------------------------------------------

def _capturer(monkeypatch) -> dict:
    sorties: dict = {}

    # 1. Anthropic : kwargs de messages.stream (cache éligible, trop court, sans cache, sans système)
    cas_anthropic = {
        "opus_cache_eligible": dict(system_prompt=SYSTEME_LONG, cache_system=True, modele="claude-opus"),
        "opus_cache_trop_court": dict(system_prompt=SYSTEME_COURT, cache_system=True, modele="claude-opus"),
        "opus_sans_cache": dict(system_prompt=SYSTEME_LONG, cache_system=False, modele="claude-opus"),
        "haiku_sans_systeme": dict(system_prompt=None, cache_system=False, modele="claude-haiku"),
        "haiku_cache_eligible_temperature": dict(system_prompt=SYSTEME_LONG, cache_system=True,
                                                 modele="claude-haiku"),
    }
    for nom, c in cas_anthropic.items():
        client = _ClientAnthropic()
        r = _routeur(monkeypatch, client)
        req = LLMRequest(prompt=PROMPT, agent_type="architect", system_prompt=c["system_prompt"],
                         max_tokens=8000, temperature=0.4, user_id=1, cache_system=c["cache_system"])
        model_id = r.providers["anthropic"]["models"][c["modele"]]["model_id"]
        rep = asyncio.run(r._call_anthropic(req, model_id, f"anthropic/{c['modele']}"))
        assert rep.success, rep.error
        sorties[f"anthropic/{nom}"] = client.appels

    # 2. vLLM (Bolt) : corps JSON de /chat/completions
    envoye = _httpx_capture(monkeypatch, {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                                          "usage": {"prompt_tokens": 3, "completion_tokens": 1}})
    r = _routeur(monkeypatch)
    for nom, systeme in (("avec_systeme", SYSTEME_LONG), ("sans_systeme", None)):
        req = LLMRequest(prompt=PROMPT, agent_type="architect", system_prompt=systeme,
                         max_tokens=3000, temperature=0.7, user_id=1, cache_system=True)
        assert asyncio.run(r._call_gpu_local(req, "nemotron", "gpu_nemotron")).success
    sorties["gpu_local"] = envoye

    # 3. Ollama : corps JSON de /api/generate
    envoye = _httpx_capture(monkeypatch, {"response": "ok", "eval_count": 1, "prompt_eval_count": 3})
    r = _routeur(monkeypatch)
    req = LLMRequest(prompt=PROMPT, agent_type="apex", system_prompt=SYSTEME_COURT, max_tokens=500,
                     temperature=0.2, user_id=1)
    assert asyncio.run(r._call_ollama(req, "mistral")).success
    sorties["ollama"] = envoye

    # 4. OpenAI : kwargs de chat.completions.create
    r = _routeur(monkeypatch)
    req = LLMRequest(prompt=PROMPT, agent_type="apex", system_prompt=SYSTEME_COURT, max_tokens=500,
                     temperature=0.2, user_id=1)
    assert asyncio.run(r._call_openai(req, "gpt-4o", "openai/gpt-4o")).success
    sorties["openai"] = r.async_providers["openai"]["client"].appels

    # 5. generate() : la requête construite (décision de cache comprise)
    requetes: list[dict] = []
    r = _routeur(monkeypatch)

    def _complete_sync(req):
        d = dataclasses.asdict(req)
        requetes.append({k: d[k] for k in CHAMPS_REQUETE_AVANT})
        return SimpleNamespace(content="ok", model_id="m", provider="p", tokens_in=1, tokens_out=1,
                               cost_usd=0.0, latency_ms=1, success=True, error=None,
                               stop_reason="end_turn", continuations=0, avis_repli=None)

    monkeypatch.setattr(r, "complete_sync", _complete_sync)
    for agent, palier in (("architect", "team"), ("architect", "free"), ("apex", "pro"), ("apex", None)):
        kw = {"user_id": 1, "execution_id": 42, "project_id": 7}
        if palier:
            kw["subscription_tier"] = palier
        r.generate(prompt=PROMPT, agent_type=agent, system_prompt=SYSTEME_LONG, max_tokens=900,
                   temperature=0.3, **kw)
    sorties["generate"] = requetes

    # 6. generate_llm_response : kwargs passés au routeur (état de la plateforme compris)
    from app.services import llm_router_service, llm_service

    recus: list[dict] = []

    class _Routeur:
        def get_active_profile(self):
            return "cloud"

        def generate(self, **kw):
            recus.append(kw)
            return {"content": "ok", "success": True}

    monkeypatch.setattr(llm_router_service, "get_llm_router", lambda: _Routeur())
    monkeypatch.setattr(llm_service, "_log_llm_debug", lambda *a, **k: None)
    for agent in ("solution_architect", "pm", "apex_developer", "qa_tester"):
        llm_service.generate_llm_response(PROMPT, agent_type=agent, system_prompt=SYSTEME_COURT,
                                          max_tokens=1200, temperature=0.5, user_id=1,
                                          subscription_tier="team")
    sorties["generate_llm_response"] = recus
    return sorties


def test_requetes_du_pipeline_identiques_a_l_octet_a_la_reference(monkeypatch):
    sorties = _capturer(monkeypatch)
    brut = json.dumps(sorties, ensure_ascii=False, indent=1, sort_keys=True)
    if os.environ.get("LOTB2_ECRIRE_REFERENCE") == "1":
        REFERENCE.parent.mkdir(exist_ok=True)
        REFERENCE.write_text(brut, encoding="utf-8")
        pytest.skip("référence écrite (une seule fois, sur le code d'avant le lot B2)")
    attendu = REFERENCE.read_text(encoding="utf-8")
    assert json.loads(brut) == json.loads(attendu)
    # À l'octet : la sérialisation canonique est identique, pas seulement l'égalité des objets.
    assert brut.encode("utf-8") == attendu.encode("utf-8")
