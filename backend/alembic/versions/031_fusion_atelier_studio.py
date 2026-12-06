"""Fusion des têtes Alembic de l'atelier de finition SDS et du studio.

Revision ID: 031_fusion_atelier_studio
Revises: 030s_studio_complement_opus, 030_executionstatus_portes

06/12/2026 — mission FUSION (atelier/finition-sds dans ui/interface-adaptative).
Depuis 028_prospects_site, deux chaînes :

- studio : 029_statuts_portes_validation → 030s_studio_complement_opus ;
- atelier : 029_pricing_inkling → 030_executionstatus_portes.

029_statuts_portes_validation et 030_executionstatus_portes ajoutent les MÊMES
trois valeurs à l'enum `executionstatus`, toutes deux avec
`ADD VALUE IF NOT EXISTS` : la seconde appliquée ne fait rien, aucun doublon
possible. Les révisions d'origine ne sont pas réécrites : `dh_atelier_db` (tête
030_executionstatus_portes) et `dh_ui_db` (chaîne du studio) restent valides et
montent toutes deux jusqu'ici par `alembic upgrade head`.

Révision de fusion pure : aucune opération.
"""

revision = "031_fusion_atelier_studio"
down_revision = ("030s_studio_complement_opus", "030_executionstatus_portes")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
