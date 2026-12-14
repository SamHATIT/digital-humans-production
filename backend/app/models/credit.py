"""
Credit ledger models — Phase 3.1 of MASTER_PLAN_V4.

Barème (décision de Sam du 14/12/2026, migration 032) : **1 crédit = 0,002 $ de coût
Anthropic, quel que soit le modèle** ; cache et réflexion comptés comme Anthropic les facture
(réflexion = sortie). Pour 1 000 jetons :
- Sonnet 5.5 : 1 entrée / 5 sortie / 0,05 lecture du cache / 1,25 écriture 5 min / 2 écriture 1 h
- Opus 5.5   : 2 / 10 / 0,1 / 2,5 / 4
- Modèles locaux du Spark : 0,2 / 1, sans cache (exception déclarée)
Haiku et les anciens modèles sont désactivés (``is_active = false``).
(Avant le 14/12 : 1 crédit = 1 000 jetons d'entrée Sonnet ; Opus à 5 / 25, soit 2,5 fois plus
cher par dollar que Sonnet.) Garde : ``tests/test_bareme_1_tarifs.py``.

Tables :
    credit_balances     — current balance per user (1 row / user)
    credit_transactions — audit log of every charge/refund/reset
    model_pricing       — per-model credit cost + tier authorization (seed)
    tier_config         — monthly allotment & daily cap per tier (seed)
"""
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import backref, relationship
from sqlalchemy.sql import func

from app.database import Base


# Transaction type constants (kept as plain strings — DB stores VARCHAR(20))
TRANSACTION_TYPE_CHARGE = "charge"
TRANSACTION_TYPE_REFUND = "refund"
TRANSACTION_TYPE_RESET = "reset"
TRANSACTION_TYPE_ADJUSTMENT = "adjustment"
# BILL-01 (vague 1 / file B) — cycle de vie d'un appel LLM dans le journal :
#   reservation : crédits retenus AVANT l'appel réseau (estimation), comptés
#                 dans used_credits tant que l'appel n'est pas réglé ;
#   charge      : réservation réglée au coût mesuré (ou débit direct) ;
#   release     : appel échoué, réservation rendue, ligne à 0 conservée ;
#   refused     : tentative refusée (quota), ligne à 0 pour la traçabilité.
# Solde = journal : used_credits == SUM(credits_consumed) des lignes
# `charge` + `reservation` créées depuis last_reset_at (CreditService.verify_ledger).
TRANSACTION_TYPE_RESERVATION = "reservation"
TRANSACTION_TYPE_RELEASE = "release"
TRANSACTION_TYPE_REFUSED = "refused"

#: Types qui comptent dans le solde (used_credits).
LEDGER_DEBIT_TYPES = (TRANSACTION_TYPE_CHARGE, TRANSACTION_TYPE_RESERVATION)

# Packs de recharge (migration 035, 14/12/2026) : achat crédité (``credits_credites`` > 0) et retrait
# après remboursement ou litige (``credits_credites`` < 0). ``credits_consumed`` = 0 sur ces lignes :
# elles ne touchent pas ``used_credits`` (les inclus), seulement les packs.
TRANSACTION_TYPE_TOPUP = "topup"
TRANSACTION_TYPE_TOPUP_RETRAIT = "topup_retrait"


class CreditBalance(Base):
    """Current credit balance for a user. Exactly one row per user."""

    __tablename__ = "credit_balances"

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    included_credits = Column(Integer, nullable=False, default=0, server_default="0")
    used_credits = Column(Integer, nullable=False, default=0, server_default="0")
    overage_credits = Column(Integer, nullable=False, default=0, server_default="0")
    last_reset_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    user = relationship(
        "User",
        backref=backref("credit_balance", uselist=False),
    )

    @property
    def available(self) -> int:
        return max(0, (self.included_credits or 0) + (self.overage_credits or 0) - (self.used_credits or 0))


class CreditTransaction(Base):
    """Append-only ledger of every credit movement."""

    __tablename__ = "credit_transactions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    transaction_type = Column(String(20), nullable=False)
    model_used = Column(String(50))
    tokens_input = Column(Integer)
    tokens_output = Column(Integer)
    # 15/11/2026 : jetons lus / ecrits dans le cache Anthropic. `tokens_input`
    # (usage.input_tokens) ne les compte PAS : sans ces colonnes, le gain du
    # cache n'etait mesurable nulle part.
    cache_read_tokens = Column(Integer)
    cache_creation_tokens = Column(Integer)
    # Migration 033 (14/12/2026) : l'écriture du cache se paie × 1,25 à 5 min et × 2 à 1 h ;
    # une seule colonne ne permettait ni de débiter juste ni de recalculer. Somme des deux =
    # ``cache_creation_tokens``. NULL sur les lignes d'avant (répartition inconnue).
    cache_creation_5m_tokens = Column(Integer)
    cache_creation_1h_tokens = Column(Integer)
    # Migration 033 : agent de l'appel (``LLMRequest.agent_type``). Sert à la réserve du juge de
    # qualité dans le montant Opus consenti (le juge consomme sur sa réserve, les autres non).
    agent_type = Column(String(50))
    credits_consumed = Column(Integer, nullable=False)
    # Migration 035 (packs) : part de ``credits_consumed`` prise sur des packs (charges et
    # réservations ; le reste vient des inclus du mois). NULL sur les lignes d'avant = 0.
    credits_packs = Column(Integer)
    # Migration 035 : crédits ajoutés aux packs (topup > 0, topup_retrait < 0), et l'achat concerné.
    credits_credites = Column(Integer)
    achat_id = Column(Integer, ForeignKey("achats_credits.id", ondelete="SET NULL"), nullable=True)
    execution_id = Column(
        Integer,
        ForeignKey("executions.id", ondelete="SET NULL"),
        nullable=True,
    )
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
    )
    note = Column(Text)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("idx_credit_transactions_user", "user_id", "created_at"),
        Index("idx_credit_transactions_execution", "execution_id"),
    )


class ModelPricing(Base):
    """Per-model credit cost + tier authorization. Seeded in the migration."""

    __tablename__ = "model_pricing"

    model_name = Column(String(50), primary_key=True)
    credits_per_1k_input = Column(Numeric(10, 3), nullable=False)
    credits_per_1k_output = Column(Numeric(10, 3), nullable=False)
    # Migration 032 (14/12/2026) : tarif du cache par modèle. NULL = le modèle n'a pas de cache
    # (modèles locaux) : des jetons de cache sur ce modèle sont refusés au débit.
    credits_per_1k_cache_read = Column(Numeric(10, 3), nullable=True)
    credits_per_1k_cache_write_5m = Column(Numeric(10, 3), nullable=True)
    credits_per_1k_cache_write_1h = Column(Numeric(10, 3), nullable=True)
    # Migration 032 : marque des lignes qu'une migration a désactivées (retour arrière ciblé).
    desactive_par = Column(String(50), nullable=True)
    allowed_tiers = Column(String(255), nullable=False)  # CSV: "free,pro,team"
    requires_opt_in = Column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_active = Column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def tier_allowed(self, tier_name: str) -> bool:
        if not self.allowed_tiers:
            return False
        allowed = {t.strip() for t in self.allowed_tiers.split(",")}
        return tier_name in allowed


class TierConfig(Base):
    """Monthly allotment + daily cap + price per tier. Seeded in the migration."""

    __tablename__ = "tier_config"

    tier_name = Column(String(20), primary_key=True)
    monthly_credits = Column(Integer, nullable=False)
    daily_credits_cap = Column(Integer, nullable=True)
    price_eur_monthly = Column(Numeric(10, 2), nullable=False)
    description = Column(Text)
