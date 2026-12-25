"""BUILD 205, phase 5 (25/12/2026) : les treize lots de Raj s'ignoraient. Dossier de tableaux de bord sans partage faute de
connaître celui des rapports, permission créée par une page et accordée à personne, pages jamais activées."""
import asyncio
import xml.etree.ElementTree as ET
from unittest.mock import AsyncMock, MagicMock, patch

from app.services import champs_metadonnees as cm
from app.services import exemples_metadonnees as ex_meta
from app.services.phase_aggregator import PhaseAggregator
from app.services.phased_build_executor import PhasedBuildExecutor
from app.services.sf_admin_service import SFAdminService

R = "force-app/main/default/"
DOSSIER = f'<ReportFolder xmlns="{cm.NS}"><folderShares><sharedTo>AllInternalUsers</sharedTo></folderShares><name>Suivi</name></ReportFolder>'
RAPPORT = f'<Report xmlns="{cm.NS}"><columns><field>CUST_NAME</field></columns><columns><field>Loan__c.Due__c</field></columns><name>{"R" * 3000}</name></Report>'


def _obj(corps):
    return f'<CustomObject xmlns="{cm.NS}">{corps}</CustomObject>'


def test_un_lot_voit_ce_que_les_autres_ont_produit():
    ex = PhasedBuildExecutor(project_id=1, execution_id=205, db=MagicMock())
    ex._publish_batch_progress = MagicMock()
    vus = []

    def raj(phase, target, task_description, context, **k):
        vus.append(context.get("components_context", ""))
        if target == "Rapports":
            return {"success": True, "operations": [], "files": {R + "reports/Suivi.reportFolder-meta.xml": DOSSIER, R + "reports/Suivi/R.report-meta.xml": RAPPORT}}
        return {"success": True, "operations": [{"type": "create_permission_set", "api_name": "Loan_Officer"}], "files": {}}
    taches = [{"task_id": i, "task_type": "config_reports", "assigned_agent": "Raj", "name": n, "description": n} for i, n in (("1", "Rapports"), ("2", "Tableau"))]
    with patch("agents.roles.salesforce_admin.generate_build_v2", raj):
        lots, recs = asyncio.run(ex._generate_phase_batches_records("raj", taches, 5))
        assert "Suivi.reportFolder" not in vus[0] and "AllInternalUsers" in vus[1]
        assert "Loan__c.Due__c" in vus[1] and "RRRR" not in vus[1]  # colonnes d'un rapport, pas son contenu
        asyncio.run(ex._generate_retry_batches("raj", taches, 5, "r", lots, recs, [{"severity": "critical", "file": R + "reports/Suivi/R.report-meta.xml"}]))
    assert "Loan_Officer" in vus[2] and "AllInternalUsers" not in vus[2]  # sa propre version arrive autrement


def test_deux_lots_completent_le_meme_objet():
    c = R + "objects/Loan__c/Loan__c.object-meta.xml"
    page = _obj("<actionOverrides><actionName>View</actionName><content>P</content><formFactor>Large</formFactor></actionOverrides>"
                "<actionOverrides><actionName>View</actionName><content>P</content><formFactor>Small</formFactor></actionOverrides>")
    ag = PhaseAggregator().aggregate(5, [{"operations": [], "files": {c: _obj("<sharingModel>Read</sharingModel>")}}, {"operations": [], "files": {c: page}}])
    racine = ET.fromstring(ag["files"][c])
    assert [e.tag.split("}")[1] for e in racine] == ["sharingModel", "actionOverrides", "actionOverrides"]
    pret = {"type": "create_object", "api_name": "Loan__c", "label": "Prêt", "plural_label": "Prêts"}
    cm.partage_des_objets(ag, [pret])
    fusion = cm.completer(SFAdminService._object_to_xml(MagicMock(), ag["operations"][0]), ag["files"][c])
    assert fusion.count("<actionOverrides>") == 2 and "<label>Prêt</label>" in fusion


def test_partage_en_json_et_page_en_fichier_sur_un_objet_standard():
    c = R + "objects/Account/Account.object-meta.xml"
    ag = {"operations": [{"type": "create_object", "object": "Account", "sharingModel": "Private"}],
          "files": {c: _obj("<actionOverrides><actionName>View</actionName></actionOverrides>")}}
    cm.partage_des_objets(ag, [])
    assert "<sharingModel>Private" in ag["files"][c] and "<actionOverrides>" in ag["files"][c]


def test_permission_personnalisee_ecrite_et_reunie(tmp_path):
    droits = {"type": "create_permission_set", "api_name": "O", "label": "O", "object_permissions": [{"object": "Loan__c", "allow_read": True}]}
    ajout = {"type": "create_permission_set", "api_name": "O", "custom_permissions": ["Manage_Pieces"]}
    ops = PhaseAggregator().aggregate(5, [{"operations": [o], "files": {}} for o in (droits, ajout)])["operations"]
    assert len(ops) == 1 and ops[0]["custom_permissions"] == ["Manage_Pieces"] and not cm.defauts(ops)
    svc = SFAdminService.__new__(SFAdminService)
    svc.created_components = []
    svc._generate_permission_set(ops[0], str(tmp_path))
    xml = next(tmp_path.rglob("*.permissionset-meta.xml")).read_text(encoding="utf-8")
    assert "<customPermissions>" in xml and "<name>Manage_Pieces</name>" in xml


def test_modele_de_page_dit_comment_l_activer():
    t = ex_meta.pour_la_tache("", "Assembler la Record Page X")
    assert "<actionOverrides>" in t and "objects/Request__c/Request__c.object-meta.xml" in t and "<formFactor>Small</formFactor>" in t
    assert "<actionOverrides>" not in ex_meta.pour_la_tache("", "Créer les six rapports")
