"""29/12/2026 — la mise en production du client dans le WBS.

SDS de la 205 (contrôle qualité) : aucune tâche ne portait la promotion en production, et les données réelles étaient chargées
avant la recette. Règle écrite par le code, sans modèle : recette validée → mise en production → données réelles.
"""
import re
from typing import Any, Dict, List

_PRODUCTION = re.compile(r"\b(?:en|in|to|vers la|into) (?:la )?prod(?:uction)?\b|\bPROD\b|mise en production|go-?live deployment", re.I)
_AISHA = {"aisha", "data"}

TEXTES = {
    "fr": ("Mise en production", "Mettre la solution en production, après la recette validée",
           ["Solution déployée en production", "Automatisations activées", "Ensembles d'autorisations affectés"],
           ["Le procès-verbal de recette est signé", "Le déploiement est d'abord validé sans être appliqué",
            "Un contrôle rapide en production est consigné"]),
    "en": ("Production release", "Release the solution to production, after user acceptance is signed off",
           ["Solution deployed to production", "Automations activated", "Permission sets assigned"],
           ["The acceptance report is signed", "The deployment is validated before it is applied", "A smoke test in production is recorded"]),
}


def _taches(wbs: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [t for p in wbs.get("phases") or [] for t in p.get("tasks") or [] if isinstance(t, dict)]


def _type(t: Dict[str, Any]) -> str:
    return str(t.get("task_type") or "").lower()


def _agent(t: Dict[str, Any]) -> str:
    return str(t.get("assigned_agent") or "").lower()


def est_mise_en_production(t: Dict[str, Any]) -> bool:
    """La promotion de la solution (pas un chargement de données, pas un déploiement de phase du BUILD)."""
    return _type(t) == "deploy_execute" and _agent(t) not in _AISHA and bool(_PRODUCTION.search(str(t.get("name") or "")))


def cycle(deps: Dict[str, List[str]]) -> bool:
    etat: Dict[str, int] = {}

    def voir(n: str) -> bool:
        if etat.get(n) == 1:
            return True
        if etat.get(n) == 2 or n not in deps:
            return False
        etat[n] = 1
        boucle = any(voir(d) for d in deps[n])
        etat[n] = 2
        return boucle
    return any(voir(n) for n in deps)


def relier(taches: List[Dict[str, Any]], tache: Dict[str, Any], vers: str) -> bool:
    """`tache` attend `vers`, sauf si cela fermait une boucle."""
    avant = list(tache.get("dependencies") or [])
    if vers in avant:
        return True
    tache["dependencies"] = avant + [vers]
    if cycle({t["id"]: list(t.get("dependencies") or []) for t in taches if t.get("id")}):
        tache["dependencies"] = avant
        return False
    return True


def completer(wbs: Dict[str, Any], langue: str = "fr") -> Dict[str, Any]:
    """Ajoute la mise en production si elle manque, et l'ordre recette → production → données réelles."""
    taches = _taches(wbs)
    if not any(_type(t).startswith("dev_") for t in taches):
        return wbs  # rien à livrer
    recettes = [t["id"] for t in taches if _type(t) == "test_uat" and t.get("id")]
    attendues = {d for t in taches if t.get("id") in recettes for d in t.get("dependencies") or []}
    fin_recette = [r for r in recettes if r not in attendues]
    promotion = next((t for t in taches if est_mise_en_production(t)), None)
    if promotion is None:
        phase, nom, livrables, criteres = TEXTES["fr" if (langue or "fr").startswith("fr") else "en"]
        numeros = [int(m.group(1)) for t in taches if (m := re.search(r"(\d+)$", str(t.get("id"))))]
        deploiements = [t["id"] for t in taches if _type(t) == "deploy_execute" and _agent(t) not in _AISHA and t.get("id")]
        promotion = {"id": f"TASK-{max(numeros or [0]) + 1:03d}", "name": nom, "task_type": "deploy_execute", "gap_refs": [], "uc_refs": [],
                     "assigned_agent": "Jordan", "effort_days": 1, "dependencies": deploiements, "priority": "HIGH",
                     "deliverables": livrables, "validation_criteria": criteres, "test_approach": criteres[-1]}
        wbs["phases"].append({"id": f"PHASE-{len(wbs['phases']) + 1:02d}", "name": phase, "tasks": [promotion]})
        taches.append(promotion)
        part = (wbs.get("resource_allocation") or {}).get("Jordan")
        if isinstance(part, dict):
            part["task_count"] = (part.get("task_count") or 0) + 1
            part["effort_days"] = (part.get("effort_days") or 0) + 1
    for r in fin_recette:
        relier(taches, promotion, r)
    for t in taches:
        if _agent(t) in _AISHA and _type(t) in ("deploy_execute", "deploy_validate") and _PRODUCTION.search(str(t.get("name") or "")):
            relier(taches, t, promotion["id"])
    return wbs
