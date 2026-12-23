"""Phase 6 du BUILD : les étapes de chargement d'Aisha (B9, 23/12/2026).

Avant : le prompt d'Aisha demandait un objet JSON que son analyseur ne lisait pas (il cherche des blocs de
fichiers), donc rien n'était jamais rendu ; et des fichiers rendus n'auraient pas été chargés, la phase se
disant « réussie » avec zéro enregistrement.

Aisha rend maintenant des fichiers (CSV, Apex anonyme) et un plan : la liste ordonnée des étapes à exécuter.
Ce module est pur : lecture, contrôle, et droits de lecture-écriture nécessaires au chargement.
"""
from __future__ import annotations

import csv
import io
import json
import re
from typing import Any, Dict, List, Optional

UPSERT, APEX, CONTROLE = "upsert", "apex", "check"

#: Un champ créé par déploiement n'est visible de personne tant qu'aucun droit n'est posé, administrateur
#: compris (constaté le 23/12 sur les champs du 15/11 : « No such column »). Ensemble attribué le temps du
#: chargement à l'utilisateur connecté, puis retiré.
ENSEMBLE_CHARGEMENT = "DH_Chargement_Donnees"

_NOM_API = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
#: Effacer des données chez le client n'est pas l'affaire d'un script généré.
_EFFACEMENT = re.compile(r"\b(?:delete\s+(?:\[|[A-Za-z_])|Database\s*\.\s*(?:delete\w*|emptyRecycleBin)|undelete\s)", re.I)
_COMMENTAIRE = re.compile(r"//[^\n]*|/\*.*?\*/|'(?:\\\\.|[^'\\\\])*'", re.S)
_PLAN = re.compile(r"```json\s*\n(.*?)```", re.S | re.I)


def lire_plan(reponse: str) -> List[Dict[str, Any]]:
    """Étapes du dernier bloc ```json portant `steps`. Un plan illisible lève ValueError : le taire ferait
    passer un chargement non exécuté pour un succès."""
    for bloc in reversed(_PLAN.findall(reponse or "")):
        try:
            donnees = json.loads(bloc)
        except json.JSONDecodeError as e:
            raise ValueError(f"plan de chargement illisible : {e}") from None
        if isinstance(donnees, dict) and isinstance(donnees.get("steps"), list):
            return [e for e in donnees["steps"] if isinstance(e, dict)]
    raise ValueError('aucun plan de chargement (bloc ```json avec "steps")')


def defauts(etapes: List[Dict[str, Any]], fichiers: Dict[str, str],
            champs_crees: Optional[Dict[str, List[str]]] = None) -> List[Dict[str, str]]:
    """Défauts `{file, severity, issue}` qui rendraient une étape impossible ou dangereuse. `champs_crees` :
    champs des objets que ce BUILD a créés (leurs seuls champs personnalisés) ; une colonne qui n'en fait pas
    partie est une invention. Un objet qui existait déjà dans l'org n'est pas contrôlé ici."""
    sortie = []

    def noter(ou, cause):
        sortie.append({"file": str(ou or "plan"), "severity": "critical", "issue": cause})

    for e in etapes or []:
        type_, f = e.get("type"), e.get("file")
        if type_ == CONTROLE:
            if not re.match(r"\s*SELECT\b", str(e.get("query") or ""), re.I):
                noter(f, "a check step needs a SELECT query")
            continue
        if type_ not in (UPSERT, APEX):
            noter(f, f"unknown step type {type_!r}")
            continue
        if f not in fichiers:
            noter(f, "file named by the plan but not provided")
            continue
        if type_ == APEX:
            if _EFFACEMENT.search(_COMMENTAIRE.sub(" ", fichiers[f])):
                noter(f, "the script deletes records: not allowed, leave deletions to the client")
            continue
        for cle in ("object", "external_id"):
            if not _NOM_API.match(str(e.get(cle) or "")):
                noter(f, f"upsert step without a valid {cle}")
        lignes = [x for x in csv.reader(io.StringIO(fichiers[f])) if any(c.strip() for c in x)]
        if len(lignes) < 2:
            noter(f, "CSV without any data row")
        elif e.get("external_id") not in [c.strip() for c in lignes[0]]:
            noter(f, f"external id column {e.get('external_id')!r} missing from the CSV header")
        elif any(len(x) != len(lignes[0]) for x in lignes):
            noter(f, "CSV rows and header do not have the same number of columns")
        else:
            connus = (champs_crees or {}).get(e.get("object"))
            if connus is not None:
                inconnues = [c.strip() for c in lignes[0] if c.strip().endswith("__c") and "." not in c
                             and c.strip() not in connus]
                if inconnues:
                    noter(f, f"fields that do not exist on {e['object']}: {', '.join(inconnues)} "
                             f"(existing: {', '.join(connus)})")
    return sortie


def ensemble_de_chargement(operations: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Opération `create_permission_set` couvrant les objets et champs créés en phase 1. Exclus, car
    Salesforce les refuse dans un ensemble : champs obligatoires et relations maître-détail (toujours
    visibles), types de métadonnées personnalisées."""
    from app.services.sf_admin_service import normaliser_objet

    objets, champs = [], []
    for op in operations or []:
        nom = str(op.get("api_name") or "")
        if op.get("type") == "create_object" and nom and not nom.endswith("__mdt"):
            objets.append(normaliser_objet(nom))
        elif op.get("type") == "create_field" and nom and op.get("object"):
            objet, type_ = normaliser_objet(str(op["object"])), str(op.get("field_type") or "")
            if objet.endswith("__mdt") or op.get("required") in (True, "true") or type_ == "MasterDetail":
                continue
            calcule = type_ in ("Formula", "AutoNumber", "Summary", "RollupSummary", "Roll-Up Summary") or op.get("formula")
            champs.append({"field": f"{objet}.{nom if nom.endswith('__c') else nom + '__c'}",
                           "readable": True, "editable": not calcule})
    return {
        "type": "create_permission_set", "api_name": ENSEMBLE_CHARGEMENT, "order": 1,
        "label": "Digital Humans - chargement", "description": "Droits techniques du chargement de données par "
        "Digital Humans, attribués le temps du chargement. Peut être supprimé.",
        "object_permissions": [{"object": o, "read": True, "create": True, "edit": True} for o in dict.fromkeys(objets)],
        "field_permissions": champs,
    }
