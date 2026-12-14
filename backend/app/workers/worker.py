"""ARQ worker entry point.

Run with: python -m arq app.workers.worker.WorkerSettings
"""
import asyncio
import os
import logging
from datetime import timezone as _dt_timezone
from arq import cron, func
from arq.connections import ArqRedis
from arq.jobs import Job, JobStatus
from app.workers.arq_config import ARQ_QUEUE_NAME, REDIS_SETTINGS
from app.workers import battement
from app.workers.job_timeout import delai_tache, job_timeout_seconds
from app.workers.retention import (
    purge_chat_logs_task,
    purge_conversations_projet_task,
)
from app.workers.tasks import execute_sds_task, resume_architecture_task, execute_build_task

logger = logging.getLogger("arq.worker")


async def _job_absent_de_redis(redis, job_id: str, queue_name: str):
    """Le job `job_id` est-il absent de Redis ?

    VAGUE 1 / FILE C (PROD-04 = CAL-11). Rend `(absent, statut)`. `absent` ne
    vaut True que pour `JobStatus.not_found` : ni resultat, ni cle
    `arq:in-progress:` (un worker l'execute), ni entree en file. Un job
    `complete`, `in_progress` ou `queued` n'est PAS un fantome — c'est
    precisement ce que le nettoyage global detruisait.

    Rend `(False, None)` si Redis ne repond pas : sans reponse, pas de
    decision (regle 6 — on ne devine pas).
    """
    try:
        statut = await Job(job_id, redis, _queue_name=queue_name).status()
    except Exception as e:  # Redis injoignable, file inconnue...
        logger.warning(
            f"[Startup] Statut du job {job_id} illisible ({e}) — aucune decision prise"
        )
        return False, None
    return statut == JobStatus.not_found, statut


def _marquer_echouee(db, execution, job_id: str, statut, motif: str = None) -> None:
    """Passe une execution abandonnee en FAILED, statut ET etat de la machine.

    L'ancien nettoyage n'ecrivait que `status` : `execution_state` restait a
    `sds_phase3_running`, si bien que l'ecran de suivi et la machine a etats se
    contredisaient (CAL-02/CAL-04).
    """
    from app.models.execution import ExecutionStatus
    from app.services.execution_state import ExecutionStateMachine

    motif = motif or (
        f"[Worker restart] Job ARQ {job_id} absent de Redis (statut={statut}) — "
        f"execution abandonnee, reprenez-la avec /resume."
    )
    try:
        ExecutionStateMachine(db, execution.id).transition_to(
            "failed", metadata={"raison": "job_arq_absent", "job_id": job_id}
        )
    except Exception as e:
        logger.warning(
            f"[Startup] Transition vers 'failed' refusee pour l'execution "
            f"{execution.id} ({e}) — statut et etat poses directement"
        )
        execution.status = ExecutionStatus.FAILED
        execution.execution_state = "failed"
    # Mission F5 — CAL-02 : entree du journal JSON, avec le code servi au client.
    from app.services.journal_execution import MESSAGES_CLIENT, ajouter_entree
    ajouter_entree(execution, MESSAGES_CLIENT["worker_disparu"], code="worker_disparu",
                   detail=motif)
    db.commit()
    logger.warning(f"[Startup] Execution {execution.id} → FAILED : {motif}")
    _rendre_reservations(db, execution.id)


def _rendre_reservations(db, execution_id: int) -> None:
    """Mission F5 — CAL-02 : une exécution orpheline n'a plus de processus pour régler ou
    libérer ses réservations de crédits (worker tué pendant un appel). Elles sont rendues ici ;
    un échec est journalisé et la réservation reste visible (`list_pending_reservations`)."""
    from app.models.credit import TRANSACTION_TYPE_RESERVATION, CreditTransaction
    from app.services.credit_service import CreditService

    ids = [t.id for t in db.query(CreditTransaction.id).filter(
        CreditTransaction.execution_id == execution_id,
        CreditTransaction.transaction_type == TRANSACTION_TYPE_RESERVATION)]
    for rid in ids:
        try:
            CreditService(db).release(rid, reason=f"execution {execution_id} orpheline (worker disparu)")
        except Exception as e:
            logger.error(f"[Credits] Reservation {rid} de l'execution {execution_id} "
                         f"NON rendue : {e}")


async def _reconcilier_executions_actives(ctx: dict, redis) -> dict:
    """Ne nettoie que les executions dont le job ARQ est reellement absent.

    PROD-04 = CAL-11 (rapport Astra L422 ; mesure de calibration du 15/09
    18:0x). Avant : le demarrage marquait FAILED **toutes** les executions
    RUNNING, sans propriete ni preuve d'abandon — le redemarrage des trois
    workers de calibration a tue l'execution 179, qui tournait dans le worker
    principal. Avec plusieurs workers ou un redeploiement pendant un run,
    l'incoherence etait garantie.

    Desormais chaque execution RUNNING est jugee sur son job :

    - job en cours, en file ou termine   -> on ne touche a rien ;
    - job absent de Redis                -> FAILED, avec le motif dans `logs` ;
    - pas d'`arq_job_id` (execution d'avant la colonne, ou enfilage manuel)
      -> aucune decision possible, WARNING nomme l'execution ;
    - enfilee sur une AUTRE file que celle de ce worker -> pas notre travail.

    Rend un compte par categorie, pour le journal et pour les tests.
    """
    from app.database import SessionLocal
    from app.models.execution import Execution, ExecutionStatus

    comptes = {"vivantes": 0, "echouees": 0, "sans_job": 0, "autre_file": 0}
    db = SessionLocal()
    try:
        actives = db.query(Execution).filter(
            Execution.status == ExecutionStatus.RUNNING
        ).all()
        for execution in actives:
            job_id = execution.arq_job_id
            if not job_id:
                comptes["sans_job"] += 1
                logger.warning(
                    f"[Startup] Execution {execution.id} est RUNNING sans "
                    f"arq_job_id : impossible de dire si son job vit. Laissee "
                    f"en l'etat — le statut seul n'est pas une preuve "
                    f"d'abandon (PROD-04)."
                )
                continue

            file_execution = execution.arq_queue_name or ARQ_QUEUE_NAME
            if file_execution != ARQ_QUEUE_NAME:
                comptes["autre_file"] += 1
                logger.info(
                    f"[Startup] Execution {execution.id} enfilee sur "
                    f"{file_execution!r}, ce worker sert {ARQ_QUEUE_NAME!r} — "
                    f"pas de decision."
                )
                continue

            # Mission F5 — CAL-11 : le battement du job prime sur le statut ARQ.
            # Vivant : le processus du job tourne, quelle que soit la file ou la
            # cle ARQ visible d'ici. Expire : le job battait et a cesse sans
            # finir (worker tue) — la cle `arq:in-progress:` peut lui survivre
            # six heures. Inconnu : job d'avant le battement, statut ARQ seul.
            etat = await battement.etat_battement(redis, job_id)
            if etat == battement.VIVANT:
                comptes["vivantes"] += 1
                logger.info(
                    f"[Startup] Execution {execution.id} laissee intacte : "
                    f"job {job_id} bat"
                )
                continue
            if etat == battement.EXPIRE:
                comptes["echouees"] += 1
                _marquer_echouee(db, execution, job_id, "battement expire",
                                 motif=_motif_battement(job_id))
                await battement.oublier(redis, job_id)
                continue

            absent, statut = await _job_absent_de_redis(redis, job_id, file_execution)
            if absent:
                comptes["echouees"] += 1
                _marquer_echouee(db, execution, job_id, statut)
            else:
                comptes["vivantes"] += 1
                logger.info(
                    f"[Startup] Execution {execution.id} laissee intacte : "
                    f"job {job_id} statut={statut}"
                )
    finally:
        db.close()
    return comptes


def _motif_battement(job_id: str) -> str:
    return (
        f"[Battement] Le job {job_id} a cesse de battre sans se terminer (worker "
        f"arrete brutalement) — execution close en echec, aucune relance "
        f"automatique ; reprenez-la avec /resume."
    )


async def reconcilier_battements_task(ctx: dict) -> dict:
    """Verification periodique (cron) : clot les executions dont le job a cesse de battre.

    Mission F5 — CAL-11. Le demarrage ne suffit pas : un redemarrage rapide
    (2 a 5 s avec systemd) arrive avant que le battement du job tue n'expire
    (90 s), et l'execution restait ensuite RUNNING sans fin.

    Ne juge QUE sur le battement : une execution dont le job ne bat pas
    (code d'avant, ou enfilage en cours — l'identifiant est ecrit avant
    `enqueue_job`) n'est jamais touchee ici. Ne relance rien.
    """
    from app.database import SessionLocal
    from app.models.execution import Execution, ExecutionStatus

    redis = ctx.get("redis") or ctx.get("pool")
    comptes = {"echouees": 0, "examinees": 0}
    if not redis:
        logger.warning("[Battement] Aucune connexion Redis : verification impossible")
        return comptes
    db = SessionLocal()
    try:
        actives = db.query(Execution).filter(
            Execution.status == ExecutionStatus.RUNNING,
            Execution.arq_job_id.isnot(None),
        ).all()
        for execution in actives:
            comptes["examinees"] += 1
            job_id = execution.arq_job_id
            if await battement.etat_battement(redis, job_id) != battement.EXPIRE:
                continue
            comptes["echouees"] += 1
            _marquer_echouee(db, execution, job_id, "battement expire",
                             motif=_motif_battement(job_id))
            await battement.oublier(redis, job_id)
    finally:
        db.close()
    if comptes["echouees"]:
        logger.warning(f"[Battement] {comptes['echouees']} execution(s) orpheline(s) close(s)")
    return comptes


async def remise_mensuelle_soldes_task(ctx: dict) -> dict:
    """Remise mensuelle des soldes de crédits (mission barème du 14/12/2026, point 6).

    Avant : seule la facture Stripe de renouvellement remettait un solde ; un compte sans
    abonnement Stripe payant n'était jamais remis (admin : dernière remise le 26/04/2026).
    Planifiée chaque jour : un jour manqué (worker arrêté le 1er) est rattrapé le lendemain ;
    `remettre_soldes_echus` ne remet qu'une fois par mois.
    """
    from app.database import SessionLocal
    from app.services.credit_service import CreditService

    db = SessionLocal()
    try:
        remis = CreditService(db).remettre_soldes_echus()
    except Exception as exc:  # noqa: BLE001 — comme les purges : le worker ne tombe pas, l'échec est crié
        logger.error("[Remise mensuelle] échec : %s", exc, exc_info=True)
        return {"remis": [], "erreur": str(exc)}
    finally:
        db.close()
    return {"remis": remis}


def prechargement_rag_actif() -> bool:
    """DH_RAG_PRECHARGEMENT : ``on`` (defaut, variable absente) ou ``off``. Autre valeur : refus."""
    valeur = os.environ.get("DH_RAG_PRECHARGEMENT")
    if valeur is None or valeur == "on":
        return True
    if valeur == "off":
        return False
    raise ValueError(f"DH_RAG_PRECHARGEMENT={valeur!r} : valeur inconnue, refusee (attendu : on, off).")


async def startup(ctx: dict):
    """Reconcilie les executions actives avec les jobs reellement presents.

    VAGUE 1 / FILE C — PROD-04 = CAL-11. Deux comportements ont ete retires :

    1. **La purge de file.** Le demarrage appelait `job.abort()` sur tous les
       jobs en attente (« BUG-008 : flush stale jobs »), sans critere de
       vetuste : un job enfile trois secondes plus tot par un client etait
       annule au premier redemarrage. Un job en file est du travail en
       attente, pas un fantome.
    2. **Le nettoyage global des RUNNING.** Voir
       `_reconcilier_executions_actives`.
    """
    # Mission parallelisme SDS (09/12/2026) : un plafond de concurrence invalide
    # (DH_CONCURRENCE_UC / _WBS / _SECTIONS) arrete le worker au demarrage (regle 6).
    from app.services import parallele
    logger.info(f"[Startup] Plafonds de concurrence du SDS : {parallele.verifier_plafonds()}")
    # Mission coffre (04/12/2026) : meme verification que le backend ; une
    # valeur refusee arrete le worker. Index construit hors de la boucle.
    from app.services import coffre_service
    if coffre_service.verifier_source_connaissance()["mode"] != "rag":
        ctx["coffre_prechauffage"] = asyncio.create_task(asyncio.to_thread(coffre_service.prechauffer))
    # Atelier 28/11 : nomic et le reranker sont charges une fois, en tache de fond,
    # plutot que par la premiere execution qui interroge le RAG (voir rag_service).
    # Fusion 06/12 : reglable (DH_RAG_PRECHARGEMENT, actif par defaut) ; .env.test le coupe,
    # le chargement telechargeant le modele (reseau refuse pendant les tests).
    if prechargement_rag_actif():
        try:
            from app.services import rag_service
            ctx["prechargement_rag"] = asyncio.create_task(asyncio.to_thread(rag_service.precharger_modeles_rag))
        except Exception as e:
            logger.warning(f"[Startup] Prechargement RAG impossible (non fatal) : {e}")
    else:
        logger.info("[Startup] Prechargement RAG coupe (DH_RAG_PRECHARGEMENT=off)")

    redis: ArqRedis = ctx.get("redis") or ctx.get("pool")
    if not redis:
        logger.warning(
            "[Startup] Aucune connexion Redis dans le contexte : aucune "
            "reconciliation des executions actives (aucune decision sans preuve)."
        )
        logger.info("[Startup] ARQ worker ready")
        return

    try:
        comptes = await _reconcilier_executions_actives(ctx, redis)
        logger.info(
            f"[Startup] Reconciliation : {comptes['echouees']} execution(s) "
            f"abandonnee(s) marquee(s) FAILED, {comptes['vivantes']} laissee(s) "
            f"intacte(s), {comptes['sans_job']} sans arq_job_id, "
            f"{comptes['autre_file']} sur une autre file."
        )
    except Exception as e:
        logger.warning(f"[Startup] Reconciliation impossible (non fatale) : {e}")

    logger.info("[Startup] ARQ worker ready")


def fonctions_worker() -> list:
    """Les tâches du pipeline, chacune avec son délai et un seul essai.

    Mission F5 — CAL-01 : le délai est celui du type de tâche (`delai_tache`), et non plus un
    chiffre unique pour le SDS, la reprise d'architecture et le BUILD.

    CAL-11 (revue du comité du 20/11 : « ne jamais relancer et refacturer un SDS
    automatiquement ») : ARQ relance par défaut, jusqu'à 5 fois, un job annulé par l'arrêt du
    worker (« cancelled, will be run again »). Le job repartait donc tout seul au redémarrage, et
    il refacturait les appels quand il portait un `resume_from`. `max_tries=1` : un job
    interrompu reste interrompu, l'exécution est close en échec avec son motif, et c'est le client
    qui décide de la reprendre (`/resume`).
    """
    return [
        func(execute_sds_task, timeout=delai_tache("sds"), max_tries=1),
        func(resume_architecture_task, timeout=delai_tache("architecture"), max_tries=1),
        func(execute_build_task, timeout=delai_tache("build"), max_tries=1),
    ]


async def shutdown(ctx: dict):
    """Clean shutdown."""
    logger.info("[Shutdown] ARQ worker stopping")


class WorkerSettings:
    """ARQ worker settings."""
    redis_settings = REDIS_SETTINGS
    functions = fonctions_worker()
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 10  # Max concurrent executions (P3 done : SFDX no longer blocks event loop)
    # CAL-01 — le delai suivait un chiffre en dur, identique pour un Sonnet
    # cloud et un 30B local a 12,4 tok/s : le job de l'execution 172 a ete
    # coupe a 10:24:31 en plein appel de Marcus. Il suit desormais le profil
    # de routage (`DH_DEPLOYMENT_PROFILE`), surchargeable par
    # `DH_JOB_TIMEOUT_SECONDS`. Mission F5 : ce n'est plus que le delai par
    # defaut ; chaque tache du pipeline et chaque cron porte le sien.
    job_timeout = job_timeout_seconds()
    # CAL-07 — sans ce drapeau, `Job.abort()` n'a aucun effet : le seul moyen
    # d'arreter une execution etait de redemarrer le worker, ce qui tuait
    # toutes les autres (PROD-04). L'annulation cooperative
    # (`executions.cancel_requested_at`, lue entre deux phases) le complete :
    # l'abandon ARQ arrete le job, la lecture cooperative ferme proprement
    # l'execution et conserve le travail deja produit.
    allow_abort_jobs = True
    health_check_interval = 30
    # Vague 2 / file B — OPS-02 : les purges sont annoncees en UTC (03:17,
    # 03:23) ; sans ce reglage ARQ evalue le cron dans le fuseau du systeme.
    timezone = _dt_timezone.utc
    queue_name = ARQ_QUEUE_NAME  # une seule source : arq_config (vague 0 / AS-02)
    # B5 (D3, 03/09/2026) : purge des conversations Sophie au-dela de 12 mois,
    # chaque nuit a 03:17 UTC. Voir app/workers/retention.py.
    cron_jobs = [
        cron(purge_chat_logs_task, hour=3, minute=17, run_at_startup=False,
             timeout=delai_tache("maintenance")),
        # GL-16 (diff de la file D) : meme heure creuse, quelques minutes plus
        # tard pour ne pas tenir deux transactions de suppression en parallele.
        cron(purge_conversations_projet_task, hour=3, minute=23, run_at_startup=False,
             timeout=delai_tache("maintenance")),
        # Mission F5 — CAL-11 : executions dont le job a cesse de battre, chaque minute.
        cron(reconcilier_battements_task, second=7, run_at_startup=False,
             timeout=delai_tache("maintenance")),
        # Mission barème (14/12/2026), point 6 : remise mensuelle des soldes hors Stripe. Chaque
        # jour à 00:11 UTC ; ne remet qu'une fois par mois (dernière remise avant le 1er).
        cron(remise_mensuelle_soldes_task, hour=0, minute=11, run_at_startup=False,
             timeout=delai_tache("maintenance")),
    ]
