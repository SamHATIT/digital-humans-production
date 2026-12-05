"""UI-S / S7 : consentement Opus complémentaire donné dans le fil du studio

Revision ID: 030s_studio_complement_opus
Revises: 029_statuts_portes_validation
Create Date: 2026-12-05

Table ``opus_consent_complements`` : supplément accepté ou bascule sur Sonnet,
rattaché à la ligne immuable de ``opus_consents``. Voir
``app/models/consentement_opus_complement.py``.

Suffixe ``s`` (studio) : les missions F1/F2/F4 peuvent ajouter une ``030_…``
depuis la même tête ``029`` ; à l'intégration, une migration de fusion réunira
les deux têtes. **Non appliquée** pendant la mission UI-S (aucune écriture dans
``dh_ui_db``).

Idempotente (table créée si absente), réversible.
"""
from alembic import op
import sqlalchemy as sa

revision = "030s_studio_complement_opus"
down_revision = "029_statuts_portes_validation"
branch_labels = None
depends_on = None

TABLE = "opus_consent_complements"


def upgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table(TABLE):
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("consentement_id", sa.Integer(),
                  sa.ForeignKey("opus_consents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("execution_id", sa.Integer(),
                  sa.ForeignKey("executions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("decision", sa.String(24), nullable=False),
        sa.Column("credits_supplementaires", sa.Integer(), nullable=False),
        sa.Column("consommes_au_moment", sa.Integer(), nullable=False),
        sa.Column("plafond_avant", sa.Integer(), nullable=False),
        sa.Column("texte_version", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint("decision IN ('supplement_accepte', 'bascule_sonnet')",
                           name="ck_opus_complements_decision"),
        sa.CheckConstraint(
            "(decision = 'supplement_accepte' AND credits_supplementaires > 0) OR "
            "(decision = 'bascule_sonnet' AND credits_supplementaires = 0)",
            name="ck_opus_complements_credits"),
    )
    op.create_index("ix_opus_consent_complements_consentement_id", TABLE, ["consentement_id"])
    op.create_index("ix_opus_consent_complements_execution_id", TABLE, ["execution_id"])


def downgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table(TABLE):
        op.drop_table(TABLE)
