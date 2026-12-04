"""
Sophie Concierge Service — chat backend for the marketing-site widget.

Wraps the LLM router with everything the public endpoint needs:
  - load Sophie's "concierge" mode prompt from sophie_pm.yaml
  - render conversation history in the format Anthropic expects
  - call Claude Sonnet 4.6 with a tight token cap
  - parse the [META] trailer Sophie appends (intent / email / next_action)
  - persist every turn (user + assistant) to chat_logs
  - enforce a global daily budget (Redis counter, fail-soft if Redis down)
  - hash visitor IPs before storage (RGPD)

The HTTP layer (concierge_routes.py) handles rate-limiting, request shape,
and SSE streaming. This module stays HTTP-agnostic so it can be reused
later (e.g. by a "talk to Sophie from the Studio" feature, or batch
analysis of past conversations).
"""
import asyncio
import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

import yaml
from sqlalchemy.orm import Session

from sqlalchemy.exc import IntegrityError

from app.models.chat_log import ChatLog
from app.models.concierge_budget import ConciergeBudgetJour
from app.services.llm_router_service import LLMRequest, get_llm_router
from app.services.tier_config_service import get_tier_summary_text

logger = logging.getLogger(__name__)


# Configuration — kept module-level so tests can monkeypatch easily
PROMPT_PATH = Path(__file__).parent.parent.parent / "prompts" / "agents" / "sophie_pm.yaml"
HISTORY_TURNS_MAX = 20            # hard cap on conversation length per session
DAILY_BUDGET_USD = 20.0           # global ceiling, all sessions combined

# BILL-09 — le fournisseur du concierge, sous la forme DECLAREE dans le bloc
# `pricing` de config/llm_routing.yaml. L'ancienne valeur forcee,
# `anthropic/claude-sonnet-4-6`, n'y a pas de cle : chaque tour public etait
# compte 0 USD et le plafond ci-dessus ne montait jamais (mesure du 16/09).
# L'alias resout vers le model_id reellement servi, et il a un tarif.
FOURNISSEUR_CONCIERGE = "anthropic/claude-sonnet"

# « un cout monetaire nul n'est pas une capacite infinie » (audit L777) : le
# nombre de tours servis par jour est borne independamment du cout, sans quoi
# un modele local gratuit ouvrirait un service public illimite.
MAX_REQUETES_JOUR = int(os.getenv("DH_CONCIERGE_MAX_REQUETES_JOUR", "2000") or 2000)

# Estimation retenue par tour AVANT l'appel, en micro-dollars. Elle est
# reglee au cout mesure juste apres. Sans reservation prealable, N tours
# simultanes lisent le meme reste et passent tous.
ESTIMATION_TOUR_MICRO = int(os.getenv("DH_CONCIERGE_ESTIMATION_MICRO", "60000") or 60000)
# kim:COH-05 — no public default. A shipped, well-known salt makes the stored
# IP hashes reversible by dictionary, which breaks the RGPD commitment written
# into chat_log.py. Unset means the concierge refuses to serve, the same way
# journal_webhook.py refuses without JOURNAL_WEBHOOK_SECRET.
IP_SALT = os.getenv("CHAT_IP_SALT", "")

# Loaded once at module import — small file, no need to re-read on every call.
_PROMPT_CACHE: Optional[dict] = None


# ─────────────────────────────────────────────────────────────────────
# Result types
# ─────────────────────────────────────────────────────────────────────

@dataclass
class ConciergeReply:
    """What we send back to the visitor after one turn."""
    text: str                       # Sophie's reply, META block stripped
    intent: Optional[str] = None
    next_action: Optional[str] = None
    email_collected: Optional[str] = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0           # actual dollars (DB stores micro-cents)
    ended: bool = False             # True if Sophie said "end" or budget hit


# ─────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────

def _hash_ip(ip: str) -> str:
    """SHA-256 of (ip + salt). Reversible only with the salt, never stored raw.

    Raises RuntimeError when CHAT_IP_SALT is not configured: hashing with an
    empty or publicly known salt would be no protection at all (kim:COH-05).
    """
    if not IP_SALT:
        raise RuntimeError(
            "CHAT_IP_SALT is not configured — refusing to hash visitor IPs "
            "with an empty salt. Set CHAT_IP_SALT in the backend environment."
        )
    return hashlib.sha256(f"{ip}{IP_SALT}".encode("utf-8")).hexdigest()


def _load_concierge_prompt() -> dict:
    """Load and cache the concierge mode prompts from sophie_pm.yaml."""
    global _PROMPT_CACHE
    if _PROMPT_CACHE is not None:
        return _PROMPT_CACHE
    with open(PROMPT_PATH, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    mode = data.get("modes", {}).get("concierge")
    if not mode:
        raise RuntimeError("sophie_pm.yaml is missing the 'concierge' mode")
    _PROMPT_CACHE = mode
    return mode


def _render_history(turns: List[ChatLog], max_turns: int = HISTORY_TURNS_MAX) -> str:
    """Render the last N turns as a plain-text dialogue for the prompt."""
    recent = turns[-max_turns:]
    lines = []
    for t in recent:
        speaker = "Visitor" if t.role == "user" else "Sophie"
        lines.append(f"{speaker}: {t.message}")
    return "\n".join(lines) if lines else "(no prior turns — first message)"


# Sophie appends [META]{...json...} on its own line. Capture and strip.
#
# 25/11 (retour de Sam) : le plafond de 500 jetons coupait les reponses en
# plein milieu ; le bloc META, ecrit en dernier, etait alors tronque, la regex
# ne le reconnaissait plus et le visiteur voyait « [META]{"intent":... » brut
# dans la fenetre. Desormais TOUT ce qui suit « [META] » est retire du texte,
# meme tronque, et on recupere ce qui peut l'etre (email, intent).
_META_MARQUEUR = "[META]"
_META_PARTIEL_FIN_RE = re.compile(r"\[(?:M(?:E(?:T(?:A\]?)?)?)?)?\s*$")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CHAMP_META_RE = r'"{cle}"\s*:\s*"([^"]*)"'


def _split_message_and_meta(raw: str) -> tuple[str, dict]:
    """Pull the trailing [META]{...} block off Sophie's reply.

    Returns (clean_text_for_user, meta_dict). The visitor never sees anything
    from the META marker onwards, even when the block was cut by the token cap.
    A truncated block still yields the fields that were written in full."""
    idx = raw.find(_META_MARQUEUR)
    if idx == -1:
        # Marqueur lui-meme coupe en fin de reponse (« [MET »).
        clean = _META_PARTIEL_FIN_RE.sub("", raw).strip()
        if clean != raw.strip():
            logger.warning("Sophie : marqueur META tronque en fin de reponse")
        else:
            logger.warning("Sophie : reponse sans bloc META")
        return clean, {}
    clean = raw[:idx].strip()
    queue = raw[idx + len(_META_MARQUEUR):].strip()
    meta: dict = {}
    m = re.match(r"(\{.*\})", queue, re.DOTALL)
    if m:
        try:
            meta = json.loads(m.group(1))
        except json.JSONDecodeError:
            meta = {}
    if not meta:
        logger.warning("Sophie : bloc META tronque ou invalide, champs recuperes un par un")
        for cle in ("intent", "email", "next_action"):
            c = re.search(_CHAMP_META_RE.format(cle=cle), queue)
            if c:
                meta[cle] = c.group(1)
    return clean, meta


def _email_du_message(message: str) -> Optional[str]:
    """Email tape par le visiteur lui-meme : filet de securite si le bloc META
    ne l'a pas rapporte (reponse coupee, oubli du modele)."""
    m = _EMAIL_RE.search(message or "")
    return m.group(0) if m else None


# 25/11 (Sam) : Sophie s'appuie sur le RAG pour proposer des pistes concretes
# (Agentforce, Data Cloud...). Corpus PUBLIC seulement (project_id=None).
# Un RAG lent ou en panne ne doit jamais bloquer le chat : delai borne, et
# Sophie repond sans contexte.
RAG_DELAI_S = 8
RAG_CONTEXTE_MAX = 6000


def _recherche_rag(requete: str) -> str:
    """Deux collections, sans reranking : mesure du 25/11, 0,4 a 0,8 s a chaud
    contre 48 s avec le reranker (trop lent pour une conversation)."""
    from app.services import coffre_service
    from app.services.rag_service import query_collection
    if coffre_service.mode_connaissance() != "rag":
        return _recherche_coffre(requete)
    vus, extraits = set(), []
    for cle in ("business", "technical"):
        docs, _metas = query_collection(cle, requete, 3, project_id=None)
        for d in docs or []:
            empreinte = (d or "").strip()[:200]
            if empreinte and empreinte not in vus:   # le corpus contient des doublons
                vus.add(empreinte)
                extraits.append(d.strip())
    return "\n\n---\n\n".join(extraits)


def _recherche_coffre(requete: str) -> str:
    """Mission coffre (04/12) : meme forme, source citee en tete de chaque extrait.

    Sans reranking (meme raison que ci-dessus), corpus public seulement.
    """
    from app.services.rag_service import query_rag
    r = query_rag(requete, n_results=6, agent_type="pm", use_reranking=False, n_candidates=6, project_id=None)
    extraits = [f"[{e['source']}]\n{d.strip()}" for e, d in zip(r["extraits"], r["documents"])]
    if not r["couverture"]["couvert"]:
        extraits.insert(0, f"[le coffre ne couvre pas cette question : couverture "
                           f"{r['couverture']['meilleure']:.2f} < {r['couverture']['seuil']:.2f}]")
    return "\n\n---\n\n".join(extraits)


async def _contexte_salesforce(user_message: str, history: list) -> str:
    if len((user_message or "").strip()) < 12:
        return "(none)"
    precedent = [t.message for t in history if t.role == "user"][-1:]
    requete = " ".join(precedent + [user_message])[:800]
    try:
        ctx = await asyncio.wait_for(asyncio.to_thread(_recherche_rag, requete), timeout=RAG_DELAI_S)
    except asyncio.TimeoutError:
        logger.warning("Sophie : RAG au-dela de %s s, reponse sans contexte", RAG_DELAI_S)
        return "(unavailable)"
    except Exception:
        logger.exception("Sophie : RAG indisponible, reponse sans contexte")
        return "(unavailable)"
    return (ctx or "").strip()[:RAG_CONTEXTE_MAX] or "(none)"


class BudgetConciergeDepasse(RuntimeError):
    """Le plafond journalier du concierge public est atteint."""


def _ligne_du_jour(db: Session, verrouillee: bool = False) -> ConciergeBudgetJour:
    """Ligne de compteur du jour, créée si absente.

    ``verrouillee`` prend ``SELECT … FOR UPDATE`` : c'est ce verrou qui
    sérialise la vérification du plafond et la dépense (BILL-09, volet 3).
    ``populate_existing`` force la relecture des colonnes — sans lui, une
    session ayant déjà chargé la ligne calculerait sur une valeur périmée.
    """
    aujourdhui = datetime.now(timezone.utc).date()
    requete = db.query(ConciergeBudgetJour).filter_by(jour=aujourdhui)
    if verrouillee:
        requete = requete.populate_existing().with_for_update()
    ligne = requete.first()
    if ligne is not None:
        return ligne

    ligne = ConciergeBudgetJour(jour=aujourdhui, cout_micro_usd=0, requetes=0)
    db.add(ligne)
    try:
        db.commit()
    except IntegrityError:
        # Course à la création entre deux tours simultanés : l'autre a gagné.
        db.rollback()
        requete = db.query(ConciergeBudgetJour).filter_by(jour=aujourdhui)
        if verrouillee:
            requete = requete.populate_existing().with_for_update()
        ligne = requete.first()
        if ligne is None:
            raise
    return ligne


def budget_restant_micro(db: Session) -> int:
    """Ce qu'il reste à dépenser aujourd'hui, en micro-dollars.

    Lu sur ``concierge_budget_jours``, jamais sur ``chat_logs`` : le visiteur
    peut effacer ses messages (il en a le droit), il ne doit pas pouvoir
    effacer le garde-fou de dépense.
    """
    plafond = int(DAILY_BUDGET_USD * 1_000_000)
    ligne = _ligne_du_jour(db)
    return max(0, plafond - int(ligne.cout_micro_usd or 0))


def reserver_budget(db: Session, estimation_micro: int) -> int:
    """Retient ``estimation_micro`` sur le budget du jour, sous verrou.

    Lève :class:`BudgetConciergeDepasse` si le plafond de dépense OU le nombre
    de tours du jour est atteint. Rend le total du jour après réservation.
    """
    plafond = int(DAILY_BUDGET_USD * 1_000_000)
    _ligne_du_jour(db)                      # garantit l'existence de la ligne
    try:
        ligne = _ligne_du_jour(db, verrouillee=True)
        total = int(ligne.cout_micro_usd or 0)
        requetes = int(ligne.requetes or 0)
        if requetes + 1 > MAX_REQUETES_JOUR:
            raise BudgetConciergeDepasse(
                f"plafond de tours atteint : {requetes}/{MAX_REQUETES_JOUR} aujourd'hui"
            )
        if total + max(0, int(estimation_micro)) > plafond:
            raise BudgetConciergeDepasse(
                f"plafond de depense atteint : {total / 1_000_000:.2f} / "
                f"{DAILY_BUDGET_USD:.2f} USD aujourd'hui"
            )
        ligne.cout_micro_usd = total + max(0, int(estimation_micro))
        ligne.requetes = requetes + 1
        db.commit()
        return int(ligne.cout_micro_usd)
    except BudgetConciergeDepasse:
        db.rollback()
        raise


def regler_budget(db: Session, estimation_micro: int, reel_micro: int) -> int:
    """Remplace l'estimation retenue par le coût mesuré (rend le reliquat)."""
    ligne = _ligne_du_jour(db, verrouillee=True)
    ligne.cout_micro_usd = max(
        0, int(ligne.cout_micro_usd or 0) - int(estimation_micro) + int(reel_micro)
    )
    db.commit()
    return int(ligne.cout_micro_usd)


def liberer_budget(db: Session, estimation_micro: int) -> int:
    """Rend l'estimation d'un tour qui n'a pas abouti. Le tour reste compté
    dans ``requetes`` : il a bien occupé le service."""
    ligne = _ligne_du_jour(db, verrouillee=True)
    ligne.cout_micro_usd = max(0, int(ligne.cout_micro_usd or 0) - int(estimation_micro))
    db.commit()
    return int(ligne.cout_micro_usd)


# ─────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────

async def converse(
    db: Session,
    session_uuid: str,
    visitor_ip: str,
    visitor_language: str,
    user_message: str,
) -> ConciergeReply:
    """Process one visitor message and return Sophie's reply.

    This is the single entry point. The HTTP route is a thin shell around it.
    The function is responsible for the full turn lifecycle: budget check,
    persisting the user turn, calling the LLM, parsing the META, persisting
    the assistant turn, returning a structured reply.
    """
    # kim:COH-05 — no salt, no service: better a clear refusal than visitor IPs
    # hashed with a salt everybody knows.
    if not IP_SALT:
        logger.error(
            "CHAT_IP_SALT is not configured — concierge refuses the turn "
            "(visitor IP hashes would be reversible)."
        )
        return ConciergeReply(
            text=(
                "Sorry — the chat is unavailable right now. "
                "Please email sam@samhatit.com."
                if visitor_language == "en"
                else "Désolée, le chat est indisponible pour le moment. "
                "Écrivez à sam@samhatit.com."
            ),
            ended=True,
        )

    ip_hash = _hash_ip(visitor_ip)

    # 1. Budget guard — fail closed: if we can't tell, we still try (Postgres
    #    is local, the query is cheap, this should never raise).
    #    kim:P0 — this coroutine runs on the event loop: every synchronous
    #    SQLAlchemy call below is pushed to a worker thread so a public,
    #    unauthenticated endpoint cannot freeze the loop for every other client.
    # BILL-09 — RESERVATION avant l'appel, sous verrou de la ligne du jour.
    # L'ancien controle lisait une somme puis appelait : N tours simultanes
    # lisaient le meme reste et passaient tous. La retenue est reglee au cout
    # mesure juste apres, ou liberee si le tour n'aboutit pas.
    budget_reserve = False
    try:
        await asyncio.to_thread(reserver_budget, db, ESTIMATION_TOUR_MICRO)
        budget_reserve = True
    except BudgetConciergeDepasse as motif:
        logger.warning("Budget du concierge atteint, tour refuse : %s", motif)
    if not budget_reserve:
        return ConciergeReply(
            text=(
                "Sorry — I'm taking a short break. "
                "Please email sam@samhatit.com and Sam will get back to you."
                if visitor_language == "en"
                else "Désolée, je prends une petite pause. "
                "Écrivez à sam@samhatit.com, Sam vous répondra."
            ),
            ended=True,
        )

    # 2. Conversation length guard — past N turns we redirect to email.
    def _load_history():
        return (
            db.query(ChatLog)
            .filter(ChatLog.session_uuid == session_uuid)
            .order_by(ChatLog.created_at)
            .all()
        )

    history = await asyncio.to_thread(_load_history)
    if len(history) >= HISTORY_TURNS_MAX * 2:  # *2 because user + assistant per round
        return ConciergeReply(
            text=(
                "We've had a great chat! To go further, leave your email "
                "and Sam will follow up with the next steps."
                if visitor_language == "en"
                else "On a bien échangé ! Pour continuer, laissez votre email "
                "et Sam vous recontactera avec la suite."
            ),
            next_action="end",
            ended=True,
        )

    # 3. Persist the user turn first (so even if LLM call fails we have it).
    def _persist_user_turn():
        db.add(ChatLog(
            session_uuid=session_uuid,
            ip_hash=ip_hash,
            visitor_language=visitor_language,
            role="user",
            message=user_message,
        ))
        db.commit()

    await asyncio.to_thread(_persist_user_turn)

    # 4. Build the prompt from sophie_pm.yaml + this conversation's history.
    mode = _load_concierge_prompt()
    rendered_prompt = mode["prompt"].replace("{{visitor_language}}", visitor_language)
    rendered_prompt = rendered_prompt.replace("{{history}}", _render_history(history))
    rendered_prompt = rendered_prompt.replace("{{user_message}}", user_message)
    # B7-bis : B7 (c9effce) a remplace le bloc de prix en dur du prompt par
    # l'espace reserve {{tier_summary}}, a rendre depuis tier_config (D9) ;
    # ce point etait reste ouvert (hors perimetre B7) et {{tier_summary}}
    # partait tel quel au LLM. get_tier_summary_text() fait un appel
    # SQLAlchemy synchrone : meme convention que les autres requetes db de
    # cette fonction, poussee sur un thread pour ne pas bloquer la boucle.
    tier_summary = await asyncio.to_thread(get_tier_summary_text, db, visitor_language)
    rendered_prompt = rendered_prompt.replace("{{tier_summary}}", tier_summary)
    salesforce_context = await _contexte_salesforce(user_message, history)
    rendered_prompt = rendered_prompt.replace("{{salesforce_context}}", salesforce_context)

    # 5. Call the LLM.
    router = get_llm_router()
    request = LLMRequest(
        prompt=rendered_prompt,
        system_prompt=mode["system_prompt"],
        max_tokens=mode["config"]["max_tokens"],
        temperature=mode["config"]["temperature"],
        agent_type="pm",
        force_provider=FOURNISSEUR_CONCIERGE,
        # B1 : chemin public explicite. Le visiteur du site n'a pas de compte ;
        # `sans_compte=True` le dit au routeur, qui ne debite rien. Ce n'est
        # plus `user_id=None` : un `None` implicite est desormais refuse, parce
        # que c'est lui qui a laisse tous les appels agents non factures.
        sans_compte=True,
        metadata={"feature": "concierge", "session_uuid": session_uuid},
    )

    try:
        response = await router.complete(request)
    except Exception:
        logger.exception("Sophie LLM call failed")
        await asyncio.to_thread(liberer_budget, db, ESTIMATION_TOUR_MICRO)
        return ConciergeReply(
            text=(
                "Sorry, something went wrong on my side. "
                "Please try again in a moment."
                if visitor_language == "en"
                else "Désolée, j'ai eu un souci technique. "
                "Réessaie dans un instant."
            ),
            ended=False,
        )

    raw_text = response.content if hasattr(response, "content") else str(response)
    clean_text, meta = _split_message_and_meta(raw_text)
    email_visiteur = (meta.get("email") or "").strip() or _email_du_message(user_message)
    if email_visiteur:
        meta["email"] = email_visiteur

    # 6. Persist the assistant turn with metadata + cost.
    cost_micro = int((response.cost_usd or 0) * 1_000_000) if hasattr(response, "cost_usd") else 0
    # BILL-09 : la retenue est remplacee par le cout mesure. Le compteur du
    # jour vit dans `concierge_budget_jours`, hors de portee de `/forget`.
    await asyncio.to_thread(regler_budget, db, ESTIMATION_TOUR_MICRO, cost_micro)

    def _persist_assistant_turn():
        db.add(ChatLog(
            session_uuid=session_uuid,
            ip_hash=ip_hash,
            visitor_language=visitor_language,
            role="assistant",
            message=clean_text,
            intent=meta.get("intent"),
            next_action=meta.get("next_action"),
            email_collected=meta.get("email") or None,
            # B8 : LLMResponse (llm_router_service.py) expose tokens_in/tokens_out,
            # jamais tokens_input/tokens_output. Avec l'ancien nom, getattr()
            # retombait toujours sur son defaut et chat_logs.tokens_* restait
            # NULL. getattr conserve : un routeur qui ne rendrait pas les
            # jetons (attribut absent) doit encore ecrire une ligne, avec ces
            # deux colonnes a None (elles sont nullable), pas lever.
            tokens_in=getattr(response, "tokens_in", None),
            tokens_out=getattr(response, "tokens_out", None),
            cost_usd=cost_micro,
        ))
        db.commit()

        # 7. If the visitor shared their email, mirror it to the leads table
        #    (deduped by email — ignore if already there).
        if meta.get("email"):
            _maybe_create_lead(db, meta["email"], meta.get("intent"), session_uuid)

    await asyncio.to_thread(_persist_assistant_turn)

    return ConciergeReply(
        text=clean_text,
        intent=meta.get("intent"),
        next_action=meta.get("next_action"),
        email_collected=meta.get("email") or None,
        tokens_in=getattr(response, "tokens_in", 0) or 0,
        tokens_out=getattr(response, "tokens_out", 0) or 0,
        cost_usd=response.cost_usd if hasattr(response, "cost_usd") else 0.0,
        ended=meta.get("next_action") == "end",
    )


def _maybe_create_lead(db: Session, email: str, intent: Optional[str], session_uuid: str) -> None:
    """Insert into the leads table if this email isn't already there."""
    from sqlalchemy import text
    try:
        existing = db.execute(
            text("SELECT id FROM leads WHERE email = :email"),
            {"email": email},
        ).fetchone()
        if existing:
            return
        db.execute(
            text("""
                INSERT INTO leads (email, source, subscribed_newsletter, score_reason, created_at)
                VALUES (:email, :source, :sub, :reason, NOW())
            """),
            {
                "email": email,
                "source": "marketing_chat_sophie",
                "sub": intent == "newsletter_only",
                "reason": f"Captured by Sophie concierge, intent={intent}, session={session_uuid}",
            },
        )
        db.commit()
    except Exception:
        logger.exception("Failed to mirror chat email to leads table")
        db.rollback()
