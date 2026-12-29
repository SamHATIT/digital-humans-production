"""29/12/2026 — les prérequis nommés d'une tâche deviennent des dépendances.

SDS de la 206 : 15 tâches de construction sur 49 n'avaient aucune dépendance, alors que 14 nommaient leurs prérequis. Un lot ne connaît
pas les numéros des autres : il écrit des noms de composants (`prerequisites`). Tout est connu une fois le WBS assemblé ; le code
relie donc chaque nom à la tâche qui crée ce composant. Jamais de boucle, jamais d'attente d'une phase du BUILD livrée plus tard.
"""
import json
import re
from typing import Any, Dict, List, Optional

from app.services.mise_en_production import _agent, _taches, _type, relier

_JETON = re.compile(r"[A-Za-z]\w*__c\.[A-Za-z]\w*|(?:Account|Contact|Lead|Case|Opportunity|User|Task)\.[A-Za-z]\w*|[A-Za-z]\w*_\w+")
_MODELE = ("dev_data_model", "dev_formula")
_CREE = re.compile(r"\b(?:cré|constru|configur|ajout|dévelop|develop|creat|build|configure|add|implement|écri|assembl)", re.I)


def construit(t: Dict[str, Any]) -> bool:
    return _type(t).startswith(("dev_", "config_", "setup_permissions")) and _agent(t) in ("raj", "diego", "zara")


def _mot(nom: str, texte: str) -> bool:
    return re.search(rf"(?<![\w.]){re.escape(nom)}(?!\w)", texte) is not None


def createur(nom: str, taches: List[Dict[str, Any]]) -> Optional[str]:
    """Identifiant de la tâche qui crée ce composant ; None si aucune ne le fait à coup sûr."""
    candidates = [t for t in taches if construit(t)]
    if "." in nom:
        objet, champ = nom.split(".", 1)
        modele = [t for t in candidates if _type(t) in _MODELE and _mot(objet, json.dumps(t, ensure_ascii=False))]
        trouve = next((t for t in modele if _mot(champ, json.dumps(t.get("implementation_spec") or t.get("name"), ensure_ascii=False))), None)
        return trouve["id"] if trouve else createur(objet, taches) if objet.endswith("__c") else None
    if nom.endswith("__c"):
        candidates = [t for t in candidates if _type(t) in _MODELE]
    # Le nom d'une tâche dit ce qu'elle crée ; sa description cite aussi ce qu'elle utilise.
    trouve = next((t for t in candidates if _mot(nom, str(t.get("name") or "")) and _CREE.search(str(t.get("name") or ""))), None)
    return trouve["id"] if trouve else None


def completer(wbs: Dict[str, Any]) -> int:
    """Relie en place ; rend le nombre de liens ajoutés. Une tâche de construction sans aucune dépendance attend au moins
    la vérification de l'org cible."""
    from app.services.wbs_par_destinataire import developpement_par_phase_build
    taches = [t for t in _taches(wbs) if t.get("id")]
    phase = {i: n for n, ids in developpement_par_phase_build(wbs).items() for i in ids}
    socle = next((t["id"] for t in taches if _type(t) == "setup_environment" and _agent(t) == "jordan"), None)
    ajouts = 0
    for t in taches:
        if not construit(t):
            continue
        noms = {n for p in t.get("prerequisites") or [] for n in _JETON.findall(str(p))}
        for nom in sorted(noms):
            cible = createur(nom, taches)
            if not cible or cible == t["id"] or cible in (t.get("dependencies") or []):
                continue
            if phase.get(cible, 0) > phase.get(t["id"], 99):
                continue
            ajouts += relier(taches, t, cible)
        if not t.get("dependencies") and socle:
            ajouts += relier(taches, t, socle)
    return ajouts
