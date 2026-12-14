"""Barème aligné (14/12/2026), point 6 : remise mensuelle des soldes.

Constat (exécuté, `dh_ui_correctifs` et `dh_ui_db` en lecture seule) : `admin@samhatit.com` (Team) a
`last_reset_at` = 26/04/2026 et 66 691 crédits consommés ; aucune ligne `reset` dans son journal ;
aucune ligne `stripe_subscriptions` pour lui.

Cause (lu) : `CreditService.reset_monthly` n'a que deux appelants, tous deux dans le webhook Stripe
(`_provisionner_allocation_initiale`, `_handle_invoice_paid` sur `subscription_cycle`). Aucune tâche
planifiée (`WorkerSettings.cron_jobs` : purges et battements seulement). Un compte dont le palier
n'est pas porté par un abonnement Stripe payant (comptes posés à la main, Team de démonstration,
Free) n'est donc jamais remis à zéro — alors que `get_balance` lui annonce `next_reset_at` au
premier du mois suivant.

Correctif attendu : une tâche planifiée remet les soldes échus (dernière remise avant le premier du
mois courant), une seule fois par mois, sans toucher aux comptes dont un abonnement Stripe payant ou
impayé porte la recharge (sinon un abonné serait rechargé deux fois, ou un impayé rechargé).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from app.models.credit import CreditBalance, CreditTransaction, TierConfig
from app.models.user import User

MAINTENANT = datetime(2026, 12, 14, 0, 5, tzinfo=timezone.utc)


@pytest.fixture
def paliers(db_session):
    db_session.add_all([
        TierConfig(tier_name="team", monthly_credits=100000, daily_credits_cap=None,
                   price_eur_monthly=1490, description="team"),
        TierConfig(tier_name="pro", monthly_credits=15000, daily_credits_cap=None,
                   price_eur_monthly=79, description="pro"),
    ])
    db_session.commit()


def _compte(db_session, palier, derniere_remise, utilises):
    s = uuid.uuid4().hex[:8]
    u = User(email=f"remise-{s}@exemple.test", hashed_password="x", name=f"R {s}",
             subscription_tier=palier)
    db_session.add(u)
    db_session.commit()
    db_session.add(CreditBalance(user_id=u.id, included_credits=100000 if palier == "team" else 15000,
                                 used_credits=utilises, overage_credits=0,
                                 last_reset_at=derniere_remise))
    db_session.commit()
    return u


def _solde(db_session, u):
    db_session.expire_all()
    return db_session.get(CreditBalance, u.id)


def _remises(db_session, u):
    return db_session.query(CreditTransaction).filter_by(user_id=u.id, transaction_type="reset").count()


def test_un_solde_echu_depuis_avril_est_remis_a_zero(db_session, paliers):
    """Cas de `admin@samhatit.com` : Team, dernière remise le 26/04, 66 691 consommés."""
    from app.services.credit_service import CreditService
    u = _compte(db_session, "team", datetime(2026, 4, 26, 14, 48, tzinfo=timezone.utc), 66691)

    remis = CreditService(db_session).remettre_soldes_echus(MAINTENANT)

    assert u.id in remis
    b = _solde(db_session, u)
    assert (b.used_credits, b.included_credits) == (0, 100000)
    assert b.last_reset_at >= datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert _remises(db_session, u) == 1


def test_une_seule_remise_par_mois(db_session, paliers):
    from app.services.credit_service import CreditService
    u = _compte(db_session, "team", datetime(2026, 4, 26, tzinfo=timezone.utc), 500)
    s = CreditService(db_session)
    s.remettre_soldes_echus(MAINTENANT)
    s.remettre_soldes_echus(MAINTENANT.replace(hour=23))
    assert _remises(db_session, u) == 1


def test_controle_negatif_un_solde_remis_ce_mois_ci_n_est_pas_touche(db_session, paliers):
    from app.services.credit_service import CreditService
    u = _compte(db_session, "pro", datetime(2026, 12, 1, 0, 0, 30, tzinfo=timezone.utc), 1234)
    assert u.id not in CreditService(db_session).remettre_soldes_echus(MAINTENANT)
    assert _solde(db_session, u).used_credits == 1234
    assert _remises(db_session, u) == 0


@pytest.mark.parametrize("statut", ["active", "trialing", "past_due", "unpaid"])
def test_controle_negatif_un_abonne_stripe_est_recharge_par_sa_facture(db_session, paliers, statut):
    """Un abonnement Stripe payant (ou en impayé, en grâce) porte la recharge : la tâche ne le
    recharge pas une seconde fois (ni n'offre une recharge à un impayé)."""
    from app.models.stripe_state import StripeSubscription
    from app.services.credit_service import CreditService
    u = _compte(db_session, "pro", datetime(2026, 10, 3, tzinfo=timezone.utc), 9000)
    db_session.add(StripeSubscription(subscription_id=f"sub_{uuid.uuid4().hex[:8]}", user_id=u.id,
                                      status=statut, tier="pro"))
    db_session.commit()
    assert u.id not in CreditService(db_session).remettre_soldes_echus(MAINTENANT)
    assert _solde(db_session, u).used_credits == 9000


def test_un_abonnement_stripe_resilie_ne_bloque_pas_la_remise(db_session, paliers):
    from app.models.stripe_state import StripeSubscription
    from app.services.credit_service import CreditService
    u = _compte(db_session, "team", datetime(2026, 9, 3, tzinfo=timezone.utc), 9000)
    db_session.add(StripeSubscription(subscription_id=f"sub_{uuid.uuid4().hex[:8]}", user_id=u.id,
                                      status="canceled", tier="team"))
    db_session.commit()
    assert u.id in CreditService(db_session).remettre_soldes_echus(MAINTENANT)


def test_la_tache_est_planifiee_dans_le_worker():
    """La remise ne vaut que si elle tourne : elle figure dans les tâches planifiées d'ARQ."""
    from app.workers.worker import WorkerSettings, remise_mensuelle_soldes_task
    noms = [getattr(c.coroutine, "__name__", "") for c in WorkerSettings.cron_jobs]
    assert remise_mensuelle_soldes_task.__name__ in noms, noms
