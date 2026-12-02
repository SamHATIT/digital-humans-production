"""
UI adaptative, lot A / A3 — le retour du client est relu par l'agent qui relance.

Le defaut (constate le 02/12/2026, `validation_gate_routes._tracer_annotations_non_relues`) :
les annotations d'un rejet etaient ecrites dans `execution.validation_history`
et **aucun agent ne les relisait**. La relance repartait sans le retour du
client. Meme famille pour les deux validations qui ne passent pas par les
portes configurables (BR, architecture) : elles ne gardaient aucune trace.

Ce que ces tests portent :

1. **le test rouge** — un rejet commente sur une porte, puis la relance de
   l'agent concerne par `PMOrchestratorServiceV2._run_agent` : le prompt
   **reellement envoye au LLM** (capture au niveau `generate_llm_response` du
   module de l'agent) contient le commentaire, sous l'en-tete du retour client ;
2. **le controle negatif** — une validation sans annotation, ou une
   approbation, laisse le prompt **identique a l'octet pres** a celui d'une
   execution sans historique ;
3. **le ciblage** — un commentaire sur BR-002 n'entre pas dans le prompt du lot
   BR-001 ; un commentaire sur `data_model` n'entre pas dans le patch de
   `security_model` ;
4. **les routes** — annotations structurees acceptees et stockees, texte libre
   toujours accepte, types que personne ne relira refuses (regle 6).

L'assertion porte sur l'en-tete `RETOUR DU CLIENT` **et** sur le commentaire :
pour Elena/Jordan/Aisha, l'entree JSON est recopiee dans le prompt ; un
commentaire glisse dans l'entree y apparaitrait sans etre presente comme un
retour a traiter. L'en-tete prouve l'injection explicite.
"""
import asyncio
import importlib
import json

import pytest

from app.main import app
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.utils.dependencies import (
    get_current_user,
    get_current_user_from_token_or_header,
)

ENTETE = "RETOUR DU CLIENT"

# agent_id orchestrateur -> (module de l'agent, mode de relance, entree minimale)
AGENTS = {
    "ba": (
        "agents.roles.salesforce_business_analyst",
        None,
        {"business_requirement": {"id": "BR-001", "title": "Compte client", "description": "Creer le compte."}},
    ),
    "architect": (
        "agents.roles.salesforce_solution_architect",
        "patch",
        {"section_key": "data_model", "current_section": {"custom_objects": []}, "fix_instructions": []},
    ),
    "qa": ("agents.roles.salesforce_qa_tester", "spec", {"focus": "quality_assurance", "architecture": {}}),
    "devops": ("agents.roles.salesforce_devops", "spec", {"focus": "deployment_cicd", "architecture": {}}),
    "data": ("agents.roles.salesforce_data_migration", "spec", {"focus": "data_migration", "architecture": {}}),
    "trainer": ("agents.roles.salesforce_trainer", "sds_strategy", {"focus": "training_adoption", "architecture": {}}),
}


# --------------------------------------------------------------------------
# Outillage
# --------------------------------------------------------------------------

def _user(db, email="lot-a-retour@example.test"):
    user = User(email=email, hashed_password="x", name="Lot A", subscription_tier="team")
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _execution(db, user, status=ExecutionStatus.RUNNING, history=None, pending=None):
    project = Project(user_id=user.id, name="Lot A retour client")
    db.add(project)
    db.commit()
    db.refresh(project)
    execution = Execution(
        project_id=project.id,
        user_id=user.id,
        selected_agents=["pm", "ba", "architect", "qa", "devops", "data", "trainer"],
        agent_execution_status={},
        status=status,
        validation_history=history or [],
        pending_validation=pending,
    )
    db.add(execution)
    db.commit()
    db.refresh(execution)
    return execution


@pytest.fixture
def prompts(monkeypatch):
    """Capture le prompt au dernier point avant le fournisseur LLM."""
    vus = []

    def _faux_llm(*args, **kwargs):
        prompt = kwargs.get("prompt", args[0] if args else "")
        vus.append(prompt)
        return {
            "content": json.dumps({"use_cases": []}),
            "tokens_used": 10,
            "input_tokens": 5,
            "model": "faux",
            "provider": "faux",
            "cost_usd": 0.0,
        }

    for module_name, _, _ in AGENTS.values():
        module = importlib.import_module(module_name)
        monkeypatch.setattr(module, "generate_llm_response", _faux_llm, raising=False)
        monkeypatch.setattr(module, "LLM_SERVICE_AVAILABLE", True, raising=False)
        monkeypatch.setattr(module, "RAG_AVAILABLE", False, raising=False)
        for nom in dir(module):
            classe = getattr(module, nom)
            if isinstance(classe, type) and hasattr(classe, "_log_interaction"):
                monkeypatch.setattr(classe, "_log_interaction", lambda self, *a, **k: None)
            if isinstance(classe, type) and hasattr(classe, "_get_rag_context"):
                monkeypatch.setattr(classe, "_get_rag_context", lambda self, *a, **k: "")
    return vus


def _lancer(db, execution, agent_id, input_data=None, mode="__defaut__"):
    """Relance un agent comme le fait l'orchestrateur, rend le prompt envoye."""
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2

    _, mode_defaut, entree = AGENTS[agent_id]
    service = PMOrchestratorServiceV2(db)
    asyncio.run(
        service._run_agent(
            agent_id=agent_id,
            input_data=input_data if input_data is not None else entree,
            execution_id=execution.id,
            project_id=execution.project_id,
            mode=mode_defaut if mode == "__defaut__" else mode,
        )
    )


def _annotation(element_id, type_livrable, commentaire, statut="a_modifier"):
    return {
        "element_id": element_id,
        "type_livrable": type_livrable,
        "statut": statut,
        "commentaire": commentaire,
    }


# Pour chaque agent : la decision qui doit le faire relire, et le commentaire.
DECISIONS = {
    "ba": {
        "gate": "after_br_extraction",
        "approved": True,  # BR validees ; les commentaires guident Olivia
        "annotations": [_annotation("BR-001", "business_requirement", "Ajouter le cas du client professionnel BR1-7f3")],
    },
    "architect": {
        "gate": "after_architecture",
        "approved": False,
        "annotations": [_annotation("data_model:Contrat__c", "architecture", "Le contrat doit etre en master-detail ARCH-7f3")],
    },
    "qa": {
        "gate": "after_expert_specs",
        "approved": False,
        "annotations": [_annotation("qa", "expert_spec", "Ajouter les tests de charge QA-7f3")],
    },
    "devops": {
        "gate": "after_expert_specs",
        "approved": False,
        "annotations": [_annotation("devops", "expert_spec", "Pipeline GitHub Actions et non Jenkins OPS-7f3")],
    },
    "data": {
        "gate": "after_expert_specs",
        "approved": False,
        "annotations": [_annotation("data", "expert_spec", "Migrer aussi l'historique 2019 DATA-7f3")],
    },
    "trainer": {
        "gate": "after_expert_specs",
        "approved": False,
        "annotations": [_annotation("trainer", "expert_spec", "Formation en presentiel a Lyon TRN-7f3")],
    },
}


def _commentaire(agent_id):
    return DECISIONS[agent_id]["annotations"][0]["commentaire"]


# --------------------------------------------------------------------------
# 1. Le test rouge : le commentaire est dans le prompt de relance
# --------------------------------------------------------------------------

@pytest.mark.parametrize("agent_id", sorted(AGENTS))
def test_le_commentaire_du_rejet_est_dans_le_prompt_de_relance(db_session, prompts, agent_id):
    user = _user(db_session)
    execution = _execution(db_session, user, history=[DECISIONS[agent_id]])

    _lancer(db_session, execution, agent_id)

    assert prompts, f"{agent_id} : aucun appel LLM capture"
    prompt = prompts[-1]
    assert ENTETE in prompt, f"{agent_id} : pas de section « {ENTETE} » dans le prompt de relance"
    assert _commentaire(agent_id) in prompt, (
        f"{agent_id} : le commentaire du client n'est pas dans le prompt de relance"
    )


def test_le_texte_libre_historique_est_aussi_relu(db_session, prompts):
    """Compatibilite : l'interface actuelle envoie une chaine, pas une liste."""
    user = _user(db_session)
    execution = _execution(
        db_session, user,
        history=[{"gate": "after_expert_specs", "approved": False, "annotations": "Revoir la volumetrie LIBRE-7f3"}],
    )
    _lancer(db_session, execution, "qa")
    assert ENTETE in prompts[-1]
    assert "Revoir la volumetrie LIBRE-7f3" in prompts[-1]


# --------------------------------------------------------------------------
# 2. Controle negatif : sans annotation, le prompt ne bouge pas d'un octet
# --------------------------------------------------------------------------

@pytest.mark.parametrize("agent_id", sorted(AGENTS))
def test_une_validation_sans_annotation_ne_modifie_pas_le_prompt(db_session, prompts, agent_id):
    user = _user(db_session)
    sans_historique = _execution(db_session, user)
    _lancer(db_session, sans_historique, agent_id)
    reference = prompts[-1]

    decision = dict(DECISIONS[agent_id], annotations=None)
    sans_annotation = _execution(db_session, user, history=[decision])
    _lancer(db_session, sans_annotation, agent_id)

    assert ENTETE not in reference
    assert prompts[-1] == reference, f"{agent_id} : une decision sans annotation a modifie le prompt"


@pytest.mark.parametrize("agent_id", ["architect", "qa"])
def test_une_approbation_n_est_pas_relue(db_session, prompts, agent_id):
    """Une porte approuvee ne relance pas l'agent : rien a lui transmettre."""
    user = _user(db_session)
    sans_historique = _execution(db_session, user)
    _lancer(db_session, sans_historique, agent_id)
    reference = prompts[-1]

    decision = dict(DECISIONS[agent_id], approved=True)
    approuvee = _execution(db_session, user, history=[decision])
    _lancer(db_session, approuvee, agent_id)
    assert prompts[-1] == reference


def test_seule_la_derniere_decision_compte(db_session, prompts):
    """Un rejet suivi d'une approbation : le rejet a deja ete traite."""
    user = _user(db_session)
    sans_historique = _execution(db_session, user)
    _lancer(db_session, sans_historique, "qa")
    reference = prompts[-1]

    execution = _execution(
        db_session, user,
        history=[DECISIONS["qa"], {"gate": "after_expert_specs", "approved": True, "annotations": None}],
    )
    _lancer(db_session, execution, "qa")
    assert prompts[-1] == reference


def test_les_elements_ok_seuls_ne_modifient_pas_le_prompt(db_session, prompts):
    user = _user(db_session)
    sans_historique = _execution(db_session, user)
    _lancer(db_session, sans_historique, "ba")
    reference = prompts[-1]

    execution = _execution(
        db_session, user,
        history=[{
            "gate": "after_br_extraction", "approved": True,
            "annotations": [_annotation("BR-001", "business_requirement", None, statut="ok")],
        }],
    )
    _lancer(db_session, execution, "ba")
    assert prompts[-1] == reference


def test_un_mode_qui_n_est_pas_une_relance_ne_recoit_rien(db_session, prompts):
    """Marcus en mode `wbs` apres un rejet d'architecture : pas de retour."""
    user = _user(db_session)
    execution = _execution(db_session, user, history=[DECISIONS["architect"]])
    _lancer(db_session, execution, "architect", input_data={"gaps": [], "architecture": {}}, mode="wbs")
    assert ENTETE not in prompts[-1]


# --------------------------------------------------------------------------
# 3. Ciblage
# --------------------------------------------------------------------------

def test_un_commentaire_sur_un_autre_br_n_entre_pas_dans_le_lot(db_session, prompts):
    user = _user(db_session)
    execution = _execution(
        db_session, user,
        history=[{
            "gate": "after_br_extraction", "approved": True,
            "annotations": [
                _annotation("BR-001", "business_requirement", "Pour BR-001 CIBLE-A"),
                _annotation("BR-002", "business_requirement", "Pour BR-002 CIBLE-B"),
            ],
        }],
    )
    _lancer(db_session, execution, "ba")
    assert "CIBLE-A" in prompts[-1]
    assert "CIBLE-B" not in prompts[-1]


def test_un_commentaire_de_section_ne_va_qu_au_patch_de_cette_section(db_session, prompts):
    user = _user(db_session)
    execution = _execution(db_session, user, history=[DECISIONS["architect"]])
    _lancer(
        db_session, execution, "architect",
        input_data={"section_key": "security_model", "current_section": {}, "fix_instructions": []},
    )
    assert "ARCH-7f3" not in prompts[-1]

    _lancer(db_session, execution, "architect")  # section data_model
    assert "ARCH-7f3" in prompts[-1]


def test_un_commentaire_global_d_architecture_va_a_toutes_les_sections(db_session, prompts):
    user = _user(db_session)
    execution = _execution(
        db_session, user,
        history=[{
            "gate": "after_architecture", "approved": False,
            "annotations": [_annotation("architecture", "architecture", "Privilegier le declaratif GLOBAL-7f3")],
        }],
    )
    _lancer(
        db_session, execution, "architect",
        input_data={"section_key": "security_model", "current_section": {}, "fix_instructions": []},
    )
    assert "GLOBAL-7f3" in prompts[-1]


def test_les_sections_commentees_sont_revisees_meme_sans_ecart_d_emma():
    """Sans ce point, un commentaire sur une section qu'Emma juge couverte
    n'entrerait dans aucun appel de Marcus : le mode patch ne revise que les
    sections qui ont des ecarts."""
    from app.services.retour_client import sections_a_reviser

    decision = {
        "gate": "after_architecture", "approved": False,
        "annotations": [
            _annotation("data_model:Contrat__c", "architecture", "a"),
            _annotation("security_model", "architecture", "b"),
            _annotation("integration_points", "architecture", None, statut="ok"),
        ],
    }
    gaps = {"automation_design": [{"what_is_missing": "flow"}]}
    fusion = sections_a_reviser(gaps, [decision])
    assert set(fusion) == {"automation_design", "data_model", "security_model"}
    assert fusion["automation_design"] == [{"what_is_missing": "flow"}]
    assert fusion["data_model"] == []

    # controle : sans decision, rien n'est ajoute
    assert sections_a_reviser(gaps, []) == gaps


# --------------------------------------------------------------------------
# 4. Routes
# --------------------------------------------------------------------------

GATE_URL = "/api/pm-orchestrator/execute/{eid}/validation-gate/submit"
RESUME_URL = "/api/pm-orchestrator/execute/{eid}/resume"


def _auth(user):
    async def _override():
        return user

    app.dependency_overrides[get_current_user] = _override
    app.dependency_overrides[get_current_user_from_token_or_header] = _override


@pytest.fixture
def enfiles(monkeypatch):
    calls = []

    class _Job:
        job_id = "test-job"

    class _Pool:
        async def enqueue_job(self, name, *a, **kw):
            calls.append({"name": name, "kwargs": kw})
            return _Job()

    async def _get_pool():
        return _Pool()

    for cible in (
        "app.api.routes.orchestrator.validation_gate_routes.get_redis_pool",
        "app.api.routes.orchestrator.execution_routes.get_redis_pool",
    ):
        monkeypatch.setattr(cible, _get_pool, raising=False)
    return calls


def _attente(db, user, gate, status):
    return _execution(
        db, user, status=status,
        pending={"gate": gate, "gate_label": gate, "deliverables": {}},
    )


def test_porte_accepte_et_stocke_des_annotations_structurees(client, db_session, enfiles):
    user = _user(db_session)
    execution = _attente(db_session, user, "after_expert_specs", ExecutionStatus.WAITING_EXPERT_VALIDATION)
    _auth(user)
    annotations = DECISIONS["qa"]["annotations"] + [_annotation("devops", "expert_spec", None, statut="ok")]

    r = client.post(GATE_URL.format(eid=execution.id), json={"approved": False, "annotations": annotations})
    assert r.status_code == 200, r.text
    assert r.json()["annotations_applied"] is True

    db_session.refresh(execution)
    derniere = execution.validation_history[-1]
    assert derniere["gate"] == "after_expert_specs"
    assert derniere["approved"] is False
    assert derniere["annotations"] == annotations
    assert len(enfiles) == 1


def test_porte_refuse_un_type_que_personne_ne_relira(client, db_session, enfiles):
    """Le SDS est rendu depuis la base, sans LLM : un commentaire de section ne
    peut atteindre aucun prompt. Il est refuse, pas avale."""
    user = _user(db_session)
    execution = _attente(db_session, user, "after_sds_generation", ExecutionStatus.WAITING_SDS_VALIDATION)
    _auth(user)

    r = client.post(
        GATE_URL.format(eid=execution.id),
        json={"approved": False, "annotations": [_annotation("section-4", "sds_section", "x")]},
    )
    assert r.status_code == 400, r.text
    assert enfiles == []
    db_session.refresh(execution)
    assert execution.pending_validation, "la porte ne doit pas etre consommee par un refus"


def test_porte_refuse_une_approbation_avec_elements_a_modifier(client, db_session, enfiles):
    user = _user(db_session)
    execution = _attente(db_session, user, "after_expert_specs", ExecutionStatus.WAITING_EXPERT_VALIDATION)
    _auth(user)
    r = client.post(
        GATE_URL.format(eid=execution.id),
        json={"approved": True, "annotations": DECISIONS["qa"]["annotations"]},
    )
    assert r.status_code == 400, r.text
    assert enfiles == []


def test_porte_refuse_un_statut_inconnu(client, db_session, enfiles):
    user = _user(db_session)
    execution = _attente(db_session, user, "after_expert_specs", ExecutionStatus.WAITING_EXPERT_VALIDATION)
    _auth(user)
    r = client.post(
        GATE_URL.format(eid=execution.id),
        json={"approved": False, "annotations": [_annotation("qa", "expert_spec", "x", statut="peut-etre")]},
    )
    assert r.status_code == 422, r.text


def test_reprise_br_enregistre_les_annotations(client, db_session, enfiles):
    user = _user(db_session)
    execution = _execution(db_session, user, status=ExecutionStatus.WAITING_BR_VALIDATION)
    _auth(user)
    annotations = DECISIONS["ba"]["annotations"]

    r = client.post(RESUME_URL.format(eid=execution.id), json={"annotations": annotations})
    assert r.status_code == 202, r.text
    db_session.refresh(execution)
    derniere = execution.validation_history[-1]
    assert derniere["gate"] == "after_br_extraction"
    assert derniere["annotations"] == annotations
    assert enfiles and enfiles[-1]["name"] == "execute_sds_task"


def test_reprise_br_sans_annotation_trace_une_decision_vide(client, db_session, enfiles):
    """Une validation sans commentaire remplace un retour plus ancien."""
    user = _user(db_session)
    execution = _execution(db_session, user, status=ExecutionStatus.WAITING_BR_VALIDATION)
    _auth(user)
    r = client.post(RESUME_URL.format(eid=execution.id))
    assert r.status_code == 202, r.text
    db_session.refresh(execution)
    assert execution.validation_history[-1]["gate"] == "after_br_extraction"
    assert execution.validation_history[-1]["annotations"] is None


def test_reprise_architecture_revise_enregistre_les_annotations(client, db_session, enfiles):
    user = _user(db_session)
    execution = _execution(db_session, user, status=ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION)
    _auth(user)
    annotations = DECISIONS["architect"]["annotations"]
    r = client.post(
        RESUME_URL.format(eid=execution.id),
        json={"action": "revise_architecture", "annotations": annotations},
    )
    assert r.status_code == 202, r.text
    db_session.refresh(execution)
    derniere = execution.validation_history[-1]
    assert derniere["gate"] == "after_architecture"
    assert derniere["approved"] is False
    assert derniere["annotations"] == annotations
    assert enfiles[-1]["name"] == "resume_architecture_task"


def test_reprise_architecture_refuse_une_section_inconnue(client, db_session, enfiles):
    user = _user(db_session)
    execution = _execution(db_session, user, status=ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION)
    _auth(user)
    r = client.post(
        RESUME_URL.format(eid=execution.id),
        json={"action": "revise_architecture", "annotations": [_annotation("plomberie", "architecture", "x")]},
    )
    assert r.status_code == 400, r.text
    assert enfiles == []


def test_reprise_architecture_approuvee_refuse_des_elements_a_modifier(client, db_session, enfiles):
    user = _user(db_session)
    execution = _execution(db_session, user, status=ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION)
    _auth(user)
    r = client.post(
        RESUME_URL.format(eid=execution.id),
        json={"action": "approve_architecture", "annotations": DECISIONS["architect"]["annotations"]},
    )
    assert r.status_code == 400, r.text
    assert enfiles == []
