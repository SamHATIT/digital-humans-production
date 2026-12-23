"""Carte de consentement : pas de rallonge proposée par anticipation une fois Sophie et Olivia finies.

Constat (exécution 203, dh_ui_db, lecture seule, 23/12/2026) : à la porte des cas d'usage, 1 178 crédits
consommés sur 1 403 acceptés (84 %), aucune pause en cours ; la carte proposait un supplément de 400, que
le client a accepté à 10 h 47 min 12 s, 22 s avant de valider la porte et son second temps (5 704).
Cause : `lire_consommation` allume l'alerte dès 80 % du montant (SEUIL_ALERTE) pour anticiper le plafond.
En deux temps, une fois le premier temps fini (Sophie et Olivia), tous les appels Opus suivants attendent le
second temps : l'anticipation n'a plus d'objet et fait payer d'avance un supplément inutile.
Correctif : pas d'alerte d'anticipation tant que le second temps attend (attendu ou proposé) et que le
premier temps est fini. Une vraie pause au plafond (fusion d'Olivia à la porte, par exemple) l'allume
toujours, et le second temps proposé reste présenté.
"""
from __future__ import annotations

import pytest

from app.models.consentement_opus import ConsentementOpus
from app.models.credit import CreditTransaction
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.services.studio_consentement import lire_consommation

OPUS = "claude-opus-5-6"


@pytest.fixture
def execution_203(db_session):
    user = User(email="porte-203@example.test", hashed_password="x", name="Porte", subscription_tier="team")
    db_session.add(user)
    db_session.commit()
    projet = Project(user_id=user.id, name="Pipeline Tuner")
    db_session.add(projet)
    db_session.commit()
    e = Execution(project_id=projet.id, user_id=user.id, status=ExecutionStatus.WAITING_USE_CASE_VALIDATION,
                  selected_agents=["pm", "ba"], agent_execution_status={}, last_completed_phase="phase2_ba")
    db_session.add(e)
    db_session.commit()
    db_session.add(ConsentementOpus(user_id=user.id, execution_id=e.id, model_name=OPUS, decision="accepte",
                                    credits_estimes=1403, credits_presentes=1403,
                                    texte_version="gl22-v4-20261215", deux_temps=True))
    for agent, credits in (("pm", 108), ("ba", 1070)):
        db_session.add(CreditTransaction(user_id=user.id, execution_id=e.id, transaction_type="charge",
                                         model_used=OPUS, credits_consumed=credits, agent_type=agent))
    db_session.commit()
    return {"db": db_session, "execution": e}


def test_a_la_porte_pas_de_rallonge_par_anticipation(execution_203):
    etat = lire_consommation(execution_203["db"], execution_203["execution"].id)
    assert etat["consommes"] == 1178 and etat["plafond"] == 1403
    assert etat["second_temps"]["statut"] == "attendu"
    assert etat["alerte"] is False, etat


def test_controle_negatif_pendant_olivia_l_anticipation_reste(execution_203):
    """Olivia pas finie : ses appels suivants comptent sur le premier temps, l'alerte à 84 % reste."""
    e = execution_203["execution"]
    e.last_completed_phase = "phase1_pm"
    e.status = ExecutionStatus.RUNNING
    execution_203["db"].commit()
    etat = lire_consommation(execution_203["db"], e.id)
    assert etat["alerte"] is True and etat["supplement_propose"] > 0


def test_controle_negatif_une_vraie_pause_allume_toujours_la_carte(execution_203, monkeypatch):
    """Une pause au plafond (ex. fusion rédigée par Olivia pendant la porte) : la carte s'allume."""
    from app.services import studio_consentement as sc
    monkeypatch.setattr(sc, "_pause_en_cours", lambda db, i: {"estimation_appel": 300, "agent": "ba"})
    etat = lire_consommation(execution_203["db"], execution_203["execution"].id)
    assert etat["alerte"] is True and etat["supplement_propose"] >= 1178 + 300 - 1403
