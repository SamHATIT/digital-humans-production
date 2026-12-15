"""Mission packs / estimation / rubrique d'Elena (14/12/2026), §2 — estimation Opus mesurée (GL-22).

Défaut (décision de Sam du 14/12, 18 h 19 ; rapport barème §3) : le montant proposé au consentement
compte 7 appels de Marcus (7 × 384 = 2 688 crédits au nouveau barème), alors qu'Opus sert aussi
Sophie, Olivia et Emma selon le palier et le profil. Sur la 199 : 6 479 crédits Opus consommés au
nouveau barème (6 suppléments acceptés dans le fil, puis repli Sonnet au plafond).

Formule (mesure : docs/missions/preuves-packs/mesure_opus.py, rapport §2) : pour chaque agent du SDS
servi par le modèle à opt-in **selon le routage effectif** (profil, palier, routage par tâche), sa
part = les jetons qu'il a demandés sur la 199 (appels Opus + appels repliés sur Sonnet au plafond),
tarifés par ``model_pricing`` ; plus la réserve du juge (inchangée). Le repli Sonnet est estimé sur
les mêmes jetons au tarif du repli.

Aucun appel réseau : client Anthropic remplacé (fixture `client` des tests Arvelle).
"""
from __future__ import annotations

import pytest

from app.models.credit import ModelPricing, TierConfig
from app.services import consentement_opus_service as consentement
from app.services.llm_router_service import LLMRouterService
from tests.test_arvelle_1_juge_routeur import OPUS, SONNET, client  # noqa: F401 (fixture)



@pytest.fixture
def bareme_032(db_session):
    """Tarifs de la migration 032 (nouveau barème)."""
    db_session.add_all([
        TierConfig(tier_name="pro", monthly_credits=15000, daily_credits_cap=None,
                   price_eur_monthly=79, description="pro"),
        TierConfig(tier_name="team", monthly_credits=100000, daily_credits_cap=None,
                   price_eur_monthly=299, description="team"),
        ModelPricing(model_name=OPUS, credits_per_1k_input=2, credits_per_1k_output=10,
                     credits_per_1k_cache_read=0.1, credits_per_1k_cache_write_5m=2.5,
                     credits_per_1k_cache_write_1h=4,
                     allowed_tiers="pro,team", requires_opt_in=True, is_active=True),
        ModelPricing(model_name=SONNET, credits_per_1k_input=1, credits_per_1k_output=5,
                     credits_per_1k_cache_read=0.05, credits_per_1k_cache_write_5m=1.25,
                     credits_per_1k_cache_write_1h=2,
                     allowed_tiers="pro,team", requires_opt_in=False, is_active=True),
    ])
    db_session.commit()


@pytest.fixture
def porte_active(monkeypatch):
    monkeypatch.setenv("DH_PORTE_QUALITE", "on")


def _estimer(db_session, palier):
    return consentement.estimer(db_session, palier, router=LLMRouterService(profile="cloud"))


# 15/12/2026 (consentement en deux temps, décision de Sam du 15/12, 8 h 19) : la formule forfaitaire
# du 14/12 (jetons des quatre agents sur la 199, au lancement) est remplacée. Les tests qui la
# portaient (Team quatre agents, Pro Marcus seul, cas de la 199, repli sur les mêmes jetons, version
# v3) sont retirés ; leurs équivalents en deux temps sont dans tests/test_deux_temps_1_consentement.py.


def test_free_aucun_consentement(db_session, bareme_032, client, porte_active):
    est = _estimer(db_session, "free")
    assert not est.requis and est.credits_estimes == 0


def test_wbs_route_sur_opus_refuse_explicitement(db_session, bareme_032, client, porte_active):
    """Les parts mesurées excluent le WBS (routé sur Sonnet par tâche). Si le routage par tâche
    l'envoyait sur Opus, l'estimation le sous-compterait : elle refuse au lieu de deviner."""
    import copy
    routeur = LLMRouterService(profile="cloud")
    routeur.config = copy.deepcopy(routeur.config)   # pas de fuite vers les autres tests
    routeur.config["routage_par_tache"]["marcus/wbs"]["fournisseur"] = "anthropic/claude-opus"
    with pytest.raises(consentement.ConsentementOpusConfigError, match="WBS"):
        consentement.estimer(db_session, "team", router=routeur)
