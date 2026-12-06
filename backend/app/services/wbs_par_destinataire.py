"""WBS de Marcus produit en plusieurs passes, une par destinataire, dans l'ordre du BUILD.

Decision de Sam (28/11/2026). Le WBS est la liste de taches de l'equipe dans la
version Team : il doit rester exhaustif. Exec. 25 (Opus 5.5) : un WBS d'un seul
tenant a ete coupe a 128 000 jetons (maximum du modele) apres 913 s, et
l'orchestrateur l'avait deja abandonne a 900 s → SDS sans WBS.

Deroule :
1. une passe « squelette » : phases, jalons, risques, sans taches ;
2. une passe par destinataire, dans l'ordre du BUILD (Jordan, Raj modele de
   donnees, Diego, Zara, Raj automatisation et securite, Aisha, Elena, Lucas,
   Marcus). Chaque passe recoit le squelette et la liste resumee des taches deja
   produites, pour declarer ses dependances sans rien dupliquer ;
3. une fusion : taches rangees dans leurs phases, numerotation globale TASK-NNN,
   dependances renumerotees et verifiees, repartition par destinataire et chemin
   critique recalcules. Le format de sortie est celui du WBS d'un seul tenant
   (lu par le BUILD et TASK_TYPE_TO_PHASE).

Une passe en echec est rejouee une fois ; si elle echoue encore, le WBS est
produit sans elle et le dit (metadata.passes_en_echec), jamais en silence.

Fusion atelier → studio (06/12/2026) : ce module n'est PLUS appele par
l'orchestrateur. La regle du studio (decision du 05-06/12) l'emporte : le WBS
passe par Marcus en mode « wbs », par lots, avec controle de completude et
routage G2 (local sur Bolt). Le module et les modes wbs_squelette / wbs_lot de
Marcus sont gardes pour memoire ; les rebrancher est une decision de Sam.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

#: (destinataire, prefixe provisoire, perimetre, types de taches attendus) —
#: ordre du BUILD (phased_build_executor.BUILD_PHASES), Jordan en tete pour les
#: environnements et la chaine de livraison.
PASSES: List[Tuple[str, str, str, List[str]]] = [
    ("Jordan", "JOR", "environments, source repository, CI/CD pipeline, packaging, every deployment "
     "and post-deployment validation", ["setup_environment", "setup_repository", "deploy_prepare",
                                         "deploy_execute", "deploy_validate"]),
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

_ID_PROVISOIRE = re.compile(r"^[A-Z0-9]+-\d+$")


def resume_taches(taches: List[Dict[str, Any]]) -> str:
    """Une ligne par tache deja produite : id | destinataire | type | phase | nom."""
    lignes = [
        f"{t.get('id')} | {t.get('assigned_agent')} | {t.get('task_type')} | {t.get('phase_id')} | "
        f"{str(t.get('name', ''))[:140]}"
        for t in taches
    ]
    return "\n".join(lignes) if lignes else "(none yet — this is the first task pass)"


def _taches_de(contenu: Any) -> List[Dict[str, Any]]:
    if isinstance(contenu, dict):
        if isinstance(contenu.get("tasks"), list):
            return [t for t in contenu["tasks"] if isinstance(t, dict)]
        # Le modele a parfois rendu des phases : on reprend leurs taches.
        taches = []
        for p in contenu.get("phases", []) or []:
            for t in (p.get("tasks") or []):
                if isinstance(t, dict):
                    t.setdefault("phase_id", p.get("id"))
                    taches.append(t)
        return taches
    if isinstance(contenu, list):
        return [t for t in contenu if isinstance(t, dict)]
    return []


def _chemin_critique(taches: List[Dict[str, Any]]) -> List[str]:
    """Plus long chemin (en jours d'effort) du graphe de dependances ; [] si cycle."""
    par_id = {t["id"]: t for t in taches}
    memo: Dict[str, Tuple[float, List[str]]] = {}
    en_cours: set = set()

    def plus_long(tid: str) -> Tuple[float, List[str]]:
        if tid in memo:
            return memo[tid]
        if tid in en_cours:
            raise ValueError("cycle")
        en_cours.add(tid)
        t = par_id[tid]
        meilleur: Tuple[float, List[str]] = (0.0, [])
        for d in t.get("dependencies") or []:
            if d in par_id:
                cand = plus_long(d)
                if cand[0] > meilleur[0]:
                    meilleur = cand
        en_cours.discard(tid)
        try:
            effort = float(t.get("effort_days") or 0)
        except (TypeError, ValueError):
            effort = 0.0
        memo[tid] = (meilleur[0] + effort, meilleur[1] + [tid])
        return memo[tid]

    try:
        return max((plus_long(tid) for tid in par_id), key=lambda x: x[0], default=(0, []))[1]
    except ValueError:
        logger.warning("[WBS] Cycle dans les dependances : chemin critique non calcule")
        return []


def fusionner(squelette: Dict[str, Any], lots: List[Tuple[str, List[Dict[str, Any]]]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fusionne le squelette et les taches des passes en un WBS au format habituel.

    Retourne (contenu, controle) ; controle liste les dependances inconnues et
    les taches rangees faute de phase valide.
    """
    phases = [dict(p, tasks=[]) for p in (squelette.get("phases") or []) if isinstance(p, dict)]
    if not phases:
        phases = [{"id": "PHASE-01", "name": "Implementation", "tasks": []}]
    index_phase = {p.get("id"): p for p in phases}
    sans_phase: List[str] = []
    for destinataire, taches in lots:
        for t in taches:
            t.setdefault("assigned_agent", destinataire)
            pid = t.pop("phase_id", None)
            cible = index_phase.get(pid)
            if cible is None:
                sans_phase.append(str(t.get("id")))
                cible = phases[-1]
            cible["tasks"].append(t)

    # Numerotation globale, dans l'ordre des phases.
    renum: Dict[str, str] = {}
    n = 0
    for p in phases:
        for t in p["tasks"]:
            n += 1
            nouveau = f"TASK-{n:03d}"
            if t.get("id"):
                renum.setdefault(str(t["id"]), nouveau)
            t["id"] = nouveau
    inconnues: List[str] = []
    toutes: List[Dict[str, Any]] = []
    for p in phases:
        for t in p["tasks"]:
            deps = []
            for d in t.get("dependencies") or []:
                d = str(d)
                if d in renum:
                    deps.append(renum[d])
                else:
                    inconnues.append(f"{t['id']} → {d}")
            t["dependencies"] = deps
            toutes.append(t)

    repartition: Dict[str, Dict[str, Any]] = {}
    total_effort = 0.0
    for t in toutes:
        a = t.get("assigned_agent") or "?"
        r = repartition.setdefault(a, {"task_count": 0, "effort_days": 0.0})
        r["task_count"] += 1
        try:
            e = float(t.get("effort_days") or 0)
        except (TypeError, ValueError):
            e = 0.0
        r["effort_days"] += e
        total_effort += e
    for r in repartition.values():
        r["effort_days"] = round(r["effort_days"], 1)
        r["percentage"] = f"{round(100 * r['effort_days'] / total_effort) if total_effort else 0}%"

    contenu = {
        "artifact_id": squelette.get("artifact_id") or "WBS-001",
        "title": squelette.get("title") or "Work Breakdown Structure",
        "phases": phases,
        "milestones": squelette.get("milestones") or [],
        "resource_allocation": repartition,
        "critical_path": _chemin_critique(toutes),
        "risks_and_mitigations": squelette.get("risks_and_mitigations") or [],
    }
    controle = {"taches": len(toutes), "dependances_inconnues": inconnues, "taches_sans_phase": sans_phase}
    return contenu, controle


async def generer_wbs_par_destinataire(
    run_agent: Callable[..., Awaitable[Dict[str, Any]]],
    input_data: Dict[str, Any],
    execution_id: int,
    project_id: int,
) -> Dict[str, Any]:
    """Produit le WBS en passes ; renvoie un resultat au format de _run_agent."""
    meta = {"tokens_used": 0, "input_tokens": 0, "cost_usd": 0.0, "passes": [], "passes_en_echec": []}

    def cumuler(res: Dict[str, Any], nom: str) -> None:
        m = (res.get("output") or {}).get("metadata") or {}
        meta["tokens_used"] += m.get("tokens_used") or 0
        meta["input_tokens"] += m.get("input_tokens") or 0
        meta["cost_usd"] += m.get("cost_usd") or 0.0
        meta["passes"].append({"passe": nom, "input_tokens": m.get("input_tokens"),
                               "tokens_used": m.get("tokens_used"), "duree_s": m.get("execution_time_seconds")})
        meta.setdefault("model", m.get("model"))
        meta.setdefault("provider", m.get("provider"))

    sq = await run_agent(agent_id="architect", mode="wbs_squelette", input_data=input_data,
                         execution_id=execution_id, project_id=project_id)
    if not sq.get("success"):
        sq = await run_agent(agent_id="architect", mode="wbs_squelette", input_data=input_data,
                             execution_id=execution_id, project_id=project_id)
    if not sq.get("success"):
        return {"success": False, "error": f"WBS squelette : {sq.get('error', 'echec')}"}
    cumuler(sq, "squelette")
    squelette = (sq.get("output") or {}).get("content") or {}
    phases_txt = "\n".join(
        f"{p.get('id')} | {p.get('name')}" for p in squelette.get("phases", []) if isinstance(p, dict))

    produites: List[Dict[str, Any]] = []
    lots: List[Tuple[str, List[Dict[str, Any]]]] = []
    for i, (dest, prefixe, perimetre, types) in enumerate(PASSES, start=1):
        donnees = dict(input_data, wbs_passe={
            "numero": i, "total": len(PASSES), "destinataire": dest, "prefixe": prefixe,
            "perimetre": perimetre, "types": types, "phases": phases_txt,
            "deja_produites": resume_taches(produites),
        })
        res = None
        for tentative in (1, 2):
            res = await run_agent(agent_id="architect", mode="wbs_lot", input_data=donnees,
                                  execution_id=execution_id, project_id=project_id)
            if res.get("success"):
                break
            logger.warning("[WBS] Passe %s (%s) en echec, tentative %s : %s",
                           i, dest, tentative, res.get("error"))
        if not res or not res.get("success"):
            meta["passes_en_echec"].append(f"{i}:{dest}")
            continue
        cumuler(res, f"{i}:{dest}")
        taches = _taches_de((res.get("output") or {}).get("content"))
        for t in taches:
            t.setdefault("assigned_agent", dest)
        produites.extend(taches)
        lots.append((dest, taches))
        logger.info("[WBS] Passe %s/%s (%s) : %s taches", i, len(PASSES), dest, len(taches))

    if not produites:
        return {"success": False, "error": f"WBS : aucune tache produite (passes en echec : {meta['passes_en_echec']})"}
    contenu, controle = fusionner(squelette, lots)
    meta.update(controle)
    if controle["dependances_inconnues"]:
        logger.warning("[WBS] %s dependance(s) vers une tache inexistante : %s",
                       len(controle["dependances_inconnues"]), controle["dependances_inconnues"][:10])
    if meta["passes_en_echec"]:
        logger.error("[WBS] Passes en echec (WBS incomplet) : %s", meta["passes_en_echec"])
    logger.info("[WBS] Fusion : %s taches, %s phases", controle["taches"], len(contenu["phases"]))
    sortie = dict(sq.get("output") or {})
    sortie.update({"mode": "wbs", "deliverable_type": "work_breakdown_structure",
                   "artifact_id": "WBS-001", "content": contenu,
                   "metadata": dict((sortie.get("metadata") or {}), **meta)})
    return {"success": True, "output": sortie}
