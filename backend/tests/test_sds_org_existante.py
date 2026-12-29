"""29/12/2026 — exécution 206 : une org qui porte déjà une application. Quatre défauts : le type de projet n'arrivait pas aux agents,
l'inventaire ne lisait presque rien, la conception ne recevait pas l'état des lieux, la section 5 du SDS sortait vide."""
import asyncio
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.services import fiche_projet as fp, inventaire_org as io

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "tools"))


def _e(nom):
    return {"QualifiedApiName": nom}


REPONSES = {
    "FROM EntityDefinition": [{"QualifiedApiName": "Loan__c", "Label": "Prêt", "InternalSharingModel": "ReadWrite", "NamespacePrefix": None},
                              {"QualifiedApiName": "ShiftWorkTopic", "Label": "x", "InternalSharingModel": "Private", "NamespacePrefix": None},
                              {"QualifiedApiName": "pkg__Autre__c", "Label": "x", "InternalSharingModel": "Private", "NamespacePrefix": "pkg"}],
    "FROM FieldDefinition": [{"QualifiedApiName": "Status__c", "DataType": "Picklist", "Label": "Statut", "EntityDefinition": _e("Loan__c")},
                             {"QualifiedApiName": "Sic", "DataType": "Text(20)", "Label": "SIC", "EntityDefinition": _e("Account")}],
    "FROM FlowDefinitionView": [{"ApiName": "Loan_Daily", "Label": "Quotidien", "ProcessType": "AutoLaunchedFlow", "TriggerType": "Scheduled",
                                 "TriggerObjectOrEvent": _e("Loan__c"), "IsActive": True}],
    "FROM ValidationRule": [{"ValidationName": "Type_Ok", "EntityDefinition": _e("Loan__c"), "Active": True, "ErrorMessage": "Musée ou Galerie"}],
    "FROM PermissionSet": [{"Name": "Loan_Officer", "Label": "x"}, {"Name": "Experience_Profile_Manager", "Label": "x"}],
    "FROM FlexiPage": [{"DeveloperName": "LightningSales_UtilityBar", "Type": "UtilityBar", "EntityDefinition": None}],
    "FROM Organization": [{"DefaultAccountAccess": "Edit", "TimeZoneSidKey": "Europe/Paris"}]}


def _lire(reponses=REPONSES, panne=None):
    vues = []

    async def executer(soql, outillage):
        vues.append((soql, outillage))
        if panne and panne in soql:
            return None, "code 1 : refus"
        return next((v for k, v in reponses.items() if k + " " in soql + " "), []), None
    return asyncio.run(io.lire(executer)), vues


def test_inventaire_ce_que_le_client_a_construit():
    inv, vues = _lire()
    assert [o["api_name"] for o in inv["objets"]] == ["Loan__c"] and inv["objets"][0]["champs"][0]["type"] == "Picklist"
    assert inv["champs_ajoutes_aux_objets_standard"] == {}  # « Sic » est standard
    assert inv["automatisations"][0] == {"api_name": "Loan_Daily", "label": "Quotidien", "declenchement": "Scheduled", "objet": "Loan__c", "active": True}
    assert inv["ensembles_autorisations"] == ["Loan_Officer"] and inv["pages"] == [] and not inv["non_lu"]
    assert all(s.lstrip().upper().startswith("SELECT") for s, _ in vues)  # lecture seule
    assert dict((s, o) for s, o in vues)[io.REQUETES["regles_validation"][0]] is True


def test_une_lecture_en_echec_n_est_pas_une_absence():
    inv, _ = _lire(panne="FROM FlowDefinitionView")
    assert inv["automatisations"] == [] and "automatisations" in inv["non_lu"]
    assert "NOT READ: automatisations" in io.texte(inv)


def test_org_neuve_ou_construite():
    neuve, _ = _lire({k: v for k, v in REPONSES.items() if k in ("FROM PermissionSet", "FROM Organization")})
    assert not io.deja_construite(neuve) and not io.deja_construite(None) and io.deja_construite(_lire()[0])
    assert io.section_conception({"inventaire": neuve}) == "" == io.section_conception({}) == io.section_conception(None)


def test_les_champs_d_exemple_d_une_developer_edition_ne_font_pas_une_org_en_service():
    def org(*noms):
        return _lire({"FROM FieldDefinition": [{"QualifiedApiName": n, "DataType": "Picklist", "Label": n, "EntityDefinition": _e("Account")} for n in noms]})[0]
    livree = org("SLA__c", "Active__c")
    assert not io.deja_construite(livree) and "SLA__c" in io.texte(livree)  # dits, mais ne décident pas
    assert io.deja_construite(org("SLA__c", "Region__c"))


def test_les_rapports_livres_par_salesforce_sont_ecartes():
    inv = _lire({"FROM Report": [{"DeveloperName": "flow_orchestration_log_ootb_report_two_four_eight"}, {"DeveloperName": "Prets_En_Retard"}]})[0]
    assert inv["rapports"] == ["Prets_En_Retard"]


def test_valeurs_des_listes_partagees():
    inv, _ = _lire()
    champs = {"Account": [{"name": "Type", "valeurs": ["Musée", "Galerie"]}, {"name": "Rating", "valeurs": ["Hot"]}]}
    io.ajouter_valeurs(inv, champs)
    assert inv["valeurs_de_listes"] == {"Account.Type": ["Musée", "Galerie"]} and "valeurs" not in champs["Account"][0]
    assert "Picklist Account.Type: Musée, Galerie" in io.texte(inv)


def test_un_inventaire_enorme_est_borne_et_le_dit():
    inv, _ = _lire()
    inv["classes_apex"] = [f"Classe_{i}" for i in range(9000)]
    assert len(io.texte(inv)) < io.MAX_TEXTE + 1500 and io.texte(inv) != "\n".join(io.texte(inv).split("\n")[:-1])


# ── Conception ──────────────────────────────────────────────────────────────────────────────────────
def test_la_conception_recoit_l_existant_et_ses_regles():
    from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
    agent = SolutionArchitectAgent.__new__(SolutionArchitectAgent)
    for focus in ("core", "technical"):
        p = agent._build_prompt("design", {"use_cases": [{"id": "UC-1"}], "as_is": {"inventaire": _lire()[0]}, "design_focus": focus, "client_brief": "B"}, "")[0]
        assert "Loan_Daily" in p and "PRESERVE everything above" in p and "Musée ou Galerie" in p
    vide = agent._build_prompt("design", {"use_cases": [{"id": "UC-1"}], "as_is": {"organization": {}}, "client_brief": "B"}, "")[0]
    assert "EXISTING ORG" not in vide  # org neuve : prompt inchangé


def test_l_inventaire_passe_avant_la_coupe_du_prompt():
    from agents.roles.salesforce_solution_architect import preparer_metadonnees_as_is
    t = preparer_metadonnees_as_is(json.dumps({"object_fields": {"Case": ["x" * 70000]}, "inventaire": _lire()[0], "org_info": {}}))
    assert "Loan_Daily" in t


# ── Type de projet ──────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("choix, attendu", [("Existing Org Enhancement", "existing"), ("Migration", "existing"), ("New Implementation", "greenfield"), (None, "greenfield")])
def test_le_choix_du_cadrage_arrive_au_projet(choix, attendu):
    assert fp.type_de_projet(choix) == attendu


def test_la_route_de_creation_enregistre_le_type():
    assert "project_type=type_de_projet(" in (RACINE / "backend/app/api/routes/orchestrator/project_routes.py").read_text(encoding="utf-8")


def test_la_fiche_ne_nie_plus_une_org_connectee():
    neuf, connecte = ({"project_type": "greenfield", "sf_connected": c} for c in (False, True))
    assert "NO existing Salesforce org" in fp.bloc_prompt(neuf)
    assert "NO existing" not in fp.bloc_prompt(connecte) and "must be preserved" in fp.bloc_prompt(connecte)


def _service():
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    s = PMOrchestratorServiceV2.__new__(PMOrchestratorServiceV2)
    s.db = MagicMock()
    return s


def test_un_projet_declare_neuf_suit_l_org_construite():
    s, p = _service(), SimpleNamespace(id=1, project_type="greenfield")
    s._suivre_l_org(p, None)
    assert p.project_type == "greenfield" and not s.db.commit.called
    s._suivre_l_org(p, _lire()[0])
    assert p.project_type == "existing" and s.db.commit.called


def test_les_faits_ne_passent_pas_par_le_modele():
    inv = _lire()[0]
    f = _service()._faits_de_l_org({"org_info": {"edition": "Developer Edition"}, "api_version": "68.0", "inventaire": inv})
    assert f["inventaire"] is inv and f["organization"] == {"edition": "Developer Edition", "api_version": "68.0", "time_zone": "Europe/Paris"}
    assert _service()._faits_de_l_org({}) == {}


# ── Document ────────────────────────────────────────────────────────────────────────────────────────
def _section5(**as_is):
    from jinja2 import ChainableUndefined, Environment, FileSystemLoader
    import build_sds as b
    env = Environment(loader=FileSystemLoader(str(b.TEMPLATES_DIR)), undefined=ChainableUndefined, autoescape=False)
    for f in ("humanize", "dot_join", "etext", "ftrim", "mermaid_safe", "mermaid_id", "mermaid_label"):
        env.filters[f] = getattr(b, f)
    b.installer_i18n(env, "fr")
    return env.get_template("partials/as_is_analysis.html.j2").render(as_is={"organization": {}, "standard_objects": [], "cible": {}, **as_is})


def test_la_section_5_montre_l_existant():
    inv = _lire(panne="FROM Report")[0]
    h = _section5(greenfield=False, existant=True, inventaire=inv, organization={"edition": "Developer Edition"}, recommendations=["Garder le partage"])
    for attendu in ("Ce que l'org contient déjà", "Loan__c", "Loan_Daily", "Type_Ok", "Loan_Officer", "Developer Edition", "Non lu", "rapports", "Garder le partage"):
        assert attendu in h, attendu
    assert "greenfield" not in h and h.count("</section>") == 1 and h.count("sub-5-2") == 1


def test_la_section_5_d_une_org_neuve_ne_change_pas():
    h = _section5(greenfield=True, existant=False, inventaire={}, standard_objects=[{"name": "Account"}])
    assert "Account" in h and "contient déjà" not in h and h.count("sub-5-2") == 1
    h = _section5(greenfield=False, existant=False, inventaire={}, standard_objects=[{"name": "Lead"}])
    assert re.search(r"sub-5-2.*<table", h, re.S) and "contient déjà" not in h
