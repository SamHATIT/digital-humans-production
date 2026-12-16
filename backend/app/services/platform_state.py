"""
Platform State directive injection (Gate 0bis - GUIDELINE_RAG_VEILLE_SF.md, layer 2).

Loads backend/config/platform_state.yaml (single source of truth) and builds
an agent-scoped PLATFORM STATE block appended to system prompts, mirroring
the FEAT-LANG-001 language-directive pattern in llm_service.

Scopes:
  full   -> code-gen/deploy agents: all directives + naming + retirements
  review -> QA reviewer: directives reformulated as a release-aware checklist
  short  -> architecture/analysis agents: naming + retirements only

Mission plateforme Fontanel (16/12/2026, §5) : le fichier ne porte plus de version figée
(`Summer 26` / `67.0`, mis à jour le 13/07). La version de référence vient de
`version_salesforce` : org connectée au projet, sinon dernière release du référentiel du coffre.
`{api_version}` dans une directive est remplacé par cette version. Référentiel illisible :
`VersionDeReferenceIntrouvable` est levée (l'appel échoue, rien n'est deviné).
"""
from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Optional

import yaml

logger = logging.getLogger(__name__)

_YAML_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "config",
    "platform_state.yaml",
)


@lru_cache(maxsize=1)
def _load_state() -> dict:
    try:
        with open(_YAML_PATH, "r", encoding="utf-8") as f:
            return yaml.safe_load(f).get("platform_state", {})
    except Exception as exc:  # never break an LLM call because of this file
        logger.error("platform_state.yaml unreadable (%s) - injection disabled", exc)
        return {}


def _scope_for(agent_type: str, state: dict) -> Optional[str]:
    scope = state.get("scope", {})
    at = (agent_type or "").lower()
    for name in ("full", "review", "design", "short"):
        if at in [s.lower() for s in scope.get(name, [])]:
            return name
    return None


@lru_cache(maxsize=64)
def _build_block(scope_name: str, release: str, api: str) -> str:
    state = _load_state()
    header = f"PLATFORM STATE (reference: Salesforce {release}, API {api}):"
    lines = []

    if scope_name == "full":
        lines += [f"- {d}".replace("{api_version}", api) for d in state.get("directives", [])]
        lines += [f"- {n}" for n in state.get("naming", [])]
    elif scope_name == "review":
        lines.append("RELEASE-AWARE REVIEW CHECKLIST - flag as an issue any of the following in reviewed code:")
        lines.append("- Any without sharing class lacking a documented justification (with sharing is the default since Summer 26).")
        lines.append("- Redundant manual FLS/CRUD checks duplicating what user-mode DML already enforces, or unjustified AccessLevel.SYSTEM_MODE.")
        lines.append("- Any integration using SOAP login() or the Username-Password OAuth Flow (both retiring).")
        lines.append("- File downloads generated via data: URIs (blocked by Lightning Web Security).")
        lines.append(f"- Metadata/code targeting an API version below {api} without a declared project target_api_version.")
    elif scope_name == "design":
        lines += [f"- {d}" for d in state.get("directives_design", [])]
        lines += [f"- {n}" for n in state.get("naming", [])]
    elif scope_name == "short":
        lines += [f"- {n}" for n in state.get("naming", [])]

    rets = state.get("scheduled_retirements", [])
    if rets and scope_name in ("full", "design", "short"):
        parts = [r.get("feature", "?") + " (" + r.get("release", "?") + ")" for r in rets]
        lines.append("Scheduled retirements to design around: " + "; ".join(parts))

    return header + "\n" + "\n".join(lines) if lines else ""


def apply_platform_state(system_prompt: Optional[str], agent_type: Optional[str],
                         execution_id: Optional[int] = None) -> Optional[str]:
    """Append the scoped PLATFORM STATE block to a system prompt. No-op if agent out of scope.

    La version de référence est celle de l'exécution (org du projet, sinon coffre) ; une source
    illisible lève `version_salesforce.VersionDeReferenceIntrouvable`."""
    state = _load_state()
    if not state:
        return system_prompt
    scope_name = _scope_for(agent_type or "", state)
    if not scope_name:
        return system_prompt
    if system_prompt and "PLATFORM STATE (reference:" in system_prompt:
        return system_prompt  # idempotent - never inject twice
    from app.services.version_salesforce import version_de_l_execution
    ref = version_de_l_execution(execution_id)
    block = _build_block(scope_name, ref.release, ref.api_version)
    if not block:
        return system_prompt
    return f"{system_prompt}\n\n{block}" if system_prompt else block
