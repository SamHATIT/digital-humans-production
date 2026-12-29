#!/usr/bin/env python3
"""
Salesforce Solution Architect (Marcus) Agent - Refactored Version
4 distinct modes:
1. design: UC/UC Digest -> Architecture globale (ARCH-001)
2. as_is: SFDX metadata -> Resume structure (ASIS-001)
3. gap: ARCH + ASIS + UC context -> Deltas (GAP-001)
4. wbs: GAP -> Taches + Planning (WBS-001)

EMMA INTEGRATION (v2.5):
- design mode: Accepts uc_digest from Emma for richer context
- gap mode: Uses UC context from digest or raw UCs
- Fallback: If no uc_digest, uses raw UCs (old behavior)

P3 Refactoring: Transformed from subprocess-only script to importable class.
Can be used via direct import (SolutionArchitectAgent.run()) or CLI.

Module-level prompt functions (get_design_prompt, get_as_is_prompt, get_gap_prompt,
get_wbs_prompt, get_fix_gaps_prompt) are preserved for direct import by tests.
"""

import os
import re
import time
import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional

from app.services.retour_client import ajouter_retour_client  # UI lot A / A3
from app.services import troncature, wbs_decoupe, wbs_ecarts  # Mission F1 — F1.1(a)
from app.services import controle_coherence  # S2
from app.services import inventaire_org, mise_en_production, langue_reponse, wbs_dependances
from app.services import wbs_par_destinataire  # Mission WBS (07/12) — passes transverses
from app.services import parallele  # Mission parallélisme SDS (09/12) — lots de conception en parallèle
from app.services import entree_bornee  # Mission F1 — F1.2
logger = logging.getLogger(__name__)

# LLM imports
try:
    from app.services.llm_service import generate_llm_response, LLMProvider, exiger_reponse
    from app.services.llm_router_service import MARQUEUR_CACHE
    LLM_SERVICE_AVAILABLE = True
except ImportError:
    LLM_SERVICE_AVAILABLE = False
    MARQUEUR_CACHE = ""  # sans le routeur, pas de cache : rien a marquer
# P10 — héritage BaseAgent (factorisation init/cost/logging)
try:
    from agents.base import BaseAgent
except ImportError:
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

# JSON Cleaner for robust parsing (added 2025-12-22)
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
# PROMPT 1: SOLUTION DESIGN (UC -> Architecture)
# ============================================================================
def get_design_prompt(use_cases: list, project_summary: str, rag_context: str = "", uc_digest: dict = None, coverage_gaps: list = None, uncovered_use_cases: list = None, revision_request: str = None, previous_design: dict = None, design_focus: str = None, data_model_context: dict = None, client_brief: str = "", as_is: dict = None) -> str:
    """
    Generate design prompt with UC Digest (from Emma) or raw UCs as fallback.
    UC Digest provides pre-analyzed, structured information about ALL use cases.

    Revision mode: If coverage_gaps provided, this is a revision request to address gaps.
    """

    # REVISION MODE: Add coverage gaps context if this is a revision request
    revision_context = ""
    if revision_request and coverage_gaps:
        revision_context = f"""
## REVISION REQUEST

{revision_request}

### Coverage Gaps to Address
The following gaps were identified by Emma (Research Analyst) and MUST be addressed in this revision:

"""
        for i, gap in enumerate(coverage_gaps[:10], 1):
            if isinstance(gap, dict):
                category = gap.get('category', 'Gap')
                description = gap.get('description', str(gap))
                fix_instruction = gap.get('fix_instruction', '')
                severity = gap.get('severity', '')
                uc_refs = gap.get('uc_refs', [])

                revision_context += f"{i}. **[{severity.upper()}] {category}**: {description}\n"
                if uc_refs:
                    revision_context += f"   - UCs affected: {', '.join(str(r) for r in uc_refs)}\n"
                if fix_instruction:
                    revision_context += f"   - **FIX**: {fix_instruction}\n"
                revision_context += "\n"
            else:
                revision_context += f"{i}. {gap}\n"

        if uncovered_use_cases:
            revision_context += f"\n### Uncovered Use Cases ({len(uncovered_use_cases)})\n"
            for uc in uncovered_use_cases[:5]:
                if isinstance(uc, dict):
                    uc_id = uc.get('id', 'UC')
                    uc_title = uc.get('title', str(uc))
                    uc_reason = uc.get('reason', '')
                    uc_fix = uc.get('fix_instruction', '')
                    revision_context += f"- **{uc_id}**: {uc_title}\n"
                    if uc_reason:
                        revision_context += f"  Reason: {uc_reason}\n"
                    if uc_fix:
                        revision_context += f"  **FIX**: {uc_fix}\n"
                else:
                    revision_context += f"- {uc}\n"
            if len(uncovered_use_cases) > 5:
                revision_context += f"- ... and {len(uncovered_use_cases) - 5} more\n"

        revision_context += "\n**CRITICAL**: For each gap above with a FIX instruction, apply it EXACTLY as specified. Add the described component to the correct section of your JSON.\n\n"

        # ARCH-001: Inject previous design so Marcus revises instead of regenerating
        if previous_design:
            import json
            prev_json = json.dumps(previous_design, indent=2, ensure_ascii=False)
            # Truncate if very large (keep first 40K chars ~ 10K tokens)
            if len(prev_json) > 40000:
                prev_json = prev_json[:40000] + "\n... [truncated]"
            revision_context += f"""## YOUR PREVIOUS DESIGN (REVISE, do NOT regenerate from scratch)

```json
{prev_json}
```

CRITICAL: The JSON above is your previous output. UPDATE it by adding/fixing the elements listed in Coverage Gaps.
Do NOT discard existing content — KEEP everything that was correct and ADD what is missing.

"""

    # TRUNC-001: Design focus — split large designs into 2 calls
    focus_instruction = ""
    if design_focus == "core":
        focus_instruction = """
## DESIGN FOCUS: CORE ARCHITECTURE ONLY

Generate ONLY the following sections with full detail:
- data_model (standard_objects, custom_objects, relationships, erd_mermaid)
- security_model (profiles, permission_sets, sharing_rules, owd, data_protection, authentication)
- queues
- reporting (reports, dashboards)

Set these sections to EMPTY objects/arrays (they will be generated in a second pass):
- automation_design: {}
- integration_points: []
- ui_components: {}
- uc_traceability: {}
- technical_considerations: []
- risks: []

This lets you use your FULL token budget for data model and security detail.

"""
    elif design_focus in ("technical", "technical_automation", "technical_interfaces"):
        import json as _json
        # F1.2 : plus de coupe muette à 30 000 caractères ; borne déclarée.
        dm_json = entree_bornee.borner(_json.dumps(data_model_context, indent=2, ensure_ascii=False),
                                       250_000, "existing data model") if data_model_context else "{}"
        focus_instruction = f"""
## DESIGN FOCUS: TECHNICAL ARCHITECTURE ONLY

The DATA MODEL and SECURITY MODEL are already designed (see below). Reference them for consistency.

### EXISTING DATA MODEL (DO NOT REGENERATE)
```json
{dm_json}
```

Generate ONLY the following sections with full detail:
- automation_design (flows with elements array, apex_triggers, scheduled_jobs, platform_events)
- integration_points (with auth, endpoint_spec, error_handling)
- ui_components (lightning_apps, lightning_pages, lwc_components with api_properties/wire_adapters, quick_actions)
- uc_traceability (map EVERY UC to implementing components)
- technical_considerations
- risks

Set these sections to EMPTY (they are already generated):
- data_model: {{}}
- security_model: {{}}
- queues: []
- reporting: {{}}

"""
        # S3 : la partie technique d'un gros projet dépasse la sortie d'un appel ; elle part en deux.
        if design_focus == "technical_automation":
            focus_instruction += (
                "\n## THIS CALL: AUTOMATION ONLY — OVERRIDES THE LIST ABOVE\n"
                "Generate ONLY automation_design, in full. Leave integration_points, ui_components, uc_traceability, "
                "technical_considerations and risks EMPTY: a second call produces them.\n\n")
        elif design_focus == "technical_interfaces":
            focus_instruction += (
                "\n## THIS CALL: EVERYTHING EXCEPT AUTOMATION — OVERRIDES THE LIST ABOVE\n"
                "automation_design is ALREADY designed (see the existing design above): leave it EMPTY and reuse its "
                "exact component names. Generate ONLY integration_points, ui_components, uc_traceability (EVERY UC), "
                "technical_considerations and risks.\n\n")
    if focus_instruction:
        revision_context = focus_instruction + revision_context

        # EMMA INTEGRATION: Use UC Digest if available (preferred)
    if uc_digest and uc_digest.get('by_requirement'):
        uc_text = "\n## ANALYZED USE CASE DIGEST (from Emma)\n"
        uc_text += "This digest contains pre-analyzed information from ALL Use Cases, grouped by Business Requirement.\n"

        for br_id, br_data in uc_digest.get('by_requirement', {}).items():
            uc_text += f"\n### {br_id}: {br_data.get('title', 'Untitled')}\n"
            uc_text += f"- **UC Count**: {br_data.get('uc_count', 0)}\n"

            # SF Objects
            sf_objects = br_data.get('sf_objects', [])
            if sf_objects:
                uc_text += f"- **Salesforce Objects**: {', '.join(sf_objects)}\n"

            # SF Fields by Object
            sf_fields = br_data.get('sf_fields', {})
            if sf_fields:
                uc_text += "- **Fields by Object**:\n"
                for obj, fields in sf_fields.items():
                    uc_text += f"  - {obj}: {', '.join(fields[:10])}{'...' if len(fields) > 10 else ''}\n"

            # Automations
            automations = br_data.get('automations', [])
            if automations:
                uc_text += "- **Automations**:\n"
                for auto in automations[:5]:
                    uc_text += f"  - {auto.get('type', 'Unknown')}: {auto.get('purpose', '')}\n"

            # UI Components
            ui_components = br_data.get('ui_components', [])
            if ui_components:
                uc_text += f"- **UI Components**: {', '.join(ui_components[:5])}\n"

            # Key Acceptance Criteria
            criteria = br_data.get('key_acceptance_criteria', [])
            if criteria:
                uc_text += "- **Key Acceptance Criteria**:\n"
                for c in criteria[:3]:
                    uc_text += f"  - {c}\n"

        # Cross-cutting concerns
        cross_cutting = uc_digest.get('cross_cutting_concerns', {})
        if cross_cutting:
            uc_text += "\n### Cross-Cutting Concerns\n"
            shared = cross_cutting.get('shared_objects', [])
            if shared:
                # Handle both string list and dict list formats
                if isinstance(shared[0], dict):
                    shared_names = [s.get('object', str(s)) for s in shared]
                    uc_text += f"- **Shared Objects**: {', '.join(shared_names)}\n"
                    for s in shared[:3]:
                        uc_text += f"  - {s.get('object', 'Unknown')}: {s.get('usage', '')[:100]}\n"
                else:
                    uc_text += f"- **Shared Objects**: {', '.join(shared)}\n"
            integrations = cross_cutting.get('integration_points', [])
            if integrations:
                if isinstance(integrations[0], dict):
                    int_names = [i.get('name', str(i)) for i in integrations]
                    uc_text += f"- **Integration Points**: {', '.join(int_names)}\n"
                else:
                    uc_text += f"- **Integration Points**: {', '.join(integrations)}\n"

        # Recommendations from Emma
        recommendations = uc_digest.get('recommendations', [])
        if recommendations:
            uc_text += "\n### Emma's Recommendations for Architecture\n"
            for rec in recommendations[:5]:
                uc_text += f"- {rec}\n"
    else:
        # FALLBACK: Use raw Use Cases (old behavior, limited to 15)
        uc_text = ""
        # F1.2 : plus de coupe muette à 15 ; au-delà de 80, les omis sont nommés.
        ucs_gardes, note_omis = entree_bornee.liste_bornee(use_cases, 80, "use cases")
        if note_omis:
            uc_text += note_omis + "\n"
        for uc in ucs_gardes:
            uc_text += f"\n**{uc.get('id', 'UC-XXX')}: {uc.get('title', 'Untitled')}**\n"
            uc_text += f"- Actor: {uc.get('actor', 'User')}\n"
            sf = uc.get('salesforce_components', {})
            if sf:
                uc_text += f"- Objects: {', '.join(sf.get('objects', []))}\n"
                uc_text += f"- Automation: {', '.join(sf.get('automation', []))}\n"

    rag_section = f"\n## SALESFORCE BEST PRACTICES (RAG)\n{rag_context}\n---\n" if rag_context else ""

    # FEAT-CONSTRAINTS-TO-MARCUS : brief brut verbatim — porte les contraintes
    # et impératifs (ex: "Solution avec Agentforce") que l'extraction de Sophie
    # ne propage pas. L'architecte DOIT les respecter.
    brief_section = ""
    if client_brief and client_brief.strip():
        brief_section = (
            "\n## ORIGINAL CLIENT BRIEF (verbatim)\n"
            "You MUST honor every constraint, mandated tool/product and imperative "
            "stated below. If the brief names a specific Salesforce product or approach "
            "(e.g. Agentforce, Einstein, a given integration), the architecture MUST use it "
            "and the design must reflect it explicitly.\n\n"
            + client_brief.strip() + "\n---\n"
        )

    # 29/12/2026 (206) : l'état des lieux était calculé puis ignoré ici ; Marcus concevait sans connaître l'org.
    brief_section += inventaire_org.section_conception(as_is)

    # Try external prompt first
    return PROMPT_SERVICE.render("marcus_architect", "design", {
        "revision_context": revision_context,
        "project_summary": project_summary,
        "brief_section": brief_section,
        "uc_text": uc_text,
        "rag_section": rag_section,
    })


# ============================================================================
# PROMPT 2: AS-IS ANALYSIS (SFDX -> Summary)
# ============================================================================
#: Plafond du contexte d'org transmis a Marcus (caracteres). Etait 15 000.
LIMITE_METADONNEES_AS_IS = 60000

#: Ordre de transmission : ce qui decrit l'existant d'abord, le reste ensuite.
_ORDRE_METADONNEES = ("org_info", "inventaire", "objects", "object_fields", "installed_packages", "limits")


def preparer_metadonnees_as_is(sfdx_metadata: str) -> str:
    """Rend le contexte d'org lisible par Marcus, sans perte silencieuse.

    05/11/2026 (smoke exec 181) : le JSON brut commencait par `metadata_types`
    (43 Ko : le catalogue des TYPES de metadonnees que l'org supporte), puis
    etait coupe a 15 000 caracteres. Les champs existants (`object_fields`)
    n'arrivaient jamais a Marcus : sur sandbox-build, il a conclu « 0 champ
    personnalise, non inventorie » alors que Score_Qualification__c et huit
    autres y etaient. Le catalogue est remplace par son effectif, l'existant
    passe en tete, et toute coupe restante est dite dans le texte.
    """
    try:
        donnees = json.loads(sfdx_metadata)
    except (TypeError, ValueError):
        donnees = None
    if isinstance(donnees, dict):
        brut = donnees.get("full_metadata") if isinstance(donnees.get("full_metadata"), dict) else donnees
        compact = {k: brut[k] for k in _ORDRE_METADONNEES if k in brut}
        if isinstance(brut.get("metadata_types"), list):
            compact["metadata_types_count"] = len(brut["metadata_types"])
        if isinstance(brut.get("objects"), list):
            # S5 (23/12/2026) : une org a environ 1 700 objets standard (45 Ko de noms) ; ils pousseraient
            # les champs existants hors du plafond. Les objets personnalisés sont nommés, le reste compté.
            noms = [o for o in brut["objects"] if isinstance(o, str)]
            perso = [o for o in noms if o.lower().endswith(("__c", "__mdt", "__e", "__x", "__b"))]
            compact["objects"] = {"custom": perso, "standard_count": len(noms) - len(perso)}
        for k, v in brut.items():
            if k not in compact and k != "metadata_types":
                compact[k] = v
        texte = json.dumps(compact, ensure_ascii=False)
    else:
        texte = sfdx_metadata or ""
    if len(texte) > LIMITE_METADONNEES_AS_IS:
        omis = len(texte) - LIMITE_METADONNEES_AS_IS
        logger.warning("[Marcus as_is] contexte d'org tronque : %d caracteres omis", omis)
        texte = (texte[:LIMITE_METADONNEES_AS_IS]
                 + f"\n[TRONQUE : {omis} caracteres omis — inventaire incomplet, le signaler]")
    return texte


def get_as_is_prompt(sfdx_metadata: str) -> str:
    return PROMPT_SERVICE.render("marcus_architect", "as_is", {
        "sfdx_metadata": preparer_metadonnees_as_is(sfdx_metadata),
    })


# ============================================================================
# PROMPT 3: GAP ANALYSIS (SOLUTION DESIGN + ASIS -> Implementation Gaps)
# ============================================================================
def get_gap_prompt(solution_design: str, asis_summary: str, uc_context: str = "") -> str:
    """
    Generate gap analysis comparing Solution Design (target) vs As-Is (current).
    UPDATED: Added agent table, uc_refs requirement, UI component emphasis.
    """
    uc_section = ""
    if uc_context:
        uc_section = f"""
## USE CASE REQUIREMENTS (from Emma's Analysis)
{uc_context}

"""

    # ADDED (19/12/2025): Include Solution Design as the TARGET architecture
    design_section = ""
    if solution_design and solution_design.strip() != "{{}}":
        design_section = f"""
## TARGET ARCHITECTURE (Solution Design - ARCH-001)
This is the validated architecture we need to implement.
Identify gaps between Current State and this Target.
Use the EXACT object and component names from this design.

{solution_design}

"""

    return PROMPT_SERVICE.render("marcus_architect", "gap", {
        "design_section": design_section,
        "uc_section": uc_section,
        "asis_summary": asis_summary,
    })


# ============================================================================
# PROMPT 4: WBS (GAP -> Tasks + Planning)
# ============================================================================
def _cumuler(cumul: dict, tokens_used, input_tokens, cost_usd, model_used, provider_used) -> None:
    """Ajoute un appel du WBS au cumul. Un cumul de lot (`{"appels": []}`, mission parallélisme
    SDS du 09/12) note l'appel pour qu'il soit rejoué dans l'ordre des lots sur le cumul global."""
    if "appels" in cumul:
        cumul["appels"].append((tokens_used, input_tokens, cost_usd, model_used, provider_used))
        return
    cumul["tokens_used"] += tokens_used or 0
    cumul["input_tokens"] += input_tokens or 0
    cumul["cost_usd"] += cost_usd or 0.0
    cumul["model"], cumul["provider"] = model_used, provider_used


def _variables_wbs(gap_analysis: str, project_constraints: str = "", architecture_context: str = "") -> dict:
    return {
        "gap_analysis": gap_analysis,
        "project_constraints": project_constraints if project_constraints else "Standard Salesforce implementation timeline",
        "architecture_context": architecture_context if architecture_context else "No architecture provided — use gap descriptions for implementation details.",
    }


def get_wbs_prompt(gap_analysis: str, project_constraints: str = "", architecture_context: str = "") -> str:
    return PROMPT_SERVICE.render("marcus_architect", "wbs",
                                 _variables_wbs(gap_analysis, project_constraints, architecture_context))


# Suite parallélisme SDS (09/12/2026, soir — décision de Sam) : blocs du gabarit `wbs`, pour mettre
# en tête des prompts de LOT ce qui ne dépend pas du lot (partie commune mise en cache). Chaque bloc
# s'ouvre sur un titre du gabarit ; mis bout à bout dans cet ordre, ils redonnent get_wbs_prompt à
# l'octet (vérifié à chaque appel). Les passes et le WBS d'un seul tenant gardent get_wbs_prompt.
_BLOCS_GABARIT_WBS = (
    ("entete", None),
    ("gaps", "## GAP ANALYSIS"),
    ("architecture", "## ARCHITECTURE REFERENCE"),
    ("contraintes", "## PROJECT CONSTRAINTS"),
    ("format_regles", "## OUTPUT FORMAT"),
    ("generer", "**Generate the WBS now"),
)
_SENTINELLES_WBS = {"gap_analysis": "\x00DH_GAPS\x00", "architecture_context": "\x00DH_ARCH\x00",
                    "project_constraints": "\x00DH_CONTRAINTES\x00"}


def blocs_gabarit_wbs(gap_analysis: str, project_constraints: str = "",
                      architecture_context: str = "") -> Dict[str, str]:
    """Le prompt `wbs` découpé en blocs nommés (voir _BLOCS_GABARIT_WBS), même contenu.

    Le découpage se fait sur le GABARIT (variables remplacées par des sentinelles), jamais sur le
    prompt rendu : un titre cité dans un écart ou dans l'architecture ne peut pas le fausser.
    Gabarit dont un titre manque ou se répète, ou blocs qui ne redonnent pas get_wbs_prompt à
    l'octet : ValueError (aucun prompt réordonné approximatif n'est envoyé, règle 6)."""
    gabarit = PROMPT_SERVICE.render("marcus_architect", "wbs", _SENTINELLES_WBS)
    bornes = []
    for nom, titre in _BLOCS_GABARIT_WBS:
        if titre is None:
            bornes.append(0)
            continue
        if gabarit.count(titre) != 1:
            raise ValueError(f"gabarit marcus_architect/wbs : titre {titre!r} absent ou répété")
        bornes.append(gabarit.index(titre))
    if bornes != sorted(bornes):
        raise ValueError("gabarit marcus_architect/wbs : titres dans un ordre inattendu")
    bornes.append(len(gabarit))
    valeurs = _variables_wbs(gap_analysis, project_constraints, architecture_context)
    blocs = {}
    for (nom, _), a, b in zip(_BLOCS_GABARIT_WBS, bornes, bornes[1:]):
        morceau = gabarit[a:b]
        for var, sentinelle in _SENTINELLES_WBS.items():
            if morceau.count(sentinelle) > 1:
                raise ValueError(f"gabarit marcus_architect/wbs : ${var} répétée")
            morceau = morceau.replace(sentinelle, valeurs[var])
        blocs[nom] = morceau
    if "".join(blocs.values()) != get_wbs_prompt(gap_analysis, project_constraints, architecture_context):
        raise ValueError("gabarit marcus_architect/wbs : les blocs ne redonnent pas le prompt à l'octet")
    return blocs


# WBS en passes par destinataire (decision de Sam du 28/11/2026).
# ============================================================================
# MODE FIX_GAPS - Revision de solution pour corriger les gaps de couverture
# ============================================================================

def get_fix_gaps_prompt(current_solution: dict, coverage_gaps: list, uncovered_use_cases: list = None, iteration: int = 1, previous_score: float = 0) -> str:
    """
    Generate prompt for fix_gaps mode.

    This mode receives the current solution and coverage gaps from Emma validate,
    and produces an improved solution that addresses the gaps.
    Uses Emma's actionable fix_instructions for precise, incremental revision.
    """

    # Format current solution — keep enough context for Marcus to revise in-place
    solution_json = json.dumps(current_solution, indent=2, ensure_ascii=False)

    # Format gaps — use Emma's fix_instruction format (not legacy element_type)
    gaps_text = ""
    for i, gap in enumerate(coverage_gaps[:30], 1):
        if isinstance(gap, dict):
            gap_id = gap.get('id', f'GAP-{i:03d}')
            severity = gap.get('severity', 'medium')
            category = gap.get('category', 'unknown')
            what_missing = gap.get('what_is_missing', gap.get('gap', gap.get('description', str(gap))))
            fix = gap.get('fix_instruction', {})
            fix_text = ""
            if isinstance(fix, dict):
                action = fix.get('action', '')
                target = fix.get('target', '')
                details = fix.get('details', '')
                fix_text = f" → FIX: {action} {target}. {details}".strip()
            elif isinstance(fix, str) and fix:
                fix_text = f" → FIX: {fix}"
            gaps_text += f"{i}. [{severity.upper()}] [{category}] {gap_id}: {what_missing}{fix_text}\n"
        else:
            gaps_text += f"{i}. {gap}\n"

    if len(coverage_gaps) > 30:
        gaps_text += f"\n... and {len(coverage_gaps) - 30} more gaps\n"

    # Format uncovered UCs
    uncovered_text = ""
    if uncovered_use_cases:
        # F1.2 : plus de coupe à 15 ; au-delà de 80, les omis sont nommés.
        gardes, note_omis = entree_bornee.liste_bornee(uncovered_use_cases, 80, "uncovered use cases")
        for uc in gardes:
            if isinstance(uc, dict):
                uncovered_text += f"- {uc.get('id', 'UC')}: {uc.get('title', str(uc))}\n"
            else:
                uncovered_text += f"- {uc}\n"
        if note_omis:
            uncovered_text += note_omis + "\n"

    return PROMPT_SERVICE.render("marcus_architect", "fix_gaps", {
        "iteration": str(iteration),
        "solution_json": entree_bornee.borner(solution_json, 600_000, "current solution"),  # F1.2
        "gap_count": str(len(coverage_gaps)),
        "gaps_text": gaps_text,
        "uncovered_text": uncovered_text if uncovered_text else "None specified",
        "next_iteration": str(iteration + 1),
        "previous_score": str(round(previous_score, 1)),
    })


# ============================================================================
# JSON PARSING HELPER
# ============================================================================
def _parse_json_content(content: str) -> dict:
    """Parse JSON from LLM response using robust cleaner with fallback."""
    if JSON_CLEANER_AVAILABLE:
        parsed_content, parse_error = clean_llm_json_response(content)
        if parsed_content is not None:
            logger.info("JSON parsed successfully (via cleaner)")
            return parsed_content
        else:
            logger.warning(f"JSON parse error: {parse_error}")
            logger.debug(f"Content preview: {content[:200]}...")

    # Fallback to basic parsing
    try:
        clean_content = content.strip()
        if clean_content.startswith('```'):
            clean_content = re.sub(r'^```(?:json)?\s*', '', clean_content)
            clean_content = re.sub(r'```\s*$', '', clean_content)
        parsed = json.loads(clean_content.strip())
        logger.info("JSON parsed successfully (basic)")
        return parsed
    except json.JSONDecodeError as e:
        logger.warning(f"JSON parse error (basic): {e}")
        return {"raw": content, "parse_error": str(e)}


# ============================================================================
# MODE: PATCH — Apply targeted fixes to one architecture section
# ============================================================================
def get_patch_prompt(section_key: str, current_section: dict, fix_instructions: list) -> str:
    """Build patch prompt for a single architecture section. YAML only, no fallback."""
    current_json = json.dumps(current_section, indent=2, ensure_ascii=False)

    # Format fix instructions
    fix_text = ""
    for i, gap in enumerate(fix_instructions, 1):
        fix_text += f"\n### Fix {i}: {gap.get('what_is_missing', 'Gap')}\n"
        fi = gap.get('fix_instruction', {})
        if isinstance(fi, dict):
            action = fi.get('action', 'ADD')
            fi_content = fi.get('content', {})
            fix_text += f"- **Action**: {action}\n"
            fix_text += f"- **Content to add**:\n```json\n{json.dumps(fi_content, indent=2, ensure_ascii=False)}\n```\n"
            uc_refs = fi.get('uc_refs', [])
            if uc_refs:
                fix_text += f"- **Required by**: {', '.join(uc_refs)}\n"
        else:
            fix_text += f"- {fi}\n"

    return PROMPT_SERVICE.render("marcus_architect", "patch", {
        "section_key": section_key,
        "current_section_json": current_json,
        "fix_instructions_text": fix_text,
    })


# ============================================================================
# SOLUTION ARCHITECT AGENT CLASS -- Importable + CLI compatible
# ============================================================================
class SolutionArchitectAgent(BaseAgent):
    """
    Marcus (Solution Architect) Agent - 6 modes (design, as_is, gap, wbs, fix_gaps, patch).

    P3 refactoring: importable class replacing subprocess-only script.
    Used by agent_executor.py for direct invocation (no subprocess overhead).

    Modes:
        - design: UC/UC Digest -> Architecture globale (ARCH-001)
        - as_is: SFDX metadata -> Resume structure (ASIS-001)
        - gap: ARCH + ASIS + UC context -> Deltas (GAP-001)
        - wbs: GAP -> Taches + Planning (WBS-001)
        - fix_gaps: Revise solution to address coverage gaps

    Usage (import):
        agent = SolutionArchitectAgent()
        result = agent.run({"mode": "design", "input_content": '{"use_cases": [...], "project_summary": "..."}'})

    Usage (CLI):
        python salesforce_solution_architect.py --mode design --input input.json --output output.json

    Note: Module-level prompt functions (get_design_prompt, get_as_is_prompt,
    get_gap_prompt, get_wbs_prompt, get_fix_gaps_prompt) are preserved for
    direct import by tests.
    """

    # P10 : identité (single source of truth)
    agent_id = 'marcus'
    agent_type = 'architect'
    display_name = 'Marcus (Solution Architect)'

    VALID_MODES = ("design", "as_is", "gap", "wbs", "fix_gaps", "patch", "answer_question")

    def run(self, task_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main entry point. Executes the agent and returns structured result.

        Args:
            task_data: dict with keys:
                - mode: one of VALID_MODES
                - input_content: JSON string with mode-specific data
                - execution_id: int (optional, default 0)
                - project_id: int (optional, default 0)

        Returns:
            dict with agent output including "success" key.
        """
        mode = task_data.get("mode", "design")
        input_content = task_data.get("input_content", "")
        # UI lot A / A3 — retour du client a relire (pose par l'orchestrateur).
        self._retour_client = task_data.get("retour_client")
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

            return self._execute(mode, input_data, execution_id, project_id)
        except Exception as e:
            logger.error(f"SolutionArchitectAgent error in mode '{mode}': {e}", exc_info=True)
            # G2 : l'arrêt est nommé (ex. WbsIncompletError), pas seulement décrit.
            return {"success": False, "error": f"{type(e).__name__}: {e}"}

    def _execute(
        self,
        mode: str,
        input_data: dict,
        execution_id: int,
        project_id: int,
    ) -> Dict[str, Any]:
        """Core execution logic for all modes."""
        start_time = time.time()

        # F1.1(a) : avec une conception, le WBS est produit par lots puis contrôlé.
        if mode == 'wbs' and input_data.get('architecture'):
            return self._executer_wbs_par_lots(input_data, execution_id, project_id)

        # F4.1 : réponse à la question d'un autre agent (par l'orchestrateur), sortie courte.
        if mode == 'answer_question':
            return self._repondre_question(input_data, execution_id, project_id)

        # Get RAG context for design mode
        rag_context = ""
        if mode == 'design' and RAG_AVAILABLE:
            rag_context = self._get_rag_context(input_data, project_id=project_id)

        # Build prompt based on mode
        prompt, deliverable_type, artifact_prefix = self._build_prompt(mode, input_data, rag_context)

        prompt = ajouter_retour_client(prompt, getattr(self, "_retour_client", None))
        system_prompt = f"You are Marcus, a Salesforce CTA. Generate {deliverable_type}. Output ONLY valid JSON."

        logger.info(f"Mode: {mode}, prompt size: {len(prompt)} characters")

        # Call LLM
        # V4: design/wbs/fix_gaps need more tokens for enriched output
        # Atelier 28/11 (exec. 19, Opus 5.5) : les 2 appels « design » etaient coupes a 64 000 jetons
        # (STREAM-001), conception tronquee → couverture Emma 77,1. Opus / Sonnet 5.5 acceptent
        # 128 000 jetons de sortie (GET /v1/models) ; le streaming evite le delai non-streaming.
        max_out = 128000 if mode in ('design', 'wbs', 'fix_gaps', 'gap', 'patch') else 16000
        content, tokens_used, input_tokens, model_used, provider_used, cost_usd = self._call_llm(
            prompt, system_prompt, max_tokens=max_out, temperature=0.4,
            execution_id=execution_id,
        )

        execution_time = time.time() - start_time
        logger.info(f"Generated {len(content)} chars in {execution_time:.1f}s, tokens={tokens_used}")

        # Log LLM interaction
        self._log_interaction(
            mode=mode,
            prompt=prompt,
            content=content,
            execution_id=execution_id,
            input_tokens=input_tokens,
            tokens_used=tokens_used,
            model_used=model_used,
            provider_used=provider_used,
            execution_time=execution_time,
            rag_context=rag_context,
        )

        # Parse JSON output
        parsed_content = _parse_json_content(content)

        return {
            "success": True,
            "agent_id": "architect",
            "agent_name": "Marcus (Solution Architect)",
            "mode": mode,
            "execution_id": execution_id,
            "project_id": project_id,
            "deliverable_type": deliverable_type,
            "artifact_id": f"{artifact_prefix}-001",
            "content": parsed_content,
            "metadata": {
                "tokens_used": tokens_used,
                "cost_usd": cost_usd,
                "input_tokens": input_tokens,
                "model": model_used,
                "provider": provider_used,
                "execution_time_seconds": round(execution_time, 2),
                "content_length": len(content),
                "rag_used": bool(rag_context),
                "generated_at": datetime.now().isoformat()
            }
        }

    # ------------------------------------------------------------------
    # F4.1 — réponse à la question d'un autre agent
    # ------------------------------------------------------------------
    def _repondre_question(self, input_data: dict, execution_id: int, project_id: int) -> Dict[str, Any]:
        """Marcus répond d'après la conception reçue. La réponse ne prouve rien par elle-même :
        le demandeur vérifie chaque citation par script (règle F2.5)."""
        from app.services import couverture_typee, entree_bornee
        start_time = time.time()
        lignes = [" | ".join([str(e.get("id")), str(e.get("element_type")), str(e.get("element_value")),
                              ", ".join(e.get("uc_refs") or []) or "?"])
                  for e in input_data.get("ecarts") or [] if isinstance(e, dict)]
        conception = entree_bornee.borner(couverture_typee.texte_conception(input_data.get("conception") or {}),
                                          entree_bornee.LIMITE_EXPERT, "solution design")
        prompt = PROMPT_SERVICE.render("marcus_architect", "answer_question", {
            "demandeur": str(input_data.get("demandeur") or "un agent"),
            "question": str(input_data.get("question") or ""),
            "ecarts_text": "\n".join(lignes) if lignes else "None",
            "conception": conception,
        })
        prompt = ajouter_retour_client(prompt, getattr(self, "_retour_client", None))
        system_prompt = "You are Marcus, a Salesforce CTA, answering a colleague. Output ONLY valid JSON."
        content, tokens_used, input_tokens, model_used, provider_used, cost_usd = self._call_llm(
            prompt, system_prompt, max_tokens=16000, temperature=0.1, execution_id=execution_id)
        execution_time = time.time() - start_time
        self._log_interaction(mode="answer_question", prompt=prompt, content=content, execution_id=execution_id,
                              input_tokens=input_tokens, tokens_used=tokens_used, model_used=model_used,
                              provider_used=provider_used, execution_time=execution_time)
        return {
            "success": True, "agent_id": "architect", "agent_name": "Marcus (Solution Architect)",
            "mode": "answer_question", "execution_id": execution_id, "project_id": project_id,
            "deliverable_type": "reponse_question", "content": _parse_json_content(content),
            "metadata": {"tokens_used": tokens_used, "input_tokens": input_tokens, "cost_usd": cost_usd,
                         "model": model_used, "provider": provider_used,
                         "execution_time_seconds": round(execution_time, 2)},
        }

    # ------------------------------------------------------------------
    # F1.1(a) — WBS par lots de sections, contrôle de complétude par script
    # ------------------------------------------------------------------
    @staticmethod
    def _cause_partie(partie: Any, destinataire: Optional[str], plafond: Optional[int] = None,
                      lot: bool = False) -> Optional[str]:
        cause = wbs_decoupe.cause_illisible(partie)
        if cause is None and destinataire:
            cause = wbs_par_destinataire.cause_hors_passe(partie, destinataire, plafond)
        if cause is None and lot:
            # Complément Jordan (07/12) : un lot de conception ne crée pas de tâche Jordan.
            cause = wbs_par_destinataire.cause_jordan_dans_lot(partie)
        return cause

    def _lot_wbs_lisible(self, numero: str, prompt: str, execution_id: int, cumul: dict,
                         reprises: list, destinataire: Optional[str] = None,
                         plafond: Optional[int] = None, lot: bool = False, genre: str = "lot") -> dict:
        """UNE reprise par appel du WBS, quelle qu'en soit la cause, puis arrêt nommé
        (WbsIncompletError) :
        - G2 (06/12) : JSON illisible → redemandé avec la cause ;
        - mission WBS (07/12) : passe qui rend les tâches d'un autre destinataire, lot qui rend une
          tâche Jordan, passe Jordan au-delà du plafond → redemandé avec la cause ;
        - complément reprise (décision de Sam du 07/12) : sortie coupée à la limite → rejouée avec la
          MÊME entrée (Bolt s'emballe parfois ; rejouée seule, la passe Aisha finissait en 50-75 s).
          Une sortie coupée n'est jamais acceptée. Coupure rattrapée : rien ne remonte au registre
          de l'orchestrateur ; seconde coupure : les deux remontent (arrêt et alerte F1.1).
        """
        coupures: list = []
        partie, cause = self._tentative_wbs(numero, prompt, execution_id, cumul, genre, coupures,
                                            destinataire, plafond, lot)
        if cause is None:
            return partie
        logger.warning(f"[WBS] appel {numero} inutilisable ({cause}) : rejoué une fois")
        reprises.append({"lot": numero, "cause": cause})
        if coupures:
            reprise = prompt  # même entrée
        else:
            reprise = (f"{prompt}\n\n## YOUR PREVIOUS ANSWER FOR THIS LOT WAS ILLISIBLE (unusable)\n"
                       f"Cause: {cause}\nAnswer again for the same elements, with ONE complete and valid "
                       f"JSON object (the WBS schema above, with `phases`), and nothing else.")
        # Mode journalisé « wbs_lot_<numero>_r » : llm_interactions.agent_mode est un String(20).
        partie, cause2 = self._tentative_wbs(f"{numero}_r", reprise, execution_id, cumul, genre, coupures,
                                             destinataire, plafond, lot)
        if cause2 is not None:
            for info in coupures:   # coupure non rattrapée : l'orchestrateur arrête et alerte (F1.1)
                troncature.signaler(info)
            raise wbs_decoupe.WbsIncompletError(
                f"lot {numero} inutilisable deux fois ({cause} ; puis {cause2}) : le WBS n'est pas assemblé")
        return partie

    def _tentative_wbs(self, numero: str, prompt: str, execution_id: int, cumul: dict, genre: str,
                       coupures: list, destinataire: Optional[str], plafond: Optional[int],
                       lot: bool) -> tuple:
        """Une tentative, dans un registre de troncatures à elle. Rend (partie, cause | None)."""
        with troncature.registre() as reg:
            content = self._appel_lot_wbs(numero, prompt, execution_id, cumul, genre)
        if reg:
            coupures.extend(reg)
            return None, (f"sortie coupée à la limite de {self._plafonds_wbs[genre]} jetons "
                          f"(stop_reason={reg[0].get('stop_reason')})")
        partie = _parse_json_content(content)
        if lot:
            retirees = wbs_par_destinataire.retirer_jordan(partie)
            if retirees:
                logger.warning(f"[WBS] lot {numero} : {len(retirees)} tâche(s) de Jordan retirée(s), sa passe les produit : {retirees}")
                cumul.setdefault("jordan_retirees", []).append({"lot": numero, "taches": retirees})
        return partie, self._cause_partie(partie, destinataire, plafond, lot)

    def _appel_lot_wbs(self, numero: str, prompt: str, execution_id: int, cumul: dict,
                       genre: str = "lot") -> str:
        """Un appel du WBS, plafonné par `routage_par_tache.marcus/wbs.plafond_sortie[genre]`.
        Rend le texte brut ; la coupure est lue dans le registre de troncatures de l'appelant."""
        system_prompt = "You are Marcus, a Salesforce CTA. Generate work_breakdown_structure. Output ONLY valid JSON."
        debut = time.time()
        content, tokens_used, input_tokens, model_used, provider_used, cost_usd = self._call_llm(
            prompt, system_prompt, max_tokens=self._plafonds_wbs[genre], temperature=0.4,
            execution_id=execution_id, tache="wbs",
        )
        self._log_interaction(
            mode=f"wbs_lot_{numero}", prompt=prompt, content=content, execution_id=execution_id,
            input_tokens=input_tokens, tokens_used=tokens_used, model_used=model_used,
            provider_used=provider_used, execution_time=time.time() - debut,
        )
        _cumuler(cumul, tokens_used, input_tokens, cost_usd, model_used, provider_used)
        return content

    def _prompt_lot_wbs(self, lot: dict, constraints: str, conception: dict, bloc: str) -> str:
        """Prompt d'un lot de conception (ou du complément). Suite parallélisme SDS (09/12, soir —
        décision de Sam) : ce qui ne dépend pas du lot (entête, contraintes, format et règles,
        consigne finale, index des composants) passe en tête, puis MARQUEUR_CACHE, puis ce qui est
        propre au lot (écarts, contexte d'architecture, consigne du lot). Même contenu qu'avant,
        ordre changé ; chaque partie garde l'ordre relatif d'avant. La partie commune est identique
        à l'octet d'un lot à l'autre : écrite en cache par le premier lot, lue par les suivants."""
        compact = {"ensure_ascii": False, "separators": (",", ":")}
        b = blocs_gabarit_wbs(
            json.dumps({"gaps": lot["gaps"]}, **compact),
            constraints,
            architecture_context=json.dumps(lot["contexte"], **compact),
        )
        # Essai 205 (24/12/2026) : les décisions de la conception partent avec CHAQUE lot (partie en cache).
        decisions = wbs_ecarts.bloc_decisions(conception)
        commun = (f"{b['entete']}{b['contraintes']}{b['format_regles']}{b['generer']}\n\n"
                  f"{wbs_decoupe.bloc_index(conception)}\n\n" + (f"{decisions}\n\n" if decisions else ""))
        return f"{commun}{MARQUEUR_CACHE}{b['gaps']}{b['architecture']}{bloc}"

    def _prompt_passe_wbs(self, transverse: Optional[dict], constraints: str, conception: dict,
                          commun: str, bloc: str) -> str:
        """Mission WBS : prompt d'une passe par destinataire. Partie commune à toutes les passes
        (schéma, sections transverses de la conception, écarts transverses, index, tâches des
        lots) puis MARQUEUR_CACHE, puis la consigne de la passe (seule partie variable)."""
        compact = {"ensure_ascii": False, "separators": (",", ":")}
        base = get_wbs_prompt(
            json.dumps({"gaps": (transverse or {}).get("gaps", [])}, **compact),
            constraints,
            architecture_context=json.dumps((transverse or {}).get("contexte", {}), **compact),
        )
        return (f"{base}\n\n{wbs_decoupe.bloc_index(conception)}\n\n{commun}"
                f"{MARQUEUR_CACHE}{bloc}")

    def _executer_wbs_par_lots(self, input_data: dict, execution_id: int, project_id: int) -> Dict[str, Any]:
        """F1.1(a) + mission WBS (07/12) : lots de sections pour les éléments de conception
        (contrôle des 5 catégories), puis passes par destinataire pour le transverse (contrôle
        transverse). Chaque contrôle : un seul appel de complément, puis WbsIncompletError."""
        start_time = time.time()
        conception = input_data.get('architecture') or {}
        gaps_entree = input_data.get('gaps', {})
        gaps = gaps_entree.get('gaps', []) if isinstance(gaps_entree, dict) else list(gaps_entree or [])
        # S2 : les incohérences constatées par script partent avec les contraintes, chaque tâche
        # porte alors une seule définition, corrigée. Aucune incohérence → consigne vide.
        constraints = (input_data.get('constraints') or '') + controle_coherence.consigne(
            controle_coherence.controler(conception))
        cumul = {"tokens_used": 0, "input_tokens": 0, "cost_usd": 0.0, "model": "", "provider": ""}
        # Complément reprise (07/12) : plafonds de sortie lus dans la config AVANT tout appel ;
        # absents ou illisibles → ValueError, aucun appel (règle 6).
        from app.services.llm_router_service import get_llm_router
        routeur = get_llm_router()
        self._plafonds_wbs = {g: routeur.plafond_sortie("marcus/wbs", g) for g in ("lot", "passe")}

        inv = wbs_decoupe.inventaire(conception)
        lots, transverse = wbs_par_destinataire.separer_transverse(wbs_decoupe.decouper(conception, gaps))
        logger.info(f"[F1.1a] WBS en {len(lots)} lots de conception + passes par destinataire ; "
                    f"éléments à couvrir : { {c: len(v) for c, v in inv.items()} }")

        # 1. Lots de conception, contrôle des 5 catégories.
        #    Mission parallélisme SDS (09/12/2026) : un lot ne lit rien des autres (ids locaux
        #    L<n>-xxx, renumérotés après coup par `assembler`) ; les lots partent en parallèle sous
        #    DH_CONCURRENCE_WBS. Suite du 09/12 au soir : leur partie commune est marquée pour le
        #    cache (_prompt_lot_wbs) ; le premier part seul jusqu'au DÉBUT de sa réponse (amorce
        #    « debut », signalée par le routeur), puis les autres. Chaque lot a son cumul et ses reprises,
        #    rejoués ensuite dans l'ordre des lots : métadonnées identiques à la série. Tout échec
        #    était fatal (WbsIncompletError) : il arrête aussi les lots en attente. 1 = série.
        parties, bilan_lots, reprises = [], [], []

        def _tache_lot(i: int, lot: dict):
            def tache():
                cumul_lot = {"appels": []}
                reprises_lot: list = []
                bloc = wbs_decoupe.bloc_lot(i, len(lots), lot)
                partie = self._lot_wbs_lisible(str(i), self._prompt_lot_wbs(lot, constraints, conception, bloc),
                                               execution_id, cumul_lot, reprises_lot, lot=True)
                return partie, cumul_lot, reprises_lot
            return tache

        issues = parallele.executer_fils(
            [_tache_lot(i, lot) for i, lot in enumerate(lots, 1)], parallele.plafond("wbs"),
            nom="wbs_lots", noms=[f"lot {i}/{len(lots)}" for i in range(1, len(lots) + 1)],
            amorce="debut", arreter_sur=(Exception,))
        erreur = parallele.premiere_erreur(issues)
        if erreur is not None:
            raise erreur
        for (i, lot), issue in zip(enumerate(lots, 1), issues):
            partie, cumul_lot, reprises_lot = issue.valeur
            for appel in cumul_lot["appels"]:
                _cumuler(cumul, *appel)
            cumul.setdefault("jordan_retirees", []).extend(cumul_lot.get("jordan_retirees") or [])
            reprises.extend(reprises_lot)
            parties.append(partie)
            bilan_lots.append({"lot": i, "titre": lot["titre"], "elements": len(lot["elements"]),
                               "gaps": len(lot["gaps"])})

        wbs = wbs_decoupe.assembler(parties)
        manque = wbs_decoupe.elements_manquants(wbs, inv)
        # Essai 205 : chaque écart d'un lot de conception doit avoir sa tâche, inventorié ou non.
        ecarts_lots = [g for lot in lots for g in lot["gaps"]]
        rattaches: dict = {}

        def _ecarts_sans_tache(wbs_, ecarts_):
            """Écarts sans tâche. Les parties gardent leurs `gap_refs` : à chaque assemblage, les
            rattachements déjà prouvés sont reposés avant de compter."""
            rattaches.update(wbs_ecarts.rattacher(wbs_, ecarts_))
            for partie_ in parties:
                rattaches.update(wbs_ecarts.appliquer_liens(wbs_, ecarts_, partie_))
            return wbs_ecarts.sans_tache(wbs_, ecarts_)

        sans = _ecarts_sans_tache(wbs, ecarts_lots)
        complement_fait = False
        if manque or sans:
            logger.warning(f"[F1.1a] WBS assemblé sans tâche pour : {manque} ; écarts sans tâche : "
                           f"{wbs_ecarts.libelle(sans) or 'aucun'} — appel de complément")
            lot_c = wbs_decoupe.lot_complement(conception, gaps, manque, sans)
            partie_c = self._lot_wbs_lisible(
                "complement",
                self._prompt_lot_wbs(lot_c, constraints, conception, wbs_decoupe.bloc_complement(lot_c, wbs)),
                execution_id, cumul, reprises, lot=True)
            parties.append(partie_c)
            wbs = wbs_decoupe.assembler(parties)
            manque = wbs_decoupe.elements_manquants(wbs, inv)
            sans = _ecarts_sans_tache(wbs, ecarts_lots)
            complement_fait = True
        if manque or sans:
            raise wbs_decoupe.WbsIncompletError(
                "WBS incomplet après un appel de complément ; éléments de la conception sans tâche : "
                + ("; ".join(f"{c} : {', '.join(v)}" for c, v in manque.items()) or "aucun")
                + (f" ; écarts sans tâche : {wbs_ecarts.libelle(sans)}" if sans else ""))

        # 2. Passes par destinataire (transverse), dans l'ordre du BUILD. Les parties à partir
        #    d'ici peuvent citer les ids globaux des tâches déjà assemblées.
        debut_passes = len(parties)
        wbs_lots = wbs
        commun = wbs_par_destinataire.bloc_commun(wbs_lots)
        plan = wbs_par_destinataire.plan_passes(conception, wbs_lots)
        bilan_passes = []
        ecarts_transverses = list((transverse or {}).get("gaps") or [])
        for k, passe in enumerate(plan, 1):
            deja = wbs_par_destinataire.taches(wbs)[len(wbs_par_destinataire.taches(wbs_lots)):]
            bloc = wbs_par_destinataire.bloc_passe(k, len(plan), passe, deja, ecarts_transverses)
            partie = self._lot_wbs_lisible(
                f"p{k}",  # mode « wbs_lot_p<k> » (String(20)) ; le destinataire est dans le bilan
                self._prompt_passe_wbs(transverse, constraints, conception, commun, bloc),
                execution_id, cumul, reprises, destinataire=passe["destinataire"], genre="passe",
                plafond=(wbs_par_destinataire.plafond_jordan(wbs_lots) if passe["destinataire"] == "Jordan"
                         else None))
            parties.append(partie)
            wbs = wbs_decoupe.assembler(parties, globales_depuis=debut_passes)
            n = sum(len(p.get("tasks") or []) for p in partie["phases"] if isinstance(p, dict))
            bilan_passes.append({"passe": k, "destinataire": passe["destinataire"],
                                 "sous_passe": passe.get("sous_passe"), "elements": len(passe["elements"]),
                                 "taches": n})
            logger.info(f"[WBS] Passe {k}/{len(plan)} ({passe['destinataire']}"
                        f"{' — ' + passe['sous_passe'] if passe.get('sous_passe') else ''}) : {n} tâches")

        # 3. Contrôle transverse par script ; un seul complément, puis arrêt nommé.
        attendus_t = wbs_par_destinataire.attendus_transverse(wbs, conception)
        manque_t = wbs_par_destinataire.controle_transverse(wbs, conception)
        complement_t = False
        # Un complément ajoute des tâches, il n'en retire pas : un plafond Jordan dépassé seul
        # arrête le WBS sans appel inutile (complément Jordan, 07/12).
        sans = _ecarts_sans_tache(wbs, gaps)
        if sans:
            manque_t = {**manque_t, wbs_par_destinataire.CLE_ECARTS: [wbs_ecarts.libelle([e]) for e in sans]}
        if manque_t and set(manque_t) != {"plafond_jordan"}:
            logger.warning(f"[WBS] transverse incomplet : {manque_t} — appel de complément")
            partie_c = self._lot_wbs_lisible(
                "ct",  # mode « wbs_lot_ct » (String(20))
                self._prompt_passe_wbs(transverse, constraints, conception,
                                       wbs_par_destinataire.bloc_commun(wbs),
                                       wbs_par_destinataire.bloc_complement_transverse(manque_t)),
                execution_id, cumul, reprises, genre="passe")
            parties.append(partie_c)
            wbs = wbs_decoupe.assembler(parties, globales_depuis=debut_passes)
            manque_t = wbs_par_destinataire.controle_transverse(wbs, conception)
            sans = _ecarts_sans_tache(wbs, gaps)
            if sans:
                manque_t = {**manque_t, wbs_par_destinataire.CLE_ECARTS: [wbs_ecarts.libelle([e]) for e in sans]}
            complement_t = True
        if manque_t:
            raise wbs_decoupe.WbsIncompletError(
                "WBS transverse incomplet après un appel de complément : "
                + wbs_par_destinataire.libelle_manque(manque_t))
        manque = wbs_decoupe.elements_manquants(wbs, inv)  # les passes n'ôtent rien : revérifié

        # 206 (29/12) : les prérequis nommés par les lots deviennent des dépendances.
        liens = wbs_dependances.completer(wbs)
        logger.info(f"[WBS] {liens} dépendance(s) ajoutée(s) d'après les prérequis nommés")
        # 205 (29/12) : recette → mise en production → données réelles, écrit par le code.
        wbs = mise_en_production.completer(wbs, langue_reponse.detecter_langue(
            " ".join(str(t.get("name") or "") for p in wbs["phases"] for t in p["tasks"])) or "fr")
        n_taches = sum(len(p["tasks"]) for p in wbs["phases"])
        execution_time = time.time() - start_time
        logger.info(f"[F1.1a] WBS complet : {n_taches} tâches, {len(wbs['phases'])} phases, "
                    f"{len(parties)} appels, {execution_time:.1f}s")
        return {
            "success": True,
            "agent_id": "architect",
            "agent_name": "Marcus (Solution Architect)",
            "mode": "wbs",
            "execution_id": execution_id,
            "project_id": project_id,
            "deliverable_type": "work_breakdown_structure",
            "artifact_id": "WBS-001",
            "content": wbs,
            "metadata": {
                "tokens_used": cumul["tokens_used"],
                "cost_usd": cumul["cost_usd"],
                "input_tokens": cumul["input_tokens"],
                "model": cumul["model"],
                "provider": cumul["provider"],
                "execution_time_seconds": round(execution_time, 2),
                "appels": len(parties) + len(reprises),
                "lots": bilan_lots,
                "passes": bilan_passes,
                "complements": int(complement_fait) + int(complement_t),
                "reprises": reprises,
                **({"taches_jordan_retirees": cumul["jordan_retirees"]} if cumul.get("jordan_retirees") else {}),
                "controle_completude": {
                    "attendus": {c: len(v) for c, v in inv.items()},
                    "manquants": manque,
                    "ecarts": len(gaps),
                    "ecarts_rattaches": rattaches,
                    "complement": complement_fait,
                },
                "controle_transverse": {
                    "attendus": attendus_t,
                    "manquants": manque_t,
                    "complement": complement_t,
                },
                "generated_at": datetime.now().isoformat(),
            },
        }

    def _build_prompt(self, mode: str, input_data: dict, rag_context: str) -> tuple:
        """Build the prompt based on mode. Returns (prompt, deliverable_type, artifact_prefix)."""
        if mode == 'design':
            use_cases = input_data.get('use_cases', [])
            project_summary = input_data.get('project_summary', '')
            uc_digest = input_data.get('uc_digest', None)
            coverage_gaps = input_data.get('coverage_gaps', None)
            uncovered_use_cases = input_data.get('uncovered_use_cases', None)
            revision_request = input_data.get('revision_request', None)

            if revision_request:
                logger.info(f"REVISION MODE: Addressing {len(coverage_gaps or [])} coverage gaps")
            elif uc_digest:
                logger.info("Using UC Digest from Emma (structured analysis)")
            else:
                logger.info(f"No UC Digest, using raw UCs ({len(use_cases)} UCs)")

            previous_design = input_data.get('previous_design', None)
            design_focus = input_data.get('design_focus', None)
            data_model_context = input_data.get('data_model_context', None)
            prompt = get_design_prompt(
                use_cases, project_summary, rag_context, uc_digest,
                coverage_gaps=coverage_gaps,
                uncovered_use_cases=uncovered_use_cases,
                revision_request=revision_request,
                previous_design=previous_design,
                design_focus=design_focus,
                data_model_context=data_model_context,
                client_brief=input_data.get('client_brief', ''),
                as_is=input_data.get('as_is')
            )
            return prompt, "solution_design", "ARCH"

        elif mode == 'as_is':
            sfdx_metadata = input_data.get('sfdx_metadata', json.dumps(input_data))
            prompt = get_as_is_prompt(sfdx_metadata)
            return prompt, "as_is_analysis", "ASIS"

        elif mode == 'gap':
            solution_design_data = input_data.get('solution_design', input_data.get('architecture', {}))
            solution_design_str = json.dumps(solution_design_data, indent=2)
            asis_summary = json.dumps(input_data.get('as_is', {}), indent=2)

            uc_context = self._build_uc_context(input_data)
            prompt = get_gap_prompt(solution_design_str, asis_summary, uc_context)
            return prompt, "gap_analysis", "GAP"

        elif mode == 'wbs':
            gap_analysis = json.dumps(input_data.get('gaps', input_data), indent=2)
            constraints = input_data.get('constraints', '')
            # PROMPTS-005: Pass architecture to WBS so implementation_specs can reference real components
            architecture = input_data.get('architecture', {})
            architecture_str = json.dumps(architecture, indent=2) if architecture else ""
            prompt = get_wbs_prompt(gap_analysis, constraints, architecture_context=architecture_str)
            return prompt, "work_breakdown_structure", "WBS"

        elif mode == 'fix_gaps':
            current_solution = input_data.get('current_solution', input_data.get('solution_design', {}))
            coverage_gaps = input_data.get('coverage_gaps', [])
            uncovered_use_cases = input_data.get('uncovered_use_cases', [])
            iteration = input_data.get('iteration', 1)
            previous_score = input_data.get('previous_score', 0)
            prompt = get_fix_gaps_prompt(current_solution, coverage_gaps, uncovered_use_cases, iteration, previous_score)
            return prompt, f"solution_design_v{iteration + 1}", "ARCH"

        elif mode == 'patch':
            section_key = input_data.get('section_key', 'unknown')
            current_section = input_data.get('current_section', {})
            fix_instructions = input_data.get('fix_instructions', [])
            prompt = get_patch_prompt(section_key, current_section, fix_instructions)
            return prompt, f"solution_design_patch_{section_key}", "ARCH"

        raise ValueError(f"Unknown mode: {mode}")

    @staticmethod
    def _ligne_perimetre(n_uc: int, n_br: int) -> str:
        """Correctifs Arvelle (14/12/2026), point 4 : le périmètre exact, dit au modèle. Sans lui, le
        gap de la 199 a écrit « 31 UC » (identifiants UC-001 à UC-031) pour 76, recopié par le WBS."""
        return (f"**Scope: {n_uc} use cases, {n_br} business requirements.** Any task or gap that refers "
                f"to the whole scope (test plan, UAT, acceptance) covers these {n_uc} use cases.")

    def _build_uc_context(self, input_data: dict) -> str:
        """Build enriched UC context for gap mode."""
        uc_digest = input_data.get('uc_digest', None)
        if uc_digest and uc_digest.get('by_requirement'):
            logger.info("Using ENRICHED UC Digest for gap context")
            par_br = uc_digest.get('by_requirement', {})
            n_uc = uc_digest.get('total_use_cases_analyzed') or sum(
                int((b or {}).get('uc_count') or 0) for b in par_br.values())
            uc_lines = [self._ligne_perimetre(int(n_uc), len(par_br))]
            for br_id, br_data in uc_digest.get('by_requirement', {}).items():
                title = br_data.get('title', br_id)
                uc_count = br_data.get('uc_count', 0)
                objects = br_data.get('sf_objects', [])
                ui_components = br_data.get('ui_components', [])
                automations = br_data.get('automations', [])
                auto_details = []
                for a in automations:
                    a_type = a.get('type', '') if isinstance(a, dict) else str(a)
                    a_purpose = a.get('purpose', '')[:80] if isinstance(a, dict) else ''
                    if a_purpose:
                        auto_details.append(f"{a_type}: {a_purpose}")
                    else:
                        auto_details.append(a_type)
                criteria = br_data.get('key_acceptance_criteria', [])
                line = f"\n### {br_id}: {title} ({uc_count} UCs)"
                line += f"\n- **Objects**: {', '.join(objects)}"
                if ui_components:
                    line += f"\n- **UI Components**: {', '.join(ui_components)}"
                if auto_details:
                    line += "\n- **Automations**:"
                    for ad in auto_details[:4]:
                        line += f"\n  - {ad}"
                if criteria:
                    line += f"\n- **Key Criteria**: {criteria[0][:100]}..."
                uc_lines.append(line)
            logger.info(f"Generated {len(uc_lines)} BR contexts with UI details")
            return "\n".join(uc_lines)
        else:
            # Fallback: Use raw UCs
            use_cases = input_data.get('use_cases', [])
            if use_cases:
                # Correctifs Arvelle, point 4 : TOUS les UC (la 199 n'en recevait que 10 sur 76) et
                # leur nombre ; objets lus aussi dans `sf_objects` / `sf_needs` (UC d'après F2).
                logger.info(f"Using raw UCs for gap context ({len(use_cases)} UCs)")
                brs = {uc.get('parent_br') for uc in use_cases if isinstance(uc, dict) and uc.get('parent_br')}
                uc_lines = [self._ligne_perimetre(len(use_cases), len(brs))]
                for uc in use_cases:
                    sf = uc.get('salesforce_components') or {}
                    objects = sf.get('objects') or uc.get('sf_objects') or [
                        n.get('name') for n in uc.get('sf_needs') or []
                        if isinstance(n, dict) and n.get('type') == 'CustomObject' and n.get('name')]
                    objects = [o if isinstance(o, str) else str(o) for o in objects]
                    uc_lines.append(f"- {uc.get('id', 'UC')}: {uc.get('title', '')[:50]} (Objects: {', '.join(objects[:3])})")
                return "\n".join(uc_lines)
            return ""

    # ------------------------------------------------------------------
    # LLM / RAG / Logger helpers
    # ------------------------------------------------------------------
    def _call_llm(
        self,
        prompt: str,
        system_prompt: str = "",
        max_tokens: int = 16000,
        temperature: float = 0.4,
        execution_id: int = 0,
        tache: Optional[str] = None,
        force_tier: Optional[str] = None,
    ) -> tuple:
        """
        Call LLM service with fallback to direct Anthropic API.

        Returns:
            (content, tokens_used, input_tokens, model_used, provider_used)
        """
        if LLM_SERVICE_AVAILABLE:
            logger.info("Calling Claude API (Architect tier)...")
            response = generate_llm_response(
                prompt=prompt,
                agent_type="architect",
                system_prompt=system_prompt,
                max_tokens=max_tokens,
                temperature=temperature,
                execution_id=execution_id,
                tache=tache,  # G2 : routage par tâche (marcus/wbs sur Bolt, llm_routing.yaml)
                **({"force_tier": force_tier} if force_tier else {}),
            )
            exiger_reponse(response, "marcus")  # F1 : un appel en échec n'est jamais un livrable vide
            content = response["content"]
            tokens_used = response["tokens_used"]
            input_tokens = response.get("input_tokens", 0)
            model_used = response["model"]
            provider_used = response["provider"]
            cost_usd = response.get("cost_usd", 0.0)
            logger.info(f"Using {provider_used} / {model_used} (cost: ${cost_usd:.4f})")
            return content, tokens_used, input_tokens, model_used, provider_used, cost_usd

        # G7 (06/12) : plus de repli muet vers OpenAI ou Anthropic en direct (hors routeur,
        # consentement et facturation). Sans llm_service, l'appel échoue et le dit.
        raise RuntimeError(
            "SolutionArchitectAgent: llm_service indisponible (app.services.llm_service non importable) "
            "— aucun repli vers un autre fournisseur"
        )

    def _get_rag_context(self, input_data: dict, project_id: int = 0) -> str:
        """Fetch RAG context for design mode with dynamic query based on project objects."""
        if not RAG_AVAILABLE:
            return ""
        try:
            use_cases_text = json.dumps(input_data.get('use_cases', []))
            project_summary = input_data.get('project_summary', '')
            combined_text = f"{use_cases_text} {project_summary}".lower()

            standard_objects = [
                'case', 'contact', 'account', 'lead', 'opportunity', 'campaign',
                'task', 'event', 'user', 'product', 'pricebook', 'quote', 'order',
                'contract', 'asset', 'entitlement', 'knowledge', 'solution'
            ]
            detected_objects = [obj for obj in standard_objects if obj in combined_text]

            if detected_objects:
                objects_str = ' '.join([obj.capitalize() for obj in detected_objects[:5]])
                query = f"Salesforce {objects_str} object standard fields relationships best practices"
                logger.info(f"RAG query (detected objects: {detected_objects[:5]}): {query}")
            else:
                query = "Salesforce architecture design patterns data model best practices"
                logger.info(f"RAG query (generic): {query}")

            rag_context = get_salesforce_context(query, n_results=8, agent_type="solution_architect", project_id=project_id or None)
            logger.info(f"RAG context: {len(rag_context)} chars")
            return rag_context
        except Exception as e:
            logger.warning(f"RAG error: {e}")
            return ""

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
        rag_context: str = "",
    ) -> None:
        """Log LLM interaction for debugging (INFRA-002)."""
        if not LLM_LOGGER_AVAILABLE:
            return
        try:
            log_llm_interaction(
                agent_id="marcus",
                prompt=prompt,
                response=content,
                execution_id=execution_id,
                task_id=None,
                agent_mode=mode,
                rag_context=rag_context if rag_context else None,
                previous_feedback=None,
                parsed_files=None,
                tokens_input=input_tokens,
                tokens_total=tokens_used,  # F1.6 : total entrée+sortie, le logger en déduit la sortie
                model=model_used,
                provider=provider_used,
                execution_time_seconds=execution_time,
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

    parser = argparse.ArgumentParser(description='Marcus Architect Agent')
    parser.add_argument('--mode', required=False, default='design',
                        choices=['design', 'as_is', 'gap', 'wbs', 'fix_gaps'],
                        help='Operation mode: design, as_is, gap, wbs, or fix_gaps')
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
        agent = SolutionArchitectAgent()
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
