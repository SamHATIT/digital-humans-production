"""L8 (23/12/2026) — effacer un compte payant arrête son abonnement Stripe, avant tout effacement."""
from types import SimpleNamespace

import pytest
import stripe

from app.models.effacement_compte import STATUT_PARTIEL, EffacementCompte
from app.models.project import Project
from app.models.user import User
from app.services import admin_alert_service, stripe_service
from app.services.account_service import AccountService, EffacementIncomplet, est_anonymise


@pytest.fixture
def faux_stripe(monkeypatch):
    s = SimpleNamespace(subs={}, appels=[], panne=False, alertes=[])

    def lister(customer, status, limit):
        s.appels.append(("list", customer, status))
        if s.panne:
            raise stripe.error.APIConnectionError("Stripe injoignable")
        return SimpleNamespace(auto_paging_iter=lambda: iter(list(s.subs.values())))

    def modifier(ref, cancel_at_period_end):
        s.appels.append(("modify", ref))
        s.subs[ref].cancel_at_period_end = cancel_at_period_end

    def annuler(ref):
        s.appels.append(("cancel", ref))
        s.subs[ref].status = "canceled"
    monkeypatch.setattr(stripe, "api_key", "cle-factice")
    monkeypatch.setattr(stripe.Subscription, "list", lister)
    monkeypatch.setattr(stripe.Subscription, "modify", modifier)
    monkeypatch.setattr(stripe.Subscription, "cancel", annuler)
    monkeypatch.setattr(admin_alert_service, "alerter_admin", lambda *a, **k: s.alertes.append(a))
    return s


def _abo(s, ref, status="active", fin=False):
    s.subs[ref] = SimpleNamespace(id=ref, status=status, cancel_at_period_end=fin)


def _compte(db, client="cus_1"):
    u = User(email="l8@example.test", hashed_password="x", name="L8", subscription_tier="pro", stripe_customer_id=client)
    db.add(u); db.flush()
    db.add(Project(name="P", user_id=u.id)); db.commit()
    return u


def test_l_abonnement_est_arrete_puis_le_compte_efface(db_session, faux_stripe):
    u = _compte(db_session)
    _abo(faux_stripe, "sub_a")
    _abo(faux_stripe, "sub_essai", "trialing")
    r = AccountService(db_session).supprimer(u)
    assert r["abonnements_arretes"] == 2 and est_anonymise(u)
    assert all(x.cancel_at_period_end for x in faux_stripe.subs.values())
    assert ("list", "cus_1", "all") in faux_stripe.appels


def test_impaye_annule_tout_de_suite_fini_laisse(db_session, faux_stripe):
    """Un impayé arrêté « en fin de période » continuerait d'être retenté."""
    u = _compte(db_session)
    for ref, st in (("sub_i", "past_due"), ("sub_u", "unpaid"), ("sub_f", "canceled"), ("sub_x", "incomplete_expired")):
        _abo(faux_stripe, ref, st)
    _abo(faux_stripe, "sub_deja", fin=True)
    AccountService(db_session).supprimer(u)
    assert [a for a in faux_stripe.appels if a[0] != "list"] == [("cancel", "sub_i"), ("cancel", "sub_u")]


def test_stripe_injoignable_rien_n_est_efface_puis_reprise(db_session, faux_stripe):
    u = _compte(db_session)
    _abo(faux_stripe, "sub_a")
    faux_stripe.panne = True
    with pytest.raises(EffacementIncomplet):
        AccountService(db_session).supprimer(u)
    db_session.expire_all()
    e = db_session.query(EffacementCompte).one()
    assert e.statut == STATUT_PARTIEL and "injoignable" in e.erreurs[0]["cause"] and faux_stripe.alertes
    assert not est_anonymise(u) and u.is_active is False
    assert db_session.query(Project).filter_by(user_id=u.id).count() == 1
    faux_stripe.panne = False
    AccountService(db_session).reprendre(e.id)
    assert est_anonymise(u) and faux_stripe.subs["sub_a"].cancel_at_period_end


def test_stripe_non_configure_avec_un_client_stripe_est_dit(db_session, faux_stripe, monkeypatch):
    monkeypatch.setattr(stripe, "api_key", None)
    with pytest.raises(EffacementIncomplet, match="not configured"):
        AccountService(db_session).supprimer(_compte(db_session))


def test_compte_free_aucun_appel_stripe(db_session, faux_stripe, monkeypatch):
    monkeypatch.setattr(stripe, "api_key", None)
    u = _compte(db_session, client=None)
    assert AccountService(db_session).supprimer(u)["abonnements_arretes"] == 0
    assert faux_stripe.appels == [] and est_anonymise(u)
