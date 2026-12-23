"""Correctifs du 11/12/2026 — B : prix des lectures de cache par modèle (rapport S7.3).

Défaut : `CACHE_LECTURE_X = 0.10` pour tous les modèles. Grille Anthropic « prompt caching »
(vérifiée par Claude le 11/12, fiche `MISSION_CORRECTIFS_AVANT_TEST_1112.md` §2) : lecture
0,1 × l'entrée en général, mais **0,05 ×** pour Opus 5.5 (4 $ → 0,20 $ / M) et Sonnet 5.5
(2 $ → 0,10 $ / M). Écritures inchangées : 1,25 × (5 min), 2 × (1 h).

Le routeur est construit sur la VRAIE configuration (`config/llm_routing.yaml`) : alias, model_id
et prix d'entrée sont ceux qu'utilise l'instance.
"""
import logging

import pytest

from app.services.llm_router_service import LLMRouterService

M = 1_000_000


@pytest.fixture(scope="module")
def routeur():
    return LLMRouterService()


@pytest.mark.parametrize("fournisseur, attendu", [
    ("anthropic/claude-sonnet", 0.10),        # alias → claude-sonnet-5-6 (23/12) : 2 $ × 0,05
    ("anthropic/claude-opus", 0.20),          # alias → claude-opus-5-6 (23/12) : 4 $ × 0,05
    ("anthropic/claude-sonnet-5-6", 0.10),    # forme versionnée, même tarif
    ("anthropic/claude-opus-5-6", 0.20),
])
def test_lecture_de_cache_au_prix_de_la_grille_opus_sonnet_5_5(routeur, fournisseur, attendu):
    assert routeur._calculate_cost(fournisseur, 0, 0, cache_read=M) == pytest.approx(attendu)


def test_appel_complet_sonnet_5_5(routeur):
    """Un appel du WBS de 198 (lot 2, mesuré le 09/12) : 31 269 entrée, 63 653 sortie, 5 577 lus.
    Grille : 31 269 × 2 $ + 5 577 × 0,10 $ + 63 653 × 10 $ (par M)."""
    attendu = (31_269 * 2.0 + 5_577 * 0.10 + 63_653 * 10.0) / M
    assert routeur._calculate_cost("anthropic/claude-sonnet", 31_269, 63_653, cache_read=5_577) \
        == pytest.approx(attendu, abs=1e-6)


def test_controle_negatif_un_modele_a_0_1_reste_a_0_1(routeur):
    """Haiku de la configuration (claude-haiku-4-5-20251001, 1 $ / M) : lecture à 0,1 ×."""
    assert routeur._get_model_id("anthropic/claude-haiku") == "claude-haiku-4-5-20251001"
    assert routeur._calculate_cost("anthropic/claude-haiku", 0, 0, cache_read=M) == pytest.approx(0.10)


def test_controle_negatif_les_ecritures_sont_inchangees(routeur):
    # 1 h : 2 × ; 5 min : 1,25 × — Sonnet 5.5 à 2 $ / M
    assert routeur._calculate_cost("anthropic/claude-sonnet", 0, 0, cache_create=M, ttl="1h") == pytest.approx(4.0)
    assert routeur._calculate_cost("anthropic/claude-sonnet", 0, 0, cache_create=M, ttl="5m") == pytest.approx(2.5)
    assert routeur._calculate_cost("anthropic/claude-sonnet", 0, 0, cache_create=M,
                                   cache_create_1h=M) == pytest.approx(4.0)


def test_modele_absent_de_la_table_defaut_dit_dans_le_journal(monkeypatch, caplog):
    """Règle 6 : pas de repli silencieux. Un modèle tarifé mais absent de la table des lectures
    prend 0,1 × (le cas général de la grille) et le journal le dit en nommant le modèle."""
    r = LLMRouterService.__new__(LLMRouterService)
    r.config = {"prompt_caching": {"ttl": "1h"}}
    r.providers = {"anthropic": {"models": {}}}
    r._resoudre_tarif = lambda provider: {"input": 1.0, "output": 0.0}
    with caplog.at_level(logging.WARNING, logger="app.services.llm_router_service"):
        cout = r._calculate_cost("anthropic/claude-inconnu-9", 0, 0, cache_read=M)
    assert cout == pytest.approx(0.10)
    messages = [rec.getMessage() for rec in caplog.records if rec.levelno >= logging.WARNING]
    assert any("claude-inconnu-9" in m and "0.1" in m for m in messages), messages


def test_controle_negatif_sans_lecture_de_cache_aucun_avertissement(caplog):
    r = LLMRouterService.__new__(LLMRouterService)
    r.config = {"prompt_caching": {"ttl": "1h"}}
    r.providers = {"anthropic": {"models": {}}}
    r._resoudre_tarif = lambda provider: {"input": 1.0, "output": 2.0}
    with caplog.at_level(logging.WARNING, logger="app.services.llm_router_service"):
        assert r._calculate_cost("anthropic/claude-inconnu-9", M, M) == pytest.approx(3.0)
    assert not [rec for rec in caplog.records if rec.levelno >= logging.WARNING]


def test_modele_local_cout_nul_sans_avertissement(routeur, caplog):
    with caplog.at_level(logging.WARNING, logger="app.services.llm_router_service"):
        assert routeur._calculate_cost("gpu_nemotron/nemotron", 10, 10, cache_read=M) == 0.0
    assert not [rec for rec in caplog.records if rec.levelno >= logging.WARNING]
