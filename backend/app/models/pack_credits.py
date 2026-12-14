"""Packs de recharge de crédits (décisions de Sam du 14/12/2026, 18 h 19 ; migration 035).

Un pack s'achète en paiement Stripe ponctuel (Pro et Team), vaut 12 mois à compter de l'achat, et
se consomme APRÈS les crédits inclus du mois, du pack qui expire le premier au plus tardif.

``achats_credits``
    Un achat = une ligne. La contrainte unique sur ``stripe_session_id`` rend le crédit idempotent
    au-delà de ``stripe_events`` : deux événements distincts pour la même session (``completed``
    puis ``async_payment_succeeded``) ne créditent qu'une fois.
    Invariant (``CreditService.verify_ledger``) :
    ``credits = credits_restants + credits_retires + Σ imputations (charges et réservations)``.

``imputations_packs``
    Part d'un débit du grand livre prise sur un achat. Une réservation réglée ou libérée rend ses
    imputations (supprimées) avant d'être réimputée au coût mesuré : le grand livre dit, pour
    chaque débit, combien vient des inclus (``credits_consumed − credits_packs``) et de quel pack.
"""
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.sql import func

from app.database import Base


class AchatCredits(Base):
    __tablename__ = "achats_credits"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    pack = Column(String(20), nullable=False)
    credits = Column(Integer, nullable=False)
    montant_ht_centimes = Column(Integer, nullable=False)
    devise = Column(String(3), nullable=False)
    stripe_session_id = Column(String(255), nullable=False, unique=True)
    stripe_payment_intent_id = Column(String(255), nullable=True)
    achete_le = Column(DateTime(timezone=True), nullable=False)
    expire_le = Column(DateTime(timezone=True), nullable=False)
    credits_restants = Column(Integer, nullable=False)
    #: Crédits retirés après remboursement ou litige (jamais rendus au client en crédits).
    credits_retires = Column(Integer, nullable=False, default=0, server_default="0")
    retire_le = Column(DateTime(timezone=True), nullable=True)
    motif_retrait = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("credits > 0", name="ck_achats_credits_positifs"),
        CheckConstraint("credits_restants >= 0 AND credits_restants <= credits",
                        name="ck_achats_credits_restants"),
        CheckConstraint("credits_retires >= 0 AND credits_retires <= credits",
                        name="ck_achats_credits_retires"),
        Index("idx_achats_credits_user_expire", "user_id", "expire_le"),
        Index("idx_achats_credits_payment_intent", "stripe_payment_intent_id"),
    )


class ImputationPack(Base):
    __tablename__ = "imputations_packs"

    id = Column(Integer, primary_key=True)
    transaction_id = Column(Integer, ForeignKey("credit_transactions.id", ondelete="CASCADE"),
                            nullable=False)
    achat_id = Column(Integer, ForeignKey("achats_credits.id", ondelete="CASCADE"), nullable=False)
    credits = Column(Integer, nullable=False)

    __table_args__ = (
        CheckConstraint("credits > 0", name="ck_imputations_packs_positives"),
        Index("idx_imputations_packs_transaction", "transaction_id"),
        Index("idx_imputations_packs_achat", "achat_id"),
    )
