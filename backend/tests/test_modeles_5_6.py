"""Bascule Opus 5.5 → 5.6 et Sonnet 5.5 → 5.6 (décision de Sam du 23/12/2026, 9 h 22).

Vérifié avant (GET /v1/models avec la clé du studio, 23/12) : claude-opus-5-6 et claude-sonnet-5-6
répondent 200, créés le 21/12/2026. Même prix par jeton que les 5.5 (guide de migration d'Anthropic).

Décisions : effort laissé au défaut d'Anthropic (aucun ``output_config`` envoyé, comme aujourd'hui) ;
rétention de 30 jours d'Opus 5.6 acceptée ; montants du consentement à recaler après la première
exécution en 5.6.

Ce que la 5.6 refuse (400, guides de migration d'Anthropic) : ``temperature`` / ``top_p`` / ``top_k``,
``thinking`` autre qu'adaptatif, ``tool_choice`` ``any`` ou ``tool``, une réponse pré-remplie (dernier
message ``assistant``). Les requêtes réellement construites par le routeur sont capturées ici.
"""
from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

import pytest
import yaml

from app.services.llm_router_service import LLMRequest, LECTURE_CACHE_X_PAR_MODELE
from tests.test_ui_lot_b2_requetes_pipeline_reference import PROMPT, SYSTEME_LONG, _ClientAnthropic, _routeur

RACINE = Path(__file__).resolve().parents[1]
CONF = yaml.safe_load((RACINE / "config" / "llm_routing.yaml").read_text(encoding="utf-8"))
MODELES = CONF["providers"]["anthropic"]["models"]


def _routeur_reel(monkeypatch, client):
    """Le faux transport du lot B2, avec les modèles Anthropic du VRAI llm_routing.yaml."""
    r = _routeur(monkeypatch, client)
    r.providers = dict(r.providers, anthropic=CONF["providers"]["anthropic"])
    r.config = dict(r.config, providers=CONF["providers"])
    return r


def test_le_routage_sert_opus_et_sonnet_5_6():
    assert MODELES["claude-opus"]["model_id"] == "claude-opus-5-6"
    assert MODELES["claude-sonnet"]["model_id"] == "claude-sonnet-5-6"
    # Rien d'autre ne bouge : Haiku reste tel quel, les drapeaux de capacité sont gardés.
    assert MODELES["claude-opus"]["supports_temperature"] is False
    assert MODELES["claude-sonnet"]["supports_temperature"] is False


def _migration_039():
    chemin = RACINE / "alembic" / "versions" / "039_modeles_5_6.py"
    spec = importlib.util.spec_from_file_location("m039", chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_migration_039_suit_038_et_reprend_les_tarifs_5_5():
    m = _migration_039()
    assert (m.revision, m.down_revision) == ("039_modeles_5_6", "038_porte_cas_usage")
    assert dict(m.MODELES) == {"claude-opus-5-6": "claude-opus-5-5", "claude-sonnet-5-6": "claude-sonnet-5-5"}
    # Les colonnes de cache (barème 032) sont copiées, pas seulement l'entrée et la sortie.
    for colonne in ("credits_per_1k_cache_read", "credits_per_1k_cache_write_5m", "credits_per_1k_cache_write_1h",
                    "requires_opt_in", "allowed_tiers"):
        assert colonne in m.COLONNES


@pytest.mark.parametrize("modele", ["claude-opus-5-6", "claude-sonnet-5-6"])
def test_lecture_du_cache_des_5_6_au_tarif_de_la_grille(modele):
    """Grille d'Anthropic : la lecture du cache coûte 5 % de l'entrée sur Opus et Sonnet 5.6 comme 5.5.
    Absent de la table, le modèle tomberait sur le défaut (10 %), dit au journal."""
    assert LECTURE_CACHE_X_PAR_MODELE[modele] == 0.05


def test_le_juge_suit_l_opus_du_routage_sans_reglage(monkeypatch):
    """Avant : « claude-opus-5-5 » en dur ; après la bascule du YAML, le juge aurait refusé de juger."""
    from app.services import porte_qualite_sds
    monkeypatch.delenv("DH_PORTE_QUALITE_MODELE", raising=False)
    r = _routeur_reel(monkeypatch, _ClientAnthropic())
    assert porte_qualite_sds.fournisseur_du_juge(r) == "anthropic/claude-opus"


def test_controle_negatif_juge_regle_sur_un_modele_inconnu(monkeypatch):
    from app.services import porte_qualite_sds
    monkeypatch.setenv("DH_PORTE_QUALITE_MODELE", "claude-opus-9-9")
    r = _routeur_reel(monkeypatch, _ClientAnthropic())
    with pytest.raises(RuntimeError, match="claude-opus-9-9"):
        porte_qualite_sds.fournisseur_du_juge(r)


@pytest.mark.parametrize("alias,attendu", [("claude-opus", "claude-opus-5-6"), ("claude-sonnet", "claude-sonnet-5-6")])
def test_la_requete_envoyee_a_la_5_6_n_a_rien_de_ce_qu_elle_refuse(monkeypatch, alias, attendu):
    client = _ClientAnthropic()
    r = _routeur_reel(monkeypatch, client)
    req = LLMRequest(prompt=PROMPT, agent_type="architect", system_prompt=SYSTEME_LONG, max_tokens=8000,
                     temperature=0.4, user_id=1, cache_system=True)
    model_id = r.providers["anthropic"]["models"][alias]["model_id"]
    rep = asyncio.run(r._call_anthropic(req, model_id, f"anthropic/{alias}"))
    assert rep.success, rep.error
    (kw,) = client.appels
    assert kw["model"] == attendu
    for refuse in ("temperature", "top_p", "top_k", "thinking", "output_config"):
        assert refuse not in kw, refuse          # effort : défaut d'Anthropic (décision de Sam)
    assert kw["messages"][-1]["role"] == "user"  # pas de réponse pré-remplie
    assert kw.get("tool_choice", {"type": "auto"})["type"] in ("auto", "none")
