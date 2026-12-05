"""Mission F4 §1 (05/12/2026) — un agent pose une question à un autre, par l'orchestrateur.

Constat du 05/12 (exécution 196, rapport 1223) : Emma déclare manquants des éléments que la
conception de Marcus définit (GenAiPromptTemplate, flows de jalons « sans définition »…). Elle
n'avait aucun moyen de demander à Marcus « où est-ce ? » : elle tranchait seule.

Règles testées ici : passage obligé par un médiateur posé par l'orchestrateur ; nombre maximal
d'allers-retours par tâche ; budget en crédits ; délai ; échange enregistré, rattaché à
l'exécution et visible dans le fil ; jamais d'échange entre projets ; une réponse ne lève un
écart que par une citation vérifiée par script (même règle que F2.5).
Aucun appel réseau : la réponse de Marcus est simulée là où elle intervient.
"""
from __future__ import annotations

import copy
import json
import time

import pytest

from tests.f1_donnees import charger_exec196, contenu_livrable, donnees_exec196


@pytest.fixture(scope="module")
def data():
    return donnees_exec196()


def _reponse_marcus(ecarts_json, credits_modele="simule", jetons=(100, 50)):
    """Fabrique une fonction `repondre` simulée qui rend un contenu fixe."""
    def repondre(cible, question, ecarts, conception, execution_id, project_id):
        return {"content": ecarts_json, "metadata": {"model": credits_modele,
                                                     "input_tokens": jetons[0],
                                                     "tokens_used": sum(jetons)}}
    return repondre


def _mediateur(db_session, **k):
    from app.services import questions_agents as q
    k.setdefault("repondre", _reponse_marcus({"ecarts": [], "reponse": "rien"}))
    return q.Mediateur(execution_id=196, project_id=135, demandeur="research_analyst", mode="validate", **k)


# ── Médiateur : limites ─────────────────────────────────────────────────────

def test_f41_question_repondue_puis_enregistree_dans_le_fil_des_deux_agents(db_session):
    from app.models.project_conversation import ProjectConversation
    charger_exec196(db_session)
    med = _mediateur(db_session)
    r = med.demander("architect", "Où est le modèle de prompt de BR-020 ?")
    assert r["statut"] == "repondu", r
    assert r["tour"] == 1
    lignes = db_session.query(ProjectConversation).filter_by(execution_id=196).order_by(ProjectConversation.id).all()
    fils = {(l.agent_id, l.role) for l in lignes}
    assert ("emma", "question_agent") in fils and ("emma", "reponse_agent") in fils
    assert ("marcus", "question_agent") in fils and ("marcus", "reponse_agent") in fils
    assert all(l.project_id == 135 for l in lignes)
    q = next(l for l in lignes if l.agent_id == "emma" and l.role == "question_agent")
    assert "Emma" in q.message and "Marcus" in q.message and "BR-020" in q.message
    meta = json.loads(q.context_summary)
    assert meta["type"] == "question_agent" and meta["de"] == "emma" and meta["a"] == "marcus"


def test_f41_fil_visible_par_la_route_d_historique(db_session):
    """Le client voit l'échange dans le fil d'Emma (route du chat d'exécution)."""
    from app.api.routes.hitl_routes import get_agent_chat_history
    from app.models.user import User
    charger_exec196(db_session)
    _mediateur(db_session).demander("architect", "Où est le modèle de prompt de BR-020 ?")
    proprietaire = db_session.query(User).filter_by(id=2).one()
    h = get_agent_chat_history(196, agent_id="emma", db=db_session, current_user=proprietaire)
    roles = [m["role"] for m in h["messages"]]
    assert roles == ["question_agent", "reponse_agent"]
    assert "BR-020" in h["messages"][0]["content"]


def test_f41_nombre_maximal_d_allers_retours(db_session, monkeypatch):
    from app.services import questions_agents as q
    charger_exec196(db_session)
    monkeypatch.setattr(q, "credits_de_la_reponse", lambda db, meta: 1)
    med = _mediateur(db_session, max_tours=2)
    assert med.demander("architect", "q1")["statut"] == "repondu"
    assert med.demander("architect", "q2")["statut"] == "repondu"
    r = med.demander("architect", "q3")
    assert r["statut"] == "refusee" and "allers-retours" in r["motif"]
    # le refus est lui aussi dans le fil : jamais en silence
    from app.models.project_conversation import ProjectConversation
    refus = db_session.query(ProjectConversation).filter_by(execution_id=196, agent_id="emma",
                                                            role="refus_question").all()
    assert len(refus) == 1 and "allers-retours" in refus[0].message


def test_f41_budget_en_credits(db_session, monkeypatch):
    from app.services import questions_agents as q
    charger_exec196(db_session)
    monkeypatch.setattr(q, "credits_de_la_reponse", lambda db, meta: 120)
    med = _mediateur(db_session, budget_credits=200, max_tours=5)
    assert med.demander("architect", "q1")["credits"] == 120
    assert med.demander("architect", "q2")["statut"] == "repondu"      # 120 < 200 : la question part
    r = med.demander("architect", "q3")                                # 240 ≥ 200 : refusée
    assert r["statut"] == "refusee" and "budget" in r["motif"]
    assert med.credits_utilises == 240


def test_f41_credits_non_mesurables_arretent_les_questions(db_session):
    """Modèle sans tarif : la réponse est rendue, mais on ne pose plus de question à l'aveugle."""
    charger_exec196(db_session)
    med = _mediateur(db_session, repondre=_reponse_marcus({"ecarts": []}, credits_modele="modele-inconnu"),
                     max_tours=5)
    assert med.demander("architect", "q1")["statut"] == "repondu"
    r = med.demander("architect", "q2")
    assert r["statut"] == "refusee" and "non mesurables" in r["motif"]


def test_f41_delai(db_session):
    charger_exec196(db_session)

    def lent(*a, **k):
        time.sleep(2)
        return {"content": {}, "metadata": {}}
    med = _mediateur(db_session, repondre=lent, delai_s=0.3)
    r = med.demander("architect", "q1")
    assert r["statut"] == "refusee" and "délai" in r["motif"]


def test_f41_cible_non_autorisee_et_question_vide(db_session):
    charger_exec196(db_session)
    med = _mediateur(db_session)
    assert "cible" in med.demander("trainer", "q")["motif"]
    assert med.demander("research_analyst", "q")["statut"] == "refusee"   # pas à soi-même
    assert med.demander("architect", "  ")["statut"] == "refusee"


def test_f41_jamais_d_echange_entre_projets(db_session):
    """Un médiateur posé pour le projet 999 sur l'exécution 196 (projet 135) refuse tout,
    et n'écrit rien dans le fil d'un autre projet."""
    from app.models.project_conversation import ProjectConversation
    from app.services import questions_agents as q
    charger_exec196(db_session)
    appele = []
    med = q.Mediateur(execution_id=196, project_id=999, demandeur="research_analyst",
                      repondre=lambda *a, **k: appele.append(1))
    r = med.demander("architect", "q")
    assert r["statut"] == "refusee" and "projet" in r["motif"]
    assert appele == []
    assert db_session.query(ProjectConversation).count() == 0


def test_f41_contexte_mediateur_pose_et_retire():
    from app.services import questions_agents as q
    assert q.mediateur_courant() is None
    m = object()
    jeton = q.poser_mediateur(m)
    assert q.mediateur_courant() is m
    q.retirer_mediateur(jeton)
    assert q.mediateur_courant() is None


# ── Orchestrateur : le médiateur est posé pour chaque tâche ────────────────

def test_f41_orchestrateur_pose_un_mediateur_par_tache(db_session, monkeypatch):
    import asyncio
    from app.services import questions_agents as q
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    charger_exec196(db_session)
    vus = []

    async def faux_interne(self, agent_id, input_data, execution_id, project_id, mode=None):
        m = q.mediateur_courant()
        vus.append((m.execution_id, m.project_id, m.demandeur, m.mode))
        return {"success": True, "output": {}}
    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent_interne", faux_interne)
    orch = PMOrchestratorServiceV2(db_session)
    asyncio.run(orch._run_agent("research_analyst", {}, 196, 135, mode="validate"))
    asyncio.run(orch._run_agent("qa", {}, 196, 135, mode="spec"))
    assert vus == [(196, 135, "research_analyst", "validate"), (196, 135, "qa", "spec")]
    assert q.mediateur_courant() is None


# ── Emma : une question groupée à Marcus pour les écarts restants ──────────

def _valider(data, monkeypatch, mediateur, conception=None):
    from agents.roles import salesforce_research_analyst as m
    from app.services import questions_agents as q
    conception = conception or copy.deepcopy(contenu_livrable(data, 1217))
    ucs = [i["content_parsed"] for i in data["deliverable_items"] if i["item_type"] == "use_case"]
    brs = [{"id": b["br_id"], "priority": b["priority"]} for b in data["business_requirements"]]

    def faux_llm(self, prompt, system_prompt, max_tokens=0, temperature=0, execution_id=0):
        return json.dumps({"ecarts": []}), 10, 10, "simule", "simule", 0.0   # Emma ne lève rien seule
    monkeypatch.setattr(m.ResearchAnalystAgent, "_call_llm", faux_llm)
    monkeypatch.setattr(m.ResearchAnalystAgent, "_log_interaction", lambda self, **k: None)
    jeton = q.poser_mediateur(mediateur) if mediateur else None
    try:
        return m.ResearchAnalystAgent()._execute_validate(
            {"solution_design": conception, "use_cases": ucs, "business_requirements": brs}, 196, 135)["content"]
    finally:
        if jeton:
            q.retirer_mediateur(jeton)


class _FauxMediateur:
    def __init__(self, reponse):
        self.reponse, self.questions = reponse, []
        self.execution_id, self.project_id = 196, 135

    def demander(self, cible, question, ecarts=None, conception=None):
        self.questions.append({"cible": cible, "question": question, "ids": [e["id"] for e in ecarts or []]})
        if isinstance(self.reponse, str):
            return {"statut": "refusee", "motif": self.reponse, "tour": 1}
        return {"statut": "repondu", "reponse": self.reponse(ecarts), "tour": 1, "credits": 3}


def test_f41_emma_demande_a_marcus_et_leve_le_faux_ecart_par_citation_verifiee(data, monkeypatch):
    """KnowledgeArticleVersion (E-010 sur 1217) : faux écart que ni le programme ni Emma ne lèvent.
    Marcus répond avec un passage de SA conception qui le nomme : l'écart est levé, source Marcus."""
    def rep(ecarts):
        ident = next(e["id"] for e in ecarts if e["element_value"] == "KnowledgeArticleVersion")
        return {"ecarts": [{"id": ident, "statut": "present",
                            "citation": '"to":"Knowledge__kav","type":"Lookup","field":"KnowledgeArticleVersionId"'}]}
    med = _FauxMediateur(rep)
    sans = _valider(data, monkeypatch, None)
    avec = _valider(data, monkeypatch, med)
    assert med.questions and med.questions[0]["cible"] == "architect"
    assert len(med.questions) == 1                                   # une question groupée, pas une par écart
    leve = [l for l in avec["ecarts_leves"] if l["element_value"] == "KnowledgeArticleVersion"]
    assert leve and leve[0]["source"] == "marcus"
    assert avec["overall_coverage_score"] > sans["overall_coverage_score"]
    assert avec["questions"][0]["statut"] == "repondu" and avec["questions"][0]["leves"] == 1
    assert sans["questions"] == [{"statut": "non_posee", "motif": "aucun médiateur (appel hors orchestrateur)"}]


def test_f41_citation_de_marcus_non_retrouvee_est_refusee(data, monkeypatch):
    """Contrôle négatif : Marcus « affirme » couvert sans passage réel → rien n'est levé."""
    def rep(ecarts):
        return {"ecarts": [{"id": e["id"], "statut": "present",
                            "citation": f"{e['element_value']} est modélisé implicitement"} for e in ecarts]}
    sans = _valider(data, monkeypatch, None)
    avec = _valider(data, monkeypatch, _FauxMediateur(rep))
    assert avec["overall_coverage_score"] == sans["overall_coverage_score"]
    assert not [l for l in avec["ecarts_leves"] if l.get("source") == "marcus"]
    assert avec["questions"][0]["refusees"] == len(sans["critical_gaps"])


def test_f41_question_refusee_par_le_mediateur_est_dite_dans_le_rapport(data, monkeypatch):
    avec = _valider(data, monkeypatch, _FauxMediateur("budget de crédits atteint"))
    assert avec["questions"][0] == {"statut": "refusee", "motif": "budget de crédits atteint", "tour": 1}


def test_f41_marcus_mode_answer_question(data, monkeypatch):
    """Marcus répond d'après la conception reçue, en JSON ; le prompt porte la question et la conception."""
    from agents.roles import salesforce_solution_architect as sa
    vus = {}

    def faux_llm(self, prompt, system_prompt="", max_tokens=0, temperature=0, execution_id=0):
        vus.update(prompt=prompt, max_tokens=max_tokens)
        return json.dumps({"reponse": "voir relations", "ecarts": [{"id": "E-010", "statut": "present",
                                                                    "citation": "KnowledgeArticleVersionId"}]}), \
            30, 20, "simule", "simule", 0.0
    monkeypatch.setattr(sa.SolutionArchitectAgent, "_call_llm", faux_llm)
    monkeypatch.setattr(sa.SolutionArchitectAgent, "_log_interaction", lambda self, **k: None)
    conception = contenu_livrable(data, 1217)
    out = sa.SolutionArchitectAgent().run({"mode": "answer_question", "execution_id": 196, "project_id": 135,
                                           "input_content": json.dumps({
                                               "demandeur": "Emma", "question": "Où est KnowledgeArticleVersion ?",
                                               "ecarts": [{"id": "E-010", "element_type": "CustomObject",
                                                           "element_value": "KnowledgeArticleVersion"}],
                                               "conception": conception}, ensure_ascii=False)})
    assert out["success"], out
    assert out["content"]["ecarts"][0]["id"] == "E-010"
    assert "Où est KnowledgeArticleVersion ?" in vus["prompt"] and "E-010" in vus["prompt"]
    assert "Knowledge__kav" in vus["prompt"]                         # la conception est dans le prompt
    assert vus["max_tokens"] <= 16000


# ── Rejeu Bolt du 05/12 (F4) : une citation réduite au nom ne prouve rien ───

def test_f41_citation_reduite_au_nom_de_l_element_est_refusee(data):
    """Rejeu Bolt (preuves-f4/rejeu_questions_bolt) : Marcus « cite » `DH_SLA_Milestone_Violation_Action`,
    le nom seul. Le script F2.5 l'acceptait : le nom figure dans la conception. Cela prouve que le nom
    apparaît, pas que l'élément est couvert. Une citation doit porter du contexte autour du nom."""
    from app.services.couverture_typee import verifier_reponse_modele
    conception = contenu_livrable(data, 1222)
    ecart = [{"id": "GAP-001", "element_type": "automation", "element_value": "DH_SLA_Milestone_Violation_Action"}]
    nu = verifier_reponse_modele(ecart, {"ecarts": [{"id": "GAP-001", "statut": "present",
                                                     "citation": "DH_SLA_Milestone_Violation_Action"}]}, conception)
    assert nu["leves"] == [] and "réduite au nom" in nu["refuses"][0]["motif"]
    guillemets = verifier_reponse_modele(ecart, {"ecarts": [{"id": "GAP-001", "statut": "present",
                                                             "citation": '"DH_SLA_Milestone_Violation_Action"'}]},
                                         conception)
    assert guillemets["leves"] == []
    # contrôle positif : un vrai passage de 1222 qui nomme le flow et dit ce qu'il est
    passage = '"api_name":"DH_SLA_Milestone_Violation_Action"'
    from app.services.couverture_typee import texte_conception
    assert passage in texte_conception(conception)
    ok = verifier_reponse_modele(ecart, {"ecarts": [{"id": "GAP-001", "statut": "present", "citation": passage}]},
                                 conception)
    assert [l["id"] for l in ok["leves"]] == ["GAP-001"]


def test_f41_reponse_tronquee_refusee_sans_arreter_la_tache_du_demandeur(db_session):
    """Rejeu Bolt du 05/12 (F4) : la réponse de Marcus est coupée à max_tokens. F1.1 : une sortie
    tronquée n'est jamais transmise. Mais elle ne doit pas non plus arrêter la tâche d'Emma
    (le registre de l'orchestrateur lèverait SortieTronqueeError) : la question est refusée."""
    from app.services import troncature
    charger_exec196(db_session)

    def tronque(*a, **k):
        troncature.signaler({"agent_type": "architect", "max_tokens": 8000, "stop_reason": "max_tokens",
                             "model": "simule", "execution_id": 196})
        return {"content": {"ecarts": [{"id": "X", "statut": "present", "citation": "coupé"}]}, "metadata": {}}
    with troncature.registre() as registre_demandeur:
        r = _mediateur(db_session, repondre=tronque).demander("architect", "q")
    assert r["statut"] == "refusee" and "tronquée" in r["motif"]
    assert "reponse" not in r
    assert registre_demandeur == []
