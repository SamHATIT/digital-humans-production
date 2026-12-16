"""Mission WBS reprise (16/12/2026), §3 — le plafond Opus ne compte plus les réservations au max_tokens.

Constat (exécution 200, grand livre `credit_transactions` et marque `degraded`, lecture seule) :
pause « plafond » d'Olivia à 13:42:36 avec `consommes = 1234` sur 1 403, appel suivant estimé 192 ;
le grand livre final ne donne que 1 044 crédits Opus pour Sophie et Olivia. À 13:42:36, les lignes
775 à 783 étaient réglées (101 + 557 = 658 crédits mesurés) et les lignes 784, 785, 786 (créées à
13:41:45, 13:42:23 et 13:42:24, réglées après 13:42:36 d'après `llm_interactions` 2604 à 2606)
étaient des réservations à `max_tokens=16000`, soit 192 crédits chacune : 658 + 3 × 192 = 1 234.
Les trois appels ont coûté 88, 58 et 70 : la consommation réelle était de 874.

Correctif : le plafond compare le consommé RÉGLÉ, plus chaque appel EN VOL compté au plus fort coût
mesuré d'un appel réglé du même agent sur ce modèle dans cette exécution (jamais plus que sa
réservation ; sa réservation s'il n'y a encore aucune mesure), plus l'estimation de l'appel
demandé, au montant accepté. Même compte pour la carte et la pause (`lire_consommation`).
"""
from __future__ import annotations

import pytest

from app.models.consentement_opus import ConsentementOpus
from app.models.credit import CreditTransaction
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.services.consentement_opus_service import verifier_pour_appel

OPUS = "claude-opus-5-5"
#: Lignes 775 à 783 de la 200, réglées à 13:42:36 (pm puis ba).
REGLEES_200 = [("pm", 101), ("ba", 70), ("ba", 58), ("ba", 66), ("ba", 79), ("ba", 72), ("ba", 77),
               ("ba", 60), ("ba", 75)]
RESERVATION_16000 = 192


@pytest.fixture
def execution_200(db_session):
    user = User(email="plafond-200@example.test", hashed_password="x", name="Plafond", subscription_tier="team")
    db_session.add(user)
    db_session.commit()
    project = Project(user_id=user.id, name="Plafond 200")
    db_session.add(project)
    db_session.commit()
    e = Execution(project_id=project.id, user_id=user.id, status=ExecutionStatus.RUNNING,
                  selected_agents=["pm", "ba"], agent_execution_status={})
    db_session.add(e)
    db_session.commit()
    db_session.add(ConsentementOpus(user_id=user.id, execution_id=e.id, model_name=OPUS, decision="accepte",
                                    credits_estimes=1403, credits_presentes=1403,
                                    texte_version="gl22-v4-20261215", deux_temps=True))
    db_session.commit()
    return {"db": db_session, "user": user, "execution": e}


def _ligne(ctx, agent, credits, type_="charge"):
    ctx["db"].add(CreditTransaction(user_id=ctx["user"].id, transaction_type=type_, model_used=OPUS,
                                    credits_consumed=credits, execution_id=ctx["execution"].id,
                                    agent_type=agent, note="test"))
    ctx["db"].commit()


def _verifier(ctx, estimation=RESERVATION_16000, agent="ba"):
    return verifier_pour_appel(ctx["db"], ctx["user"].id, ctx["execution"].id, OPUS, estimation, agent_type=agent)


def _etat_13h42(ctx):
    for agent, c in REGLEES_200:
        _ligne(ctx, agent, c)
    for _ in range(3):
        _ligne(ctx, "ba", RESERVATION_16000, "reservation")


def test_200_reservations_paralleles_d_olivia_ne_mettent_plus_en_pause(execution_200):
    """Le cas de la 200 : les réservations dépassent le plafond, pas la consommation."""
    _etat_13h42(execution_200)
    autorise, code, motif = _verifier(execution_200)
    assert (autorise, code) == (True, "accepte"), motif


def test_200_la_carte_et_la_pause_comptent_pareil(execution_200):
    from app.services.studio_consentement import lire_consommation
    _etat_13h42(execution_200)
    etat = lire_consommation(execution_200["db"], execution_200["execution"].id)
    # 658 réglés + 3 appels en vol au plus fort coût mesuré d'Olivia (79), pas à 192
    assert etat["consommes"] == 658 + 3 * 79


def test_controle_negatif_une_consommation_reelle_qui_depasse_met_en_pause(execution_200):
    for agent, c in REGLEES_200:
        _ligne(execution_200, agent, c)
    for c in (90, 88, 85, 80, 79, 75, 70):   # sept appels réglés de plus : 658 + 567 = 1 225
        _ligne(execution_200, "ba", c)
    autorise, code, motif = _verifier(execution_200)   # 1 225 + 192 > 1 403
    assert (autorise, code) == (False, "plafond"), motif
    assert "1225 crédits consommés" in motif


def test_controle_negatif_sans_mesure_la_reservation_compte_entiere(execution_200):
    """Aucun appel d'Olivia réglé : rien ne permet d'estimer ses appels en vol, ils comptent à leur
    réservation (prudent)."""
    _ligne(execution_200, "pm", 101)
    for _ in range(6):
        _ligne(execution_200, "ba", RESERVATION_16000, "reservation")
    autorise, code, _m = _verifier(execution_200)   # 101 + 6 × 192 + 192 = 1 445 > 1 403
    assert (autorise, code) == (False, "plafond")
