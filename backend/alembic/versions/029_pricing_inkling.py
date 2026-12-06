"""Tarif credits d'Inkling 2 Mini (atelier de finition SDS).

Revision ID: 029_pricing_inkling
Revises: 028_prospects_site

27/11/2026 — accord Sam : l'atelier de finition fait tourner tous les agents
sur Inkling 2 Mini (Spark, local), retenu apres le duel du 27/11. Le routeur
envoie le model_id servi (`inkling2-mini`) ; sans ligne `model_pricing`, la
reservation de credits le refuse (`UnknownModelError`). Inkling reprend le
tarif et les paliers de Bolt (eux-memes ceux de Lightning, migration 014).

Idempotente (UPSERT), reversible (supprime la ligne).
"""
import sqlalchemy as sa
from alembic import op

revision = "029_pricing_inkling"
down_revision = "028_prospects_site"
branch_labels = None
depends_on = None

MODELES = (("inkling2-mini", "nemotron-bolt"),)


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
                f"029 : tarif source {source!r} introuvable — {nouveau!r} non cree")


def downgrade() -> None:
    for nouveau, _ in MODELES:
        op.execute(sa.text("DELETE FROM model_pricing WHERE model_name = :n").bindparams(n=nouveau))
