"""Réserve du juge de qualité dans le montant Opus consenti (décision de Sam du 14/12/2026, 14 h 19).

Revision ID: 034_reserve_juge_opus
Revises: 033_cache_1h_agent

Constat (rapport des correctifs Arvelle, point 1, mesuré sur la 199) : depuis que le juge passe par le
routeur, son débit compte dans le montant Opus de l'exécution. Sur la 199, 2 309 crédits restaient
avant le juge, estimé à 3 228 : il aurait été servi par Sonnet. Décision de Sam : la part du juge est
réservée dans le montant proposé au client ; les autres appels Opus ne l'entament pas.

`opus_consents.credits_reserve_juge` : part de `credits_estimes` réservée au juge (0 pour un refus et
pour les consentements existants — ils gardent leur comportement d'avant).
"""
import sqlalchemy as sa
from alembic import op

revision = "034_reserve_juge_opus"
down_revision = "033_cache_1h_agent"
branch_labels = None
depends_on = None


def _colonnes() -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("opus_consents")}


def upgrade() -> None:
    if "credits_reserve_juge" not in _colonnes():
        op.add_column("opus_consents", sa.Column("credits_reserve_juge", sa.Integer(),
                                                 nullable=False, server_default="0"))
    contraintes = {c["name"] for c in sa.inspect(op.get_bind()).get_check_constraints("opus_consents")}
    if "ck_opus_consents_reserve_juge" not in contraintes:   # create_all (tests) la pose déjà
        op.create_check_constraint("ck_opus_consents_reserve_juge", "opus_consents",
                                   "credits_reserve_juge >= 0 AND credits_reserve_juge <= credits_estimes")


def downgrade() -> None:
    contraintes = {c["name"] for c in sa.inspect(op.get_bind()).get_check_constraints("opus_consents")}
    if "ck_opus_consents_reserve_juge" in contraintes:
        op.drop_constraint("ck_opus_consents_reserve_juge", "opus_consents", type_="check")
    if "credits_reserve_juge" in _colonnes():
        op.drop_column("opus_consents", "credits_reserve_juge")
