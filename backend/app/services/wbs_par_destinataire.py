"""Passes par destinataire du WBS : le travail transverse (déploiement, reprise de données,
tests, documentation, revues), après les lots de conception du studio.

Historique. Atelier (décision de Sam du 28/11/2026) : « le WBS est la liste de tâches de
l'équipe dans la version Team : il doit rester exhaustif » → squelette, une passe par
destinataire dans l'ordre du BUILD, fusion. Studio (F1, 05/12) : lots de sections de la
conception avec contrôle de complétude par script, routés sur Bolt (G2, 06/12). La fusion du
06/12 avait gardé le studio seul ; tout le transverse tenait dans UN lot (`transverse`) que
rien ne contrôlait. Rejeu G2 de l'exécution 196 : Elena 17 tâches dont 5 `test_unit` pour 15
classes/triggers Apex, Jordan 5, Lucas 4, Aisha 2.

Mission WBS (07/12/2026) : les lots de conception restent (`wbs_decoupe`) ; le lot
`transverse` est remplacé par les passes de :data:`PASSES_TRANSVERSES` (reprises de
:data:`PASSES`, même ordre), chacune recevant les phases et le résumé des tâches déjà
produites. Une passe dont la matière dépasse :data:`wbs_decoupe.MAX_ELEMENTS_PAR_LOT`
éléments (Elena : un test par classe/trigger Apex) est découpée en sous-passes.
:func:`controle_transverse` est le contrôle par script du transverse.

Ce module est pur (aucun appel LLM, aucune base). La boucle d'appels est dans le mode `wbs`
de Marcus (`agents/roles/salesforce_solution_architect.py`). Les modes `wbs_squelette` /
`wbs_lot` de Marcus et la fusion de l'atelier (squelette + passes) sont supprimés : la
fusion est celle de :func:`wbs_decoupe.assembler`.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.services import wbs_decoupe

#: (destinataire, préfixe provisoire, périmètre, types de tâches attendus) — ordre du BUILD
#: (atelier, 28/11). Les passes de conception (Raj, Diego, Zara) sont couvertes par les lots
#: de sections du studio ; seules les passes transverses sont appelées (PASSES_TRANSVERSES).
PASSES: List[Tuple[str, str, str, List[str]]] = [
    # Complément Jordan (décision de Sam, 07/12) : « il confirme la connexion de l'org et pousse les
    # devs » — une livraison par phase du BUILD (JordanDeployService est appelé à la fin de chaque
    # phase par phased_build_executor). Plus de trio prepare/execute/validate, CI/CD ni packaging.
    ("Jordan", "JOR", "target org connection check, then one deployment per BUILD phase",
     ["setup_environment", "deploy_execute"]),
    ("Raj", "RAJ1", "data model: custom and standard objects, fields, relationships, formula fields, "
     "record types, page layouts, Lightning apps", ["dev_data_model", "dev_formula", "config_layouts",
                                                     "config_apps"]),
    ("Diego", "DIE", "all Apex: classes, triggers, batch, queueable, schedulable, integrations, REST/SOAP",
     ["dev_apex"]),
    ("Zara", "ZAR", "all UI code: Lightning Web Components, Aura, Lightning pages", ["dev_lwc"]),
    ("Raj", "RAJ2", "automation and security: flows, validation rules, permission sets, profiles, "
     "sharing model and rules, reports and dashboards", ["dev_flow", "dev_validation", "setup_permissions",
                                                         "config_profiles", "config_sharing",
                                                         "config_reports"]),
    ("Aisha", "AIS", "data migration: source analysis, mapping, transformation, loads, reconciliation, "
     "data quality", []),
    ("Elena", "ELE", "all testing: Apex unit tests, integration tests, UAT preparation and execution",
     ["test_unit", "test_integration", "test_uat"]),
    ("Lucas", "LUC", "documentation and training: technical docs, user guides, training materials",
     ["doc_technical", "doc_user", "doc_training"]),
    ("Marcus", "MAR", "architecture reviews and design oversight only", ["doc_technical"]),
]
DESTINATAIRES_TRANSVERSES = ("Jordan", "Aisha", "Elena", "Lucas", "Marcus")
PASSES_TRANSVERSES = [p for p in PASSES if p[0] in DESTINATAIRES_TRANSVERSES]

TYPES_DEPLOIEMENT = ("deploy_prepare", "deploy_execute", "deploy_validate")
TYPES_DOC = ("doc_technical", "doc_user", "doc_training")
TYPES_SETUP = ("setup_environment", "setup_repository")
#: Types qui ne sont pas du développement à déployer (tests, docs, déploiement, socle).
TYPES_NON_DEV = set(TYPES_DEPLOIEMENT) | set(TYPES_DOC) | set(TYPES_SETUP) | {
    "test_unit", "test_integration", "test_uat", "devops_setup"}
#: Destinataires dont les tâches ne sont pas du développement à déployer. Aisha : une reprise
#: de données se CHARGE (scripts de la phase 6 du BUILD), elle ne passe pas par un déploiement
#: de métadonnées ; et sa passe vient après celle de Jordan, qui doit connaître tout ce qu'il
#: déploie. Les rapports de Raj (phase 6) restent du développement à déployer.
AGENTS_NON_DEV = {"elena", "jordan", "lucas", "marcus", "manual", "aisha"}

#: Une conception « décrit une reprise de données » si une clé (à tout niveau) correspond.
_CLE_REPRISE = re.compile(r"migration|data_load|data_loading|reprise", re.I)

MARQUEUR_PASSE = "## SCOPE OF THIS CALL — RECIPIENT PASS"
MARQUEUR_COMPLEMENT_TRANSVERSE = "## CROSS-CUTTING COMPLEMENT CALL"


# ── Lecture du WBS ──────────────────────────────────────────────────────────

def taches(wbs: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [t for p in (wbs.get("phases") or []) if isinstance(p, dict)
            for t in (p.get("tasks") or []) if isinstance(t, dict)]


def _type(t: Dict[str, Any]) -> str:
    return str(t.get("task_type") or "").lower()


def phases_build() -> Dict[int, str]:
    """Phases du BUILD (numéro → nom), lues dans l'exécuteur du BUILD (source unique)."""
    from app.services.phased_build_executor import PhasedBuildExecutor
    return {p["phase"]: p["name"] for p in PhasedBuildExecutor.BUILD_PHASES}


def developpement_par_phase_build(wbs: Dict[str, Any]) -> Dict[int, List[str]]:
    """Ids des tâches de développement, par phase du BUILD (classement du BUILD lui-même :
    `PhasedBuildExecutor.group_tasks_by_phase`, sur une copie). Phases vides omises."""
    from app.services.phased_build_executor import PhasedBuildExecutor
    dev = [copy.deepcopy(t) for t in taches(wbs)
           if _type(t) not in TYPES_NON_DEV
           and str(t.get("assigned_agent") or "").lower() not in AGENTS_NON_DEV]
    groupes = PhasedBuildExecutor.group_tasks_by_phase(object.__new__(PhasedBuildExecutor), dev)
    return {n: [str(t.get("id")) for t in ts] for n, ts in groupes.items() if ts}


def _cles(noeud: Any) -> List[Tuple[str, Any]]:
    out: List[Tuple[str, Any]] = []
    if isinstance(noeud, dict):
        for k, v in noeud.items():
            out.append((str(k), v))
            out += _cles(v)
    elif isinstance(noeud, list):
        for x in noeud:
            out += _cles(x)
    return out


def reprise_decrite(conception: Dict[str, Any]) -> bool:
    """Vrai si la conception porte une section de reprise de données non vide (clé
    `*migration*`, `data_load*`, `reprise*`). Une mention en passant dans un texte ne compte pas."""
    return any(_CLE_REPRISE.search(k) and v not in (None, "", [], {}) for k, v in _cles(conception))


# ── Contrôle par script ─────────────────────────────────────────────────────

def _lie_a_phase(t: Dict[str, Any], numero: int, nom: str, ids: set) -> bool:
    cible = t.get("target_build_phase")
    if cible is not None and str(cible).strip().lower() in (str(numero), nom.lower()):
        return True
    return any(str(d) in ids for d in t.get("dependencies") or [])


def plafond_jordan(wbs: Dict[str, Any]) -> int:
    """Nombre maximal de tâches Jordan : 1 connexion de l'org + 1 déploiement par phase du BUILD
    qui contient du développement + 1 de marge (accès au dépôt, s'il fait l'objet d'une tâche à
    part). 196 : 6 phases → 8. Complément Jordan, décision de Sam du 07/12 (« pourquoi Jordan
    aurait 35 tâches ? »)."""
    return 1 + len(developpement_par_phase_build(wbs)) + 1


def _taches_jordan(ts: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [t for t in ts if str(t.get("assigned_agent") or "").lower() == "jordan"]


def _libelle_plafond(n: int, plafond: int) -> str:
    return (f"{n} tâches Jordan pour un plafond de {plafond} (1 connexion de l'org + 1 déploiement par "
            "phase du BUILD avec développement + 1 de marge)")


def cause_jordan_dans_lot(partie: Any) -> Optional[str]:
    """Un lot de conception ne crée pas de tâche Jordan (connexion et déploiements viennent de sa
    passe). Rejeu 196, essai 3 : 8 tâches Jordan venaient des lots (déploiement par lot)."""
    if not isinstance(partie, dict):
        return None
    n = len(_taches_jordan(taches(partie)))
    if n:
        return (f"le lot contient {n} tâche(s) affectée(s) à Jordan : la connexion de l'org et les "
                "déploiements sont produits par la passe Jordan ; ne produire que les tâches du lot")
    return None


def retirer_jordan(partie: Any) -> List[str]:
    """Retire d'un lot les tâches de Jordan et les dépendances vers elles ; rend leurs noms. Sa passe les produit
    de toute façon, et le contrôle des écarts dit ensuite s'il en manque une. 206 (29/12) : quatre puis une de
    ces tâches, et tout le SDS s'arrêtait. Un lot qui n'aurait rien d'autre est laissé tel quel : il est redemandé."""
    if wbs_decoupe.cause_illisible(partie) is not None:
        return []
    ts = taches(partie)
    retirees = _taches_jordan(ts)
    if not retirees or len(retirees) == len(ts):
        return []
    ids = {str(t.get("id")) for t in retirees}
    for phase in partie["phases"]:
        if isinstance(phase, dict) and isinstance(phase.get("tasks"), list):
            phase["tasks"] = [t for t in phase["tasks"] if not any(t is r for r in retirees)]
    for t in taches(partie):
        if isinstance(t.get("dependencies"), list):
            t["dependencies"] = [d for d in t["dependencies"] if str(d) not in ids]
    return [str(t.get("name") or t.get("id")) for t in retirees]


def attendus_transverse(wbs: Dict[str, Any], conception: Dict[str, Any]) -> Dict[str, Any]:
    """Ce que le contrôle transverse exige pour ce WBS et cette conception."""
    inv = wbs_decoupe.inventaire(conception)
    noms = phases_build()
    return {
        "test_unit": list(inv.get("apex") or []),
        "deploiement": [f"{n}:{noms[n]}" for n in sorted(developpement_par_phase_build(wbs))],
        "socle": ["setup_environment"],
        "plafond_jordan": plafond_jordan(wbs),
        "reprise_donnees": reprise_decrite(conception),
        "documentation": list(TYPES_DOC),
    }


def controle_transverse(wbs: Dict[str, Any], conception: Dict[str, Any]) -> Dict[str, List[str]]:
    """Manques du transverse ({} si complet). Règles (mission WBS §1.3) :

    - `test_unit` : chaque classe et chaque trigger Apex inventoriés sont nommés (mot entier)
      par au moins une tâche `test_unit` ;
    - `deploiement` : chaque phase du BUILD qui contient du développement a un `deploy_execute`
      lié — lien = champ `target_build_phase` (numéro ou nom de la phase) ou dépendance directe
      vers une tâche de développement de cette phase. Le BUILD livre par phase (Diego a besoin
      des champs de Raj) : un déploiement unique en fin de projet ne suffit pas ;
    - `socle` : au moins un `setup_environment` (connexion de l'org cible) ;
    - `plafond_jordan` : au plus :func:`plafond_jordan` tâches Jordan dans tout le WBS (complément
      Jordan, décision de Sam du 07/12). Un complément ne pouvant pas retirer de tâches, un
      dépassement à ce stade arrête le WBS sans appel de complément ;
    - `reprise_donnees` : si la conception décrit une reprise, au moins une tâche Aisha ;
    - `documentation` : au moins un `doc_technical`, un `doc_user`, un `doc_training`.
    """
    ts = taches(wbs)
    att = attendus_transverse(wbs, conception)
    manque: Dict[str, List[str]] = {}

    texte_tests = wbs_decoupe._texte_taches({"phases": [{"tasks": [t for t in ts if _type(t) == "test_unit"]}]})
    sans_test = [n for n in att["test_unit"] if not wbs_decoupe._present(n, texte_tests)]
    if sans_test:
        manque["test_unit"] = sans_test

    dev = developpement_par_phase_build(wbs)
    noms = phases_build()
    executes = [t for t in ts if _type(t) == "deploy_execute"]
    sans_deploiement = [f"{n}:{noms[n]}" for n in sorted(dev)
                        if not any(_lie_a_phase(t, n, noms[n], set(dev[n])) for t in executes)]
    if sans_deploiement:
        manque["deploiement"] = sans_deploiement

    types_presents = {_type(t) for t in ts}
    socle = [ty for ty in att["socle"] if ty not in types_presents]
    if socle:
        manque["socle"] = socle
    n_jordan = len(_taches_jordan(ts))
    if n_jordan > att["plafond_jordan"]:
        manque["plafond_jordan"] = [_libelle_plafond(n_jordan, att["plafond_jordan"])]
    if att["reprise_donnees"] and not any(str(t.get("assigned_agent") or "").lower() == "aisha" for t in ts):
        manque["reprise_donnees"] = ["aucune tâche Aisha alors que la conception décrit une reprise de données"]
    docs = [ty for ty in TYPES_DOC if ty not in types_presents]
    if docs:
        manque["documentation"] = docs
    return manque


# ── Plan des passes ─────────────────────────────────────────────────────────

def _decouper_elements(elements: List[Tuple[str, str]]) -> List[List[Tuple[str, str]]]:
    if not elements:
        return [[]]
    n = max(1, math.ceil(len(elements) / wbs_decoupe.MAX_ELEMENTS_PAR_LOT))
    taille = math.ceil(len(elements) / n)
    return [elements[k * taille:(k + 1) * taille] for k in range(n)]


def plan_passes(conception: Dict[str, Any], wbs_lots: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Passes transverses, dans l'ordre de :data:`PASSES_TRANSVERSES`. Chaque passe :
    destinataire, prefixe, perimetre, types, consigne, elements [(libellé, nom)]."""
    inv = wbs_decoupe.inventaire(conception)
    noms = phases_build()
    dev = developpement_par_phase_build(wbs_lots)
    reprise = reprise_decrite(conception)
    plan: List[Dict[str, Any]] = []
    for dest, prefixe, perimetre, types in PASSES_TRANSVERSES:
        base = {"destinataire": dest, "prefixe": prefixe, "perimetre": perimetre, "types": list(types)}
        if dest == "Jordan":
            plan.append(dict(base, consigne=(
                f"Produce EXACTLY {1 + len(dev)} tasks: EXACTLY one setup_environment task (check the "
                "connection to the target Salesforce org, and the repository access the BUILD uses), then "
                "EXACTLY one deploy_execute task per BUILD phase listed below, named after the phase "
                "(e.g. \"Deploy BUILD phase 1 — data_model\"), carrying `\"target_build_phase\": <phase "
                "number>`, whose `dependencies` cite the task ids of that phase from the list below. "
                "Nothing else: no extra environment, no pipeline, no packaging, no separate preparation or "
                "validation task (the BUILD deploys and checks each phase itself)."),
                elements=[("BUILD phase", f"{n}:{noms[n]} — tasks {', '.join(dev[n])}") for n in sorted(dev)]))
        elif dest == "Aisha":
            plan.append(dict(base, consigne=(
                "The design describes a data migration: cover it entirely (source analysis, mapping, "
                "transformation, loads per object, reconciliation, data quality)." if reprise else
                "The design describes no data migration section: produce only the reference and "
                "configuration data loads the design needs (and their checks), or no task at all."),
                elements=[]))
        elif dest == "Elena":
            apex = [("Apex class/trigger", n) for n in inv.get("apex") or []]
            morceaux = _decouper_elements(apex)
            for k, morceau in enumerate(morceaux, 1):
                plan.append(dict(base, prefixe=f"{prefixe}{k}", types=["test_unit"],
                                 sous_passe=f"tests unitaires {k}/{len(morceaux)}",
                                 consigne=(
                                     "Produce ONLY test_unit tasks: for EACH Apex class/trigger listed "
                                     "below, at least one test_unit task that names it with its exact API "
                                     "name, with its test class, scenarios (positive, negative, bulk) and "
                                     "the dependency on the task that develops it."),
                                 elements=morceau))
            plan.append(dict(base, prefixe=f"{prefixe}{len(morceaux) + 1}",
                             types=["test_integration", "test_uat"], sous_passe="intégration et recette",
                             consigne=(
                                 "Produce ONLY test_integration and test_uat tasks (unit tests are produced "
                                 "by other calls): end-to-end tests of the flows, LWC, Agentforce agent and "
                                 "integrations of the COMPONENT INDEX, the test plan, UAT preparation and "
                                 "execution by business scenario."),
                             elements=[]))
        elif dest == "Lucas":
            plan.append(dict(base, consigne=(
                "Produce at least one doc_technical, one doc_user and one doc_training task (more when the "
                "design has several user populations or modules)."), elements=[]))
        else:  # Marcus
            plan.append(dict(base, consigne=(
                "Produce ONLY architecture review tasks (design review per BUILD phase, security review, "
                "go-live readiness review), task_type doc_technical."), elements=[]))
    return plan


# ── Prompts ─────────────────────────────────────────────────────────────────

def resume_taches(ts: Sequence[Dict[str, Any]]) -> str:
    """Une ligne par tâche déjà produite : id | destinataire | type | nom."""
    lignes = [f"{t.get('id')} | {t.get('assigned_agent')} | {t.get('task_type')} | "
              f"{str(t.get('name', ''))[:140]}" for t in ts]
    return "\n".join(lignes) if lignes else "(none)"


def bloc_commun(wbs_lots: Dict[str, Any]) -> str:
    """Partie commune à toutes les passes (avant MARQUEUR_CACHE) : phases et tâches des lots.

    Rejeu du 07/12 (196, Bolt) : avec un résumé présenté comme simple « référence », la passe
    Jordan a réécrit tout le WBS depuis TASK-001 et a été coupée à 64 000 jetons. Le résumé
    est donc annoncé comme une liste de tâches EXISTANTES à ne jamais reproduire."""
    phases = "\n".join(f"{p.get('id')} | {p.get('name')}" for p in wbs_lots.get("phases") or []
                       if isinstance(p, dict))
    return "\n".join([
        "## EXISTING TASKS — ALREADY DONE, NEVER REPRODUCE THEM",
        "The design elements already have ALL their tasks, listed below (global ids). They are NOT to "
        "be written again: you only cite their ids in `dependencies`.",
        "Phases:", phases or "(none)", "",
        "Tasks (id | recipient | type | name):", resume_taches(taches(wbs_lots)),
        "## END OF EXISTING TASKS",
    ])


#: Essai 205 (24/12/2026) : clé du manque « écarts sans tâche » dans le contrôle transverse.
CLE_ECARTS = "ecarts"


def bloc_passe(numero: int, total: int, passe: Dict[str, Any], deja_passes: Sequence[Dict[str, Any]],
               ecarts: Sequence[Dict[str, Any]] = ()) -> str:
    titre = passe["destinataire"] + (f" — {passe['sous_passe']}" if passe.get("sous_passe") else "")
    dest, pre = passe["destinataire"], passe["prefixe"]
    lignes = [
        f"{MARQUEUR_PASSE} {numero}/{total}: {titre}",
        "PASS MODE — THIS OVERRIDES THE MISSION, GENERAL RULES 4/5/8/9/10 AND THE OUTPUT EXAMPLE ABOVE.",
        "Do NOT produce a whole WBS. Do NOT rewrite any EXISTING TASK. Produce ONLY the NEW cross-cutting "
        f"tasks of ONE recipient, {dest}, for the whole design.",
        f"- Every task has \"assigned_agent\": \"{dest}\" and an id {pre}-001, {pre}-002, ... — never an "
        "id starting with TASK-.",
        f"- Scope: {passe['perimetre']}.",
        f"- Expected task_type values: {', '.join(passe['types']) or 'any type of the TASK TYPES table that fits the scope'}.",
        f"- {passe['consigne']}",
        "- One task per real unit of work within this scope, nothing summarized; keep implementation_spec "
        "concise (no copy of the design).",
        "- `dependencies` may cite ids of this call AND the global ids (TASK-NNN) of the EXISTING TASKS.",
        "- Omit `resource_allocation`, `milestones` and `critical_path` (computed by code).",
    ]
    if deja_passes:
        lignes += ["", "Tasks already produced by the previous recipient passes (existing too — do not repeat):",
                   resume_taches(deja_passes)]
    siens = [str(e.get("id")) for e in ecarts if isinstance(e, dict) and e.get("id")
             and str(e.get("assigned_agent") or "").lower() == dest.lower()]
    if siens:
        lignes.append(f"- Gaps assigned to {dest}: {', '.join(siens)}. Put each id in `gap_refs` of the task that "
                      "covers it, within this scope.")
    lignes += ["", wbs_decoupe.MARQUEUR_ELEMENTS]
    lignes += [f"- `{n}` ({lib})" for lib, n in passe["elements"]] or ["(none: see the scope)"]
    lignes += [wbs_decoupe.MARQUEUR_FIN, "",
               f"Output ONLY this JSON: {{\"phases\": [{{\"id\": \"{pre}-P1\", \"name\": \"...\", "
               f"\"tasks\": [{{\"id\": \"{pre}-001\", \"assigned_agent\": \"{dest}\", ...}}]}}]}}"]
    return "\n".join(lignes)


def cause_hors_passe(partie: Any, destinataire: str, plafond: Optional[int] = None) -> Optional[str]:
    """Pourquoi la réponse d'une passe n'est pas la sienne ; None si elle l'est. Une tâche
    affectée à un autre destinataire (la passe a recopié des tâches existantes) rend la réponse
    inutilisable : elle est redemandée une fois avec la cause, jamais filtrée en silence."""
    autres = sorted({str(t.get("assigned_agent")) for t in taches(partie) if isinstance(partie, dict)
                     and str(t.get("assigned_agent") or "").lower() != destinataire.lower()})
    if autres:
        return (f"la passe de {destinataire} contient des tâches affectées à {', '.join(autres)} "
                "(tâches existantes recopiées ?) : seules les nouvelles tâches de ce destinataire sont attendues")
    if plafond is not None and isinstance(partie, dict) and len(taches(partie)) > plafond:
        return (_libelle_plafond(len(taches(partie)), plafond)
                + " : produire exactement les tâches demandées, rien d'autre")
    return None


def bloc_complement_transverse(manque: Dict[str, List[str]]) -> str:
    consignes = {
        "test_unit": "one test_unit task (assigned_agent Elena) naming EACH of these Apex classes/triggers "
                     "with its exact API name",
        "deploiement": "for EACH of these BUILD phases, ONE deploy_execute task (assigned_agent Jordan) "
                       "with `\"target_build_phase\": <phase number>`",
        "socle": "one setup_environment task (assigned_agent Jordan) checking the target org connection",
        "reprise_donnees": "the data migration tasks (assigned_agent Aisha) for the migration the design describes",
        "documentation": "one task of EACH of these task types (assigned_agent Lucas)",
        CLE_ECARTS: "one task for EACH of these gaps, given to the gap's assigned agent, with the gap id in "
                    "`gap_refs`. If existing tasks listed above already do all of it, add instead "
                    "`\"gap_links\": [{\"gap\": \"<gap id>\", \"tasks\": [\"TASK-NNN\"]}]` at the top level",
    }
    lignes = [
        MARQUEUR_COMPLEMENT_TRANSVERSE,
        "The assembled WBS is still missing the cross-cutting work below. Produce tasks ONLY for it, with "
        "full implementation_spec, in the WBS JSON schema above (`phases` with `tasks`). Task ids: CT-001, "
        "CT-002, ... `dependencies` may cite ids of this call and the global ids (TASK-NNN) listed above.",
        "", wbs_decoupe.MARQUEUR_ELEMENTS,
    ]
    for cle, v in manque.items():
        lignes.append(f"- {consignes.get(cle, cle)}: {'; '.join(v)}")
    lignes.append(wbs_decoupe.MARQUEUR_FIN)
    return "\n".join(lignes)


def libelle_manque(manque: Dict[str, List[str]]) -> str:
    return "; ".join(f"{c} : {', '.join(v)}" for c, v in manque.items())


def separer_transverse(lots: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Lots de conception d'un côté, lot `transverse` de `wbs_decoupe.decouper` de l'autre (ses
    sections et ses écarts deviennent le contexte commun des passes). Le lot transverse ne
    porte jamais d'élément inventorié (aucune spec d'élément ne vise ce groupe)."""
    conception = [l for l in lots if l["groupe"] != "transverse"]
    transverse = [l for l in lots if l["groupe"] == "transverse"]
    if any(l["elements"] for l in transverse):
        raise wbs_decoupe.WbsIncompletError("lot transverse avec des éléments inventoriés : découpage incohérent")
    return conception, (transverse[0] if transverse else None)
