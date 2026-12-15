"""Mission TVA par Stripe Tax (15/12/2026) — décisions de Sam du 15/12, 8 h 35.

La TVA est calculée par Stripe Tax selon le pays du client ; les prix affichés restent HT
(Pro 79 €, Team 1 490 €, packs 10 / 30 / 110 €).

Défaut (lu le 15/12 dans ``stripe_service.create_checkout_session`` et
``packs_credits_service.creer_session_achat``) : aucune des deux sessions ne demande
``automatic_tax``, ni l'adresse de facturation, ni le numéro de TVA. Stripe facture donc le
prix HT sans TVA.

Aucun appel Stripe : ``stripe.checkout.Session.create`` et ``stripe.Price.retrieve`` sont
remplacés par des faux ; les événements du webhook sont signés avec un secret factice et
postés sur la vraie route (même méthode que BILL-04 et les packs).
"""
from __future__ import annotations

import logging
import uuid

import pytest
import stripe

from app.models.credit import CreditTransaction
from app.models.stripe_state import EVENT_APPLIED, EVENT_PENDING_RECONCILIATION, StripeEvent
from app.models.user import User
from tests.test_packs_1_recharge import (  # noqa: F401 — fixtures réutilisées
    PRIX,
    _achats,
    _authentifier,
    _compte,
    _poster,
    _session_payee,
    socle,
)
from tests.test_vague1_b_bill04_stripe_robuste import _evenement

PRIX_PRO = "price_factice_pro_tva"
PRIX_TEAM = "price_factice_team_tva"

PARAMETRES_TVA = {
    "automatic_tax": {"enabled": True},
    "tax_id_collection": {"enabled": True},
    "billing_address_collection": "required",
    "customer_update": {"address": "auto", "name": "auto"},
}


# ─────────────────────────────────────────────────────────────────────────────
# Socle : faux Stripe
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def faux_stripe(socle, monkeypatch):
    """Sessions Checkout et lecture des prix factices. ``comportements`` règle le
    ``tax_behavior`` rendu par prix (défaut ``exclusive``) ; ``lectures`` compte les appels."""
    stripe_service = socle
    monkeypatch.setattr(stripe_service, "PRICE_ID_TO_TIER", {PRIX_PRO: "pro", PRIX_TEAM: "team"})
    monkeypatch.setattr(stripe_service, "TIER_TO_PRICE_ID", {"pro": PRIX_PRO, "team": PRIX_TEAM})
    # Cache de la garde vidé à chaque test (il vit le temps du processus).
    monkeypatch.setattr(stripe_service, "_COMPORTEMENT_FISCAL_DES_PRIX", {}, raising=False)

    etat = {"sessions": [], "lectures": [], "comportements": {}, "panne": False}

    class _Session:
        def __init__(self):
            self.id = f"cs_test_{uuid.uuid4().hex[:12]}"
            self.url = f"https://checkout.stripe.test/{self.id}"

    def _creer(**kw):
        etat["sessions"].append(kw)
        return _Session()

    def _lire_prix(price_id, **kw):
        etat["lectures"].append(price_id)
        if etat["panne"]:
            raise stripe.error.APIConnectionError("Stripe injoignable (faux)")
        return {"id": price_id, "object": "price",
                "tax_behavior": etat["comportements"].get(price_id, "exclusive")}

    monkeypatch.setattr(stripe.checkout.Session, "create", staticmethod(_creer))
    monkeypatch.setattr(stripe.Price, "retrieve", staticmethod(_lire_prix))
    monkeypatch.setattr(stripe.Customer, "create",
                        staticmethod(lambda **kw: (_ for _ in ()).throw(AssertionError("client déjà créé"))))
    return etat


def _abonner(db_session, stripe_service, palier):
    u = _compte(db_session, "free", abonne=False, inclus=0)
    return stripe_service.create_checkout_session(
        user=u, tier=palier, db=db_session,
        success_url="https://app.test/ok", cancel_url="https://app.test/ko"), u


# ─────────────────────────────────────────────────────────────────────────────
# 1. Paramètres des sessions
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("palier,prix", [("pro", PRIX_PRO), ("team", PRIX_TEAM)])
def test_abonnement_session_avec_tva(socle, faux_stripe, db_session, palier, prix):
    _, u = _abonner(db_session, socle, palier)
    (kw,) = faux_stripe["sessions"]
    assert kw["mode"] == "subscription"
    assert kw["line_items"] == [{"price": prix, "quantity": 1}]
    assert kw["customer"] == u.stripe_customer_id
    for cle, valeur in PARAMETRES_TVA.items():
        assert kw.get(cle) == valeur, (cle, kw.get(cle))


@pytest.mark.parametrize("pack", ["1500", "5000", "20000"])
def test_pack_session_avec_tva(client, socle, faux_stripe, db_session, pack):
    u = _compte(db_session, "pro")
    _authentifier(u)
    r = client.post(f"/api/billing/packs/{pack}/checkout", json={})
    assert r.status_code == 200, r.text
    (kw,) = faux_stripe["sessions"]
    assert kw["mode"] == "payment"
    assert kw["line_items"] == [{"price": PRIX[pack], "quantity": 1}]
    assert kw["invoice_creation"] == {"enabled": True}
    for cle, valeur in PARAMETRES_TVA.items():
        assert kw.get(cle) == valeur, (cle, kw.get(cle))


def test_session_setup_du_free_inchangee(socle, faux_stripe, db_session, monkeypatch):
    """Contrôle négatif : la session ``setup`` de l'inscription Free ne facture rien, elle ne
    porte aucun paramètre de TVA et ne déclenche aucune lecture de prix."""
    monkeypatch.setattr(socle, "FREE_SIGNUP_REQUIRES_CARD", True)
    u = _compte(db_session, "free", abonne=False, inclus=0)
    r = socle.preparer_inscription_free(u, db_session, "https://app.test/ok", "https://app.test/ko")
    assert r["requires_card"] is True
    (kw,) = faux_stripe["sessions"]
    assert kw["mode"] == "setup"
    assert set(kw) == {"customer", "mode", "success_url", "cancel_url", "metadata"}
    assert faux_stripe["lectures"] == []


# ─────────────────────────────────────────────────────────────────────────────
# 2. Garde : prix `inclusive` avec Stripe Tax
# ─────────────────────────────────────────────────────────────────────────────


def _erreurs_tva(caplog):
    return [r for r in caplog.records
            if r.levelno >= logging.ERROR and "inclusive" in r.getMessage()]


def test_prix_inclusive_journalise_en_erreur(socle, faux_stripe, db_session, caplog):
    faux_stripe["comportements"][PRIX_TEAM] = "inclusive"
    caplog.set_level(logging.INFO, logger="app.services.stripe_service")
    _abonner(db_session, socle, "team")
    (erreur,) = _erreurs_tva(caplog)
    assert PRIX_TEAM in erreur.getMessage()
    # Le checkout n'est pas bloqué (décision consignée au rapport) : la session est créée.
    assert len(faux_stripe["sessions"]) == 1


def test_prix_exclusive_ne_journalise_rien(socle, faux_stripe, db_session, caplog):
    """Contrôle négatif : un prix `exclusive` (ou `unspecified`, défaut du compte) ne crie pas."""
    faux_stripe["comportements"][PRIX_PRO] = "unspecified"
    caplog.set_level(logging.INFO, logger="app.services.stripe_service")
    _abonner(db_session, socle, "team")
    _abonner(db_session, socle, "pro")
    assert _erreurs_tva(caplog) == []
    assert sorted(faux_stripe["lectures"]) == sorted([PRIX_TEAM, PRIX_PRO])


def test_prix_lu_une_fois_puis_cache_mais_l_erreur_se_repete(socle, faux_stripe, db_session, caplog):
    faux_stripe["comportements"][PRIX_TEAM] = "inclusive"
    caplog.set_level(logging.INFO, logger="app.services.stripe_service")
    _abonner(db_session, socle, "team")
    _abonner(db_session, socle, "team")
    assert faux_stripe["lectures"] == [PRIX_TEAM]
    assert len(_erreurs_tva(caplog)) == 2


def test_garde_sur_le_pack_inclusive(client, socle, faux_stripe, db_session, caplog):
    faux_stripe["comportements"][PRIX["5000"]] = "inclusive"
    caplog.set_level(logging.INFO, logger="app.services.stripe_service")
    _authentifier(_compte(db_session, "pro"))
    assert client.post("/api/billing/packs/5000/checkout", json={}).status_code == 200
    (erreur,) = _erreurs_tva(caplog)
    assert PRIX["5000"] in erreur.getMessage()


def test_lecture_du_prix_en_panne_le_dit_et_reessaie(socle, faux_stripe, db_session, caplog):
    faux_stripe["panne"] = True
    caplog.set_level(logging.INFO, logger="app.services.stripe_service")
    _abonner(db_session, socle, "pro")
    _abonner(db_session, socle, "pro")
    erreurs = [r for r in caplog.records if r.levelno >= logging.ERROR
               and "contrôle" in r.getMessage() and PRIX_PRO in r.getMessage()]
    assert len(erreurs) == 2                       # pas de silence, pas de mise en cache
    assert faux_stripe["lectures"] == [PRIX_PRO, PRIX_PRO]
    assert len(faux_stripe["sessions"]) == 2


# ─────────────────────────────────────────────────────────────────────────────
# 3. Webhook des packs avec TVA
# ─────────────────────────────────────────────────────────────────────────────


def _avec_tva(session, *, ht, tva, ttc=None):
    session.update({"amount_subtotal": ht, "amount_total": ht + tva if ttc is None else ttc,
                    "total_details": {"amount_discount": 0, "amount_shipping": 0, "amount_tax": tva}})
    return session


def test_pack_ht_plus_tva_credite_et_tva_tracee(client, socle, db_session):
    u = _compte(db_session)
    session = _avec_tva(_session_payee(u, "1500"), ht=1000, tva=200)
    evt = _evenement("checkout.session.completed", session)
    assert _poster(client, evt).status_code == 200
    (a,) = _achats(db_session, u)
    assert (a.credits, a.montant_ht_centimes) == (1500, 1000)
    assert db_session.get(StripeEvent, evt["id"]).status == EVENT_APPLIED
    topup = db_session.query(CreditTransaction).filter_by(user_id=u.id, transaction_type="topup").one()
    assert "TVA 2.00 €" in topup.note and "TTC 12.00 €" in topup.note, topup.note


def test_pack_autoliquidation_tva_nulle_credite(client, socle, db_session):
    """Client professionnel intra-UE (autoliquidation) : taxe 0, TTC = HT."""
    u = _compte(db_session)
    session = _avec_tva(_session_payee(u, "5000"), ht=3000, tva=0)
    _poster(client, _evenement("checkout.session.completed", session))
    (a,) = _achats(db_session, u)
    assert a.credits == 5000


def test_pack_montant_ht_faux_refuse(client, socle, db_session):
    """Contrôle négatif, comme avant : le HT doit être celui du catalogue, taxe ou pas."""
    u = _compte(db_session)
    session = _avec_tva(_session_payee(u, "1500"), ht=1200, tva=240)
    evt = _evenement("checkout.session.completed", session)
    _poster(client, evt)
    assert _achats(db_session, u) == []
    assert db_session.get(StripeEvent, evt["id"]).status == EVENT_PENDING_RECONCILIATION


def test_pack_ttc_incoherent_refuse(client, socle, db_session):
    """Total ≠ HT + taxe : c'est la signature d'un prix `inclusive` (la taxe est prise DANS le
    montant affiché) ou d'une remise non prévue. Mis en réconciliation, pas crédité en silence."""
    u = _compte(db_session)
    session = _avec_tva(_session_payee(u, "1500"), ht=1000, tva=167, ttc=1000)
    evt = _evenement("checkout.session.completed", session)
    _poster(client, evt)
    assert _achats(db_session, u) == []
    ligne = db_session.get(StripeEvent, evt["id"])
    assert ligne.status == EVENT_PENDING_RECONCILIATION and "TTC" in (ligne.note or "")
