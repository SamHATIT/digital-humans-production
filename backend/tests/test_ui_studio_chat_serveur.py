"""
Mission UI-S (05/12/2026) — ce que le studio en conversation lit et écrit côté serveur.

S2 — lignes d'activité réelles : `GET /api/studio/executions/{id}/activite` ne rend
que des événements enregistrés (appels LLM journalisés, livrables, transitions
d'état, progression en cours). Jamais le prompt : seulement son titre. Ce qui n'est
pas journalisé (recherches RAG) est déclaré non observable, pas inventé.

S7 — consentement dans le fil : `GET .../consommation-opus` lit le montant accepté
et la consommation mesurée ; `POST .../consentement-complementaire` trace un
supplément accepté ou une bascule sur Sonnet, sans modifier la ligne
`opus_consents` d'origine (immuable).

Cloisonnement : une exécution d'un autre compte rend 404, comme les routes du chat.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.main import app
from app.models.agent import Agent
from app.models.agent_deliverable import AgentDeliverable
from app.models.consentement_opus import ConsentementOpus
from app.models.credit import CreditTransaction
from app.models.execution import Execution, ExecutionStatus
from app.models.llm_interaction import LLMInteraction
from app.models.project import Project
from app.models.user import User
from app.utils.dependencies import get_current_user

OPUS = "claude-opus-5-5"
T0 = datetime(2026, 12, 5, 16, 4, tzinfo=timezone.utc)


def _compte(db):
    s = uuid.uuid4().hex[:8]
    u = User(email=f"uis-{s}@exemple.test", hashed_password="x", name=f"UI-S {s}",
             subscription_tier="pro")
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _execution(db, user, **kw):
    p = Project(user_id=user.id, name="Projet UI-S")
    db.add(p)
    db.commit()
    e = Execution(project_id=p.id, user_id=user.id, status=kw.pop("status", ExecutionStatus.RUNNING), **kw)
    db.add(e)
    db.commit()
    db.refresh(e)
    return e


@pytest.fixture
def connecte(client):
    etat = {}

    def _poser(user):
        etat["u"] = user
        app.dependency_overrides[get_current_user] = lambda: etat["u"]

    yield _poser
    app.dependency_overrides.pop(get_current_user, None)


# ---------------------------------------------------------------- S2 : activité


def _peupler_activite(db, e):
    db.add_all([
        LLMInteraction(execution_id=e.id, agent_id="olivia", agent_mode="generate_uc",
                       prompt="# USE CASE GENERATION — 2 BRs (BATCH)\nYou are **Olivia** secret-du-prompt",
                       response="réponse", model=OPUS, provider="anthropic/claude-opus",
                       tokens_input=1500, tokens_output=3800, execution_time_seconds=107.0,
                       success=True, created_at=T0 + timedelta(minutes=5)),
        LLMInteraction(execution_id=e.id, agent_id="marcus", agent_mode="patch",
                       prompt="\n\n# ARCHITECTURE PATCH — automation_design\nYou are **Marcus**",
                       response="r", model="claude-sonnet-5-5", provider="anthropic/claude-sonnet",
                       tokens_input=10, tokens_output=20, execution_time_seconds=46.0,
                       success=False, error_message="délai dépassé",
                       created_at=T0 + timedelta(minutes=50)),
        LLMInteraction(execution_id=e.id, agent_id="agent_inconnu", agent_mode="x",
                       prompt="sans titre", response="r", model="m", provider="p",
                       tokens_input=1, tokens_output=1, execution_time_seconds=1.0,
                       success=True, created_at=T0 + timedelta(minutes=51)),
    ])
    agent = Agent(name=f"ba-{uuid.uuid4().hex[:6]}", description="test")
    db.add(agent)
    db.commit()
    db.add(AgentDeliverable(execution_id=e.id, agent_id=agent.id, deliverable_type="ba_use_cases",
                            content="{}", created_at=T0 + timedelta(minutes=21)))
    db.commit()


def test_activite_rend_les_evenements_enregistres_sans_le_prompt(client, db_session, connecte):
    u = _compte(db_session)
    e = _execution(db_session, u, state_history=[
        {"at": "2026-12-05T16:04:02", "from": "queued", "to": "sds_phase1_running", "metadata": None},
    ], agent_execution_status={
        "architect": {"state": "running", "progress": 40, "message": "Patching automation_design",
                      "started_at": "2026-12-05T16:50:00+00:00"},
        "ba": {"state": "completed", "progress": 100, "message": "Generated 57 UCs"},
    })
    _peupler_activite(db_session, e)
    connecte(u)

    r = client.get(f"/api/studio/executions/{e.id}/activite")
    assert r.status_code == 200, r.text
    d = r.json()
    appels = [x for x in d["evenements"] if x["type"] == "appel"]
    assert [a["agent"] for a in appels] == ["ba", "architect", None]
    olivia = appels[0]
    assert olivia["agent_brut"] == "olivia"
    assert olivia["mode"] == "generate_uc"
    assert olivia["objet"] == "USE CASE GENERATION — 2 BRs (BATCH)"
    assert olivia["modele"] == OPUS
    assert olivia["jetons_entree"] == 1500 and olivia["jetons_sortie"] == 3800
    assert olivia["duree_s"] == 107.0
    # Début = fin − durée : la ligne est écrite à la fin de l'appel.
    assert olivia["fin"].startswith("2026-12-05T16:09:00")
    assert olivia["debut"].startswith("2026-12-05T16:07:13")
    assert appels[1]["succes"] is False and appels[1]["erreur"] == "délai dépassé"
    assert appels[1]["objet"] == "ARCHITECTURE PATCH — automation_design"
    # Agent inconnu : non deviné, valeur brute conservée.
    assert appels[2]["agent_brut"] == "agent_inconnu"
    # Le prompt ne sort jamais (contrôle négatif sur une chaîne qui n'y est que là).
    assert "secret-du-prompt" not in r.text
    assert "You are" not in r.text

    livrables = [x for x in d["evenements"] if x["type"] == "livrable"]
    assert livrables == [{"type": "livrable", "agent": "ba", "livrable": "ba_use_cases",
                          "at": livrables[0]["at"], "id": livrables[0]["id"]}]
    etats = [x for x in d["evenements"] if x["type"] == "etat"]
    assert etats[0]["vers"] == "sds_phase1_running"
    # Ordre chronologique global.
    ats = [x.get("fin") or x.get("at") for x in d["evenements"]]
    assert ats == sorted(ats)

    assert d["en_cours"] == [{"agent": "architect", "message": "Patching automation_design",
                              "progression": 40, "depuis": "2026-12-05T16:50:00+00:00"}]
    assert any("RAG" in n for n in d["non_observable"])


def test_activite_cloisonnee(client, db_session, connecte):
    proprio, autre = _compte(db_session), _compte(db_session)
    e = _execution(db_session, proprio)
    connecte(proprio)  # contrôle positif : sans lui, une route absente passerait ce test
    assert client.get(f"/api/studio/executions/{e.id}/activite").status_code == 200
    connecte(autre)
    assert client.get(f"/api/studio/executions/{e.id}/activite").status_code == 404
    assert client.get("/api/studio/executions/999999/activite").status_code == 404


# ---------------------------------------------------------------- S7 : consentement


def _consentement(db, u, e, acceptes=6720, decision="accepte"):
    db.add(ConsentementOpus(user_id=u.id, execution_id=e.id, model_name=OPUS, decision=decision,
                            credits_estimes=acceptes if decision == "accepte" else 0,
                            credits_presentes=6720, texte_version="gl22-v1-20261024"))
    db.commit()


def _charge(db, u, e, credits, modele=OPUS, type_="charge"):
    db.add(CreditTransaction(user_id=u.id, execution_id=e.id, project_id=e.project_id,
                             transaction_type=type_, model_used=modele,
                             credits_consumed=credits, tokens_input=0, tokens_output=0))
    db.commit()


def test_consommation_signale_l_approche_du_montant_accepte(client, db_session, connecte):
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentement(db_session, u, e)
    _charge(db_session, u, e, 5000)
    _charge(db_session, u, e, 884)
    _charge(db_session, u, e, 2554, modele="claude-sonnet-5-5")  # ne compte pas
    connecte(u)
    d = client.get(f"/api/studio/executions/{e.id}/consommation-opus").json()
    assert d["consentement"]["decision"] == "accepte"
    assert d["plafond"] == 6720
    assert d["consommes"] == 5884
    assert d["credits_par_appel"] == 960          # 6 720 présentés / 7 appels
    assert d["reste"] == 836
    # 5 884 + 960 > 6 720 : le prochain appel ne tiendrait pas à sa borne haute. 23/12/2026 (décision
    # de Sam) : plus d'alerte par anticipation ; le routeur met en pause si l'appel ne tient vraiment
    # pas (coût probable), et c'est la pause qui allume la carte. Avant : alerte, supplément de 1 920.
    assert d["alerte"] is False
    assert d["supplement_propose"] == 0
    assert d["complements"] == []


def test_consommation_sans_alerte_loin_du_plafond(client, db_session, connecte):
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentement(db_session, u, e)
    _charge(db_session, u, e, 1000)
    connecte(u)
    d = client.get(f"/api/studio/executions/{e.id}/consommation-opus").json()
    assert d["alerte"] is False and d["reste"] == 5720


def test_consommation_sans_consentement_le_dit(client, db_session, connecte):
    u = _compte(db_session)
    e = _execution(db_session, u)
    connecte(u)
    d = client.get(f"/api/studio/executions/{e.id}/consommation-opus").json()
    assert d["consentement"] is None and d["alerte"] is False


def test_supplement_accepte_trace_et_releve_le_plafond(client, db_session, connecte):
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentement(db_session, u, e)
    _charge(db_session, u, e, 5884)
    connecte(u)
    r = client.post(f"/api/studio/executions/{e.id}/consentement-complementaire",
                    json={"decision": "supplement_accepte", "credits_supplementaires": 1920,
                          "texte_version": "uis-s7-v1-20261205"})
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["decision"] == "supplement_accepte" and t["credits_supplementaires"] == 1920
    assert t["consommes_au_moment"] == 5884 and t["plafond_avant"] == 6720
    d = client.get(f"/api/studio/executions/{e.id}/consommation-opus").json()
    assert d["plafond"] == 8640 and d["alerte"] is False
    # La ligne d'origine n'est pas modifiée.
    origine = db_session.query(ConsentementOpus).filter_by(execution_id=e.id).one()
    db_session.refresh(origine)
    assert origine.credits_estimes == 6720


def test_bascule_sonnet_tracee_sans_credits(client, db_session, connecte):
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentement(db_session, u, e)
    connecte(u)
    r = client.post(f"/api/studio/executions/{e.id}/consentement-complementaire",
                    json={"decision": "bascule_sonnet", "credits_supplementaires": 0,
                          "texte_version": "uis-s7-v1-20261205"})
    assert r.status_code == 201, r.text
    d = client.get(f"/api/studio/executions/{e.id}/consommation-opus").json()
    assert d["bascule_sonnet"] is True and d["alerte"] is False and d["plafond"] == 6720


@pytest.mark.parametrize("corps, code", [
    ({"decision": "peut-etre", "credits_supplementaires": 10, "texte_version": "v"}, 422),
    ({"decision": "supplement_accepte", "credits_supplementaires": 0, "texte_version": "v"}, 422),
    ({"decision": "supplement_accepte", "credits_supplementaires": -5, "texte_version": "v"}, 422),
    ({"decision": "bascule_sonnet", "credits_supplementaires": 100, "texte_version": "v"}, 422),
])
def test_valeurs_inconnues_refusees(client, db_session, connecte, corps, code):
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentement(db_session, u, e)
    connecte(u)
    r = client.post(f"/api/studio/executions/{e.id}/consentement-complementaire", json=corps)
    assert r.status_code == code, r.text


def test_complement_refuse_sans_consentement_accepte(client, db_session, connecte):
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentement(db_session, u, e, decision="refuse")
    connecte(u)
    r = client.post(f"/api/studio/executions/{e.id}/consentement-complementaire",
                    json={"decision": "supplement_accepte", "credits_supplementaires": 960,
                          "texte_version": "v"})
    assert r.status_code == 409, r.text


def test_consentement_cloisonne(client, db_session, connecte):
    proprio, autre = _compte(db_session), _compte(db_session)
    e = _execution(db_session, proprio)
    _consentement(db_session, proprio, e)
    connecte(proprio)  # contrôle positif
    assert client.get(f"/api/studio/executions/{e.id}/consommation-opus").status_code == 200
    connecte(autre)
    assert client.get(f"/api/studio/executions/{e.id}/consommation-opus").status_code == 404
    r = client.post(f"/api/studio/executions/{e.id}/consentement-complementaire",
                    json={"decision": "bascule_sonnet", "credits_supplementaires": 0, "texte_version": "v"})
    assert r.status_code == 404


def test_alerte_quand_le_prochain_appel_ne_tient_plus_meme_sous_80_pour_cent(client, db_session, connecte):
    """Contrôle discriminant : 2 300 / 3 000 = 76,7 % (< 80 %), mais 2 300 + 960 > 3 000."""
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentement(db_session, u, e, acceptes=3000)
    _charge(db_session, u, e, 2300)
    connecte(u)
    d = client.get(f"/api/studio/executions/{e.id}/consommation-opus").json()
    assert d["ratio"] < 0.8
    assert d["alerte"] is False      # 23/12/2026 : plus d'anticipation (avant : True)


def test_table_des_complements_absente_le_dit_sans_planter(client, db_session, connecte):
    """Base où la migration 030s n'est pas appliquée (cas mesuré sur dh_ui_db le
    05/12) : la lecture rend la consommation et dit que les compléments sont
    indisponibles ; l'écriture est refusée en 503 avec le motif. Jamais de 500."""
    from app.models.consentement_opus_complement import ConsentementOpusComplement
    from app.services import studio_consentement

    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentement(db_session, u, e)
    _charge(db_session, u, e, 5884)
    connecte(u)
    ConsentementOpusComplement.__table__.drop(db_session.get_bind())
    studio_consentement.table_complements_presente.cache_clear()
    try:
        r = client.get(f"/api/studio/executions/{e.id}/consommation-opus")
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["consommes"] == 5884 and d["alerte"] is False   # 23/12 : plus d'anticipation
        assert d["complements"] is None
        assert "030s" in d["complements_indisponibles"]
        r = client.post(f"/api/studio/executions/{e.id}/consentement-complementaire",
                        json={"decision": "bascule_sonnet", "credits_supplementaires": 0, "texte_version": "v"})
        assert r.status_code == 503, r.text
        assert "030s" in r.json()["detail"]
    finally:
        ConsentementOpusComplement.__table__.create(db_session.get_bind())
        studio_consentement.table_complements_presente.cache_clear()
