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
from app.services.credit_service import _credits_for_tokens
from app.services.llm_router_service import LLMRouterService
from tests.test_arvelle_1_juge_routeur import OPUS, SONNET, client  # noqa: F401 (fixture)

#: Mesuré (mesure_opus.json), nouveau barème : Opus servi sur la 199, et demande (Opus + repliés).
OPUS_SERVI_199 = 6_479
DEMANDE_199 = {"sophie": 110, "olivia": 1_082, "emma": 2_359, "marcus": 3_523}
ANCIEN_MONTANT_HORS_JUGE = 2_688   # 7 × 384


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


def _part(db_session, modele, agent):
    j = consentement.JETONS_MESURES[agent]
    return _credits_for_tokens(db_session.get(ModelPricing, modele), j.entree, j.sortie,
                               cache_read=j.lus, cache_creation=j.ecrits, cache_creation_1h=0)


def test_team_les_quatre_agents_opus_sont_comptes(db_session, bareme_032, client, porte_active):
    est = _estimer(db_session, "team")
    assert est.requis and est.modele == OPUS and est.modele_repli == SONNET
    assert est.agents_opus == ["sophie", "olivia", "emma", "marcus"]
    assert est.parts_agents == {a: _part(db_session, OPUS, a) for a in est.agents_opus}
    assert est.credits_agents_estimes == sum(est.parts_agents.values())
    assert est.credits_estimes == est.credits_agents_estimes + est.credits_reserve_juge
    assert est.credits_reserve_juge > 0


def test_pro_seul_marcus_est_compte(db_session, bareme_032, client, porte_active):
    """Contrôle négatif du routage : sur Pro, Sophie, Olivia et Emma sont sur Sonnet (tier_overrides)."""
    est = _estimer(db_session, "pro")
    assert est.requis
    assert est.agents_opus == ["marcus"]
    assert est.credits_agents_estimes == _part(db_session, OPUS, "marcus")


def test_free_aucun_consentement(db_session, bareme_032, client, porte_active):
    est = _estimer(db_session, "free")
    assert not est.requis and est.credits_estimes == 0


def test_cas_199_couvert_sans_gonfler(db_session, bareme_032, client, porte_active):
    """La 199 (Team) : l'estimation couvre l'Opus servi et la demande mesurée, agent par agent ;
    l'ancien montant (7 appels de Marcus) ne couvrait même pas Marcus."""
    est = _estimer(db_session, "team")
    assert est.credits_agents_estimes >= OPUS_SERVI_199
    for agent, mesure in DEMANDE_199.items():
        # arrondi au crédit par appel dans la mesure (16 appels d'Olivia), par agent ici
        assert mesure - 16 <= est.parts_agents[agent] <= mesure, agent
    assert est.credits_agents_estimes <= sum(DEMANDE_199.values())   # pas de marge ajoutée
    assert ANCIEN_MONTANT_HORS_JUGE < DEMANDE_199["marcus"]


def test_repli_estime_sur_les_memes_jetons(db_session, bareme_032, client, porte_active):
    est = _estimer(db_session, "team")
    assert est.credits_repli_estimes == sum(_part(db_session, SONNET, a) for a in est.agents_opus)
    assert est.credits_repli_estimes < est.credits_agents_estimes


def test_wbs_route_sur_opus_refuse_explicitement(db_session, bareme_032, client, porte_active):
    """Les parts mesurées excluent le WBS (routé sur Sonnet par tâche). Si le routage par tâche
    l'envoyait sur Opus, l'estimation le sous-compterait : elle refuse au lieu de deviner."""
    import copy
    routeur = LLMRouterService(profile="cloud")
    routeur.config = copy.deepcopy(routeur.config)   # pas de fuite vers les autres tests
    routeur.config["routage_par_tache"]["marcus/wbs"]["fournisseur"] = "anthropic/claude-opus"
    with pytest.raises(consentement.ConsentementOpusConfigError, match="WBS"):
        consentement.estimer(db_session, "team", router=routeur)


def test_version_du_texte_v3():
    assert consentement.TEXTE_VERSION == "gl22-v3-20261214"
