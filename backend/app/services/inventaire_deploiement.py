"""29/12/2026 — l'inventaire de déploiement (section 12.2) est complété d'après la conception et le WBS.

SDS de la 206 : « les 7 règles d'Enrollment__c », quatre nommées. Jordan l'avait dit : les trois autres noms ne lui avaient pas été
transmis. Un package.xml bâti sur cette liste aurait été incomplet. Module pur : bibliothèque standard seulement.
"""
import copy
import re
from typing import Any, Dict, Iterator, List, Tuple

LISTES = (("Flow", "automation_design", "flows"), ("ApexClass", "automation_design", "apex_classes"),
          ("ApexTrigger", "automation_design", "apex_triggers"), ("LightningComponentBundle", "ui_components", "lwc_components"),
          ("CustomObject", "data_model", "custom_objects"), ("PermissionSet", "security_model", "permission_sets"))
_CONDITION = ("formula", "error_condition_formula", "error_condition", "error_message", "condition")
_API = re.compile(r"^[A-Za-z]\w*$")


def _nom(o: Any) -> str:
    v = (o.get("api_name") or o.get("name") or "") if isinstance(o, dict) else o if isinstance(o, str) else ""
    return v if _API.match(str(v)) else ""  # « Atelier Accueil » est un libellé, pas un nom d'API


def _regles(noeud: Any, objet: str = "") -> Iterator[str]:
    if isinstance(noeud, dict):
        o = noeud.get("object_api_name") or noeud.get("object") or objet
        objet = o if isinstance(o, str) and _API.match(o) else objet
        nom = noeud.get("rule_name") or noeud.get("api_name") or noeud.get("name")
        if isinstance(nom, str) and _API.match(nom) and any(k in noeud for k in _CONDITION):
            yield f"{objet}.{nom}" if objet else nom
            return
        for v in noeud.values():
            yield from _regles(v, objet)
    elif isinstance(noeud, list):
        for v in noeud:
            yield from _regles(v, objet)


def attendus(conception: Dict[str, Any], wbs: Dict[str, Any]) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    for type_, section, cle in LISTES:
        out += [(type_, n) for x in ((conception or {}).get(section) or {}).get(cle) or [] if (n := _nom(x))]
    for p in (wbs or {}).get("phases") or []:
        for t in p.get("tasks") or []:
            nom = str(t.get("name") or "")
            if str(t.get("task_type") or "").lower() == "dev_validation" and not re.search(r"doubl|duplicate|matching", nom, re.I):
                out += [("ValidationRule", r) for r in _regles(t.get("implementation_spec"))]
    return list(dict.fromkeys(out))


def completer(inventaire: List[Dict[str, Any]], conception: Dict[str, Any], wbs: Dict[str, Any], langue: str = "fr") -> List[Dict[str, Any]]:
    """Copie de l'inventaire où rien de nommé ne manque. Un inventaire absent reste absent : ce n'est pas à nous de l'écrire."""
    if not inventaire:
        return inventaire
    neuf = copy.deepcopy(inventaire)
    lignes = [x for x in neuf if isinstance(x, dict)]
    for type_, nom in attendus(conception, wbs):
        court = nom.split(".")[-1]
        if any(re.search(rf"(?<!\w){re.escape(court)}(?!\w)", str(c)) for x in lignes if _meme(x, type_) for c in x.get("components") or []):
            continue
        ligne = next((x for x in lignes if _meme(x, type_) and isinstance(x.get("components"), list)), None)
        if ligne is None:
            ligne = {"component_type": type_, "components": [], "deploy_order": None,
                     "notes": "Ligne ajoutée d'après la conception." if langue == "fr" else "Row added from the design."}
            neuf.append(ligne)
            lignes.append(ligne)
        ligne["components"].append(nom)
    return neuf


def _meme(ligne: Dict[str, Any], type_: str) -> bool:
    lu = re.sub(r"[^a-z]", "", str(ligne.get("component_type") or "").lower()).rstrip("s")
    alias = {"lightningcomponentbundle": ("lwc", "lightningwebcomponent"), "apexclass": ("apexclasse",)}
    t = type_.lower()
    return lu == t or t in lu or lu in alias.get(t, ())
