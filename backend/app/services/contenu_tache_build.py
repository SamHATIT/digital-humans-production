"""B9 (23/12/2026) — le contenu d'une tâche du WBS, jusqu'à l'agent qui la construit.

`prepare_build_phase` ne recopiait que le titre, le type et l'agent : la spécification écrite par Marcus
(`implementation_spec`), les critères et les livrables étaient perdus. Constaté en base : 330 tâches,
0 description. Les développeurs du BUILD travaillaient donc sur un titre.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional


def _json(valeur: Any) -> str:
    return valeur if isinstance(valeur, str) else json.dumps(valeur, ensure_ascii=False, indent=1)


def texte_pour_l_agent(tache: Dict[str, Any]) -> str:
    """Description transmise à l'agent : texte de la tâche, spécification, livrables, références."""
    parties = [str(tache["description"]).strip()] if tache.get("description") else []
    for titre, cle in (("Implementation specification (from the WBS, authoritative)", "implementation_spec"),
                       ("Expected deliverables", "deliverables"), ("Prerequisites", "prerequisites"),
                       ("Use cases", "uc_refs")):
        if tache.get(cle):
            parties.append(f"### {titre}\n{_json(tache[cle])}")
    return "\n\n".join(parties)


def _liste(valeur: Any) -> Optional[List[Any]]:
    if not valeur:
        return None
    return valeur if isinstance(valeur, list) else [valeur]


def champs(tache: Dict[str, Any]) -> Dict[str, Any]:
    """Colonnes de contenu de `TaskExecution` pour une tâche du WBS."""
    effort = tache.get("effort_days")
    return {
        "description": texte_pour_l_agent(tache) or None,
        "validation_criteria": _liste(tache.get("validation_criteria") or tache.get("acceptance_criteria")),
        "deliverables": _liste(tache.get("deliverables")),
        "gap_refs": _liste(tache.get("gap_refs")),
        # Colonne entière : arrondi au jour supérieur, au moins 1.
        "effort_days": max(1, -(-effort // 1)) if isinstance(effort, (int, float)) and effort > 0 else None,
        "test_approach": str(tache["test_approach"])[:100] if tache.get("test_approach") else None,
    }


def completer(lignes, taches: List[Dict[str, Any]]) -> int:
    """Complète des `TaskExecution` créées sans contenu. Même identifiant ET même nom : un WBS refait
    réattribue les identifiants. Rend le nombre de lignes complétées."""
    par_id = {str(t.get("id") or t.get("task_id")): t for t in taches}
    faites = 0
    for ligne in lignes:
        t = par_id.get(ligne.task_id)
        if ligne.description or t is None or (t.get("name") or t.get("title")) != ligne.task_name:
            continue
        for cle, valeur in champs(t).items():
            setattr(ligne, cle, valeur)
        faites += 1
    return faites
