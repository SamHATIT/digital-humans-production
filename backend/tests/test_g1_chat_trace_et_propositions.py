"""
Mission G / G1 — décision 1 de Sam (05/12 et 06/12) : « le chat est toujours enregistré » ;
les changements demandés dans le chat sont intégrés au SDS en passant par les demandes de
changement existantes, « validées dans la conversation ».

1. Tout tour de chat d'une exécution passe par le routeur AVEC son execution_id (facturé à
   l'exécution) et une tâche « chat », et il est tracé dans llm_interactions, interrupteur
   OpenUI actif ou non (le test de contrat du lot B exigeait l'inverse : réécrit).
2. Le consentement Opus ne vaut pas pour le chat (portée : le pipeline d'une exécution) :
   un tour de chat routé sur Opus part sur le repli, annoncé à l'appelant, sans marquer
   l'exécution « dégradée » (le pipeline, lui, n'est pas dégradé).
3. La directive de langue du projet (« Write ALL deliverable content in … ») ne s'applique
   pas au chat : il répond dans la langue de la question (consigne propre au chat).
4. Une demande de changement dans le chat devient une PROPOSITION dans le fil (ce qui change,
   impact, coût estimé), sans aucune ligne `change_requests` tant que le client n'a pas validé.
   Validée : une CR est créée, approuvée, et part dans le circuit existant
   (`process_change_request` → régénération ciblée → nouvelle version du SDS). Refusée : rien.
5. Une CR validée entre dans le registre du projet (F1.4), donc dans le prompt des agents.
"""
from __future__ import annotations

import asyncio
import json
from unittest.mock import patch

import pytest

from app.models.change_request import ChangeRequest
from app.models.project_conversation import ProjectConversation
from tests.test_ui_lot_b_openui_chat import (  # noqa: F401 (fixtures)
    _LLM, _authentifier, _tenant, interrupteur, journal_llm)

PROPOSITION = json.dumps({
    "is_change_request": True, "category": "data_model", "priority": "high",
    "title": "Champ « date de relance » sur l'Opportunité",
    "description": "Ajouter un champ date de relance sur Opportunity, visible des commerciaux.",
    "summary": "Modèle de données et une règle d'affectation touchés.",
    "affected_brs": ["BR-004"], "affected_use_cases": ["UC-004-01"],
    "affected_architecture_sections": ["data_model"], "agents_to_rerun": ["architect"],
    "risk_level": "low", "estimated_effort": "0,5 j",
}, ensure_ascii=False)
PAS_UNE_DEMANDE = '{"is_change_request": false}'


def _chat(client, t, message, llm, cr_llm, agent_id="sophie"):
    with patch("app.services.llm_service.generate_llm_response", llm), \
            patch("app.services.change_request_service.generate_llm_response", cr_llm):
        return client.post(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat",
                           json={"message": message, "agent_id": agent_id})


# ── 1. Chat tracé, facturé à l'exécution ─────────────────────────────────────

def test_interrupteur_coupe_le_tour_est_trace_et_rattache_a_l_execution(client, db_session, journal_llm):
    t = _tenant(db_session, "g1-trace")
    _authentifier(t["user"])
    llm = _LLM("Bonjour.")
    r = _chat(client, t, "Bonjour", llm, _LLM(PAS_UNE_DEMANDE))
    assert r.status_code == 200, r.text
    assert llm.appels[0]["execution_id"] == t["execution"].id
    assert llm.appels[0]["tache"] == "chat"
    tours = [l for l in journal_llm.lignes if l["agent_mode"] == "chat"]
    assert len(tours) == 1 and tours[0]["execution_id"] == t["execution"].id
    assert tours[0]["agent_id"] == "sophie" and "Bonjour" in tours[0]["prompt"]


def test_la_detection_de_demande_est_tracee_et_rattachee(client, db_session, journal_llm):
    t = _tenant(db_session, "g1-detect")
    _authentifier(t["user"])
    cr_llm = _LLM(PAS_UNE_DEMANDE)
    _chat(client, t, "Bonjour", _LLM("Bonjour."), cr_llm)
    assert cr_llm.appels[0]["execution_id"] == t["execution"].id
    assert cr_llm.appels[0]["tache"] == "chat_cr"
    assert [l["agent_mode"] for l in journal_llm.lignes] == ["chat", "chat_cr"]


# ── 2. Consentement Opus : pas pour le chat ──────────────────────────────────

def test_un_tour_de_chat_n_entame_pas_le_consentement_opus(db_session, socle, transport):
    from app.services.llm_router_service import LLMRequest, LLMRouterService
    from tests.test_vague2_c_gl22_consentement_opus import (
        CREDITS_OPUS_PAR_APPEL, SONNET, _compte, _consentir, _degrades, _execution, _modeles_debites)
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentir(db_session, u, e, "accepte", 7 * CREDITS_OPUS_PAR_APPEL)
    r = asyncio.run(LLMRouterService(profile="cloud").complete(LLMRequest(
        prompt="x", agent_type="architect", max_tokens=1500, user_id=u.id, execution_id=e.id,
        subscription_tier="pro", tache="chat")))
    assert r.success and transport == ["anthropic/claude-sonnet"]
    assert r.avis_repli and "chat" in r.avis_repli
    assert _modeles_debites(db_session, u) == [SONNET]
    assert "opus_repli_sonnet" not in _degrades(db_session, e)
    # Contrôle : le même appel du pipeline (sans tâche chat) est servi par Opus.
    transport.clear()
    asyncio.run(LLMRouterService(profile="cloud").complete(LLMRequest(
        prompt="x", agent_type="architect", max_tokens=1500, user_id=u.id, execution_id=e.id,
        subscription_tier="pro")))
    assert transport == ["anthropic/claude-opus"]


from tests.test_vague2_c_gl22_consentement_opus import socle, transport  # noqa: E402,F401


# ── 3. Langue du chat ────────────────────────────────────────────────────────

def test_la_directive_de_langue_du_projet_ne_s_applique_pas_au_chat(monkeypatch):
    from app.services import llm_service
    monkeypatch.setattr(llm_service, "_resolve_language_for_execution", lambda eid: "fr")
    # Mission org/version et portées (18/12/2026) : `pm` (Sophie) a désormais une portée PLATFORM
    # STATE ; sa version vient de l'exécution 42, lue en base. Ce test, sans base, porte sur la
    # langue : l'exécution est sans projet (version du coffre), rien d'autre ne change.
    from app.services import version_salesforce
    monkeypatch.setattr(version_salesforce, "_projet_de_l_execution", lambda eid: None)
    s, _ = llm_service._directives_systeme("SYS", {"tache": "chat"}, "pm", 42)
    assert "LANGUAGE DIRECTIVE" not in s
    s, _ = llm_service._directives_systeme("SYS", {}, "pm", 42)          # contrôle : pipeline
    assert "LANGUAGE DIRECTIVE" in s


# ── 4. Proposition dans le fil, validée ou refusée par le client ─────────────

def _proposer(client, db_session, suffixe):
    t = _tenant(db_session, suffixe)
    _authentifier(t["user"])
    r = _chat(client, t, "Il faudrait un champ date de relance sur l'Opportunité.",
              _LLM("Bien noté, je vous propose une demande de changement."), _LLM(PROPOSITION))
    assert r.status_code == 200, r.text
    return t, r.json()


def test_une_demande_devient_une_proposition_sans_creer_de_cr(client, db_session):
    t, corps = _proposer(client, db_session, "g1-prop")
    p = corps["proposition"]
    assert p["titre"].startswith("Champ") and p["agents_a_relancer"] == ["architect"]
    assert p["impact"]["affected_brs"] == ["BR-004"] and p["cout_estime_usd"] > 0
    assert "cout_analyse" in p and p["statut"] == "a_valider"
    assert corps.get("change_request") is None
    assert db_session.query(ChangeRequest).filter_by(project_id=t["project"].id).count() == 0
    h = client.get(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat/history?agent_id=sophie").json()
    carte = next(m for m in h["messages"] if m["format"] == "proposition_cr")
    assert carte["id"] == p["message_id"] and carte["proposition"]["statut"] == "a_valider"
    assert "]]>" not in carte["content"]


def test_pas_de_proposition_quand_ce_n_est_pas_une_demande(client, db_session):
    t = _tenant(db_session, "g1-rien")
    _authentifier(t["user"])
    r = _chat(client, t, "Où en est le projet ?", _LLM("Phase 2."), _LLM(PAS_UNE_DEMANDE))
    assert r.json().get("proposition") is None
    assert db_session.query(ChangeRequest).filter_by(project_id=t["project"].id).count() == 0


def _decider(client, t, mid, decision):
    with patch("app.services.change_request_service.ChangeRequestService.process_change_request") as proc:
        r = client.post(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat/propositions/{mid}/decision",
                        json={"decision": decision})
    return r, proc


def test_valider_cree_la_cr_approuvee_et_lance_le_circuit_existant(client, db_session):
    t, corps = _proposer(client, db_session, "g1-valide")
    mid = corps["proposition"]["message_id"]
    r, proc = _decider(client, t, mid, "valider")
    assert r.status_code == 200, r.text
    cr = db_session.query(ChangeRequest).filter_by(project_id=t["project"].id).one()
    assert cr.status == "approved" and cr.approved_at is not None
    assert cr.execution_id == t["execution"].id and cr.created_by == t["user"].id
    assert cr.agents_to_rerun == ["architect"] and cr.impact_analysis["affected_brs"] == ["BR-004"]
    assert r.json()["cr_number"] == cr.cr_number
    proc.assert_called_once_with(cr.id)
    h = client.get(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat/history?agent_id=sophie").json()
    carte = next(m for m in h["messages"] if m["format"] == "proposition_cr")
    assert carte["proposition"]["statut"] == "validee" and carte["proposition"]["cr_number"] == cr.cr_number
    # Une seule décision par proposition.
    r2, proc2 = _decider(client, t, mid, "refuser")
    assert r2.status_code == 409 and not proc2.called


def test_refuser_ne_cree_rien(client, db_session):
    t, corps = _proposer(client, db_session, "g1-refuse")
    mid = corps["proposition"]["message_id"]
    r, proc = _decider(client, t, mid, "refuser")
    assert r.status_code == 200, r.text
    assert db_session.query(ChangeRequest).filter_by(project_id=t["project"].id).count() == 0
    assert not proc.called
    r2, _ = _decider(client, t, mid, "valider")
    assert r2.status_code == 409


@pytest.mark.parametrize("corps", [{"decision": "peut-etre"}, {}])
def test_decision_inconnue_refusee(client, db_session, corps):
    t, c = _proposer(client, db_session, f"g1-inc{len(corps)}")
    r = client.post(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat/propositions/"
                    f"{c['proposition']['message_id']}/decision", json=corps)
    assert r.status_code == 422


def test_decision_cloisonnee(client, db_session):
    a, corps = _proposer(client, db_session, "g1-a")
    b = _tenant(db_session, "g1-b")
    _authentifier(b["user"])
    mid = corps["proposition"]["message_id"]
    r, proc = _decider(client, a, mid, "valider")
    assert r.status_code == 404 and not proc.called
    r, proc = _decider(client, b, mid, "valider")
    assert r.status_code == 404 and not proc.called
    assert db_session.query(ChangeRequest).count() == 0 or \
        db_session.query(ChangeRequest).filter_by(project_id=a["project"].id).count() == 0


def test_un_message_ordinaire_n_est_pas_une_proposition(client, db_session):
    t = _tenant(db_session, "g1-ord")
    _authentifier(t["user"])
    m = ProjectConversation(project_id=t["project"].id, execution_id=t["execution"].id,
                            agent_id="sophie", role="assistant", message="Bonjour")
    db_session.add(m)
    db_session.commit()
    r, proc = _decider(client, t, m.id, "valider")
    assert r.status_code == 404 and not proc.called


# ── 5. Registre du projet ────────────────────────────────────────────────────

def test_une_cr_validee_entre_dans_le_registre(client, db_session):
    from app.services import registre_projet
    t, corps = _proposer(client, db_session, "g1-reg")
    reg = registre_projet.construire(db_session, t["project"].id, t["execution"].id)
    assert reg.demandes_changement == []                  # contrôle : proposée, pas validée
    _decider(client, t, corps["proposition"]["message_id"], "valider")
    db_session.expire_all()
    reg = registre_projet.construire(db_session, t["project"].id, t["execution"].id)
    assert [d["titre"] for d in reg.demandes_changement] == [corps["proposition"]["titre"]]
    bloc = registre_projet.bloc_prompt(reg)
    assert "CR-001" in bloc and "date de relance" in bloc
