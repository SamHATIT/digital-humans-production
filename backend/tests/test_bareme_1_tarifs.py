"""Barème des crédits aligné sur le coût Anthropic — mission du 14/12/2026, points 2 et 4.

Décision de Sam (14/12, 14 h 18) : **1 crédit = 0,002 $ de coût Anthropic, quel que soit le
modèle.** Le cache et la réflexion sont comptés comme Anthropic les facture (réflexion = sortie).
Les modèles locaux du Spark sont l'exception déclarée (0,2 / 1 crédit pour 1 000 jetons, sans cache).
Haiku et les anciens modèles sont désactivés.

Test de garde (point 4) : pour chaque ligne ACTIVE de ``model_pricing`` après la migration du
barème, les crédits pour 1 000 jetons doivent valoir le tarif public / 0,002 $ — entrée, sortie,
lecture du cache, écriture 5 min et 1 h. Un modèle actif qui n'est ni dans les tarifs publics
ci-dessous ni dans l'exception locale fait échouer le test : on ne laisse pas un tarif inconnu actif.

Les tarifs publics sont écrits ICI, pas lus dans le code (sinon le test vérifierait le code contre
lui-même). Source : https://platform.claude.com/docs/en/about-claude/pricing, telle que relevée
dans config/llm_routing.yaml (bloc `pricing`, « vérifiés en ligne le 06/12/2026 (G6) » :
« Claude Opus 5.5 | $4 / MTok … | $20 / MTok », « Claude Sonnet 5.5 | $2 / MTok … | $10 / MTok ») et
(bloc `prompt_caching`, « docs Anthropic lues le 03/12 ») : écriture du cache × 1,25 à 5 min, × 2 à
1 h, lecture × 0,05 sur Opus et Sonnet 5.5. Non relus en ligne par cette mission (aucun appel
externe) : si Anthropic change sa grille, c'est ce dictionnaire qu'il faut corriger d'abord.
"""
from __future__ import annotations

import importlib.util
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.credit import ModelPricing

BACKEND = Path(__file__).resolve().parent.parent

#: 1 crédit = 0,002 $ (décision de Sam du 14/12).
DOLLARS_PAR_CREDIT = Decimal("0.002")

#: Tarifs publics Anthropic, en dollars par million de jetons (voir l'en-tête pour la source).
TARIFS_PUBLICS_USD_MTOK = {
    "claude-sonnet-5-5": {"entree": Decimal("2"), "sortie": Decimal("10"),
                          "lecture_cache": Decimal("0.10"),          # 2 × 0,05
                          "ecriture_5m": Decimal("2.50"),            # 2 × 1,25
                          "ecriture_1h": Decimal("4")},              # 2 × 2
    "claude-opus-5-5": {"entree": Decimal("4"), "sortie": Decimal("20"),
                        "lecture_cache": Decimal("0.20"),
                        "ecriture_5m": Decimal("5"),
                        "ecriture_1h": Decimal("8")},
}
# 23/12/2026 : Opus 5.6 et Sonnet 5.6 au même prix par jeton que les 5.5 (guide de migration d'Anthropic).
TARIFS_PUBLICS_USD_MTOK["claude-sonnet-5-6"] = TARIFS_PUBLICS_USD_MTOK["claude-sonnet-5-5"]
TARIFS_PUBLICS_USD_MTOK["claude-opus-5-6"] = TARIFS_PUBLICS_USD_MTOK["claude-opus-5-5"]

#: Exception déclarée : modèles locaux du Spark (pas de coût Anthropic), barème du §0.
LOCAUX_SPARK = {"nemotron-bolt", "inkling2-mini", "muse-glimmer"}
TARIF_LOCAL = (Decimal("0.2"), Decimal("1"))

#: État de `model_pricing` dans dh_ui_correctifs le 14/12 avant la migration (lu en base,
#: `select * from model_pricing`) : (modèle, entrée, sortie, paliers, opt-in).
ETAT_AVANT = [
    ("claude-haiku-4-5", 0.3, 1.5, "free,pro,team", False),
    ("claude-haiku-4-5-20251001", 0.3, 1.5, "free,pro,team", False),
    ("claude-haiku-4.5", 0.3, 1.5, "free,pro,team", False),
    ("claude-opus-4-7", 5, 25, "pro,team", True),
    ("claude-opus-4.7", 5, 25, "pro,team", True),
    ("claude-opus-5", 5, 25, "pro,team", True),
    ("claude-opus-5-5", 5, 25, "pro,team", True),
    ("claude-sonnet-4-6", 1, 5, "pro,team", False),
    ("claude-sonnet-4.6", 1, 5, "pro,team", False),
    ("claude-sonnet-5", 1, 5, "pro,team", False),
    ("claude-sonnet-5-5", 1, 5, "pro,team", False),
    ("deepseek-v4-flash-ga-260731", 0.2, 1, "team", False),
    ("deepseek-v4-pro-ga-260813", 0.2, 1, "team", False),
    ("glm-5-3-flash-260828", 0.2, 1, "team", False),
    ("gpt-oss-120b", 0.2, 1, "team", False),
    ("inkling2-mini", 0.2, 1, "free,pro,team", False),
    ("muse-glimmer", 0.2, 1, "team", False),
    ("nemotron-bolt", 0.2, 1, "free,pro,team", False),
    ("nemotron-lightning", 0.2, 1, "free,pro,team", False),
    ("qwen38", 0.2, 1, "team", False),
]


def _migration(prefixe: str):
    chemins = sorted((BACKEND / "alembic" / "versions").glob(f"{prefixe}_*.py"))
    assert len(chemins) == 1, f"migration {prefixe} attendue, trouvé {chemins}"
    spec = importlib.util.spec_from_file_location(f"m{prefixe}", chemins[0])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _appliquer(db_session, prefixe: str, sens: str = "upgrade"):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    m = _migration(prefixe)
    with db_session.get_bind().begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            getattr(m, sens)()
    db_session.expire_all()


@pytest.fixture
def etat_avant(db_session):
    db_session.add_all([
        ModelPricing(model_name=n, credits_per_1k_input=i, credits_per_1k_output=o,
                     allowed_tiers=t, requires_opt_in=opt, is_active=True)
        for n, i, o, t, opt in ETAT_AVANT])
    db_session.commit()


def _credits_attendus(usd_mtok: Decimal) -> Decimal:
    """Crédits pour 1 000 jetons = (usd_mtok / 1000) / 0,002."""
    return usd_mtok / Decimal(1000) / DOLLARS_PAR_CREDIT


def _ecarts(lignes) -> list:
    """Écarts à la règle « 1 crédit = 0,002 $ » pour des lignes actives."""
    ecarts = []
    for p in lignes:
        if not p.is_active:
            continue
        reel = {
            "entree": p.credits_per_1k_input, "sortie": p.credits_per_1k_output,
            "lecture_cache": p.credits_per_1k_cache_read,
            "ecriture_5m": p.credits_per_1k_cache_write_5m,
            "ecriture_1h": p.credits_per_1k_cache_write_1h,
        }
        if p.model_name in TARIFS_PUBLICS_USD_MTOK:
            for cle, usd in TARIFS_PUBLICS_USD_MTOK[p.model_name].items():
                attendu = _credits_attendus(usd)
                if reel[cle] is None or Decimal(str(reel[cle])) != attendu:
                    ecarts.append(f"{p.model_name}.{cle} = {reel[cle]} ≠ {attendu}")
        elif p.model_name in LOCAUX_SPARK:
            if (Decimal(str(reel["entree"])), Decimal(str(reel["sortie"]))) != TARIF_LOCAL:
                ecarts.append(f"{p.model_name} (local) = {reel['entree']}/{reel['sortie']} ≠ 0,2/1")
            if any(reel[k] is not None for k in ("lecture_cache", "ecriture_5m", "ecriture_1h")):
                ecarts.append(f"{p.model_name} (local) porte un tarif de cache")
        else:
            ecarts.append(f"{p.model_name} actif sans tarif public connu ni exception locale déclarée")
    return ecarts


# ─────────────────────────────────────────────────────────────────────────────
# Point 4 — test de garde
# ─────────────────────────────────────────────────────────────────────────────


def test_garde_chaque_modele_actif_suit_un_credit_pour_0_002_dollar(db_session, etat_avant):
    _appliquer(db_session, "032")
    lignes = db_session.query(ModelPricing).all()
    actifs = sorted(p.model_name for p in lignes if p.is_active)
    assert actifs == sorted({"claude-sonnet-5-5", "claude-opus-5-5"} | LOCAUX_SPARK), actifs
    assert _ecarts(lignes) == []


def test_garde_le_debit_du_cache_suit_la_regle(db_session, etat_avant):
    """Le débit (pas seulement la table) : 1 million de jetons de chaque sorte, débités par
    `_credits_for_tokens`, coûtent tarif public / 0,002 $."""
    from app.services.credit_service import _credits_for_tokens
    _appliquer(db_session, "032")
    _appliquer(db_session, "039")   # 23/12/2026 : Opus et Sonnet 5.6, copiés des 5.5
    M = 1_000_000
    for modele, t in TARIFS_PUBLICS_USD_MTOK.items():
        p = db_session.get(ModelPricing, modele)
        assert _credits_for_tokens(p, M, 0) == t["entree"] / DOLLARS_PAR_CREDIT
        assert _credits_for_tokens(p, 0, M) == t["sortie"] / DOLLARS_PAR_CREDIT
        assert _credits_for_tokens(p, 0, 0, cache_read=M) == t["lecture_cache"] / DOLLARS_PAR_CREDIT
        assert _credits_for_tokens(p, 0, 0, cache_creation=M, cache_creation_1h=0) \
            == t["ecriture_5m"] / DOLLARS_PAR_CREDIT
        assert _credits_for_tokens(p, 0, 0, cache_creation=M, cache_creation_1h=M) \
            == t["ecriture_1h"] / DOLLARS_PAR_CREDIT


def test_garde_controle_negatif_un_ecart_est_detecte(db_session, etat_avant):
    """Le contrôle de garde n'est pas vide : l'ancien tarif d'Opus (5 / 25) et un modèle
    inconnu actif sont signalés."""
    _appliquer(db_session, "032")
    opus = db_session.get(ModelPricing, "claude-opus-5-5")
    opus.credits_per_1k_input, opus.credits_per_1k_output = 5, 25
    db_session.add(ModelPricing(model_name="modele-inconnu", credits_per_1k_input=1,
                                credits_per_1k_output=5, allowed_tiers="pro", is_active=True))
    db_session.commit()
    ecarts = _ecarts(db_session.query(ModelPricing).all())
    assert any(e.startswith("claude-opus-5-5.entree") for e in ecarts), ecarts
    assert any(e.startswith("claude-opus-5-5.sortie") for e in ecarts), ecarts
    assert any(e.startswith("modele-inconnu") for e in ecarts), ecarts


def test_garde_le_cout_interne_du_routeur_suit_les_memes_tarifs_publics():
    """Le coût interne (USD) du routeur et la lecture du cache par modèle concordent avec les
    tarifs publics du test : sinon crédits et dollars divergeraient sans que rien ne le dise."""
    import yaml
    from app.services.llm_router_service import (ECRITURE_CACHE_X, LECTURE_CACHE_X_PAR_MODELE,
                                                 LLMRouterService)
    conf = yaml.safe_load((BACKEND / "config" / "llm_routing.yaml").read_text())
    modeles = conf["providers"]["anthropic"]["models"]
    for alias in ("claude-sonnet", "claude-opus"):
        model_id = modeles[alias]["model_id"]
        t = TARIFS_PUBLICS_USD_MTOK[model_id]
        prix = conf["pricing"][f"anthropic/{alias}"]
        assert Decimal(str(prix["input"])) == t["entree"]
        assert Decimal(str(prix["output"])) == t["sortie"]
        assert Decimal(str(LECTURE_CACHE_X_PAR_MODELE[model_id])) * t["entree"] == t["lecture_cache"]
    assert Decimal(str(LLMRouterService.CACHE_ECRITURE_X)) * 2 == TARIFS_PUBLICS_USD_MTOK[
        "claude-sonnet-5-5"]["ecriture_5m"]
    assert Decimal(str(ECRITURE_CACHE_X["1h"])) * 2 == TARIFS_PUBLICS_USD_MTOK[
        "claude-sonnet-5-5"]["ecriture_1h"]


# ─────────────────────────────────────────────────────────────────────────────
# Point 2 — migration : valeurs, désactivations, refus explicite, retour arrière
# ─────────────────────────────────────────────────────────────────────────────


def test_migration_032_part_de_la_tete_031():
    m = _migration("032")
    assert m.down_revision == "031_fusion_atelier_studio"


def test_migration_032_desactive_haiku_et_les_anciens_modeles(db_session, etat_avant):
    _appliquer(db_session, "032")
    for nom in ("claude-haiku-4-5", "claude-haiku-4-5-20251001", "claude-haiku-4.5",
                "claude-opus-4-7", "claude-opus-5", "claude-sonnet-4-6", "claude-sonnet-5",
                "nemotron-lightning", "gpt-oss-120b", "qwen38", "deepseek-v4-pro-ga-260813"):
        assert db_session.get(ModelPricing, nom).is_active is False, nom
    # Rien n'est supprimé : l'historique garde le nom de chaque modèle facturé.
    assert db_session.query(ModelPricing).count() == len(ETAT_AVANT)
    # Paliers et opt-in inchangés pour les modèles actifs.
    opus = db_session.get(ModelPricing, "claude-opus-5-5")
    assert (opus.allowed_tiers, opus.requires_opt_in) == ("pro,team", True)
    assert db_session.get(ModelPricing, "nemotron-bolt").allowed_tiers == "free,pro,team"


def test_un_modele_desactive_est_refuse_explicitement(db_session, etat_avant):
    """Point 2 : un modèle inactif n'est jamais tarifé par un voisin (pas de repli silencieux)."""
    from app.services.credit_service import CreditService, UnknownModelError
    _appliquer(db_session, "032")
    s = CreditService(db_session)
    for nom in ("claude-haiku-4-5-20251001", "claude-sonnet-5", "anthropic/claude-opus-5",
                "claude-haiku-5-5"):
        with pytest.raises(UnknownModelError, match="absent de model_pricing"):
            s._resolve_pricing(nom)
    # Contrôle négatif : les modèles actifs se résolvent.
    assert s._resolve_pricing("anthropic/claude-sonnet-5-5").model_name == "claude-sonnet-5-5"


def test_migration_032_se_defait(db_session, etat_avant):
    _appliquer(db_session, "032")
    _appliquer(db_session, "032", "downgrade")
    # Lecture en SQL : après le retour arrière, les colonnes de cache n'existent plus et le
    # modèle ORM (qui les déclare) ne peut plus lire la table.
    from sqlalchemy import text
    with db_session.get_bind().connect() as conn:
        lignes = {r[0]: r[1:] for r in conn.execute(text(
            "SELECT model_name, credits_per_1k_input, credits_per_1k_output, is_active "
            "FROM model_pricing"))}
        colonnes = {r[0] for r in conn.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name='model_pricing'"))}
    for n, i, o, _t, _opt in ETAT_AVANT:
        entree, sortie, actif = lignes[n]
        assert actif is True, n
        assert (float(entree), float(sortie)) == (i, o), n
    assert "credits_per_1k_cache_read" not in colonnes
    # Le schéma de test vient de create_all : on remet les colonnes pour le démontage.
    _appliquer(db_session, "032")
