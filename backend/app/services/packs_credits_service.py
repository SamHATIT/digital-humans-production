"""Packs de recharge de crédits — décisions de Sam du 14/12/2026, 18 h 19.

1 500 crédits à 10 €, 5 000 à 30 €, 20 000 à 110 € (HT), pour Pro et Team seulement ; les crédits
inclus du mois se consomment d'abord, puis ceux des packs ; un pack vaut 12 mois à compter de l'achat.

- :func:`catalogue` — packs de ``config/packs_credits.yaml``, prix Stripe lus dans l'environnement.
- :func:`droit_d_achat` / :func:`creer_session_achat` — route ``POST /api/billing/packs/{pack}/checkout``.
- :func:`crediter_session` — webhook ``checkout.session.completed`` et ``…async_payment_succeeded``.
- :func:`retirer_sur_remboursement` / :func:`retirer_sur_litige` — ``charge.refunded``,
  ``charge.dispute.created`` : retrait des crédits non consommés du pack.
- :func:`retirer_sur_resiliation` — décision de Sam du 15/12/2026 (CGV, article 5) : quand la
  résiliation de l'abonnement prend effet, les crédits des packs non encore utilisés sont perdus,
  sans remboursement. Appelée par ``stripe_service.reconcilier_palier`` quand le palier dérivé des
  abonnements est Free (``customer.subscription.deleted``, abonnement ``canceled``, grâce d'impayé
  échue). Remplace le « gel » des packs d'un compte repassé en Free (14/12, décision prise seule).

La consommation (inclus d'abord, puis packs) vit dans ``CreditService`` (``_imputer``).
Aucun appel Stripe ici hors ``stripe.checkout.Session.create`` (et la création du client Stripe si
le compte n'en a pas, et la lecture du prix par la garde TVA, une fois par prix et par processus) :
les événements sont lus tels que le webhook les a vérifiés.
"""
from __future__ import annotations

import calendar
import logging
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

import yaml
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.credit import (
    TRANSACTION_TYPE_TOPUP,
    TRANSACTION_TYPE_TOPUP_RETRAIT,
    CreditTransaction,
)
from app.models.pack_credits import AchatCredits
from app.models.stripe_state import STATUTS_PAYANTS, StripeSubscription
from app.models.user import User

logger = logging.getLogger(__name__)

CONFIG_PATH = settings.BACKEND_ROOT / "config" / "packs_credits.yaml"
MOTIF_METADATA = "pack_credits"

_CLES_RACINE = {"devise", "validite_mois", "paliers", "packs"}
_CLES_PACK = {"credits", "prix_ht_centimes", "env_prix_stripe"}


class PackInconnu(KeyError):
    """Identifiant de pack absent du catalogue."""


class PackIndisponible(RuntimeError):
    """Pack du catalogue sans prix Stripe configuré : achat refusé, dit."""


class AchatRefuse(PermissionError):
    """Le compte ne peut pas acheter de pack (palier, abonnement)."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class Pack:
    pack: str
    credits: int
    prix_ht_centimes: int
    env_prix_stripe: str

    @property
    def prix_stripe(self) -> Optional[str]:
        """Lu à chaque appel : la variable peut être posée sans redémarrer les tests."""
        return (os.environ.get(self.env_prix_stripe) or "").strip() or None


def _charger(chemin=CONFIG_PATH) -> Tuple[str, int, Tuple[str, ...], Dict[str, Pack]]:
    brut = (yaml.safe_load(open(chemin, encoding="utf-8")) or {}).get("packs_credits")
    if not isinstance(brut, dict):
        raise ValueError(f"{chemin} : section `packs_credits` absente")
    inconnues = set(brut) - _CLES_RACINE
    if inconnues or set(brut) != _CLES_RACINE:
        raise ValueError(f"{chemin} : clés attendues {sorted(_CLES_RACINE)}, lues {sorted(brut)}")
    packs = {}
    for nom, p in (brut["packs"] or {}).items():
        if not isinstance(p, dict) or set(p) != _CLES_PACK:
            raise ValueError(f"{chemin} : pack {nom!r} — clés attendues {sorted(_CLES_PACK)}")
        if int(p["credits"]) <= 0 or int(p["prix_ht_centimes"]) <= 0:
            raise ValueError(f"{chemin} : pack {nom!r} — crédits et prix positifs")
        packs[str(nom)] = Pack(str(nom), int(p["credits"]), int(p["prix_ht_centimes"]),
                               str(p["env_prix_stripe"]))
    if not packs:
        raise ValueError(f"{chemin} : aucun pack")
    return str(brut["devise"]).lower(), int(brut["validite_mois"]), tuple(brut["paliers"]), packs


DEVISE, VALIDITE_MOIS, PALIERS_AUTORISES, _PACKS = _charger()


def catalogue() -> Dict[str, Pack]:
    return dict(_PACKS)


def pack(identifiant: str) -> Pack:
    try:
        return _PACKS[str(identifiant)]
    except KeyError:
        raise PackInconnu(f"pack inconnu : {identifiant!r} (catalogue : {sorted(_PACKS)})") from None


def ajouter_mois(d: datetime, mois: int) -> datetime:
    """Même jour, ``mois`` mois plus tard ; jour ramené au dernier du mois s'il n'existe pas
    (29/02 + 12 mois → 28/02)."""
    annee, m = divmod(d.month - 1 + mois, 12)
    annee += d.year
    m += 1
    # 29/12/2026 : tout jour avant le 28 rendait le 28 (la boucle d'essai ne partait qu'au-dessus de 27).
    return d.replace(year=annee, month=m, day=min(d.day, calendar.monthrange(annee, m)[1]))


# ---------------------------------------------------------------------------
# Achat
# ---------------------------------------------------------------------------


def droit_d_achat(db: Session, user: User, maintenant: Optional[datetime] = None) -> None:
    """Lève :class:`AchatRefuse` si le compte ne peut pas acheter : palier hors Pro/Team (le Free,
    l'Enterprise facturé hors Stripe), ou aucun abonnement Stripe actif (palier posé à la main,
    abonnement résilié ou impayé)."""
    maintenant = maintenant or datetime.now(timezone.utc)
    palier = (user.subscription_tier or "free").lower()
    if palier not in PALIERS_AUTORISES:
        raise AchatRefuse("palier", f"les packs de crédits sont réservés aux abonnements "
                                    f"{' et '.join(PALIERS_AUTORISES)} (compte : {palier})")
    actif = (db.query(StripeSubscription)
             .filter(StripeSubscription.user_id == user.id,
                     StripeSubscription.status.in_(STATUTS_PAYANTS)).first())
    if actif is None:
        raise AchatRefuse("sans_abonnement", "aucun abonnement actif : un pack de crédits s'ajoute à "
                                             "un abonnement Pro ou Team en cours")


def lister(db: Session, user: Optional[User]) -> Dict[str, Any]:
    """Catalogue affichable : chaque pack, son prix HT, et s'il est achetable (avec la raison)."""
    refus = None
    if user is not None:
        try:
            droit_d_achat(db, user)
        except AchatRefuse as exc:
            refus = {"code": exc.code, "raison": str(exc)}
    packs = []
    for p in _PACKS.values():
        disponible = p.prix_stripe is not None
        packs.append({
            "pack": p.pack, "credits": p.credits, "prix_ht_centimes": p.prix_ht_centimes,
            "devise": DEVISE, "disponible": disponible,
            "raison": None if disponible else f"prix Stripe non configuré ({p.env_prix_stripe})",
        })
    return {"packs": packs, "validite_mois": VALIDITE_MOIS, "paliers": list(PALIERS_AUTORISES),
            "achetable": refus is None, "refus": refus}


def creer_session_achat(db: Session, user: User, identifiant: str,
                        success_url: str, cancel_url: str) -> Dict[str, Any]:
    """Session Stripe Checkout ``mode="payment"`` pour un pack. Ordre des refus : pack inconnu,
    pack sans prix, compte non autorisé."""
    import stripe
    from app.services import stripe_service

    p = pack(identifiant)
    prix = p.prix_stripe
    if prix is None:
        raise PackIndisponible(f"le pack {p.pack} n'a pas de prix Stripe configuré "
                               f"({p.env_prix_stripe} absent de l'environnement) : achat impossible")
    droit_d_achat(db, user)
    stripe_service._ensure_configured()
    client = stripe_service.get_or_create_customer(user, db)
    metadata = {"motif": MOTIF_METADATA, "user_id": str(user.id), "pack": p.pack, "price_id": prix}
    stripe_service.controler_prix_pour_tva(prix)
    session = stripe.checkout.Session.create(
        customer=client,
        mode="payment",
        line_items=[{"price": prix, "quantity": 1}],
        client_reference_id=str(user.id),
        metadata=metadata,
        payment_intent_data={"metadata": metadata},
        # Facture Stripe du pack (CGV : facture). Pas de code promo : le montant vérifié au webhook
        # est le prix HT du catalogue.
        invoice_creation={"enabled": True},
        success_url=success_url,
        cancel_url=cancel_url,
        # TVA par Stripe Tax (15/12/2026) : prix HT du catalogue + TVA selon le pays du client.
        **stripe_service.parametres_tva(client),
    )
    logger.info("Session d'achat %s : compte %s, pack %s", session.id, user.id, p.pack)
    return {"id": session.id, "url": session.url}


# ---------------------------------------------------------------------------
# Webhook : crédit
# ---------------------------------------------------------------------------


def _verrou_solde(db: Session, user_id: int):
    from app.services.credit_service import CreditService
    svc = CreditService(db)
    svc._ensure_balance(user_id)
    return svc._lock_balance(user_id)


def crediter_session(session: Dict[str, Any], event_type: str, event_created: Optional[int],
                     db: Session) -> Dict[str, Any]:
    """Crédite le pack d'une session payée, une seule fois. Rend le résultat du webhook :
    ``ignored`` (pas un pack, paiement en attente), ``handled`` (crédité, ou déjà crédité), ou ni
    l'un ni l'autre (incohérence : mise en réconciliation, rien n'est crédité)."""
    meta = session.get("metadata") or {}
    if session.get("mode") != "payment" or meta.get("motif") != MOTIF_METADATA:
        return {"handled": False, "ignored": True, "type": event_type,
                "reason": "session Checkout hors pack de crédits"}
    if session.get("payment_status") != "paid":
        return {"handled": False, "ignored": True, "type": event_type,
                "reason": f"paiement non confirmé ({session.get('payment_status')}) : crédit à "
                          "checkout.session.async_payment_succeeded"}

    def _reconcilier(raison: str, user_id=None) -> Dict[str, Any]:
        logger.error("Pack non crédité (session %s) : %s", session.get("id"), raison)
        return {"handled": False, "type": event_type, "user_id": user_id, "reason": raison}

    try:
        p = pack(meta.get("pack"))
    except PackInconnu as exc:
        return _reconcilier(str(exc))
    try:
        user_id = int(meta.get("user_id"))
    except (TypeError, ValueError):
        return _reconcilier(f"user_id illisible : {meta.get('user_id')!r}")
    if str(session.get("client_reference_id")) != str(user_id):
        return _reconcilier(f"client_reference_id {session.get('client_reference_id')!r} ≠ user_id {user_id}")
    user = db.get(User, user_id)
    if user is None:
        return _reconcilier(f"compte {user_id} introuvable")
    if user.stripe_customer_id and session.get("customer") and session["customer"] != user.stripe_customer_id:
        return _reconcilier(f"client Stripe {session['customer']} ≠ celui du compte", user_id)
    if p.prix_stripe is None or meta.get("price_id") != p.prix_stripe:
        return _reconcilier(f"prix {meta.get('price_id')!r} ≠ prix configuré du pack {p.pack} "
                            f"({p.prix_stripe!r})", user_id)
    if (session.get("currency") or "").lower() != DEVISE:
        return _reconcilier(f"devise {session.get('currency')!r} ≠ {DEVISE}", user_id)
    if session.get("amount_subtotal") != p.prix_ht_centimes:
        return _reconcilier(f"montant HT {session.get('amount_subtotal')!r} ≠ {p.prix_ht_centimes} "
                            f"centimes (pack {p.pack})", user_id)
    # TVA (Stripe Tax, 15/12/2026). Avec un prix `exclusive`, ``amount_subtotal`` est le HT et
    # ``amount_total`` = HT + ``total_details.amount_tax`` (pas de remise : pas de code promo sur
    # les packs). Un total différent — prix `inclusive` (taxe prise dans le montant affiché),
    # remise imprévue — n'est pas crédité en silence.
    details = session.get("total_details") or {}
    taxe = int(details.get("amount_tax") or 0)
    total = session.get("amount_total")
    if total is not None and total != p.prix_ht_centimes + taxe:
        return _reconcilier(f"montant TTC {total!r} ≠ HT {p.prix_ht_centimes} + taxe {taxe} "
                            f"centimes (pack {p.pack}) : prix `inclusive` ou remise ?", user_id)

    from app.services.stripe_service import _horodatage
    achete = _horodatage(event_created) or datetime.now(timezone.utc)
    try:
        _verrou_solde(db, user_id)
        achat = AchatCredits(
            user_id=user_id, pack=p.pack, credits=p.credits, montant_ht_centimes=p.prix_ht_centimes,
            devise=DEVISE, stripe_session_id=session["id"],
            stripe_payment_intent_id=session.get("payment_intent"),
            achete_le=achete, expire_le=ajouter_mois(achete, VALIDITE_MOIS),
            credits_restants=p.credits)
        db.add(achat)
        db.flush()
        db.add(CreditTransaction(
            user_id=user_id, transaction_type=TRANSACTION_TYPE_TOPUP, credits_consumed=0,
            credits_credites=p.credits, achat_id=achat.id,
            note=f"pack {p.pack} : {p.credits} crédits, {p.prix_ht_centimes / 100:.2f} € HT, "
                 f"TVA {taxe / 100:.2f} €, TTC {(p.prix_ht_centimes + taxe) / 100:.2f} €, "
                 f"valable jusqu'au {achat.expire_le.date().isoformat()} (session {session['id']})"))
        db.commit()
    except IntegrityError:
        db.rollback()
        logger.info("Session %s déjà créditée (contrainte unique) : rien de plus", session.get("id"))
        return {"handled": True, "type": event_type, "user_id": user_id, "deja_credite": True,
                "reason": "session déjà créditée"}
    logger.info("Pack %s crédité au compte %s (achat %s, HT %s, TVA %s centimes, expire le %s)",
                p.pack, user_id, achat.id, p.prix_ht_centimes, taxe, achat.expire_le)
    return {"handled": True, "type": event_type, "user_id": user_id, "achat_id": achat.id,
            "credits": p.credits, "reason": f"pack {p.pack} crédité"}


# ---------------------------------------------------------------------------
# Webhook : remboursement et litige
# ---------------------------------------------------------------------------


def _retirer(db: Session, payment_intent: Optional[str], event_type: str, motif: str,
             cible_cumulee) -> Dict[str, Any]:
    """Retire, sous le verrou du solde, les crédits non consommés d'un achat, jusqu'à une cible
    cumulée de crédits retirés (``cible_cumulee(achat)``). Les crédits déjà consommés ne sont pas
    repris ; ceux d'une réservation en cours rejoignent les retirés quand elle est réglée ou libérée."""
    achat = (db.query(AchatCredits).filter(AchatCredits.stripe_payment_intent_id == payment_intent)
             .first()) if payment_intent else None
    if achat is None:
        return {"handled": False, "ignored": True, "type": event_type,
                "reason": f"paiement {payment_intent!r} sans achat de pack"}
    _verrou_solde(db, achat.user_id)
    achat = (db.query(AchatCredits).filter_by(id=achat.id).populate_existing().with_for_update().one())
    a_retirer = max(0, min(achat.credits_restants, cible_cumulee(achat) - achat.credits_retires))
    achat.retire_le = achat.retire_le or datetime.now(timezone.utc)
    achat.motif_retrait = motif
    achat.credits_restants -= a_retirer
    achat.credits_retires += a_retirer
    db.add(CreditTransaction(
        user_id=achat.user_id, transaction_type=TRANSACTION_TYPE_TOPUP_RETRAIT, credits_consumed=0,
        credits_credites=-a_retirer, achat_id=achat.id,
        note=f"{motif} : {a_retirer} crédits non consommés retirés du pack {achat.pack} (achat {achat.id})"))
    db.commit()
    logger.warning("Pack %s (achat %s, compte %s) : %s, %s crédits retirés",
                   achat.pack, achat.id, achat.user_id, motif, a_retirer)
    return {"handled": True, "type": event_type, "user_id": achat.user_id, "achat_id": achat.id,
            "credits_retires": a_retirer, "reason": motif}


def retirer_sur_remboursement(charge: Dict[str, Any], db: Session) -> Dict[str, Any]:
    """``charge.refunded`` : retrait proportionnel au montant remboursé (cumulé), plafonné au non
    consommé. Remboursement total → tout le restant."""
    montant = int(charge.get("amount") or 0)
    rembourse = int(charge.get("amount_refunded") or 0)

    def cible(achat):
        if montant <= 0 or rembourse >= montant:
            return achat.credits
        return math.ceil(achat.credits * rembourse / montant)

    return _retirer(db, charge.get("payment_intent"), "charge.refunded",
                    f"remboursement de {rembourse / 100:.2f} € sur {montant / 100:.2f} €", cible)


def retirer_sur_litige(litige: Dict[str, Any], db: Session) -> Dict[str, Any]:
    """``charge.dispute.created`` : tout le non consommé est retiré dès l'ouverture du litige."""
    return _retirer(db, litige.get("payment_intent"), "charge.dispute.created",
                    f"litige {litige.get('id')} ouvert", lambda achat: achat.credits)


MOTIF_RESILIATION = "resiliation"


def retirer_sur_resiliation(db: Session, user_id: int,
                            maintenant: Optional[datetime] = None) -> Dict[str, Any]:
    """Retire, sous le verrou du solde, les crédits restants de chaque pack valide du compte
    (``motif_retrait = 'resiliation'``, une ligne ``topup_retrait`` par pack). Sans remboursement.

    Idempotent : un second passage ne trouve plus de crédits restants et n'écrit rien. Un pack
    expiré (déjà perdu) ou vide n'est pas touché. La part d'une réservation en cours rejoint les
    retirés à son règlement ou à sa libération (``CreditService._desimputer`` : ``retire_le`` posé).
    """
    from app.services.credit_service import CreditService

    maintenant = maintenant or datetime.now(timezone.utc)
    _verrou_solde(db, user_id)
    achats = CreditService(db)._packs_valides(user_id, verrou=True, maintenant=maintenant)
    total = 0
    for achat in achats:
        a_retirer = achat.credits_restants
        achat.retire_le = maintenant
        achat.motif_retrait = MOTIF_RESILIATION
        achat.credits_restants = 0
        achat.credits_retires += a_retirer
        total += a_retirer
        db.add(CreditTransaction(
            user_id=user_id, transaction_type=TRANSACTION_TYPE_TOPUP_RETRAIT, credits_consumed=0,
            credits_credites=-a_retirer, achat_id=achat.id,
            note=(f"résiliation de l'abonnement : {a_retirer} crédits non utilisés du pack "
                  f"{achat.pack} (achat {achat.id}) perdus, sans remboursement")))
    db.commit()
    if achats:
        logger.warning("Compte %s : résiliation effective, %s crédits de %s pack(s) retirés",
                       user_id, total, len(achats))
    return {"user_id": user_id, "packs": [a.id for a in achats], "credits_retires": total}
