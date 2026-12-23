"""B9, phase 6 (23/12/2026) — les données d'Aisha sont vraiment chargées, ou l'échec se voit."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services import chargement_donnees as cd
from app.services.phase_aggregator import PhaseAggregator
from app.services.phase_context_registry import PhaseContextRegistry
from app.services.phased_build_executor import PhasedBuildExecutor
from app.services.sf_admin_service import DeployResult, SFAdminService
from app.services.sfdx_service import SFDXService
from tests.services.test_b8_aucune_tache_perdue import _executeur

CSV = "Ext__c,Name\nA-1,Un\nA-2,Deux"
UPSERT = {"type": "upsert", "object": "Account", "external_id": "Ext__c", "file": "data/a.csv"}
SCRIPT = {"type": "apex", "file": "scripts/apex/02.apex"}
FICHIERS = {"data/a.csv": CSV, "scripts/apex/02.apex": "upsert x;"}
REPONSE = ("```csv\n// FILE: data/a.csv\n" + CSV + "\n```\n```apex\n// FILE: scripts/apex/02.apex\nupsert x;\n```\n"
           "```json\n" + json.dumps({"steps": [UPSERT, SCRIPT]}) + "\n```")


# ── Réponse d'Aisha ─────────────────────────────────────────────────────────

def _aisha(monkeypatch, reponse):
    import agents.roles.salesforce_data_migration as a
    vu = {}

    def llm(self, prompt, **k):
        vu["prompt"] = prompt
        return reponse, 1, 1, "m", "p"
    monkeypatch.setattr(a.DataMigrationAgent, "_call_llm", llm)
    monkeypatch.setattr(a.DataMigrationAgent, "_get_rag_context", lambda self, **k: "")
    monkeypatch.setattr(a.DataMigrationAgent, "_log_interaction", lambda self, **k: None)
    r = a.generate_build(task={"task_id": "T", "name": "Charger", "description": "Spéc"}, architecture_context="CTX", execution_id="1")
    return r, vu["prompt"]


def test_le_format_demande_est_celui_qui_est_lu(monkeypatch):
    """Le prompt demandait un objet JSON, l'analyseur cherchait des blocs de fichiers : jamais rien."""
    r, prompt = _aisha(monkeypatch, REPONSE)
    assert r["success"] and r["content"]["files"] == FICHIERS and r["content"]["steps"] == [UPSERT, SCRIPT]
    exemple, _ = _aisha(monkeypatch, prompt)  # l'exemple du prompt lui-même est lisible par le code
    assert "data/accounts.csv" in exemple["content"]["files"] and len(exemple["content"]["steps"]) == 3
    assert "EXTERNAL_ID_FIELD__c,Name,Parent__r.EXTERNAL_ID_FIELD__c" in prompt and "$" not in prompt


@pytest.mark.parametrize("reponse,mot", [
    ("```csv\n// FILE: data/a.csv\nA,B\n```", "aucun plan"),
    ("```json\n{\"steps\": [}\n```", "illisible"),
    ("```json\n{\"steps\": []}\n```", "sans fichier"),
])
def test_une_reponse_incomplete_est_un_echec_nomme(monkeypatch, reponse, mot):
    r, _ = _aisha(monkeypatch, reponse)
    assert r["success"] is False and mot in r["error"]


# ── Contrôle du plan ────────────────────────────────────────────────────────

def test_un_bon_plan_passe():
    assert cd.defauts([UPSERT, SCRIPT, {"type": "check", "query": "SELECT COUNT() FROM Account"}], FICHIERS) == []


@pytest.mark.parametrize("etape,fichiers,mot", [
    (UPSERT, {}, "not provided"), ({"type": "sql", "file": "x"}, {}, "unknown step"),
    ({**UPSERT, "object": "Account; rm"}, FICHIERS, "valid object"), ({**UPSERT, "external_id": None}, FICHIERS, "external_id"),
    ({**UPSERT, "external_id": "Autre__c"}, FICHIERS, "missing from the CSV"),
    (UPSERT, {"data/a.csv": "Ext__c,Name"}, "without any data"), (UPSERT, {"data/a.csv": "Ext__c,Name\nA-1"}, "number of columns"),
    ({"type": "check", "query": "DELETE x"}, {}, "SELECT"),
    (SCRIPT, {SCRIPT["file"]: "delete [SELECT Id FROM Account];"}, "deletes"),
    (SCRIPT, {SCRIPT["file"]: "Database.delete(x, false);"}, "deletes"),
])
def test_plans_refuses(etape, fichiers, mot):
    assert any(mot in d["issue"] for d in cd.defauts([etape], fichiers))


def test_le_mot_delete_en_commentaire_ou_en_texte_n_est_pas_un_effacement():
    code = "// never delete x\n/* delete [..] */ String s = 'delete me';\nupsert x;"
    assert cd.defauts([SCRIPT], {SCRIPT["file"]: code}) == []


def test_une_colonne_inventee_sur_un_objet_cree_par_le_build():
    ex = _executeur()
    ex.context_registry.register_batch_output(1, {"operations": MODELE})
    csv_ = {"data/q.csv": "Libre__c,Invente__c,Compte__r.Ext__c,Name\n1,2,3,4"}
    etape = {"type": "upsert", "object": "Quota__c", "external_id": "Libre__c", "file": "data/q.csv"}
    r = asyncio.run(PhasedBuildExecutor._elena_review(ex, 6, {"files": csv_, "steps": [etape]}))
    assert r["verdict"] == "FAIL" and "Invente__c" in r["issues"][0]["issue"] and "Name" not in r["issues"][0]["issue"]
    assert cd.defauts([UPSERT], FICHIERS, {"Quota__c": ["Libre__c"]}) == [], "objet déjà dans l'org : non contrôlé"


def test_un_plan_refuse_revient_a_aisha_sans_revue_payee():
    interdit = MagicMock(side_effect=AssertionError("revue payée inutile"))
    with patch("agents.roles.salesforce_qa_tester.generate_test", interdit):
        r = asyncio.run(PhasedBuildExecutor._elena_review(_executeur(), 6, {"files": {}, "steps": [UPSERT]}))
    assert r["verdict"] == "FAIL" and r["issues"][0]["file"] == "data/a.csv"


# ── Contexte et assemblage ──────────────────────────────────────────────────

def test_un_lot_voit_les_fichiers_des_lots_precedents_et_les_etapes_restent_dans_l_ordre():
    reg = PhaseContextRegistry()
    reg.register_batch_output(6, {"files": {"data/a.csv": CSV}, "steps": []})
    assert "data/a.csv : Ext__c,Name" in reg.get_context_for_batch(6)
    a = PhaseAggregator().aggregate(6, [{"files": {"data/a.csv": CSV}}, {"files": {}, "steps": [UPSERT]}, {"steps": [SCRIPT]}])
    assert a["steps"] == [UPSERT, SCRIPT]


MODELE = [{"type": "create_object", "api_name": "Quota__c"}, {"type": "create_object", "api_name": "Regle__mdt"},
          {"type": "create_field", "object": "Quota__c", "api_name": "Libre__c", "field_type": "Text"},
          {"type": "create_field", "object": "Quota__c", "api_name": "Oblige__c", "field_type": "Text", "required": True},
          {"type": "create_field", "object": "Quota__c", "api_name": "Compte__c", "field_type": "MasterDetail"},
          {"type": "create_field", "object": "Account", "api_name": "Calcul__c", "field_type": "Formula"},
          {"type": "create_field", "object": "Regle__mdt", "api_name": "V__c", "field_type": "Text"}]


def test_droits_du_chargement():
    e = cd.ensemble_de_chargement(MODELE)
    assert [o["object"] for o in e["object_permissions"]] == ["Quota__c"]
    assert {f["field"]: f["editable"] for f in e["field_permissions"]} == {"Quota__c.Libre__c": True, "Account.Calcul__c": False}


# ── Exécution ───────────────────────────────────────────────────────────────

@pytest.fixture
def jordan():
    from app.services.jordan_deploy_service import JordanDeployService
    j = JordanDeployService(1, MagicMock())
    ok = {"success": True, "error": None}
    j.sfdx_service = SimpleNamespace(
        check_connection=AsyncMock(return_value={"connected": True, "username": "u@example.test"}),
        attribuer_ensemble=AsyncMock(return_value=ok), retirer_ensemble=AsyncMock(return_value=ok),
        upsert_csv=AsyncMock(return_value={**ok, "traitees": 2}), execute_anonymous=AsyncMock(return_value=ok),
        requete=AsyncMock(return_value={**ok, "total": 2}))
    j.sf_admin_service = MagicMock()
    j.sf_admin_service.execute_plan.return_value = DeployResult(success=True)
    return j


def _phase6(j, steps, files=FICHIERS):
    return asyncio.run(j.deploy_phase(6, {"steps": steps, "files": files, "data_model_operations": MODELE}, "b"))


def test_les_etapes_sont_executees_avec_les_droits_puis_les_droits_sont_retires(jordan):
    r = _phase6(jordan, [UPSERT, SCRIPT, {"type": "check", "query": "SELECT COUNT() FROM Account", "expected": 2}])
    assert r["success"], r
    s = jordan.sfdx_service
    assert s.upsert_csv.await_args.args[0] == "Account" and s.upsert_csv.await_args.args[2] == "Ext__c"
    s.execute_anonymous.assert_awaited_once_with("upsert x;")
    s.attribuer_ensemble.assert_awaited_once_with(cd.ENSEMBLE_CHARGEMENT)
    s.retirer_ensemble.assert_awaited_once_with(cd.ENSEMBLE_CHARGEMENT, "u@example.test")
    assert r["deployed_components"][0] == "upsert data/a.csv"


@pytest.mark.parametrize("methode,etape", [("upsert_csv", UPSERT), ("execute_anonymous", SCRIPT)])
def test_une_etape_refusee_arrete_tout_revient_a_aisha_et_retire_les_droits(jordan, methode, etape):
    getattr(jordan.sfdx_service, methode).return_value = {"success": False, "error": "2 ligne(s) refusee(s)"}
    r = _phase6(jordan, [etape, {"type": "check", "query": "SELECT Id FROM Account"}])
    assert r["success"] is False and "refusee" in r["error"]
    assert r["composants_en_echec"] == [{"file": etape["file"], "issue": "2 ligne(s) refusee(s)"}]
    jordan.sfdx_service.requete.assert_not_awaited()
    jordan.sfdx_service.retirer_ensemble.assert_awaited_once()


def test_un_comptage_inattendu_est_un_echec(jordan):
    r = _phase6(jordan, [{"type": "check", "query": "SELECT COUNT() FROM Account", "expected": 20}])
    assert r["success"] is False and "2 trouve(s), 20 attendu(s)" in r["error"]


def test_a_la_reprise_seule_l_etape_corrigee_est_rejouee(jordan):
    jordan.sfdx_service.execute_anonymous.return_value = {"success": False, "error": "x"}
    _phase6(jordan, [UPSERT, SCRIPT])
    jordan.sfdx_service.execute_anonymous.return_value = {"success": True}
    r = _phase6(jordan, [UPSERT, SCRIPT], {**FICHIERS, SCRIPT["file"]: "upsert y;"})
    assert r["success"] and jordan.sfdx_service.upsert_csv.await_count == 1
    _phase6(jordan, [UPSERT], {"data/a.csv": CSV + "\nA-3,Trois"})
    assert jordan.sfdx_service.upsert_csv.await_count == 2, "un CSV modifié est rechargé"


def test_droits_refuses_rien_n_est_charge(jordan):
    jordan.sf_admin_service.execute_plan.return_value = DeployResult(success=False, errors=["refus"])
    assert _phase6(jordan, [UPSERT])["success"] is False
    jordan.sfdx_service.upsert_csv.assert_not_awaited()


def test_sans_etape_les_fichiers_sont_gardes_et_rien_n_est_dit_charge(jordan):
    r = _phase6(jordan, [])
    assert r["success"] and r["deployed_components"] == []
    jordan.sfdx_service.attribuer_ensemble.assert_not_awaited()


# ── Commandes `sf` ──────────────────────────────────────────────────────────

def _sf(monkeypatch, ok, reponse):
    s = SFDXService(target_org="a")
    monkeypatch.setattr(s, "_refuser_ecriture", MagicMock())
    monkeypatch.setattr(s, "_run_command", AsyncMock(return_value=(ok, reponse)))
    return s


def test_une_ligne_refusee_est_un_echec(monkeypatch):
    info = {"state": "JobComplete", "numberRecordsProcessed": 20, "numberRecordsFailed": 1}
    r = asyncio.run(_sf(monkeypatch, True, {"result": {"jobInfo": info}}).upsert_csv("Account", "/x.csv", "Ext__c"))
    assert r["success"] is False and "1 ligne(s) refusee(s) sur 20" in r["error"]
    s = _sf(monkeypatch, True, {"result": {"jobInfo": {**info, "numberRecordsFailed": 0}}})
    r = asyncio.run(s.upsert_csv("Account", "/x.csv", "Ext__c"))
    assert r["success"] and r["traitees"] == 20
    s._refuser_ecriture.assert_called_once()


def test_attribution_deja_faite(monkeypatch):
    f = lambda m: {"result": {"failures": [{"message": m}]}}  # noqa: E731
    assert asyncio.run(_sf(monkeypatch, False, f("Duplicate PermissionSetAssignment")).attribuer_ensemble("X"))["success"]
    r = asyncio.run(_sf(monkeypatch, False, f("not found")).attribuer_ensemble("X"))
    assert r["success"] is False and "not found" in r["error"]


# ── Droits des ensembles : rien n'est accordé par défaut ────────────────────

@pytest.mark.parametrize("cles", [
    {"allow_read": True, "allow_create": False, "allow_edit": False}, {"allowRead": True}, {"read": True, "create": False}])
def test_un_ensemble_en_lecture_seule_le_reste(tmp_path, cles):
    """Le générateur lisait `allowCreate`, « oui » par défaut ; Raj écrit `allow_create`."""
    s = SFAdminService("o", persist_dir=str(tmp_path))
    s._generate_permission_set({"api_name": "PS", "label": "PS", "object_permissions": [{"object": "Account", **cles}, {"object": "Rien__c"}],
                                "field_permissions": [{"field": "Account.A__c", "readable": True}, {"object": "Account", "field": "B__c", "editable": True}]}, str(tmp_path))
    x = next(tmp_path.rglob("*.permissionset-meta.xml")).read_text()
    assert "<allowRead>true" in x and "<allowCreate>false" in x and "<allowEdit>false" in x and "<allowDelete>false" in x
    assert "Rien__c" not in x
    assert "<editable>false</editable>\n        <field>Account.A__c" in x and "<editable>true</editable>\n        <field>Account.B__c" in x
