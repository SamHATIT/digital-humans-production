"""Valeurs manquantes de l'enum PostgreSQL `executionstatus` (portes P2-Full).

Revision ID: 030_executionstatus_portes
Revises: 029_pricing_inkling

27/11/2026 — atelier de finition SDS. Le modele `ExecutionStatus` declare trois
portes de validation (experts, SDS, BUILD) qu'aucune migration n'a jamais
ajoutees au type PostgreSQL. SQLAlchemy ecrit le NOM du membre : a la porte
`after_expert_specs`, `UPDATE executions SET status='WAITING_EXPERT_VALIDATION'`
est rejete (InvalidTextRepresentation), la session part en rollback et
l'execution reste RUNNING (constate sur les executions 1 et 2 de l'atelier).

Idempotente (ADD VALUE IF NOT EXISTS) : sans effet sur une base ou les valeurs
ont ete ajoutees a la main. ALTER TYPE ... ADD VALUE hors transaction
(autocommit_block). Pas de retour arriere : PostgreSQL ne sait pas retirer une
valeur d'enum.
"""
from alembic import op

revision = "030_executionstatus_portes"
down_revision = "029_pricing_inkling"
branch_labels = None
depends_on = None

VALEURS = (
    "WAITING_EXPERT_VALIDATION",
    "WAITING_SDS_VALIDATION",
    "WAITING_BUILD_VALIDATION",
)


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for valeur in VALEURS:
            op.execute(f"ALTER TYPE executionstatus ADD VALUE IF NOT EXISTS '{valeur}'")


def downgrade() -> None:
    # PostgreSQL ne permet pas de retirer une valeur d'un type enum.
    pass
