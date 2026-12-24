"""Essai 205 (24/12/2026) : deux faux manques de couverture, vues de liste et onglets.

La conception de Marcus rangeait les onglets dans `ui_components.lightning_apps[].tabs` et nommait les
vues de liste dans la traçabilité (« All_Pieces, Plinths (List Views) »). Aucun des deux n'était lu :
deux « Critical gaps » affichés à tort, et un passage de vérification payé pour rien (79 crédits).
"""
import copy

import pytest

from app.services import couverture_typee as ct

CONCEPTION = {
    "data_model": {"custom_objects": [{"api_name": "Loan__c", "label": "Prêt", "fields": []}]},
    "ui_components": {"lightning_apps": [{"name": "Loan_Management", "tabs": ["Loan__c", "Account", "Report"]}]},
    "uc_traceability": {"UC-1": ["Loan_Management (Lightning App)", "All_Loans, My_Loans (List Views)"]},
}


def _statut(conception, type_, nom=None):
    r = ct.calculer(conception, [{"id": "UC-1", "parent_br": "BR-001", "sf_needs": [{"type": type_, "name": nom}]}])
    return [b["statut"] for b in r["besoins"] if b["type"] == type_][0]


def test_onglet_d_une_application_couvre_custom_tab():
    assert _statut(CONCEPTION, "CustomTab") == "couvert"
    assert _statut(CONCEPTION, "CustomTab", "Loan__c") == "couvert"


@pytest.mark.parametrize("tabs", [["Account", "Report"], [], None])
def test_controle_negatif_onglets_standard_seuls(tabs):
    c = copy.deepcopy(CONCEPTION)
    c["ui_components"]["lightning_apps"][0]["tabs"] = tabs
    assert _statut(c, "CustomTab") == "manquant"


@pytest.mark.parametrize("texte", ["All_Loans, My_Loans (List Views)", "Vue de liste Overdue_Loans"])
def test_vue_de_liste_nommee_dans_la_tracabilite(texte):
    c = copy.deepcopy(CONCEPTION)
    c["uc_traceability"]["UC-1"] = [texte]
    assert _statut(c, "ListView") == "couvert"


@pytest.mark.parametrize("texte", ["Loan_Management (Lightning App)", "Aucune vue de liste n'est créée"])
def test_controle_negatif_vue_absente_ou_niee(texte):
    c = copy.deepcopy(CONCEPTION)
    c["uc_traceability"]["UC-1"] = [texte]
    assert _statut(c, "ListView") == "manquant"


def test_controle_negatif_une_vue_nommee_reste_verifiee_par_son_nom():
    assert _statut(CONCEPTION, "ListView", "Vue_Inconnue") == "manquant"


def test_compte_des_besoins_pour_la_porte():
    r = {"besoins": [{}] * 19, "critical_gaps": [{}, {}]}
    assert ct.compte_besoins(r) == {"besoins_couverts": 17, "besoins_total": 19}
    assert ct.compte_besoins({**r, "critical_gaps": []})["besoins_couverts"] == 19


@pytest.mark.parametrize("rapport", [None, {}, {"besoins": []}, {"critical_gaps": [{}]}])
def test_compte_absent_quand_le_rapport_n_a_pas_de_besoins(rapport):
    assert ct.compte_besoins(rapport) == {}


def test_les_quatre_pauses_servent_le_compte():
    import inspect
    from app.services import pm_orchestrator_service_v2 as pm
    src = inspect.getsource(pm)
    assert src.count('"approval_type": "architecture_coverage"') == src.count("**compte_besoins(") == 4
