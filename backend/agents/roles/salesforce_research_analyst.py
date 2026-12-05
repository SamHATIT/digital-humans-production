#!/usr/bin/env python3
"""
Salesforce Research Analyst Agent - Emma
3 distinct modes:
1. analyze (Phase 2.5): UCs -> UC Digest (for Marcus)
2. validate (Phase 3.3): Solution Design + UCs -> Coverage Analysis (for Marcus revision)
3. write_sds (Phase 5): All deliverables -> Final SDS Document

P3 Refactoring: Transformed from subprocess-only script to importable class.
Can be used via direct import (ResearchAnalystAgent.run()) or CLI.

Module-level utility functions (parse_json_response, calculate_coverage_score,
generate_coverage_report_programmatic) are preserved for direct import by tests.
"""

import os
import re
import time
import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional
from app.services import entree_bornee  # Mission F1 — F1.2
from app.services import couverture_typee  # Mission F2
from app.services import questions_agents  # Mission F4 — F4.1

logger = logging.getLogger(__name__)

# LLM imports

try:
    from app.services.llm_service import generate_llm_response, LLMProvider, exiger_reponse
    LLM_SERVICE_AVAILABLE = True
except ImportError:
    LLM_SERVICE_AVAILABLE = False
# P10 — héritage BaseAgent (factorisation init/cost/logging)
try:
    from agents.base import BaseAgent
except ImportError:
    # Fallback CLI mode si le repo root n'est pas sur sys.path
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
    from agents.base import BaseAgent


# RAG Service
try:
    from app.services.rag_service import get_salesforce_context
    RAG_AVAILABLE = True
except ImportError:
    RAG_AVAILABLE = False

# LLM Logger for debugging (INFRA-002)
try:
    from app.services.llm_logger import log_llm_interaction
    LLM_LOGGER_AVAILABLE = True
except ImportError:
    LLM_LOGGER_AVAILABLE = False
    def log_llm_interaction(*args, **kwargs): pass

# JSON Cleaner for robust parsing
try:
    from app.utils.json_cleaner import clean_llm_json_response
    JSON_CLEANER_AVAILABLE = True
except ImportError:
    JSON_CLEANER_AVAILABLE = False
    def clean_llm_json_response(s): return None, "JSON cleaner not available"

# Prompt Service — MANDATORY, no fallback
from prompts.prompt_service import PromptService
PROMPT_SERVICE = PromptService()


# ============================================================================
# JSON PARSING UTILITIES
# ============================================================================

def parse_json_response(content: str) -> dict:
    """
    Parse JSON from LLM response using json_cleaner with fallback.
    Exported for direct import by tests and other services.
    """
    if JSON_CLEANER_AVAILABLE:
        parsed_content, parse_error = clean_llm_json_response(content)
        if parsed_content is not None:
            return parsed_content
        else:
            logger.warning(f"JSON parse error (cleaner): {parse_error}")

    # Fallback to basic parsing
    try:
        clean_content = content.strip()
        if clean_content.startswith('```'):
            clean_content = re.sub(r'^```(?:json)?\s*', '', clean_content)
            clean_content = re.sub(r'```\s*$', '', clean_content)
        return json.loads(clean_content.strip())
    except json.JSONDecodeError as e:
        logger.warning(f"JSON parse error (basic): {e}")
        return {"raw": content, "parse_error": str(e)}


# ============================================================================
# MODE 1: ANALYZE (Phase 2.5) - UC Digest Generation
# ============================================================================
# Prompt loaded from YAML: emma_research.yaml -> uc_digest


# ============================================================================
# MODE 2: VALIDATE (Phase 3.3) - Coverage Analysis
# ============================================================================

# Prompt loaded from YAML: emma_research.yaml -> coverage_review (now fix_instructions)


# ============================================================================
# MODE 3: WRITE_SDS (Phase 5) - Final SDS Document Assembly
# ============================================================================

# Prompt loaded from YAML: emma_research.yaml -> write_sds


# ============================================================================
# COVERAGE CALCULATION UTILITIES
# ============================================================================

#: Seuil de la porte de couverture (même valeur que COVERAGE_AUTO_APPROVE de l'orchestrateur).
#: En dessous, Emma (le modèle) est appelée pour lever les faux écarts avec citation (F2.5).
SEUIL_COUVERTURE = 95


def calculate_coverage_score(solution_design: dict, use_cases: list,
                             business_requirements: Optional[list] = None,
                             objets_org=()) -> dict:
    """Score de couverture 100 % programmatique — mission F2 (05/12/2026).

    Comparaison TYPÉE et déterministe (`app/services/couverture_typee.py`) : inventaire de la
    conception par section, besoins typés des cas d'usage, noms normalisés sur le référentiel
    officiel tiré du coffre, fusions déclarées valant correspondance, noms inconnus signalés en
    erreur (jamais comptés manquants). Même entrée → même score.

    Avant F2 (rapports 1218 / 1223 de l'exécution 196) : objets cherchés dans `data_model`
    seulement et automatisations comparées mot à mot → 73 % et 74,8 % ; F2 : voir
    docs/missions/RAPPORT_CHAINE_F2.md.
    """
    if not solution_design or not use_cases:
        return {
            "overall_score": 0,
            "details": "Missing solution_design or use_cases",
            "by_category": {}
        }
    return couverture_typee.calculer(solution_design, use_cases, business_requirements, objets_org)


def generate_coverage_report_programmatic(solution_design: dict, use_cases: list,
                                          business_requirements: Optional[list] = None,
                                          objets_org=()) -> dict:
    """Rapport programmatique complet : score, écarts typés (`critical_gaps`) avec la priorité
    de l'exigence d'origine, erreurs de référentiel, fusions, inventaire."""
    rapport = calculate_coverage_score(solution_design, use_cases, business_requirements, objets_org)
    rapport.setdefault("critical_gaps", [])
    rapport["total_gaps"] = len(rapport["critical_gaps"])
    return rapport


# ============================================================================
# RESEARCH ANALYST AGENT CLASS -- Importable + CLI compatible
# ============================================================================


def _libelle_sf(element) -> str:
    """Nom lisible d'un objet ou d'un champ, quel que soit le format d'Olivia.

    15/11/2026 (smoke exec 183) : Olivia rend parfois un champ en objet
    (`{"object": "Lead", "field": "Score__c", ...}`) au lieu de la chaine
    `"Lead.Score__c"` ; le `join` levait TypeError et Emma echouait entiere.
    """
    if isinstance(element, str):
        return element
    if isinstance(element, dict):
        objet = element.get("object") or element.get("sobject") or element.get("objet")
        champ = element.get("field") or element.get("api_name") or element.get("name") or element.get("champ")
        if objet and champ:
            return f"{objet}.{champ}"
        return str(champ or objet or element)
    return str(element)

class ResearchAnalystAgent(BaseAgent):
    """
    Emma (Research Analyst) Agent - 3 modes.

    P3 refactoring: importable class replacing subprocess-only script.
    Used by agent_executor.py for direct invocation (no subprocess overhead).

    Modes:
        - analyze (Phase 2.5): UCs -> UC Digest
        - validate (Phase 3.3): Solution Design + UCs -> Coverage Analysis
        - write_sds (Phase 5): All deliverables -> Final SDS Document

    Usage (import):
        agent = ResearchAnalystAgent()
        result = agent.run({"mode": "analyze", "input_content": '{"use_cases": [...]}'})

    Usage (CLI):
        python salesforce_research_analyst.py --mode analyze --input input.json --output output.json

    Note: Module-level utility functions (parse_json_response, calculate_coverage_score,
    generate_coverage_report_programmatic) are preserved for direct import.
    """

    # P10 : identité (single source of truth)
    agent_id = 'emma'
    agent_type = 'research_analyst'
    display_name = 'Emma (Research Analyst)'

    VALID_MODES = ("analyze", "validate", "write_sds")


    def run(self, task_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main entry point. Executes the agent and returns structured result.

        Args:
            task_data: dict with keys:
                - mode: "analyze", "validate", or "write_sds"
                - input_content: JSON string with mode-specific data
                - execution_id: int (optional, default 0)
                - project_id: int (optional, default 0)

        Returns:
            dict with agent output including "success" key.
        """
        mode = task_data.get("mode", "analyze")
        input_content = task_data.get("input_content", "")
        execution_id = task_data.get("execution_id", 0)
        project_id = task_data.get("project_id", 0)

        if mode not in self.VALID_MODES:
            return {"success": False, "error": f"Unknown mode: {mode}. Valid: {self.VALID_MODES}"}

        if not input_content:
            return {"success": False, "error": "No input_content provided"}

        try:
            # Parse input JSON
            try:
                input_data = json.loads(input_content) if isinstance(input_content, str) else input_content
            except (json.JSONDecodeError, TypeError):
                input_data = {"raw_input": str(input_content)}

            if mode == "analyze":
                return self._execute_analyze(input_data, execution_id, project_id)
            elif mode == "validate":
                return self._execute_validate(input_data, execution_id, project_id)
            else:  # write_sds
                return self._execute_write_sds(input_data, execution_id, project_id)
        except Exception as e:
            logger.error(f"ResearchAnalystAgent error in mode '{mode}': {e}", exc_info=True)
            return {"success": False, "error": str(e)}

    # ------------------------------------------------------------------
    # MODE 1: ANALYZE (Phase 2.5) - UC Digest
    # ------------------------------------------------------------------
    def _execute_analyze(
        self,
        input_data: dict,
        execution_id: int,
        project_id: int,
    ) -> Dict[str, Any]:
        """Generate UC Digest from Use Cases for Marcus."""
        start_time = time.time()

        use_cases = input_data.get('use_cases', [])
        if not use_cases:
            return {"success": False, "error": "No use_cases provided for analyze mode"}

        # Build UC text for prompt — reads Olivia's actual output format
        uc_text = ""
        for i, uc in enumerate(use_cases):
            uc_id = uc.get('id', f'UC-{i+1:03d}')
            uc_title = uc.get('title', 'Untitled')
            uc_actor = uc.get('actor', 'User')
            parent_br = uc.get('parent_br', uc.get('br_ref', uc.get('requirement_id', '')))

            uc_text += f"\n### {uc_id}: {uc_title}\n"
            uc_text += f"- **Actor**: {uc_actor}\n"
            if parent_br:
                uc_text += f"- **Business Requirement**: {parent_br}\n"

            # Trigger
            trigger = uc.get('trigger', '')
            if trigger:
                uc_text += f"- **Trigger**: {trigger}\n"

            # SF Objects (Olivia format: flat list)
            sf_objects = uc.get('sf_objects', [])
            if sf_objects:
                uc_text += f"- **SF Objects**: {', '.join(_libelle_sf(o) for o in sf_objects)}\n"

            # SF Fields (Olivia format: ["Object.Field", ...])
            sf_fields = uc.get('sf_fields', [])
            if sf_fields:
                uc_text += f"- **SF Fields**: {', '.join(_libelle_sf(f) for f in sf_fields[:10])}\n"

            # SF Automation (Olivia format: string, not list)
            sf_auto = uc.get('sf_automation', '')
            if sf_auto and str(sf_auto).lower() not in ('none', 'n/a', ''):
                uc_text += f"- **Automation**: {sf_auto}\n"

            # Main flow (summary)
            main_flow = uc.get('main_flow', [])
            if main_flow:
                uc_text += f"- **Main Flow**: {' → '.join(str(s)[:60] for s in main_flow[:4])}\n"

            # Acceptance criteria (max 3)
            criteria = uc.get('acceptance_criteria', [])
            if criteria:
                uc_text += "- **Acceptance Criteria**:\n"
                for c in criteria[:3]:
                    c_text = c.get('description', str(c)) if isinstance(c, dict) else str(c)
                    uc_text += f"  - {c_text[:150]}\n"

        timestamp = datetime.now().isoformat()

        # Render prompt from YAML — no fallback
        prompt = PROMPT_SERVICE.render("emma_research", "uc_digest", {
            "use_cases_text": uc_text,
            "timestamp": timestamp,
            "uc_count": str(len(use_cases)),
        })

        system_prompt = "You are Emma, a Research Analyst. Generate a UC Digest. Output ONLY valid JSON."

        logger.info(f"ANALYZE mode: {len(use_cases)} UCs, prompt size: {len(prompt)} chars")

        # Call LLM
        content, tokens_used, input_tokens, model_used, provider_used, cost_usd = self._call_llm(
            prompt, system_prompt, max_tokens=32000, temperature=0.3,
            execution_id=execution_id
        )

        execution_time = time.time() - start_time

        # Log interaction
        self._log_interaction(
            mode="analyze", prompt=prompt, content=content,
            execution_id=execution_id, input_tokens=input_tokens,
            tokens_used=tokens_used, model_used=model_used,
            provider_used=provider_used, execution_time=execution_time,
        )

        # Parse JSON
        parsed_content = parse_json_response(content)

        return {
            "success": True,
            "agent_id": "research_analyst",
            "agent_name": "Emma (Research Analyst)",
            "mode": "analyze",
            "execution_id": execution_id,
            "project_id": project_id,
            "deliverable_type": "uc_digest",
            "artifact_id": "UCD-001",
            "content": parsed_content,
            "metadata": {
                "tokens_used": tokens_used,
                "cost_usd": getattr(self, '_total_cost', 0.0),
                "model": model_used,
                "provider": provider_used,
                "execution_time_seconds": round(execution_time, 2),
                "use_cases_count": len(use_cases),
                "generated_at": timestamp
            }
        }

    # ------------------------------------------------------------------
    # MODE 2: VALIDATE (Phase 3.3) - Coverage Analysis
    # ------------------------------------------------------------------
    def _execute_validate(
        self,
        input_data: dict,
        execution_id: int,
        project_id: int,
    ) -> Dict[str, Any]:
        """
        Validate Solution Design coverage against Use Cases — mission F2.

        1. Score 100 % programmatique, typé et déterministe (F2.4).
        2. Sous SEUIL_COUVERTURE et s'il reste des écarts : UN appel au modèle, qui pour chaque
           écart cite le passage exact de la conception qui le couvre, ou le confirme manquant
           avec une instruction de correction (F2.5).
        3. Les citations sont vérifiées par script (telles quelles dans la conception, et nommant
           l'élément) ; seules les vérifiées enlèvent un écart. Le modèle ne peut ni ajouter
           d'écart, ni changer une priorité, ni noter.
        """
        start_time = time.time()

        solution_design = input_data.get('solution_design', input_data.get('architecture', {}))
        use_cases = input_data.get('use_cases', [])
        exigences = input_data.get('business_requirements') or []
        objets_org = input_data.get('objets_org') or []

        if not solution_design:
            return {"success": False, "error": "No solution_design provided for validate mode"}

        # ── STEP 1 : score programmatique (F2.4) ──
        prog_report = generate_coverage_report_programmatic(solution_design, use_cases, exigences, objets_org)
        score_prog = prog_report.get('overall_score', 0)
        logger.info(f"[Coverage] Score programmatique : {score_prog}% — {prog_report.get('verdict')} "
                    f"({len(prog_report.get('critical_gaps', []))} écarts)")

        # ── STEP 2 : levée des faux écarts avec citation (F2.5) ──
        llm_tokens = 0
        llm_model = None
        llm_provider = None
        llm_called = False
        leves, refuses = [], []
        reponse_modele = None
        rapport = prog_report
        ecarts = prog_report.get('critical_gaps', [])

        if score_prog < SEUIL_COUVERTURE and ecarts:
            llm_called = True
            llm_input = self._build_fix_instructions_input(prog_report, solution_design, use_cases)
            prompt = PROMPT_SERVICE.render("emma_research", "fix_instructions", llm_input)
            system_prompt = (
                "You are Emma, a Research Analyst. For each gap, either quote the exact passage of the "
                "design that covers it, or confirm it missing with a fix instruction. Output ONLY valid JSON."
            )
            logger.info(f"[Coverage] {score_prog}% < {SEUIL_COUVERTURE}% — appel du modèle pour {len(ecarts)} écarts")
            content, llm_tokens, input_tokens, llm_model, llm_provider, llm_cost_usd = self._call_llm(
                prompt, system_prompt, max_tokens=32000, temperature=0.2,
                execution_id=execution_id
            )
            self._log_interaction(
                mode="fix_instructions", prompt=prompt, content=content,
                execution_id=execution_id, input_tokens=input_tokens,
                tokens_used=llm_tokens, model_used=llm_model,
                provider_used=llm_provider, execution_time=time.time() - start_time,
            )
            reponse = parse_json_response(content)
            reponse_modele = "illisible" if not isinstance(reponse.get('ecarts'), list) else "lue"
            if reponse_modele == "illisible":
                logger.warning("[Coverage] Réponse du modèle illisible : aucun écart levé, aucune instruction")
            verif = couverture_typee.verifier_reponse_modele(ecarts, reponse, solution_design)
            leves, refuses = verif["leves"], verif["refuses"]
            if leves:
                rapport = couverture_typee.calculer(
                    solution_design, use_cases, exigences, objets_org,
                    levees={(l["element_type"], l["element_value"]): l["citation"] for l in leves})
                rapport["total_gaps"] = len(rapport["critical_gaps"])
            restants = {(e["element_type"], e["element_value"]): e for e in verif["restants"]}
            for g in rapport.get("critical_gaps", []):
                r = restants.get((g["element_type"], g["element_value"]))
                if r:
                    g["id"] = r["id"]       # identifiant du programme, stable d'un rapport à l'autre
                for cle in ("fix_instruction", "sans_reponse_modele"):
                    if r and cle in r:
                        g[cle] = r[cle]
            logger.info(f"[Coverage] Modèle : {len(leves)} écarts levés avec citation vérifiée, "
                        f"{len(refuses)} réponses refusées ; score final {rapport.get('overall_score')}%")

        # ── STEP 2 bis : question à Marcus, par l'orchestrateur (F4.1) ──
        # Sous le seuil, les écarts que ni le programme ni Emma n'ont levés sont posés à Marcus en
        # UNE question groupée. Sa réponse ne vaut que par citation vérifiée (même script que F2.5).
        questions = []
        restants_apres = rapport.get('critical_gaps', [])
        if rapport.get('overall_score', 0) < SEUIL_COUVERTURE and restants_apres:
            med = questions_agents.mediateur_courant()
            if med is None:
                questions.append({"statut": "non_posee", "motif": "aucun médiateur (appel hors orchestrateur)"})
                logger.info("[Coverage] F4.1 : aucun médiateur — pas de question à Marcus")
            else:
                r = med.demander(
                    "architect",
                    f"Ces {len(restants_apres)} éléments demandés par les cas d'usage restent sans "
                    f"correspondance dans ta conception. Où chacun est-il couvert ? Cite le passage exact, "
                    f"ou dis qu'il manque.",
                    ecarts=restants_apres, conception=solution_design)
                trace = {k: r[k] for k in ("statut", "motif", "tour", "credits", "modele", "duree_s") if k in r}
                if r.get("statut") == "repondu":
                    verif_m = couverture_typee.verifier_reponse_modele(restants_apres, r.get("reponse") or {},
                                                                       solution_design)
                    for l in verif_m["leves"]:
                        l["source"] = "marcus"
                    leves = leves + verif_m["leves"]
                    refuses = refuses + [dict(x, source="marcus") for x in verif_m["refuses"]]
                    trace.update(leves=len(verif_m["leves"]), refusees=len(verif_m["refuses"]))
                    if verif_m["leves"]:
                        anciens = {(g["element_type"], g["element_value"]): g for g in restants_apres}
                        rapport = couverture_typee.calculer(
                            solution_design, use_cases, exigences, objets_org,
                            levees={(l["element_type"], l["element_value"]): l["citation"] for l in leves})
                        rapport["total_gaps"] = len(rapport["critical_gaps"])
                        for g in rapport.get("critical_gaps", []):
                            a = anciens.get((g["element_type"], g["element_value"]))
                            if a:   # identifiants et instructions conservés d'un rapport à l'autre
                                for cle in ("id", "fix_instruction", "sans_reponse_modele"):
                                    if cle in a:
                                        g[cle] = a[cle]
                    logger.info(f"[Coverage] F4.1 : Marcus — {len(verif_m['leves'])} écarts levés avec citation "
                                f"vérifiée, {len(verif_m['refuses'])} refusés ; score {rapport.get('overall_score')}%")
                questions.append(trace)

        score = rapport.get('overall_score', 0)
        verdict = rapport.get('verdict', 'UNKNOWN')

        # ── STEP 3 : cas d'usage non couverts (même règle que le score) ──
        non_couverts = set(rapport.get("uc_non_couverts", []))
        uncovered_ucs = [{"id": uc.get('id', ''), "title": uc.get('title', ''), "parent_br": uc.get('parent_br', '')}
                         for uc in use_cases if isinstance(uc, dict) and uc.get('id', '') in non_couverts]

        execution_time = time.time() - start_time
        timestamp = datetime.now().isoformat()
        return {
            "success": True,
            "agent_id": "research_analyst",
            "agent_name": "Emma (Research Analyst)",
            "mode": "validate",
            "execution_id": execution_id,
            "project_id": project_id,
            "deliverable_type": "coverage_analysis",
            "artifact_id": "COV-001",
            "content": {
                "overall_coverage_score": score,        # programme + écarts levés par citation vérifiée
                "score_programmatique": score_prog,     # programme seul (F2.4)
                "verdict": verdict,
                "scoring_method": "programmatique_type+citations_verifiees",
                "by_category": rapport.get('by_category', {}),
                "critical_gaps": rapport.get('critical_gaps', []),
                "uncovered_use_cases": uncovered_ucs,
                "ecarts_leves": leves,
                "citations_refusees": refuses,
                "questions": questions,                 # F4.1 : questions posées à Marcus, et leur issue
                "reponse_modele": reponse_modele,
                "besoins": rapport.get("besoins", []),
                "erreurs_referentiel": rapport.get("erreurs_referentiel", []),
                "erreurs_conception": rapport.get("erreurs_conception", []),
                "fusions": rapport.get("fusions", []),
                "standard_cites": rapport.get("standard_cites", []),
                "inventaire": rapport.get("inventaire", {}),
                "sections_non_inventoriees": rapport.get("sections_non_inventoriees", []),
                "referentiel": rapport.get("referentiel", {}),
            },
            "metadata": {
                "tokens_used": llm_tokens,
                "cost_usd": getattr(self, '_total_cost', 0.0),
                "model": llm_model,
                "provider": llm_provider,
                "execution_time_seconds": round(execution_time, 2),
                "use_cases_count": len(use_cases),
                "llm_called": llm_called,
                "generated_at": timestamp
            }
        }

    def _build_fix_instructions_input(self, prog_report: dict, solution_design: dict, use_cases: list) -> dict:
        """Entrée du modèle (F2.5) : les écarts du programme, un par ligne, et la conception
        COMPLÈTE en JSON compact (le texte même contre lequel les citations sont vérifiées)."""
        ecarts = prog_report.get('critical_gaps', [])
        lignes = []
        for e in ecarts:
            lignes.append(" | ".join([
                e["id"], str(e.get("element_type")), str(e.get("element_value")),
                "type seul" if e.get("type_seul") else "nommé",
                ", ".join(e.get("uc_refs") or []) or "?",
                ", ".join(e.get("exigences") or []) or "?",
                str(e.get("priorite_exigence") or "priorité inconnue"),
                e.get("category", ""),
            ]))
        conception = entree_bornee.borner(couverture_typee.texte_conception(solution_design),
                                          entree_bornee.LIMITE_EXPERT, "solution design")
        uc_par_id = {uc.get("id"): uc for uc in use_cases if isinstance(uc, dict)}
        rappels = []
        for uid in sorted({u for e in ecarts for u in (e.get("uc_refs") or [])}):
            uc = uc_par_id.get(uid) or {}
            rappels.append(f"- {uid} ({uc.get('parent_br', '?')}) : {uc.get('title', '')}")
        return {
            "score": str(prog_report.get('overall_score', 0)),
            "verdict": prog_report.get('verdict', 'UNKNOWN'),
            "ecart_count": str(len(ecarts)),
            "ecarts_text": "\n".join(lignes) if lignes else "None",
            "uc_text": "\n".join(rappels) if rappels else "None",
            "conception": conception,
            "timestamp": datetime.now().isoformat(),
        }


    def _execute_write_sds(
        self,
        input_data: dict,
        execution_id: int,
        project_id: int,
    ) -> Dict[str, Any]:
        """Generate the final SDS document.

        Iter 8 (2026-04-25) — Bascule DB-driven : appelle build_sds(execution_id)
        qui rend le HTML directement depuis PostgreSQL via Jinja2 partials. Plus
        besoin d'un LLM call massif (etait ~5-10$ par run avec Sonnet 4.5,
        max_tokens=32000). Build time ~1.6s, 0 cout LLM.

        Le rendu utilise les 12 partials/ + le shell sds_shell.html.j2. Toutes
        les sections (1 a 12) + les 30 sous-sections sont DB-driven via les
        12 collectors dans tools/lib/collect_sds.py.

        Le retour conserve la cle content.raw_markdown pour compat avec
        pm_orchestrator_service_v2.py (qui consomme ce champ ligne ~2715), mais
        son contenu est desormais du HTML rendu. Le champ content.raw_html est
        ajoute pour clarification semantique. Tant que pm_orchestrator append
        toujours "Annexe A" en markdown, ce sera redondant (les UCs sont deja
        inclus dans le HTML via les sections 3 et 4) — a nettoyer dans iter 10.
        """
        start_time = time.time()
        timestamp = datetime.now().isoformat()

        # ──────────────────────────────────────────────────────────────────
        # Build SDS depuis la DB via build_sds (tools/build_sds.py)
        # ──────────────────────────────────────────────────────────────────
        import sys
        from pathlib import Path
        repo_root = Path(__file__).resolve().parents[3]
        tools_path = str(repo_root / "tools")
        if tools_path not in sys.path:
            sys.path.insert(0, tools_path)

        try:
            from build_sds import build_sds
            content = build_sds(execution_id)
            logger.info(f"WRITE_SDS via build_sds(): {len(content):,} chars rendered")
        except Exception as e:
            logger.error(f"build_sds failed for execution {execution_id}: {e}", exc_info=True)
            raise

        execution_time = time.time() - start_time

        # Log interaction (cosmetique, plus de tokens consommes)
        self._log_interaction(
            mode="write_sds", prompt="[DB-driven, no LLM prompt]", content=content[:5000] + "...",
            execution_id=execution_id, input_tokens=0,
            tokens_used=0, model_used="build_sds (no LLM)",
            provider_used="local", execution_time=execution_time,
        )

        return {
            "success": True,
            "agent_id": "research_analyst",
            "agent_name": "Emma (Research Analyst)",
            "mode": "write_sds",
            "execution_id": execution_id,
            "project_id": project_id,
            "deliverable_type": "sds_document",
            "artifact_id": "SDS-001",
            "content": {
                "raw_markdown": content,  # NOTE iter 8: contient du HTML, pas du Markdown
                "raw_html": content,       # alias semantique correct
                "word_count": len(content.split()),
                "sections_count": 12,      # 12 sections DB-driven
            },
            "metadata": {
                "tokens_used": 0,
                "cost_usd": 0.0,
                "model": "build_sds (DB-driven, no LLM)",
                "provider": "local",
                "execution_time_seconds": round(execution_time, 2),
                "content_length": len(content),
                "generated_at": timestamp,
                "rendering_engine": "jinja2_partials_v1",
            }
        }

    # ------------------------------------------------------------------
    # LLM / RAG / Logger helpers
    # ------------------------------------------------------------------
    def _call_llm(
        self,
        prompt: str,
        system_prompt: str = "",
        max_tokens: int = 16000,
        temperature: float = 0.3,
        execution_id: int = 0,
    ) -> tuple:
        """
        Call LLM service with fallback to direct Anthropic API.

        Returns:
            (content, tokens_used, input_tokens, model_used, provider_used, cost_usd)
        """
        if LLM_SERVICE_AVAILABLE:
            response = generate_llm_response(
                prompt=prompt,
                agent_type="research_analyst",
                system_prompt=system_prompt,
                max_tokens=max_tokens,
                temperature=temperature,
                execution_id=execution_id
            )
            exiger_reponse(response, "emma")  # F1 : un appel en échec n'est jamais un livrable vide
            content = response.get("content", "")
            tokens_used = response.get("tokens_used", 0)
            input_tokens = response.get("input_tokens", 0)
            model_used = response.get("model", "")
            provider_used = response.get("provider", "")
            cost_usd = response.get("cost_usd", 0.0)
            self._total_cost += cost_usd
            logger.info(f"Using {provider_used} / {model_used} (cost: ${cost_usd:.4f})")
            return content, tokens_used, input_tokens, model_used, provider_used, cost_usd

        # Fallback to direct Anthropic
        logger.info("Calling Anthropic API directly...")
        from anthropic import Anthropic
        api_key = os.environ.get('ANTHROPIC_API_KEY')
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY not set")

        client = Anthropic(api_key=api_key)
        response = client.messages.create(
            model=os.environ.get("ANTHROPIC_FALLBACK_MODEL", "claude-sonnet-4-5-20250929"),
            max_tokens=max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": prompt}]
        )
        content = response.content[0].text
        tokens_used = response.usage.input_tokens + response.usage.output_tokens
        input_tokens = response.usage.input_tokens
        fallback_model = os.environ.get("ANTHROPIC_FALLBACK_MODEL", "claude-sonnet-4-5-20250929")
        # COST-001: fallback path doesn't compute cost_usd (Anthropic SDK direct,
        # no router pricing). Caller should track via tokens if needed.
        return content, tokens_used, input_tokens, fallback_model, "anthropic", 0.0

    def _log_interaction(
        self,
        mode: str,
        prompt: str,
        content: str,
        execution_id: int,
        input_tokens: int = 0,
        tokens_used: int = 0,
        model_used: str = "",
        provider_used: str = "",
        execution_time: float = 0.0,
    ) -> None:
        """Log LLM interaction for debugging (INFRA-002)."""
        if not LLM_LOGGER_AVAILABLE:
            return
        try:
            log_llm_interaction(
                agent_id="emma",
                prompt=prompt,
                response=content,
                execution_id=execution_id,
                task_id=None,
                agent_mode=mode,
                rag_context=None,
                previous_feedback=None,
                parsed_files=None,
                tokens_input=input_tokens,
                tokens_total=tokens_used,  # F1.6 : total entrée+sortie, le logger en déduit la sortie
                model=model_used,
                provider=provider_used,
                execution_time_seconds=round(execution_time, 2),
                success=True,
                error_message=None
            )
            logger.info("LLM interaction logged")
        except Exception as e:
            logger.warning(f"Failed to log LLM interaction: {e}")


# ============================================================================
# CLI MODE - Backward compatible subprocess entry point
# ============================================================================

if __name__ == "__main__":
    import sys
    import argparse
    from pathlib import Path

    # Add backend root to sys.path for CLI mode
    _backend_root = str(Path(__file__).resolve().parent.parent.parent)
    if _backend_root not in sys.path:
        sys.path.insert(0, _backend_root)

    parser = argparse.ArgumentParser(description='Emma - Research Analyst Agent')
    parser.add_argument('--mode', required=True,
                        choices=['analyze', 'validate', 'write_sds'],
                        help='Operation mode')
    parser.add_argument('--input', required=True, help='Input JSON file')
    parser.add_argument('--output', required=True, help='Output JSON file')
    parser.add_argument('--execution-id', type=int, default=0)
    parser.add_argument('--project-id', type=int, default=0)
    parser.add_argument('--use-rag', action='store_true', default=True)

    args = parser.parse_args()

    try:
        # Read input
        logger.info("Reading input from %s...", args.input)
        with open(args.input, 'r', encoding='utf-8') as f:
            input_content = f.read()

        # Use agent class
        agent = ResearchAnalystAgent()
        task_data = {
            "mode": args.mode,
            "input_content": input_content,
            "execution_id": args.execution_id,
            "project_id": args.project_id,
        }
        result = agent.run(task_data)

        # Save output
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        with open(args.output, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

        logger.info("SUCCESS: Output saved to %s", args.output)
        print(json.dumps(result, indent=2, ensure_ascii=False))

        sys.exit(0)

    except Exception as e:
        logger.error("ERROR: %s", str(e), exc_info=True)
        sys.exit(1)
