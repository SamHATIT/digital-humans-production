"""Tarif credits de Nemotron 3.5 Bolt (remplace Lightning sur le Spark).

Revision ID: 027_pricing_nemotron_bolt
Revises: 026_cache_tokens

22/11/2026 — accord Sam : Bolt 74B-A9B remplace Lightning 30B-A3B sur le
Spark (comparatif du comite du 22/11). Le routeur envoie le model_id servi
(`nemotron-bolt`) ; sans ligne `model_pricing`, la reservation de credits le
refuse (`UnknownModelError`) et le Free tombe. Bolt reprend le tarif et les
paliers de Lightning (migration 014 : 0,2 / 1,0 credit pour 1 000 jetons,
free,pro,team). La ligne Lightning reste active : on peut revenir en arriere
par le seul YAML.

Idempotente (UPSERT), reversible (supprime la ligne).
"""
import sqlalchemy as sa
from alembic import op

revision = "027_pricing_nemotron_bolt"
down_revision = "026_cache_tokens"
branch_labels = None
depends_on = None

MODELES = (("nemotron-bolt", "nemotron-lightning"),)


def upgrade() -> None:
    for nouveau, source in MODELES:
        op.execute(sa.text(
            "INSERT INTO model_pricing (model_name, credits_per_1k_input, "
            "credits_per_1k_output, allowed_tiers, requires_opt_in, is_active, updated_at) "
            "SELECT :n, credits_per_1k_input, credits_per_1k_output, allowed_tiers, "
            "requires_opt_in, true, now() FROM model_pricing WHERE model_name = :s "
            "ON CONFLICT (model_name) DO UPDATE SET "
            "credits_per_1k_input = EXCLUDED.credits_per_1k_input, "
            "credits_per_1k_output = EXCLUDED.credits_per_1k_output, "
            "allowed_tiers = EXCLUDED.allowed_tiers, "
            "requires_opt_in = EXCLUDED.requires_opt_in, "
            "is_active = true, updated_at = now()"
        ).bindparams(n=nouveau, s=source))
        bind = op.get_bind()
        ok = bind.execute(sa.text(
            "SELECT 1 FROM model_pricing WHERE model_name = :n"), {"n": nouveau}).first()
        if not ok:
            raise RuntimeError(
                f"027 : tarif source {source!r} introuvable — {nouveau!r} non cree")


def downgrade() -> None:
    for nouveau, _ in MODELES:
        op.execute(sa.text("DELETE FROM model_pricing WHERE model_name = :n").bindparams(n=nouveau))
