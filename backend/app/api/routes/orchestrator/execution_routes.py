"""
Execution management routes for PM Orchestrator.

P4: Extracted from pm_orchestrator.py — SDS execution lifecycle.
"""
from fastapi import APIRouter, Depends, HTTPException, status, Request, Response
from fastapi.responses import StreamingResponse, FileResponse, HTMLResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
import logging

from app.database import get_db, SessionLocal
from app.models.user import User
from app.models.project import Project
from app.models.execution import Execution, ExecutionStatus
from app.schemas.execution import (
    ExecutionCreate,
    Execution as ExecutionSchema,
    ExecutionStartResponse,
    ExecutionResultResponse,
)
from app.utils.dependencies import get_current_user, get_current_user_from_token_or_header
from arq.jobs import Job

from app.workers.arq_config import ARQ_QUEUE_NAME, get_redis_pool
from app.workers.battement import jobs_vivants
from app.workers.enqueue import enfiler_execution, file_de_reprise
from app.services.budget_service import BudgetService, BudgetExceededError
from app.rate_limiter import limiter, RateLimits
from app.api.routes.orchestrator._helpers import (
    verify_execution_access,
    build_agent_progress,
    # B1-bis : motif lisible d'un echec, quand il est reconnaissable (credits).
    motif_echec_execution,
)
from app.utils.feature_access import require_feature

logger = logging.getLogger(__name__)

router = APIRouter(tags=["PM Orchestrator"])

#: VAGUE 1 / FILE C (PROD-12) — type MIME par extension reellement produite.
#: Le DOCX etait annonce pour tout, y compris pour un Markdown de repli.
TYPES_MIME_LIVRABLE = {
    ".docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ),
    ".pdf": "application/pdf",
    ".md": "text/markdown; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}


def _estimer_consentement_opus(db: Session, user: User):
    """GL-22 — premier temps du consentement Opus pour ce compte (Sophie et Olivia), et l'annonce
    du second temps (Emma, Marcus, juge), proposé dans le fil après Olivia (15/12/2026)."""
    from app.services.consentement_opus_service import (
        ConsentementOpusConfigError,
        estimer,
    )
    try:
        return estimer(db, user.subscription_tier)
    except ConsentementOpusConfigError as exc:
        logger.error("[CONSENTEMENT-OPUS] configuration : %s", exc)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))


@router.get("/execute/opus-estimate")
@require_feature("sds_document")
async def estimate_opus_consent(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """GL-22 — coût estimé en crédits avant tout appel Opus (écran de
    consentement). ``requis`` faux : aucun consentement à demander."""
    estimation = await asyncio.to_thread(_estimer_consentement_opus, db, current_user)
    return estimation.as_dict()


@router.post("/execute", response_model=ExecutionStartResponse, status_code=status.HTTP_202_ACCEPTED)
@limiter.limit(RateLimits.EXECUTE_SDS)
@require_feature("sds_document")
async def start_execution(
    request: Request,
    response: Response,
    execution_data: ExecutionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Start execution of selected agents for a project."""
    if "pm" not in execution_data.selected_agents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Product Manager (PM) agent is required and must be selected",
        )

    # GL-22 — consentement Opus AVANT toute création : sans décision, ou sur un
    # montant qui n'est plus celui affiché, rien n'est créé ni enfilé.
    estimation_opus = await asyncio.to_thread(_estimer_consentement_opus, db, current_user)
    decision_opus = execution_data.consentement_opus if estimation_opus.requis else None
    if estimation_opus.requis:
        if decision_opus is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "consentement_opus_requis",
                    "message": (
                        "Des agents seraient servis par Opus : acceptez ou refusez le premier "
                        "temps (et le principe de la suite) avant de lancer l'exécution."
                    ),
                    "estimation": estimation_opus.as_dict(),
                },
            )
        if execution_data.texte_version_opus != estimation_opus.texte_version:
            # Reprise R3 : la trace dit ce que l'utilisateur a lu. Une version
            # absente ou differente de celle du serveur n'est pas tracable.
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "consentement_opus_texte_perime",
                    "error": "consentement_opus_texte_perime",
                    "message": (
                        "Le texte de l'écran de consentement affiché n'est pas "
                        "la version en vigueur : rechargez la page."
                    ),
                    "estimation": estimation_opus.as_dict(),
                },
            )
        if (decision_opus == "accepte"
                and execution_data.credits_opus_acceptes != estimation_opus.credits_estimes):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "consentement_opus_montant_perime",
                    "message": (
                        "Le montant accepté n'est plus le coût estimé : "
                        "confirmez le nouveau montant."
                    ),
                    "estimation": estimation_opus.as_dict(),
                },
            )

    def _prepare_execution():
        # P0: sync SQLAlchemy ORM work extracted to run in a worker thread,
        # keeping the event loop free for other requests / SSE subscribers.
        project = db.query(Project).filter(
            Project.id == execution_data.project_id,
            Project.user_id == current_user.id,
        ).first()
        if not project:
            return None, None

        agent_execution_status = {
            agent_id: {"state": "waiting", "progress": 0, "message": "Waiting to start..."}
            for agent_id in execution_data.selected_agents
            if agent_id != "pm"
        }

        execution = Execution(
            project_id=project.id,
            user_id=current_user.id,
            selected_agents=execution_data.selected_agents,
            agent_execution_status=agent_execution_status,
            status=ExecutionStatus.RUNNING,
            started_at=datetime.utcnow(),
        )
        try:
            db.add(execution)
            if decision_opus is not None:
                # GL-22 : la trace part dans la même transaction que
                # l'exécution — pas d'exécution sans sa décision.
                from app.services.consentement_opus_service import enregistrer_decision
                db.flush()
                enregistrer_decision(db, current_user.id, execution.id,
                                     estimation_opus, decision_opus)
            db.commit()
            db.refresh(execution)
        except Exception:
            db.rollback()
            raise
        return project, execution

    project, execution = await asyncio.to_thread(_prepare_execution)
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    # VAGUE 1 / FILE C (PROD-04, CAL-07) — l'identifiant du job et la file sont
    # notes sur l'execution AVANT l'enfilage : c'est ce qui permet au demarrage
    # d'un worker de distinguer une execution abandonnee d'une execution en
    # cours ailleurs, et a une reprise de rester sur le meme worker.
    pool = await get_redis_pool()
    await enfiler_execution(
        pool,
        db,
        execution,
        "execute_sds_task",
        execution_id=execution.id,
        project_id=project.id,
        selected_agents=execution_data.selected_agents,
    )

    return ExecutionStartResponse(
        execution_id=execution.id,
        status="started",
        message="Execution started successfully. Use the progress endpoint to track status.",
    )


def _verifier_annotations_de_reprise(porte: str, approuvee: bool, brutes):
    """UI lot A / A3 — annotations du corps de `/resume`, validees comme celles
    des portes : 422 si la forme est fausse, 400 si personne ne les relirait."""
    from pydantic import TypeAdapter, ValidationError

    from app.services.retour_client import (
        Annotations,
        AnnotationsRefusees,
        verifier_annotations,
    )

    try:
        annotations = TypeAdapter(Annotations).validate_python(brutes)
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=e.errors(include_url=False, include_context=False),
        )
    try:
        return verifier_annotations(porte, approuvee, annotations)
    except AnnotationsRefusees as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


class GesteAtelier(BaseModel):
    """Geste de l'atelier sur une décision d'architecture (mission plateforme Fontanel, §4)."""
    statut: str
    commentaire: Optional[str] = None


def _revue_atelier_corps(db: Session, execution: Execution) -> dict:
    from app.services import revue_atelier
    annotations = revue_atelier.lire(execution)
    return {
        "execution_id": execution.id,
        "porte_ouverte": revue_atelier.porte_ouverte(execution),
        "decisions": revue_atelier.ids_decisions(db, execution.id),
        "annotations": annotations,
        "compte": revue_atelier.compter(annotations),
    }


@router.get("/execute/{execution_id}/revue-atelier")
def get_revue_atelier(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Gestes de l'atelier rangés pour la porte d'architecture (et si la porte est ouverte)."""
    execution = verify_execution_access(execution_id, current_user.id, db)
    return _revue_atelier_corps(db, execution)


@router.put("/execute/{execution_id}/revue-atelier/{element_id}")
def put_geste_atelier(
    execution_id: int,
    element_id: str,
    geste: GesteAtelier,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Range (ou remplace) le geste du client sur une décision AD-xx. 409 hors de la porte
    d'architecture, 404 pour une décision inconnue, 422 pour une reprise sans commentaire."""
    from pydantic import ValidationError

    from app.services import revue_atelier
    execution = verify_execution_access(execution_id, current_user.id, db)
    try:
        revue_atelier.poser_geste(db, execution, element_id, geste.statut, geste.commentaire)
    except revue_atelier.PorteFermee as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except revue_atelier.DecisionInconnue as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=e.errors(include_url=False, include_context=False))
    return _revue_atelier_corps(db, execution)


@router.delete("/execute/{execution_id}/revue-atelier/{element_id}")
def delete_geste_atelier(
    execution_id: int,
    element_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retire le geste du client sur une décision (la ligne redevient « à revoir »)."""
    from app.services import revue_atelier
    execution = verify_execution_access(execution_id, current_user.id, db)
    try:
        revue_atelier.retirer_geste(db, execution, element_id)
    except revue_atelier.PorteFermee as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    return _revue_atelier_corps(db, execution)


# ── Mission porte des cas d'usage (20/12/2026) : revue des UC d'Olivia avant Emma ──

class GesteRetrait(BaseModel):
    ids: List[str]


class GesteCas(BaseModel):
    id: str
    texte: Optional[str] = None


class DemandeFusion(BaseModel):
    ids: List[str]
    consigne: Optional[str] = None


class DecisionRevue(BaseModel):
    decision: str  # « accepter » | « refuser »


def _decision_revue(d: DecisionRevue) -> bool:
    if d.decision not in ("accepter", "refuser"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"décision inconnue {d.decision!r} : « accepter » ou « refuser »")
    return d.decision == "accepter"


def _revue_cas_usage_corps(db: Session, execution: Execution) -> dict:
    """Ce que l'écran de la porte montre : cas et statuts, coût estimé de la suite (recalculé sur
    les UC retenus), exigences sans UC, fusion en attente, second temps à décider, journal."""
    from app.services import estimation_suite, revue_cas_usage as rcu
    db.refresh(execution)
    cas = rcu.cas(db, execution)
    n = sum(1 for c in cas if c["statut"] == "retenu")
    estimation, indisponible = None, None
    try:
        estimation = estimation_suite.estimer_pour_execution(db, execution, n)
    except (estimation_suite.EstimationImpossible, Exception) as e:  # dit, jamais deviné
        logger.error("[Porte UC] estimation de la suite impossible (exécution %s) : %s", execution.id, e)
        indisponible = str(e)
    second, second_indisponible = None, None
    try:
        second = rcu.second_temps_a_la_porte(db, execution) if rcu.porte_ouverte(execution) else None
    except Exception as e:
        logger.error("[Porte UC] second temps illisible (exécution %s) : %s", execution.id, e)
        second_indisponible = str(e)
    revue = execution.revue_cas_usage or {}
    return {
        "execution_id": execution.id,
        "porte_ouverte": rcu.porte_ouverte(execution),
        "porte_franchie": rcu.porte_approuvee(execution),
        "revue_ouverte": execution.revue_cas_usage is not None,
        "uc_initiaux": revue.get("uc_initiaux"),
        "uc_retenus": n,
        "cas": cas,
        "estimation": estimation,
        "estimation_indisponible": indisponible,
        "brs_sans_cas": rcu.brs_sans_cas(db, execution),
        "fusion_en_attente": revue.get("fusion_en_attente"),
        "second_temps": second,
        "second_temps_indisponible": second_indisponible,
        "journal": revue.get("journal") or [],
    }


def _erreur_revue(e: Exception) -> HTTPException:
    from app.services import revue_cas_usage as rcu
    if isinstance(e, rcu.PorteFermee):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if isinstance(e, rcu.CasInconnu):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    if isinstance(e, rcu.GesteRefuse):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    if isinstance(e, rcu.OliviaIndisponible):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))
    raise e


@router.get("/execute/{execution_id}/choix-cas-usage")
def get_choix_cas_usage(execution_id: int, db: Session = Depends(get_db),
                        current_user: User = Depends(get_current_user)):
    """S7 — à la validation des exigences : 1, 2 ou 3 cas par exigence, et le coût estimé de chacun.
    Une estimation impossible est dite (`indisponible`) ; le choix reste possible."""
    from app.models.business_requirement import BRStatus, BusinessRequirement
    from app.services import estimation_suite, noms_cas_usage
    execution = verify_execution_access(execution_id, current_user.id, db)
    n = db.query(BusinessRequirement).filter(
        BusinessRequirement.execution_id == execution.id,
        BusinessRequirement.status != BRStatus.DELETED).count()
    try:
        return {**estimation_suite.estimer_par_choix(db, execution, n), "indisponible": None}
    except Exception as e:  # dit, jamais deviné
        logger.error("[S7] estimation par choix impossible (exécution %s) : %s", execution.id, e)
        return {"exigences": n, "defaut": noms_cas_usage.CAS_PAR_EXIGENCE_DEFAUT, "variante": None,
                "options": [{"cas_par_exigence": c, "uc_max": n * c, "credits": None}
                            for c in noms_cas_usage.CAS_PAR_EXIGENCE_CHOIX],
                "indisponible": "estimation momentanément indisponible"}


@router.get("/execute/{execution_id}/revue-cas-usage")
def get_revue_cas_usage(execution_id: int, db: Session = Depends(get_db),
                        current_user: User = Depends(get_current_user)):
    """État de la revue des cas d'usage (porte `after_use_cases`)."""
    execution = verify_execution_access(execution_id, current_user.id, db)
    return _revue_cas_usage_corps(db, execution)


@router.post("/execute/{execution_id}/revue-cas-usage/retirer")
def post_retirer_cas(execution_id: int, geste: GesteRetrait, db: Session = Depends(get_db),
                     current_user: User = Depends(get_current_user)):
    """Retire un ou plusieurs cas (sans IA, immédiat, gratuit). 409 hors porte, 404 cas inconnu."""
    from app.services import revue_cas_usage as rcu
    execution = verify_execution_access(execution_id, current_user.id, db)
    try:
        rcu.retirer(db, execution, geste.ids, current_user.id)
    except (rcu.PorteFermee, rcu.CasInconnu, rcu.GesteRefuse) as e:
        raise _erreur_revue(e)
    return _revue_cas_usage_corps(db, execution)


@router.post("/execute/{execution_id}/revue-cas-usage/retablir")
def post_retablir_cas(execution_id: int, geste: GesteCas, db: Session = Depends(get_db),
                      current_user: User = Depends(get_current_user)):
    from app.services import revue_cas_usage as rcu
    execution = verify_execution_access(execution_id, current_user.id, db)
    try:
        rcu.retablir(db, execution, geste.id, current_user.id)
    except (rcu.PorteFermee, rcu.CasInconnu, rcu.GesteRefuse) as e:
        raise _erreur_revue(e)
    return _revue_cas_usage_corps(db, execution)


@router.post("/execute/{execution_id}/revue-cas-usage/commentaires")
def post_commenter_cas(execution_id: int, geste: GesteCas, db: Session = Depends(get_db),
                       current_user: User = Depends(get_current_user)):
    """Commentaire structuré sur un cas : relu par Olivia si elle reprend ce cas (fusion)."""
    from app.services import revue_cas_usage as rcu
    execution = verify_execution_access(execution_id, current_user.id, db)
    try:
        rcu.commenter(db, execution, geste.id, geste.texte or "", current_user.id)
    except (rcu.PorteFermee, rcu.CasInconnu, rcu.GesteRefuse) as e:
        raise _erreur_revue(e)
    return _revue_cas_usage_corps(db, execution)


@router.post("/execute/{execution_id}/revue-cas-usage/fusion")
def post_fusion_cas(execution_id: int, demande: DemandeFusion, db: Session = Depends(get_db),
                    current_user: User = Depends(get_current_user)):
    """« Fusionner avec… » : Olivia rédige le cas fusionné (appel facturé), montré avant application."""
    from app.services import revue_cas_usage as rcu
    execution = verify_execution_access(execution_id, current_user.id, db)
    try:
        rcu.proposer_fusion(db, execution, demande.ids, current_user.id, demande.consigne)
    except (rcu.PorteFermee, rcu.CasInconnu, rcu.GesteRefuse, rcu.OliviaIndisponible) as e:
        raise _erreur_revue(e)
    return _revue_cas_usage_corps(db, execution)


@router.post("/execute/{execution_id}/revue-cas-usage/fusion/decision")
def post_decision_fusion(execution_id: int, d: DecisionRevue, db: Session = Depends(get_db),
                         current_user: User = Depends(get_current_user)):
    from app.services import revue_cas_usage as rcu
    accepter = _decision_revue(d)
    execution = verify_execution_access(execution_id, current_user.id, db)
    try:
        rcu.decider_fusion(db, execution, accepter, current_user.id)
    except (rcu.PorteFermee, rcu.CasInconnu, rcu.GesteRefuse) as e:
        raise _erreur_revue(e)
    return _revue_cas_usage_corps(db, execution)


@router.post("/execute/{execution_id}/revue-cas-usage/propositions/{message_id}/decision")
def post_decision_proposition_uc(execution_id: int, message_id: int, d: DecisionRevue,
                                 db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """La proposition d'Olivia faite dans le chat : acceptée, la liste change ; refusée, rien.
    Une seule décision par proposition."""
    from app.models.project_conversation import ProjectConversation
    from app.services import propositions_cr, revue_cas_usage as rcu
    accepter = _decision_revue(d)
    execution = verify_execution_access(execution_id, current_user.id, db)
    carte = db.query(ProjectConversation).filter(
        ProjectConversation.id == message_id, ProjectConversation.execution_id == execution_id,
        ProjectConversation.project_id == execution.project_id, ProjectConversation.role == "assistant").first()
    lu = propositions_cr.lire(carte.message) if carte else None
    if not lu or lu["format"] != propositions_cr.FORMAT_PROPOSITION_UC:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proposition introuvable pour cette exécution")
    if propositions_cr.decision_uc(db, execution_id, message_id) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cette proposition a déjà reçu une décision.")
    try:
        if accepter:
            rcu.appliquer_proposition(db, execution, lu["donnees"], message_id, current_user.id)
        else:
            rcu.tracer_refus_proposition(db, execution, lu["donnees"], message_id, current_user.id)
    except (rcu.PorteFermee, rcu.CasInconnu, rcu.GesteRefuse) as e:
        raise _erreur_revue(e)
    db.add(ProjectConversation(
        project_id=execution.project_id, execution_id=execution_id, agent_id=carte.agent_id, role="user",
        message=propositions_cr.envelopper_decision_uc(message_id, "acceptee" if accepter else "refusee"),
        tokens_used=0))
    db.commit()
    return _revue_cas_usage_corps(db, execution)


@router.post("/execute/{execution_id}/resume", response_model=ExecutionStartResponse, status_code=status.HTTP_202_ACCEPTED)
@require_feature("sds_document")
async def resume_execution(
    execution_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Resume execution after BR validation or architecture validation (H12)."""
    # P0: sync DB access offloaded to a worker thread.
    execution = await asyncio.to_thread(verify_execution_access, execution_id, current_user.id, db)

    # Parse optional action from request body
    action = None
    annotations_brutes = None
    cas_par_exigence = None
    try:
        body = await request.json()
        action = body.get("action")
        cas_par_exigence = body.get("cas_par_exigence")
        annotations_brutes = body.get("annotations")
    except Exception:
        pass  # No body or invalid JSON — action stays None

    allowed_statuses = [
        ExecutionStatus.WAITING_BR_VALIDATION,
        ExecutionStatus.WAITING_USE_CASE_VALIDATION,
        ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION,
        # P2-Full: Configurable validation gates
        ExecutionStatus.WAITING_EXPERT_VALIDATION,
        ExecutionStatus.WAITING_SDS_VALIDATION,
        ExecutionStatus.WAITING_BUILD_VALIDATION,
        ExecutionStatus.FAILED,
    ]
    if execution.status not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot resume execution. Current status: {execution.status.value}",
        )

    # UI lot A / A3 — la validation des BR et celle de l'architecture ne
    # passent pas par les portes configurables : la decision (et le retour
    # element par element du client) est tracee ici, dans
    # `validation_history`, pour que l'agent relance la relise.
    decision_a_tracer = None
    details_decision = None
    from app.services import noms_cas_usage
    if execution.status == ExecutionStatus.WAITING_BR_VALIDATION:
        # S7 : 1 à 3 cas par exigence ; sans choix, le défaut est tracé. Hors bornes : refus.
        try:
            details_decision = {noms_cas_usage.CLE_CHOIX: noms_cas_usage.valider_cas_par_exigence(
                noms_cas_usage.CAS_PAR_EXIGENCE_DEFAUT if cas_par_exigence is None else cas_par_exigence)}
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    elif cas_par_exigence is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le nombre de cas par exigence se choisit à la validation des exigences.")
    if execution.status in (
        ExecutionStatus.WAITING_BR_VALIDATION,
        ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION,
    ):
        if execution.status == ExecutionStatus.WAITING_BR_VALIDATION:
            porte, approuvee = "after_br_extraction", True
        else:
            porte, approuvee = "after_architecture", action == "approve_architecture"
            # Mission plateforme Fontanel (§4) : les gestes de l'atelier sur les décisions
            # d'architecture (executions.revue_atelier) entrent dans la décision de la porte.
            from app.services import revue_atelier
            from app.services.retour_client import AnnotationsRefusees
            try:
                annotations_brutes = revue_atelier.fusionner(execution, annotations_brutes)
            except AnnotationsRefusees as e:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
        decision_a_tracer = (
            porte,
            approuvee,
            _verifier_annotations_de_reprise(porte, approuvee, annotations_brutes),
        )
    elif annotations_brutes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Annotations refusees : cette reprise ne relance aucun agent qui "
                "les relirait. Utilisez /validation-gate/submit pour une porte."
            ),
        )

    def _tracer_decision():
        if decision_a_tracer is None:
            return
        from app.services.validation_gate_service import ValidationGateService

        porte, approuvee, annotations = decision_a_tracer
        ValidationGateService(db).enregistrer_decision(
            execution_id, porte, approuvee, annotations, details_decision
        )
        if porte == "after_architecture":
            # La décision porte désormais les gestes de l'atelier : une seule liste.
            from app.services import revue_atelier
            ex = db.query(Execution).get(execution_id)
            revue_atelier.vider(db, ex)

    # ── Mission porte des cas d'usage (20/12/2026) : « Valider les cas d'usage » ──
    if execution.status == ExecutionStatus.WAITING_USE_CASE_VALIDATION:
        try:
            body = await request.json()
        except Exception:
            body = {}
        return await _valider_porte_cas_usage(execution, body or {}, db, current_user)

    # ── H12: Architecture validation resume ──
    if execution.status == ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION:
        if action not in ("approve_architecture", "revise_architecture"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Action required: 'approve_architecture' or 'revise_architecture'",
            )
        logger.info(f"[Resume] Architecture validation: action={action}, execution={execution_id}")
        await asyncio.to_thread(_tracer_decision)
        pool = await get_redis_pool()
        # CAL-07 — la reprise reste sur la file du lancement.
        await enfiler_execution(
            pool,
            db,
            execution,
            "resume_architecture_task",
            file=await file_de_reprise(pool, execution),
            execution_id=execution.id,
            project_id=execution.project_id,
            action=action,
        )
        return ExecutionStartResponse(
            execution_id=execution.id,
            status="resumed",
            message=f"Architecture validation: {action}. Use the progress endpoint to track status.",
        )

    # ── BR validation resume (existing logic) ──
    def _determine_resume_point():
        # VAGUE 1 / FILE C — PROD-05 = CAL-03. Cette fonction ne rendait que
        # `phase2_ba` (traduit en `phase2`, Olivia rejouee) quel que soit
        # l'avancement reel. Sur l'execution 172 du 15/09, arretee apres Emma
        # (`last_completed_phase='phase2_5_emma'`), la reprise juste etait
        # `phase3` : elle a du etre enfilee a la main. Le checkpoint commande
        # desormais, via la table partagee avec `execute_workflow`.
        if execution.status == ExecutionStatus.WAITING_BR_VALIDATION:
            # La validation des BR vient d'avoir lieu : c'est elle qui
            # commande, meme si un checkpoint plus avance traine d'une
            # tentative precedente.
            return "phase2_ba", 0
        if execution.status == ExecutionStatus.FAILED:
            from app.models.business_requirement import BusinessRequirement, BRStatus
            validated_brs = db.query(BusinessRequirement).filter(
                BusinessRequirement.project_id == execution.project_id,
                BusinessRequirement.status == BRStatus.VALIDATED,
            ).count()
            # Mission F5 — CAL-03 : un checkpoint inconnu leve CheckpointInconnu
            # (409 plus bas) ; il etait journalise puis ignore, et la reprise
            # repartait des BR validees (phase 2, tout rejoue).
            # Mission WBS reprise (16/12/2026) : `phase3_5` (WBS seul) quand l'etat reel
            # prouve la porte d'architecture approuvee et les ecarts produits.
            depuis_checkpoint = point_de_reprise_execution(db, execution)
            if depuis_checkpoint:
                logger.info(
                    f"[Resume] Execution {execution.id} : dernier checkpoint "
                    f"{execution.last_completed_phase!r} -> reprise en "
                    f"{depuis_checkpoint!r} (PROD-05)"
                )
                return depuis_checkpoint, validated_brs
            if validated_brs > 0:
                return "phase2_ba", validated_brs
        return None, 0

    # Import local, comme le reste du fichier (`pm_orchestrator_service_v2`
    # tire python-docx et chromadb ; un test verrouille cette propriete).
    from app.services.pm_orchestrator_service_v2 import (
        CheckpointInconnu,
        point_de_reprise_execution,
        resolve_resume_point,
    )

    try:
        resume_point, validated_brs = await asyncio.to_thread(_determine_resume_point)
    except CheckpointInconnu as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    # VAGUE 3 / §3.2 — `phase2_ba` etait une valeur morte de plus. Son effet
    # reel (rejouer depuis la phase 2) coincidait avec l'intention, mais par
    # accident : elle tombait dans la branche generique, comme les onze autres.
    # On la traduit pour que la coincidence devienne un contrat. Idempotente :
    # un point deja canonique (celui du checkpoint) traverse inchange.
    if resume_point:
        try:
            resume_point = resolve_resume_point(resume_point)
        except ValueError as e:  # F5 — CAL-03 : refus explicite, pas une erreur 500
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    if not resume_point and execution.status == ExecutionStatus.FAILED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot resume: no validated Business Requirements found.",
        )
    if resume_point == "phase2_ba" and validated_brs > 0:
        logger.info(f"Resuming FAILED execution {execution_id} with {validated_brs} validated BRs")

    if not resume_point:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot determine resume point.",
        )

    def _mark_running():
        try:
            execution.status = ExecutionStatus.RUNNING
            db.commit()
        except Exception:
            db.rollback()
            raise

    await asyncio.to_thread(_tracer_decision)
    await asyncio.to_thread(_mark_running)

    pool = await get_redis_pool()
    # CAL-07 — meme file qu'au lancement.
    await enfiler_execution(
        pool,
        db,
        execution,
        "execute_sds_task",
        file=await file_de_reprise(pool, execution),
        execution_id=execution.id,
        project_id=execution.project_id,
        selected_agents=execution.selected_agents,
        resume_from=resume_point,
    )

    return ExecutionStartResponse(
        execution_id=execution.id,
        status="resumed",
        message=f"Execution resumed from {resume_point}. Use the progress endpoint to track status.",
    )


async def _valider_porte_cas_usage(execution: Execution, body: dict, db: Session, current_user: User):
    """La décision de la porte des cas d'usage. Refus nommés (409) : action absente, fusion en
    attente, aucun UC retenu, exigences sans UC non confirmées, second temps sans réponse. Puis :
    réponse au second temps (montant calculé sur la liste finale), décision tracée dans
    `validation_history` (UC retenus, exigences confirmées), reprise à Emma (`phase2_5`)."""
    from app.services import revue_cas_usage as rcu
    from app.services.validation_gate_service import ValidationGateService

    if body.get("action") != "approve_use_cases":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Action required: 'approve_use_cases'")
    if body.get("annotations"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Les remarques sur les cas se donnent par « Commenter », pas avec la validation.")

    def _decider():
        db.refresh(execution)
        revue = execution.revue_cas_usage or {}
        if revue.get("fusion_en_attente"):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
                "code": "fusion_en_attente",
                "message": "Une fusion rédigée par Olivia attend votre réponse : acceptez-la ou refusez-la d'abord."})
        retenus = rcu.retenus(db, execution)
        if not retenus:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
                "code": "aucun_cas", "message": "Aucun cas d'usage retenu : la suite n'aurait rien à analyser."})
        sans = rcu.brs_sans_cas(db, execution)
        if sans and body.get("confirmer_brs_sans_cas") is not True:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
                "code": "brs_sans_cas", "brs": sans,
                "message": (f"{len(sans)} exigence(s) n'ont plus aucun cas d'usage retenu : "
                            f"{', '.join(b['id'] for b in sans)}. Confirmez pour continuer sans elles.")})
        second = rcu.second_temps_a_la_porte(db, execution)
        reponse_second = None
        if second is not None:
            if not body.get("second_temps"):
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
                    "code": "second_temps_requis", "second_temps": second,
                    "message": "Choisissez la suite sur Opus ou sur Sonnet avant de valider."})
            try:
                reponse_second = rcu.repondre_second_temps(db, execution, current_user.id, body["second_temps"])
            except rcu.SecondTempsRefuse as e:
                db.rollback()
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
                    "code": "second_temps_perime", "message": str(e), "second_temps": second})
        db.commit()
        ValidationGateService(db).enregistrer_decision(
            execution.id, rcu.PORTE, True, None,
            details={"uc_initiaux": revue.get("uc_initiaux"), "uc_retenus": len(retenus),
                     "brs_sans_cas_confirmees": [b["id"] for b in sans],
                     "gestes": len(revue.get("journal") or []), "second_temps": reponse_second})
        ex = db.query(Execution).get(execution.id)
        ex.pending_validation = None
        ex.status = ExecutionStatus.RUNNING
        db.commit()

    await asyncio.to_thread(_decider)
    pool = await get_redis_pool()
    await enfiler_execution(
        pool, db, execution, "execute_sds_task", file=await file_de_reprise(pool, execution),
        execution_id=execution.id, project_id=execution.project_id,
        selected_agents=execution.selected_agents, resume_from="phase2_5")
    return ExecutionStartResponse(
        execution_id=execution.id, status="resumed",
        message="Use cases validated: Emma starts. Use the progress endpoint to track status.")


@router.post("/execute/{execution_id}/relancer-wbs", response_model=ExecutionStartResponse,
             status_code=status.HTTP_202_ACCEPTED)
@require_feature("sds_document")
async def relancer_au_wbs(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Relance un SDS terminé à partir du WBS (demande de Sam du 23/12/2026, exécution 204).

    Conception validée, couverture d'Emma et écarts conservés ; repartent le WBS de Marcus,
    les experts et l'écriture du SDS (reprise `phase3_5` du 16/12). Refus (409, raison dite,
    rien de changé) hors d'un SDS terminé sans BUILD dont la conception a ses écarts.
    """
    execution = await asyncio.to_thread(verify_execution_access, execution_id, current_user.id, db)
    from app.services.execution_state import ExecutionStateMachine
    from app.services.pm_orchestrator_service_v2 import CHECKPOINT_RELANCE_WBS, relance_wbs_possible

    def _preparer() -> Optional[str]:
        possible, raison = relance_wbs_possible(db, execution)
        if not possible:
            return raison
        avant = execution.last_completed_phase
        # Transition autorisée et tracée (state_history) ; elle verrouille la ligne : une
        # seconde relance simultanée trouve l'état `queued` et est refusée.
        ExecutionStateMachine(db, execution.id).transition_to(
            "queued", {"relance": "wbs", "checkpoint_avant": avant, "par": current_user.id})
        try:
            execution.last_completed_phase = CHECKPOINT_RELANCE_WBS
            db.commit()
        except Exception:
            db.rollback()
            raise
        logger.info(f"[Relance WBS] Execution {execution.id} : checkpoint {avant!r} -> "
                    f"{CHECKPOINT_RELANCE_WBS!r}, reprise phase3_5 ({raison})")
        return None

    refus = await asyncio.to_thread(_preparer)
    if refus:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"Relance au WBS refusée : {refus}.")

    pool = await get_redis_pool()
    await enfiler_execution(
        pool,
        db,
        execution,
        "execute_sds_task",
        file=await file_de_reprise(pool, execution),
        execution_id=execution.id,
        project_id=execution.project_id,
        selected_agents=execution.selected_agents,
        resume_from="phase3_5",
    )
    return ExecutionStartResponse(
        execution_id=execution.id,
        status="resumed",
        message="SDS relancé à partir du WBS : WBS, experts puis écriture du SDS.",
    )


@router.post("/execute/{execution_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
async def cancel_execution(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Demande l'annulation d'une execution en cours (CAL-07).

    VAGUE 1 / FILE C. Avant, aucune route n'existait : « seul un redemarrage du
    worker interrompt une execution, et il tue toutes les autres » — c'est-a-
    dire le geste que PROD-04 vient de desarmer.

    Deux mecanismes, complementaires :

    1. **abandon ARQ** (`Job.abort()`, rendu effectif par `allow_abort_jobs`) :
       coupe le job, sur la file ou l'execution a ete enfilee et non sur celle
       de ce processus ;
    2. **annulation cooperative** : `cancel_requested_at` est relue par
       l'orchestrateur entre deux phases. C'est elle qui ferme proprement
       l'execution en CANCELLED et conserve le travail deja produit ; l'abandon
       seul laisserait une execution RUNNING sans job (que le demarrage du
       worker reconcilierait, mais plus tard).

    La reponse dit lequel des deux a pu etre engage : une annulation qui ne
    dirait pas ce qu'elle a fait serait indistinguable d'un accuse de reception.
    """
    execution = await asyncio.to_thread(
        verify_execution_access, execution_id, current_user.id, db
    )

    statuts_terminaux = (
        ExecutionStatus.COMPLETED,
        ExecutionStatus.FAILED,
        ExecutionStatus.CANCELLED,
    )
    if execution.status in statuts_terminaux:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Execution deja terminee (statut {execution.status.value}) : "
                f"il n'y a rien a annuler."
            ),
        )

    def _noter_la_demande():
        try:
            execution.cancel_requested_at = datetime.now(timezone.utc)
            db.commit()
        except Exception:
            db.rollback()
            raise

    # La demande est notee AVANT l'abandon : si l'abandon echoue, l'annulation
    # reste lisible par l'orchestrateur au prochain point d'arret.
    await asyncio.to_thread(_noter_la_demande)

    job_abandonne = False
    if execution.arq_job_id:
        file_du_job = execution.arq_queue_name or ARQ_QUEUE_NAME
        try:
            pool = await get_redis_pool()
            job_abandonne = bool(
                await Job(
                    execution.arq_job_id, pool, _queue_name=file_du_job
                ).abort(timeout=0)
            )
        except Exception as e:
            logger.warning(
                f"[Cancel] Abandon du job {execution.arq_job_id} impossible "
                f"({e}) — l'annulation cooperative reste active"
            )
    else:
        logger.info(
            f"[Cancel] Execution {execution_id} sans arq_job_id : seule "
            f"l'annulation cooperative s'applique"
        )

    return {
        "execution_id": execution_id,
        "status": "cancel_requested",
        "job_aborted": job_abandonne,
        "message": (
            "Annulation demandee. L'execution s'arretera a la fin de la phase "
            "en cours ; le travail deja produit est conserve."
        ),
    }


@router.get("/execute/{execution_id}/progress")
def get_execution_progress(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_from_token_or_header),
):
    """Get current progress of an execution."""
    execution = verify_execution_access(execution_id, current_user.id, db)
    agent_progress, overall_progress, current_phase = build_agent_progress(execution)

    return {
        "execution_id": execution.id,
        "project_id": execution.project_id,
        "status": execution.status.value if hasattr(execution.status, "value") else str(execution.status),
        "execution_state": execution.execution_state or "draft",
        "overall_progress": overall_progress,
        "current_phase": current_phase,
        "agent_progress": agent_progress,
        "sds_document_path": execution.sds_document_path,
        # B1-bis : `status: "failed"` seul ne disait pas pourquoi. Ce champ vaut
        # `None` tant que la cause n'est pas reconnue — on ne devine pas.
        "failure_reason": motif_echec_execution(db, execution),
        # VAGUE 1 / FILE C (PROD-07, GL-10) — champ ADDITIF : ce qui a manque
        # pendant l'execution sans l'arreter (RAG injoignable, expert en echec,
        # livrable non persiste). Sans lui, un SDS annonce termine ne disait pas
        # ce qu'il ne contenait pas. Liste vide = rien a signaler ; l'absence de
        # degradation se lit, elle ne se devine pas.
        "degraded": execution.degraded or [],
    }


def _load_progress_snapshot(execution_id: int, user_id: int):
    """Lit une exécution dans une session COURTE et rend des types simples.

    kim:PROD-02 — motif posé par LOT-G sur chat_ws_routes.py (7367c09) : la
    session est ouverte, lue et fermée à l'intérieur de cet appel, qui tourne
    dans un thread. Aucune connexion n'est donc tenue à travers un `await`, et
    le SQLAlchemy synchrone ne gèle plus la boucle d'événements.

    Rend None si l'exécution a disparu ou ne appartient plus à `user_id`.
    """
    db = SessionLocal()
    try:
        execution = (
            db.query(Execution)
            .join(Project)
            .filter(Execution.id == execution_id, Project.user_id == user_id)
            .first()
        )
        if not execution:
            return None

        agent_prog, overall, phase = build_agent_progress(execution)
        current_status = (
            execution.status.value if hasattr(execution.status, "value") else str(execution.status)
        )
        payload = {
            "execution_id": execution.id,
            "status": current_status,
            "execution_state": execution.execution_state or "draft",
            "overall_progress": overall,
            "current_phase": phase,
            "agent_progress": agent_prog,
            # B1-bis : meme champ que /progress. Le flux SSE est ce que le
            # front suit reellement pendant une execution ; sans lui le motif
            # n'arriverait qu'a un rechargement de page.
            "failure_reason": motif_echec_execution(db, execution),
            # PROD-07 / GL-10 : idem, les degradations suivent le meme chemin
            # que le motif d'echec.
            "degraded": execution.degraded or [],
        }
        return payload, current_status, overall
    finally:
        db.close()


@router.get("/execute/{execution_id}/progress/stream")
async def stream_execution_progress(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_from_token_or_header),
):
    """Stream execution progress updates via Server-Sent Events (SSE).

    kim:SEC-07 — l'authentification passe par la dépendance commune, qui essaie
    l'en-tête `Authorization` AVANT le paramètre d'URL `token`. Le paramètre
    reste accepté (EventSource ne sait pas envoyer d'en-tête), donc le frontend
    actuel continue de fonctionner ; mais il n'est plus *obligatoire*, ce qui
    débloque la bascule côté client. Tant que le frontend passe le jeton en
    query string, celui-ci continue d'atterrir dans les journaux nginx :
    ce correctif lève le verrou serveur, il ne referme pas l'exposition.

    Il remplace aussi une validation manuelle qui importait
    `app.services.auth_service` — module inexistant dans le dépôt. Le
    `except Exception` transformait le ModuleNotFoundError en 401, si bien que
    ce flux SSE refusait TOUT LE MONDE, jeton valide compris.
    """
    verify_execution_access(execution_id, current_user.id, db)

    # kim:PROD-02 — la session de `Depends(get_db)` n'est rendue au pool qu'à la
    # fin de la réponse, or une réponse SSE dure jusqu'à max_duration (600 s).
    # Une requête de contrôle d'accès de quelques millisecondes immobilisait
    # donc une connexion PostgreSQL pendant dix minutes, par client connecté au
    # monitoring. On la rend maintenant : la vérification est faite, le
    # générateur n'utilisera plus cette session (il ouvre les siennes, courtes).
    # `get_db` refermera derrière nous, `close()` est idempotent.
    user_id = current_user.id
    db.close()

    # Try notifications, fallback to polling
    # Pre-initialize to satisfy static analysis (ruff F823) — both branches of
    # the try/except below set these, but ruff doesn't infer that.
    use_notifications: bool = False
    notification_service = None
    try:
        from app.services.notification_service import get_notification_service

        notification_service = await get_notification_service()
        use_notifications = True
    except Exception as e:
        logger.debug(f"Notifications unavailable, using polling: {e}")
        # use_notifications and notification_service already pre-set above

    async def event_generator():
        # LOT-A bis : `use_notifications = False` plus bas, dans la branche
        # notifications, faisait de ce nom une LOCALE du générateur — la lecture
        # ci-dessous levait donc UnboundLocalError et le flux mourait sur sa
        # première ligne. Le `# noqa: F823` qui accompagnait cette ligne
        # qualifiait l'alerte ruff de faux positif : elle était fondée. Le défaut
        # était invisible parce que la route renvoyait 401 à tout le monde
        # (import de `app.services.auth_service`, module inexistant).
        nonlocal use_notifications

        last_status = None
        last_progress = -1
        max_duration = 600
        start_time = asyncio.get_event_loop().time()
        poll_interval = 3 if use_notifications else 2

        async def build_progress_data():
            # kim:PROD-02 — était `db.refresh(execution)`, du SQLAlchemy
            # synchrone exécuté directement dans ce générateur async : à chaque
            # tour de boucle, et pour chaque client connecté, la boucle
            # d'événements était bloquée le temps de l'aller-retour PostgreSQL.
            return await asyncio.to_thread(_load_progress_snapshot, execution_id, user_id)

        if use_notifications and notification_service:
            channel = f"execution_{execution_id}"
            try:
                async with notification_service.subscribe(channel) as queue:
                    while (asyncio.get_event_loop().time() - start_time) < max_duration:
                        try:
                            try:
                                await asyncio.wait_for(queue.get(), timeout=poll_interval)
                            except asyncio.TimeoutError:
                                pass
                            snapshot = await build_progress_data()
                            if snapshot is None:
                                yield f"data: {json.dumps({'event': 'close', 'reason': 'execution_gone'})}\n\n"
                                return
                            data, current_status, overall = snapshot
                            if current_status != last_status or overall != last_progress:
                                yield f"data: {json.dumps(data)}\n\n"
                                last_status = current_status
                                last_progress = overall
                            terminal = ["COMPLETED", "FAILED", "CANCELLED",
                                       "WAITING_EXPERT_VALIDATION", "WAITING_SDS_VALIDATION", "WAITING_BUILD_VALIDATION"]
                            if current_status.upper() in terminal or current_status in terminal:
                                yield f"data: {json.dumps({'event': 'close', 'status': current_status})}\n\n"
                                return
                        except Exception as e:
                            logger.error(f"SSE notification error: {e}")
                            break
            except Exception as e:
                logger.warning(f"SSE subscription failed, falling back to polling: {e}")
                use_notifications = False

        if not use_notifications:
            while (asyncio.get_event_loop().time() - start_time) < max_duration:
                try:
                    snapshot = await build_progress_data()
                    if snapshot is None:
                        yield f"data: {json.dumps({'event': 'close', 'reason': 'execution_gone'})}\n\n"
                        return
                    data, current_status, overall = snapshot
                    if current_status != last_status or overall != last_progress:
                        yield f"data: {json.dumps(data)}\n\n"
                        last_status = current_status
                        last_progress = overall
                    terminal = ["COMPLETED", "FAILED", "CANCELLED",
                               "WAITING_EXPERT_VALIDATION", "WAITING_SDS_VALIDATION", "WAITING_BUILD_VALIDATION"]
                    if current_status.upper() in terminal or current_status in terminal:
                        yield f"data: {json.dumps({'event': 'close', 'status': current_status})}\n\n"
                        return
                    await asyncio.sleep(poll_interval)
                except Exception as e:
                    yield f"data: {json.dumps({'event': 'error', 'message': str(e)})}\n\n"
                    return

        yield f"data: {json.dumps({'event': 'timeout'})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.get("/execute/{execution_id}/result", response_model=ExecutionResultResponse)
def get_execution_result(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get final execution result including SDS document information."""
    execution = verify_execution_access(execution_id, current_user.id, db)

    if execution.status != ExecutionStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Execution not yet completed. Current status: {execution.status.value}",
        )

    return ExecutionResultResponse(
        execution_id=execution.id,
        status=execution.status,
        sds_document_url=f"/api/pm-orchestrator/execute/{execution.id}/download" if execution.sds_document_path else None,
        execution_time=execution.duration_seconds,
        agents_used=len(execution.selected_agents) if execution.selected_agents else 0,
        total_cost=execution.total_cost,
        completed_at=execution.completed_at,
    )


@router.get("/execute/{execution_id}/download")
def download_sds_document(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_from_token_or_header),
):
    """Download the generated SDS document."""
    execution = verify_execution_access(execution_id, current_user.id, db)

    if not execution.sds_document_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SDS document not available")

    # VAGUE 1 / FILE C — PROD-12. Deux defauts ici :
    #
    # 1. le chemin en base ne prouvait pas un fichier sur le disque : un export
    #    avorte laissait la route servir un `FileResponse` sur un chemin
    #    inexistant, soit une erreur serveur au lieu d'un message clair ;
    # 2. le type et le nom annonçaient TOUJOURS du DOCX, meme pour un `.md` ou
    #    un `.html` — le client enregistrait un `.docx` que Word refuse
    #    d'ouvrir. Le format annonce suit desormais le fichier reellement
    #    presnt. La forme de la reponse (un fichier) est inchangee.
    chemin = Path(execution.sds_document_path)
    if not chemin.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"Livrable introuvable sur le disque ({chemin.name}) : "
                f"l'export est a refaire. Aucun agent n'a besoin d'etre relance."
            ),
        )

    project = db.query(Project).filter(Project.id == execution.project_id).first()
    extension = chemin.suffix.lower()
    filename = f"SDS_{project.name.replace(' ', '_')}_{execution.id}{extension}"

    return FileResponse(
        path=str(chemin),
        filename=filename,
        media_type=TYPES_MIME_LIVRABLE.get(extension, "application/octet-stream"),
    )


def chemin_version_editable(chemin_doc: Optional[str]) -> Path:
    """Fichier .docx a servir comme version editable du SDS.

    Fusion atelier -> studio (06/12/2026) : la phase 6 du studio (F1.7a)
    enregistre directement le .docx produit depuis le HTML structure ; il est
    servi tel quel. Un SDS exporte par l'atelier (PDF livrable) a son .docx
    range a cote (`chemin_editable_associe`). Sinon : 404 explicite.
    """
    from app.services.sds_export import chemin_editable_associe

    chemin_doc = (chemin_doc or "").strip()
    suffixe = Path(chemin_doc).suffix.lower() if chemin_doc else ""
    if suffixe == ".docx":
        chemin = Path(chemin_doc)
    elif suffixe == ".pdf":
        chemin = Path(chemin_editable_associe(chemin_doc))
    else:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aucune version editable pour ce SDS (ni .docx, ni PDF avec sa version editable).",
        )
    if not chemin.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Version editable introuvable sur le disque ({chemin.name}) : l'export est a refaire.",
        )
    return chemin


@router.get("/execute/{execution_id}/sds-editable")
def download_sds_editable(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_from_token_or_header),
):
    """Version editable (.docx) du SDS, exportee depuis la version en ligne.

    Le livrable de reference est le PDF (route /sds-pdf). Cette version est
    produite par conversion automatique : la mise en page peut contenir des
    erreurs a verifier — l'interface le dit avant le telechargement et
    l'en-tete `X-SDS-Avertissement` le porte. Le .docx de la phase 6 du studio
    (F1.7a) ne porte pas l'avertissement dans le corps ; celui d'un export de
    l'atelier (PDF + .docx a cote) le porte en tete.
    """
    execution = verify_execution_access(execution_id, current_user.id, db)
    chemin = chemin_version_editable(execution.sds_document_path)
    project = db.query(Project).filter(Project.id == execution.project_id).first()
    filename = f"SDS_{project.name.replace(' ', '_')}_{execution.id}_editable.docx"
    return FileResponse(
        path=str(chemin),
        filename=filename,
        media_type=TYPES_MIME_LIVRABLE[".docx"],
        headers={"X-SDS-Avertissement": "mise-en-page-a-verifier"},
    )


@router.get("/execute/{execution_id}/sds-html", response_class=HTMLResponse)
def get_sds_live_preview(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_from_token_or_header),
):
    """Live preview du SDS genere depuis la base PostgreSQL via Jinja2 partials.
    
    Aucun cout LLM. Build ~1.6s. Affiche en temps reel l'etat de la DB pour
    cette execution, meme si elle est en cours.
    
    Iter 8 — bascule du SDS DB-driven (vs ancien pipeline phase 5 Emma LLM).
    """
    verify_execution_access(execution_id, current_user.id, db)
    
    # Importer build_sds (extracted en fonction publique au lot D iter 7)
    import sys
    from pathlib import Path
    repo_root = Path(__file__).resolve().parents[5]
    tools_path = str(repo_root / "tools")
    if tools_path not in sys.path:
        sys.path.insert(0, tools_path)
    
    try:
        from build_sds import build_sds
        html = build_sds(execution_id)
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"build_sds failed for execution {execution_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"SDS rendering failed: {type(e).__name__}: {e}"
        )
    
    return HTMLResponse(content=html, status_code=200)


@router.get("/execute/{execution_id}/sds-pdf")
def get_sds_pdf(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_from_token_or_header),
):
    """Mission F1 — F1.7(b) : PDF du SDS produit côté serveur.

    Même HTML que `/sds-html` (construit depuis la base), imprimé par Chrome sans
    interface avec la feuille d'impression du gabarit. Les diagrammes Mermaid sont
    rendus, puisque les scripts s'exécutent. Un outil absent donne un 503 explicite.
    """
    from fastapi.responses import Response
    from app.services import export_sds

    execution = verify_execution_access(execution_id, current_user.id, db)
    import sys
    repo_root = Path(__file__).resolve().parents[5]
    tools_path = str(repo_root / "tools")
    if tools_path not in sys.path:
        sys.path.insert(0, tools_path)
    try:
        from build_sds import build_sds
        html = build_sds(execution_id)
    except Exception as e:
        logging.getLogger(__name__).error(f"build_sds failed for execution {execution_id}: {e}", exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail=f"SDS rendering failed: {type(e).__name__}: {e}")
    try:
        pdf = export_sds.html_vers_pdf(html)
    except export_sds.ExportImpossible as e:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))
    project = db.query(Project).filter(Project.id == execution.project_id).first()
    import unicodedata
    from urllib.parse import quote
    nom = f"SDS_{(project.name if project else 'projet').replace(' ', '_')}_{execution_id}.pdf"
    # En-tête en latin-1 : nom ASCII de repli + nom exact encodé (RFC 6266 / 5987).
    ascii_ = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().replace('"', "")
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition":
                             f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nom)}"})


@router.get("/executions", response_model=List[ExecutionSchema])
def list_executions(
    project_id: int = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get execution history for the current user."""
    query = db.query(Execution).filter(Execution.user_id == current_user.id)

    if project_id:
        project = db.query(Project).filter(
            Project.id == project_id, Project.user_id == current_user.id
        ).first()
        if not project:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        query = query.filter(Execution.project_id == project_id)

    return query.order_by(Execution.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/agents")
def list_available_agents(
    current_user: User = Depends(get_current_user),
):
    """Get list of all available Salesforce agents with their metadata."""
    from app.services.agent_integration import AgentIntegrationService

    agent_service = AgentIntegrationService()
    agents = agent_service.get_available_agents()
    return {"agents": agents}


@router.get("/execute/{execution_id}/budget")
def get_execution_budget(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get budget status for an execution (P1.1). Réservé à son propriétaire : la route répondait à
    tous, sans connexion, pour n'importe quel numéro (constaté sur le studio le 23/12/2026)."""
    if not db.query(Execution.id).filter(
            Execution.id == execution_id, Execution.user_id == current_user.id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Execution not found")
    service = BudgetService(db)
    try:
        return service.check_budget(execution_id)
    except BudgetExceededError as e:
        return {
            "allowed": False,
            "limit_type": e.limit_type,
            "current": e.current,
            "limit": e.limit,
            "message": str(e),
        }


def _lire_battement_arq(brut) -> dict:
    """Decoupe la valeur du battement ARQ (`<date> j_complete=3 ... queued=2`)."""
    texte = brut.decode() if isinstance(brut, bytes) else str(brut)
    compteurs = {"raw": texte}
    for morceau in texte.split():
        cle, sep, valeur = morceau.partition("=")
        if sep and valeur.isdigit():
            compteurs[cle] = int(valeur)
    return compteurs


@router.get("/workers/health")
async def worker_health(response: Response):
    """Etat REEL du worker ARQ.

    Vague 2 / file B — OPS-02 (Astra L924). La sonde faisait
    `LLEN arq:queue:<file>` — mauvaise cle (ARQ range ses taches dans
    l'ensemble trie `<file>`) et mauvais type : elle annoncait 0 tache en
    attente quoi qu'il arrive. Elle ne regardait pas le worker du tout, et
    rendait 200 Redis injoignable.

    Desormais :
      - battement : cle `<file>:health-check`, posee par le worker toutes les
        `health_check_interval` (30 s) et expiree juste apres. Absente =
        worker arrete ou bloque -> 503 ;
      - file : `ZCARD <file>` et age de la plus ancienne tache (score ARQ =
        horodatage d'execution prevue, en ms) ;
      - Redis injoignable -> 503.
    """
    from arq.constants import health_check_key_suffix

    cle_battement = f"{ARQ_QUEUE_NAME}{health_check_key_suffix}"
    try:
        pool = await get_redis_pool()
        info = await pool.info()
        queued = await pool.zcard(ARQ_QUEUE_NAME)
        plus_ancienne = await pool.zrange(ARQ_QUEUE_NAME, 0, 0, withscores=True)
        battement = await pool.get(cle_battement)
        jobs = [] if battement is not None else await jobs_vivants(pool, ARQ_QUEUE_NAME)
    except Exception as e:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"redis": "error", "worker": "unknown", "detail": f"{type(e).__name__}: {e}"}

    age_s = None
    if plus_ancienne:
        _job, score_ms = plus_ancienne[0]
        age_s = max(0, int(datetime.now(timezone.utc).timestamp() - score_ms / 1000))

    corps = {
        "redis": "connected",
        "redis_version": info.get("redis_version", "unknown"),
        "queue": ARQ_QUEUE_NAME,
        "queued_jobs": queued,
        "oldest_job_age_s": age_s,
    }
    if battement is None and jobs:
        # B3 c : la boucle d'ARQ est prise par un long appel, mais un job bat : le worker travaille.
        corps["worker"] = "busy"
        corps["jobs"] = jobs
        corps["detail"] = "battement ARQ en retard, battement du job present : worker occupe"
        return corps
    if battement is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        corps["worker"] = "absent"
        corps["detail"] = (
            f"aucun battement ARQ ({cle_battement} absente ou expiree) : "
            "worker arrete, bloque ou sur une autre file"
        )
        return corps
    corps["worker"] = "up"
    corps["heartbeat"] = _lire_battement_arq(battement)
    return corps
