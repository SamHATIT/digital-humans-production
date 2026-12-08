"""
Mission G / G2 — routage par tâche : `marcus/wbs` sur le fournisseur que déclare la
configuration (`routage_par_tache` de config/llm_routing.yaml) quel que soit le profil, sans code
propre au modèle.

Décision de Sam du 08/12 (durable) : le WBS part sur Sonnet (« sur Bolt c'est beaucoup trop
lent »), config `4f8f544`. Les tests lisent le fournisseur déclaré dans la config ; un test fixe la
décision elle-même, et des contrôles négatifs prouvent que c'est la règle de tâche qui décide
(règle pointée ailleurs → l'autre fournisseur ; règle retirée → le profil reprend la main).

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
SONNET = "anthropic/claude-sonnet"
#: Fournisseur déclaré pour le WBS de Marcus dans la config livrée.
DECLARE = yaml.safe_load(CONFIG.read_text())["routage_par_tache"]["marcus/wbs"]["fournisseur"]


def _req(agent="architect", tache=None, palier=None, **kw):
    return LLMRequest(prompt="x", agent_type=agent, tache=tache, subscription_tier=palier, **kw)


def test_la_decision_durable_est_dans_la_config():
    """Décision de Sam du 08/12 : WBS sur Sonnet, durable (et plus Bolt, décision du 06/12)."""
    assert DECLARE == SONNET


@pytest.mark.parametrize("profil", ["cloud", "freemium", "on-premise", "test_gpu_complet"])
@pytest.mark.parametrize("palier", [None, "free", "pro", "team"])
def test_wbs_de_marcus_sur_le_fournisseur_declare_quel_que_soit_le_profil_et_le_palier(
        profil, palier, tmp_path):
    r = LLMRouterService(profile=profil)
    assert r._select_provider(_req(tache="wbs", palier=palier)) == DECLARE
    # Les alias de Marcus désignent la même tâche.
    assert r._select_provider(_req(agent="marcus", tache="wbs", palier=palier)) == DECLARE
    # Contrôle négatif : la même règle pointée sur un autre fournisseur l'emporte aussi sur le
    # profil et le palier — c'est bien la règle qui décide, pas une coïncidence du profil.
    autre = LLMRouterService(config_path=_config_avec(tmp_path, {"marcus/wbs": {"fournisseur": BOLT}}),
                             profile=profil)
    assert autre._select_provider(_req(tache="wbs", palier=palier)) == BOLT


def test_sans_la_regle_le_profil_reprend_le_wbs(tmp_path):
    """Contrôle négatif : règle retirée, le WBS de Marcus suit le profil (Opus en cloud, palier
    team), donc ce n'est pas le profil qui le mettait sur le fournisseur déclaré."""
    r = LLMRouterService(config_path=_config_avec(tmp_path, {}), profile="cloud")
    assert r._select_provider(_req(tache="wbs", palier="team")) == "anthropic/claude-opus" != DECLARE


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


def test_wbs_part_sur_le_fournisseur_declare_en_profil_cloud(db_session, socle, transport):
    u = _compte(db_session)
    e = _execution(db_session, u)
    r = asyncio.run(LLMRouterService(profile="cloud").complete(_req(
        tache="wbs", palier="team", max_tokens=1000, user_id=u.id, execution_id=e.id)))
    # Palier team : sans la règle, le profil cloud servirait Opus (test ci-dessus).
    assert r.success and transport == [DECLARE]
    assert "opus_repli_sonnet" not in _degrades(db_session, e)


def test_wbs_routé_ailleurs_par_la_config_part_sur_bolt(db_session, tarif_bolt, transport, tmp_path):
    """Changer le fournisseur de la tâche se fait dans la config seule (serveur RTX plus tard)."""
    u = _compte(db_session)
    e = _execution(db_session, u)
    routeur = LLMRouterService(config_path=_config_avec(tmp_path, {"marcus/wbs": {"fournisseur": BOLT}}),
                               profile="cloud")
    r = asyncio.run(routeur.complete(_req(tache="wbs", palier="pro", max_tokens=1000, user_id=u.id,
                                          execution_id=e.id)))
    assert r.success and transport == [BOLT]


def _echec(monkeypatch, appels):
    async def _faux(self, request, provider_str):
        appels.append(provider_str)
        return LLMResponse(content="", provider=provider_str, model_id=provider_str, tokens_in=0,
                           tokens_out=0, cost_usd=0.0, latency_ms=1, success=False,
                           error="fournisseur injoignable")
    monkeypatch.setattr(LLMRouterService, "_call_provider", _faux)


def test_echec_sans_repli_declare_remonte_tel_quel(db_session, socle, transport, monkeypatch):
    """Profil freemium : sa chaîne de repli rejoue Sonnet sur Sonnet. Une tâche routée sans repli
    déclaré ne la suit pas : un seul essai, l'échec remonte tel quel."""
    assert (LLMRouterService(profile="freemium").config["profiles"]["freemium"]["fallback_chain"]
            .get(DECLARE)), "contrôle : la chaîne du profil déclare bien un repli pour ce fournisseur"
    u = _compte(db_session)
    e = _execution(db_session, u)
    appels = []
    _echec(monkeypatch, appels)
    r = asyncio.run(LLMRouterService(profile="freemium").complete(_req(
        tache="wbs", palier="pro", max_tokens=1000, user_id=u.id, execution_id=e.id)))
    assert not r.success and "injoignable" in (r.error or "")
    assert appels == [DECLARE], f"aucun autre fournisseur ne doit être essayé : {appels}"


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
