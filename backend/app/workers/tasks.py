"""ARQ task definitions for long-running executions."""
import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from app.database import SessionLocal
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
from app.utils.journal_long import journaliser
from app.workers.battement import Battement

logger = logging.getLogger("arq.worker")

def _clore_en_echec(db, execution_id: int, motif: str, code: str = None,
                    detail: str = None) -> bool:
    """Marque une execution FAILED avec un motif lisible, statut ET etat.

    VAGUE 1 / FILE C — CAL-02. Sert les deux sorties anormales d'un job : une
    exception metier, et une **annulation** (`job_timeout` d'ARQ, arret du
    worker). L'ancien code n'ecrivait que `status` et ne voyait pas
    l'annulation ; l'execution restait RUNNING jusqu'au redemarrage suivant.

    Une execution deja terminee n'est pas reecrite : un job annule apres coup
    ne doit pas transformer un succes en echec.

    Mission F5 — CAL-02 : le motif est une entree du journal JSON (`journal_execution`), avec un
    `code` quand la cause est connue ; il etait ajoute en texte brut et rendait le journal
    illisible pour `failure_reason`. Rend True si l'execution a ete close ici.
    """
    from app.models.execution import Execution, ExecutionStatus
    from app.services.journal_execution import ajouter_entree
    from app.services.execution_state import ExecutionStateMachine

    # Le job peut echouer sur une erreur de base (flush rejete) : la session
    # est alors en attente de rollback et toute lecture leve
    # PendingRollbackError. Sans ce rollback, l'execution restait RUNNING
    # (atelier 27/11, executions 1 et 2). Le travail non valide de la session
    # est de toute facon perdu ; on repart d'une transaction propre.
    try:
        db.rollback()
    except Exception:
        pass

    try:
        execution = db.query(Execution).get(execution_id)
        if execution is None:
            return False
        if execution.status in (
            ExecutionStatus.COMPLETED,
            ExecutionStatus.FAILED,
            ExecutionStatus.CANCELLED,
        ):
            return False
        # D1 (duel du 27/11, repris le 23/12) : une annulation demandee par l'utilisateur prime
        # sur la cause de l'arret (job interrompu, exception) : l'execution se ferme en CANCELLED,
        # pas en FAILED. Rend False : la cloture est voulue, aucune alerte admin a envoyer.
        if execution.cancel_requested_at:
            try:
                ExecutionStateMachine(db, execution_id).transition_to(
                    "cancelled", metadata={"raison": "annulation_demandee"}
                )
            except Exception as e:
                logger.warning(
                    f"[ARQ] Transition vers 'cancelled' refusee pour l'execution "
                    f"{execution_id} ({e}) — statut et etat poses directement"
                )
                execution.status = ExecutionStatus.CANCELLED
                execution.execution_state = "cancelled"
            ajouter_entree(
                execution,
                f"[Annulation] Annulation demandee le {execution.cancel_requested_at.isoformat()}. "
                f"Le travail deja produit est conserve.",
                type_="info", code="annulation", detail=detail or motif)
            execution.completed_at = datetime.now(timezone.utc)
            db.commit()
            logger.info(f"[ARQ] Execution {execution_id} close : annulation demandee")
            return False
        try:
            ExecutionStateMachine(db, execution_id).transition_to(
                "failed", metadata={"raison": motif[:200]}
            )
        except Exception as e:
            logger.warning(
                f"[ARQ] Transition vers 'failed' refusee pour l'execution "
                f"{execution_id} ({e}) — statut et etat poses directement"
            )
            execution.status = ExecutionStatus.FAILED
            execution.execution_state = "failed"
        ajouter_entree(execution, motif, code=code, detail=detail)
        execution.completed_at = datetime.now(timezone.utc)
        db.commit()
        return True
    except Exception as e:
        logger.error(f"[ARQ] Impossible de clore l'execution {execution_id} : {e}")
        try:
            db.rollback()
        except Exception:
            pass
        return False


def _clore_job_annule(db, execution_id: int, tache: str, debut: float, quoi: str) -> None:
    """CAL-02 (mission F5) : un job annule par ARQ est clos en echec, avec un motif qui dit si le
    delai a ete depasse ou si le worker s'est arrete, et une alerte admin.

    ARQ ne dit pas a la tache pourquoi il l'annule : `job_timeout` et l'arret du worker levent
    tous deux `CancelledError`. Le temps ecoule depuis le debut du job, compare au delai de ce type
    de tache (`delai_tache`, celui qu'ARQ applique), les distingue.
    """
    from app.services import admin_alert_service
    from app.services.journal_execution import MESSAGES_CLIENT
    from app.workers.job_timeout import delai_tache

    ecoule = time.monotonic() - debut
    try:
        delai = delai_tache(tache)
    except ValueError:  # reglage illisible : le worker n'aurait pas demarre ; on ne devine pas
        delai = None
    if delai is not None and ecoule >= delai - 1:
        code = "job_timeout"
        detail = (f"{quoi} : job annule par ARQ, delai de {delai} s depasse "
                  f"apres {ecoule:.0f} s (job_timeout).")
    else:
        code = "job_interrompu"
        detail = (f"{quoi} : job annule par ARQ apres {ecoule:.0f} s, avant son delai "
                  f"(arret du worker).")
    logger.error(f"[ARQ] Execution {execution_id} — {detail}")
    if not _clore_en_echec(db, execution_id, MESSAGES_CLIENT[code], code=code, detail=detail):
        return
    try:
        admin_alert_service.alerter_admin(
            "Delai depasse : execution arretee" if code == "job_timeout"
            else "Job interrompu : execution arretee",
            f"Execution {execution_id} — {detail} Close en echec ; aucune relance automatique.",
            cle_deduplication=f"job-annule-{execution_id}-{code}",
            execution_id=execution_id,
        )
    except Exception as e:  # l'alerte ne doit pas masquer la cloture
        logger.error(f"[ARQ] alerte admin impossible pour l'execution {execution_id} : {e}")


#: Statuts qui font d'un job un fantome : l'execution est deja close, le job
#: qui arrive est un reliquat (worker redemarre, double enfilage).
STATUTS_TERMINAUX = ("completed", "failed", "cancelled")


def _est_un_fantome(execution, resume_from) -> bool:
    """Ce job est-il un reliquat, ou une reprise demandee ?

    VAGUE 1 / FILE C — CAL-05. La garde d'origine refusait toute execution
    COMPLETED, FAILED ou CANCELLED. C'est juste pour un job orphelin ; c'est
    faux pour une reprise explicite : `/resume` et `/retry` posent un
    `resume_from`, et le job etait quand meme saute si le statut n'avait pas
    ete remis a RUNNING entre-temps (course avec le nettoyage du demarrage,
    reprise enfilee a la main, retry d'une execution reconciliee).

    `resume_from` est precisement le drapeau qui distingue les deux cas.

    Une execution CANCELLED reste refusee meme avec `resume_from` : une
    annulation est une decision, on ne la contourne pas par un parametre.
    """
    from app.models.execution import ExecutionStatus

    statut = execution.status
    valeur = statut.value if hasattr(statut, "value") else str(statut)
    if valeur not in STATUTS_TERMINAUX:
        return False
    if statut == ExecutionStatus.CANCELLED:
        return True
    if resume_from:
        logger.info(
            f"[ARQ] Execution {execution.id} est {valeur} mais le job porte "
            f"resume_from={resume_from!r} : reprise explicite, ce n'est pas un "
            f"job fantome (CAL-05)."
        )
        return False
    return True


def _poser_echeance_job(tache: str, debut: float) -> None:
    """Correctifs Vauclerc, lot E : l'échéance qu'ARQ applique à ce job (`delai_tache`), posée
    dans le contexte de la tâche ; les agents la voient (contexte copié dans leur thread) et une
    pause du consentement Opus qui ne tiendrait pas avant elle n'est pas commencée."""
    from app.services import annulation
    from app.workers.job_timeout import delai_tache
    annulation.poser_echeance_job(debut + delai_tache(tache))


async def execute_sds_task(ctx, execution_id: int, project_id: int,
                           selected_agents: list = None,
                           include_as_is: bool = False,
                           sfdx_metadata: dict = None,
                           resume_from: str = None):
    """ARQ task: Execute SDS workflow in isolated worker process."""
    debut = time.monotonic()
    _poser_echeance_job("sds", debut)
    db = SessionLocal()
    # Mission F5 — CAL-11 : battement du job, lu par la reconciliation des workers.
    bat = Battement(ctx.get("job_id")).demarrer()
    try:
        # BUG-008: Ghost job guard — skip if execution already completed/failed
        from app.models.execution import Execution, ExecutionStatus
        execution = db.query(Execution).get(execution_id)
        if execution and _est_un_fantome(execution, resume_from):
            logger.warning(f"[ARQ] Ghost job detected for exec {execution_id} (status={execution.status.value}), skipping")
            return {"skipped": True, "reason": "ghost_job", "execution_id": execution_id}

        service = PMOrchestratorServiceV2(db)
        result = await service.execute_workflow(
            execution_id=execution_id,
            project_id=project_id,
            selected_agents=selected_agents,
            include_as_is=include_as_is,
            sfdx_metadata=sfdx_metadata,
            resume_from=resume_from,
        )
        # PROD-04 : `execute_workflow` rend `{"success": False, "error": ...}`
        # sur un echec metier. L'ancien message « completed successfully » etait
        # ecrit dans les deux cas — un echec journalise comme un succes.
        if isinstance(result, dict) and result.get("success") is False:
            logger.error(
                f"[ARQ] Execution {execution_id} terminee en echec : "
                f"{result.get('error')}"
            )
        else:
            logger.info(f"[ARQ] Execution {execution_id} completed successfully")
        return result
    except asyncio.CancelledError:
        # CAL-02 : `job_timeout` d'ARQ et l'arret d'un worker annulent la tache.
        # `CancelledError` n'herite pas d'`Exception` depuis Python 3.8 : le
        # `except Exception` ci-dessous ne la voyait pas, et l'execution restait
        # RUNNING sans erreur visible jusqu'au redemarrage suivant.
        _clore_job_annule(db, execution_id, "sds", debut, "SDS")
        raise
    except Exception as e:
        logger.error(f"[ARQ] Execution {execution_id} failed: {e}")
        _clore_en_echec(db, execution_id, str(e))
        raise
    finally:
        bat.arreter()
        db.close()


async def resume_architecture_task(ctx, execution_id: int, project_id: int, action: str):
    """ARQ task: Resume from architecture validation pause."""
    debut = time.monotonic()
    _poser_echeance_job("architecture", debut)
    db = SessionLocal()
    # Mission F5 — CAL-11 : battement du job, lu par la reconciliation des workers.
    bat = Battement(ctx.get("job_id")).demarrer()
    try:
        # BUG-008: Ghost job guard
        from app.models.execution import Execution, ExecutionStatus
        execution = db.query(Execution).get(execution_id)
        if execution and _est_un_fantome(execution, None):
            logger.warning(f"[ARQ] Ghost resume detected for exec {execution_id} (status={execution.status.value}), skipping")
            return {"skipped": True, "reason": "ghost_job", "execution_id": execution_id}

        service = PMOrchestratorServiceV2(db)
        result = await service.resume_from_architecture_validation(
            execution_id=execution_id,
            project_id=project_id,
            action=action,
        )
        logger.info(f"[ARQ] Architecture resume {execution_id} completed: action={action}")
        return result
    except asyncio.CancelledError:
        _clore_job_annule(db, execution_id, "architecture", debut,
                          "Reprise apres validation d'architecture")
        raise
    except Exception as e:
        logger.error(f"[ARQ] Architecture resume {execution_id} failed: {e}")
        _clore_en_echec(db, execution_id, str(e))
        raise
    finally:
        bat.arreter()
        db.close()


def _marquer_projet_construit(db, project_id: int, execution_id: int) -> None:
    """B3 b : un BUILD reussi fait passer le projet a BUILD_COMPLETED. Avant, il restait « BUILD en cours »
    pour toujours. Seul un projet encore en BUILD est touche."""
    from app.models.project import Project, ProjectStatus
    projet = db.query(Project).filter(Project.id == project_id).first()
    if projet is None or projet.status != ProjectStatus.BUILD_IN_PROGRESS:
        logger.warning(f"[ARQ] BUILD {execution_id} reussi, projet {project_id} non marque : "
                       f"{'introuvable' if projet is None else projet.status.value}")
        return
    projet.status = ProjectStatus.BUILD_COMPLETED
    db.commit()


async def execute_build_task(ctx, project_id: int, execution_id: int):
    """ARQ task: Execute BUILD v2 with PhasedBuildExecutor."""
    from app.services.phased_build_executor import PhasedBuildExecutor
    from app.services.execution_state import ExecutionStateMachine, InvalidTransitionError
    from app.models.task_execution import TaskExecution
    from app.utils.build_guard import ensure_build_write_allowed_for_execution

    debut = time.monotonic()
    _poser_echeance_job("build", debut)
    db = SessionLocal()
    # Mission F5 — CAL-11 : battement du job, lu par la reconciliation des workers.
    bat = Battement(ctx.get("job_id")).demarrer()
    try:
        # BILL-05 / AS-05 : le worker ne revalidait aucun droit. Le palier a pu
        # changer entre l'enfilage et l'execution, et un job peut etre enfile
        # par un chemin qui aurait oublie sa porte. On relit le proprietaire en
        # base ; une execution ou un proprietaire introuvable est un refus.
        try:
            ensure_build_write_allowed_for_execution(execution_id, db)
        except Exception as refus:
            logger.error(
                f"[ARQ] BUILD v2 refuse pour l'execution {execution_id} : {refus}"
            )
            # B3 : sans cloture, l'execution restait RUNNING et le projet « BUILD en cours », sans
            # relance possible.
            _clore_en_echec(db, execution_id, "Le BUILD n'a pas démarré : il n'est pas autorisé pour ce compte.",
                            code="build_refuse", detail=str(refus))
            return {"success": False, "error": "build_not_allowed", "detail": str(refus)}

        logger.info(f"[ARQ] BUILD v2 starting for project {project_id}, execution {execution_id}")

        # Transition to build_running
        sm = ExecutionStateMachine(db, execution_id)
        try:
            sm.transition_to("build_running")
        except InvalidTransitionError:
            # B3 : relance d'un BUILD annule (`cancelled` n'ouvre que `queued`). Sans ce passage, l'etat
            # restait `cancelled`, la cloture etait refusee et l'execution restait RUNNING.
            sm.transition_to("queued")
            sm.transition_to("build_running")
        db.commit()

        tasks = db.query(TaskExecution).filter(
            TaskExecution.execution_id == execution_id
        ).all()

        wbs_tasks = []
        for task in tasks:
            wbs_tasks.append({
                "task_id": task.task_id,
                "task_name": task.task_name,
                "name": task.task_name,
                "target_object": task.task_name,
                "task_type": task.task_type,
                "assigned_agent": task.assigned_agent,
                "description": task.description or task.task_name,
                "phase_name": task.phase_name,
                "validation_criteria": task.validation_criteria or [],
                "deliverables": task.deliverables or [],
            })

        logger.info(f"[ARQ] BUILD v2 found {len(wbs_tasks)} tasks")

        executor = PhasedBuildExecutor(project_id, execution_id, db)
        # Initialize jordan_service (git/sfdx) before execute_build — without
        # this call, executor.jordan_service stays None and Phase 1 crashes on
        # create_phase_branch with NoneType. Symmetric close() in finally.
        await executor.initialize()
        try:
            result = await executor.execute_build(wbs_tasks)
        finally:
            await executor.close()

        # Transition to build_complete or failed
        if result.get("success"):
            sm.transition_to("build_complete")
            db.commit()
            _marquer_projet_construit(db, project_id, execution_id)
        else:
            # Par la cloture commune : motif au journal, et une annulation demandee reste une annulation.
            phases = [str(n) for n, p in (result.get("phase_results") or {}).items()
                      if isinstance(p, dict) and not p.get("success")]
            _clore_en_echec(db, execution_id,
                            "Le BUILD s'est arrêté" + (f" à la phase {', '.join(phases)}" if phases else "")
                            + ". Ce qui est déjà déployé est conservé ; vous pouvez le relancer.",
                            code="build_echec", detail=str(result.get("error") or "")[:2000] or None)

        journaliser(logger, logging.INFO, f"[ARQ] BUILD v2 completed, execution {execution_id}",
                    json.dumps(result, ensure_ascii=False, default=str))
        return result
    except asyncio.CancelledError:
        _clore_job_annule(db, execution_id, "build", debut, "BUILD")
        raise
    except Exception as e:
        logger.error(f"[ARQ] BUILD v2 error: {e}")
        _clore_en_echec(db, execution_id, str(e))
        raise
    finally:
        bat.arreter()
        db.close()
