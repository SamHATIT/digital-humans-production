"""Mission F1 (05/12/2026) — F1.1(a) : le WBS par lots de sections de la conception.

Constat (exécution 196) : le WBS était produit en un seul appel, à partir de la
conception révisée entière (~284 000 caractères) et de l'analyse d'écart. La
réponse a été coupée par la limite de sortie : 23 tâches sur 3 phases. Mesure par
:func:`elements_manquants` sur le WBS 1225 : 15 flows sur 21, 9 éléments Apex sur
15, aucun des 3 modèles de prompt, aucun des 3 LWC et aucune métadonnée Agentforce
n'avaient de tâche.

Ce module est pur (aucun appel LLM, aucune base) :
- :func:`inventaire` liste, dans la conception, les éléments qui doivent chacun
  avoir une tâche : flows, classes et triggers Apex, modèles de prompt, LWC et
  métadonnées Agentforce ;
- :func:`decouper` répartit la conception en lots par groupes de sections. Chaque
  élément inventorié et chaque écart va dans exactement un lot, et chaque section
  dans au moins un. Un lot porte au plus :data:`MAX_ELEMENTS_PAR_LOT` éléments ;
- :func:`assembler` réunit les WBS partiels : il renumérote les tâches et les
  phases, réécrit les dépendances et recalcule la répartition des ressources ;
- :func:`elements_manquants` est le contrôle par script (recherche en mot entier
  dans les tâches).

La boucle d'appels (un appel par lot, un seul complément, puis échec) est dans le
mode `wbs` de Marcus (`agents/roles/salesforce_solution_architect.py`).
"""
from __future__ import annotations

import copy
import json
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.services import wbs_ecarts

MAX_ELEMENTS_PAR_LOT = 12

MARQUEUR_ELEMENTS = "### ELEMENTS TO COVER (each one needs a task)"
MARQUEUR_FIN = "### END OF ELEMENTS"
MARQUEUR_COMPLEMENT = "## COMPLEMENT CALL"

CATEGORIES = ("flow", "apex", "modele_prompt", "lwc", "agentforce")
LIBELLES = {
    "flow": "flow", "apex": "Apex class/trigger", "modele_prompt": "prompt template",
    "lwc": "LWC", "agentforce": "Agentforce metadata",
}


class WbsIncompletError(RuntimeError):
    """Le WBS ne peut pas être assemblé, ou il reste des éléments sans tâche."""


# Éléments inventoriés : (catégorie, chemin dans la conception, groupe).
# Le chemin mène à une liste d'objets ou à un objet unique. Un segment terminé par `[]` parcourt
# une liste : `a[].b` = le champ `b` de chaque élément de la liste `a`. Un élément peut être une
# chaîne (action d'un sujet) : son nom est l'identifiant en tête (« Escalation (standard) » →
# « Escalation », même règle que couverture_typee).
_AF = "automation_design.agentforce_metadata"
_AGENTS = "automation_design.agentforce_agents"
SPECS_ELEMENTS: Tuple[Tuple[str, str, str], ...] = (
    ("flow", "automation_design.flows", "automatisation"),
    ("apex", "automation_design.apex_classes", "apex"),
    ("apex", "automation_design.apex_triggers", "apex"),
    ("modele_prompt", f"{_AF}.gen_ai_prompt_templates", "agentforce"),
    ("agentforce", "automation_design.agentforce_design.agent", "agentforce"),
    ("agentforce", f"{_AF}.gen_ai_functions", "agentforce"),
    ("agentforce", f"{_AF}.gen_ai_plugins", "agentforce"),
    ("agentforce", f"{_AF}.gen_ai_planner_bundle", "agentforce"),
    ("agentforce", f"{_AF}.ai_authoring_bundle", "agentforce"),
    ("agentforce", f"{_AF}.ai_evaluation_definition", "agentforce"),
    # Mission Elena / WBS Agentforce (14/12/2026) : formes rendues par Marcus sur la 199, jamais lues
    # (0 élément Agentforce, 0 modèle de prompt inventoriés ; aucun lot Agentforce).
    ("modele_prompt", "automation_design.prompt_templates", "agentforce"),
    ("agentforce", _AGENTS, "agentforce"),
    ("agentforce", f"{_AGENTS}[].topics", "agentforce"),
    ("agentforce", f"{_AGENTS}[].topics[].actions", "agentforce"),
    ("lwc", "ui_components.lwc_components", "interface"),
    # WBS de la 204 (23/12/2026) : sur Winter '27, Marcus rend l'agent sous `automation_design.agents`
    # avec le vocabulaire Agent Script (`subagents`) ; jamais lus → 0 élément Agentforce, aucune tâche pour
    # construire l'agent. Ses métadonnées (AiAuthoringBundle…) : voir `_composants_ia`.
    ("agentforce", "automation_design.agents", "agentforce"),
    ("agentforce", "automation_design.agents[].subagents", "agentforce"),
)

#: Composants typés IA (`type` commençant par « Ai » ou « GenAi » : AiAuthoringBundle,
#: AiEvaluationDefinition, GenAiFunction, GenAiPlugin, GenAiPlannerBundle…) : inventoriés comme éléments
#: Agentforce OÙ QU'ILS SOIENT dans la conception (204 : liste typée `automation_design.metadata_components`).
#: Une forme future de la conception ne peut plus faire disparaître l'agent du WBS sans le dire.
_TYPE_IA = re.compile(r"^(Ai|GenAi)[A-Z]")


def _est_ia(objet: Any) -> bool:
    return isinstance(objet, dict) and isinstance(objet.get("type"), str) and bool(_TYPE_IA.match(objet["type"]))


def _composants_ia(conception: Any) -> List[str]:
    noms: List[str] = []

    def parcourir(x: Any) -> None:
        if isinstance(x, dict):
            if _est_ia(x):
                n = _nom(x)
                for m in (_scinder(n) if n else []):
                    if m not in noms:
                        noms.append(m)
            for v in x.values():
                parcourir(v)
        elif isinstance(x, list):
            for v in x:
                parcourir(v)

    parcourir(conception)
    return noms

# Groupes de sections, dans l'ordre de construction. Une sous-clé d'`automation_design`
# qui n'est ni Apex ni Agentforce va au groupe `automatisation`. Une section de
# premier niveau inconnue va au groupe `transverse` : rien n'est perdu.
# Correctifs Arvelle (14/12/2026), point 5 : l'Apex AVANT l'automatisation déclarative. Sur la 199,
# les flows (PHASE-12 à 22, dont SF_Prolonger_Contrat et AF_* qui appellent AvailabilityInvocable et
# InvoiceInvocable) précédaient l'Apex (PHASE-23 à 31), et les releases de Jordan, découpées sur les
# phases du WBS, déployaient des flows avant les classes qu'ils appellent (12.8, contraire à 12.3). Un
# flow peut référencer une action Apex invocable (dépendance de déploiement) ; une classe Apex ne
# dépend d'un flow qu'à l'exécution. Les événements de plateforme (objets `__e`, auxquels un trigger
# Apex s'abonne) vont avec le modèle de données.
GROUPES: Tuple[Tuple[str, str], ...] = (
    ("modele_donnees", "Foundations — data model (objects, fields, metadata types, platform events, relationships)"),
    ("securite", "Foundations — security model, queues, integrations"),
    ("apex", "Apex — classes and triggers (before the flows that call them)"),
    ("automatisation", "Declarative automation — flows, validation rules, entitlements"),
    ("agentforce", "AI and Agentforce — prompt templates, agent, actions, topics"),
    ("interface", "User interface and reporting — apps, pages, LWC, reports"),
    ("transverse", "Cross-cutting — tests, deployment, data loading, documentation, training"),
)
_SECTIONS_GROUPE = {
    "data_model": "modele_donnees", "security_model": "securite", "queues": "securite",
    "integration_points": "securite", "ui_components": "interface", "reporting": "interface",
}
_AD_APEX = {"apex_classes", "apex_triggers"}
_AD_MODELE = {"platform_events"}   # correctifs Arvelle, point 5 : objets `__e`, avant l'Apex qui s'y abonne
_AD_AGENTFORCE = {"agentforce_design", "agentforce_metadata",
                  "agentforce_agents", "prompt_templates",   # mission Elena / WBS Agentforce (14/12)
                  "agents"}                                   # WBS de la 204 (23/12) : Agent Script
_CATEGORIE_ECART = {
    "DATA_MODEL": "modele_donnees", "SECURITY": "securite", "INTEGRATION": "securite",
    "AUTOMATION": "automatisation", "UI": "interface",
}
_HORS_SECTIONS = {"artifact_id", "title"}
#: Essai 205 (24/12/2026) : l'agent désigné par l'écart l'emporte sur sa catégorie. AUTOMATION couvre les
#: flows de Raj ET l'Apex de Diego : trois écarts Apex partaient au lot des flows, qui les ignorait.
_GROUPE_AGENT = {"diego": "apex", "zara": "interface"}


def _groupe_ecart(gap: Dict[str, Any], contextes: Dict[str, Dict[str, Any]]) -> str:
    """Groupe de repli d'un écart (quand aucun élément inventorié ne le place mieux)."""
    agent = str(gap.get("assigned_agent") or "").strip().lower()
    if agent in _GROUPE_AGENT:
        return _GROUPE_AGENT[agent]
    groupe = _CATEGORIE_ECART.get(str(gap.get("category", "")).upper(), "transverse")
    if groupe == "transverse" and agent == "raj":
        # Rapports et tableaux de bord classés OTHER : au groupe dont les sections nomment ces composants.
        noms = wbs_ecarts.noms_attendus(gap)
        scores = {g: sum(1 for n in noms if _present(n, json.dumps(contextes.get(g) or {}, ensure_ascii=False)))
                  for g, _ in GROUPES if g != "transverse"}
        meilleur = max(scores, key=lambda g: scores[g], default=None)
        if meilleur and scores[meilleur] > 0:
            return meilleur
    return groupe


# ── Lecture de la conception ────────────────────────────────────────────────

_TETE_IDENT = re.compile(r"^([A-Za-z][A-Za-z0-9_.]*)")


def _nom(objet: Any) -> Optional[str]:
    if not isinstance(objet, dict):
        return None
    for cle in ("api_name", "developer_name", "name"):
        v = objet.get(cle)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _suivre(conception: Dict[str, Any], chemin: str) -> Any:
    noeud: Any = conception
    for morceau in chemin.split("."):
        if not isinstance(noeud, dict):
            return None
        noeud = noeud.get(morceau)
    return noeud


def _items(racine: Any, chemin: str) -> List[Any]:
    """Éléments au bout de `chemin` (segments `[]` parcourus) ; une liste finale est dépliée."""
    noeuds = [racine]
    for morceau in chemin.split("."):
        parcourir = morceau.endswith("[]")
        cle = morceau[:-2] if parcourir else morceau
        suivants: List[Any] = []
        for n in noeuds:
            v = n.get(cle) if isinstance(n, dict) else None
            if parcourir:
                suivants += v if isinstance(v, list) else []
            elif v is not None:
                suivants.append(v)
        noeuds = suivants
    return [x for n in noeuds for x in (n if isinstance(n, list) else [n])]


def _nom_imbrique(objet: Any) -> Optional[str]:
    """Nom d'un élément imbriqué (chemin à `[]`) : objet nommé, ou chaîne (son identifiant de tête).
    Hors des chemins imbriqués, une chaîne reste sans nom, comme avant la mission (contrôle négatif)."""
    if isinstance(objet, str):
        tete = _TETE_IDENT.match(objet.strip())
        return tete.group(1) if tete else None
    return _nom(objet)


#: Mission WBS reprise (16/12/2026) : un nom fait de plusieurs noms d'API séparés par « / », « , »,
#: « ; », « + » ou « & ». Sur l'exécution 200, la conception 1276 décrivait quatre classes Apex dans
#: une entrée nommée « ErpStockClient / SyncStockErpQueueable / SyncStockErpService /
#: JournalSynchroService » ; l'inventaire en faisait UN élément, qu'aucune tâche ne pouvait nommer.
_SEPARATEURS_NOMS = re.compile(r"\s*[/,;+&]\s*")
_NOM_API = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def _scinder(nom: str) -> List[str]:
    """Noms d'API d'un nom composé (« A / B » → [A, B]). Le nom reste entier s'il n'a pas exactement
    cette forme (un morceau qui n'est pas un nom d'API) : rien n'est deviné."""
    morceaux = _SEPARATEURS_NOMS.split(nom.strip())
    if len(morceaux) > 1 and all(_NOM_API.match(m) for m in morceaux):
        return morceaux
    return [nom]


def _elements_au_chemin(conception: Dict[str, Any], chemin: str) -> List[str]:
    nommer = _nom_imbrique if "[]" in chemin else _nom
    return [m for n in (nommer(x) for x in _items(conception, chemin)) if n for m in _scinder(n)]


def _racine_et_reste(chemin: str) -> Tuple[str, str]:
    """`a.b[].c[].d` → (`a.b`, `c[].d`) : la liste de premier niveau, et le chemin dans un de ses éléments."""
    morceaux = chemin.split(".")
    for i, m in enumerate(morceaux):
        if m.endswith("[]"):
            return ".".join(morceaux[:i] + [m[:-2]]), ".".join(morceaux[i + 1:])
    return chemin, ""


def _noms_portes(item: Any, reste: str) -> List[str]:
    """Noms que porte un élément de la liste de premier niveau : le sien (reste vide) ou ceux du reste."""
    if not reste:
        n = _nom(item)
        return _scinder(n) if n else []
    return [m for n in (_nom_imbrique(x) for x in _items(item, reste)) if n for m in _scinder(n)]


def inventaire(conception: Dict[str, Any]) -> Dict[str, List[str]]:
    """Éléments qui doivent chacun avoir une tâche, par catégorie (sans doublon, dans l'ordre)."""
    inv: Dict[str, List[str]] = {c: [] for c in CATEGORIES}
    for cat, chemin, _ in SPECS_ELEMENTS:
        for n in _elements_au_chemin(conception, chemin):
            if n not in inv[cat]:
                inv[cat].append(n)
    for n in _composants_ia(conception):
        if n not in inv["agentforce"]:
            inv["agentforce"].append(n)
    return inv


def _texte_taches(wbs: Dict[str, Any]) -> str:
    taches = [t for p in (wbs.get("phases") or []) if isinstance(p, dict)
              for t in (p.get("tasks") or [])]
    return json.dumps(taches, ensure_ascii=False)


def _present(nom: str, texte: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(nom)}(?![A-Za-z0-9_])", texte) is not None


def elements_manquants(wbs: Dict[str, Any], inv: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """Éléments de l'inventaire qu'aucune tâche du WBS ne nomme (mot entier). {} si complet."""
    texte = _texte_taches(wbs)
    manque: Dict[str, List[str]] = {}
    for cat, noms in inv.items():
        absents = [n for n in noms if not _present(n, texte)]
        if absents:
            manque[cat] = absents
    return manque


# ── Découpage ───────────────────────────────────────────────────────────────

def _contexte_groupes(conception: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    ctx: Dict[str, Dict[str, Any]] = {g: {} for g, _ in GROUPES}
    for cle, valeur in conception.items():
        if cle in _HORS_SECTIONS:
            continue
        if cle == "automation_design" and isinstance(valeur, dict):
            for sous, v in valeur.items():
                if sous == "metadata_components" and isinstance(v, list):
                    # 23/12/2026 : liste typée — les composants IA vont au lot Agentforce, le reste
                    # (règles de doublons, ressources statiques…) reste avec l'automatisation.
                    ia = [x for x in v if _est_ia(x)]
                    autres = [x for x in v if not _est_ia(x)]
                    if ia:
                        ctx["agentforce"].setdefault("automation_design", {})[sous] = ia
                    if autres:
                        ctx["automatisation"].setdefault("automation_design", {})[sous] = autres
                    continue
                groupe = ("apex" if sous in _AD_APEX else "modele_donnees" if sous in _AD_MODELE
                          else "agentforce" if sous in _AD_AGENTFORCE else "automatisation")
                ctx[groupe].setdefault("automation_design", {})[sous] = v
            continue
        ctx[_SECTIONS_GROUPE.get(cle, "transverse")][cle] = valeur
    return ctx


def _filtrer_contexte(contexte: Dict[str, Any], groupe: str, garder: set) -> Dict[str, Any]:
    """Copie du contexte où les listes d'éléments du groupe ne gardent que `garder`.

    Une liste dont les éléments portent des éléments imbriqués (agent → sujets → actions) garde un
    élément s'il porte, lui ou un de ses imbriqués, un nom de `garder` ; il est gardé entier."""
    ctx = copy.deepcopy(contexte)
    restes: Dict[str, List[str]] = {}
    for _, chemin, g in SPECS_ELEMENTS:
        if g == groupe:
            racine, reste = _racine_et_reste(chemin)
            restes.setdefault(racine, []).append(reste)
    for racine, liste_restes in restes.items():
        *parents, feuille = racine.split(".")
        noeud: Any = ctx
        for morceau in parents:
            noeud = noeud.get(morceau) if isinstance(noeud, dict) else None
        if isinstance(noeud, dict) and isinstance(noeud.get(feuille), list):
            noeud[feuille] = [x for x in noeud[feuille]
                              if any(n in garder for r in liste_restes for n in _noms_portes(x, r))]
    return ctx


def _index(conception: Dict[str, Any]) -> Dict[str, List[str]]:
    """Index compact de toute la conception (référence pour chaque lot)."""
    idx = {LIBELLES[c]: v for c, v in inventaire(conception).items() if v}
    for libelle, chemin in (("custom objects", "data_model.custom_objects"),
                            ("permission sets", "security_model.permission_sets")):
        noms = _elements_au_chemin(conception, chemin)
        if noms:
            idx[libelle] = noms
    return idx


def decouper(conception: Dict[str, Any], gaps: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Lots du WBS. Chaque lot : groupe, titre, contexte (sections), elements [(cat, nom)], gaps."""
    contextes = _contexte_groupes(conception)
    elements_par_groupe: Dict[str, List[Tuple[str, str]]] = {g: [] for g, _ in GROUPES}
    deja = set()
    for cat, chemin, groupe in SPECS_ELEMENTS:
        for n in _elements_au_chemin(conception, chemin):
            if (cat, n) not in deja:
                deja.add((cat, n))
                elements_par_groupe[groupe].append((cat, n))
    for n in _composants_ia(conception):
        if ("agentforce", n) not in deja:
            deja.add(("agentforce", n))
            elements_par_groupe["agentforce"].append(("agentforce", n))

    replis = [_groupe_ecart(g, contextes) for g in gaps]
    lots: List[Dict[str, Any]] = []
    for groupe, titre in GROUPES:
        elements = elements_par_groupe[groupe]
        contexte = contextes[groupe]
        # Essai 205 : un groupe sans section ni élément garde son lot s'il a des écarts à traiter.
        if not elements and not contexte and groupe != "transverse" and groupe not in replis:
            continue
        n_lots = max(1, math.ceil(len(elements) / MAX_ELEMENTS_PAR_LOT))
        taille = math.ceil(len(elements) / n_lots) if elements else 0
        for k in range(n_lots):
            morceau = elements[k * taille:(k + 1) * taille]
            noms = {n for _, n in morceau}
            lots.append({
                "groupe": groupe,
                "titre": titre if n_lots == 1 else f"{titre} ({k + 1}/{n_lots})",
                "contexte": _filtrer_contexte(contexte, groupe, noms) if elements else contexte,
                "elements": morceau,
                "gaps": [],
            })

    # Chaque écart va au lot dont il cite le plus d'éléments ; à égalité, au lot du groupe
    # désigné par sa catégorie s'il en est, sinon au premier ; sans élément cité, au premier
    # lot du groupe de sa catégorie ; sinon au lot transverse.
    # Correctifs Arvelle (point 5) : l'égalité ne dépend plus de l'ordre des groupes (avec
    # l'Apex placé avant les flows, 4 écarts AUTOMATION de la fixture 196 changeaient de lot).
    # 206 (29/12) : un écart de Jordan qui cite un flow partait au lot des flows, où une tâche de Jordan
    # est exigée par l'écart et refusée par la règle des lots. Jordan a sa passe : toujours au transverse.
    for gap, groupe in zip(gaps, replis):
        if str(gap.get("assigned_agent") or "").strip().lower() == "jordan":
            lots[-1]["gaps"].append(gap)
            continue
        texte = json.dumps(gap, ensure_ascii=False)
        scores = [(sum(1 for _, n in lot["elements"] if _present(n, texte)), lot) for lot in lots]
        haut = max((s for s, _ in scores), default=0)
        meilleur = None
        if haut > 0:
            ex_aequo = [lot for s, lot in scores if s == haut]
            meilleur = next((l for l in ex_aequo if l["groupe"] == groupe), ex_aequo[0])
        if meilleur is None:
            meilleur = next((l for l in lots if l["groupe"] == groupe), lots[-1])
        meilleur["gaps"].append(gap)
    return lots


# ── Prompts ─────────────────────────────────────────────────────────────────

SANS_JORDAN = ("- Do NOT create any Jordan task (org connection, deployment, environment): Jordan's tasks are "
               "produced by a dedicated pass, one deployment per BUILD phase.")


def bloc_lot(numero: int, total: int, lot: Dict[str, Any]) -> str:
    """Consigne ajoutée au prompt WBS pour un lot."""
    lignes = [
        f"## SCOPE OF THIS CALL — LOT {numero}/{total}: {lot['titre']}",
        "The WBS is produced in several calls, one per part of the design; code assembles them.",
        "In this call:",
        "- Produce ONLY the tasks for the design sections given in ARCHITECTURE REFERENCE above AND for the "
        "gaps given in GAP ANALYSIS above.",
        "- EVERY element listed below MUST be named with its exact API name in at least one task "
        "(task name or implementation_spec). A task may group closely related elements only if its "
        "implementation_spec details each of them.",
        f"- Task ids: L{numero}-001, L{numero}-002, ... `dependencies` may only cite ids of this lot; "
        "a prerequisite from another part of the design goes in `prerequisites` (list of component names).",
        "- General rules 4, 8, 9 and 10 (global counts and percentages) apply to the assembled WBS, "
        "not to this lot: ignore them here. Omit `resource_allocation` (computed by code).",
        "- The COMPONENT INDEX lists the whole design for reference only: do NOT create tasks for "
        "components outside this lot.",
        SANS_JORDAN,
    ]
    if lot["groupe"] == "transverse":
        lignes.append(
            "- This lot covers the cross-cutting work for the WHOLE design: test tasks (Elena), "
            "pipeline and deployments (Jordan), reference data loading (Aisha), documentation and "
            "training (Lucas), architecture reviews (Marcus). Use the component index and the gaps above."
        )
    lignes += ["", MARQUEUR_ELEMENTS]
    lignes += [f"- `{n}` ({LIBELLES[c]})" for c, n in lot["elements"]] or ["(none in this lot)"]
    lignes += [MARQUEUR_FIN, wbs_ecarts.bloc_a_couvrir(lot["gaps"])]
    return "\n".join(lignes).rstrip("\n")


def bloc_index(conception: Dict[str, Any]) -> str:
    return "## COMPONENT INDEX (whole design, reference only)\n" + "\n".join(
        f"- {k}: {', '.join(v)}" for k, v in _index(conception).items())


def lot_complement(conception: Dict[str, Any], gaps: Sequence[Dict[str, Any]],
                   manque: Dict[str, List[str]], ecarts: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """Lot de complément : les éléments manquants, leurs sections et leurs écarts ; `ecarts` = écarts sans
    tâche (essai 205), avec les sections de la conception qui nomment leurs composants."""
    noms_ecarts = {n for e in ecarts for n in wbs_ecarts.noms_attendus(e)}
    noms = {n for v in manque.values() for n in v}
    restes: Dict[str, List[str]] = {}
    for _, chemin, _g in SPECS_ELEMENTS:
        racine, reste = _racine_et_reste(chemin)
        restes.setdefault(racine, []).append(reste)
    contexte: Dict[str, Any] = {}
    for racine, liste_restes in restes.items():   # ordre des sections, puis ordre de la conception
        noeud = _suivre(conception, racine)
        candidats = noeud if isinstance(noeud, list) else [noeud] if noeud is not None else []
        retenus = [x for x in candidats if any(n in noms for r in liste_restes for n in _noms_portes(x, r))]
        if retenus:
            contexte[racine] = retenus
        voisins = [x for x in candidats if x not in retenus
                   and any(_present(n, json.dumps(x, ensure_ascii=False)) for n in noms_ecarts)]
        if voisins:
            contexte.setdefault(racine, []).extend(voisins)
    ids = {id(e) for e in ecarts}
    return {
        "groupe": "complement",
        "titre": "Complement — elements without a task after assembly",
        "contexte": contexte,
        "elements": [(c, n) for c, v in manque.items() for n in v],
        "gaps": [g for g in gaps if id(g) in ids
                 or any(_present(n, json.dumps(g, ensure_ascii=False)) for n in noms)],
        "ecarts": list(ecarts),
    }


def bloc_complement(lot: Dict[str, Any], wbs: Optional[Dict[str, Any]] = None) -> str:
    lignes = [
        MARQUEUR_COMPLEMENT,
        "The WBS assembled from the previous calls has NO task for the elements and gaps below. Produce "
        "tasks ONLY for them, with full implementation_spec. Task ids: C-001, C-002, ... "
        "`dependencies` may only cite ids of this call; other prerequisites go in `prerequisites`.",
        SANS_JORDAN,
        "", MARQUEUR_ELEMENTS,
    ]
    lignes += [f"- `{n}` ({LIBELLES[c]})" for c, n in lot["elements"]]
    lignes += [MARQUEUR_FIN, wbs_ecarts.bloc_a_couvrir(lot.get("ecarts") or []),
               wbs_ecarts.bloc_deja_faites(wbs or {}, lot.get("ecarts") or [])]
    return "\n".join(lignes).rstrip("\n")


# ── Assemblage ──────────────────────────────────────────────────────────────

def cause_illisible(partie: Any) -> Optional[str]:
    """Pourquoi un WBS partiel ne peut pas être assemblé ; None s'il est lisible.

    G2 (06/12) : la cause est rendue au modèle quand le lot est redemandé une fois.
    """
    if not isinstance(partie, dict):
        return f"la réponse n'est pas un objet JSON ({type(partie).__name__})"
    if "parse_error" in partie:
        return f"JSON non analysable : {partie['parse_error']}"
    if not isinstance(partie.get("phases"), list):
        return "objet JSON sans liste `phases`"
    return None


_ID_LOCAL = re.compile(r"(?:PHASE-)?[A-Z]{1,4}\d*-\d{2,3}")


def _renommer(objet: Any, textes: Dict[str, str]) -> Any:
    """Copie de `objet` où les identifiants locaux de `textes` sont remplacés dans les chaînes, sauf dans
    `id`, `dependencies` et `gap_refs` (traités à part, ou étrangers à la renumérotation)."""
    if not textes:
        return dict(objet) if isinstance(objet, dict) else objet
    motif = re.compile(r"(?<![A-Za-z0-9_-])(?:" + "|".join(
        re.escape(k) for k in sorted(textes, key=len, reverse=True)) + r")(?![A-Za-z0-9_-])")

    def passer(x: Any) -> Any:
        if isinstance(x, str):
            return motif.sub(lambda m: textes[m.group(0)], x)
        if isinstance(x, list):
            return [passer(v) for v in x]
        if isinstance(x, dict):
            return {k: v if k in ("id", "dependencies", "gap_refs", "uc_refs") else passer(v) for k, v in x.items()}
        return x
    return passer(objet)


def assembler(parties: Sequence[Dict[str, Any]], globales_depuis: Optional[int] = None) -> Dict[str, Any]:
    """Réunit des WBS partiels, renumérote les tâches et les phases, réécrit les dépendances.

    Une dépendance qui ne désigne aucune tâche de son lot n'est pas jetée : elle va dans
    `prerequisites`. Un lot illisible lève :class:`WbsIncompletError`.

    Mission WBS (07/12) : les parties d'indice >= `globales_depuis` (base 0 ; les passes par
    destinataire et le complément transverse) peuvent aussi citer l'id global (TASK-NNN) d'une
    tâche d'une partie PRÉCÉDENTE : la numérotation est séquentielle dans l'ordre des parties,
    donc ces ids sont stables quand on ajoute des parties à la fin. Un id local l'emporte ; un
    id global inexistant ou d'une partie suivante va dans `prerequisites`.
    """
    phases: List[Dict[str, Any]] = []
    jalons: List[Dict[str, Any]] = []
    chemin_critique: List[str] = []
    risques: List[Any] = []
    n_tache = 0
    ids_assembles: List[str] = []
    for i, partie in enumerate(parties, 1):
        cause = cause_illisible(partie)
        if cause:
            raise WbsIncompletError(f"lot {i} illisible ({cause}) : le WBS n'est pas assemblé")
        correspondance: Dict[str, str] = {}
        anterieurs = (set(ids_assembles) if globales_depuis is not None and i - 1 >= globales_depuis
                      else set())
        nouveaux_ids: List[str] = []
        for p in partie["phases"]:
            for t in (p.get("tasks") or []) if isinstance(p, dict) else []:
                n_tache += 1
                nouveau = f"TASK-{n_tache:03d}"
                if t.get("id") is not None:
                    correspondance.setdefault(str(t["id"]), nouveau)
                nouveaux_ids.append(nouveau)
        suivants = iter(nouveaux_ids)
        # Essai 205 : « L4-008 », « PHASE-L4-01 » cités dans les textes restaient tels quels dans le document
        # remis au client. Ils suivent la renumérotation ; seuls les identifiants à préfixe de lot changent.
        n_phase = len(phases)
        textes = {k: v for k, v in correspondance.items() if _ID_LOCAL.fullmatch(k)}
        for p in partie["phases"]:
            if isinstance(p, dict):
                n_phase += 1
                if _ID_LOCAL.fullmatch(str(p.get("id") or "")):
                    textes[str(p["id"])] = f"PHASE-{n_phase:02d}"
        for p in partie["phases"]:
            if not isinstance(p, dict):
                continue
            p = _renommer(p, textes)
            taches = []
            for t in p.get("tasks") or []:
                t = dict(t)
                t["id"] = next(suivants)
                deps, prerequis = [], list(t.get("prerequisites") or [])
                for d in t.get("dependencies") or []:
                    if str(d) in correspondance:
                        deps.append(correspondance[str(d)])
                    elif str(d) in anterieurs:
                        deps.append(str(d))
                    else:
                        prerequis.append(d)
                t["dependencies"] = deps
                if prerequis:
                    t["prerequisites"] = prerequis
                taches.append(t)
            p["tasks"] = taches
            p["id"] = f"PHASE-{len(phases) + 1:02d}"
            phases.append(p)
        ids_assembles += nouveaux_ids
        for j in partie.get("milestones") or []:
            if isinstance(j, dict):
                jalons.append({**_renommer(j, textes), "id": f"MS-{len(jalons) + 1:02d}"})
        chemin_critique += [correspondance[str(x)] for x in partie.get("critical_path") or []
                            if str(x) in correspondance]
        risques += [_renommer(r, textes) for r in partie.get("risks_and_mitigations") or []]

    repartition: Dict[str, Dict[str, Any]] = {}
    toutes = [t for p in phases for t in p["tasks"]]
    for t in toutes:
        agent = str(t.get("assigned_agent") or "MANUAL")
        r = repartition.setdefault(agent, {"task_count": 0, "effort_days": 0.0})
        r["task_count"] += 1
        try:
            r["effort_days"] += float(t.get("effort_days") or 0)
        except (TypeError, ValueError):
            pass
    for r in repartition.values():
        r["percentage"] = f"{round(100 * r['task_count'] / len(toutes))}%" if toutes else "0%"

    return {
        "artifact_id": "WBS-001",
        "title": "Work Breakdown Structure",
        "phases": phases,
        "milestones": jalons,
        "resource_allocation": repartition,
        "critical_path": chemin_critique,
        "risks_and_mitigations": risques,
    }
