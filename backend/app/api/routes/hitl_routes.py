"""HITL (Human-in-the-Loop) routes for contextual chat, CR lifecycle, versions/diff, and metrics."""
import logging
import time
from datetime import datetime
from typing import Literal, Optional, List

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import func as sa_func

from app.database import get_db
from app.utils.dependencies import get_current_user
from app.models.user import User
from app.models.project import Project
from app.models.execution import Execution
from app.models.change_request import ChangeRequest
from app.models.agent_deliverable import AgentDeliverable
from app.models.artifact import ExecutionArtifact
from app.models.project_conversation import ProjectConversation
from app.services.change_request_service import ChangeRequestService
from app.services.budget_service import BudgetExceededError
from app.services.agents_registry import (
    AgentNotFoundError,
    get_chat_profile,
    iter_chat_profiles,
    resolve_agent_id,
)
from app.schemas.change_request import ChangeRequestResponse, ChangeRequestList
from app.utils.feature_access import ensure_feature
from app.utils.ownership import verify_execution_access

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/pm-orchestrator",
    tags=["hitl"],
)


# ---------------------------------------------------------------------------
# Pydantic schemas specific to HITL routes
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    """Body for contextual chat endpoint."""
    message: str
    agent_id: Optional[str] = "sophie"  # Agent to chat with
    deliverable_id: Optional[int] = None
    phase: Optional[int] = None
    # Lot B2 : langue de l'interface (« en » / « fr »), consigne de langue quand le
    # message ne la dit pas. Lue seulement pour les tours OpenUI (interrupteur activé).
    langue_interface: Optional[str] = None


class ChatResponse(BaseModel):
    """Response from contextual chat."""
    response: str
    agent_id: str = "sophie"
    agent_name: str = "Sophie"
    change_request: Optional[ChangeRequestResponse] = None
    # GL-22 / reprise R4 : repli Opus -> Sonnet dit au client, pas tu.
    avis_repli: Optional[str] = None
    # Lot B UI adaptative : « openui » si la réponse porte une interface (programme
    # OpenUI dans `response`), « text » sinon ; identifiant du message stocké.
    format: str = "text"
    message_id: Optional[int] = None
    # G1 : demande de changement PROPOSÉE dans le fil (aucune CR tant que le client n'a pas
    # validé) ; `proposition_indisponible` dit pourquoi la détection n'a pas pu se faire.
    proposition: Optional[dict] = None
    proposition_indisponible: Optional[str] = None


class DecisionPropositionRequest(BaseModel):
    """G1 : décision du client sur une proposition de demande de changement."""
    decision: Literal["valider", "refuser"]


class ChatActionRequest(BaseModel):
    """Lot B UI adaptative : un clic ou un envoi de formulaire dans une interface OpenUI."""
    agent_id: str
    message_id: int = Field(..., description="Message de l'agent qui portait l'interface")
    message: str = Field(..., min_length=1, max_length=500)
    context: dict
    # Lot B2 : le message est un libellé de bouton ; sa langue est souvent indécidable.
    langue_interface: Optional[str] = None


class AgentMetrics(BaseModel):
    """Ce qu'un agent a reellement consomme sur cette execution."""
    agent_id: str
    tokens_input: int = 0
    tokens_output: int = 0
    tokens_total: int = 0
    llm_seconds: float = 0.0
    llm_calls: int = 0


class MetricsTotals(BaseModel):
    """GL-18 — les trois compteurs de l'ecran d'execution, mesures.

    `tokens_*` et `llm_seconds` viennent de `llm_interactions` (une ligne par
    appel, ecrite par le journal LLM) ; `credits` vient de
    `credit_transactions`, c'est-a-dire de ce que le client paie reellement.
    """
    tokens_input: int = 0
    tokens_output: int = 0
    tokens_total: int = 0
    llm_seconds: float = 0.0
    llm_calls: int = 0
    credits: int = 0
    wall_seconds: Optional[float] = None


class MetricsResponse(BaseModel):
    """Execution metrics."""
    totals: MetricsTotals
    by_agent: List[AgentMetrics]
    source: str = "llm_interactions"
    deliverables_count: int
    # Conserves pour les consommateurs existants de cette route ; ils
    # derivent desormais des memes mesures.
    tokens_by_agent: dict
    cost_by_phase: dict
    duration_by_phase: dict


class VersionEntry(BaseModel):
    """A single artifact version entry."""
    id: int
    version: int
    producer_agent: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class DiffResponse(BaseModel):
    """Side-by-side diff of two versions."""
    v1: int
    v2: int
    content_v1: dict
    content_v2: dict

# ---------------------------------------------------------------------------
# Agent Chat Profiles — sourced from agents_registry.yaml (see B-2d / N93).
# The old inline dict used to duplicate Sophie's system prompt; now every
# profile comes from one canonical place.
# ---------------------------------------------------------------------------

# Backward compat: a dict view of the registry in the legacy shape.
AGENT_CHAT_PROFILES = {
    p["agent_id"]: {
        "name": p["name"],
        "role": p["role"],
        "agent_type": p["agent_type"],
        "color": p["color"],
        "deliverable_types": p["deliverable_types"],
        "system_prompt": p["system_prompt"],
    }
    for p in iter_chat_profiles()
}




# ---------------------------------------------------------------------------
# Tour d'agent commun au chat et aux événements OpenUI (lot B UI adaptative)
# ---------------------------------------------------------------------------

def _historique_pour_le_modele(history, agent_label: str) -> str:
    """Historique rendu au modèle. Un message texte se relit à l'identique ; un
    message OpenUI se relit sans ses marqueurs (spec OpenUI prompt.md §7.5)."""
    from app.services.openui_chat import pour_le_modele
    from app.services import propositions_cr

    history_text = ""
    for msg in reversed(history):
        role_label = "Client" if msg.role == "user" else agent_label
        texte = propositions_cr.pour_le_modele(msg.message) or pour_le_modele(msg.message)
        history_text += f"\n{role_label}: {texte}\n"
    return history_text


def _refus_openui(exc: Exception) -> HTTPException:
    logger.error("[OpenUI] %s", exc)
    return HTTPException(
        status_code=503,
        detail="Interfaces OpenUI indisponibles : la réponse ne peut pas être contrôlée. Réessayez plus tard.",
    )


def _tour_agent(
    db: Session,
    current_user: User,
    project: Project,
    execution_id: int,
    agent_id: str,
    profile: dict,
    *,
    full_prompt: str,
    system_prompt: str,
    message_client: str,
    message_client_stocke: Optional[str] = None,
    message_langue: Optional[str] = None,
    langue_interface: Optional[str] = None,
) -> dict:
    """Appelle l'agent, contrôle une éventuelle interface OpenUI, stocke les deux tours.

    Interrupteur coupé (ou agent hors Sophie/Marcus) : mêmes prompt, paramètres et
    stockage qu'avant le lot B (test de référence à l'octet) ; ``system_prompt`` est
    utilisé tel quel.

    Activé (lot B2) : le prompt système est reconstruit en partie fixe (profil générique
    + prompt OpenUI, mise en cache) et partie variable (nom du projet, contexte du projet
    borné, consigne de langue de ``message_langue``) ; le palier d'abonnement est passé
    au routeur, comme dans le pipeline — sans palier, aucun cache.
    """
    from app.services import openui_chat
    from app.services.llm_service import generate_llm_response

    try:
        openui = openui_chat.agent_openui(agent_id)
    except ValueError as exc:  # valeur inconnue de DH_OPENUI_CHAT : refusée, pas devinée
        raise _refus_openui(exc)
    # G1 : le palier est celui du propriétaire (l'appelant, vérifié), passé explicitement
    # comme au pipeline — sans lui, generate_llm_response le résoudrait par l'exécution
    # désormais transmise. Interrupteur coupé, toujours pas de cache (contrat du lot B2 : le
    # prompt système porte le contexte du projet, une écriture de cache n'y serait pas relue).
    options_llm: dict = {"subscription_tier": (current_user.subscription_tier or "free").lower().strip(),
                         "cache_system": False}
    if not openui:
        # F1.5 : tout agent du chat reçoit l'état réel, les faits établis et la consigne
        # « je ne sais pas » — pas seulement Sophie et Marcus avec l'interrupteur OpenUI.
        from app.services import contexte_projet_chat

        contexte = contexte_projet_chat.construire(db, project, execution_id, agent_id)
        system_prompt = f"{system_prompt}\n\n## {openui_chat.ENTETE_CONTEXTE}\n{contexte.texte}"
    if openui:
        # Avant l'appel LLM : une réponse qu'on ne pourrait pas contrôler ne se facture pas.
        try:
            openui_chat.verifier_validateur()
        except openui_chat.ValidateurIndisponible as exc:
            raise _refus_openui(exc)
        from app.services import contexte_projet_chat

        contexte = contexte_projet_chat.construire(db, project, execution_id, agent_id)
        system_prompt, variable = openui_chat.parties_systeme(
            profile["system_prompt"], project.name, message_langue or message_client, contexte.texte,
            langue_interface,
        )
        options_llm = {
            "subscription_tier": options_llm["subscription_tier"],
            "system_prompt_variable": variable,
            # Même résolution que le pipeline (_resolve_tier_for_execution :
            # exécution → projet → utilisateur) ; ici le propriétaire du projet est
            # l'utilisateur courant, vérifié par l'appelant.
            "subscription_tier": (current_user.subscription_tier or "free").lower().strip(),
        }

    def appeler(prompt: str, mode: str = openui_chat.MODE_TOUR) -> dict:
        # Call LLM via router (C-0: no more LLMService bypass)
        debut = time.time()
        try:
            reponse = generate_llm_response(
                prompt=prompt,
                agent_type=profile["agent_type"],
                system_prompt=system_prompt,
                max_tokens=openui_chat.MAX_TOKENS_OPENUI if openui else 1500,
                temperature=0.7,
                # B1-bis : proprietaire des credits de cet appel LLM (D10). Le
                # projet de l'execution a deja ete verifie possede par l'appelant.
                user_id=current_user.id,
                # G1 (décision 1 de Sam) : le tour est rattaché et facturé à l'exécution ;
                # la tâche « chat » le tient hors du consentement Opus et de la directive
                # de langue des livrables.
                execution_id=execution_id,
                tache="chat",
                **options_llm,
            )
        except BudgetExceededError as e:
            # G1 : le chat est facturé à l'exécution, il en respecte donc le budget — dit
            # comme tel, pas en « LLM call failed ».
            logger.warning(f"[HITL Chat] budget de l'exécution {execution_id} atteint : {e}")
            raise HTTPException(status_code=402, detail=f"Budget de l'exécution atteint : {e}")
        except Exception as e:
            logger.error(f"[HITL Chat] LLM call failed: {e}")
            raise HTTPException(status_code=500, detail="LLM call failed")
        # Lot B : le chat n'écrivait rien dans llm_interactions ; seul un tour OpenUI y était
        # tracé. G1 (décision 1 de Sam) : TOUT tour de chat d'une exécution l'est.
        from app.services import llm_logger
        variable = options_llm.get("system_prompt_variable")
        llm_logger.log_llm_interaction(
            agent_id=agent_id,
            agent_mode=mode if openui else "chat",
            execution_id=execution_id,
            prompt=(f"{system_prompt}\n\n{variable}\n\n{prompt}" if variable
                    else f"{system_prompt}\n\n{prompt}"),
            response=reponse.get("content"),
            tokens_input=reponse.get("input_tokens"),
            tokens_output=reponse.get("output_tokens"),
            model=reponse.get("model"),
            provider=reponse.get("provider"),
            execution_time_seconds=round(time.time() - debut, 2),
            success=bool(reponse.get("success", True)),
            error_message=reponse.get("error"),
        )
        return reponse

    response = appeler(full_prompt)
    tokens_used = response.get("tokens_used", 0)
    if openui:
        premiere = response

        def relancer(correction: str) -> dict:
            # Un seul renvoi : le modèle relit sa réponse fautive et la liste d'erreurs.
            return appeler(
                f"{full_prompt} {premiere.get('content') or ''}\n\n{correction}\n\n{profile['name']}:",
                openui_chat.MODE_CORRECTION,
            )

        try:
            assistant_message, format_reponse, response = openui_chat.finaliser(
                premiere, relancer, agent_id, execution_id
            )
        except openui_chat.ValidateurIndisponible as exc:
            raise _refus_openui(exc)
        if response is not premiere:
            tokens_used = (tokens_used or 0) + (response.get("tokens_used", 0) or 0)
    else:
        assistant_message, format_reponse = response["content"], "text"
    model_used = response.get("model", "unknown")

    # Save user message + assistant response with agent_id (N92 fix).
    stockes = []
    for role, text, tokens in [
        ("user", message_client_stocke or message_client, 0),
        ("assistant", assistant_message, tokens_used),
    ]:
        ligne = ProjectConversation(
            project_id=project.id,
            execution_id=execution_id,
            agent_id=agent_id,
            role=role,
            message=text,
            tokens_used=tokens,
            model_used=model_used,
        )
        db.add(ligne)
        stockes.append(ligne)
    db.commit()

    return {
        "reponse": response,
        "format": format_reponse,
        "message_id": stockes[1].id,
        "affiche": openui_chat.lire(assistant_message)["content"],
    }


def _contexte_action(lu: dict):
    """Contexte d'un événement OpenUI relu : le 3ᵉ élément de
    ``["User clicked: …", {}, contexte]`` (spec OpenUI §7), sinon tel quel."""
    contexte = lu["context"]
    return contexte[2] if isinstance(contexte, list) and len(contexte) > 2 else contexte


def _reponses_aux_interfaces(db: Session, project_id: int, execution_id: int, agent_id: str) -> dict:
    """{id du message d'interface: événement OpenUI qui y a répondu}."""
    from app.services.openui_chat import lire

    reponses = {}
    for m in db.query(ProjectConversation).filter(
        ProjectConversation.project_id == project_id,
        ProjectConversation.execution_id == execution_id,
        ProjectConversation.agent_id == agent_id,
        ProjectConversation.role == "user",
    ).all():
        lu = lire(m.message)
        if lu["format"] == "openui_action":
            try:
                reponses[int(lu["attributs"]["reply_to"])] = lu
            except (KeyError, ValueError):
                continue
    return reponses


# ---------------------------------------------------------------------------
# 1. Contextual Chat
# ---------------------------------------------------------------------------

@router.post("/executions/{execution_id}/chat", response_model=ChatResponse)
def chat_with_sophie_contextual(
    execution_id: int,
    body: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Send a contextual message to an agent within an execution.

    If a deliverable_id is provided, the deliverable content is loaded as context.
    If the agent detects the message implies a modification, a ChangeRequest is
    created automatically.
    """
    # Resolve agent via registry (N93 — single source of truth for chat profiles).
    try:
        canonical_agent_id = resolve_agent_id(body.agent_id or "sophie")
    except AgentNotFoundError:
        raise HTTPException(status_code=400, detail=f"Unknown agent_id: {body.agent_id}")
    profile = get_chat_profile(canonical_agent_id)

    # Verify execution exists and belongs to user
    execution = db.query(Execution).filter(Execution.id == execution_id).first()
    if not execution:
        raise HTTPException(status_code=404, detail="Execution not found")

    project = db.query(Project).filter(
        Project.id == execution.project_id,
        Project.user_id == current_user.id,
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found or access denied")

    # Build deliverable context
    #
    # SEC-05 (audit du 06/09, vague 1 / file A) : ce filtre etait deja correct
    # ici, mais un identifiant incoherent etait **ignore en silence** et
    # transmis tel quel a `create_from_chat`, qui le rechargeait sans filtre.
    # Une incoherence se refuse (regle « jamais de repli silencieux ») : 404,
    # avant tout appel LLM, donc sans rien facturer.
    deliverable_context = ""
    if body.deliverable_id:
        deliverable = db.query(AgentDeliverable).filter(
            AgentDeliverable.id == body.deliverable_id,
            AgentDeliverable.execution_id == execution_id,
        ).first()
        if not deliverable:
            raise HTTPException(status_code=404, detail="Deliverable not found")
        # F1.2 : plus de coupe muette à 8 000 caractères ; borne déclarée.
        from app.services.entree_bornee import borner, NOTE_DEMANDE_CHAT
        deliverable_context = borner(deliverable.content or "", 30_000,
                                     f"deliverable {deliverable.id}", NOTE_DEMANDE_CHAT)

    # Load conversation history for this agent only (N92 — chat is per-agent).
    history = db.query(ProjectConversation).filter(
        ProjectConversation.project_id == project.id,
        ProjectConversation.execution_id == execution_id,
        ProjectConversation.agent_id == canonical_agent_id,
    ).order_by(ProjectConversation.created_at.desc()).limit(10).all()

    agent_label = profile["name"]
    history_text = _historique_pour_le_modele(history, agent_label)

    # Build prompt with context
    phase_label = f" (Phase {body.phase})" if body.phase else ""
    deliverable_section = ""
    if deliverable_context:
        deliverable_section = f"\n## Livrable en contexte{phase_label}\n{deliverable_context}\n"

    full_prompt = f"{history_text}\n{deliverable_section}\nClient: {body.message}\n\n{agent_label}:"

    # N93 fix: system prompt now sourced from agents_registry.yaml (no inline dup).
    system_prompt = profile["system_prompt"].format(project_name=project.name)
    # Langue de la question : le prompt du registre imposait le francais.
    from app.services.langue_reponse import avec_consigne_langue
    system_prompt = avec_consigne_langue(system_prompt, body.message)

    tour = _tour_agent(
        db, current_user, project, execution_id, canonical_agent_id, profile,
        full_prompt=full_prompt, system_prompt=system_prompt,
        message_client=body.message, message_langue=body.message,
        langue_interface=body.langue_interface,
    )

    # G1 (décision 1 de Sam) : une demande de changement est PROPOSÉE dans le fil — carte
    # à valider ou refuser — et aucune CR n'existe avant la validation du client. (Avant :
    # `create_from_chat` créait une CR « draft » à chaque message classé comme demande.)
    from app.services import propositions_cr
    # Mission porte des cas d'usage (20/12/2026) : pendant la revue des UC, une demande faite à
    # Olivia (« regroupe tous les cas de facturation ») reçoit une proposition structurée sur la
    # liste (retraits, fusions rédigées, gain en crédits), que le client accepte ou refuse d'un
    # clic. Le message lui-même ne modifie jamais la liste. Pas de demande de changement (CR) ici :
    # il n'y a pas encore de SDS à changer.
    from app.services import revue_cas_usage as rcu
    if canonical_agent_id == "olivia" and rcu.porte_ouverte(execution):
        proposition, indisponible = None, None
        try:
            proposition = rcu.proposer_depuis_chat(db, execution, body.message)
        except rcu.OliviaIndisponible as e:
            indisponible = f"proposition sur les cas d'usage indisponible : {e}"
        if proposition is not None:
            ligne = ProjectConversation(
                project_id=project.id, execution_id=execution_id, agent_id=canonical_agent_id,
                role="assistant", message=propositions_cr.envelopper_proposition_uc(proposition),
                tokens_used=0, model_used=proposition.get("modele"))
            db.add(ligne)
            db.commit()
            proposition = dict(proposition, message_id=ligne.id, statut="a_valider")
        return ChatResponse(
            response=tour["affiche"], agent_id=canonical_agent_id, agent_name=profile["name"],
            avis_repli=tour["reponse"].get("avis_repli"), format=tour["format"], message_id=tour["message_id"],
            proposition=proposition, proposition_indisponible=indisponible)

    cr_service = ChangeRequestService(db)
    indisponible = None
    try:
        proposition = cr_service.proposer_depuis_chat(
            message=body.message, execution_id=execution_id, deliverable_id=body.deliverable_id,
            user_id=current_user.id, agent_id=canonical_agent_id,
            subscription_tier=(current_user.subscription_tier or "free").lower().strip(),
        )
        indisponible = cr_service.derniere_erreur
    except Exception as e:  # le tour de l'agent est déjà payé et stocké : on le rend, et on le dit
        logger.error(f"[G1] détection d'une demande de changement en échec : {e}")
        proposition, indisponible = None, f"détection indisponible : {e}"
    if proposition is not None:
        ligne = ProjectConversation(
            project_id=project.id, execution_id=execution_id, agent_id=canonical_agent_id,
            role="assistant", message=propositions_cr.envelopper_proposition(proposition),
            tokens_used=0, model_used=(proposition.get("cout_analyse") or {}).get("modele"),
        )
        db.add(ligne)
        db.commit()
        proposition = dict(proposition, message_id=ligne.id, statut="a_valider")

    return ChatResponse(
        response=tour["affiche"],
        agent_id=canonical_agent_id,
        agent_name=profile["name"],
        avis_repli=tour["reponse"].get("avis_repli"),
        format=tour["format"],
        message_id=tour["message_id"],
        proposition=proposition,
        proposition_indisponible=indisponible,
    )


def _decisions_propositions(db: Session, project_id: int, execution_id: int) -> dict:
    """{id de la proposition: décision du client} pour une exécution."""
    from app.services import propositions_cr
    sortie = {}
    for m in db.query(ProjectConversation).filter(
        ProjectConversation.project_id == project_id,
        ProjectConversation.execution_id == execution_id,
        ProjectConversation.role == "user",
        ProjectConversation.message.like(f"{propositions_cr.MARQUEUR}{propositions_cr.FORMAT_DECISION}%"),
    ).all():
        lu = propositions_cr.lire(m.message)
        if lu and isinstance(lu["donnees"].get("reply_to"), int):
            sortie[lu["donnees"]["reply_to"]] = lu["donnees"]
    return sortie


@router.post("/executions/{execution_id}/chat/propositions/{message_id}/decision")
def decider_proposition(
    execution_id: int,
    message_id: int,
    body: DecisionPropositionRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """G1 — le client valide ou refuse, dans la carte du fil, une demande de changement
    proposée. Validée : CR créée « approved » puis circuit existant
    (`process_change_request` → régénération ciblée → nouvelle version du SDS), et elle
    entre dans le registre du projet. Refusée : rien n'est créé. Une seule décision."""
    from app.services import propositions_cr

    execution = verify_execution_access(execution_id, current_user.id, db)
    carte = db.query(ProjectConversation).filter(
        ProjectConversation.id == message_id,
        ProjectConversation.project_id == execution.project_id,
        ProjectConversation.execution_id == execution_id,
        ProjectConversation.role == "assistant",
    ).first()
    lu = propositions_cr.lire(carte.message) if carte else None
    if not lu or lu["format"] != propositions_cr.FORMAT_PROPOSITION:
        raise HTTPException(status_code=404, detail="Proposition introuvable pour cette exécution")
    if message_id in _decisions_propositions(db, execution.project_id, execution_id):
        raise HTTPException(status_code=409, detail="Cette proposition a déjà reçu une décision.")

    statut = propositions_cr.DECISIONS[body.decision]
    cr = None
    if body.decision == "valider":
        # Même porte que la soumission d'une CR (BILL-05) : la régénération est payante.
        ensure_feature(current_user, "sds_document")
        cr = ChangeRequestService(db).creer_depuis_proposition(lu["donnees"], execution_id, current_user.id)
    db.add(ProjectConversation(
        project_id=execution.project_id, execution_id=execution_id, agent_id=carte.agent_id,
        role="user", message=propositions_cr.envelopper_decision(
            message_id, statut, cr.cr_number if cr else None, cr.id if cr else None),
        tokens_used=0,
    ))
    db.commit()
    if cr is not None:
        background_tasks.add_task(_traiter_cr_en_arriere_plan, cr.id)
    return {"decision": body.decision, "statut": statut,
            "cr_id": cr.id if cr else None, "cr_number": cr.cr_number if cr else None,
            "status": cr.status if cr else None}


async def _traiter_cr_en_arriere_plan(cr_id: int) -> None:
    """Circuit existant d'une CR approuvée (comme la route d'approbation)."""
    from app.database import SessionLocal
    session = SessionLocal()
    try:
        resultat = await ChangeRequestService(session).process_change_request(cr_id)
        logger.info(f"[G1] CR {cr_id} traitée : {resultat}")
    except Exception as e:
        logger.error(f"[G1] traitement de la CR {cr_id} en échec : {e}")
    finally:
        session.close()


@router.post("/executions/{execution_id}/chat/action", response_model=ChatResponse)
def chat_action_openui(
    execution_id: int,
    body: ChatActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lot B UI adaptative : un clic ou un envoi de formulaire dans une interface OpenUI.

    Mêmes contrôles qu'un message de chat (cloisonnement, facturation), plus la matrice
    d'accès des agents (`AGENTS_DE_BASE` du dialogue hors projet) et la cohérence de
    l'événement : il répond à une interface de CET agent, sur CETTE exécution, une seule fois.
    L'agent reçoit la décision (ou les réponses) dans son tour, au format de référence
    OpenUI : « message\ncontext and form values = [...] ».
    """
    from app.api.routes.studio_chat import AGENTS_DE_BASE
    from app.services import openui_chat

    try:
        canonical_agent_id = resolve_agent_id(body.agent_id)
    except AgentNotFoundError:
        raise HTTPException(status_code=400, detail=f"Unknown agent_id: {body.agent_id}")
    profile = get_chat_profile(canonical_agent_id)

    execution = db.query(Execution).filter(Execution.id == execution_id).first()
    if not execution:
        raise HTTPException(status_code=404, detail="Execution not found")
    project = db.query(Project).filter(
        Project.id == execution.project_id,
        Project.user_id == current_user.id,
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found or access denied")

    try:
        actif = openui_chat.agent_openui(canonical_agent_id)
    except ValueError as exc:
        raise _refus_openui(exc)
    if not actif:
        raise HTTPException(status_code=409, detail="Les interfaces OpenUI ne sont pas activées pour cet agent.")

    # Matrice d'accès, AVANT tout appel LLM : un refus ne se paie pas.
    ensure_feature(current_user, AGENTS_DE_BASE.get(canonical_agent_id, "chat_full_team"))

    try:
        openui_chat.controler_contexte(body.context)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    interface = db.query(ProjectConversation).filter(
        ProjectConversation.id == body.message_id,
        ProjectConversation.project_id == project.id,
        ProjectConversation.execution_id == execution_id,
        ProjectConversation.agent_id == canonical_agent_id,
        ProjectConversation.role == "assistant",
    ).first()
    if not interface or openui_chat.lire(interface.message)["format"] != "openui":
        raise HTTPException(status_code=404, detail="Interface introuvable pour cet agent et cette exécution")
    if interface.id in _reponses_aux_interfaces(db, project.id, execution_id, canonical_agent_id):
        raise HTTPException(status_code=409, detail="Cette interface a déjà reçu une réponse.")

    history = db.query(ProjectConversation).filter(
        ProjectConversation.project_id == project.id,
        ProjectConversation.execution_id == execution_id,
        ProjectConversation.agent_id == canonical_agent_id,
    ).order_by(ProjectConversation.created_at.desc()).limit(10).all()
    agent_label = profile["name"]
    stocke = openui_chat.envelopper_action(body.message, body.context, interface.id)
    full_prompt = (
        f"{_historique_pour_le_modele(history, agent_label)}\n"
        f"Client: {openui_chat.pour_le_modele(stocke)}\n\n{agent_label}:"
    )

    system_prompt = profile["system_prompt"].format(project_name=project.name)
    from app.services.langue_reponse import avec_consigne_langue
    system_prompt = avec_consigne_langue(system_prompt, body.message)

    tour = _tour_agent(
        db, current_user, project, execution_id, canonical_agent_id, profile,
        full_prompt=full_prompt, system_prompt=system_prompt,
        message_client=body.message, message_client_stocke=stocke, message_langue=body.message,
        langue_interface=body.langue_interface,
    )
    return ChatResponse(
        response=tour["affiche"],
        agent_id=canonical_agent_id,
        agent_name=profile["name"],
        avis_repli=tour["reponse"].get("avis_repli"),
        format=tour["format"],
        message_id=tour["message_id"],
    )


# ---------------------------------------------------------------------------
# 2. CR Lifecycle
# ---------------------------------------------------------------------------

@router.get("/projects/{project_id}/change-requests", response_model=ChangeRequestList)
def list_project_change_requests(
    project_id: int,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all change requests for a project."""
    project = db.query(Project).filter(
        Project.id == project_id,
        Project.user_id == current_user.id,
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    query = db.query(ChangeRequest).filter(ChangeRequest.project_id == project_id)
    if status:
        query = query.filter(ChangeRequest.status == status)

    crs = query.order_by(ChangeRequest.created_at.desc()).all()

    responses = [ChangeRequestResponse.model_validate(cr) for cr in crs]
    pending_count = sum(1 for cr in crs if cr.status in ["draft", "submitted", "analyzed", "approved", "processing"])
    completed_count = sum(1 for cr in crs if cr.status == "completed")

    return ChangeRequestList(
        change_requests=responses,
        total_count=len(crs),
        pending_count=pending_count,
        completed_count=completed_count,
    )


@router.post("/change-requests/{cr_id}/analyze")
def analyze_change_request(
    cr_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Run Sophie's impact analysis on a CR. Updates impact_analysis, estimated_cost, agents_to_rerun."""
    cr = db.query(ChangeRequest).filter(ChangeRequest.id == cr_id).first()
    if not cr:
        raise HTTPException(status_code=404, detail="Change request not found")

    # Verify ownership
    project = db.query(Project).filter(
        Project.id == cr.project_id,
        Project.user_id == current_user.id,
    ).first()
    if not project:
        raise HTTPException(status_code=403, detail="Access denied")

    if cr.status not in ("draft", "submitted"):
        raise HTTPException(status_code=400, detail=f"Cannot analyze CR in status '{cr.status}'")

    # Mark as submitted if still draft
    if cr.status == "draft":
        cr.status = "submitted"
        cr.submitted_at = datetime.utcnow()
        db.commit()

    # BILL-05 (vague 1 / file A) : ce chemin secondaire ne portait pas sa
    # porte Free — la capacite se verifiait ailleurs, pas ici.
    ensure_feature(current_user, "sds_document")

    service = ChangeRequestService(db)
    result = service.analyze_impact(cr_id, user_id=current_user.id)

    if not result.get("success"):
        raise HTTPException(status_code=500, detail=result.get("error", "Analysis failed"))

    return {
        "message": "Impact analysis complete",
        "cr_id": cr_id,
        "cr_number": result["cr_number"],
        "status": "analyzed",
        "impact_analysis": result["impact_analysis"],
        "estimated_cost": result["estimated_cost"],
        "agents_to_rerun": result["agents_to_rerun"],
    }


@router.post("/change-requests/{cr_id}/approve")
def approve_change_request(
    cr_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Approve an analyzed CR, setting status to approved."""
    cr = db.query(ChangeRequest).filter(ChangeRequest.id == cr_id).first()
    if not cr:
        raise HTTPException(status_code=404, detail="Change request not found")

    project = db.query(Project).filter(
        Project.id == cr.project_id,
        Project.user_id == current_user.id,
    ).first()
    if not project:
        raise HTTPException(status_code=403, detail="Access denied")

    if cr.status != "analyzed":
        raise HTTPException(status_code=400, detail="CR must be analyzed before approval")

    cr.status = "approved"
    cr.approved_at = datetime.utcnow()
    db.commit()

    return {
        "message": "CR approved",
        "cr_id": cr_id,
        "cr_number": cr.cr_number,
        "status": "approved",
    }


@router.post("/change-requests/{cr_id}/execute")
def execute_change_request(
    cr_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Execute an approved CR: launch agents_to_rerun in background and
    create a new SDSVersion when done.
    """
    cr = db.query(ChangeRequest).filter(ChangeRequest.id == cr_id).first()
    if not cr:
        raise HTTPException(status_code=404, detail="Change request not found")

    project = db.query(Project).filter(
        Project.id == cr.project_id,
        Project.user_id == current_user.id,
    ).first()
    if not project:
        raise HTTPException(status_code=403, detail="Access denied")

    if cr.status != "approved":
        raise HTTPException(status_code=400, detail="CR must be approved before execution")

    async def _run_cr(cr_id: int):
        from app.database import SessionLocal
        session = SessionLocal()
        try:
            service = ChangeRequestService(session)
            result = await service.execute_cr(cr_id)
            logger.info(f"[HITL] CR {cr_id} execution result: {result.get('success')}")
        except Exception as e:
            logger.error(f"[HITL] CR {cr_id} execution error: {e}")
        finally:
            session.close()

    background_tasks.add_task(_run_cr, cr_id)

    return {
        "message": "CR execution started in background",
        "cr_id": cr_id,
        "cr_number": cr.cr_number,
        "agents_to_rerun": cr.agents_to_rerun,
    }


# ---------------------------------------------------------------------------
# 3. Deliverable Versions & Diff
# ---------------------------------------------------------------------------

def _load_artifact_for_user(
    artifact_id: int,
    db: Session,
    current_user: User,
) -> ExecutionArtifact:
    """Fetch an ExecutionArtifact after verifying project ownership."""
    artifact = db.query(ExecutionArtifact).filter(
        ExecutionArtifact.id == artifact_id,
    ).first()
    if not artifact:
        raise HTTPException(status_code=404, detail="Artifact not found")

    execution = db.query(Execution).filter(Execution.id == artifact.execution_id).first()
    if not execution:
        raise HTTPException(status_code=404, detail="Execution not found")

    project = db.query(Project).filter(
        Project.id == execution.project_id,
        Project.user_id == current_user.id,
    ).first()
    if not project:
        raise HTTPException(status_code=403, detail="Access denied")
    return artifact


def _list_artifact_versions(artifact: ExecutionArtifact, db: Session) -> List[VersionEntry]:
    versions = db.query(ExecutionArtifact).filter(
        ExecutionArtifact.execution_id == artifact.execution_id,
        ExecutionArtifact.artifact_code == artifact.artifact_code,
    ).order_by(ExecutionArtifact.version.asc()).all()
    return [
        VersionEntry(
            id=v.id,
            version=v.version,
            producer_agent=v.producer_agent,
            status=v.status,
            created_at=v.created_at,
        )
        for v in versions
    ]


def _diff_artifact_versions(
    artifact: ExecutionArtifact,
    v1: int,
    v2: int,
    db: Session,
) -> DiffResponse:
    ver1 = db.query(ExecutionArtifact).filter(
        ExecutionArtifact.execution_id == artifact.execution_id,
        ExecutionArtifact.artifact_code == artifact.artifact_code,
        ExecutionArtifact.version == v1,
    ).first()
    ver2 = db.query(ExecutionArtifact).filter(
        ExecutionArtifact.execution_id == artifact.execution_id,
        ExecutionArtifact.artifact_code == artifact.artifact_code,
        ExecutionArtifact.version == v2,
    ).first()
    if not ver1:
        raise HTTPException(status_code=404, detail=f"Version {v1} not found")
    if not ver2:
        raise HTTPException(status_code=404, detail=f"Version {v2} not found")
    return DiffResponse(
        v1=v1,
        v2=v2,
        content_v1=ver1.content or {},
        content_v2=ver2.content or {},
    )


@router.get("/artifacts/{artifact_id}/versions", response_model=List[VersionEntry])
def list_artifact_versions(
    artifact_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all versions of an artifact (execution_artifacts table)."""
    artifact = _load_artifact_for_user(artifact_id, db, current_user)
    return _list_artifact_versions(artifact, db)


@router.get("/artifacts/{artifact_id}/diff", response_model=DiffResponse)
def diff_artifact_versions(
    artifact_id: int,
    v1: int = Query(..., description="Version number 1"),
    v2: int = Query(..., description="Version number 2"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return the content of two artifact versions for client-side diff."""
    artifact = _load_artifact_for_user(artifact_id, db, current_user)
    return _diff_artifact_versions(artifact, v1, v2, db)


# --- Deprecated aliases kept for one release (N91 — `deliverable_id` was ambiguous) ---

@router.get(
    "/deliverables/{deliverable_id}/versions",
    response_model=List[VersionEntry],
    deprecated=True,
)
def list_deliverable_versions(
    deliverable_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Deprecated: use ``/artifacts/{artifact_id}/versions`` instead."""
    import warnings

    warnings.warn(
        "GET /deliverables/{id}/versions is deprecated; call /artifacts/{id}/versions instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    artifact = _load_artifact_for_user(deliverable_id, db, current_user)
    return _list_artifact_versions(artifact, db)


@router.get(
    "/deliverables/{deliverable_id}/diff",
    response_model=DiffResponse,
    deprecated=True,
)
def diff_deliverable_versions(
    deliverable_id: int,
    v1: int = Query(..., description="Version number 1"),
    v2: int = Query(..., description="Version number 2"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Deprecated: use ``/artifacts/{artifact_id}/diff`` instead."""
    import warnings

    warnings.warn(
        "GET /deliverables/{id}/diff is deprecated; call /artifacts/{id}/diff instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    artifact = _load_artifact_for_user(deliverable_id, db, current_user)
    return _diff_artifact_versions(artifact, v1, v2, db)


# ---------------------------------------------------------------------------
# 4. Execution Metrics
# ---------------------------------------------------------------------------

@router.get("/executions/{execution_id}/metrics", response_model=MetricsResponse)
def get_execution_metrics(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Compteurs d'une execution, mesures a la source (GL-18).

    Avant : les jetons venaient de `agent_execution_status` (un JSON tenu par
    l'orchestrateur, ou `tokens_used` n'est pas toujours ecrit) et le cout de
    `execution.total_cost` (un cumul USD a deux ecrivains — BILL-10). L'ecran,
    lui, ne lisait meme pas cette route : il derivait les trois compteurs de
    `agent_progress`, qui ne porte aucun de ces champs — donc 0, 0, 0 pour
    toute execution.

    Desormais : `llm_interactions` pour les jetons et le temps passe en appel,
    `credit_transactions` pour ce que le client paie. Une execution sans appel
    rend des zeros et le dit (`llm_calls: 0`), ce qui se distingue d'une source
    muette.
    """
    from app.models.credit import TRANSACTION_TYPE_CHARGE, CreditTransaction
    from app.models.llm_interaction import LLMInteraction

    execution = db.query(Execution).filter(Execution.id == execution_id).first()
    if not execution:
        raise HTTPException(status_code=404, detail="Execution not found")

    project = db.query(Project).filter(
        Project.id == execution.project_id,
        Project.user_id == current_user.id,
    ).first()
    if not project:
        raise HTTPException(status_code=403, detail="Access denied")

    deliverables_count = db.query(sa_func.count(AgentDeliverable.id)).filter(
        AgentDeliverable.execution_id == execution_id,
    ).scalar() or 0

    # Une ligne par agent, filtree sur CETTE execution.
    lignes = (
        db.query(
            LLMInteraction.agent_id.label("agent_id"),
            sa_func.coalesce(sa_func.sum(LLMInteraction.tokens_input), 0).label("entree"),
            sa_func.coalesce(sa_func.sum(LLMInteraction.tokens_output), 0).label("sortie"),
            sa_func.coalesce(
                sa_func.sum(LLMInteraction.execution_time_seconds), 0.0
            ).label("secondes"),
            sa_func.count(LLMInteraction.id).label("appels"),
        )
        .filter(LLMInteraction.execution_id == execution_id)
        .group_by(LLMInteraction.agent_id)
        .all()
    )

    by_agent = [
        AgentMetrics(
            agent_id=ligne.agent_id,
            tokens_input=int(ligne.entree or 0),
            tokens_output=int(ligne.sortie or 0),
            tokens_total=int((ligne.entree or 0) + (ligne.sortie or 0)),
            llm_seconds=round(float(ligne.secondes or 0.0), 3),
            llm_calls=int(ligne.appels or 0),
        )
        for ligne in lignes
    ]
    by_agent.sort(key=lambda a: a.tokens_total, reverse=True)

    credits = (
        db.query(sa_func.coalesce(sa_func.sum(CreditTransaction.credits_consumed), 0))
        .filter(
            CreditTransaction.execution_id == execution_id,
            CreditTransaction.transaction_type == TRANSACTION_TYPE_CHARGE,
        )
        .scalar()
        or 0
    )

    # Duree de bout en bout : celle consignee sur l'execution si elle existe,
    # sinon derivee des horodatages. Jamais devinee (regle 6) : `None` si
    # l'execution n'est pas terminee et n'a pas de duree.
    wall_seconds = execution.duration_seconds
    if wall_seconds is None and execution.started_at and execution.completed_at:
        wall_seconds = (execution.completed_at - execution.started_at).total_seconds()

    totals = MetricsTotals(
        tokens_input=sum(a.tokens_input for a in by_agent),
        tokens_output=sum(a.tokens_output for a in by_agent),
        tokens_total=sum(a.tokens_total for a in by_agent),
        llm_seconds=round(sum(a.llm_seconds for a in by_agent), 3),
        llm_calls=sum(a.llm_calls for a in by_agent),
        credits=int(credits),
        wall_seconds=float(wall_seconds) if wall_seconds is not None else None,
    )

    return MetricsResponse(
        totals=totals,
        by_agent=by_agent,
        source="llm_interactions",
        deliverables_count=deliverables_count,
        # Formes historiques, derivees des memes mesures pour qu'aucun
        # consommateur ne lise deux chiffres differents.
        tokens_by_agent={a.agent_id: a.tokens_total for a in by_agent},
        cost_by_phase={},
        duration_by_phase={a.agent_id: a.llm_seconds for a in by_agent},
    )


# ---------------------------------------------------------------------------
# 1b. Agent List & Chat History
# ---------------------------------------------------------------------------

@router.get("/executions/{execution_id}/agents")
def list_available_agents(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List agents available for chat in this execution (those with deliverables).

    SEC-19 (audit du 06/09, vague 1 / file A) : cette lecture etait
    authentifiee mais non cloisonnee — elle repondait sur l'execution d'un
    autre client. `verify_execution_access` remonte l'execution jusqu'au
    projet de l'appelant et rend 404 sinon.
    """
    execution = verify_execution_access(execution_id, current_user.id, db)

    # Get deliverable types for this execution
    deliverable_types = [
        r[0] for r in db.query(AgentDeliverable.deliverable_type)
        .filter(AgentDeliverable.execution_id == execution_id)
        .distinct().all()
    ]

    agents = []
    for profile in iter_chat_profiles():
        has_deliverables = bool(profile.get("always_available")) or profile["agent_id"] == "sophie"
        if not has_deliverables:
            for dtype in profile["deliverable_types"]:
                if any(dt.startswith(dtype) or dt == dtype for dt in deliverable_types):
                    has_deliverables = True
                    break
        if not has_deliverables:
            prefix = profile["agent_type"]
            if any(dt.startswith(prefix + "_") for dt in deliverable_types):
                has_deliverables = True

        agents.append({
            "agent_id": profile["agent_id"],
            "name": profile["name"],
            "role": profile["role"],
            "color": profile["color"],
            "available": has_deliverables,
        })

    return {"agents": agents}


@router.get("/executions/{execution_id}/chat/history")
def get_agent_chat_history(
    execution_id: int,
    agent_id: str = Query(default="sophie"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get chat history for a specific agent in an execution."""
    try:
        canonical_agent_id = resolve_agent_id(agent_id)
    except AgentNotFoundError:
        raise HTTPException(status_code=400, detail=f"Unknown agent_id: {agent_id}")

    execution = db.query(Execution).filter(Execution.id == execution_id).first()
    if not execution:
        raise HTTPException(status_code=404, detail="Execution not found")

    project = db.query(Project).filter(
        Project.id == execution.project_id,
        Project.user_id == current_user.id,
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Access denied")

    messages = db.query(ProjectConversation).filter(
        ProjectConversation.project_id == project.id,
        ProjectConversation.execution_id == execution_id,
        ProjectConversation.agent_id == canonical_agent_id,
    ).order_by(ProjectConversation.created_at.asc()).all()

    # Lot B UI adaptative : chaque message dit son format ; les marqueurs OpenUI ne
    # sortent jamais. Un message sans marqueur garde son contenu à l'identique.
    from app.services.openui_chat import lire
    from app.services import propositions_cr

    reponses = _reponses_aux_interfaces(db, project.id, execution_id, canonical_agent_id)
    decisions = _decisions_propositions(db, project.id, execution_id)
    sortie = []
    for msg in messages:
        pc = propositions_cr.lire(msg.message)
        if pc is not None and pc["format"] in (propositions_cr.FORMAT_PROPOSITION_UC, propositions_cr.FORMAT_DECISION_UC):
            # Mission porte des cas d'usage : proposition d'Olivia sur la liste des UC, et sa décision.
            item = {"id": msg.id, "role": msg.role, "format": pc["format"],
                    "timestamp": msg.created_at.isoformat() if msg.created_at else None,
                    "tokens_used": msg.tokens_used, "content": propositions_cr.pour_le_modele(msg.message)}
            if pc["format"] == propositions_cr.FORMAT_PROPOSITION_UC:
                d = propositions_cr.decision_uc(db, execution_id, msg.id) or {}
                item["content"] = propositions_cr.resume_uc(pc["donnees"])
                item["proposition"] = dict(pc["donnees"], message_id=msg.id, statut=d.get("statut", "a_valider"))
            else:
                item["decision"] = pc["donnees"]
            sortie.append(item)
            continue
        if pc is not None:
            # G1 : carte de demande de changement, et décision du client.
            item = {"id": msg.id, "role": msg.role, "format": pc["format"],
                    "timestamp": msg.created_at.isoformat() if msg.created_at else None,
                    "tokens_used": msg.tokens_used}
            if pc["format"] == propositions_cr.FORMAT_PROPOSITION:
                d = decisions.get(msg.id) or {}
                item["content"] = propositions_cr.resume(pc["donnees"])
                item["proposition"] = dict(pc["donnees"], message_id=msg.id,
                                           statut=d.get("statut", "a_valider"),
                                           cr_number=d.get("cr_number"), cr_id=d.get("cr_id"))
            else:
                item["content"] = propositions_cr.pour_le_modele(msg.message)
                item["decision"] = pc["donnees"]
            sortie.append(item)
            continue
        lu = lire(msg.message)
        item = {
            "id": msg.id,
            "role": msg.role,
            "content": lu["content"],
            "format": lu["format"],
            "timestamp": msg.created_at.isoformat() if msg.created_at else None,
            "tokens_used": msg.tokens_used,
        }
        if lu["format"] == "openui_action":
            item["context"] = _contexte_action(lu)
        if lu["format"] == "openui" and msg.id in reponses:
            # Lot B2 (F3) : le contexte de la réponse (choix, réponses du formulaire)
            # accompagne le libellé, pour réafficher l'écran répondu en lecture seule.
            item["reponse_ui"] = {
                "message": reponses[msg.id]["content"],
                "context": _contexte_action(reponses[msg.id]),
            }
        sortie.append(item)
    return {"agent_id": canonical_agent_id, "messages": sortie}
