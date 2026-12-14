"""Grand livre : écriture du cache 5 min / 1 h distinguée, et agent de l'appel (14/12/2026).

Revision ID: 033_cache_1h_agent
Revises: 032_bareme_aligne

Défaut : `credit_transactions` n'avait qu'une colonne d'écriture du cache (`cache_creation_tokens`),
alors qu'Anthropic facture l'écriture × 1,25 à 5 min et × 2 à 1 h, et que le routeur reçoit le détail
(`usage.cache_creation.ephemeral_1h_input_tokens`). Le débit ne pouvait pas être juste et un recalcul
était impossible.

  - `cache_creation_5m_tokens`, `cache_creation_1h_tokens` : les deux parts (somme =
    `cache_creation_tokens`). NULL sur les lignes d'avant : répartition inconnue, on ne l'invente pas.
  - `agent_type` : agent de l'appel (`LLMRequest.agent_type`). Sert à la réserve du juge de qualité
    dans le montant Opus consenti (point 8 de la mission) et au rapprochement avec `llm_interactions`.

Idempotente (colonnes ajoutées si absentes), réversible.
"""
import sqlalchemy as sa
from alembic import op

revision = "033_cache_1h_agent"
down_revision = "032_bareme_aligne"
branch_labels = None
depends_on = None

COLONNES = (
    ("cache_creation_5m_tokens", sa.Integer()),
    ("cache_creation_1h_tokens", sa.Integer()),
    ("agent_type", sa.String(50)),
)


def _colonnes() -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("credit_transactions")}


def upgrade() -> None:
    existantes = _colonnes()
    for nom, type_ in COLONNES:
        if nom not in existantes:
            op.add_column("credit_transactions", sa.Column(nom, type_, nullable=True))


def downgrade() -> None:
    existantes = _colonnes()
    for nom, _ in reversed(COLONNES):
        if nom in existantes:
            op.drop_column("credit_transactions", nom)
