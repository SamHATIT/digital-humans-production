"""S2 (23/12/2026) — incoherences de conception constatees par script, sans appel de modele.

Execution 204 : le juge a releve a la toute fin un taux de TVA `Percent(3,2)` par defaut a 20,
deux formules pour la meme regle `Transition_Statut`, et une cle de reprise `Legacy_Id__c`
absente du modele. Chacun se constate en comparant les pieces entre elles.

Module PUR (bibliotheque standard seulement) : `tools/lib/collect_sds.py` le charge par son fichier.
Un controle ne signale que ce qu'il a lu ; une forme inconnue ne produit rien et ne leve pas.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

MAJEURE, MINEURE = "majeure", "mineure"

_FORMAT = re.compile(r"\b(Percent|Number|Currency)\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)", re.I)
#: « Valeur par défaut 20 % », « Default value: 20 » — le nombre suit immediatement le mot.
_DEFAUT = re.compile(r"(?:par d[ée]faut|\bd[ée]faut|\bdefault(?:\s+value)?)\s*(?:[:=]|est|de|à|is|of)?\s*(-?\d+(?:[.,]\d+)?)", re.I)


def _dicts(o: Any, chemin: str = "") -> Iterator[Tuple[str, Dict[str, Any]]]:
    if isinstance(o, dict):
        yield chemin, o
        for k, v in o.items():
            yield from _dicts(v, f"{chemin}.{k}" if chemin else str(k))
    elif isinstance(o, list):
        for v in o:
            yield from _dicts(v, chemin)


def _liste(o: Any) -> List[Any]:
    return o if isinstance(o, list) else []


def champs_du_modele(conception: Any) -> Dict[str, List[Dict[str, Any]]]:
    """Objet → champs decrits dans `data_model` (objets standard et personnalises)."""
    modele = conception.get("data_model") if isinstance(conception, dict) else None
    sortie: Dict[str, List[Dict[str, Any]]] = {}
    for groupe in (modele.values() if isinstance(modele, dict) else []):
        for o in _liste(groupe):
            if isinstance(o, dict) and o.get("api_name"):
                sortie.setdefault(str(o["api_name"]), []).extend(
                    f for cle in ("custom_fields", "fields") for f in _liste(o.get(cle)) if isinstance(f, dict))
    return sortie


def _taches(wbs: Any) -> List[Dict[str, Any]]:
    return [t for p in _liste(wbs.get("phases") if isinstance(wbs, dict) else None) if isinstance(p, dict)
            for t in _liste(p.get("tasks")) if isinstance(t, dict)]


def _valeur_par_defaut(champ: Dict[str, Any]) -> Optional[str]:
    for cle in ("default_value", "defaultValue", "default"):
        m = re.fullmatch(r"\s*(-?\d+(?:[.,]\d+)?)\s*%?\s*", str(champ.get(cle, "")))
        if m:
            return m.group(1)
    m = _DEFAUT.search(str(champ.get("description") or ""))
    return m.group(1) if m else None


def _entiers(nombre: str) -> int:
    return len(re.split(r"[.,]", nombre.lstrip("-"))[0].lstrip("0"))


def _tache_au_bon_format(champ: str, besoin: int, taches: List[Dict[str, Any]]) -> Optional[str]:
    """Id de la tache qui declare ce champ avec assez de chiffres entiers (metadonnees : precision - scale)."""
    for t in taches:
        for _, d in _dicts(t):
            if d.get("api_name") == champ and isinstance(d.get("precision"), int):
                if d["precision"] - int(d.get("scale") or 0) >= besoin:
                    return str(t.get("id"))
    return None


def _decimales(conception: Any, taches: List[Dict[str, Any]], en: bool) -> List[Dict[str, Any]]:
    sortie = []
    for objet, champs in champs_du_modele(conception).items():
        for f in champs:
            m = _FORMAT.search(str(f.get("type") or ""))
            defaut = _valeur_par_defaut(f) if m else None
            if not m or defaut is None:
                continue
            total, decimales, besoin = int(m.group(2)), int(m.group(3)), _entiers(defaut)
            if total - decimales >= besoin:
                continue
            nom = str(f.get("api_name"))
            tache = _tache_au_bon_format(nom, besoin, taches)
            place = max(total - decimales, 0)
            texte = (f"{m.group(0)} leaves only {place} digit(s) before the decimal point: the default value "
                     f"{defaut} does not fit.") if en else (
                     f"{m.group(0)} ne laisse que {place} chiffre(s) avant la virgule : "
                     f"la valeur par défaut {defaut} n'y tient pas.")
            if tache:
                texte += (f" Task {tache} already plans a sufficient format; the design must be aligned." if en else
                          f" La tâche {tache} prévoit déjà un format suffisant ; la conception est à aligner.")
            sortie.append({"code": "decimales", "gravite": MINEURE if tache else MAJEURE, "section": "data_model",
                           "element": f"{objet}.{nom}", "description": texte,
                           "correction": (f"Use at least {m.group(1)}({besoin + decimales},{decimales})." if en else
                                          f"Prévoir {m.group(1)}({besoin + decimales},{decimales}) au minimum.")})
    return sortie


def _regles_en_double(conception: Any, en: bool) -> List[Dict[str, Any]]:
    vues: Dict[Tuple[str, str], Dict[str, str]] = {}
    for chemin, d in _dicts(conception):
        nom = d.get("name") or d.get("rule_name") or d.get("api_name")
        if d.get("formula") and d.get("object") and nom:
            formule = re.sub(r"\s+", "", str(d["formula"]))
            vues.setdefault((str(d["object"]), str(nom)), {}).setdefault(formule, chemin)
    return [{"code": "regle_en_double", "gravite": MAJEURE, "section": "automation_design", "element": f"{o}.{n}",
             "description": (f"{len(f)} different formulas for the same rule ({', '.join(f.values())})." if en else
                             f"{len(f)} formules différentes pour la même règle ({', '.join(f.values())})."),
             "correction": "Keep a single definition, in one place." if en else
                           "Ne garder qu'une définition, à un seul endroit."}
            for (o, n), f in vues.items() if len(f) > 1]


def _champs_absents(conception: Any, migration: Any, taches: List[Dict[str, Any]], en: bool) -> List[Dict[str, Any]]:
    modele = {o: {str(f.get("api_name")) for f in fs} for o, fs in champs_du_modele(conception).items()}
    if not modele:
        return []
    absents: Dict[str, List[str]] = {}
    for bloc in _liste(migration.get("field_mapping") if isinstance(migration, dict) else None):
        # « Account (Person Account – RecordType X) » : seul le nom d'API de tete designe l'objet.
        tete = re.match(r"\s*(\w+)", str(bloc.get("target_object") or "")) if isinstance(bloc, dict) else None
        objet = tete.group(1) if tete else None
        for ligne in _liste(bloc.get("mappings") if objet else None):
            champ = str(ligne.get("target_field") or "") if isinstance(ligne, dict) else ""
            # Hors controle : champs standard, et champs de paquets geres (`SBQQ__Quantity__c`), que la
            # conception n'a pas a creer.
            if re.fullmatch(r"(?:(?!__)\w)+__c", champ) and champ not in modele.get(str(objet), set()):
                if str(objet) not in absents.setdefault(champ, []):
                    absents[champ].append(str(objet))
    sortie = []
    for champ, objets in absents.items():
        tache = next((str(t.get("id")) for t in taches if champ in json.dumps(t, ensure_ascii=False)), None)
        ou = ", ".join(objets)
        if en:
            texte = f"The data migration fills {champ} on {ou}, but the design does not create it"
            texte += f"; only task {tache} mentions it." if tache else ", and no task creates it."
        else:
            texte = f"La reprise de données remplit {champ} sur {ou}, mais la conception ne le crée pas"
            texte += f" ; seule la tâche {tache} le cite." if tache else ", et aucune tâche ne le crée."
        sortie.append({"code": "champ_absent", "gravite": MINEURE if tache else MAJEURE, "section": "data_model",
                       "element": champ, "description": texte,
                       "correction": "Add the field to the data model, or remove it from the migration." if en else
                                     "Ajouter le champ au modèle de données, ou le retirer de la reprise."})
    return sortie


def controler(conception: Any, migration: Any = None, wbs: Any = None, langue: str = "fr") -> List[Dict[str, Any]]:
    """Incoherences constatees ; [] si aucune. `migration` et `wbs` completent quand ils existent."""
    taches, en = _taches(wbs), langue == "en"
    return (_decimales(conception, taches, en) + _regles_en_double(conception, en)
            + _champs_absents(conception, migration, taches, en))


def consigne(defauts: List[Dict[str, Any]]) -> str:
    """Texte joint aux contraintes de Marcus pour le WBS : la tache doit porter la version corrigee."""
    if not defauts:
        return ""
    lignes = [f"- {d['element']}: {d['description']} {d['correction']}" for d in defauts]
    return ("\n\nKNOWN DESIGN INCONSISTENCIES (found by script) — the tasks that build these elements must carry ONE "
            "corrected definition and say so in their notes:\n" + "\n".join(lignes))
