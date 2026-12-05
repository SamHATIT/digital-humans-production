"""
Main FastAPI application entry point.
"""
# Load environment variables from .env file FIRST.
#
# Vague 0 / AS-02 (OPS-05) : DH_ENV_FILE designe le fichier a charger. La suite
# de tests le pose sur backend/.env.test avant cet import, pour que backend/.env
# (base et cles reelles) ne soit jamais lu par un test. Sans DH_ENV_FILE, le
# comportement est inchange : .env cherche depuis ce fichier.
import os
from dotenv import load_dotenv
load_dotenv(os.environ.get("DH_ENV_FILE") or None)

# P5: Initialize structured JSON logging before any app imports
from app.logging_config import setup_logging
setup_logging()

from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.api.routes import auth, pm_orchestrator, projects, analytics, artifacts, agent_tester, business_requirements, project_chat, sds_versions, change_requests, quality_dashboard, wizard, subscription, documents, hitl_routes, billing, config as config_routes, deliverables, concierge_routes, account
from app.api import audit  # CORE-001: Audit logging API
from app.middleware import AuditMiddleware, BuildEnabledMiddleware, ExecutionContextMiddleware  # CORE-001 + C-4 + D-2
from app.database import Base, engine, SessionLocal
from app.schema_bootstrap import encryption_posture, should_auto_create_schema
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from app.rate_limiter import limiter, rate_limit_exceeded_handler
from app.services.notification_service import get_notification_service, shutdown_notification_service
import asyncio
import logging

logger = logging.getLogger(__name__)

# Schema management.
#
# cla:OPS-02 / kim:PROD-05 — `Base.metadata.create_all()` used to run at import
# time. Two consequences, both real:
#   1. it creates tables from the models without stamping `alembic_version`, so
#      the first `alembic upgrade head` in production either fails or silently
#      skips columns → schema drift;
#   2. it made the process unable to even start when PostgreSQL was down, so a
#      database outage turned into "the API will not boot" instead of "the API
#      reports unhealthy".
#
# VAGUE 2 / LOT 4 — la garde etait `if settings.DEBUG:`, et LOT-G annoncait
# « boot sans create_all ». Or DEBUG vaut True par defaut (config.py) et **la
# production tourne en DEBUG=True** : create_all y tournait a chaque
# demarrage. Les requetes `pg_catalog.pg_type` vues au boot du 23/08 etaient
# la verification d'existence des enums que fait create_all(checkfirst=True) —
# pas autre chose. Le critere etait declare et non tenu.
#
# La decision ne depend plus de DEBUG : elle se demande par AUTO_CREATE_SCHEMA,
# et elle est journalisee dans les deux sens. Voir app/schema_bootstrap.py.
_create_schema, _schema_reason = should_auto_create_schema(
    debug=settings.DEBUG, auto_create=settings.AUTO_CREATE_SCHEMA
)
if _create_schema:
    logger.warning("Schema auto-creation ENABLED — %s", _schema_reason)
    Base.metadata.create_all(bind=engine)
else:
    logger.info("Schema auto-creation skipped — %s", _schema_reason)

# VAGUE 2 / LOT 4 — posture de chiffrement, annoncee a chaque demarrage.
#
# `config.validate_encryption_key` n'exige CREDENTIALS_ENCRYPTION_KEY qu'a
# DEBUG=False. En production DEBUG vaut True et la cle est absente : le
# garde-fou de LOT-E est inerte, et le chiffrement des credentials retombe sur
# une cle derivee de SECRET_KEY. Ce boot ne bascule rien — la bascule
# DEBUG=False est une decision d'exploitation (docs/audit-20260821/
# BASCULE_DEBUG_FALSE.md) — mais il refuse de se taire.
_encryption = encryption_posture(
    debug=settings.DEBUG,
    encryption_key=settings.CREDENTIALS_ENCRYPTION_KEY,
    secret_key=settings.SECRET_KEY,
)
if _encryption["ok"]:
    logger.info(_encryption["message"])
else:
    logger.critical(_encryption["message"])

# Initialize FastAPI application
# 23/08 — /docs, /redoc et /openapi.json etaient joignables depuis Internet,
# sans authentification, et decrivaient les 148 routes de l API. Constate apres
# la bascule DEBUG=False : contrairement a ce qui etait suppose, DEBUG ne les
# ferme pas — FastAPI les expose independamment. Hors de toute liste d audit.
# En production on les coupe ; en developpement (DEBUG=True) elles restent.
app = FastAPI(
    title=settings.PROJECT_NAME,
    debug=settings.DEBUG,
    version="2.0.0",
    description="Digital Humans API for Salesforce specification generation",
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
)

# SEC-002: Rate limiting
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

# Configure CORS
# Vague 2 / file B — SEC-17 : la liste etait en dur ici (HTTP seulement) et
# `settings.BACKEND_CORS_ORIGINS` n'etait lu par personne. Une seule source,
# validee au demarrage ("*" refuse hors DEBUG).
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.BACKEND_CORS_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# CORE-001: Audit logging middleware (logs all HTTP requests)
app.add_middleware(AuditMiddleware)

# D-2: ExecutionContextMiddleware — populate execution_id/request_id/agent_id
# contextvars so logging_config and downstream services attach consistent context
# to every log line and DB write. Registered after Audit so Audit records can
# include the request_id produced here.
app.add_middleware(ExecutionContextMiddleware)

# C-4: BuildEnabledMiddleware — blocks BUILD endpoints when profile=freemium.
# Registered last so it runs first (Starlette middleware stack is LIFO).
app.add_middleware(BuildEnabledMiddleware)

# Include routers - V1
app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(pm_orchestrator.router, prefix=f"{settings.API_V1_PREFIX}/pm-orchestrator")
app.include_router(projects.router, prefix=settings.API_V1_PREFIX)
app.include_router(analytics.router)

# Include routers - V2 Artifacts & Orchestrator
app.include_router(artifacts.router)

# Agent Tester (Salesforce integration testing)
# SEC-02 (audit du 06/09) : le testeur d agents etait monte pour tout compte
# authentifie, avec project_id=53 / user_id=2 par defaut dans AgentExecutor et
# un executeur singleton partage entre requetes. Un compte Free pouvait lancer
# une execution imputee au compte 2. Demonte cote serveur pour l ouverture ;
# reouverture ulterieure = autorisation operateur + projet possede + executeur
# par tache (SEC-02, effort 10-16 h).
# app.include_router(agent_tester.router, prefix=f"{settings.API_V1_PREFIX}")

# Business Requirements Validation
app.include_router(business_requirements.router)

# Post-SDS Workflow (Chat, Versions, Change Requests)
app.include_router(project_chat.router)
app.include_router(sds_versions.router)
app.include_router(change_requests.router)

# HITL: Contextual chat, CR lifecycle, versions/diff, metrics
app.include_router(hitl_routes.router)

# CORE-001: Audit logging API
app.include_router(audit.router, prefix=settings.API_V1_PREFIX)

# Deliverables routes (architecture review, BR validation, etc.)
app.include_router(deliverables.router, prefix=settings.API_V1_PREFIX)

# Public concierge chat (Sophie on marketing site, no auth, rate-limited)
app.include_router(concierge_routes.router, prefix=settings.API_V1_PREFIX)

# BLD-01, DPL-04/05/06: Deployment & Package routes
# 22/08 — routeur deployment DEMONTE (audit croise du 21/08, EXECUTION.md §5.1).
# /promote, /rollback, /validate, /snapshot/create et /snapshots prennent un
# chemin de fichier arbitraire (source_path, snapshot_path) sans lien avec une
# ressource en base : un client authentifie pouvait promouvoir ou restaurer le
# package d'un autre. Aucun appelant (frontend, orchestrateur, JordanDeployService)
# ne les utilisait. Le fichier app/api/routes/deployment.py est conserve intact.
# A remonter quand le pipeline BUILD aura un modele de snapshots en base.
# from app.api.routes import deployment
# app.include_router(deployment.router, prefix=settings.API_V1_PREFIX)

# BLD-07: Quality Dashboard routes
app.include_router(quality_dashboard.router, prefix=settings.API_V1_PREFIX)

# Phase 5: Project Configuration Wizard
app.include_router(wizard.router, prefix=settings.API_V1_PREFIX)

# Subscription routes (Section 9)
app.include_router(subscription.router, prefix=f"{settings.API_V1_PREFIX}/subscription", tags=["subscription"])

# Phase 3.1: Billing (credits balance + usage)
app.include_router(billing.router, prefix=settings.API_V1_PREFIX)

# Leads capture
from app.api.routes import leads
from app.api.routes import journal_webhook
from app.api.routes import studio_chat
app.include_router(leads.router, prefix=settings.API_V1_PREFIX)
app.include_router(journal_webhook.router, prefix=settings.API_V1_PREFIX)

# SEC-11 (audit du 06/09, vague 1 / file A) : le routeur blog etait monte
# ici SANS authentification. /api/blog/generate-batch lancait
# scripts/blog_generator.py (appels LLM, ecritures Ghost) pour n'importe quel
# identifiant de sujet, sans verifier son statut « approved ». Aucun appelant
# dans le depot (frontend, scripts, contrats d'API). Demonte cote serveur ;
# le module app/api/routes/blog.py reste importable (le bootstrap hermetique
# de la suite lit son DATABASE_URL). Reouverture eventuelle = outil interne
# authentifie operateur, sujet approuve selectionne en base, lot borne.
# from app.api.routes import blog
# app.include_router(blog.router, prefix=settings.API_V1_PREFIX)

# P3: Document upload routes (RAG project isolation)
app.include_router(documents.router, prefix=settings.API_V1_PREFIX)

# C-4: Config capabilities endpoint (frontend reads active profile + build_enabled)
app.include_router(config_routes.router, prefix=settings.API_V1_PREFIX)

# B4 (vague B) : droits RGPD du compte — export (art. 15/20) et effacement (art. 17)
app.include_router(account.router, prefix=settings.API_V1_PREFIX)

# BILL-06 (vague 1 / file D) : dialogue authentifie hors projet. Le palier Free
# vend Sophie + Olivia mais ne peut creer aucun projet (max_projects: 0) ; les
# deux autres portes de dialogue exigent un projet ou une execution. Le routeur
# porte deja son prefixe /api/studio.
app.include_router(studio_chat.router)

# Mission UI-S (05/12/2026) : studio en conversation — activité réelle d'une
# exécution, consommation Opus et consentement complémentaire dans le fil.
from app.api.routes import studio_fil
app.include_router(studio_fil.router)

# Environment routes (Section 6.2, 6.3, 6.4)

# Exception handler for validation errors
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    """SEC-15 (audit du 06/09, vague 1 / file A).

    Cette reponse renvoyait le **corps complet** de la requete et les erreurs
    Pydantic brutes, qui portent `input` : un mot de passe mal saisi partait
    dans la reponse ET dans le journal (`logger.error(f"...{exc}")`, ou `exc`
    rend les erreurs avec leur entree). On ne garde que `loc`, `type` et
    `msg` — de quoi corriger le formulaire, rien de plus. Le journal ne
    porte que le chemin, la methode et les emplacements fautifs, correles
    par le request_id que pose ExecutionContextMiddleware.
    """
    try:
        erreurs_brutes = exc.errors()
    except Exception:
        erreurs_brutes = []

    erreurs = []
    for erreur in erreurs_brutes:
        if not isinstance(erreur, dict):
            continue
        erreurs.append({
            "loc": list(erreur.get("loc", ())),
            "type": erreur.get("type", "value_error"),
            "msg": erreur.get("msg", "Invalid value"),
        })
    if not erreurs:
        erreurs = [{"loc": [], "type": "value_error", "msg": "Invalid request"}]

    logger.error(
        "Validation error: %s %s — champs: %s",
        request.method,
        request.url.path,
        [e["loc"] for e in erreurs],
    )

    return JSONResponse(status_code=422, content={"detail": erreurs})

@app.get("/")
async def root():
    """Root endpoint - API health check."""
    return {
        "message": "Digital Humans API",
        "version": "2.0.0",
        "status": "healthy",
        "features": ["V1 PM Orchestrator", "V2 Artifacts System", "V2 Orchestrator", "Audit Logging", "Deployment", "Quality Dashboard"]
    }

# PERF-001: Notification service lifecycle
@app.on_event("startup")
async def startup_event():
    """Initialize services on startup."""
    # Mission coffre (04/12/2026) : DH_SOURCE_CONNAISSANCE inconnue, ou coffre
    # absent/vide en mode coffre|mixte -> le demarrage s'arrete (jamais de
    # repli silencieux sur le RAG). Verification bon marche ; l'index est
    # construit ensuite dans un thread, hors du chemin du boot (lecon A6).
    from app.services import coffre_service
    source = coffre_service.verifier_source_connaissance()
    if source["mode"] != "rag":
        app.state.coffre_prechauffage = asyncio.create_task(asyncio.to_thread(coffre_service.prechauffer))

    try:
        await get_notification_service()
        logger.info("NotificationService initialized")
    except Exception as e:
        logger.warning(f"NotificationService failed to initialize (non-critical): {e}")

    # P11: probe RAG collections so operators notice empty/misconfigured ChromaDB at boot.
    #
    # VAGUE A / LOT A6 — `rag_health_check()` etait appele **en synchrone** ici.
    # Il ouvre le client ChromaDB puis fait un `coll.count()` par collection
    # (cinq collections, disque + SQLite) : bloquant par nature, alors que
    # `startup_event` est une coroutine. Deux consequences distinctes :
    #   1. la boucle d'evenements est immobilisee pendant tout le comptage ;
    #   2. uvicorn n'ouvre le port qu'a la fin du startup, donc le serveur ne
    #      repond a **rien** pendant ce temps — pas meme `/health`.
    #
    # Un simple `await asyncio.to_thread(rag_health_check)` corrigerait (1) mais
    # pas (2) : le startup attendrait toujours la fin du comptage. La sonde est
    # donc lancee en tache de fond, hors boucle : le boot rend la main tout de
    # suite et le comptage se journalise quand il aboutit.
    #
    # Ce n'est pas un repli silencieux : la ligne `[RAG HEALTH]` (OK / EMPTY /
    # FAILED) est toujours emise par `rag_health_check`, et une exception qui
    # s'en echapperait sort en `probe crashed` — jamais avalee. La tache est
    # referencee par `app.state` pour ne pas etre ramassee avant d'avoir fini :
    # asyncio ne garde qu'une reference faible sur les taches en cours.
    # VAGUE B / LOT B6 — `/health` recomptait les chunks a chaque appel du
    # watchdog (`_check_chroma` appelait `rag_health_check()` en direct) :
    # 50 ms a chaud, 11-16 s dans les pics, d'ou les fausses alertes `000`.
    # Le comptage de demarrage ci-dessous est desormais reutilise comme
    # premiere valeur du cache (D8, TTL 30 min) au lieu d'etre journalise
    # puis jete : voir `rag_service.set_rag_health_cache` /
    # `rag_service.get_cached_rag_health`, lue par `_check_chroma`.
    #
    # VAGUE 2 / FILE B (OPS-01, demarrage en ~2 min) — `asyncio.to_thread` ne
    # suffisait pas : `count()` de chromadb 1.3.4 garde le GIL, la boucle
    # restait immobilisee pendant tout le comptage (89 s et 119 s aux
    # demarrages de production des 23/10 et 21/10 ; reproduit dans le
    # worktree). Le comptage part dans un processus enfant
    # (`app.services.sonde_rag`) ; `/health` lit son etat (warming / ok /
    # echec / stale) et ne compte jamais lui-meme.
    try:
        from app.services import sonde_rag
        sonde_rag.sonde.lancer()
    except Exception as e:
        logger.error(f"[RAG HEALTH] probe crashed: {e}", exc_info=True)

    # A9 (03/09) — sonde des fournisseurs LLM locaux, meme regle qu A6 :
    # en tache de fond, jamais sur le chemin du boot. Un port mort ou un
    # model_id refuse par vLLM doit se lire dans le journal AU DEMARRAGE,
    # pas au premier client apres 600 s de timeout.
    async def _llm_local_probe() -> None:
        try:
            from app.services.llm_router_service import get_llm_router
            await asyncio.to_thread(get_llm_router().verifier_fournisseurs_locaux)
        except Exception as e:  # pragma: no cover
            logger.error("[LLM] sonde des fournisseurs locaux en echec : %s", e)
    try:
        app.state.llm_local_probe_task = asyncio.create_task(_llm_local_probe())
    except Exception as e:
        logger.error("[LLM] sonde des fournisseurs locaux non lancee : %s", e)

    # Vague 2 / file B — fournisseur local injoignable (Spark, 30/09) : la
    # sonde ci-dessus ne passe qu'au demarrage et ne fait que journaliser.
    # Celle-ci repasse toutes les DH_SONDE_FOURNISSEURS_S secondes (60 par
    # defaut ; 0 la coupe, et le dit) sur les fournisseurs LOCAUX que le
    # profil route, et alerte l'admin a la premiere panne et au retour
    # (app.services.alertes_fournisseurs). Premier passage apres un
    # intervalle : la sonde de demarrage couvre deja l'instant zero.
    async def _surveiller_fournisseurs_locaux(intervalle: float) -> None:
        from app.services import alertes_fournisseurs

        while True:
            await asyncio.sleep(intervalle)
            try:
                await asyncio.to_thread(alertes_fournisseurs.sonder_fournisseurs_locaux_servis)
            except Exception as e:
                logger.error("[LLM] surveillance des fournisseurs locaux en echec : %s", e)

    try:
        intervalle = float(os.environ.get("DH_SONDE_FOURNISSEURS_S") or 60)
        if intervalle > 0:
            app.state.surveillance_fournisseurs_task = asyncio.create_task(
                _surveiller_fournisseurs_locaux(intervalle)
            )
        else:
            logger.warning(
                "[LLM] surveillance periodique des fournisseurs locaux COUPEE "
                "(DH_SONDE_FOURNISSEURS_S=%s) : une panne du Spark ne sera pas alertee.",
                os.environ.get("DH_SONDE_FOURNISSEURS_S"),
            )
    except Exception as e:
        logger.error("[LLM] surveillance des fournisseurs locaux non lancee : %s", e)

@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup services on shutdown."""
    # VAGUE B / LOT B6 (ouvert d'A6) — la sonde RAG de demarrage est une
    # tache unique, pas une boucle : elle finit d'elle-meme dans la grande
    # majorite des cas. Si le shutdown survient avant sa fin (redemarrage
    # rapide), on l'annule proprement plutot que de la laisser pendante :
    # asyncio journalise sinon "Task was destroyed but it is pending".
    tache_rag = getattr(app.state, "rag_health_task", None)
    if tache_rag is not None and not tache_rag.done():
        tache_rag.cancel()
    tache_surveillance = getattr(app.state, "surveillance_fournisseurs_task", None)
    if tache_surveillance is not None and not tache_surveillance.done():
        tache_surveillance.cancel()
        try:
            await tache_surveillance
        except (asyncio.CancelledError, Exception):
            pass
    # Vague 2 / file B : la sonde RAG est un processus enfant ; on le tue.
    try:
        from app.services import sonde_rag
        sonde_rag.sonde.arreter()
    except Exception as e:
        logger.error("Arret de la sonde RAG en echec : %s", e)

    try:
        await shutdown_notification_service()
        logger.info("NotificationService shutdown complete")
    except Exception as e:
        logger.error(f"Error shutting down NotificationService: {e}")

    # Vague 2 / file B — OPS-02 : le pool ARQ est partage par le processus
    # (arq_config.get_redis_pool) ; il se ferme ici, une fois.
    try:
        from app.workers import arq_config
        await arq_config.close_redis_pool()
    except Exception as e:
        logger.error("Fermeture du pool Redis ARQ en echec : %s", e)

def _check_database() -> tuple[bool, str]:
    """Run a real SELECT 1 against PostgreSQL. Returns (ok, detail)."""
    from sqlalchemy import text

    db = None
    try:
        db = SessionLocal()
        db.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass


def _check_redis() -> tuple[bool, str]:
    """Ping Redis. Returns (ok, detail).

    VAGUE 2 / LOT 3 — Redis porte la file ARQ (`arq_config.REDIS_SETTINGS`).
    Sans lui, `enqueue_job` echoue et **aucune execution ne demarre** : SDS,
    BUILD, retry, reprise. Un `/health` qui ne le regarde pas rend 200 pendant
    que le produit est a l'arret.
    """
    import redis as redis_lib

    from app.workers.arq_config import REDIS_SETTINGS

    client = None
    try:
        client = redis_lib.Redis(
            host=REDIS_SETTINGS.host,
            port=REDIS_SETTINGS.port,
            db=REDIS_SETTINGS.database,
            password=REDIS_SETTINGS.password,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        if not client.ping():
            return False, "PING returned a falsy reply"
        return True, "ok"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def _check_chroma() -> tuple[bool, str]:
    """Count the RAG chunks. Returns (ok, detail).

    VAGUE 2 / LOT 3 — le RAG porte 70 K chunks. Un ChromaDB absent ou vide ne
    fait pas tomber le backend : **les agents tournent sans contexte Salesforce
    et rendent des livrables plausibles mais pauvres**. C'est exactement la
    panne qu'on ne voit pas sans sonde, d'ou le `chroma.count` demande par Kimi
    plutot qu'un simple « le client repond ».

    VAGUE B / LOT B6 — `rag_health_check()` fait un `coll.count()` par
    collection (cinq collections, disque + SQLite) : 50 ms a chaud, 11-16 s
    dans les pics. Appele ici a chaque `GET /health`, il faisait du watchdog
    un generateur de fausses alertes `000` des que la charge disque montait.
    `get_cached_rag_health` (D8) sert le dernier comptage, TTL 30 min,
    rafraichi en tache de fond — jamais de recomptage synchrone dans le
    chemin normal de `/health`.

    VAGUE 2 / FILE B — OPS-01 (Astra L906) : le cache vide declenchait un
    comptage synchrone par appel, une seule collection non vide rendait vert,
    et un rafraichissement bloque servait le dernier vert sans limite. L'etat
    vient desormais de `sonde_rag.sonde` (comptage hors processus, chaque
    collection requise verifiee, vetuste bornee, `warming` tant qu'aucune
    sonde n'a abouti).
    """
    try:
        from app.services import sonde_rag

        return sonde_rag.sonde.etat_pour_health()
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


@app.get("/health")
async def health_check(response: Response):
    """Health check endpoint.

    cla:OPS-01 / kim:OPS-01 — this used to return {"status": "healthy"}
    unconditionally, so a dead database still answered 200 to the load
    balancer while every real request failed with a 500. It now runs a
    SELECT 1 and answers 503 when the database is unreachable.

    VAGUE 2 / LOT 3 — la sonde ne couvrait que la base. Kimi demandait
    `SELECT 1` + `redis.ping` + `chroma.count` : les trois y sont desormais, et
    **une seule dependance morte suffit a rendre 503**. Une dependance
    silencieusement absente est precisement ce qui a coute des jours a cet
    audit ; un `/health` vert sur un Redis mort en est la version operationnelle.

    Les trois sondes sont synchrones et bloquantes par nature (socket, disque) :
    elles partent en fil d'execution, jamais sur la boucle d'evenements.

    The shallow probe is still available on `/` for callers that only need
    to know the process is up.
    """
    # Les sondes sont resolues a chaque appel, pas figees dans une constante de
    # module : c'est ce qui permet de les remplacer en test sans monter un
    # Redis et un ChromaDB reels.
    probes = (
        ("database", _check_database),
        ("redis", _check_redis),
        ("chroma", _check_chroma),
    )

    results = await asyncio.gather(
        *(asyncio.to_thread(probe) for _, probe in probes)
    )

    checks = {}
    down = []
    for (name, _), (ok, detail) in zip(probes, results):
        if ok:
            checks[name] = {"status": "up"}
        else:
            checks[name] = {"status": "down", "detail": detail}
            down.append(f"{name} ({detail})")

    if down:
        logger.error("Health check failed: %s", ", ".join(down))
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unhealthy", "checks": checks}

    return {"status": "healthy", "checks": checks}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG
    )

# kim:SEC-03 — the `GET /download/{filename}` endpoint was removed here.
# It resolved `settings.OUTPUT_DIR / filename` with no authentication and no
# path resolution, so `GET /download/..%2F..%2F..%2Fetc%2Fpasswd` read
# arbitrary server files. A repository-wide search found no caller (frontend
# or backend), so it is deleted rather than patched: authenticated deliverable
# downloads already exist under /api/deliverables and /api/pm-orchestrator.
