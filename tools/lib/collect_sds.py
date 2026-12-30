"""Collectors pour le rendu SDS depuis la DB.

Itération 1 — strict minimum :
- Project / Execution metadata
- Coverage score (depuis research_analyst_coverage_report)
- Liste TOC statique (12 sections, ordre fixe)

Itérations suivantes ajouteront les collectors par section.
"""
from __future__ import annotations

import json
import re
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psycopg2
import psycopg2.extras
from pydantic import BaseModel, ConfigDict, field_validator


# ─── JORDAN-PROMPT-001 : forme canonique de devops.monitoring ──────────────
def _join_scalar(value: Any) -> str:
    """Aplati une valeur simple en chaîne lisible (listes → 'a, b')."""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value if v not in (None, ""))
    return str(value)


def _flatten_to_str_list(value: Any) -> list[str]:
    """Normalise dict / list / scalaire vers une liste de chaînes lisibles.

    Jordan (devops) émet `monitoring.alerting` tantôt en dict, tantôt en liste
    (de dicts ou de scalaires) selon l'exécution. On aplatit tout vers la même
    forme (`list[str]`) pour que le template SDS reste symétrique et déterministe.
    """
    if value in (None, ""):
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [f"{k.replace('_', ' ')}: {_join_scalar(v)}" for k, v in value.items()]
    if isinstance(value, (list, tuple)):
        out: list[str] = []
        for item in value:
            if isinstance(item, dict):
                out.append("; ".join(
                    f"{k.replace('_', ' ')}: {_join_scalar(v)}" for k, v in item.items()
                ))
            elif item in (None, ""):
                continue
            else:
                out.append(_join_scalar(item))
        return out
    return [str(value)]


class MonitoringSpec(BaseModel):
    """Contrainte Pydantic sur la sortie `monitoring` de Jordan (JORDAN-PROMPT-001).

    Remplace le template défensif (double branche dict/list dans
    `cicd_deployment.html.j2`) : la normalisation se fait ici, en amont du rendu,
    pour garantir une forme canonique quelle que soit l'exécution source.
    Les clés inconnues sont conservées (`extra='allow'`).
    """
    model_config = ConfigDict(extra="allow")

    post_deployment_checks: list[str] = []
    ongoing_monitoring: list[str] = []
    alerting: list[str] = []

    @field_validator("post_deployment_checks", "ongoing_monitoring", "alerting", mode="before")
    @classmethod
    def _coerce_str_list(cls, v: Any) -> list[str]:
        return _flatten_to_str_list(v)


def normalize_monitoring(raw: Any) -> dict[str, Any]:
    """Applique MonitoringSpec à la sortie brute de Jordan, robuste aux non-dicts."""
    if not isinstance(raw, dict):
        raw = {}
    return MonitoringSpec(**raw).model_dump()


# ─── Connexion DB ──────────────────────────────────────────────────────────
def _module_pur(nom: str):
    """Module pur du backend (bibliothèque standard seulement), chargé par son fichier."""
    import importlib.util
    chemin = Path(__file__).resolve().parents[2] / "backend" / "app" / "services" / f"{nom}.py"
    spec = importlib.util.spec_from_file_location(f"dh_{nom}", chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _regle_version_en_vigueur():
    """F1.3 (05/12/2026) : la règle « version en vigueur » est celle du backend
    (`backend/app/services/version_en_vigueur.py`), une seule pour tous les consommateurs.
    Chargée par son fichier : le module est pur (re, typing) et l'outil CLI ne doit pas
    importer tout `app` (réglages, base)."""
    import importlib.util
    chemin = Path(__file__).resolve().parents[2] / "backend" / "app" / "services" / "version_en_vigueur.py"
    spec = importlib.util.spec_from_file_location("dh_version_en_vigueur", chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VERSION_EN_VIGUEUR = _regle_version_en_vigueur()


def _load_en_vigueur(execution_id: int, prefixe: str, choisir) -> Any:
    """Contenu brut (colonne `content`) du livrable en vigueur, ou None."""
    with _db_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, deliverable_type FROM agent_deliverables "
            "WHERE execution_id = %s AND deliverable_type LIKE %s",
            (execution_id, prefixe),
        )
        ident = choisir(cur.fetchall())
        if ident is None:
            return None
        cur.execute("SELECT content FROM agent_deliverables WHERE id = %s", (ident,))
        row = cur.fetchone()
        return row[0] if row else None


def _db_conn():
    """Retourne une connexion PostgreSQL.
    
    Lit les paramètres depuis backend/.env, ou utilise les défauts de prod.
    """
    # 15/09/2026 : plus de mot de passe en dur. Source unique = DATABASE_URL (env du process,
    # sinon backend/.env). Le mot de passe en dur datait d'avant la rotation SEC-01 du 06/09
    # et cassait l'assemblage du SDS en phase 5 pour toutes les executions.
    import os
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        env_path = Path(__file__).resolve().parents[2] / "backend" / ".env"
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("DATABASE_URL="):
                dsn = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    if not dsn:
        raise RuntimeError("DATABASE_URL introuvable (env ou backend/.env) — refus d'utiliser un secret par defaut")
    return psycopg2.connect(dsn)


# ─── 1. Project & Execution metadata ───────────────────────────────────────
def collect_execution_metadata(execution_id: int) -> dict[str, Any]:
    """Récupère les metadata Project + Execution.
    
    Retour:
        {
          "execution": {"id", "status", "started_at", "completed_at", "cost_usd"},
          "project":   {"id", "name", "description", "business_requirements"},
        }
    """
    with _db_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute("""
            SELECT e.id AS exec_id, e.status::text, e.started_at, e.completed_at,
                   e.total_cost AS cost_usd,
                   p.id AS project_id, p.name, p.description, p.business_requirements, p.requirements_text,
                   p.language,
                   p.salesforce_product, p.project_type
            FROM executions e
            JOIN projects p ON p.id = e.project_id
            WHERE e.id = %s
        """, (execution_id,))
        row = cur.fetchone()
        if not row:
            raise ValueError(f"Execution #{execution_id} introuvable")
    
    return {
        "execution": {
            "id": row["exec_id"],
            "status": row["status"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
            "cost_usd": float(row["cost_usd"] or 0),
        },
        "project": {
            "id": row["project_id"],
            "name": row["name"],
            "description": row["description"] or "",
            "business_requirements": row["business_requirements"] or "",
            "requirements_text": row["requirements_text"] or "",
            # Mission F5 — GL-12 : français par défaut, comme `projects.language`.
            "language": (row["language"] or "fr").lower(),
            # Correctifs Vauclerc, lot D : la fiche en vigueur (colonnes), pas le brief figé.
            "salesforce_product": row["salesforce_product"] or "",
            "project_type": (row["project_type"] or "").strip().lower(),
        },
    }


# ─── 2. Coverage score ─────────────────────────────────────────────────────
def collect_coverage(execution_id: int) -> dict[str, Any]:
    """Extrait le score de coverage Emma.
    
    Retour:
        {"score": 95.2, "verdict": "PASS", "by_category": {...}, "critical_gaps": [...]}
    """
    # F1.3 : le rapport en vigueur (le dernier), plus « une ligne au hasard » (LIMIT 1 sans
    # ordre) — l'exécution 196 en a deux, avant et après révision.
    raw = _load_en_vigueur(execution_id, VERSION_EN_VIGUEUR.PREFIXE_COUVERTURE,
                           VERSION_EN_VIGUEUR.choisir_couverture_en_vigueur)
    if raw is None:
        return {"score": 0, "verdict": "MISSING", "by_category": {}, "critical_gaps": []}

    parsed = json.loads(raw) if isinstance(raw, str) else raw
    # Le content est typiquement {"content": {...payload...}}
    content = parsed.get("content", parsed) if isinstance(parsed, dict) else {}
    
    return {
        "score": content.get("overall_coverage_score", 0),
        "verdict": content.get("verdict", "UNKNOWN"),
        "scoring_method": content.get("scoring_method", ""),
        "by_category": content.get("by_category", {}),
        "critical_gaps": content.get("critical_gaps", []),
    }


# ─── 3. TOC statique (les 12 sections, ordre fixe) ─────────────────────────
TOC_ENTRIES: list[dict[str, str]] = [
    {"num": 1,  "roman": "i",    "title": "Project Overview",        "author": "User brief",       "artifact_id": "initial_brief"},
    {"num": 2,  "roman": "ii",   "title": "Business Requirements",   "author": "Sophie — PM",      "artifact_id": "pm_br_extraction"},
    {"num": 3,  "roman": "iii",  "title": "Use Cases",               "author": "Olivia — BA",      "artifact_id": "ba_use_cases"},
    {"num": 4,  "roman": "iv",   "title": "Use Case Digest",         "author": "Emma — Research",  "artifact_id": "research_uc_digest"},
    {"num": 5,  "roman": "v",    "title": "As-Is Analysis",          "author": "Marcus — Architect", "artifact_id": "architect_as_is"},
    {"num": 6,  "roman": "vi",   "title": "Solution Design",         "author": "Marcus — Architect", "artifact_id": "architect_design"},
    {"num": 7,  "roman": "vii",  "title": "Gap Analysis",            "author": "Marcus — Architect", "artifact_id": "architect_gap"},
    {"num": 8,  "roman": "viii", "title": "Coverage Report",         "author": "Emma — Research",  "artifact_id": "research_coverage"},
    {"num": 9,  "roman": "ix",   "title": "Data Migration Strategy", "author": "Aisha — Data",     "artifact_id": "data_specifications"},
    {"num": 10, "roman": "x",    "title": "Training & Change Mgmt",  "author": "Lucas — Trainer",  "artifact_id": "trainer_specifications"},
    {"num": 11, "roman": "xi",   "title": "Test Strategy & QA",      "author": "Elena — QA",       "artifact_id": "qa_specifications"},
    {"num": 12, "roman": "xii",  "title": "CI/CD & Deployment",      "author": "Jordan — DevOps",  "artifact_id": "devops_specifications"},
    # F1.3 (05/12/2026) : le WBS faisait défaut au SDS (essai du 05/12, constat 20).
    {"num": 13, "roman": "xiii", "title": "Work Breakdown Structure", "author": "Marcus — Architect", "artifact_id": "architect_wbs"},
]


def collect_toc(execution_id: int, br_count: int = 0, uc_count: int = 0,
                coverage_score: float = 0) -> list[dict[str, str]]:
    """Retourne le TOC enrichi avec les counts dynamiques (BRs / UCs / coverage).
    
    Le HTML de référence affiche par exemple "Use Cases — 58 UCs" et
    "Coverage Report — 95.2%". On reproduit ce pattern à partir de la DB.
    """
    enriched = []
    for entry in TOC_ENTRIES:
        e = dict(entry)
        # Suffixes dynamiques pour reproduire l'original :
        # - "Use Cases — N UCs"
        # - "Coverage Report — XX.X%"
        # (l'original n'a pas de count pour BRs, on s'aligne)
        if e["num"] == 3 and uc_count:
            e["title"] = f"Use Cases — {uc_count} UCs"
        elif e["num"] == 8 and coverage_score:
            e["title"] = f"Coverage Report — {coverage_score}%"
        enriched.append(e)
    return enriched


def _count_business_requirements(execution_id: int) -> int:
    """Compte les BRs en DB. Retourne 0 si la table n'existe pas ou est vide."""
    try:
        with _db_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM business_requirements WHERE execution_id = %s",
                (execution_id,),
            )
            return cur.fetchone()[0] or 0
    except psycopg2.errors.UndefinedTable:
        return 0
    except Exception:
        return 0


def _count_use_cases(execution_id: int) -> int:
    """Compte les UCs en DB (deliverable_items agent_id=ba item_type=use_case)."""
    with _db_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT COUNT(*) FROM deliverable_items
            WHERE execution_id = %s AND agent_id = 'ba' AND item_type = 'use_case'
        """, (execution_id,))
        return cur.fetchone()[0] or 0


# ─── 4. Liste agents impliqués + nb deliverables ───────────────────────────
def collect_agents_meta(execution_id: int) -> dict[str, Any]:
    """Liste les agents qui ont produit des deliverables pour cette exec."""
    with _db_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT COUNT(DISTINCT id) AS deliverable_count,
                   COUNT(DISTINCT agent_id) AS agent_count
            FROM agent_deliverables
            WHERE execution_id = %s
        """, (execution_id,))
        deliv_count, _ = cur.fetchone()
    
    # Ordre canonique des agents impliqués dans le SDS (Sophie → Jordan)
    SDS_AGENTS = ["Sophie", "Olivia", "Emma", "Marcus", "Aisha", "Lucas", "Elena", "Jordan"]
    return {
        "involved": SDS_AGENTS,
        "deliverable_count": deliv_count,
    }



# ─── 6. Solution Design (section 6 du SDS) ─────────────────────────────────
_NOTE_INTERNE = re.compile(r"\s*\((?:section\s+)?(?:déjà générée?s?|already generated)(?:\s+section)?\)|"
                           r"\s*,\s*(?:section\s+)?(?:déjà générée?s?|already generated)(?:\s+section)?(?=\s*[),;]|$)", re.I)


def _sans_note_interne(o):
    """« section déjà générée » : consigne donnée à Marcus quand sa conception part en deux appels, recopiée par lui (207)."""
    if isinstance(o, dict):
        return {k: _sans_note_interne(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_sans_note_interne(v) for v in o]
    return _NOTE_INTERNE.sub("", o) if isinstance(o, str) else o


def collect_solution_design(execution_id: int) -> dict[str, Any]:
    """Récupère le deliverable architect_solution_design et le retourne brut.
    
    Le content JSON contient (clés L1) : data_model, security_model, queues,
    reporting, automation_design, integration_points, ui_components,
    uc_traceability, technical_considerations, risks.
    
    Itération 2A.1 — utilise seulement queues, technical_considerations, risks.
    Les autres clés sont retournées telles quelles, le partial les ignore et
    affiche le bloc HTML en dur copié de la référence pour l'instant.
    """
    # F1.3 (05/12/2026) : la conception EN VIGUEUR (la révisée si elle existe). Avant :
    # `= 'architect_solution_design'` exactement — le SDS de l'exécution 196 reprenait la
    # conception d'avant révision (9 objets, 23 relations au lieu de 11 et 26).
    raw = _load_en_vigueur(execution_id, VERSION_EN_VIGUEUR.PREFIXE_CONCEPTION,
                           VERSION_EN_VIGUEUR.choisir_conception_en_vigueur)
    if raw is None:
        return {
            "data_model": {}, "security_model": {}, "queues": [],
            "reporting": {}, "automation_design": {}, "integration_points": [],
            "ui_components": {}, "uc_traceability": {},
            "technical_considerations": [], "risks": [],
        }

    parsed = json.loads(raw) if isinstance(raw, str) else raw
    content = parsed.get("content", parsed) if isinstance(parsed, dict) else {}
    
    return {
        "data_model": content.get("data_model", {}),
        "security_model": content.get("security_model", {}),
        "queues": content.get("queues", []),
        "reporting": content.get("reporting", {}),
        "automation_design": content.get("automation_design", {}),
        "integration_points": content.get("integration_points", []),
        "ui_components": content.get("ui_components", {}),
        "uc_traceability": _sans_note_interne(content.get("uc_traceability", {})),
        "technical_considerations": content.get("technical_considerations", []),
        "risks": content.get("risks", []),
    }




# ─── Loader générique deliverable ──────────────────────────────────────────
def _load_deliverable(execution_id: int, deliverable_type: str) -> dict[str, Any]:
    """Charge un deliverable et retourne son content parsé.
    
    Convention : les deliverables sont stockés en {"content": {...}} ou directement le payload.
    On gère les deux cas.
    """
    with _db_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute("""
            SELECT content
            FROM agent_deliverables
            WHERE execution_id = %s AND deliverable_type = %s
            ORDER BY id DESC LIMIT 1
        """, (execution_id, deliverable_type))
        row = cur.fetchone()
        if not row:
            return {}
    raw = row["content"]
    parsed = json.loads(raw) if isinstance(raw, str) else raw
    if isinstance(parsed, dict):
        return parsed.get("content", parsed) or {}
    return {}


# ─── 1. Project Overview (sec-1) ───────────────────────────────────────────
_NUMERO = re.compile(r"^\d{1,2}[.)]\s+")


def _charger_brief_projet():
    """`app/services/brief_projet.py`, chargé par son chemin : la règle du brief a une seule
    source (mission plateforme Fontanel, §2) sans importer le paquet `app` (lourd) dans l'outil."""
    import importlib.util
    import sys
    nom = "dh_brief_projet"
    if nom in sys.modules:
        return sys.modules[nom]
    chemin = Path(__file__).resolve().parents[2] / "backend" / "app" / "services" / "brief_projet.py"
    spec = importlib.util.spec_from_file_location(nom, chemin)
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return module


def brief_de_la_fiche(projet: dict) -> str:
    """Le brief complet d'un projet de `collect_execution_metadata` (source nommée `brief_projet`)."""
    return _charger_brief_projet().resoudre_brief(
        projet.get("business_requirements"), projet.get("requirements_text"), projet.get("description"),
        project_id=projet.get("id"),
    ).texte


_SOUS_BESOINS = ("besoins", "needs", "besoins métier", "business needs")
_TITRE_OBJECTIFS = re.compile(r"^#+\s*(?:objectifs métier|business goals|business objectives)\s*$", re.I)


def _objectifs_sans_puce(texte: str) -> str:
    """207 (30/12/2026) : huit objectifs écrits un par ligne, sans puce ni numéro, manquaient à la section 1.2. Ils reçoivent
    une puce, seulement si la section n'en porte aucune ; une phrase d'introduction (finie par « : ») n'est pas un besoin."""
    lignes = texte.splitlines()
    for i, l in enumerate(lignes):
        if not _TITRE_OBJECTIFS.match(l.strip()):
            continue
        fin = next((j for j in range(i + 1, len(lignes)) if lignes[j].strip().startswith("#")), len(lignes))
        corps = [j for j in range(i + 1, fin) if lignes[j].strip()]
        if any(lignes[j].strip().startswith(("-", "*", "•")) or _NUMERO.match(lignes[j].strip()) or lignes[j][:1] in (" ", "\t")
               or lignes[j].strip().rstrip(" :").lower() in _SOUS_BESOINS for j in corps):
            continue
        for j in corps:
            if not lignes[j].rstrip().endswith(":"):
                lignes[j] = "- " + lignes[j].strip()
    return "\n".join(lignes)


def _parse_initial_needs(business_requirements_text: str) -> list[str]:
    """Parse le brief utilisateur (texte libre avec bullets) en liste de needs.
    
    Format typique : "Besoins :\n- need 1\n- need 2\n..."
    """
    if not business_requirements_text:
        return []
    needs = []
    # Correctifs Arvelle (14/12/2026), point 6 : l'assistant écrit les besoins SANS puce sous une
    # ligne « Besoins : » (199 : 8 besoins perdus, 1.2 réduite aux 3 puces de contexte). Toute
    # ligne non vide sous « Besoins : », jusqu'au titre suivant, est un besoin.
    # Mission plateforme Fontanel (16/12/2026, §2) : l'assistant de création compose le brief avec
    # « ## Objectifs métier » (liste numérotée « 1. … ») et « ## Contraintes / hors-périmètre »
    # (`wizardPayload.buildProjectPayload`) ; la 200 n'en montrait rien (1.2 : secteur, produit,
    # édition). Une ligne numérotée (« 1. », « 2) ») est un besoin. Les contraintes et les lignes
    # libres sous « ## Objectifs métier » restent hors de la liste (décision Arvelle, point 6 :
    # tests/test_arvelle_6_brief_section_1_2.py, contrôle négatif).
    # S15 (23/12/2026) : un objectif sur plusieurs lignes, la suite en retrait sous sa puce. Seule la
    # première ligne était gardée (204 : 7 objectifs sur 9 coupés en pleine phrase). Une ligne en retrait
    # qui suit un besoin le prolonge ; une ligne libre sans retrait reste hors de la liste.
    sous_besoins, suite_possible = False, False
    for brute in _objectifs_sans_puce(business_requirements_text).splitlines():
        line = brute.strip()
        en_retrait, prolonge = brute[:1] in (" ", "\t"), suite_possible
        suite_possible = False
        if line.startswith("#"):
            sous_besoins = False
            continue
        if line.rstrip(" :").lower() in _SOUS_BESOINS:
            sous_besoins = True
            continue
        if not line:
            continue
        if line.startswith(("- ", "* ", "• ")):
            item = line[2:].strip()
        elif line.startswith("-"):
            item = line[1:].strip()
        elif _NUMERO.match(line):
            item = _NUMERO.sub("", line, count=1).strip()
        elif en_retrait and prolonge:
            needs[-1] = f"{needs[-1]} {line}"
            suite_possible = True
            continue
        elif sous_besoins:
            item = line
        else:
            continue
        needs.append(item)
        suite_possible = True
    return needs


_DROITS_OBJET = ("create", "read", "edit", "delete", "view_all", "modify_all")


def matrice_des_droits(ensembles) -> dict:
    """S15 (23/12/2026) — droits par objet et par champ, lus dans la conception de Marcus.

    Ils y étaient (204 : 7 ensembles, 105 droits de champ) et le document n'en montrait que la phrase de
    description. Rien n'est déduit : un droit absent de la conception n'est pas affiché."""
    ensembles = [e for e in ensembles or [] if isinstance(e, dict)]
    noms = [str(e.get("api_name") or e.get("name") or "") for e in ensembles]
    objets, champs = {}, []
    for i, e in enumerate(ensembles):
        for d in e.get("object_permissions") or []:
            if isinstance(d, dict) and d.get("object"):
                accordes = [x for x in _DROITS_OBJET if d.get(x) is True]
                objets.setdefault(str(d["object"]), [[] for _ in noms])[i] = accordes
        par_objet = {}
        for d in e.get("field_permissions") or []:
            if not isinstance(d, dict) or not d.get("field"):
                continue
            objet, _, champ = str(d["field"]).rpartition(".")
            acces = "modifiables" if d.get("editable") is True else "lecture" if d.get("readable") is True else None
            if acces:
                par_objet.setdefault(objet or str(d.get("object") or ""), {"modifiables": [], "lecture": []})[acces].append(champ)
        champs += [{"ensemble": noms[i], "objet": o, **v} for o, v in par_objet.items()]
    return {"ensembles": noms, "objets": [{"objet": o, "droits": d} for o, d in objets.items()], "champs": champs}


_PREFIXE_PRODUIT = "produit salesforce :"
_PREFIXE_EDITION = "édition salesforce :"


def besoins_selon_fiche(needs: list[str], produit: str) -> list[str]:
    """Correctifs Vauclerc, lot D — la ligne « Produit Salesforce : … » du brief est écrite À LA
    CRÉATION (assistant) et n'est jamais remise à jour ; une demande de changement modifie la
    colonne `projects.salesforce_product`. La colonne fait foi : la ligne du brief est remplacée
    par sa valeur (ou retirée si la colonne est vide — rien n'est deviné)."""
    sortie = []
    for n in needs:
        if n.strip().lower().startswith(_PREFIXE_PRODUIT):
            if produit:
                sortie.append(f"Produit Salesforce : {produit}")
            continue
        sortie.append(n)
    return sortie


def edition_cible(needs: list[str]) -> str:
    """Édition déclarée dans le brief (« Édition Salesforce : X »), ou chaîne vide."""
    for n in needs:
        if n.strip().lower().startswith(_PREFIXE_EDITION):
            return n.split(":", 1)[1].strip()
    return ""


# ─── 2. Business Requirements (sec-2) ──────────────────────────────────────
def collect_business_requirements(execution_id: int) -> dict[str, Any]:
    """Récupère le deliverable pm_br_extraction (Sophie).
    
    Retour:
        {
          "project_summary": str,
          "business_requirements": [{id, title, description, category, priority, stakeholder, metadata{...}}],
          "constraints": [...],
          "assumptions": [...],
        }
    """
    content = _load_deliverable(execution_id, "pm_br_extraction")

    # FIX-SDS-BR-RECOVERY : si le deliverable a echoue au parsing (extract_br
    # tronque -> content = {"raw": "<json tronque>", "parse_error": ...}), la cle
    # business_requirements est absente et la section II du SDS s'affiche vide
    # alors que les BRs existent (table + UCs en aval). On recupere alors depuis
    # le raw avec le parser tolerant (meme logique que FIX-PARSE-001).
    brs = content.get("business_requirements", [])
    if not brs and isinstance(content.get("raw"), str) and content["raw"].strip():
        recovered, _err = _close_truncated_json(_sanitize_invalid_escapes(content["raw"]))
        if isinstance(recovered, dict) and recovered.get("business_requirements"):
            return {
                "project_summary": recovered.get("project_summary", content.get("project_summary", "")),
                "business_requirements": recovered.get("business_requirements", []),
                "constraints": recovered.get("constraints", content.get("constraints", [])),
                "assumptions": recovered.get("assumptions", content.get("assumptions", [])),
            }

    return {
        "project_summary": content.get("project_summary", ""),
        "business_requirements": brs,
        "constraints": content.get("constraints", []),
        "assumptions": content.get("assumptions", []),
    }


# ─── 3. Use Cases (sec-3) ──────────────────────────────────────────────────
def collect_use_cases(execution_id: int) -> dict[str, Any]:
    """Récupère les Use Cases d'Olivia depuis deliverable_items.
    
    Les UCs sont stockés un-par-row dans deliverable_items (agent_id='ba',
    item_type='use_case'), avec content JSON par UC.
    
    Retour:
        {"use_cases": [{id, title, br_refs, ...}], "by_br": {br_id: [uc, ...]}}
    """
    use_cases = []
    with _db_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute("""
            SELECT content_parsed, content_raw, item_id, parent_ref
            FROM deliverable_items
            WHERE execution_id = %s AND agent_id = 'ba' AND item_type = 'use_case'
            ORDER BY id
        """, (execution_id,))
        for row in cur.fetchall():
            parsed = row["content_parsed"]
            if parsed is None and row["content_raw"]:
                try:
                    parsed = json.loads(row["content_raw"])
                except json.JSONDecodeError:
                    continue
            if isinstance(parsed, dict):
                # Le content peut être nested sous "content"
                uc = parsed.get("content", parsed)
                if isinstance(uc, dict):
                    # S'assurer que l'item_id de la table est présent comme id
                    uc.setdefault("id", row["item_id"])
                    # Correctifs Arvelle (14/12/2026), point 7 : sans parent_br (199 : UC-031-xx,
                    # lot d'une seule exigence), parent_ref s'il est cohérent avec l'identifiant.
                    if not (uc.get("br_refs") or uc.get("parent_br") or uc.get("br_id")):
                        m = re.match(r"^UC-(\d+)-", str(uc.get("id") or ""))
                        if m and row["parent_ref"] == f"BR-{m.group(1)}":
                            uc["parent_br"] = row["parent_ref"]
                    use_cases.append(uc)
    
    # Index par BR pour le rendu "Use Case Index by Business Requirement".
    # Olivia produit la cle 'parent_br' (string). On supporte aussi 'br_refs' (liste)
    # et 'br_id' (string) en fallback defensif si le format evolue.
    by_br: dict[str, list] = {}
    for uc in use_cases:
        br_refs = uc.get("br_refs") or []
        if not br_refs:
            single = uc.get("parent_br") or uc.get("br_id")
            if single:
                br_refs = [single]
        for br_id in br_refs:
            by_br.setdefault(br_id, []).append(uc)
    
    return {"use_cases": use_cases, "by_br": by_br}


# ─── 4. Use Case Digest (sec-4) ────────────────────────────────────────────
def collect_uc_digest(execution_id: int) -> dict[str, Any]:
    """Recupere research_analyst_uc_digest (Emma).
    
    Le payload Emma contient :
    - by_requirement : dict {BR-id: {title, uc_count, sf_objects, sf_fields,
                                      automations, ui_components, key_acceptance_criteria}}
    - cross_cutting_concerns : dict {shared_objects[], integration_points[], security_requirements[]}
    - recommendations : list[str]
    - data_volume_estimates : dict {ObjectName: "X-Y records (notes)"}
    
    On expose 'synthesis_by_br' comme une LISTE ordonnee par BR-id (BR-001, BR-002, ...)
    chaque item etant {br_id, title, uc_count, sf_objects, sf_fields, automations,
    ui_components, key_acceptance_criteria}. Jinja2 itere proprement sans dependre
    de l'ordre JSONB PostgreSQL.
    """
    content = _load_deliverable(execution_id, "research_analyst_uc_digest")
    
    # by_requirement : dict -> liste ordonnee
    by_req_dict = content.get("by_requirement", {}) or {}
    def _br_sort_key(br_id: str):
        # 'BR-001' -> (0, 1) ; clefs non standard -> (1, br_id)
        m = re.match(r"BR-(\d+)", br_id)
        return (0, int(m.group(1))) if m else (1, br_id)
    synthesis_list = []
    for br_id in sorted(by_req_dict.keys(), key=_br_sort_key):
        item = {"br_id": br_id, **by_req_dict[br_id]}
        synthesis_list.append(item)
    
    return {
        "synthesis_by_br": synthesis_list,
        "cross_cutting_concerns": content.get("cross_cutting_concerns", {}),
        "recommendations": content.get("recommendations", []),
        "data_volume_estimates": content.get("data_volume_estimates", {}),
        "total_use_cases_analyzed": content.get("total_use_cases_analyzed", 0),
    }


# ─── 5. As-Is Analysis (sec-5) ─────────────────────────────────────────────
def collect_as_is(execution_id: int) -> dict[str, Any]:
    """Recupere architect_as_is (Marcus).
    
    Retour:
        {
          "organization": {edition, api_version, release, custom_objects, ...,
                           permission_sets_standard[], profiles_standard[]},
          "standard_objects": [{name, label, standard_fields_count,
                                custom_fields_count, record_types_custom, description}]
        }
    """
    content = _load_deliverable(execution_id, "architect_as_is")
    return {
        "organization": content.get("organization", {}),
        "standard_objects": content.get("standard_objects", []),
        "inventaire": content.get("inventaire") or {},  # 29/12 : ce que le client a construit, lu dans l'org
        "recommendations": [r for r in content.get("recommendations") or [] if isinstance(r, str)],
    }


# ─── 7. Gap Analysis (sec-7) ───────────────────────────────────────────────
def collect_gap_analysis(execution_id: int) -> dict[str, Any]:
    """Recupere architect_gap_analysis (Marcus).
    
    Retour:
        {
          "summary": {total_gaps, by_category{}, by_complexity{}, by_agent{},
                      total_effort_days},
          "gaps": [{id, category, complexity, effort_days, gap_description,
                    current_state, target_state, assigned_agent, uc_refs[],
                    dependencies[]}],
          "migration_considerations": [str, ...],  # 7 strings
          "risk_areas": [str, ...],                # 8 strings
        }
    """
    content = _load_deliverable(execution_id, "architect_gap_analysis")
    return {
        "summary": content.get("summary", {}),
        "gaps": content.get("gaps", []),
        "migration_considerations": content.get("migration_considerations", []),
        "risk_areas": content.get("risk_areas", []),
    }



# ─── FIX-PARSE-001 : recuperation robuste de JSON tronque ──────────────────
_VALID_JSON_ESCAPES = set('"\\/bfnrtu')
_DANGLING_KEY_RE = re.compile(r',?\s*"(?:[^"\\]|\\.)*"\s*:?\s*$')


def _sanitize_invalid_escapes(s: str) -> str:
    """Supprime le backslash des sequences d'echappement invalides (ex: \\')
    a l'interieur des strings JSON — observe sur exec 159 (Elena)."""
    out: list[str] = []
    i, n, in_str = 0, len(s), False
    while i < n:
        c = s[i]
        if in_str:
            if c == '\\':
                if i + 1 < n and s[i + 1] in _VALID_JSON_ESCAPES:
                    out.append(c); out.append(s[i + 1]); i += 2; continue
                i += 1; continue  # escape invalide : drop le backslash, garde le char
            if c == '"':
                in_str = False
            out.append(c); i += 1
        else:
            if c == '"':
                in_str = True
            out.append(c); i += 1
    return ''.join(out)


def _close_truncated_json(s: str) -> tuple[dict | None, int]:
    """Scan string-aware : enregistre les points surs (fin de token, hors string)
    avec un snapshot de la pile d'ouvertures, puis essaie de fermer en ordre
    LIFO depuis la fin en reculant. Retourne (data|None, pos_de_coupe)."""
    stack: list[str] = []
    in_str = esc = False
    safe: list[tuple[int, tuple[str, ...]]] = []
    for i, c in enumerate(s):
        if in_str:
            if esc:
                esc = False
            elif c == '\\':
                esc = True
            elif c == '"':
                in_str = False
                safe.append((i + 1, tuple(stack)))
            continue
        if c == '"':
            in_str = True
        elif c in '{[':
            stack.append(c); safe.append((i + 1, tuple(stack)))
        elif c in '}]':
            if stack:
                stack.pop()
            safe.append((i + 1, tuple(stack)))
        elif c == ',':
            safe.append((i, tuple(stack)))
    if not in_str:
        safe.append((len(s), tuple(stack)))
    closer = {'{': '}', '[': ']'}
    for tried, (pos, st) in enumerate(reversed(safe)):
        if tried > 400:
            break
        base = s[:pos].rstrip().rstrip(',')
        for cand in (base, _DANGLING_KEY_RE.sub('', base)):
            full = cand + ''.join(closer[o] for o in reversed(st))
            try:
                return json.loads(full, strict=False), pos
            except Exception:
                pass
    return None, 0


# ─── Parser JSON tolerant pour les deliverables wrapped en raw_markdown ───
def _parse_raw_markdown_json(md: str) -> tuple[dict, str | None]:
    """Parse un JSON entoure de fences ```json...``` avec recuperation tolerante.
    
    Strategy : (1) strip fences, (2) strict json, (3) strict=False (autorise
    control chars), (4) drop des lignes parasites '```' (LLM glitch), (5) tronque
    au point d'erreur et ferme les structures ouvertes.
    
    Retourne : (data_dict, error_message_or_None).
    """
    if not md:
        return {}, "empty"
    md = md.strip()
    if md.startswith('```'):
        nl = md.index('\n')
        md = md[nl+1:]
    if md.endswith('```'):
        md = md[:-3].rstrip()
    
    # 1. Strict
    try:
        return json.loads(md), None
    except json.JSONDecodeError:
        pass
    # 2. strict=False
    try:
        return json.loads(md, strict=False), None
    except json.JSONDecodeError:
        pass
    # 3. Gerer les ``` parasites au milieu du JSON. 2 patterns observes :
    #   A) LLM tronque une string puis sort un ``` puis recommence la cle entiere
    #      -> drop la ligne ``` ET la ligne avant (incomplete)
    #   B) LLM coupe une string en plein milieu par un ``` puis continue la string
    #      -> drop juste la ligne ``` et merger prev+next (continuation de string)
    src_lines = md.split('\n')
    bt_indices = [i for i, l in enumerate(src_lines) if l.strip().startswith('```')]
    
    if bt_indices:
        # Tentative A : drop ``` + ligne avant
        skip_a = set(bt_indices) | {i - 1 for i in bt_indices if i > 0}
        cleaned_a = '\n'.join(l for i, l in enumerate(src_lines) if i not in skip_a)
        try:
            return json.loads(cleaned_a, strict=False), "recovered: dropped ``` + previous line"
        except json.JSONDecodeError:
            pass
        
        # Tentative B : drop juste ``` (la ligne suivante est la suite de la string)
        skip_b = set(bt_indices)
        cleaned_b = '\n'.join(l for i, l in enumerate(src_lines) if i not in skip_b)
        try:
            return json.loads(cleaned_b, strict=False), "recovered: dropped ``` only (string continuation)"
        except json.JSONDecodeError:
            pass
        
        # Tentative C : per-occurrence — pour chaque ```, choisir A ou B selon le contexte
        # Si la ligne suivante commence par du texte (pas '"' ni '}' ni '],'), c'est une continuation -> drop juste ```
        # Sinon -> drop ``` + ligne avant
        skip_c = set()
        for bt_i in bt_indices:
            skip_c.add(bt_i)
            next_line = src_lines[bt_i + 1].strip() if bt_i + 1 < len(src_lines) else ''
            # Continuation de string : ligne suivante ne commence pas par un token JSON valide
            looks_like_string_continuation = next_line and not (
                next_line.startswith('"') or next_line.startswith('{') or
                next_line.startswith('}') or next_line.startswith('[') or
                next_line.startswith(']')
            )
            if not looks_like_string_continuation and bt_i > 0:
                skip_c.add(bt_i - 1)
        cleaned_c = '\n'.join(l for i, l in enumerate(src_lines) if i not in skip_c)
        try:
            return json.loads(cleaned_c, strict=False), "recovered: per-occurrence heuristic"
        except json.JSONDecodeError as e:
            last_err = e
            cleaned = cleaned_c
    else:
        cleaned = md
        try:
            json.loads(cleaned, strict=False)
            return json.loads(cleaned, strict=False), None
        except json.JSONDecodeError as e:
            last_err = e
    # 4. FIX-PARSE-001 : sanitise les escapes invalides puis retente
    cleaned = _sanitize_invalid_escapes(cleaned)
    try:
        return json.loads(cleaned, strict=False), "recovered: invalid escapes sanitized"
    except json.JSONDecodeError:
        pass
    # 5. Fermeture LIFO string-aware des structures ouvertes (JSON tronque)
    data, pos = _close_truncated_json(cleaned)
    if data is not None:
        pct = 100.0 * pos / max(len(cleaned), 1)
        return data, f"partial-recovery: closed open structures at pos {pos}/{len(cleaned)} ({pct:.1f}%)"
    return {}, "unrecoverable"


def _contenu_expert(payload: Any) -> tuple[dict, str | None]:
    """Contenu d'un livrable d'expert, sous ses deux formes (correctifs Vauclerc, lot A).

    - forme analysée (Aisha, Jordan et Lucas depuis le lot A) : l'objet JSON lui-même ;
    - forme ancienne (livrables déjà en base, Elena) : `{"raw_markdown": "```json …```"}`,
      relue par le parser tolérant.
    """
    if not isinstance(payload, dict) or not payload:
        return {}, "empty"
    md = payload.get("raw_markdown")
    if isinstance(md, str):
        return _parse_raw_markdown_json(md)
    return payload, None


# ─── Correctifs Vauclerc, lot C : état des sections d'experts ─────────────────
def collect_echecs_experts(execution_id: int) -> dict[str, str]:
    """{agent_id: cause} des experts en échec, lus dans `executions.degraded` (motif
    `expert_failed`, détail « qa (Elena (QA)) : cause »). Le dernier échec d'un agent l'emporte."""
    with _db_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute("SELECT degraded FROM executions WHERE id = %s", (execution_id,))
        row = cur.fetchone()
    brut = row["degraded"] if row else None
    liste = json.loads(brut) if isinstance(brut, str) else (brut or [])
    echecs: dict[str, str] = {}
    for d in liste if isinstance(liste, list) else []:
        if isinstance(d, dict) and d.get("motif") == "expert_failed" and d.get("detail"):
            detail = str(d["detail"])
            agent = detail.split(" ", 1)[0]
            echecs[agent] = detail.split(" : ", 1)[1] if " : " in detail else detail
    return echecs


def _a_du_contenu(v: Any) -> bool:
    """Vrai si `v` contient au moins une valeur non vide (structures vides imbriquées = vide :
    `normalize_monitoring(None)` rend un dict de listes vides)."""
    if isinstance(v, dict):
        return any(_a_du_contenu(x) for x in v.values())
    if isinstance(v, (list, tuple)):
        return any(_a_du_contenu(x) for x in v)
    return v not in (None, "", False)


def _section_vide(donnees: dict) -> bool:
    return not any(_a_du_contenu(v) for k, v in (donnees or {}).items() if not k.startswith("_"))


def etat_sections_experts(execution_id: int, sections: dict[str, dict]) -> dict[str, dict]:
    """Par agent : `vide` (rien à rendre) et `echec` (cause, ou None). Une section d'expert vide
    n'est jamais muette (règle 6) ; un contenu d'un passage précédent est signalé comme tel."""
    echecs = collect_echecs_experts(execution_id)
    return {agent: {"vide": _section_vide(d), "echec": echecs.get(agent)} for agent, d in sections.items()}


# ─── 9. Data Migration (sec-9) ─────────────────────────────────────────────
def collect_data_migration(execution_id: int) -> dict[str, Any]:
    """Recupere data_data_specifications (Aisha).
    
    Le payload Aisha est wrappe en {"raw_markdown": "```json\\n{...}\\n```"}.
    Le JSON interne peut etre corrompu (LLM glitch a observe sur exec 146).
    On utilise un parser tolerant.
    
    Retour:
        {
          "data_assessment": {source_systems[], target_objects[]},
          "migration_strategy": {approach, phases, tool},
          "field_mapping": [...],
          "data_cleansing_rules": [...],
          "validation_plan": {pre_migration, post_migration},
          "rollback_strategy": {approach, steps, ...},
          "integration_specs": [...],   # peut etre absent si parsing partiel
          "_parse_error": str | None,
        }
    """
    payload = _load_deliverable(execution_id, "data_data_specifications")
    data, err = _contenu_expert(payload)
    return {
        "data_assessment": data.get("data_assessment", {}) or {},
        "migration_strategy": data.get("migration_strategy", {}) or {},
        "field_mapping": data.get("field_mapping", []) or [],
        "data_cleansing_rules": data.get("data_cleansing_rules", []) or [],
        "validation_plan": data.get("validation_plan", {}) or {},
        "rollback_strategy": data.get("rollback_strategy", {}) or {},
        "integration_specs": data.get("integration_specs", []) or [],
        # Recuperes par parser tolerant v2 (etaient perdus en v1)
        "migration_timeline": data.get("migration_timeline", {}) or {},
        "custom_migration_fields": data.get("custom_migration_fields", []) or [],
        "post_migration_tasks": data.get("post_migration_tasks", []) or [],
        "_parse_error": err,
    }


# ─── 10. Training & Adoption (sec-10) ──────────────────────────────────────
def collect_training(execution_id: int) -> dict[str, Any]:
    """Recupere trainer_trainer_specifications (Lucas).
    
    Retour:
        {
          "audience_analysis": {total_users_estimate, user_personas[]},
          "curriculum": [list[11] avec module_id, title, audience, duration_hours,
                          objectives[], topics[], prerequisites[]],
          "training_approach": {methodology, delivery_methods, phasing},
          "adoption_plan": {champions_program, communication_plan, kpis, success_criteria},
          "resource_requirements": {trainers, environments, materials_to_produce},
          "timeline": {aligned_to_wbs, phases},
          "risks": [list[8] avec risk, impact, mitigation],
        }
    """
    content = _load_deliverable(execution_id, "trainer_trainer_specifications")
    return {
        "audience_analysis": content.get("audience_analysis", {}) or {},
        "curriculum": content.get("curriculum", []) or [],
        "training_approach": content.get("training_approach", {}) or {},
        "adoption_plan": content.get("adoption_plan", {}) or {},
        "resource_requirements": content.get("resource_requirements", {}) or {},
        "timeline": content.get("timeline", {}) or {},
        "risks": content.get("risks", []) or [],
    }


# ─── 11. Test Strategy & QA (sec-11) ───────────────────────────────────────
def collect_test_strategy(execution_id: int) -> dict[str, Any]:
    """Recupere qa_qa_specifications (Elena).
    
    Le payload Elena est wrappe en raw_markdown ```json...``` avec corruptions LLM
    observees (cf. _parse_raw_markdown_json v2 qui gere 2 patterns de corruption).
    
    Retour:
        {
          "test_strategy": {approach, environments[], tools[], exit_criteria{}},
          "traceability_matrix": [list[55] avec uc_id, uc_title, test_case_ids[], architecture_refs[], risk_level],
          "test_cases": [list[83] avec id, title, category, priority, uc_ref, preconditions[], steps[], test_data, apex_test_hint, automation_potential],
          "test_data_strategy": {seed_data[], bulk_test_data[], negative_test_data[]},
          "automation_plan": {apex_tests[], flow_tests[]},
          "risk_assessment": [list[12] avec risk, impact, mitigation, test_refs[]],
          "behaviours_not_in_design": list[{uc_id, behaviour, acceptance_criteria_ref, reason}] | None,
          "_parse_error": str | None,
        }
    """
    payload = _load_deliverable(execution_id, "qa_qa_specifications")
    data, err = _contenu_expert(payload)
    return {
        "test_strategy": data.get("test_strategy", {}) or {},
        "traceability_matrix": data.get("traceability_matrix", []) or [],
        "test_cases": data.get("test_cases", []) or [],
        "test_data_strategy": data.get("test_data_strategy", {}) or {},
        "automation_plan": data.get("automation_plan", {}) or {},
        "risk_assessment": data.get("risk_assessment", []) or [],
        "behaviours_not_in_design": _hors_conception(data),
        "_parse_error": err,
    }


def _hors_conception(data: dict) -> list[dict] | None:
    """Rubrique d'Elena `behaviours_not_in_design` (mission du 14/12/2026, §3) : comportements
    demandés par les UC et absents de la conception, {uc_id, behaviour, acceptance_criteria_ref, reason}.

    ``None`` si le livrable ne la porte pas (Elena d'avant la rubrique) : le gabarit ne rend alors
    rien, plutôt que d'affirmer « aucun comportement hors conception » (jamais deviné vide). Liste
    vide = Elena a déclaré qu'il n'y en a pas. Un élément texte devient ``{"behaviour": texte}``."""
    brut = data.get("behaviours_not_in_design")
    if not isinstance(brut, list):
        return None
    return [e if isinstance(e, dict) else {"behaviour": str(e)} for e in brut if e not in (None, "")]


# ─── 12. CI/CD & Deployment (sec-12) ───────────────────────────────────────
def collect_devops(execution_id: int) -> dict[str, Any]:
    """Recupere devops_devops_specifications (Jordan).
    
    Le payload Jordan est wrappe en raw_markdown ```json...``` mais structure
    propre (pas de corruption observee).
    
    Retour:
        {
          "environment_strategy": {environments[]},
          "metadata_inventory": [list[12] avec component_type, components[], deploy_order, notes],
          "deployment_sequence": [list[6] avec phase, name, components[], validation, rollback],
          "ci_cd_pipeline": {tool, branching_strategy{}, workflows[]},
          "rollback_plan": {strategy, steps[], prevention[], data_recovery{}},
          "monitoring": {post_deployment_checks[], ongoing_monitoring[], alerting{}},
          "testing_strategy": {unit_testing{}, integration_testing{}, uat_testing{}},
          "release_schedule": {cadence, maintenance_window, release_phases[], hotfix_process},
          "_parse_error": str | None,
        }
    """
    payload = _load_deliverable(execution_id, "devops_devops_specifications")
    data, err = _contenu_expert(payload)
    return {
        "environment_strategy": data.get("environment_strategy", {}) or {},
        "metadata_inventory": data.get("metadata_inventory", []) or [],
        "deployment_sequence": data.get("deployment_sequence", []) or [],
        "ci_cd_pipeline": data.get("ci_cd_pipeline", {}) or {},
        "rollback_plan": data.get("rollback_plan", {}) or {},
        # JORDAN-PROMPT-001 : alerting/checks normalisés en list[str] via Pydantic.
        "monitoring": normalize_monitoring(data.get("monitoring")),
        "testing_strategy": data.get("testing_strategy", {}) or {},
        "release_schedule": data.get("release_schedule", {}) or {},
        "_parse_error": err,
    }


def charge_planifiee(wbs: dict) -> dict | None:
    """Somme des tâches de la section 13, ou None sans WBS chiffré."""
    taches = [t for p in (wbs or {}).get("phases") or [] if isinstance(p, dict) for t in p.get("tasks") or [] if isinstance(t, dict)]
    jours = sum(t["effort_days"] for t in taches if isinstance(t.get("effort_days"), (int, float)))
    return {"jours": int(jours) if jours == int(jours) else round(jours, 1), "taches": len(taches)} if jours else None


def collect_wbs(execution_id: int) -> dict[str, Any]:
    """F1.3 : le WBS en vigueur (dernier `architect_wbs`), contenu parsé, ou {}."""
    raw = _load_en_vigueur(execution_id, VERSION_EN_VIGUEUR.PREFIXE_WBS,
                           VERSION_EN_VIGUEUR.choisir_wbs_en_vigueur)
    if raw is None:
        return {}
    parsed = json.loads(raw) if isinstance(raw, str) else raw
    contenu = parsed.get("content", parsed) if isinstance(parsed, dict) else {}
    return contenu if isinstance(contenu, dict) else {}


# ─── 5. Build context — assemble tout pour le rendu Jinja2 ─────────────────
# Status mapping → label + CSS class. La couleur indique le degré de finition
# (brass = approved/complete, sage = build done, ochre = in progress, terra = failed).
STATUTS_COUVERTURE = {
    "DRAFT":                  ("DRAFT",        ""),
    "PENDING":                ("PENDING",      "ochre"),
    "RUNNING":                ("RUNNING",      "ochre"),
    "WAITING_SDS_VALIDATION": ("IN REVIEW",    "ochre"),
    "SDS_COMPLETE":           ("APPROVED",     "brass"),
    "COMPLETED":              ("APPROVED",     "brass"),
    "BUILD_COMPLETE":         ("BUILD DONE",   "sage"),
    "FAILED":                 ("FAILED",       "terra"),
}


def statut_couverture(statut_execution: str | None, statut_document: str | None = None) -> tuple[str, str]:
    """Libellé et classe CSS du statut affiché en couverture.

    `statut_document` (correctifs Arvelle, 14/12/2026, point 9) prime sur le statut de l'exécution.
    199 : le SDS est rendu en phase 5 pendant que l'exécution est RUNNING, puis stocké et exporté
    tel quel ; la couverture affichait « EN COURS » sur un document soumis à validation. Une valeur
    de `statut_document` hors de la table est refusée, pas devinée."""
    if statut_document is not None:
        if statut_document.upper() not in STATUTS_COUVERTURE:
            raise ValueError(f"statut_document inconnu : {statut_document!r} "
                             f"(attendu : {', '.join(STATUTS_COUVERTURE)})")
        brut = statut_document.upper()
    else:
        brut = (statut_execution or "").upper()
    return STATUTS_COUVERTURE.get(brut, (brut, ""))


def build_render_context(execution_id: int, statut_document: str | None = None) -> dict[str, Any]:
    """Assemble le dict complet à passer à Jinja2.

    `statut_document` : voir `statut_couverture` (correctifs Arvelle, point 9)."""
    meta = collect_execution_metadata(execution_id)
    cov = collect_coverage(execution_id)
    agents = collect_agents_meta(execution_id)
    br_count = _count_business_requirements(execution_id)
    uc_count = _count_use_cases(execution_id)
    toc = collect_toc(execution_id, br_count=br_count, uc_count=uc_count,
                     coverage_score=cov.get("score", 0))
    sd = collect_solution_design(execution_id)
    
    # Lot A — sections 1-4 (sec-1 utilise meta + project, sec-2/3/4 ont leurs deliverables)
    brs = collect_business_requirements(execution_id)
    ucs = collect_use_cases(execution_id)
    digest = collect_uc_digest(execution_id)
    # Mission plateforme Fontanel (§2) : le brief par sa source nommée (`brief_projet`).
    besoins_bruts = _parse_initial_needs(brief_de_la_fiche(meta["project"]))
    initial_needs = besoins_selon_fiche(besoins_bruts, meta["project"]["salesforce_product"])
    
    # Lot B — sections 5, 7, 8
    as_is = collect_as_is(execution_id)
    # Correctifs Vauclerc, lot D : en greenfield il n'y a PAS d'org existante ; la référence
    # standard décrite par Marcus n'est pas l'org du client (constat 198 : « Developer Edition »).
    as_is["existant"] = _module_pur("inventaire_org").deja_construite(as_is["inventaire"])
    as_is["greenfield"] = meta["project"]["project_type"] == "greenfield" and not as_is["existant"]
    langue_doc = "fr" if (meta["project"].get("language") or "fr") == "fr" else "en"
    as_is["avertissement"] = _module_pur("inventaire_org").avertissement(as_is["organization"], langue_doc) if as_is["inventaire"] else None
    as_is["cible"] = {"edition": edition_cible(besoins_bruts),
                      "produit": meta["project"]["salesforce_product"]}
    as_is["standard_used"] = [o.get("api_name") for o in (sd["data_model"] or {}).get("standard_objects") or []
                              if isinstance(o, dict) and o.get("api_name")]
    gap = collect_gap_analysis(execution_id)
    # sec-8 utilise 'coverage' deja collecte ci-dessus
    
    # Lot C — sections 9, 10
    data_mig = collect_data_migration(execution_id)
    training = collect_training(execution_id)
    
    # Lot D — sections 11, 12
    qa = collect_test_strategy(execution_id)
    devops = collect_devops(execution_id)
    wbs = collect_wbs(execution_id)  # F1.3 : section 13
    # 206 : trois règles sur sept manquaient à l'inventaire de Jordan ; rien de nommé dans la conception ou le WBS n'y manque plus.
    devops["metadata_inventory"] = _module_pur("inventaire_deploiement").completer(
        devops["metadata_inventory"], sd, _load_deliverable(execution_id, "architect_wbs"), langue_doc)
    # S2 : incohérences entre conception, reprise et WBS en vigueur, constatées au rendu.
    incoherences = _module_pur("controle_coherence").controler(
        sd, data_mig, wbs, "fr" if (meta["project"].get("language") or "fr") == "fr" else "en")
    etat_experts = etat_sections_experts(
        execution_id, {"data": data_mig, "trainer": training, "qa": qa, "devops": devops})
    
    label, css = statut_couverture(meta["execution"]["status"], statut_document)
    
    # Hero rédactionnel — pour itération 1, valeurs minimales en dur.
    # Plus tard : titre + subtitle générés par Emma ou un YAML par projet.
    project_name = meta["project"]["name"] or f"Execution #{execution_id}"
    hero = {
        "title_html": f"{project_name},<br><em>structured</em><br>as a single brief.",
        "subtitle": (meta["project"]["description"]
                     or f"This document consolidates the deliverables of eight specialised "
                        f"agents — from Sophie's business requirements to Jordan's deployment "
                        f"pipeline — into a single, structured specification."),
    }
    
    # Build metadata
    now = datetime.now(timezone.utc)
    build = {
        "timestamp_human": now.strftime("%Y-%m-%d · %H:%M UTC"),
        "timestamp_iso": now.isoformat(),
    }
    
    return {
        "execution": meta["execution"],
        "project": meta["project"],
        "coverage": cov,
        "incoherences": incoherences,  # sec-8.3 (S2)
        "a_confirmer": _load_deliverable(execution_id, "research_analyst_coherence_review").get("a_confirmer") or [],
        "wbs_total": charge_planifiee(wbs),  # sec-7.1 : rapprochement avec la section 13
        # Solution Design : sous-clés exposées au top-level pour le partial
        "data_model": sd["data_model"],
        "security_model": sd["security_model"],
        "matrice_droits": matrice_des_droits((sd["security_model"] or {}).get("permission_sets")),
        "queues": sd["queues"],
        "reporting": sd["reporting"],
        "automation_design": sd["automation_design"],
        "integration_points": sd["integration_points"],
        "ui_components": sd["ui_components"],
        "uc_traceability": sd["uc_traceability"],
        "technical_considerations": sd["technical_considerations"],
        "risks": sd["risks"],
        "agents": agents,
        "deliverables": {"count": agents["deliverable_count"]},
        "toc": toc,
        "status": {"label": label, "css_class": css},
        "hero": hero,
        "build": build,
        # Lot A — sections 1-4
        "initial_needs": initial_needs,
        "br_data": brs,           # sec-2 : project_summary, business_requirements, constraints, assumptions
        "uc_data": ucs,           # sec-3 : use_cases, by_br
        "uc_digest": digest,      # sec-4 : synthesis_by_br, cross_cutting_concerns, recommendations, data_volume_estimates
        # Lot B — sections 5, 7, 8
        "as_is": as_is,           # sec-5 : organization, standard_objects
        "gap": gap,               # sec-7 : summary, gaps, migration_considerations, risk_areas
        # sec-8 reuse 'coverage' (deja expose)
        # Lot C — sections 9, 10
        "data_mig": data_mig,     # sec-9 : data_assessment, migration_strategy, field_mapping,
                                   #         data_cleansing_rules, validation_plan, rollback_strategy
        "training": training,     # sec-10 : audience_analysis, curriculum, training_approach,
                                   #          adoption_plan, resource_requirements, timeline, risks
        # Lot D — sections 11, 12
        "qa": qa,                 # sec-11 : test_strategy, traceability_matrix, test_cases,
                                   #          test_data_strategy, automation_plan, risk_assessment
        "wbs": wbs,               # sec-13 : phases[].tasks[] (F1.3)
        "etat_experts": etat_experts,  # Vauclerc C : sections 9-12 vides ou en échec, dites
        "devops": devops,         # sec-12 : environment_strategy, metadata_inventory,
                                   #          deployment_sequence, ci_cd_pipeline, rollback_plan,
                                   #          monitoring, testing_strategy, release_schedule
    }
