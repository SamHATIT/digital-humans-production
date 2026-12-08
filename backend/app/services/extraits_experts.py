"""Correctifs Vauclerc — lot B : un extrait par expert, sans jamais couper une liste au milieu.

Constat (exécution 198, `missing_inputs` déclarés par les experts ; reproduit hors ligne sur la
doublure 196, `docs/missions/preuves-correctifs-vauclerc/b_mesure_avant.txt`) :
- Lucas recevait les UC, la conception et le WBS coupés à 80 000 / 120 000 / 60 000 caractères
  (`borner`, coupe en fin de ligne d'un JSON indenté : la liste s'arrêtait au milieu), sans
  critères d'acceptation, sans écarts, sans effectifs ;
- Jordan recevait le modèle de données résumé aux noms des objets : ni champs, ni règles de
  validation ;
- Aisha ne recevait ni les volumes (synthèse d'Emma) ni les règles de reprise (analyse d'écarts) ;
- tous recevaient les 345-356 tâches du WBS, ce qui faisait l'essentiel de leur entrée.

Règle écrite ici (la qualité d'abord, la taille ensuite) :
1. chaque expert reçoit les parties de son sujet (:data:`SUJETS`) ;
2. le WBS est transmis EN ENTIER sous forme de résumé par phase (identifiants de toutes les
   tâches, effort, agents), avec jalons et effectifs ; les tâches de l'expert sont en détail ;
3. une liste n'est jamais coupée : si l'entrée dépasse la limite, elle est réduite par niveaux
   DÉCLARÉS (:func:`texte_expert`) — d'abord la conception en résumé structurel, puis les listes
   en une ligne par élément, sauf les champs que le sujet garde toujours (`champs_uc_resume`) ; si
   elle dépasse encore, elle part entière avec un avertissement (jamais de coupe muette).

Suite du 08/12 (B bis, mesuré sur l'exécution 198 réelle) :
- Marcus range aussi des règles de validation, des champs et des types d'enregistrement dans
  `automation_design` (198 : 18 règles, 0 sur les objets) : Aisha les reçoit en détail
  (:func:`elements_hors_objets`), Jordan les avait déjà par nom dans son inventaire ;
- à 95 UC, l'extrait détaillé de Lucas dépassait de peu sa limite et passait d'un coup au résumé
  qui supprimait les 362 critères d'acceptation : le niveau intermédiaire (conception résumée,
  critères entiers) suffit sur 198, et même au niveau le plus fort les critères restent.

Elena (`quality_assurance`) n'est pas concernée : son socle et ses lots (`elena_decoupe`) restent
inchangés à l'octet près (test `test_entrees_d_elena_inchangees`).
"""
from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from app.services import entree_bornee as eb

logger = logging.getLogger(__name__)

_COMPACT = {"ensure_ascii": False, "separators": (",", ":")}


def _json(o: Any) -> str:
    return json.dumps(o, **_COMPACT)


#: Règle écrite, par sujet.
#: - `agent` : nom de l'expert dans `assigned_agent` du WBS ;
#: - `types_taches` : types de tâches qui le concernent même assignées à un autre ;
#: - `archi_entieres` : sections de la conception transmises en entier ;
#: - `champs_uc` : champs des cas d'usage ;
#: - `champs_ecart` : champs des écarts.
SUJETS: Dict[str, Dict[str, Any]] = {
    "deployment_cicd": {
        "agent": "Jordan",
        "types_taches": ("deploy_prepare", "deploy_validate", "deploy_execute", "setup_environment",
                         "setup_repository"),
        "archi_entieres": ("integration_points", "technical_considerations", "queues"),
        "champs_uc": ("id", "title", "parent_br", "sf_objects", "sf_automation"),
        "champs_ecart": ("id", "category", "uc_refs", "gap_description"),
    },
    "data_migration": {
        "agent": "Aisha",
        "types_taches": ("data_migration", "data_load", "data_quality", "data_cleansing"),
        "archi_entieres": ("data_model", "integration_points"),
        "champs_uc": ("id", "title", "parent_br", "sf_objects", "sf_fields"),
        "champs_ecart": ("id", "category", "uc_refs", "gap_description"),
    },
    "training_adoption": {
        "agent": "Lucas",
        "types_taches": ("doc_training", "doc_user", "test_uat"),
        "archi_entieres": ("security_model", "ui_components", "reporting", "queues"),
        "champs_uc": ("id", "title", "actor", "parent_br", "acceptance_criteria"),
        "champs_ecart": ("id", "category", "uc_refs", "gap_description"),
        # Ce que Lucas réclamait (198) : les critères d'acceptation ne sont jamais résumés.
        "champs_uc_resume": ("id", "title", "actor", "acceptance_criteria"),
    },
}

#: Éléments du modèle de données que la conception peut ranger hors des objets (198 : dans
#: `automation_design`). Clés cherchées dans chaque section de la conception sauf `data_model`.
CLES_HORS_OBJETS = ("validation_rules", "custom_fields", "record_types")

CHAMPS_TACHE_DETAIL = ("id", "name", "task_type", "assigned_agent", "effort_days", "dependencies",
                       "uc_refs", "gap_refs", "deliverables", "validation_criteria")


# ── Compléments du contexte commun (orchestrateur) ─────────────────────────────

def complements_contexte(uc_digest: Any, analyse_ecarts: Any) -> Dict[str, Any]:
    """Ce que l'orchestrateur ajoute au contexte commun des experts (phase 4).

    - `data_volume_estimates` : volumes par objet et effectifs (synthèse d'Emma) ;
    - `migration_considerations`, `risk_areas` : règles de reprise et zones de risque (écarts).
    Les clés absentes des artefacts restent vides : aucune valeur devinée.
    """
    digest = uc_digest if isinstance(uc_digest, dict) else {}
    ecarts = analyse_ecarts if isinstance(analyse_ecarts, dict) else {}
    return {
        "data_volume_estimates": digest.get("data_volume_estimates") or {},
        "migration_considerations": ecarts.get("migration_considerations") or [],
        "risk_areas": ecarts.get("risk_areas") or [],
    }


# ── WBS : résumé complet par phase + tâches de l'expert ────────────────────────

def _taches(wbs: Any) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    phases = wbs.get("phases") if isinstance(wbs, dict) else None
    return [(p, t) for p in phases or [] if isinstance(p, dict)
            for t in p.get("tasks") or [] if isinstance(t, dict)]


def resume_wbs(wbs: Any, avec_chemin_critique: bool = False) -> Dict[str, Any]:
    """Le WBS entier, en résumé : chaque phase avec les identifiants de TOUTES ses tâches."""
    if not isinstance(wbs, dict):
        return {}
    phases = []
    for p in wbs.get("phases") or []:
        if not isinstance(p, dict):
            continue
        taches = [t for t in p.get("tasks") or [] if isinstance(t, dict)]
        agents: Dict[str, int] = {}
        for t in taches:
            a = str(t.get("assigned_agent") or "?")
            agents[a] = agents.get(a, 0) + 1
        effort = sum(float(t.get("effort_days") or 0) for t in taches)
        phases.append({"id": p.get("id"), "name": p.get("name"), "task_count": len(taches),
                       "effort_days": round(effort, 1), "agents": agents,
                       "task_ids": [t.get("id") for t in taches]})
    r: Dict[str, Any] = {"phases": phases}
    for cle in ("milestones", "resource_allocation"):
        if wbs.get(cle):
            r[cle] = wbs[cle]
    if avec_chemin_critique and wbs.get("critical_path"):
        r["critical_path"] = wbs["critical_path"]
    return r


def taches_de(wbs: Any, sujet: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Les tâches de l'expert (assignées à lui, ou d'un type qui le concerne), en détail."""
    r = []
    for p, t in _taches(wbs):
        if t.get("assigned_agent") == sujet["agent"] or t.get("task_type") in sujet["types_taches"]:
            d = {k: t[k] for k in CHAMPS_TACHE_DETAIL if k in t}
            d["phase"] = p.get("id")
            r.append(d)
    return r


# ── Inventaire des métadonnées (Jordan) ────────────────────────────────────────

def _nom(o: Any) -> Optional[str]:
    if isinstance(o, dict):
        for k in ("api_name", "rule_name", "name", "developer_name", "id"):
            v = o.get(k)
            if isinstance(v, str) and v:
                return v
    return o if isinstance(o, str) else None


def _champ(f: Any) -> Optional[str]:
    n = _nom(f)
    if n and isinstance(f, dict) and f.get("type"):
        return f"{n}:{f['type']}"
    return n


def inventaire_metadonnees(archi: Dict[str, Any]) -> Dict[str, Any]:
    """Tout ce qui se déploie, par type : objets (champs, types d'enregistrement, règles de
    validation), automatisations, composants, sécurité. Noms et types, sans la prose."""
    dm = archi.get("data_model") if isinstance(archi.get("data_model"), dict) else {}
    objets = []
    for liste in ("standard_objects", "custom_objects"):
        for o in dm.get(liste) or []:
            if not isinstance(o, dict):
                continue
            e: Dict[str, Any] = {"api_name": _nom(o), "kind": liste.split("_")[0]}
            champs = [c for cle in ("fields", "custom_fields", "new_fields") for c in (o.get(cle) or [])]
            if champs:
                e["fields"] = [x for x in map(_champ, champs) if x]
            for cle in ("record_types", "validation_rules"):
                if o.get(cle):
                    e[cle] = [x for x in map(_nom, o[cle]) if x]
            objets.append(e)
    r: Dict[str, Any] = {"objects": objets}
    for liste in ("platform_metadata_components", "global_value_sets"):
        if dm.get(liste):
            r[liste] = [{"api_name": _nom(c), "type": c.get("metadata_type") or c.get("type")}
                        if isinstance(c, dict) else c for c in dm[liste]]
    ad = archi.get("automation_design") if isinstance(archi.get("automation_design"), dict) else {}
    auto: Dict[str, Any] = {}
    for cle, v in ad.items():
        if isinstance(v, list):
            elements = []
            for x in v:
                n = _nom(x)
                if not n:
                    continue
                if isinstance(x, dict) and (x.get("object") or x.get("type")):
                    elements.append({"name": n, **{k: x[k] for k in ("type", "object") if x.get(k)}})
                else:
                    elements.append(n)
            if elements:
                auto[cle] = elements
    r["automation"] = auto
    for section in ("ui_components", "security_model"):
        if archi.get(section):
            r[section] = eb.resume_structurel(archi[section])
    return r


# ── Règles et champs rangés hors des objets (Aisha) ────────────────────────────

def elements_hors_objets(archi: Dict[str, Any]) -> Dict[str, List[Any]]:
    """Règles de validation, champs et types d'enregistrement rangés hors de `data_model`, en
    détail (formule, message, type…), par emplacement (`automation_design.validation_rules`)."""
    r: Dict[str, List[Any]] = {}
    for section, contenu in archi.items():
        if section == "data_model" or not isinstance(contenu, dict):
            continue
        for cle in CLES_HORS_OBJETS:
            if isinstance(contenu.get(cle), list) and contenu[cle]:
                r[f"{section}.{cle}"] = contenu[cle]
    return r


# ── Assemblage ─────────────────────────────────────────────────────────────────

def _garder(d: Any, champs: Sequence[str]) -> Any:
    return {k: d[k] for k in champs if k in d} if isinstance(d, dict) else d


def _ligne_uc(u: Dict[str, Any]) -> str:
    morceaux = [str(u.get(k)) for k in ("id", "title", "actor") if u.get(k)]
    ac = u.get("acceptance_criteria")
    if isinstance(ac, list) and ac:
        morceaux.append(f"{len(ac)} acceptance criteria")
    return " | ".join(morceaux)


def _ligne_ecart(g: Dict[str, Any]) -> str:
    return " | ".join(str(g.get(k)) for k in ("id", "category") if g.get(k))


#: Niveaux de réduction, du plus détaillé au plus résumé (voir :func:`texte_expert`).
NIVEAUX = (0, 1, 2)


def parties(contexte: Dict[str, Any], focus: str, resume: bool = False,
            niveau: Optional[int] = None) -> Tuple[Dict[str, Any], List[str]]:
    """Extrait de l'expert `focus`, et ses notes (ce qui est donné, sous quelle forme).

    `niveau` : 0 tout en détail ; 1 conception entière en résumé structurel, le reste en détail ;
    2 en plus, UC, écarts et tâches de l'expert en une ligne (sauf `champs_uc_resume` du sujet).
    `resume=True` équivaut au niveau 2 (compatibilité)."""
    if focus not in SUJETS:
        raise ValueError(f"Sujet d'expert inconnu : {focus!r} (attendus : {sorted(SUJETS)})")
    sujet = SUJETS[focus]
    if niveau is None:
        niveau = 2 if resume else 0
    if niveau not in NIVEAUX:
        raise ValueError(f"Niveau de réduction inconnu : {niveau!r} (attendus : {NIVEAUX})")
    resume = niveau >= 2
    archi = contexte.get("architecture") or {}
    if not isinstance(archi, dict):
        archi = {"raw": archi}
    notes: List[str] = []

    entieres = () if niveau >= 1 else sujet["archi_entieres"]
    architecture = {k: (v if k in entieres or k in ("artifact_id", "title") else eb.resume_structurel(v))
                    for k, v in archi.items()}
    notes.append(
        (f"architecture: sections {', '.join(entieres)} in full; " if entieres else
         "[INPUT REDUCED — architecture: every section as a structural summary (element names only) "
         "to fit the input limit] ")
        + "other sections as a structural summary (element names only).")

    extrait: Dict[str, Any] = {"project": contexte.get("project") or {}}
    if focus == "deployment_cicd":
        extrait["metadata_inventory"] = inventaire_metadonnees(archi)
        notes.append("metadata_inventory: every object with ALL its fields (api_name:type), record "
                     "types and validation rules; every flow, trigger, class, validation rule, "
                     "component and security element by name.")
    if focus == "data_migration":
        hors = elements_hors_objets(archi)
        if hors:
            extrait["model_elements_outside_objects"] = hors
            notes.append("model_elements_outside_objects: validation rules, fields and record types that "
                         "the design places outside data_model objects (" + ", ".join(
                             f"{k}: {len(v)}" for k, v in hors.items()) + "), in full.")
    extrait["architecture"] = architecture

    ucs = contexte.get("use_cases") or []
    if resume and sujet.get("champs_uc_resume"):
        champs = sujet["champs_uc_resume"]
        extrait["use_cases"] = [_garder(u, champs) for u in ucs]
        notes.append(f"[INPUT REDUCED — use_cases: all {len(ucs)} use cases, fields {', '.join(champs)} "
                     f"only (every acceptance criterion kept).]")
    elif resume:
        extrait["use_cases"] = [_ligne_uc(u) for u in ucs if isinstance(u, dict)]
        notes.append(f"[INPUT REDUCED — use_cases: all {len(ucs)} use cases, one summary line each.]")
    else:
        extrait["use_cases"] = [_garder(u, sujet["champs_uc"]) for u in ucs]
        notes.append(f"use_cases: all {len(ucs)} use cases, fields {', '.join(sujet['champs_uc'])}.")

    wbs = contexte.get("wbs") or {}
    resume_w = resume_wbs(wbs, avec_chemin_critique=(focus == "deployment_cicd"))
    n_taches = sum(p["task_count"] for p in resume_w.get("phases", []))
    extrait["wbs"] = resume_w
    mes_taches = taches_de(wbs, sujet)
    if resume:
        extrait["your_wbs_tasks"] = [f"{t.get('id')} | {t.get('phase')} | {t.get('name')}" for t in mes_taches]
    else:
        extrait["your_wbs_tasks"] = mes_taches
    notes.append(f"wbs: all {len(resume_w.get('phases', []))} phases and all {n_taches} task ids by phase "
                 f"(effort, agents), milestones and resource_allocation; your_wbs_tasks: the "
                 f"{len(mes_taches)} tasks assigned to {sujet['agent']} or of your task types"
                 + (", one line each" if resume else ", in detail") + ".")

    gaps = contexte.get("gaps") or []
    if resume:
        extrait["gaps"] = [_ligne_ecart(g) for g in gaps if isinstance(g, dict)]
        notes.append(f"[INPUT REDUCED — gaps: all {len(gaps)} gaps, id and category only.]")
    else:
        extrait["gaps"] = [_garder(g, sujet["champs_ecart"]) for g in gaps]
        notes.append(f"gaps: all {len(gaps)} gaps, fields {', '.join(sujet['champs_ecart'])}.")

    if focus in ("data_migration", "training_adoption"):
        extrait["data_volume_estimates"] = contexte.get("data_volume_estimates") or {}
        notes.append("data_volume_estimates: volumes per object and team sizes, from the use-case digest.")
    if focus == "data_migration":
        extrait["migration_considerations"] = contexte.get("migration_considerations") or []
        extrait["risk_areas"] = contexte.get("risk_areas") or []
        notes.append("migration_considerations and risk_areas: from the gap analysis, in full.")
    notes.append(eb.NOTE_DEMANDE)
    return extrait, notes


def texte_expert(contexte: Dict[str, Any], focus: str, limite: int = eb.LIMITE_EXPERT,
                 rendu: Optional[Callable[[Dict[str, Any], List[str]], str]] = None) -> str:
    """Texte d'entrée de l'expert : le premier niveau de :data:`NIVEAUX` qui tient dans `limite`
    (chaque réduction est déclarée dans les notes) ; si aucun ne tient, le plus résumé, entier,
    avec avertissement. Jamais de coupe."""
    rendu = rendu or (lambda p, n: _json({"_input_notes": n, **p}))
    tailles = []
    for niveau in NIVEAUX:
        texte = rendu(*parties(contexte, focus, niveau=niveau))
        tailles.append(len(texte))
        if len(texte) <= limite:
            break
    if niveau:
        logger.warning("[Vauclerc B] Entrée de %s réduite au niveau %d : %s caractères (limite %d)",
                       focus, niveau, " → ".join(map(str, tailles)), limite)
    if len(texte) > limite:
        logger.warning("[Vauclerc B] Entrée résumée de %s au-dessus de la limite (%d > %d) : transmise "
                       "entière, aucune liste coupée", focus, len(texte), limite)
    return texte
