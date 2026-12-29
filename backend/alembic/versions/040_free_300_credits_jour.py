"""Free : 300 crédits par jour (décision de Sam, 06/12/2026).

Revision ID: 040_free_300_credits_jour
Revises: 039_modeles_5_6

La migration 015 pose 50 ; la valeur a été ramenée à 300 à la main dans les bases du studio et de production
(vérifié le 23/12/2026), jamais par une migration : une base créée de zéro resterait à 50. Aucun effet sur une
base déjà à 300. Le retour arrière ne touche pas au plafond.
"""
from alembic import op

revision = "040_free_300_credits_jour"
down_revision = "039_modeles_5_6"
branch_labels = None
depends_on = None


def _poser(plafond: int) -> None:
    op.execute(
        f"UPDATE tier_config SET daily_credits_cap = {plafond}, "
        f"description = 'Découverte — Sophie + Olivia, {plafond} crédits/jour cap strict' "
        "WHERE tier_name = 'free'")


def upgrade() -> None:
    _poser(300)


def downgrade() -> None:
    """Rien : la production était à 300 avant cette migration. Rendre 50 aurait réduit le Free lors d'un simple
    retour arrière (constaté en répétant la mise en production, 29/12/2026)."""
