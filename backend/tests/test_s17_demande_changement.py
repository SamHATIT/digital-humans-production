"""S17 (23/12/2026) — une demande de changement relance vraiment les agents, ou échoue en le disant.

Les agents d'Olivia et de Marcus sont les vrais, par le vrai `_run_agent` ; seul leur appel au modèle
est remplacé. Un test qui remplaçait `_run_agent` n'aurait pas vu la clé refusée.
"""
import asyncio
import importlib
import json

import pytest

from agents.roles.salesforce_business_analyst import BusinessAnalystAgent
from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
from app.models.agent_deliverable import AgentDeliverable
from app.models.business_requirement import BRStatus, BusinessRequirement
from app.models.change_request import ChangeRequest
from app.models.deliverable_item import DeliverableItem
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.sds_version import SDSVersion
from app.models.user import User
from app.services import relance_demande as rd
from app.services.change_request_service import ChangeRequestService
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2


def _uc(br, n, titre="avant"):
    return {"id": f"UC-{br}-{n:02d}", "parent_br": f"BR-{br}", "title": titre, "sf_objects": ["Case"],
            "sf_needs": [{"type": "CustomObject", "name": "Case"}]}


CONCEPTION = {"data_model": {"custom_objects": [{"api_name": "Visit__c"}], "relationships": ["r"]},
              "automation_design": {"flows": [{"api_name": "F1"}]}, "security_model": {"profiles": ["p"]}}


@pytest.fixture
def cas(db_session, monkeypatch, tmp_path):
    from app.config import settings
    monkeypatch.setattr(settings, "OUTPUT_DIR", tmp_path, raising=False)
    from app.models.agent import Agent
    from app.services.agent_pk_resolver import reset_cache
    reset_cache()
    agents = {n: Agent(name=n, description=n) for n in ("Olivia", "Marcus", "Elena")}
    db_session.add_all(agents.values()); db_session.commit()
    u = User(email="s17@example.test", hashed_password="x", name="S17", subscription_tier="team")
    db_session.add(u); db_session.commit()
    p = Project(user_id=u.id, name="S17", description="d")
    db_session.add(p); db_session.commit()
    e = Execution(project_id=p.id, user_id=u.id, selected_agents=["pm"], agent_execution_status={},
                  status=ExecutionStatus.COMPLETED, validation_history=[{"gate": "after_br_extraction", "cas_par_exigence": 1}],
                  revue_cas_usage={"retires": {"UC-002-02": {"motif": "retrait"}}})
    db_session.add(e); db_session.commit()
    for i in (1, 2, 3):
        db_session.add(BusinessRequirement(project_id=p.id, execution_id=e.id, br_id=f"BR-{i:03d}",
                                           requirement=f"Exigence {i}", order_index=i, status=BRStatus.VALIDATED))
    for br, n in (("001", 1), ("001", 2), ("002", 1), ("002", 2), ("003", 1)):
        db_session.add(DeliverableItem(execution_id=e.id, agent_id="ba", parent_ref=f"BR-{br}", item_id=f"UC-{br}-{n:02d}",
                                       item_type="use_case", content_parsed=_uc(br, n), parse_success=True))
    db_session.add(AgentDeliverable(execution_id=e.id, agent_id=agents["Marcus"].id, deliverable_type="architect_solution_design",
                                    content=json.dumps({"content": CONCEPTION, "metadata": {}})))
    cr = ChangeRequest(project_id=p.id, execution_id=e.id, cr_number="CR-001", category="process", title="Relance à J+3",
                       description="Relancer le client trois jours après MARQUE-CR.", status="approved",
                       impact_analysis={"affected_brs": ["BR-001"], "affected_architecture_sections": ["flows"]},
                       agents_to_rerun=["ba", "architect"])
    db_session.add(cr); db_session.commit()

    prompts = {"ba": [], "architect": []}
    rep = {"ba": {"use_cases": [_uc("001", 1, "REVISE"), _uc("001", 2)]},
           "architect": {"flows": [{"api_name": "F1"}, {"api_name": "Relance_J3"}]}}

    def faux(nom):
        def _call(self, prompt, *a, **k):
            prompts[nom].append(prompt)
            r = rep[nom]
            if isinstance(r, Exception):
                raise r
            return json.dumps(r(prompt) if callable(r) else r), 10, 5, "faux", "faux", 0.0
        return _call
    monkeypatch.setattr(BusinessAnalystAgent, "_call_llm", faux("ba"))
    monkeypatch.setattr(SolutionArchitectAgent, "_call_llm", faux("architect"))
    for m in ("agents.roles.salesforce_business_analyst", "agents.roles.salesforce_solution_architect"):
        monkeypatch.setattr(importlib.import_module(m), "RAG_AVAILABLE", False)
    import sys
    import types
    rendus = []
    monkeypatch.setitem(sys.modules, "build_sds", types.SimpleNamespace(
        build_sds=lambda ex: rendus.append(ex) or f"<html>SDS {ex}</html>"))

    def lancer():
        r = asyncio.run(ChangeRequestService(db_session).process_change_request(cr.id))
        db_session.expire_all()
        return r
    return {"db": db_session, "e": e, "p": p, "cr": cr, "prompts": prompts, "rep": rep, "lancer": lancer, "rendus": rendus}


def _titres(c):
    return {i.item_id: i.content_parsed["title"] for i in c["db"].query(DeliverableItem).filter(
        DeliverableItem.execution_id == c["e"].id)}


def _livrables(c, prefixe):
    return [json.loads(d.content) for d in c["db"].query(AgentDeliverable).filter(
        AgentDeliverable.execution_id == c["e"].id, AgentDeliverable.deliverable_type.like(prefixe + "%"))
        .order_by(AgentDeliverable.id)]


def test_olivia_et_marcus_appliquent_la_demande(cas):
    r = cas["lancer"]()
    assert r["success"], r
    # Olivia : seulement l'exigence touchée, avec la demande, ses cas actuels et le maximum choisi.
    assert len(cas["prompts"]["ba"]) == 1
    p = cas["prompts"]["ba"][0]
    assert "MARQUE-CR" in p and '"UC-001-02"' in p and "AT MOST 1 USE CASE PER BR" in p
    assert "Exigence 3" not in p and "UC-003-01" not in p
    assert _titres(cas) == {"UC-001-01": "REVISE", "UC-001-02": "avant", "UC-002-01": "avant", "UC-002-02": "avant", "UC-003-01": "avant"}
    assert [u["title"] for u in _livrables(cas, "ba_cas_avant")[0]["content"]["avant"]] == ["avant", "avant"]
    # Marcus : la section touchée, avec les cas révisés ; le reste de la conception est intact.
    assert len(cas["prompts"]["architect"]) == 1
    assert "MARQUE-CR" in cas["prompts"]["architect"][0] and "REVISE" in cas["prompts"]["architect"][0]
    neuve = _livrables(cas, "architect_solution_design")[-1]["content"]
    assert [f["api_name"] for f in neuve["automation_design"]["flows"]] == ["F1", "Relance_J3"]
    assert neuve["data_model"] == CONCEPTION["data_model"] and neuve["security_model"] == CONCEPTION["security_model"]
    # Document et demande.
    v = cas["db"].query(SDSVersion).one()
    assert v.version_number == 1 and open(v.file_path).read() == f"<html>SDS {cas['e'].id}</html>"
    assert cas["cr"].status == "completed" and "WBS" in cas["cr"].resolution_notes


@pytest.mark.parametrize("qui,reponse", [
    ("ba", RuntimeError("panne du modèle")), ("ba", {"use_cases": []}), ("ba", {"autre": 1}),
    ("architect", RuntimeError("panne du modèle")), ("architect", {}),
])
def test_un_agent_en_echec_fait_echouer_la_demande_sans_rien_changer(cas, qui, reponse):
    avant = _titres(cas)
    cas["rep"][qui] = reponse
    r = cas["lancer"]()
    assert not r["success"]
    assert cas["cr"].status == "analyzed" and cas["cr"].resolution_notes.startswith("Échec")
    assert qui in r["error"].lower() or "olivia" in r["error"].lower(), r["error"]  # l'agent est nommé
    if isinstance(reponse, RuntimeError):
        assert "panne du modèle" in r["error"]
    assert _titres(cas) == avant and len(_livrables(cas, "architect_solution_design")) == 1
    assert cas["db"].query(SDSVersion).count() == 0 and cas["rendus"] == []


def test_cas_ajoute_supprime_et_cas_retire_par_le_client(cas):
    cas["cr"].impact_analysis = {"affected_use_cases": ["UC-002-01"]}
    cas["db"].commit()
    cas["rep"]["ba"] = {"use_cases": [dict(_uc("002", 2), title="nouveau")]}  # identifiant d'un cas retiré
    assert cas["lancer"]()["success"]
    t = _titres(cas)
    assert "UC-002-01" not in t              # supprimé par la demande
    assert t["UC-002-02"] == "avant"         # le cas retiré par le client n'est pas écrasé
    assert t["UC-002-03"] == "nouveau"       # renuméroté : sinon il serait masqué


def test_analyse_sans_exigence_reprend_tout_par_lots(cas):
    cas["cr"].impact_analysis = {}
    cas["db"].commit()
    cas["rep"]["ba"] = lambda p: {"use_cases": [_uc(b, 1, "REVISE") for b in ("001", "002", "003") if f"BR-{b}: Exigence" in p]}
    r = cas["lancer"]()
    assert r["success"], r
    assert len(cas["prompts"]["ba"]) == 2


def test_agent_inconnu_ou_absent_est_dit(cas):
    for agents, mot in ((["ba", "zorro"], "zorro"), ([], "aucun agent")):
        cas["cr"].agents_to_rerun, cas["cr"].status = agents, "approved"
        cas["db"].commit()
        assert mot in cas["lancer"]()["error"] and cas["prompts"]["ba"] == []


def test_version_suivante_malgre_un_compteur_en_retard(cas):
    cas["db"].add(SDSVersion(project_id=cas["p"].id, execution_id=cas["e"].id, version_number=4)); cas["db"].commit()
    assert cas["lancer"]()["new_sds_version"] == 5


def test_expert_relance_dans_un_mode_qui_existe(cas, monkeypatch):
    from app.services.agent_executor import MIGRATED_AGENTS
    for agent, mode in rd.MODES_EXPERTS.items():
        assert mode in MIGRATED_AGENTS[agent].VALID_MODES, agent
    vrai, vus = PMOrchestratorServiceV2._run_agent, []

    async def espion(self, agent_id, input_data=None, mode=None, **k):
        if agent_id != "qa":
            return await vrai(self, agent_id=agent_id, input_data=input_data, mode=mode, **k)
        vus.append((mode, input_data))
        return {"success": True, "output": {"content": {"test_strategy": "x"}, "metadata": {"tokens_used": 3}}}
    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent", espion)
    cas["cr"].agents_to_rerun = ["qa", "architect", "ba", "admin"]
    cas["db"].commit()
    r = cas["lancer"]()
    assert r["success"] and r["agents_run"] == ["ba", "architect", "qa"] and r["agents_au_build"] == ["admin"]
    mode, entree = vus[0]
    assert mode == "spec" and entree["focus"] == "quality_assurance"
    assert "REVISE" in {u["title"] for u in entree["use_cases"]}  # cas révisés, pas encore en base
    assert len(entree["architecture"]["automation_design"]["flows"]) == 2
    assert _livrables(cas, "qa_qa_specifications")[-1]["content"] == {"test_strategy": "x"}
    assert "Raj" in cas["cr"].resolution_notes


def test_un_changement_d_ecran_passe_par_marcus():
    assert rd.repartir(["lwc", "qa"]) == (["architect", "qa"], ["lwc"], [])
    assert rd.sections_visees({}, "ui_ux") == ["ui_components"]
    assert rd.sections_visees({"affected_architecture_sections": ["Reports", "inconnu"]}, "process") == ["reporting"]
    assert rd.sections_visees(None, "other") == ["data_model", "automation_design"]
