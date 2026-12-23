"""Tarifs credits des modeles Claude 5.6 (bascule Opus 5.5 -> 5.6, Sonnet 5.5 -> 5.6).

Revision ID: 039_modeles_5_6
Revises: 038_porte_cas_usage

23/12/2026 — decision de Sam : passer de 5.5 a 5.6. Anthropic garde le meme prix par jeton
(guide de migration), donc chaque modele 5.6 reprend la ligne `model_pricing` de son 5.5 : entree,
sortie, lecture du cache, ecriture du cache 5 min et 1 h (bareme 032), paliers et opt-in GL-22
(Opus 5.6 reste a opt-in). Sans ligne, un modele est refuse a la reservation de credits
(`UnknownModelError`) : la bascule du YAML seule couperait tous les appels Opus et Sonnet.

Les lignes 5.5 restent actives (retour arriere par le YAML seul). Idempotente (UPSERT),
reversible (supprime les deux lignes 5.6). Un tarif source absent arrete la migration.
"""
import sqlalchemy as sa
from alembic import op

revision = "039_modeles_5_6"
down_revision = "038_porte_cas_usage"
branch_labels = None
depends_on = None

#: (nouveau modele, modele 5.5 dont il reprend le tarif, les paliers et l'opt-in)
MODELES = (
    ("claude-opus-5-6", "claude-opus-5-5"),
    ("claude-sonnet-5-6", "claude-sonnet-5-5"),
)
#: Colonnes copiees de la ligne source (toutes sauf le nom, l'activite et la date).
COLONNES = (
    "credits_per_1k_input", "credits_per_1k_output",
    "credits_per_1k_cache_read", "credits_per_1k_cache_write_5m", "credits_per_1k_cache_write_1h",
    "allowed_tiers", "requires_opt_in",
)


def upgrade() -> None:
    bind = op.get_bind()
    liste = ", ".join(COLONNES)
    maj = ", ".join(f"{c} = EXCLUDED.{c}" for c in COLONNES)
    for nouveau, source in MODELES:
        if not bind.execute(sa.text("SELECT 1 FROM model_pricing WHERE model_name = :s"), {"s": source}).first():
            raise RuntimeError(f"039 : tarif source {source!r} introuvable — {nouveau!r} non cree")
        bind.execute(sa.text(
            f"INSERT INTO model_pricing (model_name, {liste}, is_active, updated_at) "
            f"SELECT :n, {liste}, true, now() FROM model_pricing WHERE model_name = :s "
            f"ON CONFLICT (model_name) DO UPDATE SET {maj}, is_active = true, updated_at = now()"
        ), {"n": nouveau, "s": source})


def downgrade() -> None:
    for nouveau, _ in MODELES:
        op.execute(sa.text("DELETE FROM model_pricing WHERE model_name = :n").bindparams(n=nouveau))
