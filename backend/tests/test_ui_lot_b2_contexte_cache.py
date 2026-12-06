"""UI adaptative, lot B2 — contexte du projet (F1) et cache des prompts (F4) dans le chat d'exécution.

F1. Interrupteur ``DH_OPENUI_CHAT`` activé, Sophie reçoit le brief et les BR extraites
    (identifiant, titre, priorité), Marcus les BR et le résumé de sa conception (objets,
    décisions). Contexte borné, mesuré (caractères, jetons estimés), troncature DITE dans
    le texte et au journal. Même cloisonnement que la route (projet et exécution).

F4. Le prompt système des tours OpenUI est construit en deux parties :
    - partie FIXE (profil générique + prompt OpenUI) — identique d'un projet à l'autre et
      d'une langue à l'autre, mise en cache Anthropic ;
    - partie VARIABLE (nom du projet, contexte F1, consigne de langue, état de la
      plateforme) — dans un second bloc, sans ``cache_control``.
    Le palier d'abonnement est résolu pour ces tours (sans palier : aucun cache).
    La durée de vie du cache est un réglage de ``llm_routing.yaml`` (laissé à 5 min).

Contrôles négatifs : interrupteur coupé, le prompt reste celui de la référence du lot B
(``test_ui_lot_b_openui_chat.py``) et aucun contexte n'est ajouté ; les requêtes du
pipeline restent identiques à l'octet (``test_ui_lot_b2_requetes_pipeline_reference.py``).
"""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

import pytest
import yaml

from app.models.agent import Agent
from app.models.agent_deliverable import AgentDeliverable
from app.models.business_requirement import BRPriority, BRStatus, BusinessRequirement
from app.models.project_conversation import ProjectConversation
from app.services.llm_router_service import LLMRequest

from tests.test_ui_lot_b_openui_chat import (  # noqa: F401 — fixtures réutilisées
    FORMULAIRE_VALIDE,
    _LLM,
    _action,
    _authentifier,
    _chat,
    _tenant,
    exige_validateur,
    interrupteur,
    journal_llm,
)
from tests.test_ui_lot_b2_requetes_pipeline_reference import (
    _ClientAnthropic,
    _httpx_capture,
    _routeur,
)

BRIEF = ("Le client, une PME de formation, veut un support client sur Service Cloud. "
         "Il reçoit 400 emails par mois sur support@exemple.fr, avec 50 magasins partenaires. ")
FIXE_LONG = "Profil fixe de l'agent. " * 250  # > 4096 caractères


def _projet_avec_donnees(db, t, brief=BRIEF, nb_br=3):
    t["project"].business_requirements = brief
    db.add(t["project"])
    for i in range(1, nb_br + 1):
        db.add(BusinessRequirement(
            project_id=t["project"].id, execution_id=t["execution"].id, br_id=f"BR-{i:03d}",
            category="AUTOMATION", requirement=f"Exigence numéro {i} : créer une requête depuis chaque email reçu.",
            priority=BRPriority.MUST if i % 2 else BRPriority.SHOULD, status=BRStatus.VALIDATED,
            order_index=i,
        ))
    db.add(BusinessRequirement(
        project_id=t["project"].id, execution_id=t["execution"].id, br_id="BR-999",
        requirement="Exigence supprimée par le client.", priority=BRPriority.COULD,
        status=BRStatus.DELETED, order_index=999,
    ))
    db.commit()


def _conception(db, t):
    agent = Agent(name=f"marcus-{t['execution'].id}", description="Architecte de test")
    db.add(agent)
    db.commit()
    contenu = {"content": {
        "title": "Solution Design — Support client",
        "data_model": {
            "standard_objects": [{"api_name": "Case", "label": "Requête"}],
            "custom_objects": [{"api_name": "AI_Response_Draft__c", "label": "Brouillon IA"}],
        },
        "design_principles": ["Réutiliser les objets standard Service Cloud.",
                              "Routage centralisé dans un flow before-save."],
        "risks": [{"risk": "Licences Agentforce absentes en sandbox."}],
    }}
    db.add(AgentDeliverable(execution_id=t["execution"].id, agent_id=agent.id,
                            deliverable_type="architect_solution_design",
                            content=json.dumps(contenu, ensure_ascii=False)))
    db.commit()


def _appel(llm):
    return llm.appels[0]


# --------------------------------------------------------------------------
# F4 — deux parties, palier résolu
# --------------------------------------------------------------------------

@exige_validateur
@pytest.mark.parametrize("agent", ["sophie", "marcus"])
def test_partie_fixe_identique_d_un_projet_et_d_une_langue_a_l_autre(client, db_session, interrupteur, agent):
    from app.services import openui_chat

    interrupteur("1")
    fixes, variables = [], []
    for suffixe, nom, message in (("a", "Projet Alpha", "Bonjour, où en est le projet ?"),
                                  ("b", "Projet Beta", "Hello, what is the status of the project?")):
        t = _tenant(db_session, f"b2-fixe-{agent}-{suffixe}")
        t["project"].name = nom
        db_session.commit()
        _authentifier(t["user"])
        llm = _LLM("Réponse simple.")
        r = _chat(client, t, agent, message, llm)
        assert r.status_code == 200, r.text
        fixes.append(_appel(llm)["system_prompt"])
        variables.append(_appel(llm)["system_prompt_variable"])

    prompt_openui = openui_chat.PROMPT_PATH.read_text(encoding="utf-8")
    assert fixes[0] == fixes[1], "la partie fixe ne doit dépendre ni du projet ni de la langue"
    assert fixes[0].endswith("\n\n" + prompt_openui)
    for f in fixes:
        assert "Projet Alpha" not in f and "Projet Beta" not in f
        assert "LANGUE DE RÉPONSE" not in f and "RESPONSE LANGUAGE" not in f
    assert "Projet Alpha" in variables[0] and "Projet Beta" in variables[1]
    assert "Réponds en français" in variables[0]
    assert "Reply in English" in variables[1]


@exige_validateur
def test_palier_resolu_pour_les_tours_openui(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "b2-palier", tier="pro")
    _authentifier(t["user"])
    llm = _LLM("Réponse simple.")
    assert _chat(client, t, "sophie", "Bonjour", llm).status_code == 200
    assert _appel(llm)["subscription_tier"] == "pro"


def test_interrupteur_coupe_ni_partie_variable_ni_palier_ni_contexte(client, db_session, interrupteur):
    """Contrôle négatif : interrupteur coupé, pas de découpage cache ni de palier (lot B2).

    Mission F1 — F1.5 (05/12/2026) : le contexte du projet borné est désormais donné à
    tous les agents, interrupteur coupé compris (fin du prompt système, pas de partie
    variable) ; il n'entre jamais dans le prompt utilisateur."""
    t = _tenant(db_session, "b2-off")
    _projet_avec_donnees(db_session, t)
    _authentifier(t["user"])
    llm = _LLM("Réponse simple.")
    assert _chat(client, t, "sophie", "Bonjour Sophie", llm).status_code == 200
    appel = _appel(llm)
    # G1 : le tour porte désormais son exécution, donc son palier serait résolu de toute façon ;
    # il est passé explicitement, et le cache reste coupé (contrat du lot B2).
    assert "system_prompt_variable" not in appel and appel["cache_system"] is False
    assert appel["subscription_tier"] == (t["user"].subscription_tier or "free")
    assert "BR-001" in appel["system_prompt"] and "PME de formation" in appel["system_prompt"]
    assert "BR-001" not in appel["prompt"]


@exige_validateur
def test_action_openui_suit_le_meme_decoupage(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "b2-action")
    _projet_avec_donnees(db_session, t)
    _authentifier(t["user"])
    r = _chat(client, t, "sophie", "Pose-moi tes questions de cadrage.", _LLM(FORMULAIRE_VALIDE))
    llm = _LLM("Merci.")
    r2 = _action(client, t, {"agent_id": "sophie", "message_id": r.json()["message_id"],
                             "message": "Valider", "context": {"kind": "answers", "answers": []}}, llm)
    assert r2.status_code == 200, r2.text
    appel = _appel(llm)
    assert "BR-001" in appel["system_prompt_variable"]
    assert "CONTEXTE DU PROJET" in appel["system_prompt_variable"]
    assert appel["subscription_tier"] == "team"


@exige_validateur
def test_llm_interactions_trace_les_deux_parties(client, db_session, interrupteur, journal_llm):
    interrupteur("1")
    t = _tenant(db_session, "b2-trace")
    _projet_avec_donnees(db_session, t)
    _authentifier(t["user"])
    _chat(client, t, "sophie", "Bonjour", _LLM("Réponse simple."))
    trace = journal_llm.lignes[0]["prompt"]
    assert "openui-lang" in trace and "BR-001" in trace and "Bonjour" in trace


# --------------------------------------------------------------------------
# F1 — contexte borné, mesuré, cloisonné
# --------------------------------------------------------------------------

@exige_validateur
def test_sophie_recoit_le_brief_et_les_br(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "b2-sophie")
    _projet_avec_donnees(db_session, t)
    # Cloisonnement : un autre client, d'autres BR, ne doivent pas apparaître.
    autre = _tenant(db_session, "b2-autre")
    db_session.add(BusinessRequirement(project_id=autre["project"].id, execution_id=autre["execution"].id,
                                       br_id="BR-077", requirement="Exigence d'un autre client.",
                                       priority=BRPriority.MUST, status=BRStatus.VALIDATED))
    # ... ni celles d'une autre exécution du même projet.
    from app.models.execution import Execution
    autre_exec = Execution(project_id=t["project"].id, user_id=t["user"].id)
    db_session.add(autre_exec)
    db_session.commit()
    db_session.add(BusinessRequirement(project_id=t["project"].id, execution_id=autre_exec.id,
                                       br_id="BR-055", requirement="Exigence d'une autre exécution.",
                                       priority=BRPriority.MUST, status=BRStatus.VALIDATED))
    db_session.commit()
    _authentifier(t["user"])
    llm = _LLM("Réponse simple.")
    assert _chat(client, t, "sophie", "Pose-moi tes questions de cadrage.", llm).status_code == 200
    variable = _appel(llm)["system_prompt_variable"]
    assert "PME de formation" in variable and "50 magasins" in variable
    assert "BR-001 | MUST | Exigence numéro 1" in variable
    assert "BR-002 | SHOULD |" in variable
    assert "BR-999" not in variable, "une BR supprimée ne fait pas partie du contexte"
    assert "BR-077" not in variable and "autre client" not in variable
    assert "BR-055" not in variable and "autre exécution" not in variable


@exige_validateur
def test_marcus_recoit_les_br_et_le_resume_de_sa_conception(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "b2-marcus")
    _projet_avec_donnees(db_session, t)
    _conception(db_session, t)
    _authentifier(t["user"])
    llm = _LLM("Réponse simple.")
    assert _chat(client, t, "marcus", "Quel arbitrage pour le stock ?", llm).status_code == 200
    variable = _appel(llm)["system_prompt_variable"]
    assert "BR-001 | MUST |" in variable
    assert "Case (Requête)" in variable and "AI_Response_Draft__c (Brouillon IA)" in variable
    assert "Routage centralisé dans un flow before-save." in variable
    assert "Licences Agentforce absentes en sandbox." in variable
    assert "PME de formation" not in variable, "Marcus reçoit les BR et sa conception, pas le brief"


@exige_validateur
def test_marcus_sans_conception_le_contexte_le_dit(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "b2-marcus-vide")
    _authentifier(t["user"])
    llm = _LLM("Réponse simple.")
    assert _chat(client, t, "marcus", "Bonjour", llm).status_code == 200
    variable = _appel(llm)["system_prompt_variable"]
    assert "aucune conception enregistrée" in variable
    assert "aucune exigence extraite" in variable


@exige_validateur
def test_contexte_borne_troncature_dite_et_mesuree(client, db_session, interrupteur, caplog):
    from app.services import contexte_projet_chat as cpc

    interrupteur("1")
    t = _tenant(db_session, "b2-borne")
    _projet_avec_donnees(db_session, t, brief="Brief très long. " * 2000, nb_br=200)
    _authentifier(t["user"])
    llm = _LLM("Réponse simple.")
    with caplog.at_level(logging.INFO):
        assert _chat(client, t, "sophie", "Bonjour", llm).status_code == 200
    variable = _appel(llm)["system_prompt_variable"]
    assert len(variable) <= cpc.PLAFOND_TOTAL + 2000, len(variable)
    assert "brief tronqué" in variable
    assert "exigences sur 200 non montrées" in variable
    traces = [r.getMessage() for r in caplog.records if "[Contexte chat]" in r.getMessage()]
    assert traces, "la taille du contexte doit être mesurée au journal"
    assert "caractères" in traces[0] and "jetons estimés" in traces[0] and "tronqué" in traces[0]


def test_construire_contexte_mesure_sans_troncature(db_session):
    from app.services import contexte_projet_chat as cpc

    t = _tenant(db_session, "b2-mesure")
    _projet_avec_donnees(db_session, t)
    c = cpc.construire(db_session, t["project"], t["execution"].id, "sophie")
    assert c.caracteres == len(c.texte)
    assert c.jetons_estimes == -(-c.caracteres // cpc.CARACTERES_PAR_JETON)
    assert c.troncatures == []


# --------------------------------------------------------------------------
# F4 — routeur : deux blocs, durée de vie du cache
# --------------------------------------------------------------------------

def _anthropic(monkeypatch, **champs):
    client = _ClientAnthropic()
    r = _routeur(monkeypatch, client)
    r.config["prompt_caching"].update(champs.pop("conf", {}))
    req = LLMRequest(prompt="Bonjour", agent_type="architect", max_tokens=4000, temperature=0.7,
                     user_id=1, **champs)
    rep = asyncio.run(r._call_anthropic(req, "claude-opus-5-5", "anthropic/claude-opus"))
    assert rep.success, rep.error
    return client.appels[0]


def test_anthropic_deux_blocs_fixe_et_contexte_en_cache(monkeypatch):
    """04/12, décision de Sam : le contexte du projet (partie variable) est aussi mis en cache,
    avec un second point de cache. Sans `ttl_chat`, la durée de vie suit `ttl` (5 min)."""
    kw = _anthropic(monkeypatch, system_prompt=FIXE_LONG, system_prompt_variable="Projet X, réponds en français.",
                    cache_system=True)
    assert kw["system"] == [
        {"type": "text", "text": FIXE_LONG, "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "Projet X, réponds en français.", "cache_control": {"type": "ephemeral"}},
    ]


def test_anthropic_chat_duree_de_vie_ttl_chat_sur_les_deux_points(monkeypatch):
    kw = _anthropic(monkeypatch, system_prompt=FIXE_LONG, system_prompt_variable="v", cache_system=True,
                    conf={"ttl": "5m", "ttl_chat": "1h"})
    assert [b.get("cache_control") for b in kw["system"]] == [{"type": "ephemeral", "ttl": "1h"}] * 2


def test_pipeline_garde_ttl_meme_si_ttl_chat_a_1h(monkeypatch):
    """Contrôle négatif : sans partie variable (appels du pipeline), `ttl_chat` ne s'applique pas."""
    kw = _anthropic(monkeypatch, system_prompt=FIXE_LONG, cache_system=True, conf={"ttl": "5m", "ttl_chat": "1h"})
    assert kw["system"] == [{"type": "text", "text": FIXE_LONG, "cache_control": {"type": "ephemeral"}}]


def test_ttl_chat_inconnu_refuse_pas_devine():
    from app.services.llm_router_service import duree_de_vie_cache

    assert duree_de_vie_cache({"prompt_caching": {"ttl": "5m"}}, "ttl_chat") == "5m"
    assert duree_de_vie_cache({"prompt_caching": {"ttl": "5m", "ttl_chat": "1h"}}, "ttl_chat") == "1h"
    with pytest.raises(ValueError, match="ttl_chat"):
        duree_de_vie_cache({"prompt_caching": {"ttl_chat": "2h"}}, "ttl_chat")


def test_cout_ecriture_chat_compte_au_ttl_du_chat(monkeypatch):
    r = _routeur(monkeypatch)
    monkeypatch.setattr(r, "_resoudre_tarif", lambda p: {"input": 4.0, "output": 20.0})
    r.config["prompt_caching"].update({"ttl": "5m", "ttl_chat": "1h"})
    pipeline = r._calculate_cost("anthropic/claude-opus", 0, 0, cache_create=1_000_000)
    chat = r._calculate_cost("anthropic/claude-opus", 0, 0, cache_create=1_000_000, ttl="1h")
    assert pipeline == pytest.approx(5.0) and chat == pytest.approx(8.0)


def test_anthropic_deux_blocs_sans_cache_si_non_eligible(monkeypatch):
    kw = _anthropic(monkeypatch, system_prompt=FIXE_LONG, system_prompt_variable="variable", cache_system=False)
    assert kw["system"] == [{"type": "text", "text": FIXE_LONG}, {"type": "text", "text": "variable"}]


def test_anthropic_eligibilite_mesuree_sur_la_partie_fixe(monkeypatch):
    """Une partie fixe trop courte n'est pas mise en cache, même si la variable est longue."""
    kw = _anthropic(monkeypatch, system_prompt="court", system_prompt_variable=FIXE_LONG, cache_system=True)
    assert all("cache_control" not in b for b in kw["system"])


def test_anthropic_duree_de_vie_1h_lue_dans_le_yaml(monkeypatch):
    kw = _anthropic(monkeypatch, system_prompt=FIXE_LONG, system_prompt_variable="v", cache_system=True,
                    conf={"ttl": "1h"})
    assert kw["system"][0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}


def test_duree_de_vie_inconnue_refusee_pas_devinee():
    from app.services.llm_router_service import duree_de_vie_cache

    assert duree_de_vie_cache({"prompt_caching": {}}) == "5m"
    assert duree_de_vie_cache({"prompt_caching": {"ttl": "5m"}}) == "5m"
    assert duree_de_vie_cache({"prompt_caching": {"ttl": "1h"}}) == "1h"
    with pytest.raises(ValueError, match="ttl"):
        duree_de_vie_cache({"prompt_caching": {"ttl": "10m"}})


def test_reglage_du_depot_5_minutes_pipeline_1_heure_chat():
    conf = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "llm_routing.yaml")
                          .read_text(encoding="utf-8"))
    assert conf["prompt_caching"]["ttl"] == "5m"
    # 04/12, décision de Sam : une heure pour le chat (Sophie, Marcus), le pipeline reste à 5 min.
    assert conf["prompt_caching"]["ttl_chat"] == "1h"


def test_cout_ecriture_cache_1h_au_double(monkeypatch):
    r = _routeur(monkeypatch)
    monkeypatch.setattr(r, "_resoudre_tarif", lambda p: {"input": 4.0, "output": 20.0})
    r.config["prompt_caching"]["ttl"] = "5m"
    cinq = r._calculate_cost("anthropic/claude-opus", 0, 0, cache_create=1_000_000)
    r.config["prompt_caching"]["ttl"] = "1h"
    une_heure = r._calculate_cost("anthropic/claude-opus", 0, 0, cache_create=1_000_000)
    assert cinq == pytest.approx(5.0) and une_heure == pytest.approx(8.0)


def test_bolt_recoit_un_seul_message_systeme_fixe_puis_variable(monkeypatch):
    envoye = _httpx_capture(monkeypatch, {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                                          "usage": {"prompt_tokens": 3, "completion_tokens": 1}})
    r = _routeur(monkeypatch)
    req = LLMRequest(prompt="Bonjour", agent_type="architect", system_prompt="FIXE",
                     system_prompt_variable="VARIABLE", max_tokens=4000, user_id=1)
    assert asyncio.run(r._call_gpu_local(req, "nemotron", "gpu_nemotron")).success
    messages = envoye[0]["json"]["messages"]
    assert messages[0] == {"role": "system", "content": "FIXE\n\nVARIABLE"}


def test_generate_transmet_la_partie_variable(monkeypatch):
    r = _routeur(monkeypatch)
    vues = []
    monkeypatch.setattr(r, "complete_sync", lambda req: vues.append(req) or type("R", (), {
        "content": "ok", "model_id": "m", "provider": "p", "tokens_in": 1, "tokens_out": 1, "cost_usd": 0.0,
        "latency_ms": 1, "success": True, "error": None, "stop_reason": None, "continuations": 0,
        "avis_repli": None})())
    r.generate(prompt="x", agent_type="architect", system_prompt="FIXE", system_prompt_variable="VAR",
               user_id=1, subscription_tier="team")
    assert vues[0].system_prompt == "FIXE" and vues[0].system_prompt_variable == "VAR"
    assert vues[0].cache_system is True


def test_llm_service_etat_plateforme_dans_la_partie_variable(monkeypatch):
    from app.services import llm_router_service, llm_service

    recus = []

    class _R:
        def get_active_profile(self):
            return "cloud"

        def generate(self, **kw):
            recus.append(kw)
            return {"content": "ok", "success": True}

    monkeypatch.setattr(llm_router_service, "get_llm_router", lambda: _R())
    monkeypatch.setattr(llm_service, "_log_llm_debug", lambda *a, **k: None)
    llm_service.generate_llm_response("x", agent_type="solution_architect", system_prompt="FIXE",
                                      system_prompt_variable="VAR", user_id=1, subscription_tier="team")
    assert recus[0]["system_prompt"] == "FIXE"
    assert recus[0]["system_prompt_variable"].startswith("VAR\n\nPLATFORM STATE")


# --------------------------------------------------------------------------
# F3 — l'historique rend les réponses données à une interface
# --------------------------------------------------------------------------

@exige_validateur
def test_historique_rend_le_contexte_de_la_reponse_a_l_interface(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "b2-histo")
    _authentifier(t["user"])
    r = _chat(client, t, "sophie", "Pose-moi tes questions de cadrage.", _LLM(FORMULAIRE_VALIDE))
    contexte = {"kind": "answers", "form": "Cadrage",
                "answers": [{"id": "canaux", "label": "Quels canaux ?", "value": ["Web"]},
                            {"id": "magasins", "label": "Combien de magasins ?", "value": 50}]}
    r2 = _action(client, t, {"agent_id": "sophie", "message_id": r.json()["message_id"],
                             "message": "Valider", "context": contexte}, _LLM("Merci."))
    assert r2.status_code == 200, r2.text
    h = client.get(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat/history?agent_id=sophie").json()
    interface = next(m for m in h["messages"] if m["id"] == r.json()["message_id"])
    assert interface["reponse_ui"] == {"message": "Valider", "context": contexte}
    action = next(m for m in h["messages"] if m["format"] == "openui_action")
    assert action["context"] == contexte


# --------------------------------------------------------------------------
# Défauts trouvés au passage réel du lot B2 (03/12, exécution 191)
# --------------------------------------------------------------------------

@exige_validateur
def test_modes_journalises_tiennent_dans_la_colonne_agent_mode(client, db_session, interrupteur, journal_llm):
    """Passage réel : « chat_openui_correction » (22 caractères) ne tient pas dans
    llm_interactions.agent_mode (varchar(20)) ; l'insertion échouait, avalée par
    llm_logger. Le test du lot B utilisait un espion et ne pouvait pas le voir."""
    from app.models.llm_interaction import LLMInteraction
    from tests.test_ui_lot_b_openui_chat import PROGRAMME_INVALIDE, PROGRAMME_VALIDE

    interrupteur("1")
    t = _tenant(db_session, "b2-mode")
    _authentifier(t["user"])
    _chat(client, t, "marcus", "L'arbitrage ?", _LLM(PROGRAMME_INVALIDE, PROGRAMME_VALIDE))
    modes = [l["agent_mode"] for l in journal_llm.lignes]
    # G1 : la détection de demande de changement (« chat_cr ») est journalisée aussi.
    assert modes == ["chat_openui", "chat_openui_corr", "chat_cr"], modes
    plafond = LLMInteraction.__table__.c.agent_mode.type.length
    assert all(len(m) <= plafond for m in modes), (modes, plafond)


@exige_validateur
def test_tour_d_action_suit_la_langue_de_l_interface(client, db_session, interrupteur):
    """Passage réel : après « Answers sent » (libellé de bouton, langue indécidable),
    la consigne devenait générique et Sophie répondait en français à un client anglais."""
    interrupteur("1")
    t = _tenant(db_session, "b2-langue-action")
    _authentifier(t["user"])
    r = _chat(client, t, "sophie", "Ask me your scoping questions.", _LLM(FORMULAIRE_VALIDE))
    llm = _LLM("Thanks.")
    r2 = _action(client, t, {"agent_id": "sophie", "message_id": r.json()["message_id"], "message": "Answers sent",
                             "context": {"kind": "answers", "answers": []}, "langue_interface": "en"}, llm)
    assert r2.status_code == 200, r2.text
    assert "Reply in English" in _appel(llm)["system_prompt_variable"]


@exige_validateur
def test_message_indecidable_suit_la_langue_de_l_interface(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "b2-langue-chat")
    _authentifier(t["user"])
    llm = _LLM("OK")
    with patch_chat_langue(client, t, "sophie", "OK ?", "fr", llm) as r:
        assert r.status_code == 200, r.text
    assert "Réponds en français" in _appel(llm)["system_prompt_variable"]


@exige_validateur
def test_consigne_de_langue_couvre_les_textes_de_l_interface(client, db_session, interrupteur):
    """Passage réel : prose en anglais, mais questions recopiées du brief français."""
    interrupteur("1")
    t = _tenant(db_session, "b2-langue-ui")
    _projet_avec_donnees(db_session, t)
    _authentifier(t["user"])
    llm = _LLM("OK")
    assert _chat(client, t, "sophie", "Please ask me your scoping questions.", llm).status_code == 200
    variable = _appel(llm)["system_prompt_variable"]
    fin = variable[variable.index("RESPONSE LANGUAGE"):]
    assert "questions" in fin and "button labels" in fin and "another language" in fin


def patch_chat_langue(client, t, agent, message, langue, llm):
    """Message de chat avec la langue de l'interface (champ ajouté au lot B2)."""
    from contextlib import contextmanager
    from unittest.mock import patch as _patch

    @contextmanager
    def _cm():
        with _patch("app.services.llm_service.generate_llm_response", llm), \
                _patch("app.services.change_request_service.generate_llm_response",
                       _LLM('{"is_change_request": false}')):
            yield client.post(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat",
                              json={"message": message, "agent_id": agent, "langue_interface": langue})
    return _cm()
