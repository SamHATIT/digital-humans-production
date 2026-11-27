"""Suivi des prospects du site (emails recueillis par Sophie) vers Salesforce.

Revision ID: 028_prospects_site
Revises: 027_pricing_nemotron_bolt

25/11/2026 — decision Sam : chaque email laisse au chat du site devient un
lead dans Salesforce (org Production, Source_DH__c = « Concierge Sophie »),
avec l'echange en tache. Pas d'alerte par prospect : un recapitulatif
quotidien sur Telegram et une carte dans la console, sauf urgence
(demande Enterprise ou rendez-vous demande).

Une ligne par (session, email). Le script scripts/prospects_site.py la tient :
il cree le lead (ou retrouve celui de l'email), cree puis met a jour la tache
de l'echange, et note l'alerte d'urgence envoyee.
"""
import sqlalchemy as sa
from alembic import op

revision = "028_prospects_site"
down_revision = "027_pricing_nemotron_bolt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "prospects_site",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("session_uuid", sa.String(64), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("intent", sa.String(32)),
        sa.Column("next_action", sa.String(32)),
        sa.Column("premier_tour", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dernier_tour", sa.DateTime(timezone=True), nullable=False),
        sa.Column("nb_messages", sa.Integer, nullable=False, server_default="0"),
        sa.Column("sf_lead_id", sa.String(18)),
        sa.Column("sf_lead_cree", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("sf_task_id", sa.String(18)),
        sa.Column("synchronise_le", sa.DateTime(timezone=True)),
        sa.Column("tours_synchronises", sa.Integer, nullable=False, server_default="0"),
        sa.Column("erreur", sa.Text),
        sa.Column("urgence_envoyee_le", sa.DateTime(timezone=True)),
        sa.Column("cree_le", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("session_uuid", "email", name="uq_prospects_site_session_email"),
    )
    op.create_index("ix_prospects_site_dernier_tour", "prospects_site", ["dernier_tour"])


def downgrade() -> None:
    op.drop_index("ix_prospects_site_dernier_tour", table_name="prospects_site")
    op.drop_table("prospects_site")
