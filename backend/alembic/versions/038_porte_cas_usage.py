"""Porte « Revue des cas d'usage » après Olivia (mission porte des cas d'usage, 20/12/2026).

Revision ID: 038_porte_cas_usage
Revises: 037_revue_atelier

1. Valeur ``WAITING_USE_CASE_VALIDATION`` du type PostgreSQL ``executionstatus`` : SQLAlchemy écrit
   le NOM du membre ; sans elle, ``UPDATE executions SET status='WAITING_USE_CASE_VALIDATION'`` est
   rejeté (même défaut que la migration 030 pour les portes P2-Full). Idempotente
   (``ADD VALUE IF NOT EXISTS``), hors transaction (``autocommit_block``).
2. ``executions.revue_cas_usage`` (JSONB, nul par défaut) : retraits, fusions, commentaires,
   propositions et journal des gestes de la revue des UC (``app/services/revue_cas_usage.py``).

Retour arrière : la colonne est retirée ; la valeur d'enum reste (PostgreSQL ne sait pas la retirer).
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "038_porte_cas_usage"
down_revision = "037_revue_atelier"
branch_labels = None
depends_on = None


def _colonnes(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE executionstatus ADD VALUE IF NOT EXISTS 'WAITING_USE_CASE_VALIDATION'")
    if "revue_cas_usage" not in _colonnes("executions"):
        op.add_column("executions", sa.Column("revue_cas_usage", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    if "revue_cas_usage" in _colonnes("executions"):
        op.drop_column("executions", "revue_cas_usage")
