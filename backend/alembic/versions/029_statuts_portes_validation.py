"""Statuts manquants des portes de validation configurables.

Revision ID: 029_statuts_portes_validation
Revises: 028_prospects_site

02/12/2026 — constat du lot A (interface adaptative) : l'enum PostgreSQL
`executionstatus` ne connait ni WAITING_EXPERT_VALIDATION, ni
WAITING_SDS_VALIDATION, ni WAITING_BUILD_VALIDATION. Ces trois membres
existent dans `ExecutionStatus` (app/models/execution.py) depuis les portes
configurables (P2-Full), mais aucune migration ne les a jamais ajoutes a la
base. Une porte `after_expert_specs`, `after_sds_generation` ou
`after_build_code` activee ne peut donc pas mettre l'execution en pause :
l'ecriture du statut est refusee par PostgreSQL.

SQLAlchemy `Enum(ExecutionStatus)` stocke le NOM du membre : on ajoute les
noms en majuscules, comme les valeurs deja presentes.

ALTER TYPE ... ADD VALUE ne peut pas etre utilise dans la transaction qui
l'ajoute : on passe par un bloc autocommit. IF NOT EXISTS rend la migration
rejouable sur une base ou une valeur aurait ete ajoutee a la main.

Descente : PostgreSQL ne sait pas retirer une valeur d'un enum. La descente
ne fait rien et le dit ; les valeurs ajoutees sont inoffensives tant
qu'aucune ligne ne les porte.
"""
from alembic import op

revision = "029_statuts_portes_validation"
down_revision = "028_prospects_site"
branch_labels = None
depends_on = None

STATUTS = (
    "WAITING_EXPERT_VALIDATION",
    "WAITING_SDS_VALIDATION",
    "WAITING_BUILD_VALIDATION",
)


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for statut in STATUTS:
            op.execute(f"ALTER TYPE executionstatus ADD VALUE IF NOT EXISTS '{statut}'")


def downgrade() -> None:
    # Volontairement vide : PostgreSQL ne retire pas une valeur d'enum.
    pass
