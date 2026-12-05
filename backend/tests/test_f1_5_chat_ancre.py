"""Mission F1 — F1.5 : chat ancré pour tous les agents.

Constat de l'essai du 05/12 : pendant l'architecture, à la question « pas de souci
majeur ? », Emma a répondu un état inventé. Son prompt de chat ne contenait que son
profil et l'historique : ni l'état de l'exécution, ni le contexte du projet. Seuls
Sophie et Marcus, et seulement avec l'interrupteur OpenUI, recevaient un contexte.

Vérifié sur le prompt RÉELLEMENT reçu par `generate_llm_response` :
- tous les agents reçoivent l'état réel lu en base, les faits du registre et la
  consigne « je ne sais pas », interrupteur coupé comme activé ;
- l'état décrit ce qui est en base, rien d'autre (contrôle sur des valeurs
  posées par le test).
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from app.services import contexte_projet_chat as cpc
from tests.test_ui_lot_b_openui_chat import _LLM, _authentifier, _tenant  # noqa: F401
from tests.test_ui_lot_b_openui_chat import interrupteur, journal_llm  # noqa: F401

QUESTION = "pas de souci majeur ?"
TOUS = ["sophie", "olivia", "emma", "marcus", "diego", "zara", "raj", "elena", "jordan", "aisha", "lucas"]


def _en_architecture(db, t):
    ex = t["execution"]
    ex.execution_state = "sds_phase3_running"
    ex.current_agent = "architect"
    ex.progress = 74
    ex.last_completed_phase = "phase2_5"
    ex.agent_execution_status = {
        "research_analyst": {"state": "completed", "progress": 92, "message": "Couverture 74.8 %"},
        "architect": {"state": "running", "progress": 74, "message": "Creating work breakdown..."},
        "qa": {"state": "waiting", "progress": 0, "message": ""},
    }
    ex.degraded = [{"motif": "expert_failed", "detail": "MARQUEUR_DEGRADATION_REELLE", "at": "2026-12-05T17:00:00"}]
    db.commit()


def _systeme(client, t, agent_id, message=QUESTION):
    llm = _LLM("Réponse.")
    with patch("app.services.llm_service.generate_llm_response", llm), \
            patch("app.services.change_request_service.generate_llm_response",
                  _LLM('{"is_change_request": false}')):
        r = client.post(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat",
                        json={"message": message, "agent_id": agent_id})
    assert r.status_code == 200, r.text
    appel = llm.appels[0]
    return appel.get("system_prompt", "") + "\n" + (appel.get("system_prompt_variable") or "")


def test_emma_pendant_l_architecture_recoit_l_etat_reel(client, db_session, interrupteur):
    t = _tenant(db_session, "f15emma")
    _authentifier(t["user"])
    _en_architecture(db_session, t)
    s = _systeme(client, t, "emma")
    assert cpc.ENTETE_ETAT in s
    assert "sds_phase3_running" in s
    assert "architect" in s and "Creating work breakdown..." in s
    assert "Couverture 74.8 %" in s, "le statut réel d'Emma elle-même"
    assert "MARQUEUR_DEGRADATION_REELLE" in s, "les dégradations tracées sont montrées"
    assert cpc.CONSIGNE_JE_NE_SAIS_PAS in s


def test_sans_degradation_l_etat_le_dit(client, db_session, interrupteur):
    t = _tenant(db_session, "f15vide")
    _authentifier(t["user"])
    s = _systeme(client, t, "emma")
    assert cpc.AUCUNE_DEGRADATION in s


@pytest.mark.parametrize("agent_id", TOUS)
def test_tous_les_agents_sont_ancres(client, db_session, interrupteur, agent_id):
    t = _tenant(db_session, f"f15{agent_id}")
    _authentifier(t["user"])
    _en_architecture(db_session, t)
    s = _systeme(client, t, agent_id)
    assert cpc.ENTETE_ETAT in s and cpc.CONSIGNE_JE_NE_SAIS_PAS in s


@pytest.mark.parametrize("agent_id", ["sophie", "marcus", "emma"])
def test_interrupteur_active_meme_ancrage(client, db_session, interrupteur, agent_id, monkeypatch):
    from app.services import openui_chat
    interrupteur("1")
    monkeypatch.setattr(openui_chat, "verifier_validateur", lambda: None)
    t = _tenant(db_session, f"f15on{agent_id}")
    _authentifier(t["user"])
    _en_architecture(db_session, t)
    s = _systeme(client, t, agent_id)
    assert cpc.ENTETE_ETAT in s and cpc.CONSIGNE_JE_NE_SAIS_PAS in s


def test_l_etat_vient_de_la_base_pas_d_une_constante(db_session):
    t = _tenant(db_session, "f15base")
    _en_architecture(db_session, t)
    texte = cpc.construire(db_session, t["project"], t["execution"].id, "emma").texte
    assert "sds_phase3_running" in texte
    t["execution"].execution_state = "sds_phase4_running"
    db_session.commit()
    texte = cpc.construire(db_session, t["project"], t["execution"].id, "emma").texte
    assert "sds_phase4_running" in texte and "sds_phase3_running" not in texte


def test_le_chat_recoit_les_faits_du_registre_avec_les_retours_client(db_session):
    from tests.f1_donnees import charger_exec196
    from app.models.project import Project
    data = charger_exec196(db_session)
    projet = db_session.query(Project).filter(Project.id == data["executions"][0]["project_id"]).first()
    texte = cpc.construire(db_session, projet, 196, "emma").texte
    assert "AD-06" in texte
    assert "Offer_Priority__mdt" in texte and "Client feedback" in texte


def test_emma_recoit_le_rapport_de_couverture_reel(db_session):
    """Rejeu Bolt du 05/12 : sans ce rapport, Emma inventait des manques de couverture."""
    from tests.f1_donnees import charger_exec196
    from app.models.project import Project
    data = charger_exec196(db_session)
    projet = db_session.query(Project).filter(Project.id == data["executions"][0]["project_id"]).first()
    texte = cpc.construire(db_session, projet, 196, "emma").texte
    assert "livrable 1223" in texte and "74.8" in texte and "NEEDS_REVISION" in texte
    assert "GAP-001" in texte
