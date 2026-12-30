"""29/12/2026 — la mise en production du client dans le WBS.

SDS de la 205 (contrôle qualité) : aucune tâche ne portait la promotion en production, et les données réelles étaient chargées
avant la recette. Règle écrite par le code, sans modèle : recette validée → mise en production → données réelles.
"""
import re
from typing import Any, Dict, List

_PRODUCTION = re.compile(r"\b(?:en|in|to|vers la|into) (?:la )?prod(?:uction)?\b|\bPROD\b|mise en production|go-?live deployment", re.I)
_AISHA = {"aisha", "data"}
_CHARGE = re.compile(r"\b(?:charger|chargement|importer|import|upsert|insérer|load|loading|reprise réelle)\b", re.I)
_AVANT_CHARGE = re.compile(r"\b(?:essai|essayer|tester|test|répét\w*|rehears\w*|trial|dry|prépar\w*|prepar\w*|analys\w*|nettoy\w*|clean\w*|mapping|"
                           r"rapproch\w*|réconcil\w*|reconcil\w*|contrôl\w*|valid\w*)\b", re.I)

REPRISE = {
    "fr": ("Essai sur données fictives, avant la recette : ", "Charger les données réelles du client en production, après la mise en production",
           ["Données réelles chargées en production", "Compte rendu de rapprochement avec la source", "Fichiers des rejets traités"],
           ["Le chargement suit la procédure essayée avant la recette", "Les volumes et un échantillon sont rapprochés de la source",
            "Le client valide le rapprochement"]),
    "en": ("Trial with fictitious data, before user acceptance: ", "Load the client's real data into production, after the production release",
           ["Real data loaded into production", "Reconciliation report against the source", "Rejected rows processed"],
           ["The load follows the procedure tried before user acceptance", "Volumes and a sample are reconciled with the source",
            "The client signs off the reconciliation"]),
}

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


def est_chargement(t: Dict[str, Any]) -> bool:
    """Une tâche d'Aisha qui charge des données (ni préparation, ni essai, ni contrôle), quel que soit son type : dans la 206,
    « Charger les foyers et les participants » était typée `dev_data_model`."""
    nom = str(t.get("name") or "")
    return _agent(t) in _AISHA and bool(_CHARGE.search(nom)) and not _AVANT_CHARGE.search(nom)


def ancetres(taches: List[Dict[str, Any]], depart: List[str]) -> set:
    deps = {t["id"]: list(t.get("dependencies") or []) for t in taches if t.get("id")}
    vus: set = set()
    pile = list(depart)
    while pile:
        for d in deps.get(pile.pop(), []):
            if d not in vus:
                vus.add(d)
                pile.append(d)
    return vus


def _suivant(taches: List[Dict[str, Any]]) -> str:
    return f"TASK-{max([int(m.group(1)) for t in taches if (m := re.search(r'(\d+)$', str(t.get('id'))))] or [0]) + 1:03d}"


def _ordonner_les_donnees(wbs: Dict[str, Any], taches: List[Dict[str, Any]], promotion: Dict[str, Any], langue: str) -> None:
    """206 : le chargement précédait la recette, qui s'appuyait dessus. Ce que la recette attend devient l'essai, dit comme
    tel ; les données réelles se chargent après la mise en production, dans une tâche à elles."""
    prefixe, nom, livrables, criteres = REPRISE[langue]
    avant = ancetres(taches, [promotion["id"]])
    charges = [t for t in taches if est_chargement(t)]
    essais = [t for t in charges if t["id"] in avant and not _PRODUCTION.search(str(t.get("name") or ""))]
    for t in charges:
        if t not in essais:
            relier(taches, t, promotion["id"])
    for t in essais:
        t["name"] = prefixe + t["name"][:1].lower() + t["name"][1:]
    if essais and len(essais) == len(charges):
        tache = {"id": _suivant(taches), "name": nom, "task_type": "deploy_execute", "gap_refs": list(essais[0].get("gap_refs") or []),
                 "uc_refs": list(essais[0].get("uc_refs") or []), "assigned_agent": "Aisha",
                 "effort_days": round(sum(float(t.get("effort_days") or 0) for t in essais), 2) or 1,
                 "dependencies": [promotion["id"]], "priority": "HIGH", "deliverables": livrables, "validation_criteria": criteres,
                 "test_approach": criteres[1]}
        phase = next(p for p in wbs["phases"] if promotion in (p.get("tasks") or []))
        phase["tasks"].append(tache)
        taches.append(tache)
        part = (wbs.get("resource_allocation") or {}).get("Aisha")
        if isinstance(part, dict):
            part["task_count"] = (part.get("task_count") or 0) + 1
            part["effort_days"] = (part.get("effort_days") or 0) + tache["effort_days"]


_DECISION = re.compile(r"\bgo\s*(?:/|ou|or|-)?\s*no[\s-]?go\b|préparation à la mise en (?:service|production)|(?:go-?live|release) readiness", re.I)
_CONTROLE = re.compile(r"\b(?:contrôl\w*|vérifi\w*|check\w*|verif\w*|smoke|charger|chargement|load\w*|import\w*)\b", re.I)
_PREPARE = re.compile(r"\b(?:prépar\w*|prepar\w*|sauvegard\w*|back ?up\w*|rédig\w*|plan\w*)\b", re.I)
#: 207 : neuf revues d'architecture à 0,001 jour, soit quelques secondes.
JOURS_MINIMUM = 0.25


def _decision_avant_la_production(taches: List[Dict[str, Any]], promotion: Dict[str, Any]) -> None:
    """207 : la décision de mise en service attendait un contrôle fait en production, et la mise en production ne l'attendait
    pas. Ordre écrit par le code : décision → mise en production → ce qui se contrôle ou se charge en production."""
    decisions = [t for t in taches if t is not promotion and _DECISION.search(str(t.get("name") or ""))]
    apres = [t for t in taches if t is not promotion and t not in decisions and _agent(t) in _AISHA | {"elena", "qa"}
             and _PRODUCTION.search(str(t.get("name") or "")) and _CONTROLE.search(str(t.get("name") or ""))
             and not _PREPARE.search(str(t.get("name") or ""))]
    ids_apres = {t["id"] for t in apres}
    par_id = {t["id"]: t for t in taches if t.get("id")}
    avant = ancetres(taches, [promotion["id"], *(d["id"] for d in decisions)]) | {d["id"] for d in decisions}
    for t in taches:  # rien de ce qui précède la mise en production n'attend ce qui s'y fait
        if t.get("id") in avant and t["id"] not in ids_apres:
            restes: List[str] = []
            pile = list(t.get("dependencies") or [])
            while pile:  # une attente retirée laisse la place à ce que la tâche retirée attendait elle-même
                x = pile.pop(0)
                if x in ids_apres:
                    pile += [y for y in par_id[x].get("dependencies") or [] if y not in restes + pile]
                elif x not in (promotion["id"], t["id"]) and x not in restes:
                    restes.append(x)
            t["dependencies"] = restes
    for d in decisions:
        relier(taches, promotion, d["id"])
    for t in apres:
        relier(taches, t, promotion["id"])


def _charges_credibles(wbs: Dict[str, Any], taches: List[Dict[str, Any]]) -> None:
    for t in taches:
        try:
            jours = float(t.get("effort_days"))
        except (TypeError, ValueError):
            continue
        if 0 < jours < 0.05:
            t["effort_days"] = JOURS_MINIMUM
            for agent, part in (wbs.get("resource_allocation") or {}).items():
                if isinstance(part, dict) and agent.lower() == _agent(t):
                    part["effort_days"] = round(float(part.get("effort_days") or 0) - jours + JOURS_MINIMUM, 3)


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
    _decision_avant_la_production(taches, promotion)
    _charges_credibles(wbs, taches)
    _ordonner_les_donnees(wbs, taches, promotion, "fr" if (langue or "fr").startswith("fr") else "en")
    return wbs
