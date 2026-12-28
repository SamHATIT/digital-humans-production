"""B9 (23/12/2026) — du WBS à l'org : le contenu des tâches, le bon agent, le bon déploiement.

Constats sur le studio :
- 330 tâches de BUILD en base depuis l'origine, 0 avec une description : les développeurs ne recevaient
  que le titre des tâches ;
- documentation, recettes et tâches de Jordan envoyées à Aisha, mises en page de Raj à Zara ;
- `sf project deploy start` lancé hors d'un projet : « does not contain a valid Salesforce DX project »
  (exécuté) — aucune phase 2, 3 ou 5 ne pouvait être déployée ;
- phase 4 : flows XML jamais déployés ; phase 5 : permission sets JSON jamais déployés ; marqueur
  `// FILE:` imposé à Raj et non lu ; revue d'Elena en erreur sans fichier.
"""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.execution import ExecutionStatus
from app.models.project import ProjectStatus
from app.models.task_execution import TaskExecution, TaskStatus
from app.services import aiguillage_build as ai
from app.services import contenu_tache_build as contenu
from app.services.phased_build_executor import PhasedBuildExecutor
from app.services.pm_orchestrator_service_v2 import BuildPhaseService
from app.services.sf_admin_service import OPERATIONS_PRISES_EN_CHARGE, DeployResult, SFAdminService
from tests.services.test_b8_aucune_tache_perdue import _executeur
from tests.test_d2_relance_build_apres_echec import _make_context

TACHE = {
    "id": "TASK-040", "name": "QuotaService", "task_type": "dev_apex", "assigned_agent": "Diego",
    "effort_days": 1.5, "dependencies": ["TASK-001"], "gap_refs": ["GAP-1"], "uc_refs": ["UC-009-01"],
    "prerequisites": ["PS_Agent"], "test_approach": "Unit test " * 20,
    "implementation_spec": {"api_name": "QuotaService", "methods": ["restant(Id compte)"], "règle": "24 bouteilles"},
    "deliverables": ["Classe QuotaService"], "validation_criteria": ["DONE WHEN: le quota est exact"],
}


# ── Contenu ─────────────────────────────────────────────────────────────────

def _preparer(db, taches):
    projet, execution = _make_context(db, ProjectStatus.SDS_APPROVED, ExecutionStatus.COMPLETED)
    from app.models.agent_deliverable import AgentDeliverable
    l = db.query(AgentDeliverable).filter(AgentDeliverable.execution_id == execution.id).order_by(
        AgentDeliverable.id.desc()).first()
    l.content = json.dumps({"phases": [{"name": "Apex", "tasks": taches}]})
    db.commit()
    r = BuildPhaseService(db).prepare_build_phase(projet.id, projet.user_id)
    assert r["success"], r
    return projet, execution


def test_la_specification_du_wbs_est_enregistree(db_session):
    _, e = _preparer(db_session, [dict(TACHE)])
    t = db_session.query(TaskExecution).filter_by(execution_id=e.id).one()
    for attendu in ("restant(Id compte)", "24 bouteilles", "UC-009-01", "PS_Agent", "Classe QuotaService"):
        assert attendu in t.description, attendu
    assert t.validation_criteria == TACHE["validation_criteria"] and t.deliverables == TACHE["deliverables"]
    assert t.gap_refs == ["GAP-1"] and t.effort_days == 2 and len(t.test_approach) <= 100


def test_les_taches_deja_creees_sans_contenu_sont_completees(db_session):
    p, e = _preparer(db_session, [dict(TACHE), {**TACHE, "id": "TASK-041", "name": "Autre"}])
    t1, t2 = db_session.query(TaskExecution).filter_by(execution_id=e.id).order_by(TaskExecution.id).all()
    t1.description = None
    t2.description, t2.task_name = None, "Nom d'un autre WBS"
    e.status = ExecutionStatus.FAILED
    db_session.commit()
    assert BuildPhaseService(db_session).prepare_build_phase(p.id, p.user_id)["success"]
    db_session.expire_all()
    assert "24 bouteilles" in t1.description
    assert t2.description is None, "contrôle négatif : un autre nom, donc une autre tâche"


def test_le_job_transmet_le_contenu_a_l_executeur(db_session, monkeypatch):
    from app.workers import tasks
    p, e = _preparer(db_session, [dict(TACHE)])
    recu = []

    class Faux:
        def __init__(self, *a): pass
        async def initialize(self): pass
        async def close(self): pass
        async def execute_build(self, t):
            recu.extend(t)
            return {"success": True}
    monkeypatch.setattr("app.services.phased_build_executor.PhasedBuildExecutor", Faux)
    monkeypatch.setattr("app.utils.build_guard.ensure_build_write_allowed_for_execution", lambda *a: None)
    monkeypatch.setattr(tasks, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    asyncio.run(tasks.execute_build_task({}, p.id, e.id))
    assert "24 bouteilles" in recu[0]["description"] and recu[0]["validation_criteria"] == TACHE["validation_criteria"]
    assert recu[0]["deliverables"] == TACHE["deliverables"]


def test_raj_recoit_les_criteres_et_le_modele_de_donnees():
    ex = _executeur()
    ex.context_registry.register_batch_output(1, {"operations": [
        {"type": "create_object", "api_name": "Quota__c"},
        {"type": "create_field", "object": "Quota__c", "api_name": "Bouteilles__c"}]})
    faux = MagicMock(return_value={"success": True, "operations": [{"type": "create_flow"}], "files": {}})
    t = {"task_id": "T-1", "name": "Flow_Quota", "task_type": "dev_flow", "description": "Spéc du flow",
         "validation_criteria": ["DONE WHEN: actif"]}
    with patch("agents.roles.salesforce_admin.generate_build_v2", faux):
        asyncio.run(ex._generate_single_batch("raj", [t], 4, "ctx"))
    k = faux.call_args.kwargs
    assert "Spéc du flow" in k["task_description"] and "DONE WHEN: actif" in k["task_description"]
    assert "Bouteilles__c" in k["context"]["data_model_context"]


# ── Aiguillage ──────────────────────────────────────────────────────────────

def _t(ref, type_, agent, nom="X", **k):
    return {"task_id": ref, "task_type": type_, "assigned_agent": agent, "name": nom, **k}


@pytest.mark.parametrize("tache,nature", [
    (_t("1", "doc_technical", "marcus"), ai.HUMAINE), (_t("2", "doc_user", "trainer"), ai.HUMAINE),
    (_t("3", "test_uat", "qa"), ai.HUMAINE),
    (_t("4", "test_integration", "qa", "Tester le routage", deliverables=["Procès-verbal de test"]), ai.HUMAINE),
    (_t("5", "test_integration", "qa", "Triggers", deliverables=["Classe OrderTriggersTest"]), ai.CONSTRUCTION),
    (_t("6", "test_unit", "qa", "Tests de Y", deliverables=["Méthodes de test unitaire de Y"]), ai.CONSTRUCTION),
    (_t("7", "test_unit", "qa", "Exécuter", deliverables=["Rapport de couverture"]), ai.HUMAINE),
    (_t("8", "deploy_execute", "devops", "Deploy BUILD phase 2"), ai.SERVICE),
    (_t("9", "setup_environment", "Jordan"), ai.SERVICE),
    (_t("10", "deploy_execute", "data", "Charger les comptes"), ai.CONSTRUCTION),
    (_t("11", "dev_apex", "apex"), ai.CONSTRUCTION), (_t("12", None, None), ai.CONSTRUCTION),
])
def test_nature_des_taches(tache, nature):
    assert ai.nature(tache)[0] == nature


@pytest.mark.parametrize("tache,phase", [
    (_t("1", "config_layouts", "admin"), 5), (_t("2", "config_apps", "admin"), 5), (_t("3", "config_reports", "admin"), 5),
    (_t("4", "dev_lwc", "lwc"), 3), (_t("5", "dev_apex", "apex"), 2),
    (_t("6", "test_unit", "qa", deliverables=["Tests Jest"]), 3), (_t("7", "test_unit", "qa"), 2),
    (_t("8", "test_integration", "data", "Réconcilier"), 6), (_t("9", "dev_data_model", "data"), 6), (_t("10", "dev_apex", "Aisha"), 6),
])
def test_chaque_tache_va_a_la_phase_de_l_agent_qui_sait_la_faire(tache, phase):
    groupes = _executeur().group_tasks_by_phase([dict(tache)])
    assert [n for n, ts in groupes.items() if ts] == [phase]


def _ex_build(db=None, connexion=None):
    ex = _executeur()
    ex.jordan_service.regler_l_org = AsyncMock(return_value=[])
    ex.jordan_service.verifier_connexion = AsyncMock(return_value=connexion or {"connected": True})
    ex.jordan_service.generate_final_package_xml = AsyncMock(return_value={})
    ex._charger_phases_deployees = lambda: {}
    ex._marquer = MagicMock()
    return ex


def test_un_build_ne_paie_que_ce_qui_se_construit():
    ex, vus = _ex_build(), []

    def diego(task, **k):
        vus.append(task["task_id"])
        return {"success": True, "content": {"files": {"classes/A.cls": "x", "classes/ATest.cls": "@isTest class ATest {}"}}}
    ex.jordan_service.lancer_tests = AsyncMock(return_value={"result": {"tests": [{"FullName": "ATest.a", "Outcome": "Pass"}],
                                                                         "coverage": {"coverage": [{"name": "A", "totalLines": 1, "totalCovered": 1}]}}})
    interdit = MagicMock(side_effect=AssertionError("agent appelé pour une tâche qui ne se construit pas"))
    taches = [_t("A", "dev_apex", "apex", "A"), _t("D", "doc_user", "trainer"), _t("U", "test_uat", "qa"),
              _t("J2", "deploy_execute", "devops", "Deploy BUILD phase 2 — business_logic"),
              _t("J6", "deploy_execute", "devops", "Deploy BUILD phase 6"), _t("S", "setup_environment", "devops")]
    with patch("agents.roles.salesforce_developer_apex.generate_build", diego), \
            patch("agents.roles.salesforce_data_migration.generate_build", interdit), \
            patch("agents.roles.salesforce_admin.generate_build_v2", interdit):
        r = asyncio.run(ex.execute_build(taches))
    assert r["success"] and vus == ["A"], r
    marques = {(ref, st) for c in ex._marquer.call_args_list for ref in c.args[0] for st in [c.args[1]]}
    assert marques == {("D", "SKIPPED"), ("U", "SKIPPED"), ("S", "COMPLETED"), ("J2", "COMPLETED"), ("J6", "SKIPPED")}
    ex.jordan_service.deploy_phase.assert_awaited_once()


def test_org_injoignable_rien_n_est_paye():
    ex = _ex_build(connexion={"connected": False, "error": "jeton expiré"})
    interdit = MagicMock(side_effect=AssertionError("appel payant avant le contrôle de l'org"))
    with patch("agents.roles.salesforce_developer_apex.generate_build", interdit):
        r = asyncio.run(ex.execute_build([_t("A", "dev_apex", "apex")]))
    assert r["success"] is False and "jeton expiré" in r["error"]


def test_rien_a_construire_n_est_pas_un_succes():
    r = asyncio.run(_ex_build().execute_build([_t("D", "doc_user", "trainer")]))
    assert r["success"] is False and "construire" in r["error"]


def test_l_affichage_suit_les_taches_reelles_de_la_phase(db_session):
    p, e = _preparer(db_session, [dict(TACHE), {**TACHE, "id": "TASK-9", "name": "PS", "task_type": "setup_permissions"}])
    from app.services.phased_build_executor import PhaseStatus
    ex = PhasedBuildExecutor(p.id, e.id, db_session)
    ex._refs_par_phase = {2: ["TASK-040"], 5: ["TASK-9"]}
    ex._sync_task_visibility(2, PhaseStatus.COMPLETED)
    db_session.expire_all()
    assert {t.task_id: t.status for t in db_session.query(TaskExecution).filter_by(execution_id=e.id)} == {
        "TASK-040": TaskStatus.COMPLETED, "TASK-9": TaskStatus.PENDING}


# ── Réponse de Raj, revue d'Elena ───────────────────────────────────────────

FLOW = '<?xml version="1.0" encoding="UTF-8"?>\n<Flow xmlns="http://soap.sforce.com/2006/04/metadata">\n</Flow>'
CHEMIN = "force-app/main/default/flows/F.flow-meta.xml"


@pytest.mark.parametrize("reponse", [
    f"```\n// FILE: {CHEMIN}\n{FLOW}\n```", f"```xml\n// FILE: {CHEMIN}\n{FLOW}\n```",
    f"```xml\n<!-- FILE: {CHEMIN} -->\n{FLOW}\n```",
])
def test_les_fichiers_de_raj_sont_lus_au_format_que_son_prompt_impose(reponse):
    from agents.roles.salesforce_admin import _parse_build_v2_response
    r = _parse_build_v2_response(reponse, 4)
    assert r["success"] and r["files"] == {CHEMIN: FLOW}


@pytest.mark.parametrize("files", [{}, {CHEMIN: FLOW}])
def test_elena_voit_les_operations(files):
    ex = _executeur()
    faux = MagicMock(return_value={"verdict": "PASS", "issues": []})
    ops = [{"type": "create_permission_set", "api_name": "PS_Quota", "order": 1}]
    with patch("agents.roles.salesforce_qa_tester.generate_test", faux):
        r = asyncio.run(PhasedBuildExecutor._elena_review(ex, 5, {"files": files, "operations": ops}))
    assert r["verdict"] == "PASS", r
    vus = faux.call_args.kwargs["input_data"]["code_files"]
    assert "PS_Quota" in vus["plan.json"] and set(files) <= set(vus)


def test_une_operation_inconnue_revient_a_raj_au_lieu_de_disparaitre():
    ex = _executeur()
    interdit = MagicMock(side_effect=AssertionError("revue payante inutile"))
    with patch("agents.roles.salesforce_qa_tester.generate_test", interdit):
        r = asyncio.run(PhasedBuildExecutor._elena_review(
            ex, 5, {"files": {}, "operations": [{"type": "create_queue", "api_name": "File_VIP"}]}))
    assert r["verdict"] == "FAIL" and "create_queue" in r["feedback_for_developer"]
    assert "FILE:" in r["feedback_for_developer"] and r["issues"][0]["file"] == "File_VIP"


def test_seul_le_lot_de_l_operation_refusee_est_refait():
    ex, appels = _executeur(), []

    async def lot(agent, taches, *a):
        appels.append(taches[0]["task_id"])
        return {"operations": [{"type": "create_queue", "api_name": f"File_{taches[0]['task_id']}"}], "files": {}}
    ex._lot_ou_echec = lot
    avant = [{"operations": [{"type": "create_permission_set", "api_name": "PS"}]},
             {"operations": [{"type": "create_queue", "api_name": "File_VIP"}]}]
    lots, _ = asyncio.run(ex._generate_retry_batches(
        "raj", [], 5, "corriger", avant, [[_t("1", None, None)], [_t("2", None, None)]], [{"file": "File_VIP"}]))
    assert appels == ["2"] and lots[0] is avant[0]


# ── Déploiement ─────────────────────────────────────────────────────────────

@pytest.fixture
def admin(tmp_path, monkeypatch):
    s = SFAdminService("org@example.test", execution_id=None, persist_dir=str(tmp_path / "livrables"))
    monkeypatch.setattr(s, "_version_api", lambda *a: "66.0")
    s.depots = []

    def deployer(dossier):
        s.depots.append({str(p.relative_to(dossier)): p.read_text() for p in Path(dossier).rglob("*") if p.is_file()})
        return DeployResult(success=True, created_components=list(s.created_components))
    monkeypatch.setattr(s, "_deploy_via_sfdx", deployer)
    return s


def _jordan(admin):
    from app.services.jordan_deploy_service import JordanDeployService
    j = JordanDeployService(1, MagicMock())
    j.sf_admin_service = admin
    j.sfdx_service = SimpleNamespace(retrieve_metadata=AsyncMock(return_value={}))
    return j


@pytest.mark.parametrize("phase", [1, 2, 3, 4, 5])
def test_operations_et_fichiers_partent_dans_un_seul_deploiement(admin, phase):
    r = asyncio.run(_jordan(admin).deploy_phase(phase, {
        "operations": [{"type": "create_permission_set", "api_name": "PS_Quota", "label": "Q", "order": 1}],
        "files": {CHEMIN: FLOW}}, "b"))
    assert r["success"], r
    assert len(admin.depots) == 1, "un déploiement par phase"
    depot = admin.depots[0]
    assert CHEMIN in depot and any("PS_Quota" in c for c in depot) and "sfdx-project.json" in depot
    assert CHEMIN in r["deployed_components"] and "PS_Quota" in r["deployed_components"]


def test_le_code_apex_part_avec_son_fichier_de_metadonnees(admin):
    c = "force-app/main/default/classes/A.cls"
    asyncio.run(_jordan(admin).deploy_source_code({"files": {c: "public class A {}"}}))
    assert "<ApexClass" in admin.depots[0][c + "-meta.xml"] and "66.0" in admin.depots[0][c + "-meta.xml"]
    fourni = {c: "public class A {}", c + "-meta.xml": "<ApexClass>le sien</ApexClass>"}
    asyncio.run(_jordan(admin).deploy_source_code({"files": fourni}))
    assert "le sien" in admin.depots[1][c + "-meta.xml"], "contrôle négatif : fourni par l'agent, conservé"


def test_un_chemin_hors_du_projet_est_refuse(admin):
    r = asyncio.run(_jordan(admin).deploy_source_code({"files": {"../evasion.cls": "x"}}))
    assert r["success"] is False and admin.depots == []


def test_phase_vide_refusee(admin):
    assert asyncio.run(_jordan(admin).deploy_admin_config({"operations": [], "files": {}}))["success"] is False


def test_les_composants_d_une_phase_ne_reviennent_pas_dans_la_suivante(admin):
    j = _jordan(admin)
    asyncio.run(j.deploy_admin_config({"operations": [{"type": "create_permission_set", "api_name": "A", "label": "A"}]}))
    r = asyncio.run(j.deploy_admin_config({"operations": [{"type": "create_permission_set", "api_name": "B", "label": "B"}]}))
    assert r["deployed_components"] == ["B"]


def test_les_types_annonces_sont_vraiment_generes(admin, tmp_path):
    for type_ in OPERATIONS_PRISES_EN_CHARGE:
        admin.operations_ignorees.clear()
        admin._generate_metadata_files([{"type": type_, "api_name": "X", "label": "X",
                                         "object": "T__mdt" if "custom_metadata" in type_ else "T__c", "developer_name": "X", "values": {"A__c": "1"},
                                         "field_type": "Text", "order": 1}], str(tmp_path))
        assert not [o for o in admin.operations_ignorees if o["type"] == type_], type_


# ── Erreur de déploiement : retour au développeur ───────────────────────────

def _echec_puis_succes(ex, echec):
    ex.jordan_service.deploy_phase = AsyncMock(side_effect=[echec, {"success": True, "deployed_components": []}])


def test_une_erreur_de_compilation_revient_au_developpeur():
    ex, retours = _executeur(), []

    def diego(task, previous_feedback="", **k):
        retours.append((task["task_id"], previous_feedback))
        return {"success": True, "content": {"files": {f"force-app/main/default/classes/{task['name']}.cls": "x"}}}
    _echec_puis_succes(ex, {"success": False, "error": "Deploy failed", "composants_en_echec": [
        {"file": "B", "issue": "Variable does not exist: quota"}]})
    with patch("agents.roles.salesforce_developer_apex.generate_build", diego):
        r = asyncio.run(ex.execute_phase({"phase": 2, "name": "business_logic", "agent": "diego"},
                                         [_t("1", "dev_apex", "apex", "A"), _t("2", "dev_apex", "apex", "B")]))
    assert r["success"], r
    assert [i for i, _ in retours] == ["1", "2", "2"], "seule la classe fautive est refaite"
    assert "Variable does not exist: quota" in retours[-1][1]


def test_un_refus_qui_ne_vient_pas_du_code_arrete_la_phase():
    ex = _executeur()
    ex.jordan_service.deploy_phase = AsyncMock(return_value={"success": False, "error": "écritures fermées"})
    diego = MagicMock(return_value={"success": True, "content": {"files": {"classes/A.cls": "x"}}})
    with patch("agents.roles.salesforce_developer_apex.generate_build", diego):
        r = asyncio.run(ex.execute_phase({"phase": 2, "name": "business_logic", "agent": "diego"}, [_t("1", "dev_apex", "apex")]))
    assert r["success"] is False and "écritures fermées" in r["error"] and diego.call_count == 1


def test_les_erreurs_de_composants_remontent_du_service(admin, monkeypatch):
    monkeypatch.setattr(admin, "_deploy_via_sfdx", lambda d: DeployResult(
        success=False, errors=["A: Missing ;"], component_failures=[{"file": "A", "issue": "Missing ;"}]))
    r = asyncio.run(_jordan(admin).deploy_phase(2, {"files": {"force-app/main/default/classes/A.cls": "x"}}, "b"))
    assert r["success"] is False and r["composants_en_echec"] == [{"file": "A", "issue": "Missing ;"}]


def test_ce_qui_n_a_pas_pu_etre_ecrit_est_dit(admin):
    r = asyncio.run(_jordan(admin).deploy_admin_config({"operations": [
        {"type": "create_field", "object": "Account", "api_name": "Statut__c", "field_type": "Picklist", "values": []},
        {"type": "create_permission_set", "api_name": "A", "label": "A"}]}))
    assert r["operations_ignorees"] == [{"type": "create_field", "name": "Account.Statut__c"}]


def test_contenu_texte_sans_specification():
    assert contenu.texte_pour_l_agent({"name": "N", "description": "D"}) == "D"
    assert contenu.texte_pour_l_agent({"name": "N"}) == ""


def test_un_build_fini_affiche_cent_pour_cent(db_session):
    from app.api.routes.orchestrator.build_routes import get_build_tasks
    from app.models.user import User
    p, e = _preparer(db_session, [dict(TACHE), {**TACHE, "id": "D", "name": "Doc", "task_type": "doc_user"}])
    ex = PhasedBuildExecutor(p.id, e.id, db_session)
    ex._marquer(["TASK-040"], "COMPLETED")
    ex._marquer(["D"], "SKIPPED", "Documentation")
    r = get_build_tasks(e.id, db_session, db_session.get(User, p.user_id))
    assert (r["build_phase"]["progress_percent"], r["build_phase"]["skipped"], r["build_phase"]["pending"]) == (100, 1, 0)
    assert {t["task_id"]: t["last_error"] for t in r["all_tasks"]}["D"] == "Documentation"


def test_un_refus_de_salesforce_garde_ses_essais_apres_deux_remarques_d_elena():
    ex, appels = _executeur(), []

    def diego(task, previous_feedback="", **k):
        appels.append(task["task_id"])
        return {"success": True, "content": {"files": {f"force-app/main/default/classes/{task['name']}.cls": "x"}}}
    refus = {"verdict": "FAIL", "feedback_for_developer": "à revoir", "issues": [{"severity": "critical", "file": "B", "description": "d"}]}
    ex._elena_review = AsyncMock(side_effect=[refus, refus, {"verdict": "PASS"}, {"verdict": "PASS"}])
    _echec_puis_succes(ex, {"success": False, "error": "Deploy failed", "composants_en_echec": [{"file": "B", "issue": "Missing ;"}]})
    with patch("agents.roles.salesforce_developer_apex.generate_build", diego):
        r = asyncio.run(ex.execute_phase({"phase": 2, "name": "business_logic", "agent": "diego"},
                                         [_t("1", "dev_apex", "apex", "A"), _t("2", "dev_apex", "apex", "B")]))
    assert r["success"], r
    assert appels == ["1", "2", "2", "2", "2"], "la classe A n'est jamais refaite"


def test_salesforce_refuse_toujours_la_phase_s_arrete():
    ex = _executeur()
    ex.jordan_service.deploy_phase = AsyncMock(return_value={"success": False, "error": "x", "composants_en_echec": [{"file": "A", "issue": "y"}]})
    diego = MagicMock(return_value={"success": True, "content": {"files": {"force-app/main/default/classes/A.cls": "x"}}})
    with patch("agents.roles.salesforce_developer_apex.generate_build", diego):
        r = asyncio.run(ex.execute_phase({"phase": 2, "name": "business_logic", "agent": "diego"}, [_t("1", "dev_apex", "apex", "A")]))
    assert r["success"] is False and ex.jordan_service.deploy_phase.await_count == ex.MAX_REFUS_SALESFORCE == 5
