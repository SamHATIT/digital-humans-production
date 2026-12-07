"""Mission F1 — F1.4 : mémoire de projet (première brique).

Test de la fiche : la révision de Marcus ne peut plus réintroduire, sans le dire,
un élément qu'il a lui-même déclaré fusionné (AD-06 de l'exécution 196 :
Offer_Priority__mdt et Parametre_SLA__mdt fusionnés en Offer_SLA_Setting__mdt).
"""
import copy
import json

import pytest

from app.services import registre_projet as rp
from tests.f1_donnees import charger_exec196, contenu_livrable, donnees_exec196

SOURCES_AD06 = ["Offer_Priority__mdt", "Parametre_SLA__mdt"]


@pytest.fixture(scope="module")
def data():
    return donnees_exec196()


def _silencieuse(data):
    """1222 dont AD-06 reprend le texte de 1217 (« fusionnés ») : la réintroduction n'est plus dite."""
    c1222 = copy.deepcopy(contenu_livrable(data, 1222))
    ad06_1217 = next(a for a in contenu_livrable(data, 1217)["data_model"]["architecture_decisions"]
                     if a["id"] == "AD-06")
    ads = c1222["data_model"]["architecture_decisions"]
    ads[[a["id"] for a in ads].index("AD-06")] = copy.deepcopy(ad06_1217)
    return c1222


# ── Règles pures ────────────────────────────────────────────────────────────

def test_la_fusion_ad06_est_un_fait_etabli(data):
    fusions = rp.fusions_declarees(contenu_livrable(data, 1217), 1217)
    assert [(f.ad, f.sources, f.cibles) for f in fusions] == [
        ("AD-06", SOURCES_AD06, ["Offer_SLA_Setting__mdt"])]


def test_la_revision_1222_a_declare_la_reintroduction(data):
    fusions = rp.fusions_declarees(contenu_livrable(data, 1217), 1217)
    r = rp.reintroductions(fusions, contenu_livrable(data, 1222), 1222)
    assert sorted(x.element for x in r) == SOURCES_AD06
    assert all(x.declaree and x.ad == "AD-06" for x in r)


def test_controle_negatif_une_reintroduction_muette_est_detectee(data):
    fusions = rp.fusions_declarees(contenu_livrable(data, 1217), 1217)
    muettes = rp.reintroductions_non_declarees(fusions, _silencieuse(data), 1222)
    assert sorted(x.element for x in muettes) == SOURCES_AD06


# ── Registre construit depuis la base ───────────────────────────────────────

@pytest.fixture
def exec196(db_session):
    return charger_exec196(db_session)


def test_registre_196(exec196, db_session):
    pid = exec196["executions"][0]["project_id"]
    reg = rp.construire(db_session, pid, 196)
    assert [(f.ad, f.livrable_id) for f in reg.fusions] == [("AD-06", 1217)]
    assert {r.element for r in reg.reintroductions} == set(SOURCES_AD06)
    assert any("Offer_Priority__mdt" in c for rc in reg.retours_client for c in rc["commentaires"])
    assert reg.versions["conception"] == {"id": 1222, "type": "architect_solution_design_revised"}
    assert reg.versions["wbs"]["id"] == 1225
    assert reg.etat["execution_id"] == 196
    bloc = rp.bloc_prompt(reg)
    assert "AD-06" in bloc and "Offer_SLA_Setting__mdt" in bloc and "RULE" in bloc
    assert "Client feedback" not in bloc, "A3 transmet déjà le retour à traiter"
    assert "Client feedback" in rp.bloc_prompt(reg, avec_retours_client=True)


def _autre_projet(db_session, data):
    from app.models.agent_deliverable import AgentDeliverable
    from app.models.execution import Execution
    from app.models.project import Project
    p0 = data["projects"][0]
    projet = Project(name="Client B", user_id=p0["user_id"], description="autre client")
    db_session.add(projet); db_session.commit()
    ex = Execution(project_id=projet.id, user_id=p0["user_id"],
                   validation_history=[{"gate": "after_architecture", "approved": False,
                                        "annotations": [{"commentaire": "SECRET_CLIENT_B"}]}])
    db_session.add(ex); db_session.commit()
    conception = {"data_model": {"custom_objects": [{"api_name": "Cible_B__c"}],
                                 "architecture_decisions": [
                                     {"id": "AD-01", "decision": "Ancien_B__c est fusionné en Cible_B__c"}]}}
    db_session.add(AgentDeliverable(execution_id=ex.id, agent_id=2,
                                    deliverable_type="architect_solution_design",
                                    content=json.dumps({"content": conception})))
    db_session.commit()
    return projet.id, ex.id


def test_registre_cloisonne_par_projet(exec196, db_session):
    pid = exec196["executions"][0]["project_id"]
    pid_b, eid_b = _autre_projet(db_session, exec196)
    bloc_a = rp.bloc_prompt(rp.construire(db_session, pid, 196), avec_retours_client=True)
    bloc_b = rp.bloc_prompt(rp.construire(db_session, pid_b, eid_b), avec_retours_client=True)
    assert "SECRET_CLIENT_B" not in bloc_a and "Ancien_B__c" not in bloc_a
    assert "SECRET_CLIENT_B" in bloc_b and "Ancien_B__c" in bloc_b
    assert "AD-06" not in bloc_b and "Offer_Priority__mdt" not in bloc_b
    with pytest.raises(ValueError):
        rp.construire(db_session, pid_b, 196)


# ── Lu par tous les agents ──────────────────────────────────────────────────

class _AgentEspion:
    vus = []

    def run(self, task_data):
        _AgentEspion.vus.append(task_data)
        return {"success": True}


@pytest.mark.asyncio
@pytest.mark.parametrize("agent_id", ["architect", "qa", "trainer"])
async def test_le_registre_arrive_dans_le_prompt_de_chaque_agent(exec196, db_session, monkeypatch, agent_id):
    from app.services import agent_executor
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    monkeypatch.setitem(agent_executor.MIGRATED_AGENTS, agent_id, _AgentEspion)
    _AgentEspion.vus = []
    pid = exec196["executions"][0]["project_id"]
    orch = PMOrchestratorServiceV2(db_session)
    await orch._run_agent_interne(agent_id, {"x": 1}, 196, pid, mode="spec")
    bloc = _AgentEspion.vus[0].get("retour_client") or ""
    assert rp.ENTETE in bloc and "AD-06" in bloc


@pytest.mark.asyncio
async def test_sans_fait_etabli_le_prompt_reste_identique(db_session, monkeypatch):
    from app.services import agent_executor
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    data = charger_exec196(db_session)
    pid_b, eid_b = _autre_projet(db_session, data)
    # projet sans aucun fait : une exécution neuve, sans conception ni retour
    from app.models.execution import Execution
    from app.models.project import Project
    projet = Project(name="Vide", user_id=data["projects"][0]["user_id"])
    db_session.add(projet); db_session.commit()
    ex = Execution(project_id=projet.id, user_id=projet.user_id)
    db_session.add(ex); db_session.commit()
    monkeypatch.setitem(agent_executor.MIGRATED_AGENTS, "architect", _AgentEspion)
    _AgentEspion.vus = []
    await PMOrchestratorServiceV2(db_session)._run_agent_interne("architect", {}, ex.id, projet.id, mode="design")
    # Correctifs Vauclerc, lot D : la fiche projet en vigueur est désormais TOUJOURS injectée
    # (décision de Sam du 07/12). L'invariant devient : sans fait établi, le bloc ne contient
    # que la fiche — aucune section de faits ni de retour client.
    from app.services import fiche_projet
    bloc = _AgentEspion.vus[0].get("retour_client") or ""
    assert bloc == fiche_projet.bloc_prompt(fiche_projet.lire(db_session, projet.id)), bloc


# ── Réintroduction muette : tracée, jamais silencieuse ──────────────────────

def test_une_revision_qui_reintroduit_sans_le_dire_est_tracee(exec196, db_session, monkeypatch):
    from app.models.execution import Execution
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    alertes = []
    monkeypatch.setattr("app.services.admin_alert_service.alerter_admin",
                        lambda *a, **k: alertes.append((a, k)))
    orch = PMOrchestratorServiceV2(db_session)
    assert orch._save_deliverable(196, "architect", "solution_design_rev9",
                                  {"content": _silencieuse(exec196)})
    ex = db_session.query(Execution).filter(Execution.id == 196).first()
    db_session.refresh(ex)
    motifs = [d.get("motif") for d in ex.degraded or []]
    assert "reintroduction_non_declaree" in motifs, motifs
    assert "Offer_Priority__mdt" in json.dumps(ex.degraded, ensure_ascii=False)
    assert alertes, "alerte admin"


def test_une_revision_qui_le_dit_n_est_pas_tracee(exec196, db_session, monkeypatch):
    from app.models.execution import Execution
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    monkeypatch.setattr("app.services.admin_alert_service.alerter_admin", lambda *a, **k: None)
    orch = PMOrchestratorServiceV2(db_session)
    assert orch._save_deliverable(196, "architect", "solution_design_rev9",
                                  {"content": contenu_livrable(exec196, 1222)})
    ex = db_session.query(Execution).filter(Execution.id == 196).first()
    db_session.refresh(ex)
    assert "reintroduction_non_declaree" not in json.dumps(ex.degraded or {}, ensure_ascii=False)
