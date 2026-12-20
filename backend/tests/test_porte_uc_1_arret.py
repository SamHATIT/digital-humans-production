"""Mission porte des cas d'usage (20/12/2026), §0.1 et §1 — l'exécution s'arrête après Olivia.

Défaut (lu le 20/12 sur b56a100) : `validation_gate_service.DEFAULT_VALIDATION_GATES` n'a que deux
portes actives (`after_br_extraction`, `after_architecture`) ; après les UC d'Olivia,
`execute_workflow` enchaîne sur Emma. Le bouton « Valider les cas d'usage » du studio n'envoie
qu'un message au chat d'Olivia.

Attendu :
- porte `after_use_cases` active par défaut ; l'exécution s'arrête sur
  `waiting_use_case_validation` après Olivia ; aucun appel d'Emma ni de Marcus avant la décision ;
- une reprise du job pendant la porte (redémarrage, reprise d'une exécution FAILED) repose la
  porte au lieu de lancer Emma ;
- une fois la porte approuvée, la reprise part à Emma (`phase2_5`) ;
- une exécution ancienne sans porte (aucune revue ouverte) reprise en `phase2_5` continue comme
  avant ; un projet qui a coupé la porte ne s'arrête pas.

Méthode : `_run_agent` est le passage unique des appels d'agents (compté) ; le routeur est remplacé
par un faux qui échoue s'il est appelé hors agent.
"""
from __future__ import annotations

import pytest

from app.models.agent import Agent
from app.models.business_requirement import BusinessRequirement
from app.models.deliverable_item import DeliverableItem
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2


class ArretControle(Exception):
    pass


@pytest.fixture
def montage(db_session):
    from app.services.agent_pk_resolver import reset_cache
    reset_cache()
    for nom in ("Sophie", "Olivia", "Emma", "Marcus", "Aisha", "Lucas", "Elena", "Jordan"):
        db_session.add(Agent(name=nom, description=f"Agent {nom}"))
    u = User(email="porte-uc@example.test", hashed_password="x", name="Porte UC", subscription_tier="team")
    db_session.add(u)
    db_session.commit()
    p = Project(user_id=u.id, name="Projet porte UC", description="d")
    db_session.add(p)
    db_session.commit()
    e = Execution(project_id=p.id, user_id=u.id, selected_agents=["pm", "ba", "research_analyst", "architect"],
                  agent_execution_status={}, status=ExecutionStatus.RUNNING, validation_history=[])
    db_session.add(e)
    db_session.commit()
    for i in range(3):
        db_session.add(BusinessRequirement(project_id=p.id, execution_id=e.id, br_id=f"BR-{i + 1:03d}",
                                           requirement=f"Exigence {i + 1}", order_index=i))
    db_session.commit()
    db_session.refresh(e)
    return {"user": u, "project": p, "execution": e}


@pytest.fixture
def agents(monkeypatch):
    """Faux agents : Olivia rend deux UC par BR du lot ; Emma rend un digest ; Marcus arrête la course."""
    appels: list = []
    vus_par_emma: list = []

    async def _faux(self, agent_id, mode=None, input_data=None, **kwargs):
        appels.append(agent_id)
        if agent_id == "ba":
            brs = input_data.get("business_requirements") or [input_data.get("business_requirement")]
            ucs = []
            for br in brs:
                n = br["id"][3:]
                ucs += [{"id": f"UC-{n}-0{k}", "parent_br": br["id"], "title": f"Cas {n}-{k}", "actor": "A"}
                        for k in (1, 2)]
            return {"success": True, "output": {"content": {"use_cases": ucs},
                                                "metadata": {"tokens_used": 10, "model": "faux"}}}
        if agent_id == "research_analyst":
            vus_par_emma.append([u.get("id") for u in input_data.get("use_cases", [])])
            return {"success": True, "output": {"content": {"by_requirement": {}}, "metadata": {"tokens_used": 1}}}
        if agent_id == "architect":
            raise ArretControle("Marcus atteint")
        return {"success": True, "output": {"content": {}, "metadata": {"tokens_used": 0}}}

    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent", _faux)

    async def _sans_org(self, execution_id, project=None):
        return {"success": False, "error": "test", "full_metadata": {}, "summary": {}}
    monkeypatch.setattr(PMOrchestratorServiceV2, "_get_salesforce_metadata", _sans_org)

    def _routeur_interdit(*a, **kw):
        raise AssertionError("aucun appel LLM hors agent pendant la porte")
    monkeypatch.setattr("app.services.llm_service.generate_llm_response", _routeur_interdit)
    return {"appels": appels, "emma": vus_par_emma}


async def _lancer(db, m, resume_from):
    return await PMOrchestratorServiceV2(db).execute_workflow(
        execution_id=m["execution"].id, project_id=m["project"].id,
        selected_agents=["pm", "ba", "research_analyst", "architect"], resume_from=resume_from)


def _relire(db, m) -> Execution:
    db.expire_all()
    return db.get(Execution, m["execution"].id)


@pytest.mark.asyncio
async def test_l_execution_s_arrete_apres_olivia(db_session, montage, agents):
    r = await _lancer(db_session, montage, "phase2")
    assert r["status"] == "waiting_use_case_validation"
    assert agents["appels"].count("ba") == 2          # 3 BR en lots de 2
    assert "research_analyst" not in agents["appels"]  # ni Emma
    assert "architect" not in agents["appels"]         # ni Marcus
    e = _relire(db_session, montage)
    assert e.status == ExecutionStatus.WAITING_USE_CASE_VALIDATION
    assert e.execution_state == "waiting_use_case_validation"
    assert e.last_completed_phase == "phase2_ba"
    assert e.revue_cas_usage is not None and e.revue_cas_usage["uc_initiaux"] == 6
    assert (e.pending_validation or {}).get("gate") == "after_use_cases"


@pytest.mark.asyncio
async def test_une_reprise_du_job_pendant_la_porte_la_repose(db_session, montage, agents):
    """Redémarrage du worker ou reprise d'une exécution FAILED : le checkpoint `phase2_ba` mène à
    `phase2_5` ; sans décision de la porte, Emma ne part pas, la porte est reposée."""
    await _lancer(db_session, montage, "phase2")
    agents["appels"].clear()
    e = _relire(db_session, montage)
    e.status = ExecutionStatus.FAILED   # ex. abandon au nettoyage des zombies
    e.execution_state = "failed"
    db_session.commit()
    r = await _lancer(db_session, montage, None)  # reprise automatique depuis le checkpoint
    assert r["status"] == "waiting_use_case_validation"
    assert agents["appels"] == []
    assert _relire(db_session, montage).status == ExecutionStatus.WAITING_USE_CASE_VALIDATION


@pytest.mark.asyncio
async def test_apres_approbation_la_reprise_part_a_emma(db_session, montage, agents):
    await _lancer(db_session, montage, "phase2")
    from app.services.validation_gate_service import ValidationGateService
    ValidationGateService(db_session).enregistrer_decision(montage["execution"].id, "after_use_cases", True, None)
    agents["appels"].clear()
    await _lancer(db_session, montage, "phase2_5")  # Marcus arrête la course (exécution FAILED)
    assert agents["appels"] == ["research_analyst", "architect"]  # pas d'Olivia, Emma puis Marcus


@pytest.mark.asyncio
async def test_controle_negatif_execution_ancienne_sans_porte(db_session, montage, agents):
    """Une exécution d'avant la porte (UC en base, aucune revue ouverte) reprise en `phase2_5`
    continue comme avant : Emma part tout de suite."""
    for k in (1, 2):
        db_session.add(DeliverableItem(execution_id=montage["execution"].id, agent_id="ba", parent_ref="BR-001",
                                       item_id=f"UC-001-0{k}", item_type="use_case",
                                       content_parsed={"id": f"UC-001-0{k}", "title": "t"},
                                       content_raw="{}", parse_success=True))
    db_session.commit()
    await _lancer(db_session, montage, "phase2_5")  # Marcus arrête la course (exécution FAILED)
    assert agents["appels"] == ["research_analyst", "architect"]


@pytest.mark.asyncio
async def test_controle_negatif_porte_coupee_par_le_projet(db_session, montage, agents):
    from app.services.validation_gate_service import ValidationGateService
    ValidationGateService(db_session).update_project_gates(montage["project"].id, {"after_use_cases": False})
    await _lancer(db_session, montage, "phase2")
    assert "research_analyst" in agents["appels"]


def test_la_porte_est_active_par_defaut():
    from app.services.validation_gate_service import DEFAULT_VALIDATION_GATES, GATE_LABELS
    assert DEFAULT_VALIDATION_GATES["after_use_cases"] is True
    assert "after_use_cases" in GATE_LABELS


def test_machine_a_etats():
    from app.services.execution_state import TRANSITIONS, ExecutionStateMachine
    assert "waiting_use_case_validation" in TRANSITIONS["sds_phase2_complete"]
    assert "waiting_use_case_validation" in TRANSITIONS["queued"]
    assert "sds_phase2_5_running" in TRANSITIONS["waiting_use_case_validation"]
    assert ExecutionStateMachine._map_to_legacy_status("waiting_use_case_validation") \
        == ExecutionStatus.WAITING_USE_CASE_VALIDATION


def test_une_attente_de_la_porte_n_est_pas_un_zombie():
    from app.services.pm_orchestrator_service_v2 import ZOMBIE_EXCLUSIONS
    assert ExecutionStatus.WAITING_USE_CASE_VALIDATION in ZOMBIE_EXCLUSIONS
