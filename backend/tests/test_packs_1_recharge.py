"""Mission packs / estimation / rubrique d'Elena (14/12/2026), §1 — packs de recharge de crédits.

Décisions de Sam (14/12, 18 h 19) : 1 500 crédits à 10 €, 5 000 à 30 €, 20 000 à 110 € (HT), pour
Pro et Team seulement ; les crédits inclus du mois d'abord, puis ceux des packs ; un pack vaut 12 mois
à compter de l'achat.

Défaut (inventaire du rapport barème §1.10, relu) : aucun mécanisme d'achat de crédits n'existe —
sessions Stripe `subscription`/`setup` seulement, `checkout.session.completed` non traité,
`overage_credits` jamais écrit, aucune table d'achats.

Aucun appel Stripe : sessions Checkout remplacées par un faux, événements signés avec un secret
factice et postés sur la vraie route webhook (même méthode que BILL-04).
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import stripe

from app.main import app
from app.models.credit import CreditBalance, CreditTransaction, ModelPricing, TierConfig
from app.models.stripe_state import EVENT_APPLIED, EVENT_PENDING_RECONCILIATION, StripeEvent, StripeSubscription
from app.models.user import User
from app.services.credit_service import CreditService, InsufficientCreditsError
from app.utils.dependencies import get_current_user
from tests.test_vague1_b_bill04_stripe_robuste import SECRET_FACTICE, _evenement, _signer

MODELE = "modele-fictif-packs"          # 1 crédit pour 1 000 jetons d'entrée
PRIX = {"1500": "price_factice_pack_1500", "5000": "price_factice_pack_5000",
        "20000": "price_factice_pack_20000"}


# ─────────────────────────────────────────────────────────────────────────────
# Socle
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def socle(db_session, monkeypatch):
    db_session.add_all([
        TierConfig(tier_name="free", monthly_credits=0, daily_credits_cap=300,
                   price_eur_monthly=0, description="free"),
        TierConfig(tier_name="pro", monthly_credits=100, daily_credits_cap=None,
                   price_eur_monthly=79, description="pro"),
        TierConfig(tier_name="team", monthly_credits=100, daily_credits_cap=None,
                   price_eur_monthly=299, description="team"),
        ModelPricing(model_name=MODELE, credits_per_1k_input=1, credits_per_1k_output=1,
                     allowed_tiers="free,pro,team", requires_opt_in=False, is_active=True),
    ])
    db_session.commit()
    from app.services import stripe_service
    monkeypatch.setattr(stripe_service, "STRIPE_WEBHOOK_SECRET", SECRET_FACTICE)
    monkeypatch.setattr(stripe, "api_key", "sk_test_factice_packs")
    for pack, prix in PRIX.items():
        monkeypatch.setenv(f"STRIPE_PRICE_ID_PACK_{pack}", prix)
    return stripe_service


def _compte(db_session, palier="pro", abonne=True, inclus=100, utilises=0):
    s = uuid.uuid4().hex[:8]
    u = User(email=f"packs-{s}@exemple.test", hashed_password="x", name=f"Packs {s}",
             subscription_tier=palier, stripe_customer_id=f"cus_packs_{s}")
    db_session.add(u)
    db_session.commit()
    db_session.add(CreditBalance(user_id=u.id, included_credits=inclus, used_credits=utilises,
                                 overage_credits=0, last_reset_at=datetime.now(timezone.utc)))
    if abonne:
        db_session.add(StripeSubscription(subscription_id=f"sub_packs_{s}", user_id=u.id,
                                          customer_id=u.stripe_customer_id, status="active",
                                          tier=palier))
    db_session.commit()
    db_session.refresh(u)
    return u


@pytest.fixture
def faux_checkout(monkeypatch):
    appels = []

    class _Session:
        def __init__(self, **kw):
            self.id = f"cs_test_{uuid.uuid4().hex[:12]}"
            self.url = f"https://checkout.stripe.test/{self.id}"

    def _creer(**kw):
        appels.append(kw)
        return _Session(**kw)

    monkeypatch.setattr(stripe.checkout.Session, "create", staticmethod(_creer))
    # Garde TVA (15/12/2026) : lecture du prix factice, jamais de Stripe réel.
    monkeypatch.setattr(stripe.Price, "retrieve",
                        staticmethod(lambda pid, **kw: {"id": pid, "tax_behavior": "exclusive"}))
    monkeypatch.setattr(stripe.Customer, "create",
                        staticmethod(lambda **kw: (_ for _ in ()).throw(AssertionError("client déjà créé"))))
    return appels


def _authentifier(u):
    async def _o():
        return u
    app.dependency_overrides[get_current_user] = _o


def _session_payee(u, pack="1500", *, montant=None, prix=None, statut="paid", session_id=None,
                   payment_intent=None, devise="eur"):
    from app.services import packs_credits_service as packs
    p = packs.catalogue()[pack]
    return {
        "id": session_id or f"cs_test_{uuid.uuid4().hex[:12]}",
        "object": "checkout.session",
        "mode": "payment",
        "payment_status": statut,
        "customer": u.stripe_customer_id,
        "client_reference_id": str(u.id),
        "amount_subtotal": p.prix_ht_centimes if montant is None else montant,
        "amount_total": p.prix_ht_centimes if montant is None else montant,
        "currency": devise,
        "payment_intent": payment_intent or f"pi_{uuid.uuid4().hex[:12]}",
        "metadata": {"motif": "pack_credits", "user_id": str(u.id), "pack": pack,
                     "price_id": prix or PRIX[pack]},
    }


def _poster(client, evenement):
    charge = json.dumps(evenement).encode()
    return client.post("/api/billing/webhook", content=charge,
                       headers={"stripe-signature": _signer(charge, SECRET_FACTICE)})


def _achats(db_session, u):
    from app.models.pack_credits import AchatCredits
    db_session.expire_all()
    return db_session.query(AchatCredits).filter_by(user_id=u.id).order_by(AchatCredits.id).all()


def _achat(db_session, u, credits, *, achete_il_y_a_jours=0, restants=None, expire=None):
    """Achat posé directement (pour les tests de consommation)."""
    from app.models.pack_credits import AchatCredits
    from app.services.packs_credits_service import ajouter_mois
    achete = datetime.now(timezone.utc) - timedelta(days=achete_il_y_a_jours)
    a = AchatCredits(user_id=u.id, pack=str(credits), credits=credits, montant_ht_centimes=1000,
                     devise="eur", stripe_session_id=f"cs_pose_{uuid.uuid4().hex[:10]}",
                     achete_le=achete, expire_le=expire or ajouter_mois(achete, 12),
                     credits_restants=credits if restants is None else restants)
    db_session.add(a)
    db_session.commit()
    db_session.refresh(a)
    return a


def _debiter(db_session, u, credits):
    return CreditService(db_session).charge(u.id, MODELE, credits * 1000, 0)


# ─────────────────────────────────────────────────────────────────────────────
# 1. Catalogue en configuration
# ─────────────────────────────────────────────────────────────────────────────


def test_catalogue_les_trois_packs_de_sam(socle):
    from app.services import packs_credits_service as packs
    c = packs.catalogue()
    assert {k: (p.credits, p.prix_ht_centimes) for k, p in c.items()} == {
        "1500": (1500, 1000), "5000": (5000, 3000), "20000": (20000, 11000)}
    assert packs.PALIERS_AUTORISES == ("pro", "team") and packs.VALIDITE_MOIS == 12
    assert c["1500"].prix_stripe == PRIX["1500"]


def test_pack_sans_prix_configure_est_affiche_indisponible_et_refuse(client, socle, db_session,
                                                                    faux_checkout, monkeypatch):
    monkeypatch.delenv("STRIPE_PRICE_ID_PACK_5000")
    u = _compte(db_session)
    _authentifier(u)
    liste = client.get("/api/billing/packs").json()
    p5000 = next(p for p in liste["packs"] if p["pack"] == "5000")
    assert p5000["disponible"] is False and "STRIPE_PRICE_ID_PACK_5000" in p5000["raison"]
    r = client.post("/api/billing/packs/5000/checkout", json={})
    assert r.status_code == 503 and "STRIPE_PRICE_ID_PACK_5000" in r.text
    assert faux_checkout == []
    # contrôle : les autres restent achetables
    assert next(p for p in liste["packs"] if p["pack"] == "1500")["disponible"] is True


# ─────────────────────────────────────────────────────────────────────────────
# 2. Achat
# ─────────────────────────────────────────────────────────────────────────────


def test_checkout_pro_abonne_session_paiement(client, socle, db_session, faux_checkout):
    u = _compte(db_session, "pro")
    _authentifier(u)
    r = client.post("/api/billing/packs/1500/checkout", json={})
    assert r.status_code == 200, r.text
    assert r.json()["url"].startswith("https://checkout.stripe.test/")
    (kw,) = faux_checkout
    assert kw["mode"] == "payment"
    assert kw["line_items"] == [{"price": PRIX["1500"], "quantity": 1}]
    assert kw["client_reference_id"] == str(u.id)
    assert kw["customer"] == u.stripe_customer_id
    assert kw["metadata"] == {"motif": "pack_credits", "user_id": str(u.id), "pack": "1500",
                              "price_id": PRIX["1500"]}
    assert kw.get("allow_promotion_codes") in (None, False)
    assert kw["invoice_creation"] == {"enabled": True}


def test_checkout_team_accepte(client, socle, db_session, faux_checkout):
    _authentifier(_compte(db_session, "team"))
    assert client.post("/api/billing/packs/20000/checkout", json={}).status_code == 200


def test_checkout_free_refuse_403(client, socle, db_session, faux_checkout):
    _authentifier(_compte(db_session, "free", abonne=False, inclus=0))
    r = client.post("/api/billing/packs/1500/checkout", json={})
    assert r.status_code == 403 and faux_checkout == []


def test_checkout_sans_abonnement_actif_refuse(client, socle, db_session, faux_checkout):
    """Palier Pro posé à la main, sans abonnement Stripe actif (ex. compte admin) : refusé."""
    _authentifier(_compte(db_session, "pro", abonne=False))
    r = client.post("/api/billing/packs/1500/checkout", json={})
    assert r.status_code == 403 and "abonnement" in r.text and faux_checkout == []


def test_checkout_abonnement_resilie_refuse(client, socle, db_session, faux_checkout):
    u = _compte(db_session, "pro")
    db_session.query(StripeSubscription).filter_by(user_id=u.id).update({"status": "canceled"})
    db_session.commit()
    _authentifier(u)
    assert client.post("/api/billing/packs/1500/checkout", json={}).status_code == 403


def test_checkout_pack_inconnu_404(client, socle, db_session, faux_checkout):
    _authentifier(_compte(db_session))
    assert client.post("/api/billing/packs/999/checkout", json={}).status_code == 404


# ─────────────────────────────────────────────────────────────────────────────
# 3. Webhook : vérification et idempotence
# ─────────────────────────────────────────────────────────────────────────────


def test_paiement_credite_le_pack_une_fois(client, socle, db_session):
    u = _compte(db_session)
    session = _session_payee(u)
    evt = _evenement("checkout.session.completed", session)
    r = _poster(client, evt)
    assert r.status_code == 200, r.text
    (a,) = _achats(db_session, u)
    assert (a.pack, a.credits, a.credits_restants, a.montant_ht_centimes, a.stripe_session_id,
            a.stripe_payment_intent_id) == ("1500", 1500, 1500, 1000, session["id"], session["payment_intent"])
    assert a.expire_le.year == a.achete_le.year + 1 and a.expire_le.month == a.achete_le.month
    topup = db_session.query(CreditTransaction).filter_by(user_id=u.id, transaction_type="topup").one()
    assert topup.credits_credites == 1500 and topup.achat_id == a.id and topup.credits_consumed == 0
    assert db_session.get(StripeEvent, evt["id"]).status == EVENT_APPLIED
    # rejeu du même événement, puis événement distinct pour la même session
    assert _poster(client, evt).json().get("duplicate") is True
    _poster(client, _evenement("checkout.session.async_payment_succeeded", session))
    assert len(_achats(db_session, u)) == 1
    assert CreditService(db_session).get_balance(u.id)["packs_credits"] == 1500


@pytest.mark.parametrize("defaut", ["montant", "prix", "devise"])
def test_montant_prix_ou_devise_faux_non_credite(client, socle, db_session, defaut):
    u = _compte(db_session)
    session = _session_payee(u, **{"montant": {"montant": 999}, "prix": {"prix": "price_autre"},
                                   "devise": {"devise": "usd"}}[defaut])
    evt = _evenement("checkout.session.completed", session)
    assert _poster(client, evt).status_code == 200
    assert _achats(db_session, u) == []
    assert db_session.get(StripeEvent, evt["id"]).status == EVENT_PENDING_RECONCILIATION


def test_paiement_asynchrone_credite_a_la_confirmation(client, socle, db_session):
    u = _compte(db_session)
    session = _session_payee(u, statut="unpaid")
    _poster(client, _evenement("checkout.session.completed", session))
    assert _achats(db_session, u) == []
    _poster(client, _evenement("checkout.session.async_payment_succeeded", {**session, "payment_status": "paid"}))
    assert len(_achats(db_session, u)) == 1


def test_session_d_abonnement_ignoree(client, socle, db_session):
    """Contrôle négatif : un Checkout d'abonnement n'est pas un pack."""
    u = _compte(db_session)
    session = {"id": "cs_sub", "object": "checkout.session", "mode": "subscription",
               "payment_status": "paid", "customer": u.stripe_customer_id, "metadata": {}}
    r = _poster(client, _evenement("checkout.session.completed", session))
    assert r.status_code == 200 and _achats(db_session, u) == []


def test_reference_client_incoherente_non_creditee(client, socle, db_session):
    u, autre = _compte(db_session), _compte(db_session)
    session = _session_payee(u)
    session["client_reference_id"] = str(autre.id)
    _poster(client, _evenement("checkout.session.completed", session))
    assert _achats(db_session, u) == [] and _achats(db_session, autre) == []


# ─────────────────────────────────────────────────────────────────────────────
# 4. Consommation : inclus d'abord, puis packs ; expiration ; remise mensuelle
# ─────────────────────────────────────────────────────────────────────────────


def test_inclus_d_abord_puis_pack(socle, db_session):
    u = _compte(db_session, inclus=100)
    _debiter(db_session, u, 90)
    a = _achat(db_session, u, 1500)
    tx = _debiter(db_session, u, 30)
    db_session.refresh(a)
    solde = db_session.query(CreditBalance).get(u.id)
    assert (solde.used_credits, a.credits_restants, tx.credits_packs) == (100, 1480, 20)
    assert CreditService(db_session).verify_ledger(u.id)["ok"] is True


def test_inclus_seuls_tant_qu_il_en_reste(socle, db_session):
    """Contrôle négatif : le pack n'est pas touché tant que les inclus couvrent l'appel."""
    u = _compte(db_session, inclus=100, utilises=0)
    a = _achat(db_session, u, 1500)
    tx = _debiter(db_session, u, 30)
    db_session.refresh(a)
    assert (a.credits_restants, tx.credits_packs or 0) == (1500, 0)


def test_le_pack_qui_expire_le_premier_est_consomme_d_abord(socle, db_session):
    u = _compte(db_session, inclus=0)
    recent = _achat(db_session, u, 1500, achete_il_y_a_jours=1)
    ancien = _achat(db_session, u, 1500, achete_il_y_a_jours=100)
    _debiter(db_session, u, 1600)
    db_session.refresh(recent)
    db_session.refresh(ancien)
    assert (ancien.credits_restants, recent.credits_restants) == (0, 1400)


def test_pack_expire_inutilisable(socle, db_session):
    u = _compte(db_session, inclus=0)
    _achat(db_session, u, 1500, achete_il_y_a_jours=400,
           expire=datetime.now(timezone.utc) - timedelta(days=1))
    with pytest.raises(InsufficientCreditsError):
        _debiter(db_session, u, 10)
    b = CreditService(db_session).get_balance(u.id)
    assert b["packs_credits"] == 0 and b["available"] == 0


def test_reservation_reglement_liberation(socle, db_session):
    u = _compte(db_session, inclus=0)
    a = _achat(db_session, u, 1500)
    svc = CreditService(db_session)
    r = svc.reserve(u.id, MODELE, 25_000)          # estimation : 50 crédits
    db_session.refresh(a)
    assert a.credits_restants == 1450 and r.credits_packs == 50
    svc.settle(r.id, 10_000, 0)                    # mesuré : 10
    db_session.refresh(a)
    assert a.credits_restants == 1490
    r2 = svc.reserve(u.id, MODELE, 25_000)
    svc.release(r2.id, "échec")
    db_session.refresh(a)
    assert a.credits_restants == 1490
    assert svc.verify_ledger(u.id)["ok"] is True


def test_remise_mensuelle_ne_touche_pas_aux_packs(socle, db_session):
    u = _compte(db_session, inclus=100, utilises=100)
    a = _achat(db_session, u, 1500)
    _debiter(db_session, u, 200)
    CreditService(db_session).reset_monthly(u.id)
    db_session.refresh(a)
    solde = db_session.query(CreditBalance).get(u.id)
    assert (solde.used_credits, solde.included_credits, a.credits_restants) == (0, 100, 1300)
    assert CreditService(db_session).verify_ledger(u.id)["ok"] is True


# 15/12/2026 : `test_free_ne_consomme_pas_ses_packs` (packs « gelés » d'un compte repassé en Free) est
# retiré. Décision de Sam : les packs sont perdus quand la résiliation prend effet ; un compte Free
# n'en garde plus. Voir tests/test_deux_temps_2_resiliation_packs.py.


def test_verify_ledger_detecte_un_pack_incoherent(socle, db_session):
    u = _compte(db_session, inclus=0)
    a = _achat(db_session, u, 1500)
    _debiter(db_session, u, 100)
    assert CreditService(db_session).verify_ledger(u.id)["ok"] is True
    a.credits_restants = 1450                      # corruption : 50 crédits disparus
    db_session.commit()
    bilan = CreditService(db_session).verify_ledger(u.id)
    assert bilan["ok"] is False and bilan["packs_ok"] is False


def test_concurrence_sur_un_pack(socle, db_session):
    """8 débits simultanés de 300 sur un pack de 1 500 (inclus épuisés) : 5 passent, 3 refusés,
    jamais de solde négatif ; journal cohérent."""
    import threading
    from sqlalchemy.orm import sessionmaker
    u = _compte(db_session, inclus=0)
    a = _achat(db_session, u, 1500)
    fabrique = sessionmaker(bind=db_session.get_bind(), autoflush=False, expire_on_commit=False)
    barriere, issues = threading.Barrier(8), []

    def travail():
        s = fabrique()
        try:
            barriere.wait(timeout=10)
            CreditService(s).charge(u.id, MODELE, 300_000, 0)
            issues.append("ok")
        except InsufficientCreditsError:
            issues.append("refus")
        except Exception as exc:  # noqa: BLE001
            issues.append(repr(exc))
        finally:
            s.close()

    fils = [threading.Thread(target=travail) for _ in range(8)]
    for f in fils:
        f.start()
    for f in fils:
        f.join(timeout=60)
    assert sorted(issues) == ["ok"] * 5 + ["refus"] * 3, issues
    db_session.refresh(a)
    assert a.credits_restants == 0
    assert CreditService(db_session).verify_ledger(u.id)["ok"] is True


# ─────────────────────────────────────────────────────────────────────────────
# 5. Remboursement et litige
# ─────────────────────────────────────────────────────────────────────────────


def _crediter(client, db_session, u, pack="1500"):
    session = _session_payee(u, pack)
    _poster(client, _evenement("checkout.session.completed", session))
    (a,) = [x for x in _achats(db_session, u) if x.stripe_session_id == session["id"]]
    return a, session


def test_remboursement_total_retire_le_non_consomme(client, socle, db_session):
    u = _compte(db_session, inclus=0)
    a, session = _crediter(client, db_session, u)
    _debiter(db_session, u, 400)
    charge = {"id": "ch_1", "object": "charge", "payment_intent": session["payment_intent"],
              "amount": 1000, "amount_refunded": 1000, "refunded": True}
    assert _poster(client, _evenement("charge.refunded", charge)).status_code == 200
    db_session.refresh(a)
    assert (a.credits_restants, a.credits_retires) == (0, 1100)
    ligne = db_session.query(CreditTransaction).filter_by(user_id=u.id, transaction_type="topup_retrait").one()
    assert ligne.credits_credites == -1100 and ligne.achat_id == a.id
    assert CreditService(db_session).verify_ledger(u.id)["ok"] is True


def test_remboursement_partiel_proportionnel(client, socle, db_session):
    u = _compte(db_session, inclus=0)
    a, session = _crediter(client, db_session, u)
    charge = {"id": "ch_2", "object": "charge", "payment_intent": session["payment_intent"],
              "amount": 1000, "amount_refunded": 500, "refunded": False}
    _poster(client, _evenement("charge.refunded", charge))
    db_session.refresh(a)
    assert (a.credits_restants, a.credits_retires) == (750, 750)


def test_litige_retire_tout_le_restant(client, socle, db_session):
    u = _compte(db_session, inclus=0)
    a, session = _crediter(client, db_session, u)
    _debiter(db_session, u, 100)
    litige = {"id": "dp_1", "object": "dispute", "charge": "ch_3",
              "payment_intent": session["payment_intent"], "amount": 1000}
    _poster(client, _evenement("charge.dispute.created", litige))
    db_session.refresh(a)
    assert (a.credits_restants, a.credits_retires) == (0, 1400)


def test_liberation_apres_remboursement_ne_recredite_pas(client, socle, db_session):
    """Contrôle négatif : une réservation libérée après le remboursement ne rend pas de crédits au
    pack remboursé (ils sont retirés)."""
    u = _compte(db_session, inclus=0)
    a, session = _crediter(client, db_session, u)
    svc = CreditService(db_session)
    r = svc.reserve(u.id, MODELE, 50_000)          # 100 crédits retenus sur le pack
    _poster(client, _evenement("charge.refunded", {"id": "ch_4", "object": "charge",
            "payment_intent": session["payment_intent"], "amount": 1000, "amount_refunded": 1000}))
    svc.release(r.id, "échec")
    db_session.refresh(a)
    assert (a.credits_restants, a.credits_retires) == (0, 1500)
    assert svc.verify_ledger(u.id)["ok"] is True


def test_remboursement_hors_pack_ignore(client, socle, db_session):
    _compte(db_session)
    r = _poster(client, _evenement("charge.refunded", {"id": "ch_5", "object": "charge",
                "payment_intent": "pi_abonnement", "amount": 7900, "amount_refunded": 7900}))
    assert r.status_code == 200 and r.json()["handled"] is False


# ─────────────────────────────────────────────────────────────────────────────
# 6. Solde affiché
# ─────────────────────────────────────────────────────────────────────────────


def test_solde_separe_inclus_et_packs(socle, db_session):
    u = _compte(db_session, inclus=100, utilises=40)
    proche = _achat(db_session, u, 1500, achete_il_y_a_jours=200)
    _achat(db_session, u, 5000, achete_il_y_a_jours=1)
    _achat(db_session, u, 1500, achete_il_y_a_jours=400,
           expire=datetime.now(timezone.utc) - timedelta(days=5))       # expiré : exclu
    _achat(db_session, u, 1500, achete_il_y_a_jours=300, restants=0)     # vide : exclu
    b = CreditService(db_session).get_balance(u.id)
    assert b["inclus_restants"] == 60
    assert b["packs_credits"] == 6500
    assert b["packs_expiration_proche"] == proche.expire_le
    assert b["available"] == 60 + 6500


@pytest.mark.parametrize("achat, attendu", [((2026, 12, 5), (2027, 12, 5)), ((2026, 12, 28), (2027, 12, 28)), ((2028, 2, 29), (2029, 2, 28)),
                                            ((2026, 12, 31), (2027, 12, 31))])
def test_un_pack_expire_au_meme_jour_un_an_plus_tard(achat, attendu):
    """29/12/2026 : acheté avant le 28, il expirait toujours le 28."""
    from app.services.packs_credits_service import ajouter_mois
    d = ajouter_mois(datetime(*achat, 10, 30, tzinfo=timezone.utc), 12)
    assert (d.year, d.month, d.day, d.hour) == (*attendu, 10)
