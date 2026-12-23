"""B8 — aucune tache du BUILD ne disparait sans erreur (WBS du 23/12/2026).

Constats executes le 23/12 sur le studio :
- un test Apex dont le nom ne correspond a aucune classe etait ecarte du decoupage (4 taches en
  entree, 3 dans les lots) ;
- pour Diego, Zara et Aisha, seule la premiere tache d'un lot parvenait a l'agent ;
- un lot en echec etait ignore, puis toutes les taches de la phase etaient marquees terminees ;
- la reponse « hors perimetre » de Raj, prevue par son prompt, etait perdue par l'analyseur.

Completement de B1 : Aisha recoit aussi les remarques d'Elena.
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.phased_build_executor import PhasedBuildExecutor

PHASE_2 = {"phase": 2, "name": "business_logic", "agent": "diego"}
PHASE_1 = {"phase": 1, "name": "data_model", "agent": "raj"}


def _t(i, nom, type_="dev_apex", **k):
    return {"task_id": f"T-{i}", "name": nom, "task_type": type_, "description": f"Description {i}", **k}


def _executeur(verdicts=None):
    ex = PhasedBuildExecutor(project_id=1, execution_id=1, db=MagicMock())
    j = MagicMock()
    j.create_phase_branch = AsyncMock(return_value={"branch_name": "b"})
    j.commit_files = AsyncMock(return_value=None)
    j.create_phase_pr = AsyncMock(return_value={"url": "u"})
    j.deploy_phase = AsyncMock(return_value={"success": True, "deployed_components": []})
    ex.jordan_service = j
    ex._update_phase_status = AsyncMock()
    ex._mark_tasks_completed = AsyncMock()
    ok = {"verdict": "PASS", "issues": [], "feedback_for_developer": ""}
    ex._elena_review = AsyncMock(side_effect=verdicts) if verdicts else AsyncMock(return_value=ok)
    return ex


def _ids(lots):
    return sorted(t["task_id"] for lot in lots for t in lot)


# ── Decoupage ────────────────────────────────────────────────────────────────

def test_un_test_sans_classe_correspondante_garde_son_lot():
    taches = [_t(1, "QuotaService"), _t(2, "QuotaServiceTest", "test_unit"),
              _t(3, "Tests unitaires du service de commande", "test_unit"), _t(4, "OrderService")]
    lots = _executeur()._create_task_batches(taches, 2)
    assert _ids(lots) == ["T-1", "T-2", "T-3", "T-4"]
    assert ["T-1", "T-2"] in [[t["task_id"] for t in lot] for lot in lots], \
        "controle negatif : une classe et son test restent ensemble"


def test_deux_tests_pour_la_meme_classe_restent_tous_les_deux():
    taches = [_t(1, "QuotaService"), _t(2, "QuotaServiceTest", "test_unit"),
              _t(3, "QuotaServiceTest", "test_integration")]
    assert _ids(_executeur()._create_task_batches(taches, 2)) == ["T-1", "T-2", "T-3"]


@pytest.mark.parametrize("phase", [1, 2, 3, 4, 5, 6])
def test_chaque_phase_conserve_toutes_ses_taches(phase):
    taches = [_t(i, f"Tache {i}", ty) for i, ty in enumerate(
        ["dev_apex", "test_unit", "dev_flow", "dev_validation", "doc_user", None], 1)]
    assert _ids(_executeur()._create_task_batches(taches, phase)) == [f"T-{i}" for i in range(1, 7)]


# ── Transmission a l'agent ───────────────────────────────────────────────────

AGENTS = [("diego", "salesforce_developer_apex"), ("zara", "salesforce_developer_lwc"),
          ("aisha", "salesforce_data_migration")]


@pytest.mark.parametrize("agent,module", AGENTS)
def test_toutes_les_taches_du_lot_parviennent_a_l_agent(agent, module):
    faux = MagicMock(return_value={"success": True, "content": {"files": {"a.cls": "x"}}})
    lot = [_t(1, "QuotaService"), _t(2, "QuotaServiceTest", "test_unit",
                                     validation_criteria=["Couverture superieure a 85 %"])]
    with patch(f"agents.roles.{module}.generate_build", faux):
        asyncio.run(_executeur()._generate_single_batch(agent, lot, 2, "ctx"))
    tache = faux.call_args.kwargs["task"]
    assert tache["task_id"] == "T-1"
    recu = f"{tache['description']} {tache.get('validation_criteria')}"
    for attendu in ("Description 1", "QuotaServiceTest", "Description 2", "Couverture superieure a 85 %"):
        assert attendu in recu, f"{attendu!r} n'est pas parvenu a {agent}"
    assert lot[0]["description"] == "Description 1", "la tache d'origine n'est pas modifiee"


def test_controle_negatif_un_lot_d_une_tache_est_transmis_tel_quel():
    faux = MagicMock(return_value={"success": True, "content": {"files": {"a.cls": "x"}}})
    t = _t(1, "QuotaService")
    with patch("agents.roles.salesforce_developer_apex.generate_build", faux):
        asyncio.run(_executeur()._generate_single_batch("diego", [t], 2, "ctx"))
    assert faux.call_args.kwargs["task"] == t


@pytest.mark.parametrize("agent,module", AGENTS)
def test_b1_chaque_agent_recoit_les_remarques_d_elena(agent, module):
    faux = MagicMock(return_value={"success": True, "content": {"files": {"a.cls": "x"}}})
    with patch(f"agents.roles.{module}.generate_build", faux):
        asyncio.run(_executeur()._generate_single_batch(agent, [_t(1, "A")], 2, "ctx", "CORRIGER X"))
    assert faux.call_args.kwargs.get("previous_feedback") == "CORRIGER X"


# ── Lot en echec ─────────────────────────────────────────────────────────────

def _diego(echecs):
    """Faux Diego : echoue `echecs[nom]` fois pour une tache, puis reussit."""
    restants = dict(echecs)
    appels = []

    def faux(task, **k):
        appels.append(task["name"])
        if restants.get(task["name"], 0) > 0:
            restants[task["name"]] -= 1
            return {"success": False, "error": "reponse sans fichier", "content": {"files": {}}}
        return {"success": True, "content": {"files": {f"classes/{task['name']}.cls": "x"}}}
    return faux, appels


def test_un_lot_en_echec_deux_fois_arrete_la_phase_et_le_dit():
    ex = _executeur()
    faux, appels = _diego({"BarService": 99})
    with patch("agents.roles.salesforce_developer_apex.generate_build", faux):
        r = asyncio.run(ex.execute_phase(PHASE_2, [_t(1, "FooService"), _t(2, "BarService"), _t(3, "BazService")]))
    assert r["success"] is False
    assert "T-2" in r["error"] and "reponse sans fichier" in r["error"]
    assert r["taches_en_echec"] == ["T-2"]
    assert appels == ["FooService", "BarService", "BarService"], "un seul nouvel essai, rien ensuite"
    ex._elena_review.assert_not_awaited()
    ex.jordan_service.deploy_phase.assert_not_awaited()
    ex._mark_tasks_completed.assert_not_awaited()


def test_controle_negatif_un_echec_passager_est_rattrape():
    ex = _executeur()
    faux, appels = _diego({"BarService": 1})
    with patch("agents.roles.salesforce_developer_apex.generate_build", faux):
        r = asyncio.run(ex.execute_phase(PHASE_2, [_t(1, "FooService"), _t(2, "BarService")]))
    assert r["success"] is True and appels == ["FooService", "BarService", "BarService"]
    ex._mark_tasks_completed.assert_awaited_once()


def test_une_exception_de_l_agent_est_un_echec_nomme():
    ex = _executeur()
    with patch("agents.roles.salesforce_developer_apex.generate_build", MagicMock(side_effect=RuntimeError("panne X"))):
        r = asyncio.run(ex.execute_phase(PHASE_2, [_t(1, "FooService")]))
    assert r["success"] is False and "panne X" in r["error"] and "T-1" in r["error"]


def test_a_la_relance_un_lot_cible_en_echec_ne_reprend_pas_la_version_refusee():
    refus = {"verdict": "FAIL", "issues": [{"file": "BarService.cls", "description": "bug"}],
             "feedback_for_developer": "CORRIGER"}
    ex = _executeur([refus])

    def faux(task, previous_feedback="", **k):
        if previous_feedback:
            return {"success": False, "error": "coupe", "content": {"files": {}}}
        return {"success": True, "content": {"files": {f"classes/{task['name']}.cls": "x"}}}
    with patch("agents.roles.salesforce_developer_apex.generate_build", faux):
        r = asyncio.run(ex.execute_phase(PHASE_2, [_t(1, "FooService"), _t(2, "BarService")]))
    assert r["success"] is False and r["taches_en_echec"] == ["T-2"]
    assert ex._elena_review.await_count == 1, "la version deja refusee n'est pas representee a Elena"


# ── Hors perimetre de Raj ────────────────────────────────────────────────────

HORS = ('```json\n{"phase": 1, "phase_name": "data_model", "target_object": "Depot", "operations": [], '
        '"out_of_scope": true, "reason": "Depot Git : tache de Jordan"}\n```')


def test_l_analyseur_de_raj_conserve_le_hors_perimetre():
    from agents.roles.salesforce_admin import _parse_build_v2_response
    r = _parse_build_v2_response(HORS, 1)
    assert r["success"] is False and r["out_of_scope"] is True and "Jordan" in r["reason"]
    assert _parse_build_v2_response(HORS.strip("`").removeprefix("json\n").rstrip("`\n"), 1).get("out_of_scope") is True
    vide = _parse_build_v2_response('```json\n{"phase": 1, "operations": []}\n```', 1)
    assert not vide.get("out_of_scope"), "controle negatif : un plan vide n'est pas « hors perimetre »"


def test_une_tache_hors_perimetre_n_arrete_pas_la_phase_et_n_est_pas_dite_terminee():
    ex = _executeur()

    def faux(phase, target, **k):
        if target == "Depot":
            return {"success": False, "out_of_scope": True, "reason": "tache de Jordan", "operations": [], "files": {}}
        return {"success": True, "operations": [{"type": "create_object", "api_name": "Quota__c", "order": 1}], "files": {}}
    taches = [_t(1, "Quota__c", "dev_data_model", target_object="Quota__c"),
              _t(2, "Depot", "setup_repository", target_object="Depot")]
    with patch("agents.roles.salesforce_admin.generate_build_v2", faux):
        r = asyncio.run(ex.execute_phase(PHASE_1, taches))
    assert r["success"] is True
    assert r["taches_hors_perimetre"] == [{"task_id": "T-2", "raison": "tache de Jordan"}]
    assert [t["task_id"] for t in ex._mark_tasks_completed.await_args.args[0]] == ["T-1"]


def test_une_phase_entierement_hors_perimetre_le_dit():
    ex = _executeur()
    faux = MagicMock(return_value={"success": False, "out_of_scope": True, "reason": "tache de Jordan"})
    with patch("agents.roles.salesforce_admin.generate_build_v2", faux):
        r = asyncio.run(ex.execute_phase(PHASE_1, [_t(1, "Depot", "setup_repository")]))
    assert r["success"] is False and "tache de Jordan" in r["error"]
    ex._mark_tasks_completed.assert_not_awaited()


def test_une_tache_ecartee_ne_fait_pas_refaire_une_phase_deployee(db_session):
    """Reprise (REPRISE-BUILD-001) : une tache SKIPPED compte comme traitee, une PENDING non."""
    from app.models.execution import Execution
    from app.models.project import Project
    from app.models.task_execution import TaskExecution, TaskStatus
    from app.models.user import User
    u = User(email="b8@example.test", hashed_password="x", name="b8")
    db_session.add(u); db_session.flush()
    p = Project(name="b8", user_id=u.id); db_session.add(p); db_session.flush()
    e = Execution(project_id=p.id, user_id=u.id); db_session.add(e); db_session.flush()
    for ref, st in (("T-1", TaskStatus.COMPLETED), ("T-2", TaskStatus.PENDING), ("T-3", TaskStatus.PENDING)):
        db_session.add(TaskExecution(execution_id=e.id, task_id=ref, task_name=ref, phase_name="Apex",
                                     assigned_agent="admin", status=st))
    db_session.commit()
    ex = PhasedBuildExecutor(project_id=p.id, execution_id=e.id, db=db_session)
    ex._marquer_hors_perimetre([{"task_id": "T-2", "raison": "tache de Jordan"}])
    db_session.expire_all()
    t2 = db_session.query(TaskExecution).filter_by(execution_id=e.id, task_id="T-2").one()
    assert t2.status == TaskStatus.SKIPPED and "Jordan" in t2.last_error
    assert ex._taches_toutes_terminees([_t(1, "a"), _t(2, "b")]) is True
    assert ex._taches_toutes_terminees([_t(1, "a"), _t(3, "c")]) is False
    from app.services.phased_build_executor import PhaseStatus
    ex._sync_task_visibility(2, PhaseStatus.COMPLETED)
    db_session.expire_all()
    assert t2.status == TaskStatus.SKIPPED, "la synchro d'affichage ne la dit pas terminee"
