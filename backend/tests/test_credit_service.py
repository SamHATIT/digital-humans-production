"""
Unit tests for CreditService — Phase 3.1.

These tests deliberately bypass the global ``conftest.py`` ``db_session``
fixture: that fixture runs ``Base.metadata.create_all`` on SQLite and fails
to compile pre-existing JSONB columns from unrelated models (pm_orchestration,
change_request, sds_version, …). Pre-existing issue, not introduced by A4.

We build our own SQLite in-memory engine and create only the 5 tables the
credits service needs (User + 4 credit tables).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.credit import (
    CreditBalance,
    CreditTransaction,
    ModelPricing,
    TierConfig,
)
from app.models.user import User
from app.services.credit_service import (
    CreditService,
    InsufficientCreditsError,
    ModelNotAllowedError,
    UnknownModelError,
    resolve_credit_tier,
)


# ---------------------------------------------------------------------------
# Helpers — seeded fixtures
# ---------------------------------------------------------------------------


def _seed_tiers(db) -> None:
    db.add_all(
        [
            TierConfig(
                tier_name="free",
                monthly_credits=0,
                daily_credits_cap=300,
                price_eur_monthly=0,
                description="free",
            ),
            TierConfig(
                tier_name="pro",
                monthly_credits=15000,
                daily_credits_cap=None,
                price_eur_monthly=79,
                description="pro",
            ),
            TierConfig(
                tier_name="team",
                monthly_credits=100000,
                daily_credits_cap=None,
                price_eur_monthly=1490,
                description="team",
            ),
        ]
    )
    db.commit()


def _seed_pricing(db) -> None:
    db.add_all(
        [
            ModelPricing(
                model_name="claude-haiku-4-5",
                credits_per_1k_input=0.300,
                credits_per_1k_output=1.500,
                allowed_tiers="free,pro,team",
                requires_opt_in=False,
                is_active=True,
            ),
            ModelPricing(
                model_name="claude-sonnet-4-6",
                credits_per_1k_input=1.000,
                credits_per_1k_output=5.000,
                allowed_tiers="pro,team",
                requires_opt_in=False,
                is_active=True,
            ),
            ModelPricing(
                model_name="claude-opus-4-7",
                credits_per_1k_input=5.000,
                credits_per_1k_output=25.000,
                allowed_tiers="team",
                requires_opt_in=True,
                is_active=True,
            ),
        ]
    )
    db.commit()


def _create_user(db, email: str, tier: str = "free") -> User:
    user = User(
        email=email,
        name=email.split("@")[0],
        hashed_password="x",
        is_active=True,
        subscription_tier=tier,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def seeded_db():
    """
    Isolated fixture for credits tests — builds a dedicated in-memory SQLite
    engine and creates only the 5 tables the credits service needs (User + 4
    credit tables). Bypasses the global conftest fixture which fails on
    pre-existing JSONB columns in other models. Pre-existing issue.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )
    # 14/12/2026 : packs de recharge — le service lit les achats et leurs imputations.
    from app.models.pack_credits import AchatCredits, ImputationPack
    for cls in (User, TierConfig, ModelPricing, CreditBalance, AchatCredits, CreditTransaction,
                ImputationPack):
        cls.__table__.create(bind=engine, checkfirst=True)

    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()
    try:
        _seed_tiers(db)
        _seed_pricing(db)
        yield db
    finally:
        db.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_resolve_credit_tier_maps_legacy_premium_to_team(seeded_db):
    # Premium (99 EUR, BUILD inclus) equivaut a Team : mapping de
    # credit_service._TIER_ALIAS et de la migration 009. 0 utilisateur
    # premium en prod le 03/09 (6 free, 1 pro, 1 team).
    user = _create_user(seeded_db, "premium@example.com", tier="premium")
    assert resolve_credit_tier(user) == "team"
    assert resolve_credit_tier(user) != "pro"


def test_resolve_credit_tier_maps_enterprise_to_team(seeded_db):
    user = _create_user(seeded_db, "ent@example.com", tier="enterprise")
    assert resolve_credit_tier(user) == "team"


def test_charge_sonnet_pro_user_ok(seeded_db):
    user = _create_user(seeded_db, "pro@example.com", tier="pro")
    service = CreditService(seeded_db)
    tx = service.charge(user.id, "claude-sonnet-4-6", tokens_in=2000, tokens_out=1000)
    # 2 * 1.0 + 1 * 5.0 = 7 credits
    assert tx.credits_consumed == 7
    balance = service.get_balance(user.id)
    assert balance["used_credits"] == 7
    assert balance["available"] == 15000 - 7


def test_charge_opus_free_user_raises_model_not_allowed(seeded_db):
    user = _create_user(seeded_db, "free@example.com", tier="free")
    service = CreditService(seeded_db)
    with pytest.raises(ModelNotAllowedError):
        service.charge(user.id, "claude-opus-4-7", tokens_in=1000, tokens_out=1000)


def test_charge_sonnet_free_user_raises_model_not_allowed(seeded_db):
    user = _create_user(seeded_db, "free@example.com", tier="free")
    service = CreditService(seeded_db)
    with pytest.raises(ModelNotAllowedError):
        service.charge(user.id, "claude-sonnet-4-6", tokens_in=500, tokens_out=500)


def test_charge_insufficient_credits_raises(seeded_db):
    user = _create_user(seeded_db, "lowbal@example.com", tier="premium")
    service = CreditService(seeded_db)
    # Drain the balance to almost 0
    balance = service._ensure_balance(user.id)
    balance.included_credits = 5
    seeded_db.commit()
    with pytest.raises(InsufficientCreditsError):
        service.charge(user.id, "claude-sonnet-4-6", tokens_in=10000, tokens_out=1000)


def test_charge_increments_used_credits(seeded_db):
    user = _create_user(seeded_db, "incr@example.com", tier="premium")
    service = CreditService(seeded_db)
    service.charge(user.id, "claude-sonnet-4-6", tokens_in=1000, tokens_out=1000)
    service.charge(user.id, "claude-sonnet-4-6", tokens_in=1000, tokens_out=1000)
    balance = seeded_db.query(CreditBalance).filter_by(user_id=user.id).one()
    # 1*1 + 1*5 = 6 credits each → 12 total
    assert balance.used_credits == 12


def test_charge_logs_transaction(seeded_db):
    user = _create_user(seeded_db, "log@example.com", tier="premium")
    service = CreditService(seeded_db)
    tx = service.charge(
        user.id,
        "claude-sonnet-4-6",
        tokens_in=500,
        tokens_out=500,
        execution_id=None,
        project_id=None,
        note="unit test",
    )
    rows = seeded_db.query(CreditTransaction).filter_by(user_id=user.id).all()
    assert len(rows) == 1
    assert rows[0].id == tx.id
    assert rows[0].transaction_type == "charge"
    assert rows[0].model_used == "claude-sonnet-4-6"
    assert rows[0].tokens_input == 500
    assert rows[0].tokens_output == 500
    assert rows[0].note == "unit test"


def test_get_balance_lazy_create(seeded_db):
    user = _create_user(seeded_db, "lazy@example.com", tier="pro")
    service = CreditService(seeded_db)
    assert seeded_db.query(CreditBalance).filter_by(user_id=user.id).first() is None
    snapshot = service.get_balance(user.id)
    assert snapshot["included_credits"] == 15000  # pro monthly (D1, 02/09)
    assert snapshot["used_credits"] == 0
    assert snapshot["available"] == 15000
    # Balance row was created
    assert seeded_db.query(CreditBalance).filter_by(user_id=user.id).first() is not None


def test_reset_monthly_resets_used_to_zero_and_refills_included(seeded_db):
    user = _create_user(seeded_db, "reset@example.com", tier="pro")
    service = CreditService(seeded_db)
    service.charge(user.id, "claude-sonnet-4-6", tokens_in=10000, tokens_out=2000)
    before = seeded_db.query(CreditBalance).filter_by(user_id=user.id).one()
    assert before.used_credits > 0

    service.reset_monthly(user.id)

    after = seeded_db.query(CreditBalance).filter_by(user_id=user.id).one()
    assert after.used_credits == 0
    assert after.included_credits == 15000  # pro tier monthly allotment (D1, 02/09)


def test_pricing_calculation_haiku(seeded_db):
    user = _create_user(seeded_db, "haiku@example.com", tier="free")
    service = CreditService(seeded_db)
    # 1000 in, 1000 out → 0.3 + 1.5 = 1.8 → rounded 2 credits
    tx = service.charge(user.id, "claude-haiku-4-5", tokens_in=1000, tokens_out=1000)
    assert tx.credits_consumed == 2


def test_pricing_calculation_sonnet(seeded_db):
    user = _create_user(seeded_db, "sonnet@example.com", tier="premium")
    service = CreditService(seeded_db)
    # 5000 in, 1000 out → 5 + 5 = 10 credits
    tx = service.charge(user.id, "claude-sonnet-4-6", tokens_in=5000, tokens_out=1000)
    assert tx.credits_consumed == 10


def test_pricing_calculation_opus(seeded_db):
    user = _create_user(seeded_db, "opus@example.com", tier="enterprise")
    service = CreditService(seeded_db)
    # 1000 in, 1000 out → 5 + 25 = 30 credits
    # BILL-08 : la ligne de tarif d'Opus porte `requires_opt_in=True` depuis la
    # migration 008 ; cette colonne est désormais appliquée. L'appel déclare
    # donc son opt-in. Le prédicat du test — le calcul du tarif — est inchangé.
    tx = service.charge(user.id, "claude-opus-4-7", tokens_in=1000, tokens_out=1000,
                        opt_in=True)
    assert tx.credits_consumed == 30


def test_le_prefixe_fournisseur_est_retire_mais_le_nom_doit_etre_exact(seeded_db):
    """BILL-08 — remplace `test_substring_fallback_resolves_provider_alias`.

    Ce test affirmait qu'« un modèle passé sous la forme 'anthropic/claude-sonnet'
    doit encore se résoudre », et vérifiait qu'il était facturé au tarif de
    `claude-sonnet-4-6`. C'était la tarification par ressemblance que l'audit
    Astra relève en BILL-08 (L754) : le tarif d'une AUTRE version, et cette
    autre version écrite dans `model_used`.

    Le contrat est désormais : le préfixe fournisseur est retiré (c'est une
    normalisation déclarée), mais le nom obtenu doit correspondre EXACTEMENT à
    une ligne active de `model_pricing`. Les deux moitiés sont vérifiées ici.
    """
    user = _create_user(seeded_db, "sub@example.com", tier="premium")
    service = CreditService(seeded_db)

    # Moitié positive : le préfixe est bien retiré, le nom exact résout.
    tx = service.charge(user.id, "anthropic/claude-sonnet-4-6",
                        tokens_in=1000, tokens_out=1000)
    assert tx.credits_consumed > 0
    assert tx.model_used == "claude-sonnet-4-6"

    # Moitié négative : un alias de famille sans ligne à lui n'est plus
    # tarifé au plus proche, il est refusé.
    with pytest.raises(UnknownModelError):
        service.charge(user.id, "anthropic/claude-sonnet",
                       tokens_in=1000, tokens_out=1000)


def test_unknown_model_raises(seeded_db):
    user = _create_user(seeded_db, "unk@example.com", tier="premium")
    service = CreditService(seeded_db)
    with pytest.raises(UnknownModelError):
        service.charge(user.id, "totally-fake-model", tokens_in=10, tokens_out=10)


def test_free_tier_daily_cap_enforced(seeded_db):
    user = _create_user(seeded_db, "freecap@example.com", tier="free")
    service = CreditService(seeded_db)
    # Give them enough balance to make sure the daily cap (not the balance) is what blocks.
    balance = service._ensure_balance(user.id)
    balance.overage_credits = 5000
    seeded_db.commit()

    # One huge call : 1M in / 1M out on Haiku → 300 + 1500 = 1800 credits > 300 daily cap.
    with pytest.raises(InsufficientCreditsError):
        service.charge(
            user.id, "claude-haiku-4-5", tokens_in=1_000_000, tokens_out=1_000_000
        )


def test_preflight_skips_cost_when_balance_ok(seeded_db):
    user = _create_user(seeded_db, "pre@example.com", tier="premium")
    service = CreditService(seeded_db)
    # Should not raise — pro user has 2000 credits and we're checking sonnet 4096 max_tokens.
    service.preflight(user.id, "claude-sonnet-4-6", max_tokens=2048)


def test_preflight_blocks_unauthorized_model(seeded_db):
    user = _create_user(seeded_db, "preno@example.com", tier="free")
    service = CreditService(seeded_db)
    with pytest.raises(ModelNotAllowedError):
        service.preflight(user.id, "claude-opus-4-7", max_tokens=1024)


def test_get_usage_returns_breakdown(seeded_db):
    user = _create_user(seeded_db, "usage@example.com", tier="premium")
    service = CreditService(seeded_db)
    service.charge(user.id, "claude-sonnet-4-6", tokens_in=1000, tokens_out=1000)
    service.charge(user.id, "claude-sonnet-4-6", tokens_in=2000, tokens_out=500)

    usage = service.get_usage(user.id, days=7)
    assert usage["total_credits"] >= 7
    assert "claude-sonnet-4-6" in usage["by_model"]
    assert usage["by_model"]["claude-sonnet-4-6"]["calls"] == 2
    assert len(usage["timeline"]) >= 1
