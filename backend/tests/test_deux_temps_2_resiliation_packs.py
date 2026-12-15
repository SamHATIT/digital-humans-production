"""Mission consentement en deux temps (15/12/2026), §2 — packs perdus à la résiliation.

Décision de Sam (15/12, 8 h 19), CGV article 5 : « Lorsque la résiliation de l'abonnement prend
effet, les crédits des packs non encore utilisés sont perdus, sans remboursement. »

Défaut (lu sur e3b47a8) : la résiliation ne touchait pas aux packs ; un compte repassé en Free les
gardait « gelés » (`_imputer` ne les consommait pas, le compteur affichait « gelés ») et un
réabonnement les rendait utilisables. Décision prise seule par la mission précédente (§6.3),
remplacée par celle de Sam.

Attendu : quand la résiliation PREND EFFET (`customer.subscription.deleted`, abonnement passé en
`canceled`, ou tout passage au Free par `reconcilier_palier`), les crédits restants des packs
valides sont retirés (`motif_retrait = 'resiliation'`, ligne `topup_retrait`), sous le verrou du
solde, une seule fois. Une résiliation programmée (`cancel_at_period_end`) ne retire rien.

Aucun appel Stripe : événements signés avec un secret factice, postés sur la vraie route webhook.
"""
from __future__ import annotations

import pytest

from app.models.credit import CreditBalance, CreditTransaction
from app.services.credit_service import CreditService
from tests.test_packs_1_recharge import MODELE, _achat, _achats, _compte, _debiter, _poster
from tests.test_packs_1_recharge import socle as _socle_packs  # noqa: F401  (fixture réutilisée)
from tests.test_vague1_b_bill04_stripe_robuste import PRIX_PRO, _evenement

socle = _socle_packs


@pytest.fixture
def prix_abonnements(monkeypatch):
    from app.services import stripe_service
    monkeypatch.setattr(stripe_service, "PRICE_ID_TO_TIER", {PRIX_PRO: "pro"})
    monkeypatch.setattr(stripe_service, "TIER_TO_PRICE_ID", {"pro": PRIX_PRO})


def _abonnement(u, statut="active", *, fin_programmee=False, sub_id=None):
    import time
    return {"id": sub_id or f"sub_packs_{u.stripe_customer_id[len('cus_packs_'):]}", "object": "subscription",
            "customer": u.stripe_customer_id, "status": statut,
            "cancel_at_period_end": fin_programmee,
            "current_period_end": int(time.time()) + 20 * 86400,
            "items": {"data": [{"price": {"id": PRIX_PRO}}]}}


def _retraits(db_session, u):
    db_session.expire_all()
    return (db_session.query(CreditTransaction)
            .filter_by(user_id=u.id, transaction_type="topup_retrait").order_by(CreditTransaction.id).all())


def test_resiliation_effective_retire_les_packs_valides(client, socle, prix_abonnements, db_session):
    """`customer.subscription.deleted` : chaque pack valide perd ses crédits restants, motif
    `resiliation`, une ligne `topup_retrait` par pack ; le grand livre reste cohérent."""
    u = _compte(db_session, inclus=0)
    entame = _achat(db_session, u, 1500)
    plein = _achat(db_session, u, 5000, achete_il_y_a_jours=1)
    _debiter(db_session, u, 400)                     # pris sur le premier à expirer : `entame`
    r = _poster(client, _evenement("customer.subscription.deleted", _abonnement(u, "canceled")))
    assert r.status_code == 200, r.text
    a1, a2 = _achats(db_session, u)
    assert (a1.id, a2.id) == (entame.id, plein.id)
    assert (a1.credits_restants, a1.credits_retires, a1.motif_retrait) == (0, 1100, "resiliation")
    assert (a2.credits_restants, a2.credits_retires, a2.motif_retrait) == (0, 5000, "resiliation")
    assert a1.retire_le is not None and a2.retire_le is not None
    lignes = _retraits(db_session, u)
    assert sorted((x.achat_id, x.credits_credites) for x in lignes) == [(a1.id, -1100), (a2.id, -5000)]
    assert all(x.credits_consumed == 0 for x in lignes)
    bilan = CreditService(db_session).verify_ledger(u.id)
    assert bilan["ok"] is True and bilan["packs_ok"] is True, bilan
    assert CreditService(db_session).get_balance(u.id)["packs_credits"] == 0


def test_resiliation_rejouee_ou_repetee_ne_retire_pas_deux_fois(client, socle, prix_abonnements, db_session):
    u = _compte(db_session, inclus=0)
    _achat(db_session, u, 1500)
    evt = _evenement("customer.subscription.deleted", _abonnement(u, "canceled"))
    _poster(client, evt)
    _poster(client, evt)                                            # même événement rejoué
    _poster(client, _evenement("customer.subscription.updated",      # autre événement, même fin
                               _abonnement(u, "canceled"), created=evt["created"] + 5))
    (a,) = _achats(db_session, u)
    assert (a.credits_restants, a.credits_retires) == (0, 1500)
    assert len(_retraits(db_session, u)) == 1
    assert CreditService(db_session).verify_ledger(u.id)["ok"] is True


def test_resiliation_programmee_ne_retire_rien(client, socle, prix_abonnements, db_session):
    """Contrôle négatif : `cancel_at_period_end` sur un abonnement encore actif — la résiliation n'a
    pas pris effet, le client garde son palier et ses packs."""
    u = _compte(db_session, inclus=0)
    a = _achat(db_session, u, 1500)
    r = _poster(client, _evenement("customer.subscription.updated",
                                   _abonnement(u, "active", fin_programmee=True)))
    assert r.status_code == 200 and r.json().get("new_tier") == "pro", r.text
    db_session.refresh(a)
    assert (a.credits_restants, a.credits_retires, a.retire_le) == (1500, 0, None)
    assert _retraits(db_session, u) == []
    inclus = CreditService(db_session).get_balance(u.id)["inclus_restants"]   # allocation initiale éventuelle
    _debiter(db_session, u, inclus + 100)                            # pack toujours utilisable
    db_session.refresh(a)
    assert a.credits_restants == 1400


def test_abonnement_passe_en_canceled_par_mise_a_jour(client, socle, prix_abonnements, db_session):
    """Même effet par `customer.subscription.updated` au statut `canceled` (fin de période)."""
    u = _compte(db_session, inclus=0)
    a = _achat(db_session, u, 1500)
    _poster(client, _evenement("customer.subscription.updated", _abonnement(u, "canceled")))
    db_session.refresh(a)
    assert (a.credits_restants, a.motif_retrait) == (0, "resiliation")


def test_pack_expire_ou_vide_non_touche(client, socle, prix_abonnements, db_session):
    """Seuls les packs valides sont retirés : un pack expiré (déjà perdu) ou vide n'a pas de ligne."""
    from datetime import datetime, timedelta, timezone
    u = _compte(db_session, inclus=0)
    expire = _achat(db_session, u, 1500, achete_il_y_a_jours=400,
                    expire=datetime.now(timezone.utc) - timedelta(days=5))
    vide = _achat(db_session, u, 1500, achete_il_y_a_jours=10, restants=0)
    _poster(client, _evenement("customer.subscription.deleted", _abonnement(u, "canceled")))
    db_session.refresh(expire)
    db_session.refresh(vide)
    assert (expire.credits_retires, expire.retire_le) == (0, None)
    assert (vide.credits_retires, vide.retire_le) == (0, None)
    assert _retraits(db_session, u) == []


@pytest.mark.parametrize("issue", ["reglement", "liberation"])
def test_reservation_en_cours_rejoint_les_retires(client, socle, prix_abonnements, db_session, issue):
    """Une réservation prise sur un pack au moment de la résiliation : sa part rejoint les crédits
    retirés au règlement ou à la libération (même règle que le remboursement), elle ne revient pas
    au client."""
    u = _compte(db_session, inclus=0)
    a = _achat(db_session, u, 1500)
    svc = CreditService(db_session)
    r = svc.reserve(u.id, MODELE, 50_000)            # 100 crédits retenus sur le pack
    _poster(client, _evenement("customer.subscription.deleted", _abonnement(u, "canceled")))
    db_session.refresh(a)
    assert (a.credits_restants, a.credits_retires) == (0, 1400)
    if issue == "reglement":
        svc.settle(r.id, 10_000, 0)                   # mesuré : 10 crédits, pris hors pack
    else:
        svc.release(r.id, "échec")
    db_session.refresh(a)
    assert (a.credits_restants, a.credits_retires) == (0, 1500)
    assert svc.verify_ledger(u.id)["ok"] is True, svc.verify_ledger(u.id)


def test_reabonnement_ne_rend_rien(client, socle, prix_abonnements, db_session):
    u = _compte(db_session, inclus=0)
    a = _achat(db_session, u, 1500)
    _poster(client, _evenement("customer.subscription.deleted", _abonnement(u, "canceled")))
    r = _poster(client, _evenement("customer.subscription.created",
                                   _abonnement(u, "active", sub_id=f"sub_retour_{u.id}")))
    assert r.json().get("new_tier") == "pro", r.text
    db_session.refresh(a)
    assert (a.credits_restants, a.credits_retires) == (0, 1500)
    assert CreditService(db_session).get_balance(u.id)["packs_credits"] == 0


def test_solde_sans_champ_gele(socle, db_session):
    """Le chemin « gelé » ne sert plus : le solde ne porte plus `packs_utilisables`."""
    u = _compte(db_session, inclus=100)
    _achat(db_session, u, 1500)
    assert "packs_utilisables" not in CreditService(db_session).get_balance(u.id)


def test_retrait_sous_le_verrou_du_solde(socle, db_session, monkeypatch):
    """Le retrait prend le verrou de la ligne de solde avant de toucher aux achats (même ordre que
    la consommation : pas d'interblocage, pas de débit concurrent sur un pack en cours de retrait)."""
    from app.services import packs_credits_service as packs
    u = _compte(db_session, inclus=0)
    _achat(db_session, u, 1500)
    ordre = []
    vrai = CreditService._lock_balance

    def _espion(self, user_id):
        ordre.append(("verrou", user_id))
        return vrai(self, user_id)

    monkeypatch.setattr(CreditService, "_lock_balance", _espion)
    assert packs.retirer_sur_resiliation(db_session, u.id)["credits_retires"] == 1500
    assert ordre and ordre[0] == ("verrou", u.id)
    assert db_session.query(CreditBalance).get(u.id) is not None
