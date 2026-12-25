"""25/12/2026 — cohérence de la phase 5 entre les lots de Raj, contrôlée sans appel payé, avant Elena.

BUILD 205 : une page exigeait une permission que personne ne créait ou n'accordait, des pages n'étaient jamais activées, un
ensemble d'autorisations nommait une application inventée. Elena le voyait une fois sur deux. Chaque défaut vise le composant
à reprendre et dit quoi rendre.
"""
import re
from typing import Any, Dict, List

RACINE = "force-app/main/default/"


def _nom(chemin: str) -> str:
    return chemin.rsplit("/", 1)[-1].split(".")[0]


def _listes(op: Dict[str, Any], cle: str) -> List[str]:
    return [str(x.get("name") or x.get("application") or "") if isinstance(x, dict) else str(x) for x in op.get(cle) or []]


def defauts(operations: List[Dict[str, Any]], files: Dict[str, str]) -> List[Dict[str, str]]:
    sortie: List[Dict[str, str]] = []

    def noter(cible, texte):
        sortie.append({"severity": "critical", "file": cible, "issue": texte})

    ensembles = [o for o in operations or [] if o.get("type") == "create_permission_set"]
    fichiers_droits = "\n".join(str(t) for c, t in (files or {}).items() if c.endswith(".permissionset-meta.xml"))
    creees = {_nom(c): c for c in files or {} if c.startswith(f"{RACINE}customPermissions/")}
    accordees = {p for o in ensembles for p in _listes(o, "custom_permissions")}
    accordees |= {p for p in creees if f"<name>{p}</name>" in fichiers_droits}
    for chemin, texte in (files or {}).items():
        if not chemin.startswith(f"{RACINE}flexipages/"):
            continue
        for p in sorted(set(re.findall(r"CustomPermission\.(\w+)", str(texte))) - set(creees)):
            noter(chemin, f"custom permission {p} does not exist: return also {RACINE}customPermissions/{p}.customPermission-meta.xml, "
                          f"and a create_permission_set operation with \"custom_permissions\": [\"{p}\"] for each set that needs it")
    for p in sorted(set(creees) - accordees):
        noter(creees[p], f"custom permission {p} is granted by no permission set: return this file again, and a "
                         f"create_permission_set operation with only its api_name and \"custom_permissions\": [\"{p}\"] for each "
                         "existing set that needs it")

    activations = "\n".join(str(t) for c, t in (files or {}).items() if c.endswith((".object-meta.xml", ".app-meta.xml")))
    for chemin, texte in (files or {}).items():
        if chemin.startswith(f"{RACINE}flexipages/") and "<type>RecordPage</type>" in str(texte) \
                and f"<content>{_nom(chemin)}</content>" not in activations:
            objet = (re.search(r"<sobjectType>(\w+)</sobjectType>", str(texte)) or [None, "Object"])[1]
            noter(chemin, f"this record page is never activated. If the task makes it the org default: return also {RACINE}objects/{objet}/"
                          f"{objet}.object-meta.xml with only its <actionOverrides>. If it is for one application only: return "
                          f"{RACINE}applications/<App>.app-meta.xml with only its <actionOverrides>, each with "
                          f"<pageOrSobjectType>{objet}</pageOrSobjectType>. Both files complete the existing ones")

    applications = {_nom(c) for c in files or {} if c.startswith(f"{RACINE}applications/")}
    if applications:  # sans application livrée, elle peut déjà être dans l'org : Salesforce tranchera
        for o in ensembles:
            for a in _listes(o, "application_visibilities"):
                if a and a not in applications and not a.lower().startswith("standard__"):
                    noter(str(o.get("api_name")), f"application {a} is created by nobody; this phase creates: {', '.join(sorted(applications))}")
    elif any(_listes(o, "application_visibilities") for o in ensembles) and not files:
        for o in ensembles:
            for a in _listes(o, "application_visibilities"):
                if a and not a.lower().startswith("standard__"):
                    noter(str(o.get("api_name")), f"application {a} is created by nobody in this phase")

    partage = any("<folderShares" in str(t) for c, t in (files or {}).items() if c.endswith(".reportFolder-meta.xml"))
    for chemin, texte in (files or {}).items():
        if partage and chemin.endswith(".dashboardFolder-meta.xml") and "<folderShares" not in re.sub(r"<!--.*?-->", "", str(texte), flags=re.DOTALL):
            noter(chemin, "the report folder is shared but this dashboard folder is not: copy the <folderShares> of the report folder")
    return sortie
