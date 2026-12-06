"""UI adaptative, lot B — OpenUI dans le chat d'exécution (Sophie, Marcus).

Chemin retenu : ``POST /api/pm-orchestrator/executions/{id}/chat`` (hitl_routes.py,
appelé par ``ChatSidebarStudio``) — le seul qui joigne Sophie ET Marcus avec un
historique serveur. Voir docs/missions/RAPPORT_UI_LOT_B.md §cartographie.

Ce qui est vérifié, sur le prompt RÉELLEMENT reçu par ``generate_llm_response`` :

1. Interrupteur coupé (défaut) : prompt et paramètres identiques à l'octet à la
   référence capturée sur le code d'avant le lot (``fixtures/ui_lot_b_reference_prompts.json``).
2. Interrupteur activé : seuls Sophie et Marcus reçoivent le prompt OpenUI versionné.
3. Réponse OpenUI valide : stockée telle quelle avec un marqueur de format, relue
   par l'historique ; les marqueurs ne retournent jamais au modèle.
4. Programme invalide : un seul renvoi de l'erreur ; encore invalide → texte avec
   mention visible + trace en journal. Jamais de troisième appel.
5. Événement structuré (clic, formulaire) : cloisonnement utilisateur, matrice
   d'accès, refus d'un doublon ; l'agent reçoit la décision dans son tour suivant.
6. Validateur indisponible : refus explicite (503) AVANT tout appel facturé.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from app.main import app
from app.models.execution import Execution
from app.models.project import Project
from app.models.project_conversation import ProjectConversation
from app.models.user import User
from app.utils.dependencies import get_current_user, get_current_user_from_token_or_header

REFERENCE = Path(__file__).parent / "fixtures" / "ui_lot_b_reference_prompts.json"
BACKEND = Path(__file__).resolve().parent.parent
FRONTEND_LANG_CORE = BACKEND.parent / "frontend" / "node_modules" / "@openuidev" / "lang-core"
CHAMPS = ("prompt", "system_prompt", "agent_type", "max_tokens", "temperature")

VALIDATEUR_PRESENT = FRONTEND_LANG_CORE.is_dir() and shutil.which("node") is not None
exige_validateur = pytest.mark.skipif(
    not VALIDATEUR_PRESENT,
    reason="validateur OpenUI absent (frontend/node_modules/@openuidev/lang-core ou node)",
)

PROGRAMME_VALIDE = (
    "Voici l'arbitrage.\n\n```openui-lang\n"
    "root = Panel([card])\n"
    'card = DecisionCard("Stock SAP", [a, b], "Contexte.")\n'
    'a = Option("virtuel", "Affichage sans copie", "Lecture directe dans SAP.", ["Pas de copie"], ["Dépend de SAP"])\n'
    'b = Option("copie", "Copie synchronisée", "Copie dans Inventory__c.", ["Rapide"], ["Synchronisation"], true)\n'
    "```\n\nChoisissez une option."
)
# Option sans ses champs obligatoires : erreur `missing-required` de l'analyseur.
PROGRAMME_INVALIDE = (
    "```openui-lang\nroot = Panel([card])\n"
    'card = DecisionCard("Stock SAP", [a])\na = Option("virtuel", "Affichage sans copie")\n```'
)
FORMULAIRE_VALIDE = (
    "```openui-lang\nroot = Panel([form])\n"
    'form = QuestionForm("Cadrage", [q1, q2])\n'
    'q1 = Question("canaux", "Quels canaux ?", "multiple", ["Magasins", "Web"], true)\n'
    'q2 = Question("magasins", "Combien de magasins ?", "number", null, true)\n```'
)


# --------------------------------------------------------------------------
# Outillage
# --------------------------------------------------------------------------

class _LLM:
    """Faux routeur : rend les réponses dans l'ordre, capture chaque appel."""

    def __init__(self, *contenus: str):
        self.contenus = list(contenus)
        self.appels: list[dict] = []

    def __call__(self, *args, **kwargs):
        self.appels.append(kwargs)
        contenu = self.contenus.pop(0) if self.contenus else "réponse texte"
        return {"content": contenu, "tokens_used": 7, "model": "faux-modele", "success": True}


def _authentifier(user: User):
    async def _override():
        return user

    app.dependency_overrides[get_current_user] = _override
    app.dependency_overrides[get_current_user_from_token_or_header] = _override


def _tenant(db, suffix: str, tier: str = "team"):
    user = User(email=f"lotb-{suffix}@example.test", hashed_password="x", name=f"LotB {suffix}",
                subscription_tier=tier)
    db.add(user)
    db.commit()
    db.refresh(user)
    project = Project(user_id=user.id, name="Projet de référence lot B")
    db.add(project)
    db.commit()
    db.refresh(project)
    execution = Execution(project_id=project.id, user_id=user.id)
    db.add(execution)
    db.commit()
    db.refresh(execution)
    return {"user": user, "project": project, "execution": execution}


def _historique(db, t, agent_id, tours):
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    for i, (role, texte) in enumerate(tours):
        db.add(ProjectConversation(project_id=t["project"].id, execution_id=t["execution"].id,
                                   agent_id=agent_id, role=role, message=texte,
                                   created_at=base + timedelta(minutes=i)))
    db.commit()


class _Journal:
    """Espion de llm_logger.log_llm_interaction (n'écrit jamais en base)."""

    def __init__(self):
        self.lignes: list[dict] = []

    def __call__(self, **kwargs):
        self.lignes.append(kwargs)
        return len(self.lignes)


@pytest.fixture(autouse=True)
def journal_llm(monkeypatch):
    from app.services import llm_logger

    espion = _Journal()
    monkeypatch.setattr(llm_logger, "log_llm_interaction", espion)
    return espion


@pytest.fixture
def interrupteur(monkeypatch):
    def poser(valeur):
        if valeur is None:
            monkeypatch.delenv("DH_OPENUI_CHAT", raising=False)
        else:
            monkeypatch.setenv("DH_OPENUI_CHAT", valeur)
    poser(None)
    return poser


def _chat(client, t, agent_id, message, llm):
    with patch("app.services.llm_service.generate_llm_response", llm), \
            patch("app.services.change_request_service.generate_llm_response", _LLM('{"is_change_request": false}')):
        return client.post(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat",
                           json={"message": message, "agent_id": agent_id})


def _action(client, t, corps, llm):
    with patch("app.services.llm_service.generate_llm_response", llm):
        return client.post(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat/action", json=corps)


def _scenarios(client, db, t, llm_factory):
    """Les deux scénarios de la référence : Sophie avec historique, Marcus sans."""
    _historique(db, t, "sophie", [("user", "Bonjour Sophie, où en est le projet ?"),
                                  ("assistant", "Bonjour ! La phase 1 est terminée : 29 exigences.")])
    sorties = {}
    for cle, agent, message in (("sophie", "sophie", "Où en est la phase 2 ?"),
                                ("marcus", "marcus", "Quel arbitrage pour le stock SAP ?")):
        llm = llm_factory()
        r = _chat(client, t, agent, message, llm)
        assert r.status_code == 200, r.text
        sorties[cle] = {k: llm.appels[0].get(k) for k in CHAMPS}
    return sorties


# --------------------------------------------------------------------------
# 1. Contrôle négatif : interrupteur coupé → prompt identique à l'octet
# --------------------------------------------------------------------------

#: Mission F1 — F1.5 (05/12/2026) : le chat est ancré pour tous les agents, interrupteur
#: coupé compris (état réel, faits établis, consigne « je ne sais pas »). Ce bloc est
#: AJOUTÉ à la fin du prompt système ; tout ce qui le précède reste identique à
#: l'octet à la référence du lot B, et il ne contient rien d'OpenUI.
SEPARATEUR_F15 = "\n\n## CONTEXTE DU PROJET\n"


def _sans_ancrage_f15(sorties: dict) -> dict:
    from app.services import contexte_projet_chat as cpc
    propres = {}
    for cle, s in sorties.items():
        avant, sep, bloc = s["system_prompt"].partition(SEPARATEUR_F15)
        assert sep, f"{cle} : bloc F1.5 absent"
        assert cpc.ENTETE_ETAT in bloc and cpc.CONSIGNE_JE_NE_SAIS_PAS in bloc
        assert "openui" not in bloc.lower()
        propres[cle] = dict(s, system_prompt=avant)
    return propres


def test_interrupteur_coupe_prompt_identique_a_l_octet_a_la_reference(client, db_session, interrupteur):
    t = _tenant(db_session, "ref")
    _authentifier(t["user"])
    sorties = _sans_ancrage_f15(_scenarios(client, db_session, t, lambda: _LLM("Réponse simple.")))
    if os.environ.get("LOTB_ECRIRE_REFERENCE") == "1":
        REFERENCE.parent.mkdir(exist_ok=True)
        REFERENCE.write_text(json.dumps(sorties, ensure_ascii=False, indent=1), encoding="utf-8")
        pytest.skip("référence écrite (à faire une seule fois, sur le code d'avant le lot)")
    attendu = json.loads(REFERENCE.read_text(encoding="utf-8"))
    assert sorties == attendu
    # L'octet près, pas seulement l'égalité des dicts : on compare aussi l'encodage brut.
    for cle in attendu:
        assert sorties[cle]["system_prompt"].encode() == attendu[cle]["system_prompt"].encode()
        assert sorties[cle]["prompt"].encode() == attendu[cle]["prompt"].encode()


@pytest.mark.parametrize("valeur", ["0", "false", "off", ""])
def test_valeurs_explicites_de_coupure_donnent_la_reference(client, db_session, interrupteur, valeur):
    interrupteur(valeur)
    t = _tenant(db_session, f"off{valeur or 'vide'}")
    _authentifier(t["user"])
    sorties = _sans_ancrage_f15(_scenarios(client, db_session, t, lambda: _LLM("Réponse simple.")))
    assert sorties == json.loads(REFERENCE.read_text(encoding="utf-8"))


def test_valeur_inconnue_de_l_interrupteur_est_refusee_pas_devinee(interrupteur):
    from app.services import openui_chat

    interrupteur("peut-etre")
    with pytest.raises(ValueError, match="DH_OPENUI_CHAT"):
        openui_chat.openui_actif()


# --------------------------------------------------------------------------
# 2. Interrupteur activé : Sophie et Marcus seulement
# --------------------------------------------------------------------------

@exige_validateur
@pytest.mark.parametrize("agent", ["sophie", "marcus"])
def test_interrupteur_active_sophie_et_marcus_recoivent_le_prompt_openui(client, db_session, interrupteur, agent):
    from app.services import openui_chat

    interrupteur("1")
    t = _tenant(db_session, f"on-{agent}")
    _authentifier(t["user"])
    llm = _LLM("Réponse simple.")
    r = _chat(client, t, agent, "Bonjour", llm)
    assert r.status_code == 200, r.text
    prompt_openui = openui_chat.PROMPT_PATH.read_text(encoding="utf-8")
    assert "DecisionCard(" in prompt_openui and "QuestionForm(" in prompt_openui
    assert llm.appels[0]["system_prompt"].endswith("\n\n" + prompt_openui)


def test_interrupteur_active_un_autre_agent_garde_le_prompt_d_avant(client, db_session, interrupteur):
    """Contrôle négatif : Olivia ne reçoit pas le prompt OpenUI."""
    t = _tenant(db_session, "olivia")
    _authentifier(t["user"])
    llm_off = _LLM("x")
    _chat(client, t, "olivia", "Bonjour", llm_off)
    interrupteur("1")
    llm_on = _LLM("x")
    r = _chat(client, t, "olivia", "Bonjour", llm_on)
    assert r.status_code == 200, r.text
    assert llm_on.appels[0]["system_prompt"] == llm_off.appels[0]["system_prompt"]
    assert "openui-lang" not in llm_on.appels[0]["system_prompt"]


# --------------------------------------------------------------------------
# 3. Réponse OpenUI valide : stockage avec marqueur, historique, modèle
# --------------------------------------------------------------------------

@exige_validateur
def test_reponse_openui_valide_stockee_avec_marqueur_et_relue(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "valide")
    _authentifier(t["user"])
    llm = _LLM(PROGRAMME_VALIDE)
    r = _chat(client, t, "marcus", "Présente-moi l'arbitrage du stock.", llm)
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["format"] == "openui"
    assert len(llm.appels) == 1, "un programme valide ne doit pas être renvoyé au modèle"

    stocke = db_session.query(ProjectConversation).filter_by(id=corps["message_id"]).one()
    assert stocke.message.startswith("]]>openui:content?library=digital-humans%401.0.0\n")
    assert stocke.message.endswith("\n]]>openui:end")
    assert PROGRAMME_VALIDE in stocke.message, "le programme doit être stocké tel quel"

    h = client.get(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat/history?agent_id=marcus").json()
    dernier = h["messages"][-1]
    assert dernier["format"] == "openui" and dernier["id"] == corps["message_id"]
    assert dernier["content"] == PROGRAMME_VALIDE
    assert "]]>openui:" not in json.dumps(h)

    # Tour suivant : le modèle relit son programme, jamais les marqueurs.
    llm2 = _LLM("D'accord.")
    _chat(client, t, "marcus", "Merci", llm2)
    assert PROGRAMME_VALIDE in llm2.appels[0]["prompt"]
    assert "]]>openui:" not in llm2.appels[0]["prompt"]


@exige_validateur
def test_reponse_texte_reste_du_texte_sans_marqueur(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "texte")
    _authentifier(t["user"])
    llm = _LLM("Simple réponse en texte.")
    r = _chat(client, t, "sophie", "Bonjour", llm)
    assert r.json()["format"] == "text"
    stocke = db_session.query(ProjectConversation).filter_by(id=r.json()["message_id"]).one()
    assert stocke.message == "Simple réponse en texte."
    assert len(llm.appels) == 1


# --------------------------------------------------------------------------
# 4. Programme invalide : un renvoi, puis repli texte visible et tracé
# --------------------------------------------------------------------------

@exige_validateur
def test_programme_invalide_un_seul_renvoi_de_l_erreur_puis_succes(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "renvoi")
    _authentifier(t["user"])
    llm = _LLM(PROGRAMME_INVALIDE, PROGRAMME_VALIDE)
    r = _chat(client, t, "marcus", "L'arbitrage ?", llm)
    assert r.status_code == 200, r.text
    assert len(llm.appels) == 2
    second = llm.appels[1]["prompt"]
    assert PROGRAMME_INVALIDE in second, "le modèle doit relire sa réponse fautive"
    assert "missing-required" in second and "/description" in second, "l'erreur de l'analyseur doit être renvoyée"
    assert r.json()["format"] == "openui"
    stocke = db_session.query(ProjectConversation).filter_by(id=r.json()["message_id"]).one()
    assert PROGRAMME_VALIDE in stocke.message and PROGRAMME_INVALIDE not in stocke.message


@exige_validateur
def test_programme_encore_invalide_repli_texte_avec_mention_et_journal(client, db_session, interrupteur, caplog):
    from app.services import openui_chat

    interrupteur("1")
    t = _tenant(db_session, "repli")
    _authentifier(t["user"])
    llm = _LLM(PROGRAMME_INVALIDE, PROGRAMME_INVALIDE, "ne doit jamais être demandé")
    with caplog.at_level(logging.WARNING):
        r = _chat(client, t, "marcus", "L'arbitrage ?", llm)
    assert r.status_code == 200, r.text
    assert len(llm.appels) == 2, "jamais plus d'un renvoi"
    corps = r.json()
    assert corps["format"] == "text"
    assert openui_chat.MENTION_REPLI in corps["response"], "la mention doit être visible du client"
    stocke = db_session.query(ProjectConversation).filter_by(id=corps["message_id"]).one()
    assert openui_chat.MENTION_REPLI in stocke.message and "]]>openui:" not in stocke.message
    traces = [r for r in caplog.records if "[OpenUI]" in r.getMessage() and r.levelno >= logging.WARNING]
    assert traces, "le repli doit laisser une trace en journal"
    assert "missing-required" in traces[-1].getMessage()


def test_validateur_indisponible_refus_avant_tout_appel_facture(client, db_session, interrupteur, monkeypatch):
    from app.services import openui_chat

    interrupteur("1")
    monkeypatch.setattr(openui_chat, "VALIDATEUR_PATH", Path("/nexiste/pas/openui-valider.mjs"))
    t = _tenant(db_session, "sansvalid")
    _authentifier(t["user"])
    llm = _LLM(PROGRAMME_VALIDE)
    r = _chat(client, t, "marcus", "L'arbitrage ?", llm)
    assert r.status_code == 503, r.text
    assert "OpenUI" in r.text
    assert llm.appels == [], "un appel LLM a été facturé alors que la réponse ne pouvait pas être contrôlée"


# --------------------------------------------------------------------------
# 5. Événement structuré
# --------------------------------------------------------------------------

def _carte_marcus(client, db, t):
    r = _chat(client, t, "marcus", "Présente-moi l'arbitrage du stock.", _LLM(PROGRAMME_VALIDE))
    assert r.status_code == 200 and r.json()["format"] == "openui", r.text
    return r.json()["message_id"]


DECISION = {"kind": "decision", "decision": "Stock SAP", "option_id": "copie", "option_label": "Copie synchronisée"}


@exige_validateur
def test_evenement_structure_arrive_a_marcus_dans_son_tour_suivant(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "action")
    _authentifier(t["user"])
    mid = _carte_marcus(client, db_session, t)
    llm = _LLM("Bien noté : copie synchronisée.")
    r = _action(client, t, {"agent_id": "marcus", "message_id": mid,
                            "message": "Choix : Copie synchronisée", "context": DECISION}, llm)
    assert r.status_code == 200, r.text
    assert len(llm.appels) == 1
    prompt = llm.appels[0]["prompt"]
    assert "Client: Choix : Copie synchronisée\ncontext and form values = " in prompt
    attendu = json.dumps(["User clicked: Choix : Copie synchronisée", {}, DECISION], ensure_ascii=False)
    assert attendu in prompt, "la décision structurée doit arriver telle quelle au modèle"
    assert llm.appels[0]["user_id"] == t["user"].id, "le tour doit être facturé au propriétaire"

    h = client.get(f"/api/pm-orchestrator/executions/{t['execution'].id}/chat/history?agent_id=marcus").json()
    carte = next(m for m in h["messages"] if m["id"] == mid)
    assert carte["reponse_ui"]["message"] == "Choix : Copie synchronisée"
    action = next(m for m in h["messages"] if m.get("format") == "openui_action")
    assert action["content"] == "Choix : Copie synchronisée" and action["context"] == DECISION


@exige_validateur
def test_tours_openui_journalises_dans_llm_interactions(client, db_session, interrupteur, journal_llm):
    """La mission exige que la décision soit visible dans llm_interactions ; le chat
    n'y écrivait rien. Chaque appel d'un tour OpenUI (renvoi compris) y est tracé."""
    interrupteur("1")
    t = _tenant(db_session, "journal")
    _authentifier(t["user"])
    r = _chat(client, t, "marcus", "L'arbitrage ?", _LLM(PROGRAMME_INVALIDE, PROGRAMME_VALIDE))
    mid = r.json()["message_id"]
    _action(client, t, {"agent_id": "marcus", "message_id": mid, "message": "Choix : Copie synchronisée",
                        "context": DECISION}, _LLM("Bien noté."))
    lignes = journal_llm.lignes
    # G1 : après le message (pas après le clic), la détection d'une demande de changement
    # est journalisée elle aussi (« chat_cr »).
    assert [l["agent_mode"] for l in lignes] == ["chat_openui", "chat_openui_corr", "chat_cr", "chat_openui"]
    assert all(l["execution_id"] == t["execution"].id and l["agent_id"] == "marcus" for l in lignes)
    assert PROGRAMME_INVALIDE in lignes[0]["response"] and PROGRAMME_VALIDE in lignes[1]["response"]
    assert json.dumps(DECISION, ensure_ascii=False) in lignes[3]["prompt"]


def test_interrupteur_coupe_le_tour_est_quand_meme_journalise(client, db_session, interrupteur, journal_llm):
    """Mission G / G1 (décision 1 de Sam, 05/12 : « le chat est toujours enregistré ») : ce
    test exigeait l'inverse (« interrupteur coupé, rien de plus dans llm_interactions »). Il
    est réécrit : interrupteur coupé, le tour est journalisé (mode « chat », exécution), sans
    rien d'OpenUI ; la détection de demande de changement l'est aussi (« chat_cr »)."""
    t = _tenant(db_session, "journal-off")
    _authentifier(t["user"])
    _chat(client, t, "marcus", "Bonjour", _LLM("Bonjour."))
    assert [l["agent_mode"] for l in journal_llm.lignes] == ["chat", "chat_cr"]
    tour = journal_llm.lignes[0]
    assert tour["execution_id"] == t["execution"].id and tour["agent_id"] == "marcus"
    assert "openui" not in tour["prompt"].lower()


@exige_validateur
def test_reponses_de_formulaire_arrivent_a_sophie(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "form")
    _authentifier(t["user"])
    r = _chat(client, t, "sophie", "Tes questions de cadrage ?", _LLM(FORMULAIRE_VALIDE))
    mid = r.json()["message_id"]
    reponses = {"kind": "answers", "form": "Cadrage", "answers": [
        {"id": "canaux", "label": "Quels canaux ?", "value": ["Magasins"]},
        {"id": "magasins", "label": "Combien de magasins ?", "value": 50}]}
    llm = _LLM("Merci pour vos réponses.")
    r = _action(client, t, {"agent_id": "sophie", "message_id": mid, "message": "Réponses envoyées",
                            "context": reponses}, llm)
    assert r.status_code == 200, r.text
    assert json.dumps(reponses, ensure_ascii=False) in llm.appels[0]["prompt"]


@exige_validateur
def test_evenement_refuse_pour_un_autre_utilisateur(client, db_session, interrupteur):
    interrupteur("1")
    a, b = _tenant(db_session, "a"), _tenant(db_session, "b")
    _authentifier(a["user"])
    mid = _carte_marcus(client, db_session, a)
    _authentifier(b["user"])
    llm = _LLM("ne doit pas être appelé")
    # B vise l'exécution de A : 404, comme le chat.
    r = _action(client, a, {"agent_id": "marcus", "message_id": mid, "message": "Choix : X", "context": DECISION}, llm)
    assert r.status_code == 404, r.text
    # B vise sa propre exécution avec le message de A : 404 aussi.
    r = _action(client, b, {"agent_id": "marcus", "message_id": mid, "message": "Choix : X", "context": DECISION}, llm)
    assert r.status_code == 404, r.text
    assert llm.appels == []
    assert db_session.query(ProjectConversation).filter_by(execution_id=b["execution"].id).count() == 0


@exige_validateur
def test_evenement_refuse_si_deja_repondu_ou_mauvais_agent(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "doublon")
    _authentifier(t["user"])
    mid = _carte_marcus(client, db_session, t)
    corps = {"agent_id": "marcus", "message_id": mid, "message": "Choix : Copie", "context": DECISION}
    assert _action(client, t, corps, _LLM("ok")).status_code == 200
    llm = _LLM("ne doit pas être appelé")
    r = _action(client, t, corps, llm)
    assert r.status_code == 409, r.text
    r = _action(client, t, {**corps, "agent_id": "sophie"}, llm)  # le message est à Marcus
    assert r.status_code == 404, r.text
    assert llm.appels == []


def test_evenement_refuse_interrupteur_coupe(client, db_session, interrupteur):
    t = _tenant(db_session, "coupe")
    _authentifier(t["user"])
    llm = _LLM("non")
    r = _action(client, t, {"agent_id": "marcus", "message_id": 1, "message": "Choix", "context": DECISION}, llm)
    assert r.status_code == 409, r.text
    assert llm.appels == []


@exige_validateur
def test_evenement_soumis_a_la_matrice_d_acces(client, db_session, interrupteur):
    """Un compte Free n'a pas `chat_full_team` : Marcus lui est refusé, sans appel facturé."""
    interrupteur("1")
    t = _tenant(db_session, "free", tier="free")
    _authentifier(t["user"])
    db_session.add(ProjectConversation(project_id=t["project"].id, execution_id=t["execution"].id,
                                       agent_id="marcus", role="assistant",
                                       message="]]>openui:content?library=digital-humans%401.0.0\n"
                                               + PROGRAMME_VALIDE + "\n]]>openui:end"))
    db_session.commit()
    mid = db_session.query(ProjectConversation).filter_by(execution_id=t["execution"].id).one().id
    llm = _LLM("non")
    r = _action(client, t, {"agent_id": "marcus", "message_id": mid, "message": "Choix", "context": DECISION}, llm)
    assert r.status_code == 403, r.text
    assert llm.appels == []


@exige_validateur
def test_evenement_de_forme_inconnue_refuse(client, db_session, interrupteur):
    interrupteur("1")
    t = _tenant(db_session, "forme")
    _authentifier(t["user"])
    mid = _carte_marcus(client, db_session, t)
    llm = _LLM("non")
    r = _action(client, t, {"agent_id": "marcus", "message_id": mid, "message": "Choix",
                            "context": {"kind": "autre_chose"}}, llm)
    assert r.status_code == 422, r.text
    r = _action(client, t, {"agent_id": "marcus", "message_id": mid, "message": "Choix",
                            "context": {"kind": "decision", "x": "y" * 9000}}, llm)
    assert r.status_code == 422, r.text
    assert llm.appels == []


# --------------------------------------------------------------------------
# 6. Validateur réel (Node + @openuidev/lang-core) et prompt versionné
# --------------------------------------------------------------------------

@exige_validateur
def test_validateur_reel_accepte_et_refuse():
    from app.services import openui_chat

    ok = openui_chat.valider(PROGRAMME_VALIDE)
    assert ok["format"] == "openui" and ok["valid"] is True, ok
    ko = openui_chat.valider(PROGRAMME_INVALIDE)
    assert ko["valid"] is False and {e["code"] for e in ko["errors"]} == {"missing-required"}
    texte = openui_chat.valider("Bonjour, rien à afficher.")
    assert texte["format"] == "text"
    hors_bloc = openui_chat.valider("root = Panel([])")
    assert hors_bloc["format"] == "openui" and hors_bloc["valid"] is False


def test_prompt_openui_versionne_avec_sa_commande_de_regeneration():
    from app.services import openui_chat

    assert openui_chat.PROMPT_PATH.is_file() and openui_chat.SPEC_PATH.is_file()
    lisezmoi = (openui_chat.PROMPT_PATH.parent / "LISEZMOI.md").read_text(encoding="utf-8")
    assert "openui --no-telemetry generate" in lisezmoi
    spec = json.loads(openui_chat.SPEC_PATH.read_text(encoding="utf-8"))
    assert spec["root"] == "Panel"
    assert set(spec["components"]) >= {"Panel", "DecisionCard", "Option", "QuestionForm", "Question",
                                       "StatusBoard", "Indicator", "Step", "Alert"}
