"""BUILD 205, 25/12/2026, 20 h 34 : phase 5 acceptée par Elena, cinq détails chez Salesforce, puis trois refus d'Elena sur ce
qu'elle venait d'accepter. Les reprises perdaient des fichiers, en recréaient d'autres, et une relance repartait de zéro."""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services import coherence_droits as cd
from app.services.phased_build_executor import PhasedBuildExecutor as P

R = "force-app/main/default/"
PAGE, PERM = R + "flexipages/Loan_Record_Page.flexipage-meta.xml", R + "customPermissions/Choisir.customPermission-meta.xml"
XML_PAGE = "<FlexiPage><leftValue>{!$Permission.CustomPermission.Choisir}</leftValue><sobjectType>Loan__c</sobjectType><type>RecordPage</type></FlexiPage>"
ACTIVE = {R + "objects/Loan__c/Loan__c.object-meta.xml": "<CustomObject><actionOverrides><content>Loan_Record_Page</content></actionOverrides></CustomObject>"}


def _droits(**k):
    return {"type": "create_permission_set", "api_name": "Officer", **k}


# --- Reprise d'un lot -------------------------------------------------------------------------------------------
def test_un_fichier_non_rendu_et_non_vise_est_garde():
    avant = {"operations": [{"type": "create_tab", "api_name": "T"}], "files": {PAGE: "v1", PERM: "p", R + "groups/G.group-meta.xml": "g"}}
    rendu = P._lot_complete(avant, {"operations": [], "files": {PAGE: "v2"}}, [{"file": PAGE}, {"file": R + "groups/G.group-meta.xml"}])
    assert rendu["files"] == {PAGE: "v2", PERM: "p"}  # G était visé : le retirer est une correction possible
    assert [o["api_name"] for o in rendu["operations"]] == ["T"]


def test_un_lot_refait_ne_recree_pas_les_composants_des_autres():
    vue = {"type": "create_list_view", "object": "Loan__c", "api_name": "Retours"}
    voisin = {"operations": [vue, _droits()], "files": {PERM: "p", **ACTIVE}}
    neuf = {"operations": [{**vue, "label": "autre"}, _droits(custom_permissions=["Choisir"])], "files": {PERM: "x", PAGE: "v", **ACTIVE}}
    rendu = P._sans_les_voisins(neuf, [voisin])
    assert [o["type"] for o in rendu["operations"]] == ["create_permission_set"]  # réuni ensuite, donc gardé
    assert set(rendu["files"]) == {PAGE, *ACTIVE}


def test_remarques_numerotees_des_autres_lots_retirees():
    lot = {"operations": [], "files": {PAGE: "v"}}
    issues = [{"file": PAGE}, {"file": R + "dashboards/Suivi/Suivi_Prets.dashboard-meta.xml"}]
    texte = "Corrections :\n1. Loan_Record_Page : ajouter la règle.\n2. Suivi_Prets : retirer la colonne.\nLancer une validation."
    rendu = P._remarques_du_lot(texte, issues, lot)
    assert "Loan_Record_Page" in rendu and "Suivi_Prets" not in rendu and "Lancer une validation." in rendu


# --- Contrôles gratuits, avant Elena ----------------------------------------------------------------------------
@pytest.mark.parametrize("ops, fichiers, cible, mot", [
    ([_droits(custom_permissions=["Choisir"])], {PAGE: XML_PAGE, **ACTIVE}, PAGE, "does not exist"),
    ([_droits()], {PAGE: XML_PAGE, PERM: "p", **ACTIVE}, PERM, "granted"),
    ([_droits(custom_permissions=["Choisir"])], {PAGE: XML_PAGE, PERM: "p"}, PAGE, "actionOverrides"),
    ([_droits(application_visibilities=["Absente"])], {}, "Officer", "Absente"),
    ([], {R + "reports/S.reportFolder-meta.xml": "<ReportFolder><folderShares/></ReportFolder>", R + "dashboards/S.dashboardFolder-meta.xml": "<DashboardFolder/>"},
     R + "dashboards/S.dashboardFolder-meta.xml", "folderShares"),
])
def test_incoherence_entre_lots_trouvee_sans_elena(ops, fichiers, cible, mot):
    d = cd.defauts(ops, fichiers)
    assert [x["file"] for x in d] == [cible] and mot in d[0]["issue"] and d[0]["severity"] == "critical"


def test_controle_negatif_phase_coherente():
    assert cd.defauts([_droits(custom_permissions=["Choisir"], application_visibilities=["App", "standard__Sales"])],
                      {PAGE: XML_PAGE, PERM: "p", R + "applications/App.app-meta.xml": "a", **ACTIVE}) == []


# --- Compteurs et reprise de la phase ---------------------------------------------------------------------------
def _ex(avis, deploiements):
    ex = P(project_id=1, execution_id=205, db=MagicMock())
    ex.jordan_service = MagicMock()
    for n, v in (("create_phase_branch", {}), ("commit_files", {}), ("create_phase_pr", {})):
        setattr(ex.jordan_service, n, AsyncMock(return_value=v))
    ex.jordan_service.deploy_phase = AsyncMock(side_effect=deploiements)
    ex._update_phase_status = AsyncMock()
    ex._mark_tasks_completed = AsyncMock()
    ex._elena_review = AsyncMock(side_effect=avis)
    ex.appels = []

    async def lot(agent, taches, phase, contexte, retour=""):
        ex.appels.append(taches[0]["task_id"])
        return {"operations": [], "files": {R + f"groups/{taches[0]['task_id']}.group-meta.xml": f"v{len(ex.appels)}"}}
    ex._lot_ou_echec = lot
    ex._create_task_batches = lambda t, p: [[x] for x in t]
    ex._publish_batch_progress = MagicMock()
    return ex


TACHES = [{"task_id": "A", "name": "a"}, {"task_id": "B", "name": "b"}]
PHASE = {"phase": 5, "name": "security", "agent": "raj"}
REFUS = {"verdict": "FAIL", "issues": [{"severity": "critical", "file": "B", "description": "d"}], "feedback_for_developer": "f"}


def test_un_controle_gratuit_n_use_pas_les_essais_d_elena():
    ex = _ex([{**REFUS, "validation_type": "structural"}, {**REFUS, "validation_type": "structural"}, REFUS, REFUS, {"verdict": "PASS"}], [{"success": True}])
    assert asyncio.run(ex.execute_phase(PHASE, TACHES))["success"]


def test_controles_gratuits_bornes_eux_aussi():
    ex = _ex([{**REFUS, "validation_type": "structural"}] * 20, [])
    r = asyncio.run(ex.execute_phase(PHASE, TACHES))
    assert not r["success"] and ex._elena_review.await_count <= 6


def test_une_phase_refusee_reprend_ses_lots_a_la_relance():
    ex = _ex([REFUS, REFUS, REFUS], [])
    r = asyncio.run(ex.execute_phase(PHASE, TACHES))
    assert not r["success"] and ex.appels == ["A", "B", "B", "B"]
    garde = r["lots_refuses"]
    suite = _ex([REFUS, {"verdict": "PASS"}], [{"success": True}])
    r2 = asyncio.run(suite.execute_phase(PHASE, TACHES, lots_refuses=garde))
    assert r2["success"] and suite.appels == ["B"], "les lots gardés sont relus d'abord, seul le lot visé est refait"


def test_controle_negatif_taches_differentes_tout_est_refait():
    ex = _ex([{"verdict": "PASS"}], [{"success": True}])
    garde = {"taches": [["A"], ["Z"]], "lots": [{"files": {}}, {"files": {}}]}
    asyncio.run(ex.execute_phase(PHASE, TACHES, lots_refuses=garde))
    assert ex.appels == ["A", "B"]


def test_colonne_du_nom_dans_une_liste_associee():
    """Salesforce : « Could not find column [Name] in related list [Loans__r] »."""
    from app.services import champs_metadonnees as cm
    def page(liste):
        return ("<FlexiPage><componentInstance><componentInstanceProperties><name>relatedListApiName</name><value>" + liste + "</value></componentInstanceProperties>"
                "<componentInstanceProperties><name>relatedListFieldAliases</name><valueList><valueListItems><value>Name</value></valueListItems></valueList>"
                "</componentInstanceProperties><componentName>lst:dynamicRelatedList</componentName></componentInstance></FlexiPage>")
    assert "<value>NAME</value>" in cm.reparer_texte_xml(page("Loans__r"))
    assert "<value>Name</value>" in cm.reparer_texte_xml(page("Contacts"))  # contrôle négatif : autre nom, non deviné


def test_activation_dans_une_seule_application():
    """TASK-042 de la 205 : page de compte active « dans Loan_Management uniquement », sans toucher aux autres équipes."""
    from app.services.phase_aggregator import PhaseAggregator
    app = R + "applications/App.app-meta.xml"
    ns = 'xmlns="http://soap.sforce.com/2006/04/metadata"'

    def active(page, objet):
        return f"<CustomApplication {ns}><actionOverrides><content>{page}</content><pageOrSobjectType>{objet}</pageOrSobjectType></actionOverrides></CustomApplication>"
    lots = [{"operations": [], "files": {app: f"<CustomApplication {ns}><label>Prêts</label></CustomApplication>"}},
            {"operations": [], "files": {app: active("P1", "Account")}}, {"operations": [], "files": {app: active("P2", "Contact")}},
            {"operations": [], "files": {app: active("P2", "Contact")}}]
    texte = PhaseAggregator().aggregate(5, lots)["files"][app]
    assert texte.count("<actionOverrides>") == 2 and "P1" in texte and "P2" in texte and "Prêts" in texte
    page = {R + "flexipages/P1.flexipage-meta.xml": "<FlexiPage><sobjectType>Account</sobjectType><type>RecordPage</type></FlexiPage>"}
    assert cd.defauts([], {**page, app: texte}) == []
    assert "pageOrSobjectType" in cd.defauts([], page)[0]["issue"]
    garde = P._sans_les_voisins({"operations": [], "files": {app: "x"}}, [{"operations": [], "files": {app: "y"}}])
    assert garde["files"] == {app: "x"}
