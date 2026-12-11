"""
SDS Section Writer - Sectioned SDS generation with agent list enforcement.

Provides the DIGITAL_HUMANS_AGENTS constant and UC sub-batching for Phase 5.
Used by pm_orchestrator_service_v2.py for SDS generation.
"""

import json
import logging
import time
from typing import Dict, List, Any, Optional

try:  # F1.6 : le rédacteur journalise ses appels comme les agents
    from app.services.llm_logger import log_llm_interaction
except ImportError:  # pragma: no cover
    log_llm_interaction = None

logger = logging.getLogger(__name__)

# ============================================================================
# AGENT LIST CONSTANT — Source of truth for all SDS generation prompts
# ============================================================================

DIGITAL_HUMANS_AGENTS = """
The Digital Humans platform has exactly 11 specialized agents:
- Sophie (PM/Project Manager) — orchestration, project management
- Olivia (BA/Business Analyst) — use cases, requirements analysis
- Emma (Research Analyst) — coverage validation, research
- Marcus (Architect/Solution Architect) — architecture, data model, WBS
- Diego (Apex Developer) — Apex code, triggers, batch jobs
- Zara (LWC Developer) — Lightning Web Components, UI
- Jordan (DevOps Engineer) — CI/CD, deployment, environments
- Elena (QA Specialist) — test strategy, test cases, quality
- Raj (Admin/Salesforce Admin) — configuration, permissions, security
- Aisha (Data Specialist) — data migration, data model, ETL
- Lucas (Trainer) — training, documentation, change management

IMPORTANT: Only reference these 11 agents by their exact names. Never invent other agent names.
"""

# Sub-batch size for Section 3 (Use Case Specifications)
# F1.1 (05/12/2026) : 20 (était 50). Exécution 196 : 57 UC, le lot de 50 a été coupé à
# 32 000 jetons de sortie (≥ 640 jetons par UC) ; 20 UC ≈ 13-16 K, marge ≈ 2×. Découpage
# prévu à l'avance (issue « a ») ; un lot encore coupé arrête l'exécution (issue « c »).
UC_BATCH_SIZE = 20  # TRUNC-002 : était 100 puis 50
# Plafond de sortie d'un lot de UC. Atelier 28/11 (exec. 22-24, Sonnet 5.5) : 32 000 coupait les
# réponses ; Sonnet 5.5 accepte 128 000. Une sortie qui l'atteint quand même arrête l'exécution (F1.1).
MAX_TOKENS_LOT_UC = 64000


def get_section_system_prompt(section_name: str = "") -> str:
    """Build a system prompt that includes the agent list for any SDS section."""
    return f"""You are a senior Salesforce consultant writing a professional SDS (Solution Design Specification).

{DIGITAL_HUMANS_AGENTS}

Write in a clear, professional tone. Be specific and actionable.
Only reference the 11 agents listed above — never invent agent names.
{"Section: " + section_name if section_name else ""}"""


async def generate_uc_section_batched(
    all_ucs: List[Dict[str, Any]],
    project_name: str = "",
    project_context: dict = None,
    progress_callback=None,
    execution_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Generate SDS Section 3 (Use Case Specifications) in sub-batches.

    When UCs exceed UC_BATCH_SIZE, splits into batches and makes separate
    LLM calls per batch, then concatenates the results.

    Args:
        all_ucs: List of use case dicts to include in section.
        project_name: Project name for prompt context.
        project_context: Optional dict with project metadata and BRs.
            Expected keys: project (dict with name, description,
            salesforce_product, organization_type), business_requirements (list).

    Returns:
        Dict with keys: content (str), tokens_used (int), batch_count (int)
    """
    from app.services.llm_service import generate_llm_response_async
    from app.services.llm_router_service import MARQUEUR_CACHE

    total_ucs = len(all_ucs)
    total_batches = (total_ucs + UC_BATCH_SIZE - 1) // UC_BATCH_SIZE
    section_parts = []
    total_tokens = 0

    # Build project context block for prompt enrichment
    context_block = ""
    if project_context:
        proj = project_context.get("project", {})
        brs = project_context.get("business_requirements", [])
        context_lines = []
        if proj.get("name"):
            context_lines.append(f"- Project: {proj['name']}")
        if proj.get("description"):
            context_lines.append(f"- Description: {proj['description']}")
        if proj.get("salesforce_product"):
            context_lines.append(f"- Salesforce Product: {proj['salesforce_product']}")
        if proj.get("organization_type"):
            context_lines.append(f"- Organization Type: {proj['organization_type']}")
        if brs:
            br_summary = ", ".join(
                br.get("category", br.get("requirement", "")[:40])
                for br in brs[:15]
            )
            context_lines.append(f"- Business Requirements ({len(brs)} total): {br_summary}")
        if context_lines:
            context_block = "PROJECT CONTEXT:\n" + "\n".join(context_lines) + "\n\n"

    section_system_prompt = get_section_system_prompt("Use Case Specifications")

    # Mission parallélisme SDS (09/12/2026) : les lots ne lisent rien les uns des autres (prompt
    # = lot de UC + numéro) ; ils partent en parallèle sous DH_CONCURRENCE_SECTIONS,
    # concaténation et progression dans l'ordre d'entrée. Tout échec
    # était fatal (SDS non finalisé) : il arrête aussi les lots en attente. Plafond 1 = série.
    from app.services import parallele

    # 29/11/2026 : contexte projet commun a tous les lots mis en cache 1 h (seulement s'il y a plusieurs lots).
    prefixe_cache = MARQUEUR_CACHE if (context_block and total_batches > 1) else ""
    # Correctifs du 11/12/2026 (A) : décision de Sam du 09/12, amorce « début » seulement s'il
    # existe une partie commune marquée (comme le WBS) : le lot 1 écrit le cache, les autres
    # partent dès le début de sa réponse. Sans partie marquée : aucune amorce, comme avant.
    amorce = "debut" if prefixe_cache else None

    rompu = False  # après le premier lot en échec (dans l'ordre), plus rien n'est livré : en
    #                série, les lots suivants n'auraient pas été appelés

    def _livrer(issue) -> None:
        nonlocal total_tokens, rompu
        rompu = rompu or not issue.ok
        if rompu:
            return
        content, batch_tokens = issue.valeur
        section_parts.append(content)
        total_tokens += batch_tokens
        # BUG-014: Report progress per batch
        if progress_callback:
            try:
                progress_callback(len(section_parts), total_batches)
            except Exception:
                pass

    def _lot(batch_idx: int):
        async def lot():
            batch = all_ucs[batch_idx:batch_idx + UC_BATCH_SIZE]
            batch_num = batch_idx // UC_BATCH_SIZE + 1

            logger.info(
                f"[P9] Section 3 batch {batch_num}/{total_batches}: "
                f"UCs {batch_idx + 1}-{batch_idx + len(batch)}"
            )

            if batch_num == 1:
                header_instruction = "Include section header and introduction only in batch 1."
            else:
                header_instruction = (
                    "Continue directly with use case specifications, no section header. "
                    "Maintain consistent formatting and numbering with previous batches."
                )

            batch_prompt = f"""{context_block}{prefixe_cache}Generate Use Case Specifications for batch {batch_num}/{total_batches}.
{f"Project: {project_name}" if project_name else ""}

This batch covers Use Cases {batch_idx + 1} to {batch_idx + len(batch)} out of {total_ucs} total.
{header_instruction}

For each Use Case, provide:
- UC ID and title
- Description and business context
- Actors involved
- Preconditions and postconditions
- Main flow (numbered steps)
- Alternative flows (if any)
- Business rules applied
- Salesforce objects involved
- Assigned agent (from the authorized list only)

Use Cases for this batch:
{json.dumps(batch, indent=2, ensure_ascii=False)}
"""
            try:
                debut = time.time()
                # F1.6 (05/12/2026) : execution_id transmis — l'appel de 17:47 (exécution 196)
                # partait sans, absent du journal de l'exécution et privé de son palier.
                response = await generate_llm_response_async(
                    prompt=batch_prompt,
                    agent_type="research",
                    system_prompt=section_system_prompt,
                    # Atelier 28/11 (exec. 22-24, Sonnet 5.5) : reponses coupees a 32 000 (STREAM-001) ; Sonnet 5.5 accepte 128 000.
                    max_tokens=MAX_TOKENS_LOT_UC,  # STREAM-001 : un seul appel streaming, plus de troncature/raccords
                    execution_id=execution_id,
                )
                if log_llm_interaction is not None:
                    log_llm_interaction(
                        agent_id="emma",
                        prompt=batch_prompt,
                        response=str(response.get("content") or ""),
                        execution_id=execution_id,
                        agent_mode=f"sds_uc_batch_{batch_num}",
                        tokens_input=response.get("input_tokens"),
                        tokens_output=response.get("output_tokens"),
                        model=response.get("model"),
                        provider=response.get("provider"),
                        execution_time_seconds=round(time.time() - debut, 2),
                        success=response.get("success") is not False,
                        error_message=response.get("error"),
                    )

                from app.services import troncature
                if troncature.est_tronquee(response.get("stop_reason")):
                    info = {"agent_type": "research", "execution_id": execution_id,
                            "model": response.get("model"), "max_tokens": MAX_TOKENS_LOT_UC,
                            "tokens_out": response.get("output_tokens"),
                            "stop_reason": response.get("stop_reason"),
                            "lot": f"{batch_num}/{total_batches}"}
                    raise troncature.SortieTronqueeError(
                        troncature.message_client("research_analyst", f"sds_uc_batch {batch_num}/{total_batches}", [info]),
                        [info])

                if response.get("success") is not False and response.get("content"):
                    content = response.get("content", "")
                    if isinstance(content, dict):
                        content = content.get("text", content.get("document", str(content)))
                    batch_tokens = response.get("tokens_used", 0)
                    logger.info(
                        f"[P9] Section 3 batch {batch_num}/{total_batches}: "
                        f"OK ({batch_tokens} tokens)"
                    )
                    return str(content), batch_tokens
                else:
                    # F1.1 / règle 6 : un lot perdu retirait ses UC de l'annexe A en silence
                    # (« skipping batch »). C'est désormais une erreur qui nomme les UC perdues.
                    error_msg = response.get("error", "Unknown error")
                    raise RuntimeError(
                        f"[P9] Section 3 lot {batch_num}/{total_batches} en échec ({error_msg}) : "
                        f"UC {batch_idx + 1}-{batch_idx + len(batch)} non rédigées — SDS non finalisé"
                    )
            except Exception as e:
                logger.error(
                    f"[P9] Section 3 batch {batch_num}/{total_batches}: EXCEPTION — {e}"
                )
                raise
        return lot

    departs = list(range(0, total_ucs, UC_BATCH_SIZE))
    issues = await parallele.executer(
        [_lot(b) for b in departs], parallele.plafond("sections"), nom="section3",
        noms=[f"lot {b // UC_BATCH_SIZE + 1}/{total_batches}" for b in departs],
        arreter_sur=(Exception,), en_ordre=_livrer, amorce=amorce)
    erreur = parallele.premiere_erreur(issues)
    if erreur is not None:
        raise erreur

    section_content = "\n\n".join(section_parts)

    return {
        "content": section_content,
        "tokens_used": total_tokens,
        "batch_count": total_batches,
    }
