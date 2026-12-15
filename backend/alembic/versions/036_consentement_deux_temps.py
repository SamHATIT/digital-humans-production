"""Consentement Opus en deux temps (décision de Sam du 15/12/2026, 8 h 19).

Revision ID: 036_consentement_deux_temps
Revises: 035_packs_credits

Au lancement, le client consent pour Sophie et Olivia (part fixe mesurée) et accepte le principe de
la suite ; après Olivia, quand le nombre d'UC est connu, le montant d'Emma et de Marcus (crédits par
UC × UC) et la réserve du juge lui sont proposés dans le fil, avec la carte de supplément.

- ``opus_consents.deux_temps`` : vrai pour un consentement de cette forme ; faux pour les
  consentements existants, qui se poursuivent comme avant.
- ``opus_consent_complements.objet`` (``supplement`` | ``second_temps``), ``credits_reserve_juge``
  (part du second temps réservée au juge) et ``uc`` (nombre d'UC du calcul) ; une seule ligne
  ``second_temps`` par consentement (index unique partiel).
"""
import sqlalchemy as sa
from alembic import op

revision = "036_consentement_deux_temps"
down_revision = "035_packs_credits"
branch_labels = None
depends_on = None


def _colonnes(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _contraintes(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_check_constraints(table)}


def _index(table: str) -> set:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    if "deux_temps" not in _colonnes("opus_consents"):
        op.add_column("opus_consents", sa.Column("deux_temps", sa.Boolean(), nullable=False,
                                                 server_default=sa.false()))
    t = "opus_consent_complements"
    colonnes = _colonnes(t)
    if "objet" not in colonnes:
        op.add_column(t, sa.Column("objet", sa.String(16), nullable=False, server_default="supplement"))
    if "credits_reserve_juge" not in colonnes:
        op.add_column(t, sa.Column("credits_reserve_juge", sa.Integer(), nullable=False, server_default="0"))
    if "uc" not in colonnes:
        op.add_column(t, sa.Column("uc", sa.Integer(), nullable=True))
    contraintes = _contraintes(t)
    if "ck_opus_complements_objet" not in contraintes:
        op.create_check_constraint("ck_opus_complements_objet", t, "objet IN ('supplement', 'second_temps')")
    if "ck_opus_complements_reserve_juge" not in contraintes:
        op.create_check_constraint("ck_opus_complements_reserve_juge", t,
                                   "credits_reserve_juge >= 0 AND credits_reserve_juge <= credits_supplementaires")
    if "uq_opus_complements_second_temps" not in _index(t):
        op.create_index("uq_opus_complements_second_temps", t, ["consentement_id"], unique=True,
                        postgresql_where=sa.text("objet = 'second_temps'"))


def downgrade() -> None:
    t = "opus_consent_complements"
    if "uq_opus_complements_second_temps" in _index(t):
        op.drop_index("uq_opus_complements_second_temps", table_name=t)
    contraintes = _contraintes(t)
    for nom in ("ck_opus_complements_reserve_juge", "ck_opus_complements_objet"):
        if nom in contraintes:
            op.drop_constraint(nom, t, type_="check")
    colonnes = _colonnes(t)
    for nom in ("uc", "credits_reserve_juge", "objet"):
        if nom in colonnes:
            op.drop_column(t, nom)
    if "deux_temps" in _colonnes("opus_consents"):
        op.drop_column("opus_consents", "deux_temps")
