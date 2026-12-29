"""Consentement au ratio mesuré, coût probable du prochain appel, dépassement non facturé,
en-tête de la porte à la moyenne mesurée (décisions de Sam du 21/12/2026, 11 h 14 et 11 h 19).

Mesure (grand livre ``credit_transactions`` de ``dh_ui_db``, lecture seule, 21/12/2026, appels
``charge`` servis par claude-opus-5-5) :

| Exéc. | UC | Emma (research_analyst)         | Marcus (architect)               | Juge              |
|-------|----|---------------------------------|----------------------------------|-------------------|
| 200   | 67 | 2 appels, 145 327 / 63 002 → 922 | 4 appels, 361 534 / 200 934 → 2 734 | 323 875 / 10 269 → 751 |
| 201   | 65 | 2 appels, 152 410 / 78 474 → 1 091 | 4 appels, 281 058 / 191 478 → 2 479 | 329 630 / 15 444 → 814 |

Plus haut ratio par UC : Emma sur la 201 (16,8), Marcus sur la 200 (40,8).

Avant : constantes des exécutions 182–199 (Emma 198, Marcus 196), +105 % à +150 % sur Emma et
+58 % à +69 % sur Marcus par rapport à la 200 et à la 201 (rapport de la porte des cas d'usage).
Le plafond comptait chaque nouvel appel à sa borne haute (``max_tokens``) : avec un montant serré,
le dernier appel de Marcus aurait demandé une rallonge sans dépassement réel.
"""
from __future__ import annotations

import math
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.models.consentement_opus import ConsentementOpus
from app.models.credit import CreditBalance, CreditTransaction
from app.services import consentement_opus_service as cos
from tests.test_vague2_c_gl22_consentement_opus import (  # noqa: F401 (fixtures)
    OPUS, _appel_marcus, _compte, _execution, socle, transport)

#: Barème de dh_ui_db (model_pricing, migration 032) pour claude-opus-5-5.
TARIF_OPUS = SimpleNamespace(model_name="claude-opus-5-5", credits_per_1k_input=2, credits_per_1k_output=10,
                             credits_per_1k_cache_read=0.1, credits_per_1k_cache_write_5m=2.5,
                             credits_per_1k_cache_write_1h=4)
# 23/12/2026 (décision de Sam, 12 h 24) : la référence devient l'exécution servie par Opus 5.6 (203).
# Les 200 et 201 (Opus 5.5) restent décrites dans l'en-tête de ce fichier ; elles coûtaient plus cher.
REEL = {  # crédits réglés, grand livre
    203: {"uc": 76, "emma": 639, "marcus": 2514, "juge": 580},
    # S8 : 204, première passe seulement (lignes 1011 à 1066) ; la relance au WBS n'est pas comptée.
    204: {"uc": 60, "emma": 677, "marcus": 2377, "juge": 462},
}


# ── 1. Montant du consentement : plus haut ratio mesuré sur 200 et 201 ─────────

@pytest.mark.parametrize("ex", [203, 204])
@pytest.mark.parametrize("agent", ["emma", "marcus"])
def test_le_second_temps_couvre_les_executions_mesurees(ex, agent):
    r = REEL[ex]
    assert cos.part_second_temps(TARIF_OPUS, agent, r["uc"]) >= r[agent]


@pytest.mark.parametrize("agent,ex", [("emma", 204), ("marcus", 204)])
def test_le_second_temps_est_au_plus_haut_ratio_mesure_pas_au_dela(agent, ex):
    """Sur l'exécution qui donne le ratio, la part est le réel (arrondis par appel compris) :
    au plus 1 crédit par appel au-dessus. Avant : 2 238 pour Emma (+105 %), 4 325 pour Marcus."""
    r = REEL[ex]
    appels = {"emma": 3, "marcus": 8}[agent]
    part = cos.part_second_temps(TARIF_OPUS, agent, r["uc"])
    part -= cos.part_coherence(TARIF_OPUS, r["uc"]) if agent == "emma" else 0  # la passe n'existait pas sur la 204
    assert r[agent] <= part <= r[agent] + appels


# ── 2. Coût probable du prochain appel ─────────────────────────────────────────

def _charge(db, u, e, agent, credits, type_="charge"):
    db.add(CreditTransaction(user_id=u.id, execution_id=e.id, project_id=e.project_id,
                             transaction_type=type_, model_used=OPUS, credits_consumed=credits,
                             tokens_input=0, tokens_output=0, agent_type=agent, note="test"))
    db.commit()


def _consentir(db, u, e, credits):
    db.add(ConsentementOpus(user_id=u.id, execution_id=e.id, model_name=OPUS, decision="accepte",
                            credits_estimes=credits, credits_presentes=credits, texte_version="test"))
    db.commit()


def test_estimation_probable_au_plus_fort_appel_regle_de_l_agent(db_session, socle):
    u = _compte(db_session)
    e = _execution(db_session, u)
    _charge(db_session, u, e, "architect", 400)
    _charge(db_session, u, e, "architect", 250)
    _charge(db_session, u, e, "ba", 900)
    _charge(db_session, u, e, "architect", 700, type_="reservation")   # en vol : pas une mesure
    assert cos.estimation_probable(db_session, e.id, OPUS, "architect", 960) == 400
    # contrôle : aucun appel réglé de l'agent → la borne haute
    assert cos.estimation_probable(db_session, e.id, OPUS, "research_analyst", 960) == 960
    # jamais au-dessus de la borne haute de l'appel demandé
    assert cos.estimation_probable(db_session, e.id, OPUS, "ba", 300) == 300


def test_le_routeur_compte_le_prochain_appel_a_son_cout_probable(db_session, socle, transport):
    """1 000 acceptés, 400 réglés par Marcus : son prochain appel (borne 960) est compté 400,
    400 + 400 ≤ 1 000 → Opus. Avant : 400 + 960 > 1 000 → Sonnet."""
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentir(db_session, u, e, 1000)
    _charge(db_session, u, e, "architect", 400)
    r = _appel_marcus(u, e)
    assert transport == ["anthropic/claude-opus"], r.avis_repli


def test_controle_negatif_sans_mesure_de_l_agent_borne_haute(db_session, socle, transport):
    """Les 400 réglés sont d'Olivia : rien ne mesure Marcus, son appel compte 960 → Sonnet."""
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentir(db_session, u, e, 1000)
    _charge(db_session, u, e, "ba", 400)
    r = _appel_marcus(u, e)
    assert transport == ["anthropic/claude-sonnet"] and r.avis_repli


# ── 3. Dépassement du dernier appel : pas facturé au client ────────────────────

def _derniere_charge_opus(db, e):
    return (db.query(CreditTransaction)
            .filter(CreditTransaction.execution_id == e.id, CreditTransaction.model_used == OPUS,
                    CreditTransaction.transaction_type == "charge", CreditTransaction.note != "test")
            .one())


def test_le_depassement_du_dernier_appel_n_est_pas_facture(db_session, socle, transport):
    """1 000 acceptés ; 975 réglés par Olivia, 10 par Marcus. Le prochain appel de Marcus est
    compté 10 (995 ≤ 1 000), il coûte 30 (1 000 / 1 000 jetons au barème du socle, 5 et 25) :
    5 + 25 = 30, 985 + 30 = 1 015 → 15 au-delà du montant accepté, non facturés."""
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentir(db_session, u, e, 1000)
    _charge(db_session, u, e, "ba", 975)
    _charge(db_session, u, e, "architect", 10)
    _appel_marcus(u, e)
    assert transport == ["anthropic/claude-opus"]
    db_session.expire_all()
    tx = _derniere_charge_opus(db_session, e)
    assert (tx.tokens_input, tx.tokens_output) == (1000, 1000)     # les jetons réels restent au journal
    assert tx.credits_consumed == 15
    assert "15 crédits non facturés" in tx.note and "30 mesurés" in tx.note
    total = sum(x.credits_consumed for x in db_session.query(CreditTransaction).filter(
        CreditTransaction.execution_id == e.id, CreditTransaction.transaction_type == "charge"))
    assert total == 1000                                            # jamais au-delà du montant accepté
    assert db_session.query(CreditBalance).filter_by(user_id=u.id).one().used_credits == 15


def test_controle_negatif_dans_le_montant_tout_est_facture(db_session, socle, transport):
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentir(db_session, u, e, 2000)
    _charge(db_session, u, e, "ba", 975)
    _charge(db_session, u, e, "architect", 10)
    _appel_marcus(u, e)
    db_session.expire_all()
    tx = _derniere_charge_opus(db_session, e)
    assert tx.credits_consumed == 30 and "non facturés" not in (tx.note or "")


def test_controle_negatif_sans_consentement_accepte_rien_n_est_plafonne(db_session, socle):
    """Hors exécution consentie (appel plateforme, autre modèle) : le règlement ne change pas."""
    from app.services.credit_service import CreditService
    u = _compte(db_session)
    e = _execution(db_session, u)
    _charge(db_session, u, e, "ba", 5000)
    service = CreditService(db_session)
    res = service.reserve(u.id, OPUS, 1000, execution_id=e.id, opt_in=True, agent_type="architect")
    tx = service.settle(res.id, 1000, 1000, model=OPUS)
    assert tx.credits_consumed == 30


# ── 4. En-tête de la porte : la moyenne mesurée ────────────────────────────────

from tests.test_porte_uc_2_revue import bareme, olivia  # noqa: E402,F401 (fixtures)

#: Suite réellement facturée (rapport de la porte des cas d'usage, mesure du 20/12) :
#: Emma + Marcus + juge + WBS + Elena + autres experts.
SUITE_REELLE = {203: 7903,   # 23/12 : 639 + 2 514 + 580 + 1 385 + 2 167 + 618
                204: 6596}   # 677 + 2 377 + 462 + 1 033 + 1 566 + 481, sans la relance au WBS


@pytest.mark.parametrize("ex", [203, 204])
def test_l_entete_est_a_moins_de_5_pour_cent_de_la_suite_reelle(db_session, bareme, olivia, ex):
    """Avant : +32,1 % (200) et +29,6 % (201), Emma, Marcus et juge comptés au maximum."""
    from app.services import estimation_suite as es
    est = es.estimer(db_session, "team", REEL[ex]["uc"], opus=True)
    assert est.modeles["emma"] == OPUS and est.modeles["marcus"] == OPUS and est.modeles["juge"] == OPUS
    assert est.parts["coherence"] > 0 and est.modeles["coherence"] == OPUS
    # Ces exécutions précèdent la passe de cohérence (29/12) : elle est comptée à part.
    ecart = (est.credits - est.parts["coherence"] - SUITE_REELLE[ex]) / SUITE_REELLE[ex]
    assert abs(ecart) <= 0.05, (est.credits, est.parts)


@pytest.mark.parametrize("ex", [203, 204])
@pytest.mark.parametrize("agent", ["emma", "marcus", "juge"])
def test_l_entete_compte_emma_marcus_et_le_juge_a_la_moyenne(db_session, bareme, olivia, ex, agent):
    """Moyenne des deux exécutions (jetons cumulés / UC cumulés ; juge : moyenne des deux appels) :
    chaque part tombe ENTRE les deux mesures. S8 : l'ancienne tolérance de ±12 % valait pour la 200 et la
    201 ; Emma va de 8,4 à 11,3 crédits par UC entre la 203 et la 204 (une révision de plus)."""
    from app.services import estimation_suite as es
    uc = REEL[ex]["uc"]
    part = es.estimer(db_session, "team", uc, opus=True).parts[agent]
    mesures = [r[agent] * (1 if agent == "juge" else uc / r["uc"]) for r in REEL.values()]
    assert min(mesures) < part < max(mesures) and part not in mesures, (part, mesures)


def test_l_entete_reste_sous_le_montant_du_consentement(db_session, bareme, olivia):
    """L'en-tête (moyenne) ne dépasse jamais le montant proposé (plus haut ratio + réserve du juge)."""
    from app.services import estimation_suite as es
    for uc in (10, 65, 67, 82, 140):
        est = es.estimer(db_session, "team", uc, opus=True)
        consentement = (cos.part_second_temps(TARIF_OPUS, "emma", uc)
                        + cos.part_second_temps(TARIF_OPUS, "marcus", uc))
        assert est.parts["emma"] + est.parts["marcus"] <= consentement


def test_un_depassement_non_facture_previent_l_admin(db_session, socle, transport, monkeypatch):
    """23/12/2026 (Sam : « il ne faut pas que ça nous coûte une fortune ») : chaque crédit absorbé est
    signalé à l'admin, avec l'exécution et le montant."""
    from app.services import admin_alert_service
    alertes = []
    monkeypatch.setattr(admin_alert_service, "alerter_admin",
                        lambda sujet, corps, **k: alertes.append((sujet, corps, k)) or True)
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentir(db_session, u, e, 1000)
    _charge(db_session, u, e, "ba", 975)
    _charge(db_session, u, e, "architect", 10)
    _appel_marcus(u, e)
    (sujet, corps, k), = alertes
    assert "non factur" in sujet and "15" in corps and k.get("execution_id") == e.id


def test_la_passe_de_coherence_coupee_n_est_pas_comptee(monkeypatch):
    """205 (23 UC) : 476 crédits réels. Coupée, elle ne se paie pas ; comptée, elle couvre le réel."""
    assert 476 <= cos.part_coherence(TARIF_OPUS, 23) <= 490 and cos.part_coherence(TARIF_OPUS, 0) == 0
    monkeypatch.setenv("DH_PASSE_COHERENCE", "off")
    assert cos.part_coherence(TARIF_OPUS, 23) == 0
