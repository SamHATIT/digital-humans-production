"""
Billing routes — Phase 3.

Existing (3.1, credits):
- GET  /api/billing/balance  : current credit picture for the authenticated user.
- GET  /api/billing/usage    : aggregated consumption (total + breakdown + timeline).

New (3.3, Stripe — 29 avril 2026):
- POST /api/billing/checkout : returns a hosted Stripe Checkout URL for upgrade.
- POST /api/billing/portal   : returns a hosted Customer Portal URL for self-service.
- POST /api/billing/cancel   : cancels the active subscription at period end.
- POST /api/billing/webhook  : Stripe webhook receiver (no auth, signature-verified).

Packs de recharge (14/12/2026) :
- GET  /api/billing/packs                  : catalogue (prix HT) et droit d'achat du compte.
- POST /api/billing/packs/{pack}/checkout  : session Stripe en paiement ponctuel (Pro, Team).

The webhook is the only legitimate way to mutate user.subscription_tier for
paying tiers — Stripe is the source of truth for subscription state.
"""
import logging
import os

from fastapi import APIRouter, Depends, Query, Request, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.services.credit_service import CreditService
from app.utils.dependencies import get_current_user
from app.services import stripe_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/billing", tags=["billing"])


# ---------------------------------------------------------------------------
# Existing 3.1 endpoints — credits
# ---------------------------------------------------------------------------

@router.get("/balance")
async def get_balance(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the current credit balance for the authenticated user."""
    return CreditService(db).get_balance(current_user.id)


@router.get("/usage")
async def get_usage(
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Aggregated credit usage over the last ``days`` days."""
    return CreditService(db).get_usage(current_user.id, days=days)


# ---------------------------------------------------------------------------
# Stripe — Checkout / Portal / Cancel
# ---------------------------------------------------------------------------

class CheckoutRequest(BaseModel):
    tier: str  # "pro" or "team"
    # Optional overrides — frontend can set custom return paths
    success_url: str | None = None
    cancel_url:  str | None = None


def _default_success_url() -> str:
    base = os.environ.get("FRONTEND_BASE_URL", "https://app.digital-humans.fr")
    return f"{base}/billing/success?session_id={{CHECKOUT_SESSION_ID}}"


def _default_cancel_url() -> str:
    base = os.environ.get("FRONTEND_BASE_URL", "https://app.digital-humans.fr")
    return f"{base}/billing/cancel"


def _default_portal_return_url() -> str:
    base = os.environ.get("FRONTEND_BASE_URL", "https://app.digital-humans.fr")
    return f"{base}/account"


@router.post("/checkout")
async def create_checkout(
    payload: CheckoutRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a Stripe Checkout Session and return the redirect URL.

    Frontend should redirect window.location to the returned ``url``.
    """
    if not stripe_service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Billing is not configured on this server",
        )
    from app.utils.build_ouvert import build_ouvert
    if payload.tier == "team" and not build_ouvert():
        # Le palier Team se vend pour le BUILD : pas d'encaissement tant qu'il est fermé.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Le palier Team n'est pas encore ouvert à la souscription.")
    try:
        result = stripe_service.create_checkout_session(
            user=current_user,
            tier=payload.tier,
            db=db,
            success_url=payload.success_url or _default_success_url(),
            cancel_url=payload.cancel_url or _default_cancel_url(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return result


@router.post("/portal")
async def create_portal(
    current_user: User = Depends(get_current_user),
):
    """Create a Customer Portal session and return its URL."""
    if not stripe_service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Billing is not configured on this server",
        )
    try:
        url = stripe_service.create_portal_session(
            user=current_user,
            return_url=_default_portal_return_url(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"url": url}


@router.post("/cancel")
async def cancel_subscription(
    current_user: User = Depends(get_current_user),
):
    """Cancel the active subscription at the end of the current period.

    The user keeps access until current_period_end. The webhook
    customer.subscription.deleted will downgrade them to free at that point.
    """
    if not stripe_service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Billing is not configured on this server",
        )
    if not current_user.stripe_customer_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active subscription to cancel",
        )
    # BILL-04 : `limit=1` ne traitait que le PREMIER abonnement actif. Chaque
    # Checkout pouvant en créer un de plus, un client ayant deux abonnements
    # actifs en annulait un et continuait d'être débité pour l'autre. On les
    # annule tous, et on rend la liste de ce qui a été annulé.
    import stripe
    subs = stripe.Subscription.list(
        customer=current_user.stripe_customer_id, status="active", limit=100
    )
    if not subs.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active subscription found",
        )
    annules = [
        stripe.Subscription.modify(abonnement.id, cancel_at_period_end=True)
        for abonnement in subs.data
    ]
    premier = annules[0]
    return {
        # Champs historiques conservés pour le frontend existant.
        "subscription_id": premier.id,
        "cancel_at_period_end": premier.cancel_at_period_end,
        "current_period_end": premier.current_period_end,
        # Vue complète : tout ce qui a été annulé.
        "canceled": [
            {"subscription_id": sub.id,
             "cancel_at_period_end": sub.cancel_at_period_end,
             "current_period_end": sub.current_period_end}
            for sub in annules
        ],
        "count": len(annules),
    }


# ---------------------------------------------------------------------------
# Packs de recharge de crédits (décisions de Sam du 14/12/2026)
# ---------------------------------------------------------------------------

class PackCheckoutRequest(BaseModel):
    success_url: str | None = None
    cancel_url:  str | None = None


@router.get("/packs")
async def list_packs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Catalogue des packs (prix HT), et si ce compte peut en acheter. Un pack sans prix Stripe
    configuré est rendu avec ``disponible: false`` et la raison — pas masqué."""
    from app.services import packs_credits_service as packs
    return packs.lister(db, current_user)


@router.post("/packs/{pack}/checkout")
async def create_pack_checkout(
    pack: str,
    payload: PackCheckoutRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Session Stripe Checkout (paiement ponctuel) pour un pack. 404 pack inconnu, 503 prix non
    configuré ou facturation non configurée, 403 Free ou sans abonnement actif."""
    from app.services import packs_credits_service as packs
    payload = payload or PackCheckoutRequest()
    base = os.environ.get("FRONTEND_BASE_URL", "https://app.digital-humans.fr")
    try:
        return packs.creer_session_achat(
            db, current_user, pack,
            success_url=payload.success_url
            or f"{base}/billing/success?session_id={{CHECKOUT_SESSION_ID}}&pack={pack}",
            cancel_url=payload.cancel_url or _default_cancel_url(),
        )
    except packs.PackInconnu as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except packs.PackIndisponible as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except packs.AchatRefuse as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail={"code": exc.code, "message": str(exc)})
    except stripe_service.StripeNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))


# ---------------------------------------------------------------------------
# Stripe — Webhook receiver
# ---------------------------------------------------------------------------

@router.post("/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    """Receive and dispatch Stripe webhook events.

    No auth — signature verification via STRIPE_WEBHOOK_SECRET is the
    sole gate. If the secret is not configured, returns 503.
    """
    if not stripe_service.STRIPE_WEBHOOK_SECRET:
        # Hard failure : we don't want unsigned events polluting our DB.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook secret not configured",
        )

    payload = await request.body()
    signature = request.headers.get("stripe-signature", "")
    try:
        event = stripe_service.verify_webhook(payload, signature)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Webhook signature verification failed: %s", exc)
        raise HTTPException(status_code=400, detail="Invalid signature")

    try:
        result = stripe_service.handle_webhook_event(event, db)
    except Exception:  # noqa: BLE001
        logger.exception("Webhook handler crashed for event %s", event.get("type"))
        # Return 500 so Stripe retries. If the bug is deterministic, you'll
        # see it surface in the Stripe dashboard event log.
        raise HTTPException(status_code=500, detail="Handler failed")

    logger.info("Webhook processed: %s", result)
    return {"received": True, **result}
