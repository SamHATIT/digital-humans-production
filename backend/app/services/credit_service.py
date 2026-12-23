"""
Credit Service — Phase 3.1+3.2 of MASTER_PLAN_V4.

Source de vérité pour la consommation de crédits LLM.

Public API
----------
- CreditService.reserve(user_id, model, max_tokens, ...)  — BILL-01 : retient
  l'estimation sous verrou de la ligne de solde, AVANT l'appel réseau.
- CreditService.settle(reservation_id, tokens_in, tokens_out, model) — règle la
  réservation au coût mesuré et rend le reliquat.
- CreditService.release(reservation_id, reason) — appel échoué : rend tout,
  garde une ligne à 0.
- CreditService.charge(user_id, model, tokens_in, tokens_out, ...) — débit
  direct en une seule étape, sous le même verrou.
- CreditService.get_balance(user_id)
- CreditService.reset_monthly(user_id)
- CreditService.preflight(user_id, model, max_tokens) — contrôle sans écriture.
- CreditService.verify_ledger(user_id) — invariant « solde = journal », packs compris.

Packs de recharge (14/12/2026, migration 035) : chaque débit (réservation, règlement, débit direct)
prend d'abord sur les crédits inclus du mois (``used_credits``), puis sur les packs valides du compte,
du pack qui expire le premier au plus tardif (``imputations_packs``). Un pack expiré ne sert plus.
La remise mensuelle ne touche pas aux packs. Un compte Free n'a pas de pack : l'achat est réservé à
Pro et Team, et les packs restants sont retirés quand la résiliation prend effet (décision de Sam du
15/12/2026, ``packs_credits_service.retirer_sur_resiliation``) — le « gel » du 14/12 est retiré.

Concurrence (BILL-01, audit Astra L633) : toute écriture sur ``used_credits``
se fait dans une transaction qui tient ``SELECT … FOR UPDATE`` sur la ligne
``credit_balances`` de l'utilisateur ; le plafond journalier (somme du journal)
est calculé sous ce même verrou. Sur SQLite le verrou n'est pas rendu : les
preuves de concurrence tournent sur PostgreSQL
(``tests/test_vague1_b_bill01_reservation_atomique.py``).

Le mapping User.subscription_tier (free/premium/enterprise) → credit tier
(free/pro/team) est centralisé dans :func:`resolve_credit_tier`.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
from typing import Optional

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.credit import (
    LEDGER_DEBIT_TYPES,
    TRANSACTION_TYPE_CHARGE,
    TRANSACTION_TYPE_REFUSED,
    TRANSACTION_TYPE_RELEASE,
    TRANSACTION_TYPE_RESERVATION,
    TRANSACTION_TYPE_RESET,
    CreditBalance,
    CreditTransaction,
    ModelPricing,
    TierConfig,
)
from app.models.pack_credits import AchatCredits, ImputationPack
from app.models.user import User

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class CreditError(Exception):
    """Base class for credit-system errors."""


class InsufficientCreditsError(CreditError):
    """User does not have enough credits for the requested operation."""

    def __init__(self, user_id: int, requested: int, available: int):
        self.user_id = user_id
        self.requested = requested
        self.available = available
        super().__init__(
            f"Insufficient credits for user {user_id}: requested={requested}, available={available}"
        )


class ModelNotAllowedError(CreditError):
    """The user's tier is not authorized to use this model."""

    def __init__(self, user_id: int, model: str, tier: str,
                 raison: Optional[str] = None):
        self.user_id = user_id
        self.model = model
        self.tier = tier
        self.raison = raison
        message = f"Model '{model}' not allowed for tier '{tier}' (user {user_id})"
        if raison:
            message = f"{message} : {raison}"
        super().__init__(message)


class UnknownModelError(CreditError):
    """No pricing row found for the requested model."""


class ReservationStateError(CreditError):
    """La réservation visée n'existe pas ou n'est plus en cours (déjà réglée
    ou libérée). Régler deux fois la même réservation est refusé."""


# ---------------------------------------------------------------------------
# Tier mapping
# ---------------------------------------------------------------------------

# Map User.subscription_tier values → credit tier names used by tier_config.
# Since 29 avril 2026 the canonical 4-tier model is free / pro / team / enterprise.
# Legacy 'premium' values from the old 3-tier model are mapped to 'team' because
# the old 99€ Premium tier included BUILD, which now lives in the Team tier (not
# in the new 49€ Pro tier). 'enterprise' is mapped to 'team' for the credit
# accounting (no dedicated enterprise row in tier_config — Enterprise contracts
# are billed annually, not metered through credit_balances).
_TIER_ALIAS = {
    "free": "free",
    "pro": "pro",
    "team": "team",
    "enterprise": "team",   # credit accounting only — see comment above
    # --- Legacy aliases (DEPRECATED, will be removed once migration 009 lands) ---
    "premium": "team",      # was 99€ with BUILD → equivalent to current Team tier
}


def resolve_credit_tier(user: User) -> str:
    """Map a User to its credit tier (free/pro/team). Defaults to ``free``."""
    raw = (user.subscription_tier or "free").lower()
    return _TIER_ALIAS.get(raw, "free")


# ---------------------------------------------------------------------------
# Model name normalisation
# ---------------------------------------------------------------------------

def _normalize_model_name(model: str) -> str:
    """Strip provider prefix and trim."""
    if not model:
        return ""
    if "/" in model:
        model = model.split("/", 1)[1]
    return model.strip()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class CacheTarifError(CreditError):
    """Jetons de cache à débiter sans tarif de cache pour ce modèle, ou écriture du cache dont la
    répartition 5 min / 1 h n'est pas donnée. Refusé plutôt que deviné (règle 6)."""


def _tarif(valeur) -> Decimal:
    # str() garde la précision quand SQLAlchemy rend un NUMERIC en float.
    return Decimal(str(valeur or 0))


def _credits_for_tokens(
    pricing: ModelPricing, tokens_in: int, tokens_out: int,
    cache_read: int = 0, cache_creation: int = 0,
    cache_creation_1h: Optional[int] = None,
) -> int:
    """
    Crédits entiers consommés pour un appel.

    Barème du 14/12/2026 (migration 032) : chaque sorte de jeton a son tarif dans
    ``model_pricing`` — entrée, sortie, lecture du cache, écriture du cache 5 min et 1 h. La
    réflexion est comptée dans la sortie (``usage.output_tokens`` d'Anthropic l'inclut, comme
    ``completion_tokens`` des serveurs locaux). ``cache_creation`` est le total écrit ;
    ``cache_creation_1h`` sa part à 1 h (le reste est à 5 min). Avant le 14/12 : multiplicateurs
    uniques du prix d'entrée (× 1,25 à l'écriture quelle que soit la durée, × 0,10 à la lecture,
    alors qu'Anthropic facture × 0,05 sur les modèles 5.5).

    Refus explicites (``CacheTarifError``) : jetons de cache sur un modèle sans tarif de cache,
    écriture du cache sans répartition 5 min / 1 h (``cache_creation_1h`` absent).

    Decimal pour éviter la dérive flottante, **arrondi au plafond supérieur
    par appel** (BILL-08), minimum 1 crédit dès que le coût brut est positif.
    Unité publiée : 1 crédit, par appel.
    """
    lus = int(cache_read or 0)
    ecrits = int(cache_creation or 0)
    raw = (Decimal(int(tokens_in or 0)) * _tarif(pricing.credits_per_1k_input)
           + Decimal(int(tokens_out or 0)) * _tarif(pricing.credits_per_1k_output))
    if lus or ecrits:
        nom = getattr(pricing, "model_name", "?")
        tarif_lu = getattr(pricing, "credits_per_1k_cache_read", None)
        tarif_5m = getattr(pricing, "credits_per_1k_cache_write_5m", None)
        tarif_1h = getattr(pricing, "credits_per_1k_cache_write_1h", None)
        if lus:
            if tarif_lu is None:
                raise CacheTarifError(
                    f"{lus} jetons lus en cache sur '{nom}', qui n'a pas de tarif de lecture du cache "
                    "dans model_pricing : débit refusé plutôt que deviné")
            raw += Decimal(lus) * _tarif(tarif_lu)
        if ecrits:
            if cache_creation_1h is None:
                raise CacheTarifError(
                    f"{ecrits} jetons écrits en cache sur '{nom}' sans répartition 5 min / 1 h : "
                    "les deux durées n'ont pas le même prix, débit refusé plutôt que deviné")
            ecrits_1h = int(cache_creation_1h)
            if not 0 <= ecrits_1h <= ecrits:
                raise CacheTarifError(
                    f"répartition du cache incohérente sur '{nom}' : {ecrits_1h} jetons à 1 h "
                    f"pour {ecrits} écrits")
            if tarif_5m is None or tarif_1h is None:
                raise CacheTarifError(
                    f"{ecrits} jetons écrits en cache sur '{nom}', qui n'a pas de tarif d'écriture du "
                    "cache dans model_pricing : débit refusé plutôt que deviné")
            raw += Decimal(ecrits - ecrits_1h) * _tarif(tarif_5m) + Decimal(ecrits_1h) * _tarif(tarif_1h)
    raw = raw / Decimal(1000)
    if raw <= 0:
        return 0
    rounded = int(raw.to_integral_value(rounding=ROUND_CEILING))
    return max(rounded, 1)


def _is_daily_cap_quota_tier(tier_cfg: Optional[TierConfig]) -> bool:
    """
    True when the tier's spendable quota is the daily cap itself, with no
    monthly allotment (Free today). For such tiers ``balance.available`` is
    structurally 0 and must be ignored — the daily cap is the quota.
    """
    return (
        tier_cfg is not None
        and tier_cfg.daily_credits_cap is not None
        and (tier_cfg.monthly_credits or 0) == 0
    )


def _start_of_day_utc(now: Optional[datetime] = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _next_month_start(reference: datetime) -> datetime:
    """First day of the calendar month following ``reference`` (UTC, midnight)."""
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    if reference.month == 12:
        return reference.replace(
            year=reference.year + 1,
            month=1,
            day=1,
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )
    return reference.replace(
        month=reference.month + 1,
        day=1,
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )


# ---------------------------------------------------------------------------
# CreditService
# ---------------------------------------------------------------------------


class CreditService:
    """Business logic for credit consumption, balance and reset."""

    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------
    # Public methods
    # ------------------------------------------------------------------

    def get_balance(self, user_id: int) -> dict:
        """
        Return the user's current credit picture. Lazy-creates the balance
        row (and its initial allotment) if missing.
        """
        balance = self._ensure_balance(user_id)
        user = self.db.get(User, user_id)
        tier_name = resolve_credit_tier(user) if user else "free"
        tier = self._get_tier_config(tier_name)

        daily_used = self._daily_used_credits(user_id)
        next_reset = _next_month_start(balance.last_reset_at)
        inclus_restants = max(0, (balance.included_credits or 0) - (balance.used_credits or 0))
        packs = self._packs_valides(user_id)
        packs_credits = sum(a.credits_restants for a in packs)

        # For daily-cap quota tiers (Free), the spendable balance is what's
        # left of today's cap, not the (always 0) included balance.
        if _is_daily_cap_quota_tier(tier):
            available = max(0, tier.daily_credits_cap - daily_used)
        else:
            available = inclus_restants + packs_credits

        return {
            "user_id": user_id,
            "tier": tier_name,
            "included_credits": balance.included_credits,
            "used_credits": balance.used_credits,
            "overage_credits": balance.overage_credits,
            "available": available,
            "daily_cap": tier.daily_credits_cap if tier else None,
            "daily_used": daily_used,
            "last_reset_at": balance.last_reset_at,
            "next_reset_at": next_reset,
            # Packs (14/12/2026) : inclus du mois et packs affichés séparément.
            "inclus_restants": inclus_restants,
            "packs_credits": packs_credits,
            "packs_expiration_proche": packs[0].expire_le if packs else None,
            "packs": [{"pack": a.pack, "credits_restants": a.credits_restants,
                       "achete_le": a.achete_le, "expire_le": a.expire_le} for a in packs],
        }

    def charge(
        self,
        user_id: int,
        model: str,
        tokens_in: int,
        tokens_out: int,
        execution_id: Optional[int] = None,
        project_id: Optional[int] = None,
        note: Optional[str] = None,
        opt_in: bool = False,
    ) -> CreditTransaction:
        """
        Débit direct en une étape (coût déjà connu) : contrôle du quota et
        écriture sous verrou de la ligne de solde.

        Raises:
            UnknownModelError       — no pricing row matches ``model``.
            ModelNotAllowedError    — user's tier cannot use this model.
            InsufficientCreditsError — balance (or daily cap for free tier)
                                       cannot cover the cost. La tentative
                                       refusée laisse une ligne ``refused`` à 0.
        """
        tier_name, pricing = self._tier_and_pricing(user_id, model, opt_in=opt_in)
        credits = _credits_for_tokens(pricing, tokens_in, tokens_out)
        tier_cfg = self._get_tier_config(tier_name)
        self._ensure_balance(user_id)

        try:
            balance = self._lock_balance(user_id)
            self._check_quota(user_id, tier_cfg, balance, credits)
            tx = CreditTransaction(
                user_id=user_id,
                transaction_type=TRANSACTION_TYPE_CHARGE,
                model_used=pricing.model_name,
                tokens_input=tokens_in,
                tokens_output=tokens_out,
                credits_consumed=credits,
                execution_id=execution_id,
                project_id=project_id,
                note=note,
            )
            self.db.add(tx)
            self._imputer(tx, balance)
            self.db.commit()
        except InsufficientCreditsError as exc:
            self.db.rollback()
            self._journal_refus(user_id, pricing, credits, exc, execution_id, project_id)
            raise
        except SQLAlchemyError:
            self.db.rollback()
            raise

        self.db.refresh(tx)
        logger.info(
            "[CreditService] charged user=%s model=%s credits=%s tokens=(%s,%s)",
            user_id, pricing.model_name, credits, tokens_in, tokens_out,
        )
        return tx

    # ------------------------------------------------------------------
    # BILL-01 — réservation avant réseau, règlement au coût mesuré
    # ------------------------------------------------------------------

    def reserve(
        self,
        user_id: int,
        model: str,
        max_tokens: int,
        execution_id: Optional[int] = None,
        project_id: Optional[int] = None,
        note: Optional[str] = None,
        opt_in: bool = False,
        agent_type: Optional[str] = None,
    ) -> CreditTransaction:
        """
        Retient, sous verrou, l'estimation d'un appel (``max_tokens`` en
        entrée et en sortie, comme :meth:`preflight`) et l'écrit dans le
        journal en ``reservation``. ``used_credits`` monte de l'estimation :
        deux réservations concurrentes ne peuvent pas passer sur le même
        disponible.

        Rend la ligne de réservation ; son ``id`` sert à :meth:`settle` ou
        :meth:`release`. Une tentative refusée laisse une ligne ``refused`` à 0.
        """
        tier_name, pricing = self._tier_and_pricing(user_id, model, opt_in=opt_in)
        estimate = _credits_for_tokens(pricing, max_tokens, max_tokens)
        tier_cfg = self._get_tier_config(tier_name)
        self._ensure_balance(user_id)

        try:
            balance = self._lock_balance(user_id)
            self._check_quota(user_id, tier_cfg, balance, estimate)
            tx = CreditTransaction(
                user_id=user_id,
                transaction_type=TRANSACTION_TYPE_RESERVATION,
                model_used=pricing.model_name,
                tokens_input=None,
                tokens_output=None,
                credits_consumed=estimate,
                execution_id=execution_id,
                project_id=project_id,
                agent_type=(agent_type or None) and str(agent_type)[:50],
                note=note or f"réservation : max_tokens={int(max_tokens)}",
            )
            self.db.add(tx)
            self._imputer(tx, balance)
            self.db.commit()
        except InsufficientCreditsError as exc:
            self.db.rollback()
            self._journal_refus(user_id, pricing, estimate, exc, execution_id, project_id)
            raise
        except SQLAlchemyError:
            self.db.rollback()
            raise

        self.db.refresh(tx)
        logger.info(
            "[CreditService] reserved user=%s model=%s credits=%s reservation=%s",
            user_id, pricing.model_name, estimate, tx.id,
        )
        return tx

    def settle(
        self,
        reservation_id: int,
        tokens_in: int,
        tokens_out: int,
        model: Optional[str] = None,
        cache_read_tokens: int = 0,
        cache_creation_tokens: int = 0,
        cache_creation_1h_tokens: Optional[int] = None,
    ) -> CreditTransaction:
        """
        Règle une réservation au coût mesuré : la ligne devient ``charge``
        avec les jetons réels et le modèle réellement servi ; ``used_credits``
        est corrigé de la différence (reliquat rendu, ou complément débité si
        la sortie a dépassé l'estimation — le jeton est consommé, on ne
        refuse pas après coup).

        Raises ReservationStateError si la réservation n'est pas en cours.
        """
        try:
            tx = self._lock_reservation(reservation_id)
            pricing = self._resolve_pricing(model or tx.model_used)
            actual = _credits_for_tokens(pricing, tokens_in, tokens_out,
                                         cache_read=cache_read_tokens, cache_creation=cache_creation_tokens,
                                         cache_creation_1h=cache_creation_1h_tokens)
            balance = self._lock_balance(tx.user_id)
            # Décision de Sam du 21/12/2026 : au-delà du montant Opus accepté pour l'exécution, le
            # client ne paie pas (le plafond compte l'appel à son coût probable). Calculé sous le verrou
            # du solde : les règlements du compte passent un par un. Les jetons réels restent au journal.
            mesure = actual
            hors_montant = 0
            if getattr(pricing, "requires_opt_in", False) and tx.execution_id:
                from app.services.consentement_opus_service import credits_hors_montant
                hors_montant = credits_hors_montant(self.db, tx, mesure, pricing.model_name)
                actual = mesure - hors_montant
            # Packs (14/12/2026) : l'estimation retenue est rendue à ses sources (inclus, packs),
            # puis le coût mesuré est imputé selon la règle (inclus d'abord). Sans pack, l'effet sur
            # used_credits est le même qu'avant : + (mesuré − estimé).
            self._desimputer(tx, balance)
            tx.transaction_type = TRANSACTION_TYPE_CHARGE
            tx.credits_consumed = actual
            self._imputer(tx, balance)
            tx.tokens_input = tokens_in
            tx.tokens_output = tokens_out
            tx.cache_read_tokens = cache_read_tokens or 0
            tx.cache_creation_tokens = cache_creation_tokens or 0
            # 14/12/2026 : les deux durées sont enregistrées (prix différents). Sans écriture,
            # 0 / 0 ; avec écriture, `_credits_for_tokens` a déjà exigé la répartition.
            ecrit_1h = int(cache_creation_1h_tokens or 0)
            tx.cache_creation_1h_tokens = ecrit_1h
            tx.cache_creation_5m_tokens = int(cache_creation_tokens or 0) - ecrit_1h
            tx.model_used = pricing.model_name
            tx.note = f"{tx.note or ''} ; réglée : {mesure} crédits mesurés".strip(" ;")
            if hors_montant:
                tx.note += (f" ; {hors_montant} crédits non facturés (au-delà du montant Opus accepté, "
                            f"{mesure} mesurés, {actual} facturés)")
                logger.warning("[CreditService] execution=%s reservation=%s : %s crédits au-delà du montant "
                               "Opus accepté, non facturés (%s mesurés)", tx.execution_id, tx.id,
                               hors_montant, mesure)
            self.db.commit()
        except SQLAlchemyError:
            self.db.rollback()
            raise
        except CreditError:
            self.db.rollback()
            raise
        self.db.refresh(tx)
        if hors_montant:
            # 23/12/2026 (Sam : « il ne faut pas que ça nous coûte une fortune ») : chaque crédit absorbé
            # est signalé, avec l'exécution et le montant. Après le commit : l'alerte ne bloque pas le débit.
            try:
                from app.services import admin_alert_service
                admin_alert_service.alerter_admin(
                    "Dépassement Opus non facturé",
                    f"Exécution {tx.execution_id} — {hors_montant} crédits au-delà du montant Opus accepté, "
                    f"non facturés au client ({mesure} mesurés, {actual} facturés, ligne {tx.id}).",
                    cle_deduplication=f"hors-montant-{tx.id}", execution_id=tx.execution_id)
            except Exception as e:  # noqa: BLE001 — l'alerte ne doit pas masquer le règlement
                logger.error("[CreditService] alerte du dépassement non facturé en échec : %s", e)
        logger.info(
            "[CreditService] settled reservation=%s user=%s credits=%s tokens=(%s,%s)",
            tx.id, tx.user_id, actual, tokens_in, tokens_out,
        )
        return tx

    def release(self, reservation_id: int, reason: str) -> CreditTransaction:
        """
        Appel échoué : rend toute la réservation. La ligne reste dans le
        journal en ``release`` à 0 crédit, avec le motif — « une tentative
        aboutit à un état traçable, y compris débit nul/échec ».
        """
        try:
            tx = self._lock_reservation(reservation_id)
            balance = self._lock_balance(tx.user_id)
            self._desimputer(tx, balance)
            tx.transaction_type = TRANSACTION_TYPE_RELEASE
            tx.credits_consumed = 0
            tx.tokens_input = 0
            tx.tokens_output = 0
            tx.note = f"{tx.note or ''} ; libérée : {reason}".strip(" ;")
            self.db.commit()
        except SQLAlchemyError:
            self.db.rollback()
            raise
        except CreditError:
            self.db.rollback()
            raise
        self.db.refresh(tx)
        logger.info("[CreditService] released reservation=%s user=%s (%s)",
                    tx.id, tx.user_id, reason)
        return tx

    def verify_ledger(self, user_id: int) -> dict:
        """
        Invariant de sortie (Astra) : ``used_credits`` == somme des lignes
        ``charge`` + ``reservation`` créées depuis ``last_reset_at``.
        Rend un bilan ; ``ok`` est False si le solde et le journal divergent.
        """
        balance = self._ensure_balance(user_id)
        self.db.refresh(balance)
        # Packs (14/12/2026) : used_credits ne porte que la part des inclus de chaque débit.
        journal = int(
            self.db.query(func.coalesce(func.sum(
                CreditTransaction.credits_consumed - func.coalesce(CreditTransaction.credits_packs, 0)), 0))
            .filter(
                CreditTransaction.user_id == user_id,
                CreditTransaction.transaction_type.in_(LEDGER_DEBIT_TYPES),
                CreditTransaction.created_at >= balance.last_reset_at,
            )
            .scalar()
            or 0
        )
        pending = (
            self.db.query(func.count(CreditTransaction.id))
            .filter(
                CreditTransaction.user_id == user_id,
                CreditTransaction.transaction_type == TRANSACTION_TYPE_RESERVATION,
            )
            .scalar()
            or 0
        )
        used = int(balance.used_credits or 0)
        ecarts_packs = self._ecarts_packs(user_id)
        return {
            "user_id": user_id,
            "used_credits": used,
            "journal": journal,
            "pending_reservations": int(pending),
            "since": balance.last_reset_at,
            "packs_ok": not ecarts_packs,
            "packs_ecarts": ecarts_packs,
            "ok": used == journal and not ecarts_packs,
        }

    def _ecarts_packs(self, user_id: int) -> list:
        """Invariants des packs : pour chaque achat, ``credits = restants + retirés + Σ imputations``
        des débits (charges et réservations) ; pour chaque débit, ``credits_packs = Σ imputations``."""
        ecarts = []
        imputes = dict(
            self.db.query(ImputationPack.achat_id, func.sum(ImputationPack.credits))
            .join(CreditTransaction, CreditTransaction.id == ImputationPack.transaction_id)
            .join(AchatCredits, AchatCredits.id == ImputationPack.achat_id)
            .filter(AchatCredits.user_id == user_id,
                    CreditTransaction.transaction_type.in_(LEDGER_DEBIT_TYPES))
            .group_by(ImputationPack.achat_id).all())
        for a in self.db.query(AchatCredits).filter(AchatCredits.user_id == user_id).all():
            self.db.refresh(a)
            somme = (a.credits_restants or 0) + (a.credits_retires or 0) + int(imputes.get(a.id) or 0)
            if somme != a.credits:
                ecarts.append(f"achat {a.id} : {a.credits} achetés ≠ {a.credits_restants} restants + "
                              f"{a.credits_retires} retirés + {int(imputes.get(a.id) or 0)} imputés")
        par_tx = dict(
            self.db.query(ImputationPack.transaction_id, func.sum(ImputationPack.credits))
            .join(CreditTransaction, CreditTransaction.id == ImputationPack.transaction_id)
            .filter(CreditTransaction.user_id == user_id)
            .group_by(ImputationPack.transaction_id).all())
        lignes = (self.db.query(CreditTransaction)
                  .filter(CreditTransaction.user_id == user_id,
                          (CreditTransaction.credits_packs > 0) | CreditTransaction.id.in_(list(par_tx) or [-1]))
                  .all())
        for tx in lignes:
            attendu = int(tx.credits_packs or 0) if tx.transaction_type in LEDGER_DEBIT_TYPES else 0
            if int(par_tx.get(tx.id) or 0) != attendu:
                ecarts.append(f"transaction {tx.id} ({tx.transaction_type}) : credits_packs {tx.credits_packs} "
                              f"≠ {int(par_tx.get(tx.id) or 0)} imputés")
        return ecarts

    def list_pending_reservations(self, older_than: Optional[datetime] = None) -> list:
        """Réservations jamais réglées ni libérées (règlement échoué après un
        appel réussi, processus tué…) : à réconcilier à la main ou par un
        cron. Le crédit retenu reste compté tant que la ligne est en cours."""
        q = self.db.query(CreditTransaction).filter(
            CreditTransaction.transaction_type == TRANSACTION_TYPE_RESERVATION
        )
        if older_than is not None:
            q = q.filter(CreditTransaction.created_at < older_than)
        return q.order_by(CreditTransaction.created_at.asc()).all()

    def reset_monthly(self, user_id: int,
                      si_anterieure_a: Optional[datetime] = None) -> Optional[CreditBalance]:
        """
        Reset ``used_credits`` to 0 and refill ``included_credits`` based on
        the user's tier. Logs a reset transaction for traceability.

        ``si_anterieure_a`` (remise planifiée, 14/12/2026) : la remise n'a lieu que si la
        dernière est antérieure à cette date, vérifié SOUS le verrou du solde — deux passages
        concurrents ne remettent pas deux fois. Rend None si rien n'a été fait.
        """
        user = self.db.get(User, user_id)
        if user is None:
            raise CreditError(f"User {user_id} not found")
        tier_name = resolve_credit_tier(user)
        tier_cfg = self._get_tier_config(tier_name)
        monthly = tier_cfg.monthly_credits if tier_cfg else 0

        self._ensure_balance(user_id)
        balance = self._lock_balance(user_id)
        if si_anterieure_a is not None:
            derniere = balance.last_reset_at
            if derniere is not None and derniere.tzinfo is None:
                derniere = derniere.replace(tzinfo=timezone.utc)
            if derniere is not None and derniere >= si_anterieure_a:
                self.db.rollback()
                return None
        previous_used = balance.used_credits or 0
        balance.used_credits = 0
        balance.included_credits = monthly
        balance.last_reset_at = datetime.now(timezone.utc)

        tx = CreditTransaction(
            user_id=user_id,
            transaction_type=TRANSACTION_TYPE_RESET,
            credits_consumed=0,
            note=f"Monthly reset (tier={tier_name}, refilled {monthly}, previously used {previous_used})",
        )
        self.db.add(tx)
        try:
            self.db.commit()
        except SQLAlchemyError:
            self.db.rollback()
            raise
        self.db.refresh(balance)
        return balance

    def remettre_soldes_echus(self, maintenant: Optional[datetime] = None) -> list:
        """Remise mensuelle planifiée (mission du 14/12/2026, point 6).

        Défaut corrigé : ``reset_monthly`` n'était appelé que par le webhook Stripe. Un compte
        sans abonnement Stripe payant (palier posé à la main, Free) n'était jamais remis à zéro
        — ``admin@samhatit.com`` : dernière remise le 26/04/2026 — alors que ``get_balance`` lui
        annonçait une remise au premier du mois suivant.

        Remet tout solde dont la dernière remise précède le premier du mois courant (UTC), sauf
        les comptes dont un abonnement Stripe payant ou impayé (en grâce) porte la recharge : la
        facture de renouvellement les recharge déjà (sinon : double recharge, ou recharge offerte
        à un impayé). Rend les ``user_id`` remis.
        """
        from app.models.stripe_state import STATUTS_IMPAYES, STATUTS_PAYANTS, StripeSubscription

        maintenant = maintenant or datetime.now(timezone.utc)
        debut_du_mois = maintenant.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        from sqlalchemy import select
        geres_par_stripe = (select(StripeSubscription.user_id)
                            .where(StripeSubscription.status.in_(STATUTS_PAYANTS + STATUTS_IMPAYES)))
        candidats = [uid for (uid,) in (
            self.db.query(CreditBalance.user_id)
            .filter(CreditBalance.last_reset_at < debut_du_mois,
                    ~CreditBalance.user_id.in_(geres_par_stripe))
            .order_by(CreditBalance.user_id).all())]
        remis = []
        for uid in candidats:
            try:
                if self.reset_monthly(uid, si_anterieure_a=debut_du_mois) is not None:
                    remis.append(uid)
            except CreditError as exc:
                # Un compte en défaut n'empêche pas les autres d'être remis ; il est crié.
                logger.error("[CreditService] remise mensuelle impossible (user=%s) : %s", uid, exc)
        logger.info("[CreditService] remise mensuelle du %s : %d compte(s) remis sur %d échu(s)",
                    debut_du_mois.date(), len(remis), len(candidats))
        return remis

    # ------------------------------------------------------------------
    # Pre-flight (used by LLM router)
    # ------------------------------------------------------------------

    def preflight(
        self,
        user_id: int,
        model: str,
        max_tokens: int,
        opt_in: bool = False,
    ) -> None:
        """
        Contrôle sans écriture, même estimation que :meth:`reserve`. Lève
        les mêmes erreurs mais ne retient rien : deux préflights concurrents
        peuvent passer sur le même disponible. Le routeur utilise
        :meth:`reserve` (BILL-01) ; ceci reste pour un contrôle d'affichage.
        """
        tier_name, pricing = self._tier_and_pricing(user_id, model, opt_in=opt_in)
        estimate = _credits_for_tokens(pricing, max_tokens, max_tokens)
        balance = self._ensure_balance(user_id)
        tier_cfg = self._get_tier_config(tier_name)
        self._check_quota(user_id, tier_cfg, balance, estimate)

    # ------------------------------------------------------------------
    # Usage helpers (for /api/billing/usage)
    # ------------------------------------------------------------------

    def get_usage(self, user_id: int, days: int = 30) -> dict:
        """
        Aggregated usage report : total credits, breakdown by model, daily
        time series. ``days`` clamped between 1 and 365.
        """
        days = max(1, min(int(days or 30), 365))
        since = datetime.now(timezone.utc) - timedelta(days=days)

        rows = (
            self.db.query(CreditTransaction)
            .filter(
                CreditTransaction.user_id == user_id,
                CreditTransaction.created_at >= since,
                CreditTransaction.transaction_type == TRANSACTION_TYPE_CHARGE,
            )
            .all()
        )

        total_credits = 0
        total_tokens_in = 0
        total_tokens_out = 0
        by_model: dict[str, dict] = {}
        by_day: dict[str, int] = {}

        for r in rows:
            credits = r.credits_consumed or 0
            total_credits += credits
            total_tokens_in += r.tokens_input or 0
            total_tokens_out += r.tokens_output or 0

            model_key = r.model_used or "unknown"
            bucket = by_model.setdefault(
                model_key,
                {"credits": 0, "calls": 0, "tokens_input": 0, "tokens_output": 0},
            )
            bucket["credits"] += credits
            bucket["calls"] += 1
            bucket["tokens_input"] += r.tokens_input or 0
            bucket["tokens_output"] += r.tokens_output or 0

            day = r.created_at.date().isoformat() if r.created_at else "unknown"
            by_day[day] = by_day.get(day, 0) + credits

        timeline = [
            {"day": day, "credits": value}
            for day, value in sorted(by_day.items())
        ]

        return {
            "user_id": user_id,
            "period_days": days,
            "since": since,
            "total_credits": total_credits,
            "total_tokens_input": total_tokens_in,
            "total_tokens_output": total_tokens_out,
            "by_model": by_model,
            "timeline": timeline,
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _tier_and_pricing(self, user_id: int, model: str, opt_in: bool = False):
        """Palier de l'utilisateur et tarif du modèle ; lève avant tout verrou.

        BILL-08 : ``requires_opt_in`` est enfin lu. La colonne existe depuis la
        migration 008 et Opus la porte ; aucun code ne la contrôlait, donc un
        modèle « sur demande explicite » était servi sans demande. L'opt-in
        s'ajoute au palier, il ne le remplace pas : un Free consentant n'a
        toujours pas droit à un modèle réservé au Team.
        """
        user = self.db.get(User, user_id)
        if user is None:
            raise CreditError(f"User {user_id} not found")
        tier_name = resolve_credit_tier(user)
        pricing = self._resolve_pricing(model)
        if not pricing.tier_allowed(tier_name):
            raise ModelNotAllowedError(user_id, pricing.model_name, tier_name)
        if pricing.requires_opt_in and not opt_in:
            raise ModelNotAllowedError(
                user_id, pricing.model_name, tier_name,
                raison=(
                    f"le modèle '{pricing.model_name}' exige un opt-in explicite "
                    f"(model_pricing.requires_opt_in) ; il n'a pas été donné "
                    f"pour cet appel"
                ),
            )
        return tier_name, pricing

    def _check_quota(
        self,
        user_id: int,
        tier_cfg: Optional[TierConfig],
        balance: CreditBalance,
        credits: int,
    ) -> None:
        """Plafond journalier puis disponible mensuel. Appelé sous verrou par
        ``charge``/``reserve`` (la somme journalière est alors sérialisée par
        utilisateur), sans verrou par ``preflight``."""
        daily_cap = tier_cfg.daily_credits_cap if tier_cfg else None
        if daily_cap is not None and credits > 0:
            daily_used = self._daily_used_credits(user_id)
            if daily_used + credits > daily_cap:
                raise InsufficientCreditsError(
                    user_id=user_id,
                    requested=credits,
                    available=max(0, daily_cap - daily_used),
                )
        # Disponible mensuel — ignoré pour les paliers à quota journalier
        # (Free) où included=0 et le plafond du jour EST le quota.
        # Packs (14/12/2026) : inclus restants + packs valides (non expirés). Sous le verrou du solde
        # pour charge/reserve : toute écriture des packs prend ce même verrou d'abord.
        if not _is_daily_cap_quota_tier(tier_cfg):
            disponible = (max(0, (balance.included_credits or 0) - (balance.used_credits or 0))
                          + sum(a.credits_restants for a in self._packs_valides(user_id)))
            if credits > disponible:
                raise InsufficientCreditsError(
                    user_id=user_id, requested=credits, available=disponible
                )

    # ------------------------------------------------------------------
    # Packs de recharge (14/12/2026)
    # ------------------------------------------------------------------

    def _packs_valides(self, user_id: int, verrou: bool = False,
                       maintenant: Optional[datetime] = None) -> list:
        """Achats non expirés avec des crédits restants, du premier à expirer au dernier (à
        expiration égale, le plus ancien achat d'abord)."""
        maintenant = maintenant or datetime.now(timezone.utc)
        q = (self.db.query(AchatCredits)
             .filter(AchatCredits.user_id == user_id,
                     AchatCredits.expire_le > maintenant,
                     AchatCredits.credits_restants > 0)
             .order_by(AchatCredits.expire_le.asc(), AchatCredits.id.asc()))
        if verrou:
            q = q.populate_existing().with_for_update()
        return q.all()

    def _imputer(self, tx: CreditTransaction, balance: CreditBalance) -> None:
        """Répartit ``tx.credits_consumed`` : inclus du mois d'abord, puis packs valides (premier
        à expirer d'abord). Appelé sous le verrou du solde. Ce qui dépasse tout (règlement d'un appel
        dont la sortie a dépassé l'estimation : le jeton est consommé) reste sur les inclus, comme
        avant les packs."""
        montant = int(tx.credits_consumed or 0)
        part_inclus = min(montant, max(0, (balance.included_credits or 0) - (balance.used_credits or 0)))
        reste = montant - part_inclus
        imputations = []
        if reste > 0:
            self.db.flush()   # identifiant de la transaction pour les imputations
            for achat in self._packs_valides(balance.user_id, verrou=True):
                pris = min(reste, achat.credits_restants)
                achat.credits_restants -= pris
                imputations.append(ImputationPack(transaction_id=tx.id, achat_id=achat.id, credits=pris))
                reste -= pris
                if reste == 0:
                    break
        part_inclus += reste
        self.db.add_all(imputations)
        tx.credits_packs = sum(i.credits for i in imputations)
        balance.used_credits = (balance.used_credits or 0) + part_inclus

    def _desimputer(self, tx: CreditTransaction, balance: CreditBalance) -> None:
        """Rend un débit à ses sources : la part des inclus à ``used_credits``, chaque part de pack à
        son achat — sauf un achat remboursé ou en litige, où elle rejoint les crédits retirés (le
        client a été remboursé de ce qui restait). Sous le verrou du solde."""
        part_packs = int(tx.credits_packs or 0)
        balance.used_credits = (balance.used_credits or 0) - (int(tx.credits_consumed or 0) - part_packs)
        if part_packs:
            imputations = self.db.query(ImputationPack).filter_by(transaction_id=tx.id).all()
            for imp in imputations:
                achat = (self.db.query(AchatCredits).filter_by(id=imp.achat_id)
                         .populate_existing().with_for_update().one())
                if achat.retire_le is not None:
                    achat.credits_retires += imp.credits
                else:
                    achat.credits_restants += imp.credits
                self.db.delete(imp)
        tx.credits_packs = 0

    def _lock_balance(self, user_id: int) -> CreditBalance:
        """``SELECT … FOR UPDATE`` sur la ligne de solde : sérialise toute
        écriture de ``used_credits`` pour cet utilisateur. La ligne doit
        exister (voir :meth:`_ensure_balance`).

        ``populate_existing()`` est indispensable, pas décoratif : sans lui,
        une session qui a déjà chargé cette ligne (c'est le cas après
        ``_ensure_balance``) reçoit l'objet de sa carte d'identité SANS relire
        les colonnes. Le verrou serait pris, puis l'incrément calculé sur une
        valeur périmée — mesuré : 8 réservations concurrentes, une seule
        comptée dans ``used_credits``.
        """
        balance = (
            self.db.query(CreditBalance)
            .filter_by(user_id=user_id)
            .populate_existing()
            .with_for_update()
            .first()
        )
        if balance is None:
            raise CreditError(f"No credit balance row for user {user_id}")
        return balance

    def _lock_reservation(self, reservation_id: int) -> CreditTransaction:
        tx = (
            self.db.query(CreditTransaction)
            .filter_by(id=reservation_id)
            .populate_existing()
            .with_for_update()
            .first()
        )
        if tx is None:
            raise ReservationStateError(f"Reservation {reservation_id} not found")
        if tx.transaction_type != TRANSACTION_TYPE_RESERVATION:
            raise ReservationStateError(
                f"Reservation {reservation_id} is not pending "
                f"(state={tx.transaction_type}) — already settled or released"
            )
        return tx

    def _journal_refus(
        self,
        user_id: int,
        pricing: ModelPricing,
        requested: int,
        exc: InsufficientCreditsError,
        execution_id: Optional[int],
        project_id: Optional[int],
    ) -> None:
        """Ligne ``refused`` à 0 crédit pour la tentative perdante. Écrite
        dans sa propre transaction, après le rollback ; un échec ici est
        journalisé mais ne masque pas le refus lui-même."""
        try:
            self.db.add(
                CreditTransaction(
                    user_id=user_id,
                    transaction_type=TRANSACTION_TYPE_REFUSED,
                    model_used=pricing.model_name,
                    tokens_input=0,
                    tokens_output=0,
                    credits_consumed=0,
                    execution_id=execution_id,
                    project_id=project_id,
                    note=(
                        f"refus : {requested} crédits demandés, "
                        f"{exc.available} disponibles"
                    ),
                )
            )
            self.db.commit()
        except SQLAlchemyError as err:  # pragma: no cover — chemin de secours
            self.db.rollback()
            logger.error("[CreditService] refus non journalisé (user=%s) : %s", user_id, err)

    def _ensure_balance(self, user_id: int) -> CreditBalance:
        balance = self.db.query(CreditBalance).filter_by(user_id=user_id).first()
        if balance is not None:
            return balance

        user = self.db.get(User, user_id)
        if user is None:
            raise CreditError(f"User {user_id} not found")
        tier_name = resolve_credit_tier(user)
        tier_cfg = self._get_tier_config(tier_name)
        included = tier_cfg.monthly_credits if tier_cfg else 0

        balance = CreditBalance(
            user_id=user_id,
            included_credits=included,
            used_credits=0,
            overage_credits=0,
            last_reset_at=datetime.now(timezone.utc),
        )
        self.db.add(balance)
        try:
            self.db.commit()
        except IntegrityError:
            # Course à la création (deux premiers appels simultanés) : l'autre
            # session a gagné, on relit sa ligne.
            self.db.rollback()
            balance = self.db.query(CreditBalance).filter_by(user_id=user_id).first()
            if balance is None:
                raise
            return balance
        except SQLAlchemyError:
            self.db.rollback()
            raise
        self.db.refresh(balance)
        return balance

    def _resolve_pricing(self, model: str) -> ModelPricing:
        """
        Tarif du modèle, par correspondance EXACTE sur ``model_pricing``
        (préfixe fournisseur retiré au passage : ``fictif/x`` → ``x``).

        BILL-08 : le repli par sous-chaîne opus/sonnet/haiku est supprimé. Il
        tarifait un modèle servi non listé au tarif d'une autre version, et
        écrivait cette autre version dans ``credit_transactions.model_used`` —
        le grand livre ne disait donc pas ce qui avait réellement été servi.

        Un modèle inconnu est REFUSÉ (règle 6 : jamais de repli silencieux). Le
        message dit quoi faire : ajouter la ligne dans ``model_pricing``. Pour
        une nouvelle version, on ajoute un alias explicite vers un tarif
        versionné — ce que fait déjà la migration 008 (``claude-sonnet-4.6``
        à côté de ``claude-sonnet-4-6``) — on ne devine pas.

        Une ligne ``is_active=False`` vaut retirée : elle ne tarife rien.
        """
        normalized = _normalize_model_name(model)
        if normalized:
            row = self.db.query(ModelPricing).filter_by(model_name=normalized).first()
            if row is not None and row.is_active:
                return row

        raise UnknownModelError(
            f"Modèle '{model}' absent de model_pricing (ou désactivé) : "
            "aucun tarif connu, l'appel est refusé plutôt que facturé au "
            "tarif d'un modèle au nom voisin. Ajoutez la ligne dans "
            "model_pricing (migration Alembic), ou un alias explicite vers "
            "un tarif versionné."
        )

    def _get_tier_config(self, tier_name: str) -> Optional[TierConfig]:
        return self.db.query(TierConfig).filter_by(tier_name=tier_name).first()

    def _daily_used_credits(self, user_id: int) -> int:
        """Crédits du jour (UTC) : débits réglés + réservations en cours."""
        start = _start_of_day_utc()
        result = (
            self.db.query(func.coalesce(func.sum(CreditTransaction.credits_consumed), 0))
            .filter(
                CreditTransaction.user_id == user_id,
                CreditTransaction.transaction_type.in_(LEDGER_DEBIT_TYPES),
                CreditTransaction.created_at >= start,
            )
            .scalar()
        )
        return int(result or 0)
