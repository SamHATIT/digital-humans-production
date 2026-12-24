"""Mission WBS reprise (16/12/2026), §2 — un point de reprise « WBS seul ».

Défaut (studio, exécution 200) : la conception de Marcus a été approuvée par Sam à la porte
d'architecture (14:17:21), l'analyse d'écarts a abouti (livrable 1278, 14:23:31), puis le WBS a
échoué (14:32:05). `last_completed_phase` restait `phase3_3_coverage_gate`, que
`CHECKPOINT_TO_RESUME_POINT` traduit en `phase3` : le retry refaisait les appels Opus de Marcus
(conception, révision, écarts) et la conception que Sam avait validée. Aucun point de reprise
n'existait entre la porte et les experts.

Correctif :
- point de reprise SDS `phase3_5` : conception en vigueur, couverture d'Emma, écarts et
  `validation_history` conservés ; seul le WBS de Marcus (Sonnet) part, puis les experts ;
- checkpoint `phase3_4_gap`, posé après l'analyse d'écarts quand la porte a été franchie
  (approbation de Sam, ou approbation automatique ≥ 95 %) → `phase3_5` ;
- pour une exécution d'avant (checkpoint `phase3_3_coverage_gate`), le point est dérivé de l'état
  réel : dernière décision de la porte `after_architecture` = approuvée ET analyse d'écarts
  enregistrée après cette approbation et après la conception en vigueur. Sinon, la règle d'avant
  (`phase3`) ; un checkpoint inconnu reste refusé (409).

Preuve : `_run_agent` (point de passage unique des agents) est remplacé par un faux qui compte les
appels par agent et par mode ; le WBS y est celui de Marcus pour de vrai, nourri par les réponses
enregistrées de la 200 (`RejeuLots200`), dont on compte les appels LLM par tâche.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.main import app
from app.models.agent import Agent
from app.models.agent_deliverable import AgentDeliverable
from app.models.business_requirement import BRStatus, BusinessRequirement
from app.models.consentement_opus import ConsentementOpus
from app.models.consentement_opus_complement import ConsentementOpusComplement
from app.models.deliverable_item import DeliverableItem
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.services import pm_orchestrator_service_v2 as orch
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
from app.utils.dependencies import get_current_user, get_current_user_from_token_or_header
from tests.test_wbs_reprise_1_exec200 import RejeuLots200, r200  # noqa: F401

OPUS = "claude-opus-5-5"
T0 = datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc)


class ArretControle(Exception):
    """Arrête la course au premier expert : on a vu qui a été appelé."""


# ── Table des points de reprise ─────────────────────────────────────────────

def test_phase3_5_est_un_point_de_reprise_et_phase3_4_gap_un_checkpoint():
    assert "phase3_5" in orch.SDS_RESUME_POINTS
    assert orch.resolve_resume_point("phase3_5") == "phase3_5"
    assert orch.CHECKPOINT_TO_RESUME_POINT["phase3_4_gap"] == "phase3_5"
    o = orch.ORDRE_CHECKPOINTS
    assert o.index("phase3_3_coverage_gate_low") < o.index("phase3_4_gap") < o.index("phase3_wbs")
    assert not orch.checkpoint_recule("phase3_3_coverage_gate", "phase3_4_gap")
    assert orch.checkpoint_recule("phase3_wbs", "phase3_4_gap")


def test_un_checkpoint_inconnu_reste_refuse():
    with pytest.raises(orch.CheckpointInconnu):
        orch.point_de_reprise_exige("phase3_wbs_seul_inconnu")


# ── Montage : l'état de l'exécution 200 au moment de l'échec du WBS ─────────

@pytest.fixture
def etat_200(db_session, r200):  # noqa: F811
    from app.services.agent_pk_resolver import reset_cache
    reset_cache()
    for nom in ("Sophie", "Olivia", "Emma", "Marcus", "Diego", "Zara", "Raj", "Aisha", "Elena",
                "Jordan", "Lucas"):
        db_session.add(Agent(name=nom, description=f"Agent {nom}"))
    db_session.commit()
    pk = {a.name: a.id for a in db_session.query(Agent).all()}
    user = User(email="wbs-reprise@example.test", hashed_password="x", name="WBS reprise",
                subscription_tier="team")
    db_session.add(user)
    db_session.commit()
    project = Project(user_id=user.id, name="Cycles Fontanel (test)", description="reprise WBS")
    db_session.add(project)
    db_session.commit()
    execution = Execution(
        project_id=project.id, user_id=user.id, status=ExecutionStatus.FAILED,
        selected_agents=["pm", "ba", "research_analyst", "architect", "apex", "lwc", "admin", "qa",
                         "devops", "data", "trainer"],
        agent_execution_status={"architect": {"state": "running", "message": "Creating work breakdown..."}},
        last_completed_phase="phase3_3_coverage_gate",
        validation_history=[
            {"gate": "after_br_extraction", "approved": True, "decided_at": (T0 - timedelta(minutes=40)).isoformat()},
            {"gate": "after_architecture", "approved": True, "decided_at": (T0 + timedelta(minutes=17)).isoformat()},
        ],
    )
    db_session.add(execution)
    db_session.commit()
    db_session.add(BusinessRequirement(project_id=project.id, execution_id=execution.id, br_id="BR-001",
                                       requirement="Exigence", order_index=0, status=BRStatus.VALIDATED))
    db_session.add(DeliverableItem(execution_id=execution.id, agent_id="ba", parent_ref="BR-001",
                                   item_id="UC-001-01", item_type="use_case",
                                   content_parsed={"title": "UC"}, content_raw="{}", parse_success=True))

    def livrable(agent, type_, contenu, minutes):
        d = AgentDeliverable(execution_id=execution.id, agent_id=pk[agent], deliverable_type=type_,
                             content=json.dumps(contenu, ensure_ascii=False),
                             created_at=T0 + timedelta(minutes=minutes))
        db_session.add(d)
        db_session.commit()
        return d

    livrable("Emma", "research_analyst_uc_digest", {"content": {"by_requirement": {}}}, -8)
    livrable("Marcus", "architect_solution_design", {"content": r200["architecture"], "metadata": {}}, 12)
    livrable("Emma", "research_analyst_coverage_report",
             {"content": {"overall_coverage_score": 93.8}, "metadata": {}}, 16)
    livrable("Marcus", "architect_gap_analysis", {"content": r200["gaps"], "metadata": {}}, 23)
    db_session.refresh(execution)
    return {"user": user, "project": project, "execution": execution, "db": db_session}


def _sans_approbation(ctx, derniere=None):
    e = ctx["execution"]
    hist = [h for h in e.validation_history if h["gate"] != "after_architecture"]
    if derniere is not None:
        hist.append(derniere)
    e.validation_history = hist
    ctx["db"].commit()


# ── Dérivation du point de reprise ──────────────────────────────────────────

def test_etat_200_reprend_au_wbs(etat_200):
    assert orch.point_de_reprise_execution(etat_200["db"], etat_200["execution"]) == "phase3_5"


def test_controle_negatif_porte_non_approuvee_reprend_en_phase3(etat_200):
    _sans_approbation(etat_200)
    assert orch.point_de_reprise_execution(etat_200["db"], etat_200["execution"]) == "phase3"


def test_controle_negatif_porte_rejetee_en_dernier_reprend_en_phase3(etat_200):
    e = etat_200["execution"]
    e.validation_history = e.validation_history + [
        {"gate": "after_architecture", "approved": False, "decided_at": (T0 + timedelta(minutes=30)).isoformat()}]
    etat_200["db"].commit()
    assert orch.point_de_reprise_execution(etat_200["db"], e) == "phase3"


def test_controle_negatif_sans_analyse_d_ecarts_apres_approbation(etat_200):
    db = etat_200["db"]
    gap = db.query(AgentDeliverable).filter_by(execution_id=etat_200["execution"].id,
                                                deliverable_type="architect_gap_analysis").one()
    gap.created_at = T0 + timedelta(minutes=5)   # avant l'approbation de 14:17
    db.commit()
    assert orch.point_de_reprise_execution(db, etat_200["execution"]) == "phase3"


def test_checkpoint_phase3_4_gap_reprend_au_wbs(etat_200):
    e = etat_200["execution"]
    _sans_approbation(etat_200)   # approbation automatique (jusqu'au 24/12/2026) : rien dans validation_history
    e.last_completed_phase = "phase3_4_gap"
    etat_200["db"].commit()
    assert orch.point_de_reprise_execution(etat_200["db"], e) == "phase3_5"


# ── Reprise au WBS : qui est appelé ─────────────────────────────────────────

@pytest.fixture
def agents_comptes(monkeypatch, r200):  # noqa: F811
    """Faux `_run_agent` : compte (agent, mode) ; le WBS est celui de Marcus, rejoué sur la 200."""
    appels, llm = [], []

    async def _faux(self, agent_id, mode=None, input_data=None, execution_id=None, project_id=None, **kw):
        appels.append((agent_id, mode))
        if (agent_id, mode) == ("architect", "wbs"):
            from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
            marcus = SolutionArchitectAgent()
            monkeypatch.setattr(marcus, "_log_interaction", lambda **k: None)
            faux_llm = RejeuLots200(r200)

            def _appel(prompt, system_prompt="", max_tokens=0, temperature=0, execution_id=0, tache=None):
                llm.append(("architect", tache))
                return faux_llm(prompt, system_prompt, max_tokens, temperature, execution_id, tache)
            monkeypatch.setattr(marcus, "_call_llm", _appel)
            out = marcus.run({"mode": "wbs", "input_content": json.dumps(input_data, ensure_ascii=False),
                              "execution_id": execution_id, "project_id": project_id})
            return {"success": True, "output": out} if out.get("success") else {"success": False, "error": out.get("error")}
        if (agent_id, mode) == ("research_analyst", "write_sds"):
            return {"success": False, "error": "arrêt du test : écriture du SDS (phase 5) atteinte"}
        if agent_id in ("pm", "ba", "research_analyst", "architect"):
            return {"success": False, "error": f"appel interdit pendant la reprise au WBS : {agent_id}/{mode}"}
        # Les experts sont non bloquants (phase 4) : l'exception est consignée, la course continue.
        raise ArretControle(f"expert atteint : {agent_id}/{mode}")

    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent", _faux)
    return {"agents": appels, "llm": llm}


async def _reprendre(ctx, resume_from):
    service = PMOrchestratorServiceV2(ctx["db"])
    e = ctx["execution"]
    return await service.execute_workflow(execution_id=e.id, project_id=ctx["project"].id,
                                          selected_agents=e.selected_agents, resume_from=resume_from)


@pytest.mark.asyncio
async def test_reprise_au_wbs_seuls_les_appels_wbs_puis_les_experts(etat_200, agents_comptes):
    await _reprendre(etat_200, "phase3_5")
    agents = agents_comptes["agents"]
    assert agents[0] == ("architect", "wbs"), agents
    assert agents[-1] == ("research_analyst", "write_sds"), agents   # phase 5, après les experts
    experts = agents[1:-1]
    assert experts, "les experts partent après le WBS"
    assert all(a not in ("pm", "ba", "research_analyst", "architect") for a, _m in experts), agents
    # appels LLM : uniquement la tâche WBS de Marcus (8 lots de conception, un complément pour les écarts que
    # les réponses enregistrées ne citaient pas (essai 205), 7 passes transverses)
    assert len(agents_comptes["llm"]) == 16 and {t for _a, t in agents_comptes["llm"]} == {"wbs"}
    db, e = etat_200["db"], etat_200["execution"]
    db.refresh(e)
    o = orch.ORDRE_CHECKPOINTS   # WBS passé ; les experts (non bloquants) ont pu avancer le checkpoint
    assert o.index(e.last_completed_phase) >= o.index("phase3_wbs"), e.last_completed_phase
    from app.services import version_en_vigueur as vev
    assert vev.wbs_en_vigueur(db, e.id) is not None
    # la conception en vigueur et l'approbation de Sam sont intactes
    assert vev.conception_en_vigueur(db, e.id).deliverable_type == "architect_solution_design"
    assert any(h["gate"] == "after_architecture" and h["approved"] for h in e.validation_history)


@pytest.mark.asyncio
async def test_controle_negatif_porte_non_approuvee_ne_reprend_pas_au_wbs(etat_200, agents_comptes):
    _sans_approbation(etat_200)
    res = await _reprendre(etat_200, "phase3_5")
    assert agents_comptes["agents"] == [] and agents_comptes["llm"] == []
    assert res.get("success") is False and "Reprise au WBS refusée" in str(res.get("error"))


@pytest.mark.asyncio
async def test_reprise_automatique_d_un_etat_200_part_au_wbs(etat_200, agents_comptes):
    """Sans `resume_from` (reprise automatique, BUG-010), la même dérivation s'applique."""
    await _reprendre(etat_200, None)
    assert agents_comptes["agents"][0] == ("architect", "wbs"), agents_comptes["agents"]


@pytest.mark.asyncio
async def test_le_consentement_en_deux_temps_accorde_reste_valable(etat_200, agents_comptes):
    from app.services.consentement_opus_service import verifier_pour_appel
    db, e, u = etat_200["db"], etat_200["execution"], etat_200["user"]
    c = ConsentementOpus(user_id=u.id, execution_id=e.id, model_name=OPUS, decision="accepte",
                         credits_estimes=1403, credits_presentes=1403, texte_version="gl22-v4-20261215",
                         deux_temps=True)
    db.add(c)
    db.commit()
    db.add(ConsentementOpusComplement(consentement_id=c.id, user_id=u.id, execution_id=e.id,
                                      decision="supplement_accepte", credits_supplementaires=7953,
                                      consommes_au_moment=1044, plafond_avant=1803,
                                      texte_version="gl22-v4-t2-20261215", objet="second_temps",
                                      credits_reserve_juge=1322, uc=67))
    db.commit()
    await _reprendre(etat_200, "phase3_5")
    assert db.query(ConsentementOpus).filter_by(execution_id=e.id).count() == 1
    assert db.query(ConsentementOpusComplement).filter_by(execution_id=e.id).count() == 1
    assert verifier_pour_appel(db, u.id, e.id, OPUS, 100, agent_type="research_analyst") == (
        True, "accepte", "consentement accepté")


# ── Routes /retry et /resume ────────────────────────────────────────────────

@pytest.fixture
def enfiles(monkeypatch):
    calls = []

    class _Job:
        job_id = "double"

    class _Pool:
        async def enqueue_job(self, name, *a, **kw):
            calls.append({"name": name, "kwargs": kw})
            return _Job()

    async def _pool():
        return _Pool()

    monkeypatch.setattr("app.api.routes.orchestrator.execution_routes.get_redis_pool", _pool)
    monkeypatch.setattr("app.api.routes.orchestrator.retry_routes.get_redis_pool", _pool)
    return calls


@pytest.fixture
def client_de(etat_200):
    from fastapi.testclient import TestClient

    async def _moi():
        return etat_200["user"]
    app.dependency_overrides[get_current_user] = _moi
    app.dependency_overrides[get_current_user_from_token_or_header] = _moi
    yield TestClient(app)
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_current_user_from_token_or_header, None)


@pytest.mark.parametrize("route", ["retry", "resume"])
def test_routes_enfilent_la_reprise_au_wbs(etat_200, enfiles, client_de, route):
    r = client_de.post(f"/api/pm-orchestrator/execute/{etat_200['execution'].id}/{route}", json={})
    assert r.status_code == 202, r.text
    assert enfiles[-1]["kwargs"]["resume_from"] == "phase3_5"


@pytest.mark.parametrize("route", ["retry", "resume"])
def test_routes_controle_negatif_sans_approbation_phase3(etat_200, enfiles, client_de, route):
    _sans_approbation(etat_200)
    r = client_de.post(f"/api/pm-orchestrator/execute/{etat_200['execution'].id}/{route}", json={})
    assert r.status_code == 202, r.text
    assert enfiles[-1]["kwargs"]["resume_from"] == "phase3"


@pytest.mark.parametrize("route", ["retry", "resume"])
def test_routes_checkpoint_inconnu_409(etat_200, enfiles, client_de, route):
    e = etat_200["execution"]
    e.last_completed_phase = "phase3_wbs_inconnu"
    etat_200["db"].commit()
    r = client_de.post(f"/api/pm-orchestrator/execute/{e.id}/{route}", json={})
    assert r.status_code == 409, r.text
    assert enfiles == []


# ── Le checkpoint phase3_4_gap est posé par la reprise après approbation ────

@pytest.fixture
def gap_puis_wbs_en_echec(monkeypatch, r200):  # noqa: F811
    """Faux `_run_agent` pour `resume_from_architecture_validation` : le gap réussit (ou échoue si
    demandé), le WBS échoue comme sur la 200."""
    etat = {"gap_ok": True, "appels": []}

    async def _faux(self, agent_id, mode=None, input_data=None, execution_id=None, project_id=None, **kw):
        etat["appels"].append((agent_id, mode))
        if (agent_id, mode) == ("architect", "gap"):
            if not etat["gap_ok"]:
                return {"success": False, "error": "gap en panne (test)"}
            return {"success": True, "output": {"content": r200["gaps"], "metadata": {"tokens_used": 1}}}
        if (agent_id, mode) == ("architect", "wbs"):
            return {"success": False, "error": "WbsIncompletError: test"}
        raise AssertionError(f"appel inattendu : {agent_id}/{mode}")

    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent", _faux)
    monkeypatch.setattr(PMOrchestratorServiceV2, "_entree_gap", lambda self, e, d, a: {})
    return etat


@pytest.mark.asyncio
async def test_approbation_puis_ecarts_posent_phase3_4_gap(etat_200, gap_puis_wbs_en_echec):
    db, e = etat_200["db"], etat_200["execution"]
    e.status = ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION
    db.commit()
    with pytest.raises(orch.WbsNonProduitError):
        await PMOrchestratorServiceV2(db).resume_from_architecture_validation(
            e.id, etat_200["project"].id, "approve_architecture")
    db.refresh(e)
    assert gap_puis_wbs_en_echec["appels"] == [("architect", "gap"), ("architect", "wbs")]
    assert e.last_completed_phase == "phase3_4_gap"
    assert orch.point_de_reprise_execution(db, e) == "phase3_5"


@pytest.mark.asyncio
async def test_controle_negatif_ecarts_en_echec_pas_de_phase3_4_gap(etat_200, gap_puis_wbs_en_echec):
    db, e = etat_200["db"], etat_200["execution"]
    e.status = ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION
    db.commit()
    gap_puis_wbs_en_echec["gap_ok"] = False
    with pytest.raises(orch.WbsNonProduitError):
        await PMOrchestratorServiceV2(db).resume_from_architecture_validation(
            e.id, etat_200["project"].id, "approve_architecture")
    db.refresh(e)
    assert e.last_completed_phase == "phase3_3_coverage_gate"
