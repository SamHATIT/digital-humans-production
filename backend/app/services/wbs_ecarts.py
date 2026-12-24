"""Essai 205 (24/12/2026) : chaque écart de l'analyse d'écart a sa tâche dans le WBS.

Constat : sur la 205, 9 écarts sur 43 n'étaient cités par aucune tâche, dont 5 sans aucune tâche pour les
construire (10 règles de validation, le type de notification et le groupe, un contrôleur Apex). Le contrôle
de `wbs_decoupe` répondait « rien ne manque » : il n'inventorie que les listes typées de la conception, et
Marcus avait décrit ces éléments dans ses décisions et considérations. Les neuf WBS relus (195 à 205) ont
tous des écarts sans tâche (2 à 36).

Module pur (aucun appel de modèle). Un écart est couvert s'il est cité dans `gap_refs` d'une tâche. Une
tâche qui ANNONCE (nom, livrables) tous les composants de l'écart, chez le même agent, lui est rattachée
par script. Une simple mention en prérequis ou en spécification ne rattache rien.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Sequence

AGENTS_DEV = frozenset({"diego", "raj", "zara"})
MARQUEUR_ECARTS = "### GAPS TO COVER (each id must appear in `gap_refs` of a task of the gap's assigned agent)"
MARQUEUR_FIN_ECARTS = "### END OF GAPS"

#: Noms d'API d'un texte : au moins un « _ », ou une majuscule intérieure (LoanTrigger, validateLoans).
_NOM = re.compile(r"(?<![A-Za-z0-9_])(?:[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+"
                  r"|[A-Za-z][a-z0-9]+(?:[A-Z][a-z0-9]+)+)(?![A-Za-z0-9_])")


def _taches(wbs: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [t for p in wbs.get("phases") or [] if isinstance(p, dict)
            for t in p.get("tasks") or [] if isinstance(t, dict)]


def _id(ecart: Dict[str, Any]) -> str:
    return str(ecart.get("id") or "").strip()


def _refs(tache: Dict[str, Any]) -> List[str]:
    v = tache.get("gap_refs")
    return [str(x).strip() for x in v] if isinstance(v, list) else [v.strip()] if isinstance(v, str) else []


def noms_attendus(ecart: Dict[str, Any]) -> List[str]:
    """Composants que l'écart demande de construire (son état cible), sans doublon, dans l'ordre.
    Les classes de test (« …Test ») sont des tâches d'Elena, exigées par le contrôle transverse."""
    return [n for n in dict.fromkeys(_NOM.findall(str(ecart.get("target_state") or "")))
            if not n.endswith("Test")]


def _present(nom: str, texte: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(nom)}(?![A-Za-z0-9_])", texte) is not None


def _tous(noms: Sequence[str], taches: Sequence[Dict[str, Any]], cles: Sequence[str]) -> bool:
    texte = json.dumps([{c: t.get(c) for c in cles} for t in taches], ensure_ascii=False)
    return bool(noms) and all(_present(n, texte) for n in noms)


def sans_tache(wbs: Dict[str, Any], ecarts: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Écarts qu'aucune tâche ne cite, dans l'ordre. Un écart de développement (Diego, Raj, Zara) doit être cité
    par une tâche de SON agent : le test d'Elena qui le cite ne le construit pas. Un écart sans identifiant ne
    peut pas être suivi : ignoré."""
    cites: Dict[str, set] = {}
    for t in _taches(wbs):
        for r in _refs(t):
            cites.setdefault(r, set()).add(str(t.get("assigned_agent") or "").strip().lower())

    def couvert(e: Dict[str, Any]) -> bool:
        agent = str(e.get("assigned_agent") or "").strip().lower()
        return agent in cites.get(_id(e), ()) if agent in AGENTS_DEV else _id(e) in cites
    return [e for e in ecarts if isinstance(e, dict) and _id(e) and not couvert(e)]


def rattacher(wbs: Dict[str, Any], ecarts: Sequence[Dict[str, Any]]) -> Dict[str, List[str]]:
    """Ajoute l'écart à `gap_refs` des tâches du même agent qui en annoncent tous les composants."""
    faits: Dict[str, List[str]] = {}
    for e in sans_tache(wbs, ecarts):
        noms, agent = noms_attendus(e), str(e.get("assigned_agent") or "")
        liees = [t for t in _taches(wbs) if str(t.get("assigned_agent") or "") == agent
                 and any(_tous([n], [t], ("name", "deliverables")) for n in noms)]
        if _tous(noms, liees, ("name", "deliverables")):
            for t in liees:
                t["gap_refs"] = _refs(t) + [_id(e)]
            faits[_id(e)] = [str(t.get("id")) for t in liees]
    return faits


def appliquer_liens(wbs: Dict[str, Any], ecarts: Sequence[Dict[str, Any]], partie: Any) -> Dict[str, List[str]]:
    """Liens rendus par le complément (`gap_links`) : gardés seulement si les tâches citées existent, sont
    au même agent et nomment tous les composants de l'écart. Rend les liens gardés."""
    liens = partie.get("gap_links") if isinstance(partie, dict) else None
    par_id = {str(t.get("id")): t for t in _taches(wbs)}
    manquants = {_id(e): e for e in sans_tache(wbs, ecarts)}
    faits: Dict[str, List[str]] = {}
    for lien in liens if isinstance(liens, list) else []:
        if not isinstance(lien, dict) or str(lien.get("gap")) not in manquants:
            continue
        e = manquants[str(lien["gap"])]
        cites = lien.get("tasks") if isinstance(lien.get("tasks"), list) else []
        ts = [par_id.get(str(x)) for x in cites]
        if not ts or any(t is None or str(t.get("assigned_agent")) != str(e.get("assigned_agent")) for t in ts):
            continue
        noms = noms_attendus(e)
        if noms and not _tous(noms, ts, ("name", "deliverables", "implementation_spec")):
            continue
        for t in ts:
            t["gap_refs"] = _refs(t) + [_id(e)]
        faits[_id(e)] = [str(t["id"]) for t in ts]
    return faits


def bloc_a_couvrir(ecarts: Sequence[Dict[str, Any]]) -> str:
    """Liste des écarts d'un lot, à la fin de sa consigne."""
    ids = [_id(e) for e in ecarts if isinstance(e, dict) and _id(e)]
    if not ids:
        return ""
    return "\n".join([
        "", MARQUEUR_ECARTS,
        "A gap needs its task even when the component is described only in the design decisions or in the "
        "technical considerations (validation rules, notification types, Apex classes, public groups...).",
        *[f"- {i}" for i in ids], MARQUEUR_FIN_ECARTS])


def bloc_deja_faites(wbs: Dict[str, Any], ecarts: Sequence[Dict[str, Any]]) -> str:
    """Pour le complément : tâches existantes du même agent qui nomment un composant de l'écart."""
    lignes = []
    for e in ecarts:
        noms = noms_attendus(e)
        ts = [t for t in _taches(wbs) if str(t.get("assigned_agent")) == str(e.get("assigned_agent"))
              and any(_tous([n], [t], ("name", "deliverables", "implementation_spec")) for n in noms)]
        texte = json.dumps(ts, ensure_ascii=False)
        absents = [n for n in noms if not _present(n, texte)]
        if ts:
            lignes.append(f"- {_id(e)}: mentioned by " + "; ".join(f"{t.get('id')} « {t.get('name')} »" for t in ts[:8])
                          + (f" | named nowhere: {', '.join(absents)}" if absents else ""))
    if not lignes:
        return ""
    return "\n".join([
        "", "### EXISTING TASKS NEAR THESE GAPS",
        "Being mentioned (as a prerequisite, a call, a permission) is not being built. If the tasks listed really "
        "build ALL of a gap, do not duplicate them: add `\"gap_links\": [{\"gap\": \"<gap id>\", \"tasks\": "
        "[\"TASK-NNN\"]}]` at the top level of the JSON. Otherwise create the task for what is missing.",
        *lignes])


def bloc_decisions(conception: Dict[str, Any]) -> str:
    """Décisions et considérations de la conception, pour TOUS les lots (partie commune, en cache). Sur la 205,
    le lot Apex ne les recevait pas : la tâche du service de réservation a oublié un statut bloquant (AD-07) et
    changé le mode d'exécution (AD-15)."""
    dm = conception.get("data_model") if isinstance(conception.get("data_model"), dict) else {}
    contenu = {k: v for k, v in (("architecture_decisions", dm.get("architecture_decisions")),
                                 ("technical_considerations", conception.get("technical_considerations"))) if v}
    if not contenu:
        return ""
    return ("## DESIGN DECISIONS (binding for every task)\n"
            "Copy statuses, formulas, sharing mode, method signatures and error messages from here. Never replace them "
            "with an assumption, and never contradict them. This section adds NO scope: components that are "
            "neither in the sections nor in the gaps of this call get their tasks in another call.\n"
            + json.dumps(contenu, ensure_ascii=False, separators=(",", ":")))


def libelle(ecarts: Sequence[Dict[str, Any]]) -> str:
    return "; ".join(f"{_id(e)} ({', '.join(noms_attendus(e)[:4]) or str(e.get('gap_description') or '')[:80]})"
                     for e in ecarts)
