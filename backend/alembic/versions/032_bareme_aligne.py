"""Barème des crédits aligné sur le coût Anthropic : 1 crédit = 0,002 $ (décision de Sam du 14/12/2026).

Revision ID: 032_bareme_aligne
Revises: 031_fusion_atelier_studio

Défaut : `model_pricing` portait Opus 5.5 à 5 / 25 crédits pour 1 000 jetons et Sonnet 5.5 à 1 / 5,
alors qu'Anthropic facture 4 $ / 20 $ et 2 $ / 10 $ le million : rapporté au dollar, Opus était
compté 2,5 fois plus cher que Sonnet. Le cache était débité avec des multiplicateurs uniques
(× 1,25 à l'écriture, × 0,10 à la lecture) au lieu de la grille du modèle (lecture × 0,05 sur
les modèles 5.5, écriture 1 h × 2).

Barème du §0 (mission du 14/12), pour 1 000 jetons :

    | Modèle            | Entrée | Sortie | Lecture cache | Écriture 5 min | Écriture 1 h |
    | claude-sonnet-5-5 |   1    |   5    |     0,05      |      1,25      |      2       |
    | claude-opus-5-5   |   2    |  10    |     0,1       |      2,5       |      4       |
    | locaux du Spark   |  0,2   |   1    |      —        |       —        |      —       |

Ce que fait la migration :
  1. ajoute à `model_pricing` trois colonnes de tarif du cache (NULL = le modèle n'a pas de cache :
     des jetons de cache sur un tel modèle sont refusés au débit, pas facturés au hasard) ;
  2. pose le barème sur Sonnet 5.5, Opus 5.5 et les modèles locaux du Spark déclarés dans
     config/llm_routing.yaml (nemotron-bolt, inkling2-mini, muse-glimmer) ;
  3. désactive (`is_active = false`, sans suppression) toutes les autres lignes : Haiku (décision
     de Sam), les versions anciennes d'Opus et Sonnet, nemotron-lightning (remplacé par Bolt),
     gpt-oss-120b et qwen38 (« sur disque, non démarrés »), et les modèles hébergés ModelArk
     (deepseek-v4-*, glm-5-3-flash) — payants chez BytePlus, sans tarif public relevé dans le
     dépôt : on ne peut pas les aligner sur la règle, ils ne restent pas actifs à un tarif deviné.

Effet d'une ligne inactive (vérifié dans le code, mission du 14/12) : `CreditService._resolve_pricing`
la refuse (`UnknownModelError`) — réservation, règlement, consentement Opus, crédits des réponses
de Marcus. L'historique n'est pas recalculé : `credit_transactions.credits_consumed` est stocké
et l'usage (`get_usage`) le relit tel quel. Les lignes ne sont pas supprimées.

Retour arrière : remet les tarifs d'avant (Sonnet 1 / 5, Opus 5 / 25, locaux 0,2 / 1), réactive
les lignes que cette migration a désactivées, et retire les colonnes du cache.
"""
import sqlalchemy as sa
from alembic import op

revision = "032_bareme_aligne"
down_revision = "031_fusion_atelier_studio"
branch_labels = None
depends_on = None

COLONNES_CACHE = ("credits_per_1k_cache_read", "credits_per_1k_cache_write_5m",
                  "credits_per_1k_cache_write_1h")

#: (entrée, sortie, lecture du cache, écriture 5 min, écriture 1 h) pour 1 000 jetons.
BAREME = {
    "claude-sonnet-5-5": ("1", "5", "0.05", "1.25", "2"),
    "claude-opus-5-5": ("2", "10", "0.1", "2.5", "4"),
    "nemotron-bolt": ("0.2", "1", None, None, None),
    "inkling2-mini": ("0.2", "1", None, None, None),
    "muse-glimmer": ("0.2", "1", None, None, None),
}

#: Tarifs d'avant, pour le retour arrière (lus dans dh_ui_correctifs le 14/12, migrations 025/027/029).
AVANT = {
    "claude-sonnet-5-5": ("1", "5"),
    "claude-opus-5-5": ("5", "25"),
    "nemotron-bolt": ("0.2", "1"),
    "inkling2-mini": ("0.2", "1"),
    "muse-glimmer": ("0.2", "1"),
}

#: Marque posée sur les lignes désactivées par cette migration (retour arrière ciblé).
MARQUE = "032_bareme_aligne"


def _colonnes(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    existantes = _colonnes("model_pricing")
    for nom in COLONNES_CACHE:
        if nom not in existantes:   # le schéma de test (create_all) les porte déjà
            op.add_column("model_pricing", sa.Column(nom, sa.Numeric(10, 3), nullable=True))
    if "desactive_par" not in existantes:
        op.add_column("model_pricing", sa.Column("desactive_par", sa.String(50), nullable=True))

    for modele, (e, s, lu, e5, e1h) in BAREME.items():
        n = bind.execute(sa.text(
            "UPDATE model_pricing SET credits_per_1k_input = :e, credits_per_1k_output = :s, "
            "credits_per_1k_cache_read = :lu, credits_per_1k_cache_write_5m = :e5, "
            "credits_per_1k_cache_write_1h = :e1h, is_active = true, updated_at = now() "
            "WHERE model_name = :m"), {"e": e, "s": s, "lu": lu, "e5": e5, "e1h": e1h,
                                       "m": modele}).rowcount
        if modele.startswith("claude-") and n != 1:
            # Les deux modèles Anthropic servis doivent exister : sans eux, le Pro est coupé.
            raise RuntimeError(f"032 : ligne model_pricing {modele!r} absente, barème non posé")

    bind.execute(sa.text(
        "UPDATE model_pricing SET is_active = false, desactive_par = :marque, updated_at = now() "
        "WHERE is_active = true AND model_name NOT IN :actifs"
    ).bindparams(sa.bindparam("actifs", expanding=True)),
        {"marque": MARQUE, "actifs": list(BAREME)})


def downgrade() -> None:
    bind = op.get_bind()
    for modele, (e, s) in AVANT.items():
        bind.execute(sa.text(
            "UPDATE model_pricing SET credits_per_1k_input = :e, credits_per_1k_output = :s, "
            "updated_at = now() WHERE model_name = :m"), {"e": e, "s": s, "m": modele})
    bind.execute(sa.text(
        "UPDATE model_pricing SET is_active = true, updated_at = now() "
        "WHERE desactive_par = :marque"), {"marque": MARQUE})
    existantes = _colonnes("model_pricing")
    for nom in COLONNES_CACHE + ("desactive_par",):
        if nom in existantes:
            op.drop_column("model_pricing", nom)
