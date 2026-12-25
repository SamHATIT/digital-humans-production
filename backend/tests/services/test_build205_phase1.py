"""BUILD de la 205 (24/12/2026), phase 1 : le plan de Raj était bon, notre code le dénaturait.

Données : réponses réelles de Raj et d'Elena (brief fictif). Validées à blanc par Salesforce une fois traduites
(`sf project deploy start --dry-run`, org d'essai) ; ici, sans réseau.
"""
import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from agents.roles.salesforce_admin import _parse_build_v2_response
from app.services import champs_metadonnees as cm
from app.services.phase_aggregator import PhaseAggregator
from app.services.phase_context_registry import PhaseContextRegistry
from app.services.phased_build_executor import PhasedBuildExecutor
from app.services.sf_admin_service import SFAdminService

F = Path(__file__).parents[1] / "fixtures" / "exec205"
N = "{" + cm.NS + "}"


def _lots():
    return [_parse_build_v2_response((F / "raj" / f"{i}.txt").read_text(), 1) for i in range(2981, 2986)]


def _agrege():
    ag = PhaseAggregator().aggregate(1, _lots())
    ag["operations"] = [o for o in ag["operations"] if o["type"] != "update_record_type_picklist"]
    return ag


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(SFAdminService, "_version_api", staticmethod(lambda execution_id=None: "68.0"))
    return SFAdminService("org-fictive")


def _champ(tmp, objet, champ):
    return ET.parse(tmp / f"force-app/main/default/objects/{objet}/fields/{champ}.field-meta.xml").getroot()


def _v(racine, balise):
    return racine.findtext(N + balise)


def test_plan_reel_traduit_sans_perte(service, tmp_path):
    ag = _agrege()
    assert cm.defauts(ag["operations"]) == []
    service._generate_metadata_files(ag["operations"], str(tmp_path))
    service._ecrire_fichiers(ag["files"], str(tmp_path))
    md = _champ(tmp_path, "Loan_Item__c", "Loan__c")
    assert _v(md, "type") == "MasterDetail" and md.find(N + "required") is None
    piece = _champ(tmp_path, "Loan_Item__c", "Exhibition_Piece__c")
    assert (_v(piece, "required"), _v(piece, "deleteConstraint")) == ("true", "Restrict")
    statut = _champ(tmp_path, "Loan_Item__c", "Loan_Status__c")
    assert _v(statut, "formula") == "TEXT(Loan__r.Status__c)" and statut.find(N + "length") is None
    debut = _champ(tmp_path, "Loan_Item__c", "Reservation_Start_Date__c")
    assert (_v(debut, "type"), _v(debut, "formula")) == ("Date", "Loan__r.Departure_Date__c")
    ref = _champ(tmp_path, "Exhibition_Piece__c", "Reference__c")
    assert [_v(ref, b) for b in ("unique", "caseSensitive", "externalId", "required")] == ["true", "false", "true", "true"]
    compte = _champ(tmp_path, "Loan__c", "Account__c")   # `update_field` d'un autre lot, réuni au champ
    assert _v(compte, "required") == "true"
    assert compte.findtext(f"{N}lookupFilter/{N}isOptional") == "true"
    assert compte.findtext(f"{N}lookupFilter/{N}filterItems/{N}value") == "Musée,Galerie"
    contact = _champ(tmp_path, "Loan__c", "Contact__c")
    assert contact.findtext(f"{N}lookupFilter/{N}filterItems/{N}valueField") == "$Source.Account__c"
    assert _v(_champ(tmp_path, "Loan__c", "Status__c"), "trackHistory") == "true"
    pret = ET.parse(tmp_path / "force-app/main/default/objects/Loan__c/Loan__c.object-meta.xml").getroot()
    assert _v(pret, "enableHistory") == "true" and pret.findtext(f"{N}nameField/{N}displayFormat") == "PRET-{00000}"
    assert "standardValueSets/AccountType" in "".join(ag["files"])


@pytest.mark.parametrize("op, attendu", [
    ({"field_type": "Geolocation"}, "unknown field_type"),
    ({"field_type": "Formula", "return_type": "Date"}, "needs `formula`"),
    ({"field_type": "Formula", "formula": "1"}, "return_type"),
    ({"field_type": "Picklist"}, "values"),
    ({"field_type": "Summary", "summary_operation": "sum"}, "summary_foreign_key"),
    ({"field_type": "Text", "chiffrement": "AES"}, "chiffrement"),
])
def test_ce_qui_ne_peut_etre_ecrit_est_refuse(op, attendu):
    d = cm.defauts([{"type": "create_field", "object": "A__c", "api_name": "B__c", **op}])
    assert len(d) == 1 and attendu in d[0]["issue"] and d[0]["file"] == "A__c.B__c"


@pytest.mark.parametrize("type_", sorted(cm.XML_SEULEMENT))
def test_les_coquilles_vides_passent_par_un_fichier(type_):
    assert "XML file" in cm.defauts([{"type": type_, "api_name": "X"}])[0]["issue"]


def test_controle_negatif_champs_simples_acceptes():
    assert cm.defauts([{"type": "create_field", "object": "A__c", "api_name": "B__c", "field_type": "Text", "length": 20},
                       {"type": "create_object", "api_name": "A__c", "label": "A"}]) == []


def test_cumul_et_formule_case_a_cocher():
    x = cm.champ_xml({"api_name": "Total__c", "object": "Loan__c", "field_type": "Roll-Up Summary", "summary_operation": "SUM",
                      "summary_foreign_key": "Loan_Item__c.Loan__c", "summarized_field": "Loan_Item__c.Insured_Value__c"})
    assert "<type>Summary</type>" in x and "<summaryOperation>sum</summaryOperation>" in x and "<required>" not in x
    f = cm.champ_xml({"api_name": "Late__c", "field_type": "Formula", "return_type": "Checkbox", "formula": "D__c < TODAY()"})
    assert "<type>Checkbox</type>" in f and "D__c &lt; TODAY()" in f and "defaultValue" not in f


@pytest.mark.parametrize("obligatoire, contrainte, attendu", [
    (True, None, "Restrict"), (True, "Cascade", "Cascade"), (False, None, "SetNull"), (False, "Restrict", "Restrict")])
def test_contrainte_de_suppression(obligatoire, contrainte, attendu):
    x = cm.champ_xml({"api_name": "A__c", "field_type": "Lookup", "reference_to": "Account", "required": obligatoire,
                      "delete_constraint": contrainte})
    assert f"<deleteConstraint>{attendu}</deleteConstraint>" in x


def test_historique_seulement_si_l_objet_le_suit():
    op = {"api_name": "A__c", "field_type": "Date", "track_history": True}
    assert "trackHistory" not in cm.champ_xml(op) and "<trackHistory>true</trackHistory>" in cm.champ_xml(op, True)


def test_le_lot_qui_cree_l_objet_fait_foi():
    ebauche = {"operations": [{"type": "create_field", "object": "B__c", "api_name": "X__c", "field_type": "Text", "length": 1}]}
    maitre = {"operations": [{"type": "create_object", "api_name": "B__c"},
                             {"type": "create_field", "object": "B__c", "api_name": "X__c", "field_type": "Text", "length": 9}]}
    ops = PhaseAggregator().aggregate(1, [ebauche, maitre])["operations"]
    assert [o["type"] for o in ops] == ["create_object", "create_field"] and ops[1]["length"] == 9
    seul = PhaseAggregator().aggregate(1, [ebauche])["operations"]   # contrôle négatif : objet d'une autre phase
    assert len(seul) == 1


def test_un_fichier_complete_le_plan_sans_l_ecraser():
    plan = cm.champ_xml({"api_name": "A__c", "field_type": "Lookup", "reference_to": "Account", "required": True})
    fichier = (f'<CustomField xmlns="{cm.NS}"><fullName>A__c</fullName><required>false</required>'
               "<deleteConstraint>SetNull</deleteConstraint><lookupFilter><active>true</active></lookupFilter></CustomField>")
    r = ET.fromstring(cm.completer(plan, fichier))
    assert _v(r, "required") == "true" and _v(r, "deleteConstraint") == "Restrict" and r.find(N + "lookupFilter") is not None


def _svs(*noms):
    return f'<StandardValueSet xmlns="{cm.NS}">' + "".join(
        f"<standardValue><fullName>{n}</fullName></standardValue>" for n in noms) + "</StandardValueSet>"


def test_les_valeurs_existantes_du_client_sont_gardees(service, tmp_path, monkeypatch):
    d = tmp_path / "force-app/main/default/standardValueSets"
    d.mkdir(parents=True)
    f = d / "AccountType.standardValueSet-meta.xml"
    f.write_text(_svs("Prospect", "Musée"), encoding="utf-8")

    def lecture(cmd, cwd=None, **k):
        assert "retrieve" in cmd
        c = Path(cwd) / "force-app/main/default/standardValueSets"
        c.mkdir(parents=True)
        (c / f.name).write_text(_svs("Prospect", "Other"), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "{}", "")
    monkeypatch.setattr(subprocess, "run", lecture)
    assert service._completer_valeurs_standard(str(tmp_path)) is None
    assert [x.text for x in ET.parse(f).getroot().iter(N + "fullName")] == ["Prospect", "Other", "Musée"]
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, "", "panne"))
    assert "refuse" in service._completer_valeurs_standard(str(tmp_path)), "lecture impossible : rien n'est déployé"


# ── Boucle de correction ───────────────────────────────────────────────────

def test_les_remarques_d_elena_arrivent_au_developpeur():
    """`generate_test` range l'avis sous `content.code_review` : il était lu à la racine, donc vide."""
    revue = json.loads((F / "elena_2992.json").read_text())
    avis = PhasedBuildExecutor._avis_d_elena(
        {"verdict": "FAIL", "content": {"code_review": revue}, "feedback": revue["feedback_for_developer"]})
    assert "étapes 17 et 18" in avis["feedback_for_developer"]
    assert avis["issues"] and {i["severity"] for i in avis["issues"]} == {"critical"}, "les réserves ne relancent pas de lot"


def test_refus_sans_raison_dit_et_accord_inchange():
    assert "sans raison" in PhasedBuildExecutor._avis_d_elena({"verdict": "FAIL"})["feedback_for_developer"]
    assert PhasedBuildExecutor._avis_d_elena({"verdict": "PASS"})["feedback_for_developer"] == ""


def test_avis_d_elena_par_la_vraie_fonction(monkeypatch):
    """Contrat entre l'agent et l'exécuteur : la vraie `generate_test`, seul l'appel au modèle est remplacé."""
    from agents.roles import salesforce_qa_tester as qa
    texte = (F / "elena_2992.json").read_text()
    monkeypatch.setattr(qa, "LLM_SERVICE_AVAILABLE", True)
    monkeypatch.setattr(qa, "LLM_LOGGER_AVAILABLE", False)
    monkeypatch.setattr(qa, "generate_llm_response", lambda **k: {"success": True, "content": texte, "model": "faux"}, raising=False)
    avis = PhasedBuildExecutor._avis_d_elena(qa.generate_test({"code_files": {"plan.json": "{}"}}, "205"))
    assert avis["verdict"] == "FAIL" and len(avis["issues"]) == 2 and avis["feedback_for_developer"]


def test_un_lot_refait_ne_croit_pas_son_objet_deja_cree():
    r, lots = PhaseContextRegistry(), _lots()
    for l in lots:
        r.register_batch_output(1, l)
    assert "Loan__c" in r.generated_objects
    r.oublier_lot(lots[2])
    assert "Loan__c" not in r.generated_objects and "Loan__c" not in r.get_context_for_batch(1).split("Objets:**")[1].replace("Loan_Item__c", "")
    assert {"Exhibition_Piece__c", "Loan_Item__c"} <= set(r.generated_objects), "les autres lots restent"


def test_les_flows_et_champs_de_la_phase_4_sont_connus_de_la_phase_5():
    r = PhaseContextRegistry()
    r.register_batch_output(4, {"operations": [{"type": "create_field", "object": "Loan__c", "api_name": "Total__c"}],
                                "files": {"force-app/main/default/flows/F1.flow-meta.xml": "<Flow/>"}})
    assert "Total__c" in r.generated_fields["Loan__c"] and r.generated_flows == ["F1"]


def test_droits_et_vue_complets(service, tmp_path):
    service._generate_permission_set({"api_name": "P", "class_accesses": ["C1"], "tab_settings": [{"tab": "Loan__c"}],
                                      "application_visibilities": ["App"], "user_permissions": ["RunReports"]}, str(tmp_path))
    x = (tmp_path / "force-app/main/default/permissionsets/P.permissionset-meta.xml").read_text()
    for t in ("<apexClass>C1</apexClass>", "<tab>Loan__c</tab>", "<application>App</application>", "<name>RunReports</name>"):
        assert t in x
    service._generate_list_view({"object": "Loan__c", "api_name": "V", "columns": ["Name", "Status__c"],
                                 "filters": [{"field": "Status__c", "value": "En cours"}]}, str(tmp_path))
    v = (tmp_path / "force-app/main/default/objects/Loan__c/listViews/V.listView-meta.xml").read_text()
    assert "<columns>NAME</columns>" in v and "<value>En cours</value>" in v


def test_declencheur_range_sous_classes_et_meta_en_trop():
    r = PhaseAggregator().aggregate(2, [{"files": {
        "force-app/main/default/classes/LoanTrigger.trigger": "trigger LoanTrigger on Loan__c (after update) {}",
        "force-app/main/default/classes/LoanTrigger.trigger-meta.xml": "<x/>",
        "force-app/main/default/classes/LoanTrigger.cls-meta.xml": "<x/>",
        "force-app/main/default/classes/Service.cls": "public class Service {}"}}])["files"]
    assert set(r) == {"force-app/main/default/triggers/LoanTrigger.trigger", "force-app/main/default/classes/Service.cls"}


def test_un_test_jest_n_est_pas_un_composant(service, tmp_path):
    from agents.roles.salesforce_qa_tester import structural_validation
    b = "force-app/main/default/lwc/sel/"
    bon = {b + "sel.js": "import { LightningElement } from 'lwc';\nexport default class Sel extends LightningElement {}",
           b + "sel.html": "<template></template>", b + "sel.js-meta.xml": "<x/>",
           b + "__tests__/sel.test.js": "describe('c-sel', () => {});"}
    assert structural_validation(bon, 3)["valid"]
    assert not structural_validation({**bon, b + "sel.js": "describe('x')"}, 3)["valid"]   # contrôle négatif
    service._create_sfdx_project(str(tmp_path))
    assert "__tests__" in (tmp_path / ".forceignore").read_text()


def test_contexte_dit_le_type_et_ce_qui_est_en_lecture_seule():
    r = PhaseContextRegistry()
    r.register_batch_output(1, _agrege())
    t = r.get_full_data_model()
    assert "Loan_Status__c (formula Text, read-only)" in t and "Loan__c (MasterDetail to Loan__c)" in t
    assert "En préparation | Confirmé" in t and "Departure_Date__c (Date, required)" in t


@pytest.mark.parametrize("texte, attendu", [
    ("<F>\n  <expression>A < B && C > 1</expression>\n</F>", "A < B && C > 1"), ("<F>\n  <label>R & D</label>\n</F>", "R & D")])
def test_texte_xml_repare(texte, attendu):
    assert ET.fromstring(cm.reparer_texte_xml(texte))[0].text == attendu


@pytest.mark.parametrize("texte", ["<F>\n  <a>A &lt; B</a>\n</F>", "<F><a></F>"])
def test_controle_negatif_xml_lisible_ou_casse_inchange(texte):
    assert cm.reparer_texte_xml(texte) == texte


def test_enregistrement_hors_metadonnees_personnalisees_refuse():
    op = {"type": "create_custom_metadata_record", "api_name": "R", "object": "CustomNotificationType"}
    assert "notificationtypes/" in cm.defauts([op])[0]["issue"] and not cm.defauts([{**op, "object": "Regle__mdt"}])


def test_exemples_de_flow_lisibles_par_notre_lecteur():
    """Les exemples donnés à Raj sont acceptés par Salesforce (à blanc, 24/12/2026) : ils doivent le rester à la lecture."""
    from agents.roles import salesforce_admin as sa
    fichiers = sa._parse_build_v2_response(sa.BUILD_V2_FLOW_EXAMPLE, 4)["files"]
    assert {c.split("/")[-1] for c in fichiers} >= {"Example_Daily_Alert.flow-meta.xml", "Example_Recalculate_Contacts.flow-meta.xml",
                                                         "Example_Before_Delete.flow-meta.xml", "Late_Case_Alert.notiftype-meta.xml"}
    for texte in fichiers.values():
        ET.fromstring(texte.encode("utf-8"))


_FLOW = ('<?xml version="1.0" encoding="UTF-8"?>\n<Flow xmlns="http://soap.sforce.com/2006/04/metadata">\n'
         '  <assignments><name>A</name></assignments>\n  <label>L</label>\n%s</Flow>\n')


def test_elements_d_un_flow_regroupes_par_type():
    """Salesforce : « Element assignments is duplicated at this location in type Flow »."""
    rendu = cm.reparer_texte_xml(_FLOW % '  <assignments><name>B</name></assignments>\n')
    racine = ET.fromstring(rendu.encode("utf-8"))
    assert [e.tag.split("}")[1] for e in racine] == ["assignments", "assignments", "label"]
    assert [e[0].text for e in racine[:2]] == ["A", "B"] and "ns0:" not in rendu


def test_controle_negatif_flow_deja_groupe_inchange():
    assert cm.reparer_texte_xml(_FLOW % "") == _FLOW % ""


def test_classe_rangee_sous_classes():
    lot = {"files": {"force-app/main/default/test/XTest.cls": "@isTest private class XTest {}"}, "operations": []}
    assert list(PhaseAggregator().aggregate(2, [lot])["files"]) == ["force-app/main/default/classes/XTest.cls"]


def test_refus_d_attribut_donne_les_noms_acceptes():
    """Répétition 205, phase 5 : refusée trois fois pour `filter`, sans que l'agent sache quoi écrire."""
    op = {"type": "create_list_view", "object": "Loan__c", "api_name": "V", "label": "V", "columns": ["Name"], "filter": "x"}
    texte = cm.defauts([op])[0]["issue"]
    assert "filter_scope" in texte and "filters" in texte
    assert not cm.defauts([{**{k: v for k, v in op.items() if k != "filter"}, "filters": [{"field": "A__c"}]}])


def _op(nom):
    return '{"type": "create_list_view", "object": "A__c", "api_name": "%s"}' % nom


@pytest.mark.parametrize("texte", [
    "```json\n" + _op("V") + "\n```\npuis\n```json\n" + _op("W") + "\n```",
    '```json\n{"phase": 5, "operations": [' + _op("V") + ']}\n```\n```json\n{"operations": [' + _op("W") + "]}\n```",
    "```json\n[" + _op("V") + ", " + _op("W") + "]\n```",
    "```json\n" + _op("V") + ",\n" + _op("W") + "\n```",
    "[" + _op("V") + ", " + _op("W") + "]",
])
def test_toutes_les_operations_d_une_reponse_sont_lues(texte):
    """Seul le premier bloc JSON était lu : les autres composants disparaissaient sans un mot (répétition 205)."""
    from agents.roles.salesforce_admin import _parse_build_v2_response
    r = _parse_build_v2_response(texte, 5)
    assert r["success"] and [o["api_name"] for o in r["operations"]] == ["V", "W"]


def test_controle_negatif_bloc_illisible_n_est_pas_avale():
    from agents.roles.salesforce_admin import _parse_build_v2_response
    r = _parse_build_v2_response("```json\n" + _op("V") + "\n```\n```json\nn'importe quoi\n```", 5)
    assert not r["success"] and "illisible" in r["error"]
    assert not _parse_build_v2_response('```json\n{"note": "rien"}\n```', 5)["success"]


@pytest.mark.parametrize("donne, attendu", [
    ("quickActions/Loan__c.Record_Return-meta.xml", "quickActions/Loan__c.Record_Return.quickAction-meta.xml"),
    ("notificationtypes/Alert-meta.xml", "notificationtypes/Alert.notiftype-meta.xml"),
    ("quickActions/Loan__c.R.quickAction-meta.xml", "quickActions/Loan__c.R.quickAction-meta.xml"),
    ("notificationtypes/Alert.autre-meta.xml", "notificationtypes/Alert.autre-meta.xml"),
])
def test_suffixe_manquant_complete_suffixe_faux_laisse_au_refus(donne, attendu):
    assert PhaseAggregator()._normalize_path("force-app/main/default/" + donne) == "force-app/main/default/" + attendu


def test_un_lot_ne_recoit_que_ses_remarques():
    """Répétition 205, phase 5 : chaque lot refait recevait les remarques des autres et créait leurs composants."""
    from app.services.phased_build_executor import PhasedBuildExecutor as P
    lot = {"operations": [{"type": "create_list_view", "object": "Loan__c", "api_name": "V"}], "files": {}}
    issues = [{"file": "Loan__c.V", "issue": "a"}, {"file": "force-app/main/default/quickActions/Q.quickAction-meta.xml", "issue": "b"}]
    texte = "Entête:\n- Loan__c.V: a\n- force-app/main/default/quickActions/Q.quickAction-meta.xml: b\n- remarque générale"
    rendu = P._remarques_du_lot(texte, issues, lot)
    assert "- Loan__c.V: a" in rendu and "quickActions" not in rendu
    assert "Entête:" in rendu and "- remarque générale" in rendu
    assert P._remarques_du_lot(texte, issues[:1], lot) == texte  # contrôle négatif : rien à retirer


def test_l_agent_voit_la_version_a_corriger():
    """Répétition 205, phase 3 : trois essais, trois fois la même erreur ligne 17 ; le code refusé n'était pas montré."""
    from app.services.phased_build_executor import PhasedBuildExecutor as P
    js, css = "force-app/main/default/lwc/choix/choix.js", "force-app/main/default/classes/Autre.cls"
    lot = {"files": {js: "ligne fautive", css: "code sain"},
           "operations": [{"type": "create_list_view", "object": "Loan__c", "api_name": "V", "columns": ["Name"]}]}
    texte = P._version_precedente(lot, [{"file": "markup://c:choix", "issue": "x"}])
    assert "ligne fautive" in texte and js in texte and "code sain" not in texte and "columns" not in texte
    assert '"columns"' in P._version_precedente(lot, [{"file": "Loan__c.V", "issue": "x"}])
    assert P._version_precedente(lot, [{"file": "Inconnu", "issue": "x"}]) == ""


def test_version_trop_longue_n_est_pas_coupee_en_silence():
    from app.services.phased_build_executor import PhasedBuildExecutor as P
    lot = {"files": {"force-app/main/default/classes/A.cls": "x" * 90000}}
    texte = P._version_precedente(lot, [{"file": "A", "issue": "x"}])
    assert len(texte) < 2000 and "too long" in texte


# --- phase 5 : partage d'un objet déjà créé, modèles de fichiers -------------------------------------------------
_PRET = {"type": "create_object", "api_name": "Loan__c", "label": "Prêt", "plural_label": "Prêts", "sharing_model": "ReadWrite"}
_SUIVI = {"type": "create_field", "object": "Loan__c", "api_name": "S__c", "field_type": "Text", "track_history": True}
_CHEMIN = "force-app/main/default/objects/Loan__c/Loan__c.object-meta.xml"


def _objet(corps):
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<CustomObject xmlns="{cm.NS}">{corps}</CustomObject>'


def test_partage_d_un_objet_cree_plus_tot_garde_sa_definition():
    """Salesforce, phase 5 : « Must specify a non-empty label for the CustomObject »."""
    par_fichier = {"operations": [], "files": {_CHEMIN: _objet("<sharingModel>Private</sharingModel><externalSharingModel>Private</externalSharingModel>")}}
    par_plan = {"operations": [{"type": "create_object", "object": "Loan__c", "sharingModel": "Private", "externalSharingModel": "Private"}], "files": {}}
    for ag in (par_fichier, par_plan):
        cm.partage_des_objets(ag, [_PRET, _SUIVI])
        assert ag["files"] == {} and len(ag["operations"]) == 1
        op = ag["operations"][0]
        assert (op["api_name"], op["label"], op["sharing_model"], op["external_sharing_model"]) == ("Loan__c", "Prêt", "Private", "Private")
        assert op["enable_history"] is True and not cm.defauts(ag["operations"])
        assert "<externalSharingModel>Private</externalSharingModel>" in SFAdminService._object_to_xml(MagicMock(), op, True)


def test_controle_negatif_objet_inconnu_ou_fichier_complet_inchange():
    for corps, registre in (("<sharingModel>Private</sharingModel>", []), ("<label>L</label><sharingModel>Private</sharingModel>", [])):
        ag = {"operations": [], "files": {_CHEMIN: _objet(corps)}}
        cm.partage_des_objets(ag, registre)
        assert ag == {"operations": [], "files": {_CHEMIN: _objet(corps)}}


def test_partage_ecrit_comme_dans_l_ecran_de_salesforce():
    chemin = "force-app/main/default/objects/Account/Account.object-meta.xml"
    ag = {"operations": [], "files": {chemin: _objet("<sharingModel>Public Read/Write</sharingModel>")}}
    cm.partage_des_objets(ag, [])
    assert "<sharingModel>ReadWrite</sharingModel>" in ag["files"][chemin]


def test_modeles_de_phase_5_donnes_aux_seules_taches_concernees():
    from app.services import exemples_metadonnees as ex
    from agents.roles.salesforce_admin import _parse_build_v2_response
    rapport = ex.pour_la_tache("config_reports", "Créer les six rapports de suivi")
    assert "ReportFolder" in rapport and "FlexiPage" not in rapport and "{api_version}" not in rapport
    assert "<Dashboard " in ex.pour_la_tache("config_reports", "Créer le Dashboard Suivi_Des_Prets")
    assert "FlexiPage" in ex.pour_la_tache("config_layouts", "Assembler la Record Page")
    assert "<QuickAction " in ex.pour_la_tache("config_layouts", "Créer la Quick Action X")
    assert ex.pour_la_tache("config_profiles", "Create the permission set Loan_Viewer") == ""
    from app.services import chemins_metadonnees
    fichiers = _parse_build_v2_response(rapport, 5)["files"]
    assert len(fichiers) == 2 and not chemins_metadonnees.defauts(fichiers)


def test_erreur_de_conversion_revient_a_son_auteur():
    """Le CLI échoue avant Salesforce et ne nomme le fichier que dans son message : la phase s'arrêtait sans nouvel essai."""
    from app.services.sf_admin_service import _composants_refuses
    message = "Component conversion failed: Missing fullName on SharingCriteriaRule in /tmp/tmp_x/force-app/main/default/sharingRules/Account.sharingRules-meta.xml"
    r = _composants_refuses({"name": "ConversionError", "message": message, "exitCode": 1})
    assert [c["file"] for c in r] == ["force-app/main/default/sharingRules/Account.sharingRules-meta.xml"] and "Missing fullName" in r[0]["issue"]
    assert _composants_refuses({"name": "NoOrgFound", "message": "No org"}) == []


def test_partage_repris_meme_si_le_plan_repete_le_libelle():
    op = {"type": "create_object", "object": "Loan__c", "api_name": "Loan__c", "label": "Autre", "sharingModel": "Private"}
    ag = {"operations": [op], "files": {}}
    cm.partage_des_objets(ag, [_PRET])
    assert (ag["operations"][0]["label"], ag["operations"][0]["sharing_model"]) == ("Prêt", "Private") and not cm.defauts(ag["operations"])


def test_partage_d_un_objet_standard_devient_un_fichier():
    ag = {"operations": [{"type": "create_object", "object": "Account", "api_name": "", "sharingModel": "Public Read/Write",
                          "externalSharingModel": "Private"}], "files": {}}
    cm.partage_des_objets(ag, [])
    xml = ag["files"]["force-app/main/default/objects/Account/Account.object-meta.xml"]
    assert ag["operations"] == [] and "<sharingModel>ReadWrite</sharingModel>" in xml
    assert "<externalSharingModel>Private</externalSharingModel>" in xml and ET.fromstring(xml.encode()) is not None
    autre = {"operations": [{"type": "create_object", "api_name": "Account", "label": "Compte"}], "files": {}}
    cm.partage_des_objets(autre, [])
    assert autre["files"] == {} and len(autre["operations"]) == 1  # contrôle négatif : rien à régler, refusé plus loin


@pytest.mark.parametrize("requete", [
    "x = [SELECT Id FROM A WHERE Id = :i WITH USER_MODE ALL ROWS];",
    "x = [\n    SELECT Id FROM A\n    WHERE Id = :i\n    WITH USER_MODE\n    ALL ROWS\n];",
    "x = [SELECT Id FROM A WHERE Id IN (SELECT B__c FROM C__c) WITH USER_MODE ORDER BY Id LIMIT 1 ALL ROWS];",
])
def test_clause_bien_placee_n_est_jamais_deplacee(requete):
    """BUILD 205, phase 2 : Diego écrivait juste, notre nettoyage mettait la clause après ALL ROWS ; trois refus."""
    from agents.roles.salesforce_developer_apex import sanitize_apex_code
    assert sanitize_apex_code(requete) == requete


def test_clause_apres_all_rows_est_remise_a_sa_place():
    from agents.roles.salesforce_developer_apex import sanitize_apex_code
    assert sanitize_apex_code("[SELECT Id FROM A ALL ROWS WITH USER_MODE]") == "[SELECT Id FROM A WITH USER_MODE ALL ROWS]"


def test_avis_qui_nomme_plusieurs_fichiers():
    assert PhasedBuildExecutor._issues_files([{"file": "A.cls, B.cls"}, {"file": "Loan__c-Loan Layout"}]) == {"A.cls", "B.cls", "Loan__c-Loan Layout"}


# --- BUILD 205, phase 5 réelle (25/12/2026) ---------------------------------------------------------------------
def test_fichier_d_objet_suppose_ne_remplace_pas_la_definition():
    """Raj supposait `<type>Text</type>` : le numéro automatique du prêt, l'historique et les libellés auraient sauté."""
    pret = {**_PRET, "name_field_type": "AutoNumber", "display_format": "PRET-{00000}"}
    suppose = _objet("<compactLayoutAssignment>Vue</compactLayoutAssignment><externalSharingModel>Private</externalSharingModel>"
                     "<label>Autre</label><nameField><label>Nom</label><type>Text</type></nameField><sharingModel>Read</sharingModel>")
    ag = {"operations": [], "files": {_CHEMIN: suppose}}
    cm.partage_des_objets(ag, [pret, _SUIVI])
    op = ag["operations"][0]
    assert (op["label"], op["name_field_type"], op["sharing_model"], op["enable_history"]) == ("Prêt", "AutoNumber", "Read", True)
    fusion = cm.completer(SFAdminService._object_to_xml(MagicMock(), op, True), ag["files"][_CHEMIN])
    assert "<compactLayoutAssignment>Vue</compactLayoutAssignment>" in fusion and "PRET-{00000}" in fusion
    assert "Autre" not in fusion and fusion.count("<nameField>") == 1 and "<enableHistory>true" in fusion


def test_l_ecriture_complete_aussi_un_objet(tmp_path):
    cible = tmp_path / _CHEMIN
    cible.parent.mkdir(parents=True)
    cible.write_text(_objet("<label>Prêt</label>"), encoding="utf-8")
    svc = SFAdminService.__new__(SFAdminService)
    svc.created_components, svc.execution_id = [], "0"
    svc._ecrire_fichiers({_CHEMIN: _objet("<label>Autre</label><description>D</description>")}, str(tmp_path))
    texte = cible.read_text(encoding="utf-8")
    assert "Prêt" in texte and "Autre" not in texte and "<description>D</description>" in texte


def test_onglets_et_application_ne_sont_plus_perdus():
    droits = {"type": "create_permission_set", "api_name": "Loan_Officer", "label": "Chargé",
              "object_permissions": [{"object": "Loan__c", "allow_read": True}, {"object": "Account", "allow_read": True}]}
    ajout = {"type": "create_permission_set", "api_name": "Loan_Officer", "label": "X", "application_visibilities": ["App"],
             "tab_settings": [{"tab": "Loan__c", "visibility": "Visible"}, {"tab": "A", "visibility": "Visible"}, {"tab": "B", "visibility": "Visible"}],
             "object_permissions": [{"object": "Contact", "allow_delete": True}]}
    for lots in ([droits, ajout], [ajout, droits]):
        ops = PhaseAggregator().aggregate(5, [{"operations": [o], "files": {}} for o in lots])["operations"]
        assert len(ops) == 1 and ops[0]["application_visibilities"] == ["App"] and len(ops[0]["tab_settings"]) == 3
        objets = {o["object"] for o in ops[0]["object_permissions"]}
        assert objets == {"Loan__c", "Account"} and ops[0]["label"] == "Chargé"  # un droit d'ébauche n'est pas ajouté


def test_colonnes_systeme_d_une_vue(tmp_path):
    svc = SFAdminService.__new__(SFAdminService)
    svc.created_components = []
    svc._generate_list_view({"object": "Loan__c", "api_name": "V", "columns": ["Name", "OwnerId", "S__c"],
                             "filters": [{"field": "CreatedDate", "operation": "equals", "value": "TODAY"}]}, str(tmp_path))
    texte = next(tmp_path.rglob("*.listView-meta.xml")).read_text(encoding="utf-8")
    assert "<columns>OWNER.ALIAS</columns>" in texte and "OwnerId" not in texte and "<field>CREATED_DATE</field>" in texte


def test_graphique_sans_axe_complete():
    def composant(t, axe=""):
        return f"<dashboardComponent>{axe}<componentType>{t}</componentType></dashboardComponent>"
    xml = f'<Dashboard xmlns="{cm.NS}">{composant("ColumnStacked")}{composant("Metric")}{composant("Bar", "<chartAxisRange>Manual</chartAxisRange>")}</Dashboard>'
    rendu = cm.reparer_texte_xml(xml)
    assert rendu.count("<chartAxisRange>Auto</chartAxisRange><componentType>ColumnStacked") == 1
    assert rendu.count("chartAxisRange>") == 4 and cm.reparer_texte_xml(rendu) == rendu


def test_liste_associee_recoit_son_tri_par_defaut():
    """Salesforce, BUILD 205 : « Invalid component [lst:dynamicRelatedList]: missing required property [sortFieldAlias] »."""
    def page(props, nom="lst:dynamicRelatedList"):
        return (f'<FlexiPage xmlns="{cm.NS}"><itemInstances><componentInstance>{props}<componentName>{nom}</componentName>'
                "</componentInstance></itemInstances></FlexiPage>")
    tri = "<componentInstanceProperties><name>sortFieldAlias</name><value>NAME</value></componentInstanceProperties>"
    rendu = cm.reparer_texte_xml(page(""))
    assert "<name>sortFieldAlias</name><value>__DEFAULT__</value>" in rendu and "<name>sortFieldOrder</name><value>Default</value>" in rendu
    assert ET.fromstring(rendu) is not None and cm.reparer_texte_xml(rendu) == rendu
    assert "__DEFAULT__" not in cm.reparer_texte_xml(page(tri)) and cm.reparer_texte_xml(page("", "force:detailPanel")) == page("", "force:detailPanel")


def test_un_flow_livre_par_le_build_est_actif():
    """BUILD 205 : six flows sur neuf déployés en brouillon (« prêt à activer » dans le WBS), et rien ne les activait."""
    xml = _FLOW % "  <status>Draft</status>\n"
    assert "<status>Active</status>" in cm.reparer_texte_xml(xml)
    autre = f'<Report xmlns="{cm.NS}"><status>Draft</status></Report>'
    assert cm.reparer_texte_xml(autre) == autre
    from agents.roles import salesforce_admin as sa
    assert "<status>Active</status>, always" in sa.BUILD_V2_FLOW_EXAMPLE


def test_avis_sur_le_plan_ne_refait_que_le_lot_nomme():
    """BUILD 205, phase 5 : Elena visait `Loan_Officer` dans `plan.json` ; les treize lots étaient refaits."""
    import asyncio
    officier = {"operations": [{"type": "create_permission_set", "api_name": "Loan_Officer"}], "files": {}}
    lecteur = {"operations": [{"type": "create_permission_set", "api_name": "Loan_Viewer"}], "files": {}}
    vue = {"operations": [{"type": "create_list_view", "object": "Loan__c", "api_name": "V"}], "files": {}}
    ex = PhasedBuildExecutor(project_id=1, execution_id=205, db=MagicMock())
    refaits = []

    async def lot(agent, taches, phase, contexte, retour=""):
        refaits.append(taches[0]["task_id"])
        assert "YOUR PREVIOUS VERSION" in retour and "Loan_Officer" in retour
        return officier
    ex._lot_ou_echec = lot
    avis = [{"severity": "critical", "file": "plan.json", "description": "`application_visibilities` de Loan_Officer contient `X`. Loan_Viewer ne la cite pas."},
            {"severity": "warning", "file": "plan.json", "description": "La vue `V` exclut aujourd'hui."}]
    taches = [[{"task_id": "T9"}], [{"task_id": "T10"}], [{"task_id": "T36"}]]
    asyncio.run(ex._generate_retry_batches("raj", [], 5, "retour", [officier, lecteur, vue], taches, avis))
    assert "T9" in refaits and "T36" not in refaits  # un avertissement ne fait pas refaire un lot
