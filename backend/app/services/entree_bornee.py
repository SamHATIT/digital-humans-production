"""Mission F1 (05/12/2026) — F1.2 : entrées complètes ou déclarées.

Constat sur l'exécution 196 : les experts (Elena, Jordan, Aisha) recevaient
`json.dumps(common_context)[:25000]`. Ils voyaient le projet et le début du modèle
de données, mais aucun flow, aucune classe Apex, aucun cas d'usage ni aucune tâche
du WBS, et le prompt n'en disait rien. Lucas recevait la conception coupée à 8 000
caractères, les cas d'usage à 5 000 et le WBS à 3 000. D'autres coupes muettes
existaient ailleurs (`[:15]` cas d'usage, `[:50000]`, `[:30000]`, `[:8000]` dans le
chat) — voir docs/missions/preuves-f1/cartographie_f1.md.

Règle :
1. une entrée qui tient passe telle quelle ;
2. sinon elle est réduite par une règle écrite ici, jamais par une coupe aveugle :
   - experts : sections de la conception utiles au sujet, en entier
     (:data:`SECTIONS_EXPERT`) ; les autres sections en résumé structurel (noms des
     éléments, sans le détail) ; tous les cas d'usage, toutes les tâches du WBS et
     tous les écarts, avec les champs utiles au sujet ;
   - listes : les N premiers éléments ; les identifiants des omis sont nommés ;
   - texte : coupe à une fin de ligne, avec la taille totale ;
3. toute réduction est DÉCLARÉE dans l'entrée même : ce qui manque, et comment le
   demander (clé :data:`CLE_DEMANDE` dans la réponse de l'agent).
"""
from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

CLE_DEMANDE = "missing_inputs"
NOTE_DEMANDE = (
    f"If an omitted part is needed for your task, do not guess it: list what you need in a "
    f"top-level `{CLE_DEMANDE}` array of your JSON output (section and reason)."
)
DEBUT_NOTE = "\n[INPUT REDUCED — "

#: Taille maximale de l'entrée d'un expert, en caractères (~100 000 jetons). Mesure sur
#: l'exécution 196 (règle ci-dessous) : QA 315 474, données 204 370, formation 159 053,
#: déploiement 116 247. Avant : 25 000 pour tous, sur un contexte de 635 678.
LIMITE_EXPERT = 350_000

_COMPACT = {"ensure_ascii": False, "separators": (",", ":")}


def _json(o: Any) -> str:
    return json.dumps(o, **_COMPACT)


# ── Texte et listes ─────────────────────────────────────────────────────────

NOTE_DEMANDE_CHAT = ("If the omitted part is needed to answer, say so to the user and do not guess it.")


def borner(texte: Optional[str], limite: int, libelle: str, demande: str = NOTE_DEMANDE) -> str:
    """Le texte s'il tient ; sinon le début (coupé à une fin de ligne) et une note déclarée."""
    texte = texte or ""
    if len(texte) <= limite:
        return texte
    coupe = texte.rfind("\n", 0, limite)
    corps = texte[:coupe + 1] if coupe > limite // 2 else texte[:limite]
    logger.warning("[F1.2] Entrée « %s » réduite : %d caractères transmis sur %d",
                   libelle, len(corps), len(texte))
    return (
        f"{corps}{DEBUT_NOTE}{libelle}: the first {len(corps)} of {len(texte)} characters are "
        f"given above; the rest is omitted. {demande}]\n"
    )


def liste_bornee(elements: Sequence[Any], n: int, libelle: str,
                 ident: Callable[[Any], Any] = lambda x: x.get("id") if isinstance(x, dict) else x,
                 ) -> Tuple[List[Any], str]:
    """(les n premiers, note) ; la note nomme les identifiants des omis ('' si rien n'est omis)."""
    elements = list(elements or [])
    if len(elements) <= n:
        return elements, ""
    omis = [str(ident(x)) for x in elements[n:]]
    logger.warning("[F1.2] Liste « %s » réduite : %d sur %d", libelle, n, len(elements))
    return elements[:n], (
        f"[INPUT REDUCED — {libelle}: {n} of {len(elements)} listed; omitted: "
        f"{', '.join(omis)}. {NOTE_DEMANDE}]"
    )


# ── Résumé structurel ───────────────────────────────────────────────────────

def _nom(o: Any) -> Optional[str]:
    if isinstance(o, dict):
        for k in ("api_name", "developer_name", "name", "id", "title", "topic", "risk"):
            v = o.get(k)
            if isinstance(v, str) and v:
                return v
    return None


def resume_structurel(o: Any) -> Any:
    """Squelette d'une section : clés et noms des éléments, sans le détail."""
    if isinstance(o, dict):
        return {k: resume_structurel(v) for k, v in o.items()}
    if isinstance(o, list):
        noms = [_nom(x) for x in o]
        if o and all(noms):
            return noms
        if all(isinstance(x, (str, int, float)) for x in o) and len(_json(o)) <= 300:
            return o
        return f"<{len(o)} items>"
    if isinstance(o, str) and len(o) > 200:
        return f"<text, {len(o)} characters>"
    return o


# ── Experts ─────────────────────────────────────────────────────────────────

#: Règle écrite : sections de la conception transmises EN ENTIER, par sujet.
SECTIONS_EXPERT: Dict[str, Tuple[str, ...]] = {
    "quality_assurance": ("automation_design", "ui_components", "security_model",
                          "integration_points", "uc_traceability"),
    "deployment_cicd": ("integration_points", "security_model", "technical_considerations", "queues"),
    "data_migration": ("data_model", "integration_points", "security_model"),
    "training_adoption": ("ui_components", "security_model", "reporting", "queues"),
}
#: Champs des cas d'usage, par sujet (les autres sont omis et déclarés).
CHAMPS_UC: Dict[str, Tuple[str, ...]] = {
    "quality_assurance": ("id", "title", "actor", "parent_br", "trigger", "main_flow", "alt_flows",
                          "acceptance_criteria", "sf_objects", "sf_automation"),
    "deployment_cicd": ("id", "title", "parent_br", "sf_objects", "sf_automation"),
    "data_migration": ("id", "title", "parent_br", "sf_objects", "sf_fields"),
    "training_adoption": ("id", "title", "actor", "parent_br", "main_flow"),
}
#: Champs des tâches du WBS, par sujet.
CHAMPS_TACHE: Dict[str, Tuple[str, ...]] = {
    "quality_assurance": ("id", "name", "task_type", "assigned_agent", "uc_refs", "validation_criteria"),
    "deployment_cicd": ("id", "name", "task_type", "assigned_agent", "dependencies"),
    "data_migration": ("id", "name", "task_type", "assigned_agent", "uc_refs"),
    "training_adoption": ("id", "name", "task_type", "assigned_agent", "uc_refs"),
}
CHAMPS_ECART = ("id", "category", "uc_refs", "gap_description")


def _garder(d: Any, champs: Sequence[str]) -> Any:
    return {k: d[k] for k in champs if isinstance(d, dict) and k in d} if isinstance(d, dict) else d


def parties_expert(contexte: Dict[str, Any], focus: str) -> Tuple[Dict[str, Any], List[str]]:
    """Entrée d'un expert réduite par la règle écrite, et la liste des réductions déclarées."""
    if focus not in SECTIONS_EXPERT:
        raise ValueError(f"Sujet d'expert inconnu : {focus!r} (attendus : {sorted(SECTIONS_EXPERT)})")
    entieres = SECTIONS_EXPERT[focus]
    archi = contexte.get("architecture") or {}
    if not isinstance(archi, dict):
        archi = {"raw": archi}
    notes: List[str] = []

    architecture = {}
    resumees = []
    for cle, valeur in archi.items():
        if cle in entieres or cle in ("artifact_id", "title"):
            architecture[cle] = valeur
        else:
            architecture[cle] = resume_structurel(valeur)
            resumees.append(cle)
    if resumees:
        notes.append(
            f"architecture: sections {', '.join(entieres)} are given in full; sections "
            f"{', '.join(resumees)} are given as a structural summary (element names only, no detail).")

    ucs = [_garder(u, CHAMPS_UC[focus]) for u in contexte.get("use_cases") or []]
    notes.append(f"use_cases: all {len(ucs)} use cases, fields {', '.join(CHAMPS_UC[focus])} only.")

    wbs = contexte.get("wbs") or {}
    phases = [{"id": p.get("id"), "name": p.get("name"),
               "tasks": [_garder(t, CHAMPS_TACHE[focus]) for t in p.get("tasks") or []]}
              for p in (wbs.get("phases") or []) if isinstance(p, dict)] if isinstance(wbs, dict) else []
    n_taches = sum(len(p["tasks"]) for p in phases)
    notes.append(f"wbs: all {n_taches} tasks, fields {', '.join(CHAMPS_TACHE[focus])} only "
                 "(implementation_spec omitted).")

    gaps = [_garder(g, CHAMPS_ECART) for g in contexte.get("gaps") or []]
    notes.append(f"gaps: all {len(gaps)} gaps, fields {', '.join(CHAMPS_ECART)} only.")
    notes.append(NOTE_DEMANDE)

    return {
        "project": contexte.get("project") or {},
        "architecture": architecture,
        "use_cases": ucs,
        "wbs": {"phases": phases},
        "gaps": gaps,
    }, notes


def entree_expert(contexte: Dict[str, Any], focus: str, limite: int = LIMITE_EXPERT) -> str:
    """Texte d'entrée d'un expert : règle écrite par sujet, réductions déclarées, borné à `limite`."""
    parties, notes = parties_expert(contexte, focus)
    texte = _json({"_input_notes": notes, **parties})
    if len(texte) > limite:
        # Rare : la règle n'a pas suffi. Coupe déclarée (jamais muette).
        return borner(texte, limite, f"expert input ({focus})")
    return texte


def pour_expert(input_content: str, limite: int = LIMITE_EXPERT) -> str:
    """Entrée des modes `spec` : contexte de l'orchestrateur réduit par la règle, sinon texte borné."""
    try:
        contexte = json.loads(input_content) if isinstance(input_content, str) else input_content
    except (json.JSONDecodeError, TypeError):
        contexte = None
    if isinstance(contexte, dict) and "architecture" in contexte:
        # Correctifs Vauclerc, lot B : Jordan, Aisha (et Lucas, par son propre chemin) reçoivent
        # un extrait par sujet, sans liste coupée. Elena (quality_assurance) garde la règle F1.2.
        from app.services import extraits_experts
        if contexte.get("focus") in extraits_experts.SUJETS:
            return extraits_experts.texte_expert(contexte, contexte["focus"], limite)
        if contexte.get("focus") in SECTIONS_EXPERT:
            return entree_expert(contexte, contexte["focus"], limite)
    texte = input_content if isinstance(input_content, str) else _json(input_content)
    return borner(texte, limite, "requirements")
