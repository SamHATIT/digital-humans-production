"""S5 (23/12/2026) — lire l'org du client sans confondre « vide » et « pas lu ».

Constat (exécutions 201 à 204) : l'état des lieux annonçait 0 objet et une édition « Unknown ». Exécuté
sur l'org Developer Edition de la 204 : `sf sobject list --sobject-type all` sort en erreur 2,
« Nonexistent flag: --sobject-type » (l'option est `--sobject`), et l'échec était ignoré ; `sf org display`
ne donne pas l'édition, qui se lit dans l'objet `Organization`. La même org a 1 740 objets.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from app.utils.redaction import expurger

logger = logging.getLogger(__name__)

REQUETE_ORGANISATION = "SELECT OrganizationType, IsSandbox, InstanceName FROM Organization"


def resultat(retour: Any, attendu: type) -> Tuple[Optional[Any], Optional[str]]:
    """(résultat, None) si la commande a réussi et rend le type attendu ; (None, cause) sinon."""
    try:
        corps = json.loads(retour.stdout or "")
    except (TypeError, ValueError):
        corps = None
    if retour.returncode != 0:
        message = corps.get("message") if isinstance(corps, dict) else None
        message = message or (retour.stderr or "").strip() or (retour.stdout or "").strip() or "sans message"
        return None, f"code {retour.returncode} : {expurger(str(message))[:200]}"
    valeur = corps.get("result") if isinstance(corps, dict) else None
    if not isinstance(valeur, attendu):
        return None, "réponse illisible"
    return valeur, None


def commande_objets(cible: str) -> List[str]:
    return ["sf", "sobject", "list", "--sobject", "all", "--target-org", cible, "--json"]


def commande_organisation(cible: str) -> List[str]:
    return ["sf", "data", "query", "--query", REQUETE_ORGANISATION, "--target-org", cible, "--json"]


def decrire_organisation(valeur: Optional[dict]) -> Dict[str, Any]:
    """Édition, sandbox et instance, d'après l'objet `Organization`."""
    lignes = (valeur or {}).get("records") or []
    ligne = lignes[0] if lignes and isinstance(lignes[0], dict) else {}
    sortie = {"edition": ligne.get("OrganizationType"), "isSandbox": ligne.get("IsSandbox"),
              "instanceName": ligne.get("InstanceName")}
    return {k: v for k, v in sortie.items() if v is not None}


def noter_echec(metadata: Dict[str, Any], lecture: str, cause: str) -> None:
    logger.error(f"[Metadata] ❌ lecture « {lecture} » en échec : {cause}")
    metadata.setdefault("lectures_en_echec", {})[lecture] = cause


def texte_echecs(metadata: Dict[str, Any]) -> str:
    return " ; ".join(f"{k} ({v})" for k, v in (metadata.get("lectures_en_echec") or {}).items())
