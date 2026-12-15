"""Barème aligné (14/12/2026), point 8 : réserve du juge de qualité dans le montant Opus.

Décision de Sam (14/12, 14 h 19) : la part du juge est réservée dans le montant Opus proposé au
client, pour qu'il juge toujours avec Opus sans faire tomber les autres appels au plafond. Le juge
consomme sur cette réserve ; les autres appels Opus ne l'entament pas. Si la réserve ne suffit pas,
le repli Sonnet reste annoncé, comme aujourd'hui.

Cas de la 199 (rapport des correctifs Arvelle, point 1, lu en base et calculé) : plafond Opus
accepté 18 489 crédits, Opus consommé avant le juge 16 180, reste 2 309 ; estimation du juge par
le routeur ≈ 3 228 crédits (SDS de 971 k caractères, ancien barème 5 / 25). Sans réserve, le juge
part sur Sonnet. Ces tests reprennent ces chiffres, à l'ancien barème (5 / 25, celui de la 199 :
la fixture `socle` des tests Arvelle) — le mécanisme ne dépend pas du barème.

Aucun appel réseau : client Anthropic remplacé (fixture `client` des tests Arvelle).
"""
from __future__ import annotations

import pytest

from app.models.consentement_opus import ConsentementOpus
from app.models.credit import CreditTransaction, ModelPricing
from app.models.execution import Execution
from app.services import consentement_opus_service as consentement
from app.services import porte_qualite_sds
from app.services.llm_router_service import LLMRouterService
from tests.test_arvelle_1_juge_routeur import (  # noqa: F401 (fixtures)
    OPUS, SONNET, _execution, client, socle)

PLAFOND_199 = 18_489
OPUS_AVANT_JUGE_199 = 16_180
SDS_199 = "a" * 971_000          # taille du texte évalué par le juge sur la 199


def _reserve(tarif):
    return consentement.credits_estimes_appel(
        tarif, porte_qualite_sds.MAX_TOKENS,
        len(porte_qualite_sds.GRILLE) + consentement.CARACTERES_SDS_RESERVE_JUGE)


def _consentir(db_session, u, e, plafond, reserve):
    db_session.add(ConsentementOpus(user_id=u.id, execution_id=e.id, model_name=OPUS,
                                    decision="accepte", credits_estimes=plafond,
                                    credits_presentes=plafond, credits_reserve_juge=reserve,
                                    texte_version="test"))
    db_session.commit()


def _debits_autres(db_session, u, e, credits, agent="architect"):
    """Opus consommé par les autres agents avant le juge (une charge réglée)."""
    db_session.add(CreditTransaction(user_id=u.id, transaction_type="charge", model_used=OPUS,
                                     tokens_input=1, tokens_output=1, credits_consumed=credits,
                                     execution_id=e.id, agent_type=agent))
    db_session.commit()


def _estimation_juge(db_session, sds=SDS_199):
    tarif = db_session.get(ModelPricing, OPUS)
    return consentement.credits_estimes_appel(
        tarif, porte_qualite_sds.MAX_TOKENS, len(porte_qualite_sds.GRILLE + porte_qualite_sds.sds_en_texte(sds)))


@pytest.fixture
def porte_active(monkeypatch):
    monkeypatch.setenv("DH_PORTE_QUALITE", "on")


# ─────────────────────────────────────────────────────────────────────────────
# Estimation proposée au consentement (GL-22)
# ─────────────────────────────────────────────────────────────────────────────


def test_l_estimation_proposee_inclut_la_reserve_du_juge(db_session, socle, client, porte_active):
    est = consentement.estimer(db_session, "pro", router=LLMRouterService(profile="cloud"))
    tarif = db_session.get(ModelPricing, OPUS)
    assert est.requis and est.modele == OPUS
    # 15/12/2026 (consentement en deux temps, décision de Sam) : la réserve du juge est annoncée au
    # lancement et proposée au second temps, après Olivia (tests/test_deux_temps_1_consentement.py).
    assert est.reserve_juge_second_temps == _reserve(tarif) > 0
    assert est.credits_reserve_juge == 0
    # La réserve couvre l'estimation que le routeur fera du juge sur un SDS de la taille de la 199.
    assert est.reserve_juge_second_temps >= _estimation_juge(db_session)


def test_controle_negatif_porte_coupee_aucune_reserve(db_session, socle, client, monkeypatch):
    monkeypatch.setenv("DH_PORTE_QUALITE", "off")
    est = consentement.estimer(db_session, "pro", router=LLMRouterService(profile="cloud"))
    assert est.reserve_juge_second_temps == 0 and est.credits_reserve_juge == 0
    assert est.requis and est.credits_par_uc > 0


def test_controle_negatif_juge_sur_un_modele_sans_opt_in_aucune_reserve(
        db_session, socle, client, porte_active, monkeypatch):
    monkeypatch.setenv("DH_PORTE_QUALITE_MODELE", SONNET)
    est = consentement.estimer(db_session, "pro", router=LLMRouterService(profile="cloud"))
    assert est.reserve_juge_second_temps == 0 and est.credits_reserve_juge == 0


def test_la_decision_acceptee_trace_la_reserve(db_session, socle, client, porte_active):
    u, _p, e = _execution(db_session)
    est = consentement.estimer(db_session, "pro", router=LLMRouterService(profile="cloud"))
    ligne = consentement.enregistrer_decision(db_session, u.id, e.id, est, "accepte")
    db_session.commit()
    assert (ligne.credits_estimes, ligne.credits_reserve_juge) == (est.credits_estimes,
                                                                   est.credits_reserve_juge)


# ─────────────────────────────────────────────────────────────────────────────
# Cas de la 199 : le juge consomme sur sa réserve
# ─────────────────────────────────────────────────────────────────────────────


def test_cas_199_avec_la_reserve_le_juge_juge_avec_opus(db_session, socle, client, porte_active):
    u, p, e = _execution(db_session)
    reserve = _reserve(db_session.get(ModelPricing, OPUS))
    _consentir(db_session, u, e, PLAFOND_199 + reserve, reserve)
    _debits_autres(db_session, u, e, OPUS_AVANT_JUGE_199)
    assert _estimation_juge(db_session) > PLAFOND_199 - OPUS_AVANT_JUGE_199   # 2 309 ne suffisaient pas

    revue = porte_qualite_sds.evaluer_sds(SDS_199, execution_id=e.id, project_id=p.id, user_id=u.id)

    assert client.appels[0]["model"] == OPUS
    assert (revue["modele"], revue["avis_repli"]) == (OPUS, None)
    db_session.expire_all()
    assert (db_session.get(Execution, e.id).degraded or []) == []
    charge = (db_session.query(CreditTransaction)
              .filter_by(execution_id=e.id, agent_type="juge_qualite", transaction_type="charge").one())
    assert (charge.model_used, charge.credits_consumed) == (OPUS, 750)


def test_controle_negatif_les_autres_appels_n_entament_pas_la_reserve(db_session, socle, client):
    """Même situation : 2 309 + réserve restent au total, mais un appel de Marcus estimé à 2 500
    dépasse la part des autres (18 489) → plafond, alors qu'il tiendrait dans le total."""
    u, _p, e = _execution(db_session)
    reserve = 3300
    _consentir(db_session, u, e, PLAFOND_199 + reserve, reserve)
    _debits_autres(db_session, u, e, OPUS_AVANT_JUGE_199)
    autorise, code, motif = consentement.verifier_pour_appel(
        db_session, u.id, e.id, OPUS, 2500, agent_type="architect")
    assert (autorise, code) == (False, "plafond")
    assert "réservés au juge de qualité" in motif
    # … et le juge, lui, passe avec la même estimation.
    assert consentement.verifier_pour_appel(
        db_session, u.id, e.id, OPUS, 2500, agent_type="juge_qualite")[0] is True


def test_controle_negatif_reserve_insuffisante_le_repli_sonnet_reste_annonce(
        db_session, socle, client, porte_active):
    u, p, e = _execution(db_session)
    _consentir(db_session, u, e, PLAFOND_199 + 100, 100)
    _debits_autres(db_session, u, e, OPUS_AVANT_JUGE_199)

    revue = porte_qualite_sds.evaluer_sds(SDS_199, execution_id=e.id, project_id=p.id, user_id=u.id)

    assert client.appels[0]["model"] == SONNET
    assert revue["modele_demande"] == OPUS and "montant accepté atteint" in revue["avis_repli"]
    db_session.expire_all()
    assert "opus_repli_sonnet" in [d.get("motif") for d in (db_session.get(Execution, e.id).degraded or [])]


def test_le_total_ne_depasse_jamais_le_plafond(db_session, socle, client):
    """Le juge a pris plus que sa réserve (sur ce que les autres avaient laissé) : les autres appels
    ne tiennent plus que dans `plafond − consommé par le juge`."""
    u, _p, e = _execution(db_session)
    _consentir(db_session, u, e, 10_000, 1_000)
    _debits_autres(db_session, u, e, 3_000, agent="juge_qualite")
    _debits_autres(db_session, u, e, 6_000)
    # Autres : 6 000 + 1 001 > 10 000 − max(1 000, 3 000) = 7 000.
    assert consentement.verifier_pour_appel(db_session, u.id, e.id, OPUS, 1001, agent_type="architect")[1] \
        == "plafond"
    assert consentement.verifier_pour_appel(db_session, u.id, e.id, OPUS, 1000, agent_type="architect")[0]


def test_controle_negatif_consentement_sans_reserve_comportement_inchange(db_session, socle, client):
    """Consentements d'avant (réserve 0) : un seul montant pour tous, comme avant le 14/12."""
    u, _p, e = _execution(db_session)
    _consentir(db_session, u, e, PLAFOND_199, 0)
    _debits_autres(db_session, u, e, OPUS_AVANT_JUGE_199)
    assert consentement.verifier_pour_appel(db_session, u.id, e.id, OPUS, 2309, agent_type="architect")[0]
    assert consentement.verifier_pour_appel(db_session, u.id, e.id, OPUS, 2310,
                                            agent_type="juge_qualite")[1] == "plafond"
