#!/usr/bin/env python3
"""
Salesforce Business Analyst (Olivia) Agent - Refactored Version
Generates Use Cases (UC) from a single Business Requirement (BR)
Uses RAG for Salesforce best practices enrichment

P3 Refactoring: Transformed from subprocess-only script to importable class.
Can be used via direct import (BusinessAnalystAgent.run()) or CLI.
"""

import time
import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional

from app.services.noms_cas_usage import (  # S4, S7
    CAS_PAR_EXIGENCE_DEFAUT, besoins_sans_nom, completer_noms, lire_groupes, valider_cas_par_exigence)
from app.services.retour_client import ajouter_retour_client  # UI lot A / A3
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


# LLM Logger for debugging (INFRA-002)
try:
    from app.services.llm_logger import log_llm_interaction
    LLM_LOGGER_AVAILABLE = True
except ImportError:
    LLM_LOGGER_AVAILABLE = False
    def log_llm_interaction(*args, **kwargs): pass

# JSON Cleaner for robust parsing (F-081)
try:
    from app.utils.json_cleaner import clean_llm_json_response
    JSON_CLEANER_AVAILABLE = True
except ImportError:
    JSON_CLEANER_AVAILABLE = False
    def clean_llm_json_response(s): return None, "JSON cleaner not available"

# RAG Service
try:
    from app.services.rag_service import get_salesforce_context
    RAG_AVAILABLE = True
except ImportError:
    RAG_AVAILABLE = False

# Prompt Service for externalized prompts
from prompts.prompt_service import PromptService
PROMPT_SERVICE = PromptService()

# ============================================================================
# PROMPT: BR -> USE CASES (~100 lines)
def get_uc_generation_prompt(br: dict, rag_context: str = "", max_cas: int = CAS_PAR_EXIGENCE_DEFAUT) -> str:
    br_id = br.get('id', 'BR-XXX')
    br_title = br.get('title', br.get('requirement', '')[:50])
    br_description = br.get('description', br.get('requirement', ''))
    br_category = br.get('category', 'OTHER')
    br_stakeholder = br.get('stakeholder', br.get('metadata', {}).get('stakeholder', 'Business User'))

    # PRPT-01 metadata if available
    br_metadata = br.get('metadata', br.get('br_metadata', {}))
    br_fields = br_metadata.get('fields', [])
    br_rules = br_metadata.get('validation_rules', [])

    metadata_section = ""
    if br_fields or br_rules:
        metadata_section = f"""
## EXTRACTED DETAILS FROM BR
- **Fields mentioned**: {', '.join(br_fields) if br_fields else 'None specified'}
- **Validation rules**: {', '.join(br_rules) if br_rules else 'None specified'}
"""

    rag_section = ""
    if rag_context:
        # Truncate RAG context to avoid verbosity
        rag_section = f"""
## SALESFORCE CONTEXT (use for field names and patterns)
{rag_context[:1500]}
"""

    return PROMPT_SERVICE.render("olivia_ba", "generate", {
        "br_id": br_id,
        "br_title": br_title,
        "br_category": br_category,
        "br_stakeholder": br_stakeholder,
        "br_description": br_description,
        "metadata_section": metadata_section,
        "rag_section": rag_section,
        "br_id_suffix": br_id[3:] if len(br_id) > 3 else "XXX",
        **_variables_nombre(max_cas),
    })


# F-081: Batch mode prompt for processing 2 BRs at once
def get_uc_generation_prompt_batch(brs: list, rag_context: str = "", max_cas: int = CAS_PAR_EXIGENCE_DEFAUT) -> str:
    """Generate UC prompt for 1 or 2 BRs at once (F-081 optimization)"""
    br_sections = []
    br_ids = []

    for br in brs:
        br_id = br.get('id', 'BR-XXX')
        br_ids.append(br_id)
        br_title = br.get('title', br.get('requirement', '')[:50])
        br_description = br.get('description', br.get('requirement', ''))
        br_category = br.get('category', 'OTHER')
        br_stakeholder = br.get('stakeholder', br.get('metadata', {}).get('stakeholder', 'Business User'))

        br_metadata = br.get('metadata', br.get('br_metadata', {}))
        br_fields = br_metadata.get('fields', [])

        fields_text = f"Fields: {', '.join(br_fields)}" if br_fields else ""

        br_sections.append(f"""### {br_id}: {br_title}
- Category: {br_category} | Stakeholder: {br_stakeholder}
- {br_description[:500]}
{fields_text}""")

    brs_text = "\n\n".join(br_sections)
    br_count = len(brs)

    rag_section = f"\n## SALESFORCE CONTEXT\n{rag_context[:1200]}\n" if rag_context else ""

    return PROMPT_SERVICE.render("olivia_ba", "generate_batch", {
        "br_count": str(br_count),
        "brs_text": brs_text,
        "rag_section": rag_section,
        **_variables_nombre(max_cas),
    })


def _variables_nombre(max_cas: int) -> dict:
    """S7 : le maximum choisi par le client, tel que les deux gabarits l'écrivent."""
    return {"uc_max": str(max_cas), "uc_pluriel": "S" if max_cas > 1 else ""}


# ============================================================================
# BUSINESS ANALYST AGENT CLASS -- Importable + CLI compatible
# ============================================================================
class BusinessAnalystAgent(BaseAgent):
    """
    Olivia (Business Analyst) Agent - Use Case Generation from BRs.

    P3 refactoring: importable class replacing subprocess-only script.
    Used by agent_executor.py for direct invocation (no subprocess overhead).

    Modes:
        - generate_uc: Generate Use Cases from Business Requirements
          (supports single BR and batch BR input via F-081)
        - noms_objets: tell which custom object names designate the same object (S4)

    Usage (import):
        agent = BusinessAnalystAgent()
        result = agent.run({"mode": "generate_uc", "input_content": '{"business_requirement": {...}}'})

    Usage (CLI):
        python salesforce_business_analyst.py --input input.json --output output.json
    """

    # P10 : identité (single source of truth)
    agent_id = 'olivia'
    agent_type = 'ba'
    display_name = 'Olivia (BA)'

    VALID_MODES = ("generate_uc", "noms_objets")

    SYSTEM_PROMPT = (
        "You are Olivia, a Senior Salesforce Business Analyst. "
        "Generate detailed Use Cases from the Business Requirement. "
        "Output ONLY valid JSON."
    )


    def run(self, task_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main entry point. Executes the agent and returns structured result.

        Args:
            task_data: dict with keys:
                - mode: "generate_uc" (default)
                - input_content: JSON string with BR data
                - execution_id: int (optional, default 0)
                - project_id: int (optional, default 0)

        Returns:
            dict with agent output including "success" key.
            On success: full output dict with agent_id, content, metadata, etc.
            On failure: {"success": False, "error": "..."}
        """
        mode = task_data.get("mode", "generate_uc")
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
            logger.error(f"BusinessAnalystAgent error in mode '{mode}': {e}", exc_info=True)
            return {"success": False, "error": str(e)}

    def _execute(
        self,
        mode: str,
        input_content: str,
        execution_id: int,
        project_id: int,
    ) -> Dict[str, Any]:
        """Core execution logic for UC generation."""
        start_time = time.time()

        # Parse input content
        input_data = self._parse_input(input_content)

        if mode == "noms_objets":
            return self._regrouper_noms(input_data, execution_id, project_id, start_time)

        # Extract BR(s) from input
        brs = self._extract_brs(input_data)
        # S7 : maximum choisi par le client ; hors de 1 à 3, refusé avant tout appel.
        max_cas = valider_cas_par_exigence(input_data.get("max_cas_par_exigence", CAS_PAR_EXIGENCE_DEFAUT))
        batch_mode = len(brs) > 1
        br_ids = [br.get('id', 'BR-XXX') for br in brs]
        br = brs[0]
        br_id = br_ids[0]

        logger.info(f"BusinessAnalystAgent processing {len(brs)} BR(s): {', '.join(br_ids)}")

        # Get RAG context
        rag_context = self._get_rag_context(br, project_id=project_id)

        # Build prompt (single or batch)
        # kim:PROD-01 — sans le `else`, un lot mono-BR (tout projet a nombre
        # impair de BR, l'orchestrateur batchant par 2) levait un
        # UnboundLocalError sur `prompt` et perdait ses UC en silence.
        if batch_mode:
            prompt = get_uc_generation_prompt_batch(brs, rag_context, max_cas)
        else:
            prompt = get_uc_generation_prompt(br, rag_context, max_cas)
        if input_data.get("demande_changement"):  # S17 : reprise des cas pour une demande approuvée
            prompt = f"{prompt}\n\n{input_data['demande_changement']}"
        prompt = ajouter_retour_client(prompt, getattr(self, "_retour_client", None))
        logger.info(f"BusinessAnalystAgent prompt_size={len(prompt)} chars")

        # Call LLM
        content, tokens_used, input_tokens, model_used, provider_used, cost_usd = self._call_llm(
            prompt, self.SYSTEM_PROMPT, execution_id=execution_id
        )

        execution_time = time.time() - start_time
        logger.info(
            f"BusinessAnalystAgent generated {len(content)} chars in {execution_time:.1f}s, "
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

        # Parse JSON response (with json_cleaner and batch support)
        parsed_content, uc_count = self._parse_response(content, br_id, br_ids, batch_mode)

        # S4 : un besoin sans nom est redemandé une fois ; ce qui reste est compté et signalé.
        ucs = parsed_content.get("use_cases") or [] if isinstance(parsed_content, dict) else []
        sans_nom, jetons_noms = self._redemander_noms(ucs, execution_id)
        tokens_used += jetons_noms

        # Build output
        output_data = {
            "success": True,
            "agent_id": "ba",
            "agent_name": "Olivia (Business Analyst)",
            "execution_id": execution_id,
            "project_id": project_id,
            "deliverable_type": "use_case_specification",
            "parent_br": br_id,
            "content": parsed_content,
            "metadata": {
                "tokens_used": tokens_used,
                "cost_usd": getattr(self, '_total_cost', 0.0),
                "model": model_used,
                "provider": provider_used,
                "execution_time_seconds": round(execution_time, 2),
                "content_length": len(content),
                "uc_count": uc_count,
                "besoins_sans_nom": sans_nom,
                "rag_used": bool(rag_context),
                "rag_context_length": len(rag_context),
                "generated_at": datetime.now().isoformat(),
            },
        }

        return output_data

    @staticmethod
    def _lire_json(content: str) -> Any:
        if JSON_CLEANER_AVAILABLE:
            lu, erreur = clean_llm_json_response(content)
            if lu is None:
                raise ValueError(f"réponse illisible : {erreur}")
            return lu
        return json.loads(content)

    def _redemander_noms(self, ucs: list, execution_id: int) -> tuple:
        """S4 : (besoins encore sans nom, jetons). Aucun appel si tous sont nommés."""
        manquants = besoins_sans_nom(ucs)
        if not manquants:
            return 0, 0
        lignes = "\n".join(
            f"- uc={uc.get('id')} i={i} type={uc['sf_needs'][i].get('type')} — {uc.get('title', '')}"
            f" ({uc.get('sf_automation') or '-'}; {', '.join(str(o) for o in uc.get('sf_objects') or [])})"
            for uc, i in manquants)
        prompt = PROMPT_SERVICE.render("olivia_ba", "noms", {
            "besoins_text": lignes})
        content, jetons, entree, modele, fournisseur, _cout = self._call_llm(
            prompt, self.SYSTEM_PROMPT, execution_id=execution_id)
        self._log_interaction(mode="noms", prompt=prompt, content=content, execution_id=execution_id,
                              input_tokens=entree, tokens_used=jetons, model_used=modele,
                              provider_used=fournisseur, execution_time=0.0)
        try:
            reste = completer_noms(ucs, self._lire_json(content))
        except ValueError as e:
            logger.error(f"[S4] noms redemandés illisibles : {e}")
            reste = len(manquants)
        if reste:
            logger.error(f"[S4] {reste} besoin(s) sans nom sur {len(manquants)} après une seconde demande")
        return reste, jetons

    def _regrouper_noms(self, input_data: Dict, execution_id: int, project_id: int, debut: float) -> Dict[str, Any]:
        """S4 : lesquels des noms employés désignent le même objet. Réponse illisible : échec nommé."""
        noms = input_data["noms"]
        prompt = PROMPT_SERVICE.render("olivia_ba", "noms_objets", {
            "noms_text": "\n".join(f"- {n}: {' ; '.join(titres[:4])}" for n, titres in noms.items())})
        content, jetons, entree, modele, fournisseur, _cout = self._call_llm(
            prompt, self.SYSTEM_PROMPT, execution_id=execution_id)
        duree = time.time() - debut
        self._log_interaction(mode="noms_objets", prompt=prompt, content=content, execution_id=execution_id,
                              input_tokens=entree, tokens_used=jetons, model_used=modele,
                              provider_used=fournisseur, execution_time=duree)
        return {
            "success": True, "agent_id": "ba", "agent_name": "Olivia (Business Analyst)",
            "execution_id": execution_id, "project_id": project_id, "deliverable_type": "noms_objets",
            "content": {"groups": lire_groupes(self._lire_json(content), noms)},
            "metadata": {"tokens_used": jetons, "model": modele, "provider": fournisseur,
                         "execution_time_seconds": round(duree, 2)},
        }

    def _parse_input(self, input_content: str) -> Dict:
        """Parse input content string to dict."""
        try:
            return json.loads(input_content) if isinstance(input_content, str) else input_content
        except (json.JSONDecodeError, TypeError):
            # Wrap raw text as a minimal BR for tester compatibility
            return {
                "business_requirement": {
                    "id": "BR-001",
                    "title": "Auto-generated from raw input",
                    "description": input_content if isinstance(input_content, str) else str(input_content),
                    "category": "OTHER",
                    "stakeholder": "Business User",
                }
            }

    def _extract_brs(self, input_data: Dict) -> list:
        """Extract list of BR dicts from input data (single or batch)."""
        if 'business_requirements' in input_data:
            # Batch mode: list of BRs
            return input_data['business_requirements']
        elif 'business_requirement' in input_data:
            return [input_data['business_requirement']]
        elif 'id' in input_data and str(input_data.get('id', '')).startswith('BR-'):
            return [input_data]
        else:
            raise ValueError("Input must contain business_requirement(s) with 'id' starting with 'BR-'")

    def _get_rag_context(self, br: Dict, project_id: int = 0) -> str:
        """Fetch RAG context based on BR content."""
        if not RAG_AVAILABLE:
            return ""
        try:
            query = f"Salesforce {br.get('category', '')} {br.get('title', '')} {br.get('description', '')}"
            logger.debug(f"Querying RAG: {query[:80]}...")
            rag_context = get_salesforce_context(query[:500], n_results=5, agent_type="business_analyst", project_id=project_id or None)
            logger.info(f"RAG context: {len(rag_context)} chars")
            return rag_context
        except Exception as e:
            logger.warning(f"RAG error: {e}")
            return ""

    def _call_llm(self, prompt: str, system_prompt: str, execution_id: int = 0) -> tuple:
        """
        Call LLM via llm_service or direct Anthropic fallback.

        Returns:
            tuple of (content, tokens_used, input_tokens, model_used, provider_used, cost_usd)
        """
        if LLM_SERVICE_AVAILABLE:
            logger.debug("Calling LLM via llm_service (BA tier)")
            response = generate_llm_response(
                prompt=prompt,
                agent_type="ba",
                system_prompt=system_prompt,
                # Atelier 28/11 (exec. 19, Sonnet 5.5) : 3 lots d'UC sur 15 coupes a 8 000 jetons.
                max_tokens=16000,
                temperature=0.4,
                execution_id=execution_id,
            )
            exiger_reponse(response, "olivia")  # F1 : un appel en échec n'est jamais un livrable vide
            cost_usd = response.get("cost_usd", 0.0)
            self._total_cost += cost_usd
            return (
                response["content"],
                response["tokens_used"],
                response.get("input_tokens", 0),
                response["model"],
                response["provider"],
                cost_usd,
            )

        # cla:CRASH-02 — sans ce raise, la methode retournait None et
        # l'appelant plantait sur `TypeError: cannot unpack non-iterable
        # NoneType`. Echec net et nomme plutot que None silencieux.
        raise RuntimeError(
            "BusinessAnalystAgent: llm_service indisponible "
            "(app.services.llm_service non importable) — aucun provider LLM"
        )

    def _parse_response(self, content: str, br_id: str, br_ids: list, batch_mode: bool) -> tuple:
        """
        Parse JSON from LLM response with json_cleaner and batch support (F-081).

        Returns:
            tuple of (parsed_content dict, uc_count int)
        """
        # cla:CRASH-03 — ces deux variables n'etaient affectees que dans la
        # branche batch : toute reponse mono-BR (ou json_cleaner absent) levait
        # un UnboundLocalError non rattrape par le `except JSONDecodeError`.
        parsed_content = None
        uc_count = 0
        try:
            # Use robust json_cleaner if available
            if JSON_CLEANER_AVAILABLE:
                parsed_content, parse_error = clean_llm_json_response(content)
                if parsed_content is None:
                    raise json.JSONDecodeError(parse_error or "Parse error", content, 0)
            else:
                parsed_content = json.loads(content)
            # F-081: Handle batch response format {"results": [...]}
            if (isinstance(parsed_content, dict)
                    and 'results' in parsed_content
                    and isinstance(parsed_content['results'], list)):
                # Batch response - flatten all use_cases with their parent_br
                all_use_cases = []
                for result in parsed_content['results']:
                    parent_br = result.get('parent_br', br_id)
                    for uc in result.get('use_cases', []):
                        uc['parent_br'] = parent_br
                        all_use_cases.append(uc)
                parsed_content = {"use_cases": all_use_cases, "batch_mode": True, "parent_brs": br_ids}
                uc_count = len(all_use_cases)
                logger.info(f"Batch mode: Generated {uc_count} Use Cases for {len(br_ids)} BRs")
            elif isinstance(parsed_content, dict):
                # Mono-BR : format {"parent_br": ..., "use_cases": [...]}
                uc_count = len(parsed_content.get('use_cases', []))
                logger.info(f"Single mode: Generated {uc_count} Use Cases for {br_id}")
            return parsed_content, uc_count

        except json.JSONDecodeError as e:
            logger.warning(f"JSON parse error: {e}")
            return {"raw": content, "parse_error": str(e)}, 0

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
                agent_id="olivia",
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
                execution_time_seconds=execution_time,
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

    parser = argparse.ArgumentParser(description='Olivia BA Agent - UC Generation')
    parser.add_argument('--input', required=True, help='Input JSON file with BR')
    parser.add_argument('--output', required=True, help='Output JSON file path')
    parser.add_argument('--execution-id', type=int, default=0, help='Execution ID')
    parser.add_argument('--project-id', type=int, default=0, help='Project ID')
    parser.add_argument('--use-rag', action='store_true', default=True, help='Use RAG for context')
    parser.add_argument('--mode', default='generate_uc', help='Agent mode')

    args = parser.parse_args()

    try:
        logger.info("Reading BR from %s...", args.input)
        with open(args.input, 'r', encoding='utf-8') as f:
            input_content = f.read()
        logger.info("Read %d characters", len(input_content))

        agent = BusinessAnalystAgent()
        result = agent.run({
            "mode": args.mode,
            "input_content": input_content,
            "execution_id": args.execution_id,
            "project_id": args.project_id,
        })

        if result.get("success"):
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
