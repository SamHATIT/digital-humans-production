"""B14 / B15 — un BUILD n'est réussi que si ses tests passent dans l'org (BUILD 205 : 33 échecs sur 58, affiché « terminé »)."""
import asyncio
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services import tests_apex as ta
from app.services.phased_build_executor import PhasedBuildExecutor as P

C = "force-app/main/default/classes/"
SERVICE = "public with sharing class Svc { public static void f(Id loanId) {} }"
TEST = "@isTest\nprivate class SvcTest {\n @isTest static void a() { Assert.isTrue(true); }\n @isTest static void b() { Assert.isTrue(true); }\n}"
CORRIGE = TEST.replace("true)", "1 == 1)")
REGLE = {"task_id": "R", "task_type": "dev_validation", "assigned_agent": "Raj", "name": "Règles", "description": "Loan_Account_Type_Allowed Musée"}
DROITS = {"task_id": "D", "task_type": "config_profiles", "assigned_agent": "Raj", "name": "Droits", "description": "Loan_Officer readonly Insured_Value__c"}
T_CODE = {"task_id": "1", "task_type": "dev_apex", "assigned_agent": "Diego", "name": "Svc", "description": "service"}
T_TEST = {"task_id": "2", "task_type": "test_unit", "assigned_agent": "Diego", "name": "Écrire SvcTest", "description": "tests"}


def _sf(echecs=(), couverture=90, n=2, autre="Svc"):
    tests = [{"FullName": f"SvcTest.{m}", "Outcome": "Fail" if m in echecs else "Pass", "Message": "Le client doit être de type Musée" if m in echecs else None,
              "StackTrace": "line 3"} for m in ("a", "b")][:n]
    return {"status": 100 if echecs else 0, "result": {"summary": {}, "tests": tests, "coverage": {"coverage": [
        {"name": autre, "totalLines": 100, "totalCovered": couverture}, {"name": "ClasseDuClient", "totalLines": 900, "totalCovered": 0}]}}}


# --- Ce que l'auteur d'un test reçoit ---------------------------------------------------------------------------
def test_l_auteur_d_un_test_recoit_regles_droits_et_code():
    ex = P(project_id=1, execution_id=205, db=MagicMock())
    ex._taches_du_build, ex._publish_batch_progress = [T_CODE, T_TEST, REGLE, DROITS], MagicMock()
    vus = {}

    def diego(task, **k):
        vus[task["task_id"]] = task["description"]
        nom, code = ("Svc", SERVICE) if task["task_id"] == "1" else ("SvcTest", TEST)
        return {"success": True, "content": {"files": {f"{C}{nom}.cls": code}}}
    with patch("agents.roles.salesforce_developer_apex.generate_build", diego):
        asyncio.run(ex._generate_phase_batches_records("diego", [T_CODE, T_TEST], 2))
    assert "Loan_Account_Type_Allowed" in vus["2"] and "readonly Insured_Value__c" in vus["2"] and "f(Id loanId)" in vus["2"]
    assert vus["1"] == "service" and T_TEST["description"] == "tests"  # contrôle négatif ; la tâche d'origine est intacte


# --- Lecture du résultat ----------------------------------------------------------------------------------------
def test_resultat_lu_sur_nos_seules_classes():
    r = ta.resultat(_sf(("a",)), ["Svc", "SvcTest"])
    assert (r["ok"], r["lances"], r["couverture"]) == (False, 2, 90.0) and [e["methode"] for e in r["echecs"]] == ["a"]
    assert ta.resultat(_sf(), ["Svc"])["ok"] and not ta.resultat(_sf(couverture=60), ["Svc"])["ok"]


@pytest.mark.parametrize("reponse", [{}, {"message": "ERROR"}, {"result": {"tests": []}}, {"result": "x"}])
def test_aucun_test_execute_n_est_pas_un_succes(reponse):
    r = ta.resultat(reponse, ["Svc"])
    assert not r["ok"] and r["erreur"]


@pytest.mark.parametrize("apres, mot", [
    (TEST.replace(" @isTest static void b() { Assert.isTrue(true); }\n", ""), "removed: b"),
    (TEST.replace("Assert.isTrue(true); }\n}", "}\n}"), "assertions"),
    (TEST.replace("@isTest\nprivate", "@isTest(SeeAllData=true)\nprivate"), "SeeAllData")])
def test_correction_qui_affaiblit_refusee(apres, mot):
    assert mot in ta.affaibli(TEST, apres) and ta.affaibli(TEST, CORRIGE) == ""


def test_classes_de_test_reconnues_sur_les_vraies_reponses():
    from agents.roles.salesforce_developer_apex import _parse_code_files
    vus = {}
    for f in (Path(__file__).resolve().parents[1] / "fixtures/exec205/reponses_sonnet").glob("p2_*.txt"):
        vus.update({c.rsplit("/", 1)[-1]: ta.est_un_test(t) for c, t in _parse_code_files(f.read_text(encoding="utf-8")).items() if c.endswith((".cls", ".trigger"))})
    assert len(vus) == 12 and all(v == bool(re.search(r"Test\.cls$", n)) for n, v in vus.items())


# --- Le contrôle de fin de BUILD --------------------------------------------------------------------------------
def _ex(reponses, rendus=(), deploiements=None, flows=()):
    ex = P(project_id=1, execution_id=205, db=MagicMock())
    ex._taches_du_build = [T_CODE, T_TEST, REGLE, DROITS]
    ex._registres = {2: {"files": {f"{C}Svc.cls": SERVICE, f"{C}SvcTest.cls": TEST}}, 4: {"files": {"force-app/main/default/flows/F.flow-meta.xml": "x"}}}
    ex.jordan_service = MagicMock()
    ex.jordan_service.lancer_tests = AsyncMock(side_effect=reponses)
    ex.jordan_service.flows_inactifs = AsyncMock(return_value=list(flows))
    ex.jordan_service.deploy_phase = AsyncMock(side_effect=deploiements, return_value={"success": True})
    ex._sauver_phase_deployee, ex._elena_review = MagicMock(), AsyncMock(return_value={"verdict": "PASS"})
    ex.retours = []
    file = list(rendus)

    def diego(task, architecture_context, execution_id, previous_feedback=""):
        ex.retours.append((task["description"], previous_feedback))
        return {"success": True, "content": {"files": file.pop(0)}}
    ex._diego = diego
    return ex


def _controle(ex):
    with patch("agents.roles.salesforce_developer_apex.generate_build", ex._diego):
        return asyncio.run(ex._controler_l_org())


def test_tout_passe_rien_n_est_refait():
    ex = _ex([_sf()])
    r = _controle(ex)
    assert r["ok"] and r["lances"] == 2 and ex.retours == []
    assert ex.jordan_service.lancer_tests.await_args[0][0] == ["SvcTest"]


def test_un_test_rouge_revient_a_diego_puis_est_relance():
    ex = _ex([_sf(("a",)), _sf()], [{f"{C}SvcTest.cls": CORRIGE}])
    r = _controle(ex)
    assert r["ok"] and len(ex.retours) == 1
    tache, retour = ex.retours[0]
    assert "Loan_Account_Type_Allowed" in tache and "f(Id loanId)" in tache and "Le client doit être" in retour and "YOUR PREVIOUS VERSION" in retour
    phase, livre = ex.jordan_service.deploy_phase.await_args[0][:2]
    assert phase == 2 and livre["files"] == {f"{C}SvcTest.cls": CORRIGE}
    assert ex._sauver_phase_deployee.call_args[0][1]["files"][f"{C}SvcTest.cls"] == CORRIGE  # une relance repart de là
    ex._elena_review.assert_not_awaited()


def test_test_affaibli_jamais_deploye():
    vide = TEST.replace("Assert.isTrue(true);", "")
    ex = _ex([_sf(("a",))] * 9, [{f"{C}SvcTest.cls": vide}] * 9)
    r = _controle(ex)
    assert not r["ok"] and "SvcTest.a" in r["erreur"] and "assertions" in ex.retours[1][1]
    ex.jordan_service.deploy_phase.assert_not_awaited()


def test_code_de_production_change_relu_par_elena():
    neuf = {f"{C}SvcTest.cls": CORRIGE, f"{C}Svc.cls": SERVICE.replace("{}", "{ return; }")}
    ex = _ex([_sf(("a",)), _sf()], [neuf])
    assert _controle(ex)["ok"]
    assert set(ex._elena_review.await_args[0][1]["files"]) == {f"{C}Svc.cls", f"{C}SvcTest.cls"}
    refuse = _ex([_sf(("a",))] * 9, [neuf] * 9)
    refuse._elena_review = AsyncMock(return_value={"verdict": "FAIL", "issues": [], "feedback_for_developer": "contraire à la règle"})
    r = _controle(refuse)
    assert not r["ok"] and "contraire à la règle" in refuse.retours[1][1]
    refuse.jordan_service.deploy_phase.assert_not_awaited()


def test_une_classe_inconnue_du_build_n_est_jamais_deployee():
    ex = _ex([_sf(("a",)), _sf()], [{f"{C}SvcTest.cls": CORRIGE, f"{C}ClasseDuClient.cls": "public class ClasseDuClient {}"}])
    _controle(ex)
    assert list(ex.jordan_service.deploy_phase.await_args[0][1]["files"]) == [f"{C}SvcTest.cls"]


def test_essais_bornes_et_echec_nomme():
    ex = _ex([_sf(("a",))] * 9, [{f"{C}SvcTest.cls": TEST.replace("true)", f"{i} == {i})")} for i in range(9)])
    r = _controle(ex)
    assert not r["ok"] and "1 test(s) en echec sur 2" in r["erreur"] and ex.jordan_service.lancer_tests.await_count == ex.MAX_ESSAIS_TESTS


@pytest.mark.parametrize("ex, mot", [
    ({"flows": ["F"]}, "inactives : F"), ({"reponses": [{"message": "org injoignable"}]}, "org injoignable"),
    ({"reponses": [_sf(couverture=60)]}, "couverture 60"), ({"reponses": [_sf(autre="Autre")]}, "aucun test n'execute : Svc")])
def test_ce_que_diego_ne_corrige_pas_est_dit(ex, mot):
    ex = _ex(**{"reponses": [_sf()], **ex})
    r = _controle(ex)
    assert not r["ok"] and mot in r["erreur"] and ex.retours == []


def test_un_build_dont_les_tests_echouent_n_est_pas_reussi():
    ex = P(project_id=1, execution_id=205, db=MagicMock())
    ex.jordan_service = MagicMock()
    ex.jordan_service.verifier_connexion = AsyncMock(return_value={"connected": True})
    ex.jordan_service.generate_final_package_xml = AsyncMock(return_value={})
    ex._charger_phases_deployees = MagicMock(return_value={2: {"files": {f"{C}Svc.cls": SERVICE}}})
    ex._taches_toutes_terminees = MagicMock(return_value=True)
    ex._controler_l_org = AsyncMock(return_value={"ok": False, "erreur": "3 test(s) en echec sur 9"})
    r = asyncio.run(ex.execute_build([T_CODE]))
    assert not r["success"] and "3 test(s) en echec" in r["error"] and r["phases_completed"] == 1 and ex._registres[2]
    ex.jordan_service.generate_final_package_xml.assert_not_awaited()


def test_vraie_reponse_de_salesforce_205():
    """La réponse réelle du 25/12 : 32 tests rouges détaillés, un 33e échec (préparation commune) seulement compté."""
    import json
    brut = json.loads((Path(__file__).resolve().parents[1] / "fixtures/exec205/tests_apex.json").read_text(encoding="utf-8"))
    r = ta.resultat(brut, ["LoanTriggerHandler", "PieceReservationService", "LoanTriggerHandlerTest"])
    assert not r["ok"] and r["lances"] == 52 and len(r["echecs"]) == 32 and 60 < r["couverture"] < 95
    brut["result"]["tests"] = [t for t in brut["result"]["tests"] if t["Outcome"] == "Pass"]
    muet = ta.resultat(brut, ["LoanTriggerHandler"])
    assert not muet["ok"] and "33 echec(s)" in muet["erreur"]


def test_meme_code_rendu_jamais_redeploye():
    ex = _ex([_sf(("a",))] * 9, [{f"{C}SvcTest.cls": TEST}] * 9)
    assert not _controle(ex)["ok"] and "no change" in ex.retours[1][1]
    ex.jordan_service.deploy_phase.assert_not_awaited()


def test_jordan_lance_les_tests_et_lit_l_etat_des_flows():
    from contextlib import asynccontextmanager
    from app.services.jordan_deploy_service import JordanDeployService
    j = JordanDeployService.__new__(JordanDeployService)

    @asynccontextmanager
    async def acces():
        yield
    j._acces, j.sfdx_service = acces, MagicMock()
    j.sfdx_service._run_command = AsyncMock(return_value=(False, _sf(("a",))))
    assert asyncio.run(j.lancer_tests(["SvcTest", "BTest"]))["result"]["tests"]  # sf sort en erreur dès qu'un test est rouge
    args = j.sfdx_service._run_command.await_args[0][0]
    assert "SvcTest,BTest" in args and "--synchronous" not in args  # synchrone : une seule classe acceptée par Salesforce
    j.sfdx_service.requete = AsyncMock(return_value={"success": True, "records": [{"ApiName": "A", "IsActive": True}, {"ApiName": "B", "IsActive": False}], "error": None})
    assert asyncio.run(j.flows_inactifs(["A", "B", "Absent"])) == ["B", "Absent"]
    j.sfdx_service.requete = AsyncMock(return_value={"success": False, "records": [], "error": "refus"})
    with pytest.raises(RuntimeError, match="illisible"):
        asyncio.run(j.flows_inactifs(["A"]))
