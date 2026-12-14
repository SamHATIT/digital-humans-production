"""Jetons du cache Anthropic : comptes dans le cout et persistes (15/11/2026).

`usage.input_tokens` exclut les jetons lus/ecrits en cache : ils etaient
absents du cout USD et de toute table, le gain du cache etait invisible.
"""
from app.services.llm_router_service import LLMRouterService


def _routeur():
    r = LLMRouterService.__new__(LLMRouterService)
    r._resoudre_tarif = lambda provider: {"input": 3.0, "output": 15.0}
    return r


def test_le_cout_compte_lecture_et_ecriture_du_cache():
    r = _routeur()
    sans = r._calculate_cost("anthropic/claude-sonnet", 1000, 0)
    avec = r._calculate_cost("anthropic/claude-sonnet", 1000, 0, cache_read=100_000, cache_create=10_000)
    # 1000 + 10000*1,25 + 100000*0,10 = 23 500 jetons d'entree equivalents a 3 $/M
    assert round(avec, 6) == round(23_500 / 1_000_000 * 3.0, 6)
    assert avec > sans


def test_controle_negatif_sans_cache_le_cout_est_inchange():
    r = _routeur()
    assert r._calculate_cost("anthropic/claude-sonnet", 2000, 500) == round(2000 / 1e6 * 3 + 500 / 1e6 * 15, 6)


def test_le_reglement_persiste_les_jetons_du_cache(db_session):
    from app.models.credit import CreditBalance, CreditTransaction, ModelPricing, TierConfig
    from app.models.user import User
    from app.services.credit_service import CreditService
    u = User(email="cache@example.com", name="C", hashed_password="x", subscription_tier="pro")
    db_session.add_all([u, TierConfig(tier_name="pro", monthly_credits=15000, daily_credits_cap=None,
                                      price_eur_monthly=79, description="pro"),
                        ModelPricing(model_name="claude-sonnet-5-5", credits_per_1k_input=1.0,
                                     credits_per_1k_output=5.0, credits_per_1k_cache_read=0.05,
                                     credits_per_1k_cache_write_5m=1.25, credits_per_1k_cache_write_1h=2,
                                     allowed_tiers="pro,team",
                                     requires_opt_in=False, is_active=True)])
    db_session.commit()
    service = CreditService(db_session)
    resa = service.reserve(user_id=u.id, model="claude-sonnet-5-5", max_tokens=1000)
    tx = service.settle(reservation_id=resa.id, tokens_in=500, tokens_out=200, model="claude-sonnet-5-5",
                        cache_read_tokens=40_000, cache_creation_tokens=3_000, cache_creation_1h_tokens=0)
    lu = db_session.get(CreditTransaction, tx.id)
    assert lu.cache_read_tokens == 40_000 and lu.cache_creation_tokens == 3_000


def test_les_credits_factures_comptent_le_cache():
    """15/11/2026 — decision Sam : le client paie les jetons du cache comme le reste.
    14/12/2026 (barème aligné) : au tarif du modèle (Sonnet 5.5 : lecture 0,05, écriture 5 min 1,25,
    1 h 2 pour 1 000 jetons) au lieu des multiplicateurs uniques x1,25 / x0,10."""
    from types import SimpleNamespace
    from app.services.credit_service import _credits_for_tokens
    tarif = SimpleNamespace(credits_per_1k_input=1.0, credits_per_1k_output=5.0,
                            credits_per_1k_cache_read=0.05, credits_per_1k_cache_write_5m=1.25,
                            credits_per_1k_cache_write_1h=2.0)
    sans = _credits_for_tokens(tarif, 1000, 1000)                      # 1 + 5 = 6
    avec = _credits_for_tokens(tarif, 1000, 1000, cache_read=10_000, cache_creation=8_000,
                               cache_creation_1h=0)
    # 1 + 5 + 10 000 x 0,05 / 1000 + 8 000 x 1,25 / 1000 = 6 + 0,5 + 10 = 16,5 -> 17
    assert sans == 6 and avec == 17


def test_le_reglement_debite_le_cache(db_session):
    from app.models.credit import ModelPricing, TierConfig
    from app.models.user import User
    from app.services.credit_service import CreditService
    u = User(email="cache2@example.com", name="C", hashed_password="x", subscription_tier="pro")
    db_session.add_all([u, TierConfig(tier_name="pro", monthly_credits=15000, daily_credits_cap=None,
                                      price_eur_monthly=79, description="pro"),
                        ModelPricing(model_name="claude-sonnet-5-5", credits_per_1k_input=1.0,
                                     credits_per_1k_output=5.0, credits_per_1k_cache_read=0.05,
                                     credits_per_1k_cache_write_5m=1.25, credits_per_1k_cache_write_1h=2,
                                     allowed_tiers="pro,team",
                                     requires_opt_in=False, is_active=True)])
    db_session.commit()
    s = CreditService(db_session)
    resa = s.reserve(user_id=u.id, model="claude-sonnet-5-5", max_tokens=1000)
    tx = s.settle(reservation_id=resa.id, tokens_in=1000, tokens_out=1000, model="claude-sonnet-5-5",
                  cache_read_tokens=10_000, cache_creation_tokens=8_000, cache_creation_1h_tokens=0)
    assert tx.credits_consumed == 17
