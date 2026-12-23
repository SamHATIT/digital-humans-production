"""Mission porte des cas d'usage (20/12/2026) — routes, décision de la porte, second temps, chat, carte.

- « Valider les cas d'usage » est la vraie décision de la porte (`/resume`, action
  `approve_use_cases`) : refus nommés (fusion en attente, exigences sans UC non confirmées, second
  temps sans réponse), décision tracée, reprise à Emma (`phase2_5`) ;
- BR sans UC : décision prise — **confirmation explicite** (409 `brs_sans_cas`, puis
  `confirmer_brs_sans_cas: true`), tracée dans la décision ;
- second temps intégré à la porte : montant calculé sur la liste finale ; refus → Sonnet, annoncé en
  nommant les agents ; Emma part ensuite sans pause ;
- carte de bascule du premier temps : les agents qui basculent sont nommés ; le juge bascule aussi ;
- chat d'Olivia pendant la porte : proposition structurée (pas de demande de changement), acceptée
  → la liste change, refusée → rien ; un message ordinaire ne modifie jamais la liste.
"""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from app.main import app
from app.models.consentement_opus_complement import ConsentementOpusComplement
from app.models.execution import Execution, ExecutionStatus
from app.models.project_conversation import ProjectConversation
from app.services import consentement_opus_service as cos
from app.services import revue_cas_usage as rcu
from app.utils.dependencies import get_current_user, get_current_user_from_token_or_header
from tests.test_porte_uc_2_revue import CAS_FUSIONNE, _ids_lus, _monter, bareme, olivia  # noqa: F401
from tests.test_ui_lot_b_openui_chat import _LLM

BASE = "/api/pm-orchestrator/execute/{eid}"


@pytest.fixture
def connecte():
    etat = {}

    async def _moi():
        return etat["user"]
    app.dependency_overrides[get_current_user] = _moi
    app.dependency_overrides[get_current_user_from_token_or_header] = _moi
    yield etat
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_current_user_from_token_or_header, None)


@pytest.fixture
def enfiles(monkeypatch):
    calls = []

    class _Job:
        job_id = "test-job"

    class _Pool:
        async def enqueue_job(self, name, *a, **kw):
            calls.append((name, kw))
            return _Job()

        async def get(self, *a, **kw):
            return None

    async def _pool():
        return _Pool()
    monkeypatch.setattr("app.api.routes.orchestrator.execution_routes.get_redis_pool", _pool, raising=False)

    async def _file(pool, execution):
        return None
    monkeypatch.setattr("app.api.routes.orchestrator.execution_routes.file_de_reprise", _file, raising=False)
    return calls


def _execution(db, connecte):
    from app.models.user import User
    e = _monter(db)
    connecte["user"] = db.get(User, e.user_id)
    return e


def _url(e, suffixe=""):
    return BASE.format(eid=e.id) + suffixe


# ── Gestes par les routes ──────────────────────────────────────────────────────

def test_revue_et_retrait_par_les_routes(client, db_session, bareme, olivia, connecte):
    e = _execution(db_session, connecte)
    r = client.get(_url(e, "/revue-cas-usage"))
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["porte_ouverte"] and corps["uc_retenus"] == 6
    avant = corps["estimation"]["retenue"]["credits"]
    r = client.post(_url(e, "/revue-cas-usage/retirer"), json={"ids": ["UC-002-02"]})
    assert r.status_code == 200, r.text
    assert r.json()["uc_retenus"] == 5 and r.json()["estimation"]["retenue"]["credits"] < avant
    assert client.post(_url(e, "/revue-cas-usage/retirer"), json={"ids": ["UC-999-01"]}).status_code == 404
    r = client.post(_url(e, "/revue-cas-usage/commentaires"), json={"id": "UC-001-01", "texte": "  "})
    assert r.status_code == 422
    e.status = ExecutionStatus.RUNNING
    db_session.commit()
    assert client.post(_url(e, "/revue-cas-usage/retirer"), json={"ids": ["UC-001-01"]}).status_code == 409


# ── La décision de la porte ────────────────────────────────────────────────────

def test_valider_reprend_a_emma_et_trace_la_decision(client, db_session, bareme, olivia, connecte, enfiles):
    e = _execution(db_session, connecte)
    client.post(_url(e, "/revue-cas-usage/retirer"), json={"ids": ["UC-002-02"]})
    assert client.post(_url(e, "/resume"), json={}).status_code == 400            # action requise
    r = client.post(_url(e, "/resume"), json={"action": "approve_use_cases"})
    assert r.status_code == 202, r.text
    assert enfiles and enfiles[0][0] == "execute_sds_task" and enfiles[0][1]["resume_from"] == "phase2_5"
    db_session.expire_all()
    ex = db_session.get(Execution, e.id)
    assert ex.status == ExecutionStatus.RUNNING and ex.pending_validation is None
    d = ex.validation_history[-1]
    assert d["gate"] == "after_use_cases" and d["approved"] is True
    assert d["uc_initiaux"] == 6 and d["uc_retenus"] == 5 and d["brs_sans_cas_confirmees"] == []
    assert rcu.porte_approuvee(ex) and not rcu.attente_due(ex)


def test_exigence_sans_cas_confirmation_explicite(client, db_session, bareme, olivia, connecte, enfiles):
    e = _execution(db_session, connecte)
    client.post(_url(e, "/revue-cas-usage/retirer"), json={"ids": ["UC-003-01"]})
    r = client.post(_url(e, "/resume"), json={"action": "approve_use_cases"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "brs_sans_cas"
    assert [b["id"] for b in r.json()["detail"]["brs"]] == ["BR-003"]
    assert enfiles == []                                                          # rien n'est parti
    r = client.post(_url(e, "/resume"), json={"action": "approve_use_cases", "confirmer_brs_sans_cas": True})
    assert r.status_code == 202, r.text
    db_session.expire_all()
    assert db_session.get(Execution, e.id).validation_history[-1]["brs_sans_cas_confirmees"] == ["BR-003"]


def test_fusion_en_attente_bloque_la_validation_puis_refus(client, db_session, bareme, olivia, connecte, enfiles):
    e = _execution(db_session, connecte)
    olivia["reponse"] = {"cas": CAS_FUSIONNE}
    r = client.post(_url(e, "/revue-cas-usage/fusion"), json={"ids": ["UC-001-01", "UC-001-02"]})
    assert r.status_code == 200, r.text
    assert r.json()["fusion_en_attente"]["id_prevu"] == "UC-001-04" and r.json()["uc_retenus"] == 6
    r = client.post(_url(e, "/resume"), json={"action": "approve_use_cases"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "fusion_en_attente"
    r = client.post(_url(e, "/revue-cas-usage/fusion/decision"), json={"decision": "refuser"})
    assert r.status_code == 200 and r.json()["uc_retenus"] == 6 and r.json()["fusion_en_attente"] is None


# ── Second temps intégré à la porte ────────────────────────────────────────────

def _consentir_deux_temps(db, e):
    from tests.test_deux_temps_1_consentement import _consentir_v4
    from app.models.user import User
    _consentir_v4(db, db.get(User, e.user_id), e)


def test_second_temps_calcule_sur_la_liste_finale(client, db_session, bareme, olivia, connecte, enfiles):
    e = _execution(db_session, connecte)
    _consentir_deux_temps(db_session, e)
    client.post(_url(e, "/revue-cas-usage/retirer"), json={"ids": ["UC-002-02"]})
    corps = client.get(_url(e, "/revue-cas-usage")).json()
    st = corps["second_temps"]
    assert st["uc"] == 5                                                           # liste finale
    ligne = db_session.query(cos.ConsentementOpus).filter_by(execution_id=e.id).one()
    assert st["credits"] == cos.proposer_second_temps(db_session, ligne).credits
    assert st["agents_concernes"] == ["emma", "marcus", "juge"]
    assert corps["estimation"]["choix"] == "a_decider" and corps["estimation"]["repli"] is not None
    r = client.post(_url(e, "/resume"), json={"action": "approve_use_cases"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "second_temps_requis"
    mauvais = {"decision": "supplement_accepte", "credits": st["credits"] + 1, "texte_version": st["texte_version"]}
    r = client.post(_url(e, "/resume"), json={"action": "approve_use_cases", "second_temps": mauvais})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "second_temps_perime"
    bon = dict(mauvais, credits=st["credits"])
    r = client.post(_url(e, "/resume"), json={"action": "approve_use_cases", "second_temps": bon})
    assert r.status_code == 202, r.text
    c = db_session.query(ConsentementOpusComplement).filter_by(execution_id=e.id, objet="second_temps").one()
    assert (c.decision, c.uc, c.credits_supplementaires) == ("supplement_accepte", 5, st["credits"])
    assert c.texte_version == rcu.TEXTE_VERSION_SECOND_TEMPS_PORTE
    # Emma part ensuite sans pause : le second temps est répondu.
    ok, code, _ = cos.verifier_pour_appel(db_session, e.user_id, e.id, ligne.model_name, 10,
                                          agent_type="research_analyst")
    assert (ok, code) == (True, "accepte")


def test_second_temps_refuse_sonnet_annonce_en_nommant_les_agents(client, db_session, bareme, olivia, connecte, enfiles):
    e = _execution(db_session, connecte)
    _consentir_deux_temps(db_session, e)
    st = client.get(_url(e, "/revue-cas-usage")).json()["second_temps"]
    r = client.post(_url(e, "/resume"), json={"action": "approve_use_cases", "second_temps": {
        "decision": "bascule_sonnet", "credits": 0, "texte_version": st["texte_version"]}})
    assert r.status_code == 202, r.text
    db_session.expire_all()
    marques = [m["detail"] for m in db_session.get(Execution, e.id).degraded or []]
    from tests.test_vague2_c_gl22_consentement_opus import SONNET
    assert any(f"Emma, Marcus et le juge de qualité passent sur {SONNET}" in m for m in marques), marques
    ligne = db_session.query(cos.ConsentementOpus).filter_by(execution_id=e.id).one()
    for agent in ("research_analyst", "architect", cos.AGENT_JUGE):
        ok, code, _ = cos.verifier_pour_appel(db_session, e.user_id, e.id, ligne.model_name, 10, agent_type=agent)
        assert (ok, code) == (False, "second_temps_refuse"), agent
    assert db_session.get(Execution, e.id).validation_history[-1]["second_temps"]["decision"] == "bascule_sonnet"


def test_controle_negatif_sans_consentement_pas_de_second_temps(client, db_session, bareme, olivia, connecte, enfiles):
    e = _execution(db_session, connecte)
    assert client.get(_url(e, "/revue-cas-usage")).json()["second_temps"] is None
    assert client.post(_url(e, "/resume"), json={"action": "approve_use_cases"}).status_code == 202


# ── Carte de bascule du premier temps (§0.5) ───────────────────────────────────

def test_carte_de_bascule_nomme_les_agents_et_le_juge_bascule(db_session, bareme, olivia):
    from app.models.consentement_opus_complement import DECISION_BASCULE
    from app.services.studio_consentement import enregistrer_complement, lire_consommation
    from app.models.user import User
    e = _monter(db_session, statut=ExecutionStatus.RUNNING)
    _consentir_deux_temps(db_session, e)
    e.last_completed_phase = "phase1_pm"           # Olivia rédige : la carte s'allume au plafond
    db_session.commit()
    assert lire_consommation(db_session, e.id)["agents_bascule"] == ["olivia", "emma", "marcus", "juge"]
    e.last_completed_phase = "phase2_ba"
    db_session.commit()
    assert lire_consommation(db_session, e.id)["agents_bascule"] == ["emma", "marcus", "juge"]
    enregistrer_complement(db_session, db_session.get(User, e.user_id).id, e.id, DECISION_BASCULE, 0,
                           "uis-s7-v1-20261205")
    ligne = db_session.query(cos.ConsentementOpus).filter_by(execution_id=e.id).one()
    # Ce qui arrive au juge après la bascule : il juge sur Sonnet (code bascule_client).
    ok, code, _ = cos.verifier_pour_appel(db_session, e.user_id, e.id, ligne.model_name, 10, agent_type=cos.AGENT_JUGE)
    assert (ok, code) == (False, "bascule_client")
    # Et la porte ne propose plus de second temps : la suite est sur Sonnet, déjà choisie.
    assert rcu.second_temps_a_la_porte(db_session, e) is None


# ── Chat d'Olivia pendant la porte ─────────────────────────────────────────────

def _proposition():
    return json.dumps({"operations": True, "explication": "Doublon.",
                       "retraits": [{"id": "UC-002-02", "motif": "doublon"}], "fusions": []})


def _chat(client, e, message, *contenus):
    def _cr_interdit(*a, **kw):
        raise AssertionError("pas de demande de changement pendant la revue des UC")
    with patch("app.services.llm_service.generate_llm_response", _LLM(*contenus)), \
            patch("app.services.change_request_service.generate_llm_response", _cr_interdit):
        return client.post(f"/api/pm-orchestrator/executions/{e.id}/chat",
                           json={"message": message, "agent_id": "ba"})


def test_chat_proposition_acceptee_puis_unique(client, db_session, bareme, olivia, connecte):
    e = _execution(db_session, connecte)
    r = _chat(client, e, "Retire les doublons", "Je propose de retirer UC-002-02.", _proposition())
    assert r.status_code == 200, r.text
    p = r.json()["proposition"]
    assert p["type"] == "revue_cas_usage" and p["statut"] == "a_valider"
    assert len(rcu.retenus(db_session, e)) == 6                                    # rien avant le clic
    url = _url(e, f"/revue-cas-usage/propositions/{p['message_id']}/decision")
    r = client.post(url, json={"decision": "accepter"})
    assert r.status_code == 200, r.text
    assert r.json()["uc_retenus"] == 5
    assert "UC-002-02" not in _ids_lus(db_session, e)
    assert client.post(url, json={"decision": "refuser"}).status_code == 409      # une seule décision
    h = client.get(f"/api/pm-orchestrator/executions/{e.id}/chat/history?agent_id=ba").json()["messages"]
    carte = next(m for m in h if m.get("format") == "proposition_uc")
    assert carte["proposition"]["statut"] == "acceptee"


def test_chat_proposition_refusee_rien_ne_change(client, db_session, bareme, olivia, connecte):
    e = _execution(db_session, connecte)
    p = _chat(client, e, "Retire les doublons", "Voici.", _proposition()).json()["proposition"]
    r = client.post(_url(e, f"/revue-cas-usage/propositions/{p['message_id']}/decision"), json={"decision": "refuser"})
    assert r.status_code == 200 and r.json()["uc_retenus"] == 6


def test_controle_negatif_message_ordinaire_ne_modifie_rien(client, db_session, bareme, olivia, connecte):
    e = _execution(db_session, connecte)
    r = _chat(client, e, "Merci, très clair.", "Avec plaisir.", '{"operations": false}')
    assert r.status_code == 200 and r.json()["proposition"] is None
    assert len(rcu.retenus(db_session, e)) == 6
    assert db_session.query(ProjectConversation).filter(
        ProjectConversation.execution_id == e.id, ProjectConversation.message.like("]]>dh:%")).count() == 0
