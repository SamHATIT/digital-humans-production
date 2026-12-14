"""Packs de recharge de crédits (décisions de Sam du 14/12/2026, 18 h 19).

Revision ID: 035_packs_credits
Revises: 034_reserve_juge_opus

Défaut : aucun mécanisme d'achat de crédits (rapport barème §1.10) — `overage_credits` jamais écrit,
aucune table d'achats, `checkout.session.completed` non traité.

  - `achats_credits` : un achat (compte, pack, crédits, montant HT, session Stripe UNIQUE, intention
    de paiement, date d'achat, date d'expiration à 12 mois, crédits restants, crédits retirés) ;
  - `imputations_packs` : part d'un débit du grand livre prise sur un achat ;
  - `credit_transactions.credits_packs` (part d'un débit prise sur les packs),
    `credits_credites` (topup > 0, retrait < 0), `achat_id`.

Idempotente (objets créés s'ils sont absents : `create_all` des tests les pose déjà), réversible.
"""
import sqlalchemy as sa
from alembic import op

revision = "035_packs_credits"
down_revision = "034_reserve_juge_opus"
branch_labels = None
depends_on = None


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _colonnes(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "achats_credits" not in _tables():
        op.create_table(
            "achats_credits",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("pack", sa.String(20), nullable=False),
            sa.Column("credits", sa.Integer(), nullable=False),
            sa.Column("montant_ht_centimes", sa.Integer(), nullable=False),
            sa.Column("devise", sa.String(3), nullable=False),
            sa.Column("stripe_session_id", sa.String(255), nullable=False, unique=True),
            sa.Column("stripe_payment_intent_id", sa.String(255), nullable=True),
            sa.Column("achete_le", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expire_le", sa.DateTime(timezone=True), nullable=False),
            sa.Column("credits_restants", sa.Integer(), nullable=False),
            sa.Column("credits_retires", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("retire_le", sa.DateTime(timezone=True), nullable=True),
            sa.Column("motif_retrait", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint("credits > 0", name="ck_achats_credits_positifs"),
            sa.CheckConstraint("credits_restants >= 0 AND credits_restants <= credits",
                               name="ck_achats_credits_restants"),
            sa.CheckConstraint("credits_retires >= 0 AND credits_retires <= credits",
                               name="ck_achats_credits_retires"),
        )
        op.create_index("idx_achats_credits_user_expire", "achats_credits", ["user_id", "expire_le"])
        op.create_index("idx_achats_credits_payment_intent", "achats_credits", ["stripe_payment_intent_id"])
    if "imputations_packs" not in _tables():
        op.create_table(
            "imputations_packs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("transaction_id", sa.Integer(),
                      sa.ForeignKey("credit_transactions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("achat_id", sa.Integer(), sa.ForeignKey("achats_credits.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("credits", sa.Integer(), nullable=False),
            sa.CheckConstraint("credits > 0", name="ck_imputations_packs_positives"),
        )
        op.create_index("idx_imputations_packs_transaction", "imputations_packs", ["transaction_id"])
        op.create_index("idx_imputations_packs_achat", "imputations_packs", ["achat_id"])
    existantes = _colonnes("credit_transactions")
    if "credits_packs" not in existantes:
        op.add_column("credit_transactions", sa.Column("credits_packs", sa.Integer()))
    if "credits_credites" not in existantes:
        op.add_column("credit_transactions", sa.Column("credits_credites", sa.Integer()))
    if "achat_id" not in existantes:
        op.add_column("credit_transactions", sa.Column(
            "achat_id", sa.Integer(), sa.ForeignKey("achats_credits.id", ondelete="SET NULL",
                                                    name="fk_credit_transactions_achat"), nullable=True))


def downgrade() -> None:
    existantes = _colonnes("credit_transactions")
    if "achat_id" in existantes:
        op.drop_constraint("fk_credit_transactions_achat", "credit_transactions", type_="foreignkey")
        op.drop_column("credit_transactions", "achat_id")
    for nom in ("credits_credites", "credits_packs"):
        if nom in existantes:
            op.drop_column("credit_transactions", nom)
    if "imputations_packs" in _tables():
        op.drop_table("imputations_packs")
    if "achats_credits" in _tables():
        op.drop_table("achats_credits")
