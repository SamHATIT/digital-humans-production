#!/usr/bin/env python3
"""
Salesforce Trainer (Lucas) Agent - Two Modes
Mode 1: sds_strategy - Training Strategy for SDS document
Mode 2: delivery - Concrete training materials (guides, video scripts)

P3 Refactoring: Transformed from subprocess-only script to importable class.
Can be used via direct import (TrainerAgent.run()) or CLI (python salesforce_trainer.py --mode ...).
"""

import time
import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional

from app.services.retour_client import ajouter_retour_client  # UI lot A / A3
from app.services import entree_bornee  # Mission F1 — F1.2
from app.services import extraits_experts  # Correctifs Vauclerc — lot B
from app.services.sortie_json import lire_sortie_json  # Correctifs Vauclerc — lot A
logger = logging.getLogger(__name__)

# LLM imports - clean imports for direct import mode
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

# Prompt Service for externalized prompts
from prompts.prompt_service import PromptService
PROMPT_SERVICE = PromptService()


# ============================================================================
# MODE 1: SDS STRATEGY - Training & Adoption Strategy for SDS
# ============================================================================
def get_sds_strategy_prompt(solution_design: str, use_cases: str, project_info: str = "", wbs: str = "") -> str:
    # Try external prompt first
    return PROMPT_SERVICE.render("lucas_trainer", "sds_strategy", {
        # F1.2 : plus de coupe muette ([:8000], [:5000], [:3000]) — bornes déclarées.
        "solution_design": entree_bornee.borner(solution_design, 120_000, "solution_design"),
        "use_cases": entree_bornee.borner(use_cases, 80_000, "use_cases"),
        "project_info": entree_bornee.borner(project_info, 10_000, "project_info") if project_info else "",
        "wbs": entree_bornee.borner(wbs, 60_000, "wbs") if wbs else "",
        "gaps": "(not provided)",
    })


#: Correctifs Vauclerc, lot B : taille maximale de l'entrée de Lucas (somme des quatre bornes
#: d'avant : 120 000 + 80 000 + 10 000 + 60 000). Au-delà, l'extrait est résumé et déclaré.
LIMITE_LUCAS = 270_000


def get_sds_strategy_prompt_extrait(parties: Dict[str, Any], notes: list) -> str:
    """Prompt `sds_strategy` depuis l'extrait de Lucas (`extraits_experts`), sans aucune coupe.

    Avant (exécution 198) : UC coupés à 80 000 caractères (après UC-030-01 sur 95), WBS à
    60 000 (après TASK-158 sur 356), critères d'acceptation, écarts et effectifs absents.
    """
    j = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    return PROMPT_SERVICE.render("lucas_trainer", "sds_strategy", {
        "project_info": j({"project": parties.get("project") or {},
                           "data_volume_estimates": parties.get("data_volume_estimates") or {}}),
        "solution_design": "INPUT NOTES:\n- " + "\n- ".join(notes) + "\n\n" + j(parties.get("architecture") or {}),
        "use_cases": j(parties.get("use_cases") or []),
        "wbs": j({"wbs": parties.get("wbs") or {}, "your_wbs_tasks": parties.get("your_wbs_tasks") or []}),
        "gaps": j(parties.get("gaps") or []),
    })


# ============================================================================
# MODE 2: DELIVERY - Concrete Training Materials
# ============================================================================
def get_delivery_prompt(solution_design: str, training_strategy: str) -> str:
    # Try external prompt first
    return PROMPT_SERVICE.render("lucas_trainer", "delivery", {
        "solution_design": solution_design[:2000],
        "training_strategy": training_strategy[:1500],
    })


# ============================================================================
# TRAINER AGENT CLASS -- Importable + CLI compatible
# ============================================================================
class TrainerAgent(BaseAgent):
    """
    Lucas (Trainer) Agent - Training Strategy + Delivery Materials.

    P3 refactoring: importable class replacing subprocess-only script.
    Used by agent_executor.py for direct invocation (no subprocess overhead).

    P10 (May 2026): inherits from BaseAgent — __init__/cost tracking factorisés.

    Modes:
        - sds_strategy: Training & Adoption Strategy for SDS document
        - delivery: Concrete training materials (guides, video scripts)

    Usage (import):
        agent = TrainerAgent()
        result = agent.run({"mode": "sds_strategy", "input_content": "..."})

    Usage (CLI):
        python salesforce_trainer.py --mode sds_strategy --input input.json --output output.json
    """

    # P10 : identité (sourcée comme single source of truth)
    agent_id = "lucas"
    agent_type = "trainer"
    display_name = "Lucas (Trainer)"

    VALID_MODES = ("sds_strategy", "delivery")

    # __init__ factorisé dans BaseAgent (config + _total_cost = 0.0)

    def run(self, task_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main entry point. Executes the agent and returns structured result.

        Args:
            task_data: dict with keys:
                - mode: "sds_strategy" or "delivery"
                - input_content: string content (JSON string or raw text)
                - execution_id: int (optional, default 0)
                - project_id: int (optional, default 0)

        Returns:
            dict with agent output including "success" key.
            On success: full output dict with agent_id, content, metadata, etc.
            On failure: {"success": False, "error": "..."}
        """
        mode = task_data.get("mode", "sds_strategy")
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
            return self._execute(mode, input_content, execution_id, project_id)
        except Exception as e:
            logger.error(f"TrainerAgent error in mode '{mode}': {e}", exc_info=True)
            return {"success": False, "error": str(e)}

    def _execute(
        self,
        mode: str,
        input_content: str,
        execution_id: int,
        project_id: int,
    ) -> Dict[str, Any]:
        """Core execution logic shared by all modes."""
        start_time = time.time()

        # Parse input content as JSON (from run_agent_task) or use as raw text
        try:
            input_data = json.loads(input_content) if isinstance(input_content, str) else input_content
        except (json.JSONDecodeError, TypeError):
            input_data = {"context": input_content}

        # Get RAG context
        rag_context = self._get_rag_context(project_id=project_id)

        # Select prompt and artifact type based on mode
        if mode == "sds_strategy" and isinstance(input_data.get("architecture"), dict) \
                and input_data.get("focus") in extraits_experts.SUJETS:
            # Correctifs Vauclerc, lot B : extrait de Lucas, aucune liste coupée.
            prompt = extraits_experts.texte_expert(
                input_data, input_data["focus"], limite=LIMITE_LUCAS, rendu=get_sds_strategy_prompt_extrait)
            artifact_type = "trainer_sds_strategy"
        elif mode == "sds_strategy":
            # PROMPTS-006: Map common_context keys correctly
            # Orchestrator sends 'architecture', not 'solution_design'
            solution_design = input_data.get('architecture', input_data.get('solution_design', input_data.get('context', '')))
            use_cases = input_data.get('use_cases', '')
            project_info = input_data.get('project', {})
            wbs = input_data.get('wbs', {})
            if isinstance(solution_design, dict) and input_data.get('focus') in entree_bornee.SECTIONS_EXPERT:
                # F1.2 : règle écrite par sujet (sections utiles en entier, le reste résumé et déclaré).
                parties, notes = entree_bornee.parties_expert(input_data, input_data['focus'])
                solution_design = "INPUT NOTES:\n- " + "\n- ".join(notes) + "\n\n" + json.dumps(
                    parties["architecture"], ensure_ascii=False, separators=(",", ":"))
                use_cases, wbs = parties["use_cases"], parties["wbs"]
            # Serialize to strings if needed
            if isinstance(solution_design, (dict, list)):
                solution_design = json.dumps(solution_design, indent=2, ensure_ascii=False)
            if isinstance(use_cases, (dict, list)):
                use_cases = json.dumps(use_cases, indent=2, ensure_ascii=False)
            if isinstance(project_info, dict):
                project_info = json.dumps(project_info, indent=2, ensure_ascii=False)
            if isinstance(wbs, (dict, list)):
                wbs = json.dumps(wbs, indent=2, ensure_ascii=False)
            prompt = get_sds_strategy_prompt(solution_design, use_cases, project_info, wbs)
            artifact_type = "trainer_sds_strategy"
        else:  # delivery
            solution_design = input_data.get('architecture', input_data.get('solution_design', ''))
            if isinstance(solution_design, (dict, list)):
                solution_design = json.dumps(solution_design, indent=2, ensure_ascii=False)
            training_strategy = input_data.get('training_strategy', '')
            if isinstance(training_strategy, (dict, list)):
                training_strategy = json.dumps(training_strategy, indent=2, ensure_ascii=False)
            prompt = get_delivery_prompt(solution_design, training_strategy)
            artifact_type = "trainer_delivery_materials"

        if rag_context:
            prompt += f"\n\n## SALESFORCE TRAINING BEST PRACTICES (RAG)\n{rag_context[:1500]}\n"

        prompt = ajouter_retour_client(prompt, getattr(self, "_retour_client", None))
        logger.info(f"TrainerAgent mode={mode}, prompt_size={len(prompt)} chars")

        # Call LLM
        # F1.1 (05/12/2026) : sds_strategy coupé à 16 000 sur l'exécution 196 (ligne 2372 :
        # sortie = 16 000 exactement, sections 10.1/10.2 à « 0 »). 64 000, comme Elena et
        # Aisha ; une sortie encore coupée arrête l'exécution (troncature.py).
        # G3 (06/12) : sds_strategy lit sa limite dans llm_routing.yaml (par_agent.trainer).
        from app.services.llm_router_service import get_llm_router
        max_out = get_llm_router().get_max_tokens_for_agent("trainer") if mode == "sds_strategy" else 16000
        content, tokens_used, input_tokens, model_used, provider_used = self._call_llm(
            prompt, execution_id=execution_id, max_tokens=max_out)

        execution_time = time.time() - start_time
        logger.info(
            f"TrainerAgent generated {len(content)} chars in {execution_time:.1f}s, "
            f"tokens={tokens_used}, model={model_used}"
        )

        # Log LLM interaction (INFRA-002)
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
        )

        # Parse JSON response
        parsed_content = self._parse_response(content)

        # Build output
        output_data = {
            "success": True,
            "agent_id": "trainer",
            "agent_name": "Lucas (Trainer)",
            "mode": mode,
            "artifact_type": artifact_type,
            "deliverable_type": artifact_type,
            "execution_id": execution_id,
            "project_id": project_id,
            "content": parsed_content,
            "metadata": {
                "tokens_used": tokens_used,
                "cost_usd": getattr(self, '_total_cost', 0.0),
                "model": model_used,
                "provider": provider_used,
                "execution_time_seconds": round(execution_time, 2),
                "content_length": len(content),
                "generated_at": datetime.now().isoformat(),
            },
        }

        return output_data

    def _get_rag_context(self, project_id: int = 0) -> str:
        """Fetch RAG context for training best practices."""
        if not RAG_AVAILABLE:
            return ""
        try:
            query = "Salesforce training best practices user adoption"
            rag_context = get_salesforce_context(query, n_results=3, agent_type="trainer", project_id=project_id or None)
            logger.info(f"RAG context loaded ({len(rag_context)} chars)")
            return rag_context
        except Exception as e:
            logger.warning(f"RAG unavailable: {e}")
            return ""

    def _call_llm(self, prompt: str, execution_id: int = 0, max_tokens: int = 16000) -> tuple:
        """
        Call LLM via llm_service.

        Returns:
            tuple of (content, tokens_used, input_tokens, model_used, provider_used)
        """
        if LLM_SERVICE_AVAILABLE:
            logger.debug("Calling LLM via llm_service")
            response = generate_llm_response(prompt, agent_type="trainer", max_tokens=max_tokens, temperature=0.3, execution_id=execution_id)
            exiger_reponse(response, "lucas")  # F1 : un appel en échec n'est jamais un livrable vide
            self._total_cost += response.get('cost_usd', 0.0)
            return (
                response.get('content', ''),
                response.get('tokens_used', 0),
                response.get('input_tokens', 0),
                response.get('model', 'unknown'),
                response.get('provider', 'unknown'),
            )

        # cla:CRASH-02 / kim:PROD-03 — sans ce raise, la methode retournait None
        # et l'appelant plantait sur `TypeError: cannot unpack non-iterable
        # NoneType`. Echec net et nomme plutot que None silencieux.
        raise RuntimeError(
            "TrainerAgent: llm_service indisponible "
            "(app.services.llm_service non importable) — aucun provider LLM"
        )

    def _parse_response(self, content: str) -> Any:
        """Objet JSON de la réponse (fonction commune, correctifs Vauclerc lot A).

        Avant : un échec d'analyse était rangé `{"raw_content", "parse_error": True}` et la
        section 10 du SDS sortait vide sans le dire. Désormais `SortieIllisibleError` remonte :
        `run()` rend `success: False` avec la cause, l'orchestrateur trace l'échec.
        """
        return lire_sortie_json(content, "lucas")

    def _log_interaction(
        self,
        mode: str,
        prompt: str,
        content: str,
        execution_id: int,
        input_tokens: int,
        tokens_used: int,
        model_used: str,
        provider_used: str,
        execution_time: float,
    ) -> None:
        """Log LLM interaction for debugging (INFRA-002)."""
        if not LLM_LOGGER_AVAILABLE:
            return
        try:
            log_llm_interaction(
                agent_id="lucas",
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
                error_message=None,
            )
            logger.debug("LLM interaction logged (INFRA-002)")
        except Exception as e:
            logger.warning(f"Failed to log LLM interaction: {e}")


# ============================================================================
# CLI MODE -- Backward compatibility for subprocess invocation
# ============================================================================
if __name__ == "__main__":
    import sys
    import argparse
    from pathlib import Path

    # Ensure backend is on sys.path for CLI mode
    _backend_dir = str(Path(__file__).resolve().parent.parent.parent)
    if _backend_dir not in sys.path:
        sys.path.insert(0, _backend_dir)

    # Re-import after sys.path fix (module-level imports may have failed in CLI mode)
    if not LLM_SERVICE_AVAILABLE:
        try:
            from app.services.llm_service import generate_llm_response, LLMProvider, exiger_reponse
            LLM_SERVICE_AVAILABLE = True
        except ImportError:
            pass

    if not RAG_AVAILABLE:
        try:
            from app.services.rag_service import get_salesforce_context
            RAG_AVAILABLE = True
        except ImportError:
            pass

    parser = argparse.ArgumentParser(description='Lucas Trainer Agent - Two Modes')
    parser.add_argument('--mode', required=True, choices=['sds_strategy', 'delivery'],
                        help='sds_strategy: Training strategy for SDS | delivery: Concrete materials')
    parser.add_argument('--input', required=True, help='Input JSON file')
    parser.add_argument('--output', required=True, help='Output JSON file')
    parser.add_argument('--execution-id', type=int, default=0)
    parser.add_argument('--project-id', type=int, default=0)
    parser.add_argument('--use-rag', action='store_true', default=True)

    args = parser.parse_args()

    try:
        logger.info("Reading input from %s...", args.input)
        with open(args.input, 'r', encoding='utf-8') as f:
            input_content = f.read()
        logger.info("Read %d characters", len(input_content))

        agent = TrainerAgent()
        result = agent.run({
            "mode": args.mode,
            "input_content": input_content,
            "execution_id": args.execution_id,
            "project_id": args.project_id,
        })

        if result.get("success"):
            Path(args.output).parent.mkdir(parents=True, exist_ok=True)
            with open(args.output, 'w', encoding='utf-8') as f:
                json.dump(result, f, indent=2, ensure_ascii=False)

            logger.info("SUCCESS: Output saved to %s", args.output)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            sys.exit(0)
    except Exception as e:
        logger.error("ERROR: %s", str(e), exc_info=True)
        sys.exit(1)
