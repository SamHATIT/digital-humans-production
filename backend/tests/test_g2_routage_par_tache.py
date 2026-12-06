"""
Mission G / G2 — routage par tâche : `marcus/wbs` sur Bolt quel que soit le profil, par la
configuration (`routage_par_tache` de config/llm_routing.yaml), sans code propre au modèle.

Décision de Sam (06/12) : « je préfère lent et bien » ; le modèle du WBS doit pouvoir changer
(serveur RTX plus tard) sans toucher au code. Règle 6 : une clé inconnue est refusée au
démarrage ; un échec du fournisseur de la tâche n'est jamais rattrapé en silence — sans repli
déclaré il remonte tel quel, avec un repli déclaré il est annoncé.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import yaml

from app.models.credit import ModelPricing
from app.services.llm_router_service import LLMRequest, LLMResponse, LLMRouterService
from tests.test_vague2_c_gl22_consentement_opus import (  # noqa: F401 (fixtures)
    _compte, _degrades, _execution, socle, transport)

CONFIG = Path(__file__).resolve().parent.parent / "config" / "llm_routing.yaml"
BOLT = "gpu_nemotron/nemotron"


def _req(agent="architect", tache=None, palier=None, **kw):
    return LLMRequest(prompt="x", agent_type=agent, tache=tache, subscription_tier=palier, **kw)


@pytest.mark.parametrize("profil", ["cloud", "freemium", "on-premise", "test_gpu_complet"])
@pytest.mark.parametrize("palier", [None, "free", "pro", "team"])
def test_wbs_de_marcus_sur_bolt_quel_que_soit_le_profil_et_le_palier(profil, palier):
    r = LLMRouterService(profile=profil)
    assert r._select_provider(_req(tache="wbs", palier=palier)) == BOLT
    # Les alias de Marcus désignent la même tâche.
    assert r._select_provider(_req(agent="marcus", tache="wbs", palier=palier)) == BOLT


def test_sans_tache_ou_autre_tache_le_profil_decide():
    r = LLMRouterService(profile="cloud")
    assert r._select_provider(_req(palier="team")) == "anthropic/claude-opus"
    assert r._select_provider(_req(tache="design", palier="team")) == "anthropic/claude-opus"
    # Le WBS d'un autre agent n'est pas celui de Marcus.
    assert r._select_provider(_req(agent="pm", tache="wbs", palier="team")) == "anthropic/claude-opus"


def _config_avec(tmp_path, routage):
    conf = yaml.safe_load(CONFIG.read_text())
    conf["routage_par_tache"] = routage
    p = tmp_path / "routage.yaml"
    p.write_text(yaml.safe_dump(conf, allow_unicode=True))
    return str(p)


@pytest.mark.parametrize("routage, motif", [
    ({"inconnu/wbs": {"fournisseur": BOLT}}, "inconnu"),
    ({"marcus/wbs": {"fournisseur": "gpu_absent/rien"}}, "gpu_absent"),
    ({"marcus/wbs": {"fournisseur": BOLT, "repli": "gpu_absent/rien"}}, "gpu_absent"),
    ({"marcus/wbs": {"fournisseur": BOLT, "modele": "x"}}, "modele"),
    ({"marcus": {"fournisseur": BOLT}}, "agent/tâche"),
])
def test_cle_ou_valeur_inconnue_refusee_au_demarrage(tmp_path, routage, motif):
    with pytest.raises(ValueError, match=motif):
        LLMRouterService(config_path=_config_avec(tmp_path, routage), profile="cloud")


@pytest.fixture
def tarif_bolt(db_session, socle, transport, monkeypatch):
    # Le transport du GL-22 lit les model_id dans `providers.<nom>` ; Bolt est déclaré sous
    # `gpu_local` (fournisseur enregistré sous le nom gpu_nemotron) : son id est posé ici.
    precedent = LLMRouterService._get_model_id
    monkeypatch.setattr(LLMRouterService, "_get_model_id",
                        lambda self, p: "nemotron-bolt" if p == BOLT else precedent(self, p))
    db_session.add(ModelPricing(model_name="nemotron-bolt", credits_per_1k_input=0.2,
                                credits_per_1k_output=1.0, allowed_tiers="free,pro,team",
                                requires_opt_in=False, is_active=True))
    db_session.commit()


def test_wbs_part_sur_bolt_en_profil_cloud_et_est_debite_a_l_execution(db_session, tarif_bolt, transport):
    u = _compte(db_session)
    e = _execution(db_session, u)
    r = asyncio.run(LLMRouterService(profile="cloud").complete(_req(
        tache="wbs", palier="pro", max_tokens=1000, user_id=u.id, execution_id=e.id)))
    assert r.success and transport == [BOLT]
    assert "opus_repli_sonnet" not in _degrades(db_session, e)


def _echec(monkeypatch, appels):
    async def _faux(self, request, provider_str):
        appels.append(provider_str)
        return LLMResponse(content="", provider=provider_str, model_id=provider_str, tokens_in=0,
                           tokens_out=0, cost_usd=0.0, latency_ms=1, success=False,
                           error="Bolt injoignable")
    monkeypatch.setattr(LLMRouterService, "_call_provider", _faux)


def test_echec_sans_repli_declare_remonte_tel_quel(db_session, tarif_bolt, transport, monkeypatch):
    u = _compte(db_session)
    e = _execution(db_session, u)
    appels = []
    _echec(monkeypatch, appels)
    r = asyncio.run(LLMRouterService(profile="cloud").complete(_req(
        tache="wbs", palier="pro", max_tokens=1000, user_id=u.id, execution_id=e.id)))
    assert not r.success and "Bolt injoignable" in (r.error or "")
    assert appels == [BOLT], f"aucun autre fournisseur ne doit être essayé : {appels}"


def test_repli_declare_est_annonce(db_session, tarif_bolt, transport, monkeypatch, tmp_path):
    u = _compte(db_session)
    e = _execution(db_session, u)
    appels = []

    async def _faux(self, request, provider_str):
        appels.append(provider_str)
        ok = provider_str != BOLT
        return LLMResponse(content="ok" if ok else "", provider=provider_str, model_id=provider_str,
                           tokens_in=10, tokens_out=10, cost_usd=0.0, latency_ms=1, success=ok,
                           error=None if ok else "Bolt injoignable")
    monkeypatch.setattr(LLMRouterService, "_call_provider", _faux)
    chemin = _config_avec(tmp_path, {"marcus/wbs": {"fournisseur": BOLT, "repli": "anthropic/claude-sonnet"}})
    routeur = LLMRouterService(config_path=chemin, profile="cloud")
    routeur.providers.setdefault("anthropic", {"models": {"claude-sonnet": {}}})
    r = asyncio.run(routeur.complete(_req(tache="wbs", palier="pro", max_tokens=1000, user_id=u.id,
                                          execution_id=e.id)))
    assert r.success and appels == [BOLT, "anthropic/claude-sonnet"]
    assert r.avis_repli and "marcus/wbs" in r.avis_repli and "Bolt injoignable" in r.avis_repli
    assert "repli_tache" in _degrades(db_session, e)
