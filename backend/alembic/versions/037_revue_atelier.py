"""Revue de l'atelier : gestes sur les décisions d'architecture (mission plateforme Fontanel, §4).

Revision ID: 037_revue_atelier
Revises: 036_consentement_deux_temps

``executions.revue_atelier`` (JSONB, nul par défaut) : un dictionnaire ``AD-xx`` → annotation
structurée (``element_id``, ``type_livrable`` = ``architecture``, ``statut``, ``commentaire``, ``at``),
rempli par l'atelier du studio tant que l'exécution attend la porte d'architecture, fusionné dans
la décision de la porte (``validation_history``) par ``/resume``, puis vidé.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "037_revue_atelier"
down_revision = "036_consentement_deux_temps"
branch_labels = None
depends_on = None


def _colonnes(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "revue_atelier" not in _colonnes("executions"):
        op.add_column("executions", sa.Column("revue_atelier", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    if "revue_atelier" in _colonnes("executions"):
        op.drop_column("executions", "revue_atelier")
