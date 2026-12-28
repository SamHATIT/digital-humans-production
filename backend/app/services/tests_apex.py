"""28/12/2026 (B14, B15) — les tests Apex d'un BUILD : ce que leur auteur doit savoir, et leur résultat dans l'org.

BUILD 205 : 33 tests sur 58 échouaient une fois déployés. Diego les écrit en phase 2 sans connaître les règles de validation
(phase 4) ni les droits (phase 5), et personne ne les lançait : la tâche s'affichait « terminée ».
"""
import re
from typing import Any, Dict, List

COUVERTURE_MIN = 75.0
_EST_TEST = re.compile(r"@istest\b", re.IGNORECASE)


def est_un_test(code: str) -> bool:
    """Une classe de test, annotée avant sa déclaration (et non une classe qui contient le mot)."""
    return bool(_EST_TEST.search(str(code).split("{", 1)[0]))


def tache_de_test(tache: Dict[str, Any]) -> bool:
    return "test" in str(tache.get("task_type") or "").lower() or bool(re.search(r"\w+Test\b", str(tache.get("name") or "")))


def regles_actives(taches: List[Dict[str, Any]], limite: int = 45000) -> str:
    """Règles de validation, droits et automatisations du WBS : tout ce qui sera actif quand les tests tourneront."""
    groupes = (("Validation rules", ("dev_validation",)), ("Permission sets", ("config_profiles", "setup_permissions")),
               ("Flows", ("dev_flow",)))
    sortie, reste = [], limite
    for titre, types in groupes:
        for t in taches or []:
            if str(t.get("task_type") or "").lower() not in types:
                continue
            texte = f"#### {titre} — {t.get('name') or ''}\n{t.get('description') or ''}"
            if len(texte) > reste:
                texte = f"#### {titre} — {t.get('name') or ''}\n(too long to show here)"
            reste -= len(texte)
            sortie.append(texte)
    if not sortie:
        return ""
    return ("### RULES ACTIVE WHEN THE TESTS RUN (validation rules, permission sets, flows — deployed after this class, but before "
            "its tests run)\nTest data must satisfy EVERY validation rule: record types and picklist values, required statuses on "
            "insert, allowed status transitions one by one, dates. Under System.runAs a user, set only fields that user may edit, and "
            "never a field filled by a flow, a formula or a roll-up.\n" + "\n\n".join(sortie))


def code_teste(lots: List[Dict[str, Any]], limite: int = 60000) -> str:
    """Classes et déclencheurs déjà écrits dans la phase, sans les tests : l'auteur d'un test lit ce qu'il teste."""
    sortie, reste = [], limite
    for lot in lots or []:
        for chemin, texte in (lot.get("files") or {}).items():
            if not chemin.endswith((".cls", ".trigger")) or est_un_test(texte):
                continue
            nom = chemin.rsplit("/", 1)[-1]
            if len(texte) > reste:
                sortie.append(f"#### {nom}\n(too long to show here)")
                continue
            reste -= len(texte)
            sortie.append(f"#### {nom}\n```\n{texte}\n```")
    return ("### CODE UNDER TEST (already written; call it exactly as it is, do not return it)\n" + "\n".join(sortie)) if sortie else ""


def resultat(reponse: Dict[str, Any], classes: List[str]) -> Dict[str, Any]:
    """Réponse de `sf apex run test` -> {ok, lances, echecs, couverture, erreur}. Une réponse sans test est une erreur, jamais un succès."""
    r = reponse.get("result") if isinstance(reponse.get("result"), dict) else {}
    tests = r.get("tests") or []
    if not tests:
        return {"ok": False, "lances": 0, "echecs": [], "couverture": None,
                "erreur": str(reponse.get("message") or reponse.get("error") or "aucun test execute")[:600]}
    echecs = []
    for t in tests:
        if t.get("Outcome") != "Pass":
            nom = str(t.get("FullName") or "")
            echecs.append({"classe": nom.split(".")[0], "methode": nom.split(".")[-1],
                           "message": str(t.get("Message") or t.get("Outcome") or "")[:700], "pile": str(t.get("StackTrace") or "")[:400]})
    en_echec = int((r.get("summary") or {}).get("failing") or 0)
    if en_echec and not echecs:  # la préparation commune des tests (@testSetup) n'est pas dans la liste
        return {"ok": False, "lances": len(tests), "echecs": [], "couverture": None,
                "erreur": f"{en_echec} echec(s) annonce(s) par Salesforce sans detail"}
    livrees = {c.lower() for c in classes}
    lignes = [c for c in ((r.get("coverage") or {}).get("coverage") or []) if str(c.get("name") or "").lower() in livrees]
    total = sum(int(c.get("totalLines") or 0) for c in lignes)
    couvertes = sum(int(c.get("totalCovered") or 0) for c in lignes)
    couverture = round(100 * couvertes / total, 1) if total else None
    return {"ok": not echecs and (couverture is None or couverture >= COUVERTURE_MIN), "lances": len(tests), "echecs": echecs,
            "couverture": couverture, "erreur": None,
            "jamais_executees": sorted(livrees - {str(c.get("name") or "").lower() for c in lignes})}


def affaibli(avant: str, apres: str) -> str:
    """Raison pour laquelle une correction affaiblit un test, ou chaîne vide. Un test qui passe parce qu'il ne vérifie plus
    rien est pire qu'un test rouge."""
    def methodes(code):
        return set(re.findall(r"@istest(?:\s*\([^)]*\))?\s+(?:private\s+|public\s+)?static\s+void\s+(\w+)", code, re.IGNORECASE)) \
            | set(re.findall(r"static\s+testmethod\s+void\s+(\w+)", code, re.IGNORECASE))

    def assertions(code):
        return len(re.findall(r"\b(?:System\.)?assert(?:Equals|NotEquals)?\s*\(|\bAssert\.\w+\s*\(", code, re.IGNORECASE))
    perdues = methodes(avant) - methodes(apres)
    if perdues:
        return f"test methods removed: {', '.join(sorted(perdues))}"
    if assertions(apres) < assertions(avant):
        return f"{assertions(avant)} assertions before, {assertions(apres)} after"
    if re.search(r"SeeAllData\s*=\s*true", apres, re.IGNORECASE) and not re.search(r"SeeAllData\s*=\s*true", avant, re.IGNORECASE):
        return "SeeAllData=true was added"
    return ""


def consigne(classe: str, echecs: List[Dict[str, str]], code: str) -> str:
    lignes = "\n".join(f"- {e['methode']}: {e['message']}{' | ' + e['pile'] if e['pile'] else ''}" for e in echecs)
    return (f"The test class {classe} is deployed, but these tests FAIL in the org:\n{lignes}\n\n"
            "The rules and permission sets given in the task are the specification. When the test data breaks one of them, fix the "
            "test. Never remove a test method or an assertion, never weaken one, never add SeeAllData=true. Fix a production class "
            "only if it contradicts the specification, and return it too. Return the complete test class.\n\n"
            f"YOUR PREVIOUS VERSION\n```\n// FILE: force-app/main/default/classes/{classe}.cls\n{code}\n```")
