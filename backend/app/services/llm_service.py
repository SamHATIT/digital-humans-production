"""
LLM Service — thin wrapper around LLMRouterService (session3 / Agent C).

Historique : ce module hébergeait auparavant une classe LLMService de 752 lignes
qui dupliquait ANTHROPIC_MODELS / AGENT_TIER_MAP / continuation logic / pricing.
Depuis C-0, la source de vérité unique est `config/llm_routing.yaml` consommée
par `app.services.llm_router_service.LLMRouterService`.

Symbols publics conservés pour backward compatibility :
    - generate_llm_response(...)           — appel sync, utilisé par tous les agents
    - generate_llm_response_async(...)     — appel async (sds_section_writer)
    - generate_json_response(...)          — wrapper qui parse la sortie en JSON
    - LLMProvider (enum)                   — importé par les agents pour compat signatures
"""

import logging
from contextlib import contextmanager
from contextvars import ContextVar, Token
from enum import Enum
from functools import lru_cache
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# VAGUE B / LOT B1 — proprietaire des credits
# ---------------------------------------------------------------------------
# Defaut mesure le 02/09 : `credit_transactions` = 0 ligne pour 222
# `llm_interactions` sur 30 jours. Aucun appel ne renseignait `user_id`, et le
# routeur sautait silencieusement ses crochets de credit dans ce cas.
#
# Deux sources de verite, dans cet ordre :
#   1. `execution_id` -> `executions.user_id` (colonne NOT NULL, renseignee sur
#      131/131 lignes en production) : c'est le chemin de tous les agents, qui
#      passent deja `execution_id` a chaque appel ;
#   2. la variable de contexte ci-dessous, posee par l'orchestrateur pour la
#      duree d'une execution : elle couvre les rares appels du meme run qui ne
#      portent pas d'`execution_id` (`sds_section_writer`, par exemple).
#
# Faute des deux, l'appel leve `CreditOwnerMissingError` en nommant l'appelant.

_proprietaire_credits: ContextVar[Optional[int]] = ContextVar(
    "proprietaire_credits", default=None
)


def set_credit_owner(user_id: Optional[int]) -> Token:
    """Fixe le proprietaire des credits du contexte courant. Rend un jeton."""
    return _proprietaire_credits.set(user_id)


def reset_credit_owner(token: Token) -> None:
    _proprietaire_credits.reset(token)


@contextmanager
def credit_owner(user_id: Optional[int]):
    """Version context manager de :func:`set_credit_owner`."""
    token = set_credit_owner(user_id)
    try:
        yield
    finally:
        reset_credit_owner(token)


def _resolve_user_for_execution(execution_id: int, db=None) -> Optional[int]:
    """Lit `executions.user_id`. Rend None si l'execution n'existe pas.

    Volontairement SANS cache, a la difference de `_resolve_tier_for_execution`
    juste en dessous : un cache indexe par `execution_id` survit au
    `drop_all`/`create_all` des tests (les sequences repartent a 1) et
    attribuerait alors les credits d'une execution a l'utilisateur d'une autre.
    La requete est un acces par cle primaire, negligeable devant un appel LLM.
    """
    if not execution_id:
        return None
    from app.models.execution import Execution

    if db is not None:
        execution = db.query(Execution).filter(Execution.id == execution_id).first()
        return execution.user_id if execution else None

    from app.database import SessionLocal

    session = SessionLocal()
    try:
        execution = (
            session.query(Execution).filter(Execution.id == execution_id).first()
        )
        return execution.user_id if execution else None
    finally:
        session.close()


def _resoudre_proprietaire(
    clean_kwargs: Dict[str, Any],
    execution_id: Optional[int],
    db=None,
    profondeur_appelant: int = 3,
) -> None:
    """Renseigne `clean_kwargs["user_id"]`, ou leve en nommant l'appelant."""
    from app.services.llm_router_service import (
        CreditOwnerMissingError,
        nommer_appelant,
    )

    sans_compte = bool(clean_kwargs.get("sans_compte", False))
    user_id = clean_kwargs.get("user_id")

    if user_id is None and execution_id:
        user_id = _resolve_user_for_execution(execution_id, db=db)
    if user_id is None:
        user_id = _proprietaire_credits.get()

    if sans_compte:
        if user_id is not None:
            raise CreditOwnerMissingError(
                "appel LLM incoherent : sans_compte=True avec un proprietaire "
                f"resolu (user_id={user_id}). Appelant : "
                f"{nommer_appelant(profondeur_appelant)}."
            )
        return

    if user_id is None:
        raise CreditOwnerMissingError(
            "appel LLM sans proprietaire de credits : "
            f"agent_type={clean_kwargs.get('agent_type') or 'inconnu'!r}, "
            f"execution_id={execution_id!r}, "
            f"appelant={nommer_appelant(profondeur_appelant)}. "
            "Passer user_id, ou un execution_id resoluble, ou poser "
            "set_credit_owner(user_id) autour de l'appel ; pour le chemin "
            "public sans compte, passer sans_compte=True."
        )
    clean_kwargs["user_id"] = user_id


# ---------------------------------------------------------------------------
# Tier resolution helpers (Phase 3.4 — tier-based LLM routing)
# ---------------------------------------------------------------------------
# Cached by execution_id : un SDS = ~7 LLM calls Marcus, ~5 Olivia, etc. On
# ne veut pas requêter DB à chaque appel. Dans une exécution donnée, le tier
# du user est figé (changement Stripe ne s'applique qu'aux runs suivants).

@lru_cache(maxsize=512)
def _resolve_tier_for_execution(execution_id: int) -> Optional[str]:
    """Look up subscription_tier from execution_id → project → user.

    Returns the tier string (free/pro/team/enterprise) or None on any error
    (lookup failure, missing user, etc.). None means "no tier-based override
    will be applied" — equivalent to pre-Phase 3.4 behavior.
    """
    if not execution_id:
        return None
    try:
        from app.database import SessionLocal
        from app.models.execution import Execution
        from app.models.project import Project
        from app.models.user import User

        db = SessionLocal()
        try:
            execution = db.query(Execution).filter(Execution.id == execution_id).first()
            if not execution or not execution.project_id:
                return None
            project = db.query(Project).filter(Project.id == execution.project_id).first()
            if not project or not project.user_id:
                return None
            user = db.query(User).filter(User.id == project.user_id).first()
            if not user:
                return None
            tier = (user.subscription_tier or "free").lower().strip()
            return tier
        finally:
            db.close()
    except Exception as e:
        logger.warning("Tier resolution failed for execution %s: %s", execution_id, e)
        return None


def invalidate_tier_cache(execution_id: Optional[int] = None) -> None:
    """Invalidate cached tier(s). Called by Stripe webhook on subscription change."""
    _resolve_tier_for_execution.cache_clear()


# ---------------------------------------------------------------------------
# FEAT-LANG-001 — directive de langue projet injectee dans le system prompt
# ---------------------------------------------------------------------------
# Probleme : brief FR -> toutes les specs sorties en EN (aucune directive de
# langue transmise aux agents). Resolution par execution_id -> project.language,
# cachee comme le tier (le langage d'un projet ne change pas en cours de run).

_LANGUAGE_NAMES = {
    "fr": "French (francais)",
    "de": "German (Deutsch)",
    "es": "Spanish (espanol)",
    "it": "Italian (italiano)",
    "pt": "Portuguese (portugues)",
    "nl": "Dutch (Nederlands)",
}


@lru_cache(maxsize=512)
def _resolve_language_for_execution(execution_id: int) -> Optional[str]:
    """Look up project.language from execution_id. None = pas de directive."""
    if not execution_id:
        return None
    try:
        from app.database import SessionLocal
        from app.models.execution import Execution
        from app.models.project import Project

        db = SessionLocal()
        try:
            execution = db.query(Execution).filter(Execution.id == execution_id).first()
            if not execution or not execution.project_id:
                return None
            project = db.query(Project).filter(Project.id == execution.project_id).first()
            if not project:
                return None
            lang = (getattr(project, "language", None) or "").lower().strip()
            return lang or None
        finally:
            db.close()
    except Exception as e:
        logger.warning("Language resolution failed for execution %s: %s", execution_id, e)
        return None


def _apply_language_directive(system_prompt: Optional[str], execution_id: Optional[int]) -> Optional[str]:
    """Append une directive de langue au system prompt si project.language != en."""
    lang = _resolve_language_for_execution(execution_id) if execution_id else None
    if not lang or lang in ("en", "en-us", "en-gb"):
        return system_prompt
    lang_name = _LANGUAGE_NAMES.get(lang, lang)
    directive = (
        f"LANGUAGE DIRECTIVE: Write ALL deliverable content (titles, descriptions, "
        f"summaries, explanatory text, test case descriptions, documentation) in {lang_name}. "
        f"KEEP in English: Salesforce API names, code, JSON keys, field api_names, "
        f"class/method names, and technical identifiers."
    )
    return f"{system_prompt}\n\n{directive}" if system_prompt else directive


class LLMProvider(str, Enum):
    """Kept for backward-compat with agent imports (`from ... import LLMProvider`)."""
    OPENAI = "openai"
    ANTHROPIC = "anthropic"


# === DEBUG LOGGING FOR AGENT TESTS ===
def _log_llm_debug(step: str, data: dict):
    """Log LLM data to debug file if AGENT_TEST_LOG_FILE is set (preserved from V1)."""
    import os
    import json as _json
    from pathlib import Path as _Path
    from datetime import datetime as _dt

    log_file = os.environ.get("AGENT_TEST_LOG_FILE")
    if not log_file:
        return
    try:
        log_path = _Path(log_file)
        existing = {"steps": []}
        if log_path.exists():
            with open(log_path, "r") as f:
                existing = _json.load(f)
        existing["steps"].append({
            "timestamp": _dt.now().isoformat(),
            "component": "llm_service",
            "step": step,
            "data": data,
        })
        with open(log_path, "w") as f:
            _json.dump(existing, f, indent=2, ensure_ascii=False)
    except Exception as e:
        logger.warning("LLM debug log error: %s", e)


def _strip_legacy_kwargs(kwargs: Dict[str, Any]) -> Dict[str, Any]:
    """
    Remove kwargs that the router doesn't accept but legacy callers still pass.

    `model`, `model_override`, `provider` are ignored : the router decides the
    model/provider based on `agent_type` + active profile (YAML).
    """
    out = dict(kwargs)
    for k in ("model", "model_override", "provider"):
        out.pop(k, None)
    return out


def _directives_systeme(
    system_prompt: Optional[str],
    clean_kwargs: Dict[str, Any],
    agent_type: str,
    execution_id: Optional[int],
) -> tuple:
    """Ajoute la directive de langue projet et l'etat de la plateforme.

    Sans `system_prompt_variable` (tous les appels du pipeline) : sur `system_prompt`,
    exactement comme avant le lot B2. Avec : sur la partie variable, pour que la partie
    fixe (mise en cache Anthropic) reste identique d'un appel a l'autre.
    """
    from app.services.platform_state import apply_platform_state

    if str(clean_kwargs.get("tache") or "").startswith("chat"):
        # G1 : le chat est rattaché à son exécution, mais la directive de langue du projet
        # vise les LIVRABLES (« Write ALL deliverable content in … ») ; le chat a sa propre
        # règle (langue de la question, `langue_reponse`). Elle ne lui est pas ajoutée.
        if clean_kwargs.get("system_prompt_variable") is None:
            return apply_platform_state(system_prompt, agent_type, execution_id), clean_kwargs
        variable = apply_platform_state(clean_kwargs["system_prompt_variable"], agent_type, execution_id)
        return system_prompt, {**clean_kwargs, "system_prompt_variable": variable}

    if clean_kwargs.get("system_prompt_variable") is None:
        system_prompt = _apply_language_directive(system_prompt, execution_id)
        return apply_platform_state(system_prompt, agent_type, execution_id), clean_kwargs
    variable = _apply_language_directive(clean_kwargs["system_prompt_variable"], execution_id)
    variable = apply_platform_state(variable, agent_type, execution_id)
    return system_prompt, {**clean_kwargs, "system_prompt_variable": variable}


class AppelLLMEchoue(RuntimeError):
    """Un appel LLM d'agent a échoué ou n'a rien rendu : jamais un livrable vide « réussi »."""


def exiger_reponse(response: Dict[str, Any], qui: str) -> Dict[str, Any]:
    """Mission F1 (05/12) — rend `response` si l'appel a réussi et porte un contenu.

    Sinon lève :class:`AppelLLMEchoue` avec la cause du routeur (règle 6). Constat :
    au rejeu Bolt de l'exécution 196, un délai dépassé (600 s) est revenu en
    `success=False` ; l'agent QA a lu `content` sans regarder `success` et a rendu un
    livrable vide marqué réussi. Aucun des 11 agents ne testait ce drapeau.

    Le chat du studio garde son traitement propre (il lit la réponse en échec pour
    lever les alertes fournisseur) : ce contrôle est appelé par les agents seulement.
    """
    if response.get("success", True) is False:
        raise AppelLLMEchoue(
            f"{qui} : appel LLM en échec ({response.get('provider') or '?'}/"
            f"{response.get('model') or '?'}) : {response.get('error') or 'cause non rendue'}")
    contenu = response.get("content")
    if not (contenu.strip() if isinstance(contenu, str) else contenu):
        raise AppelLLMEchoue(
            f"{qui} : réponse LLM vide ({response.get('provider') or '?'}/"
            f"{response.get('model') or '?'}, {response.get('tokens_used', 0)} jetons)")
    return response


def generate_llm_response(
    prompt: str,
    agent_type: str = "worker",
    system_prompt: Optional[str] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Sync LLM call. Delegates to LLMRouterService.generate().

    `execution_id` in kwargs triggers budget tracking via BudgetService.
    `project_id` is passed through for cost reporting.
    """
    from app.services.llm_router_service import get_llm_router

    router = get_llm_router()
    clean_kwargs = _strip_legacy_kwargs(kwargs)

    # Auto-create DB session for budget tracking if execution_id provided
    execution_id = clean_kwargs.get("execution_id")
    db_session = clean_kwargs.get("db")
    auto_created_db = False
    if execution_id and not db_session:
        try:
            from app.database import SessionLocal
            db_session = SessionLocal()
            auto_created_db = True
        except Exception:
            db_session = None

    # cla:CRASH-01 — the try/finally starts here, right after the session is
    # created: everything that can raise between creation and the LLM call
    # (debug log, router.get_active_profile(), tier resolution, budget guard)
    # is now covered, so an auto-created session can never outlive the call.
    try:
        _log_llm_debug("llm_request", {
            "agent_type": agent_type,
            "profile": router.get_active_profile(),
            "max_tokens": clean_kwargs.get("max_tokens", 16000),
            "system_prompt_length": len(system_prompt) if system_prompt else 0,
            "user_prompt_length": len(prompt),
            "user_prompt_preview": prompt[:500],
        })

        # Auto-resolve subscription_tier from execution_id if not explicitly passed
        # (Phase 3.4 — tier-based LLM routing, cached per execution).
        if "subscription_tier" not in clean_kwargs and execution_id:
            resolved_tier = _resolve_tier_for_execution(execution_id)
            if resolved_tier:
                clean_kwargs["subscription_tier"] = resolved_tier
                logger.debug("Resolved tier=%s for execution=%s", resolved_tier, execution_id)

        # Garde budgetaire AVANT l'appel — arret dur (mod37, P1.1)
        if execution_id and db_session:
            from app.services.budget_service import BudgetService
            BudgetService(db_session).check_budget(execution_id)

        # B1 : proprietaire des credits. Resolu ici, une fois, pour tous les
        # agents — aucun d'eux ne passait `user_id` (grep `user_id=` sur
        # backend/agents/ : zero occurrence avant ce lot).
        clean_kwargs["agent_type"] = agent_type
        _resoudre_proprietaire(clean_kwargs, execution_id, db=db_session)

        # FEAT-LANG-001 (langue projet) et GATE-0BIS (etat plateforme Salesforce,
        # GUIDELINE_RAG_VEILLE_SF §3.2). Lot B2 : avec une partie variable, ces
        # directives vont dans la partie VARIABLE, la partie fixe reste cachable.
        system_prompt, clean_kwargs = _directives_systeme(system_prompt, clean_kwargs, agent_type, execution_id)

        response = router.generate(
            prompt=prompt,
            agent_type=agent_type,
            system_prompt=system_prompt,
            max_tokens=clean_kwargs.pop("max_tokens", 16000),
            temperature=clean_kwargs.pop("temperature", 0.7),
            **{k: v for k, v in clean_kwargs.items() if k in ("project_id", "execution_id", "user_id", "sans_compte", "subscription_tier", "cache_system", "system_prompt_variable", "tache", "force_tier")},
        )

        # Budget tracking post-call
        if execution_id and db_session and response.get("success"):
            try:
                from app.services.budget_service import BudgetService
                budget = BudgetService(db_session)
                # BILL-10 : on transmet le cout MESURE par le routeur plutot
                # que de le reestimer. `cost_usd` peut valoir 0.0 (modele
                # local) : c'est une mesure, pas une absence — d'ou le test
                # `is not None` et non un test de verite.
                cout_mesure = response.get("cost_usd")
                cost = budget.record_cost(
                    execution_id,
                    response.get("model") or response.get("provider", ""),
                    response.get("input_tokens", 0),
                    response.get("output_tokens", 0),
                    cost_usd=cout_mesure if cout_mesure is not None else None,
                )
                db_session.commit()
                logger.info("[Budget] +$%.4f (execution %d)", cost, execution_id)
            except Exception as e:
                logger.warning("Budget recording failed (non-blocking): %s", e)

        _log_llm_debug("llm_response", {
            "provider": response.get("provider"),
            "model": response.get("model"),
            "input_tokens": response.get("input_tokens"),
            "output_tokens": response.get("output_tokens"),
            "response_length": len(response.get("content", "")),
            "response_preview": (response.get("content", "") or "")[:1000],
            "stop_reason": response.get("stop_reason"),
            "continuations": response.get("continuations", 0),
        })
        return response
    finally:
        if auto_created_db and db_session:
            try:
                db_session.close()
            except Exception:
                pass


async def generate_llm_response_async(
    prompt: str,
    agent_type: str = "worker",
    system_prompt: Optional[str] = None,
    **kwargs,
) -> Dict[str, Any]:
    """Async variant — delegates to LLMRouterService.generate_async()."""
    from app.services.llm_router_service import get_llm_router

    router = get_llm_router()
    clean_kwargs = _strip_legacy_kwargs(kwargs)

    # Auto-resolve subscription_tier from execution_id (Phase 3.4)
    execution_id = clean_kwargs.get("execution_id")
    if "subscription_tier" not in clean_kwargs and execution_id:
        resolved_tier = _resolve_tier_for_execution(execution_id)
        if resolved_tier:
            clean_kwargs["subscription_tier"] = resolved_tier
            logger.debug("Resolved tier=%s for execution=%s (async)", resolved_tier, execution_id)

    # B1 : proprietaire des credits. `sds_section_writer` (seul appelant de
    # cette variante) ne porte pas d'`execution_id` : il est couvert par la
    # variable de contexte posee par l'orchestrateur.
    clean_kwargs["agent_type"] = agent_type
    _resoudre_proprietaire(clean_kwargs, execution_id)

    # FEAT-LANG-001 et GATE-0BIS (voir generate_llm_response, lot B2).
    system_prompt, clean_kwargs = _directives_systeme(system_prompt, clean_kwargs, agent_type, execution_id)

    return await router.generate_async(
        prompt=prompt,
        agent_type=agent_type,
        system_prompt=system_prompt,
        max_tokens=clean_kwargs.pop("max_tokens", 16000),
        temperature=clean_kwargs.pop("temperature", 0.7),
        **{k: v for k, v in clean_kwargs.items() if k in ("project_id", "execution_id", "user_id", "sans_compte", "subscription_tier", "cache_system", "system_prompt_variable", "tache", "force_tier")},
    )


def generate_json_response(
    prompt: str,
    agent_type: str = "worker",
    system_prompt: Optional[str] = None,
    agent_id: str = "unknown",
    mode: str = "unknown",
    **kwargs,
) -> Dict[str, Any]:
    """
    Generate LLM response and parse it as JSON with robust cleaning.

    Returns the same shape as generate_llm_response(), but `content` is the
    parsed JSON object (or `{"raw": ..., "parse_error": ...}` on failure) and
    `content_raw` holds the original string.
    """
    from app.utils.json_cleaner import clean_llm_json_response

    response = generate_llm_response(
        prompt=prompt,
        agent_type=agent_type,
        system_prompt=system_prompt,
        **kwargs,
    )

    raw_content = response.get("content", "")
    parsed, error = clean_llm_json_response(raw_content)
    if parsed is not None:
        response["content"] = parsed
        response["content_raw"] = raw_content
        response["json_parsed"] = True
        logger.debug("[%s/%s] JSON parsed successfully", agent_id, mode)
    else:
        response["content"] = {"raw": raw_content, "parse_error": error}
        response["content_raw"] = raw_content
        response["json_parsed"] = False
        logger.warning("[%s/%s] JSON parse failed: %s", agent_id, mode, error)
    return response
