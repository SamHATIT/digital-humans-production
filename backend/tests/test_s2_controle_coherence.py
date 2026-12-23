"""S2 — controles par script de ce que le juge ne decouvrait qu'a la fin (execution 204, livrable 1339)."""
import copy
import json
from pathlib import Path

import pytest

from app.services import controle_coherence as cc

FX = json.loads((Path(__file__).parent / "fixtures" / "coherence_204.json").read_text())


@pytest.fixture
def d():
    return copy.deepcopy(FX)


def codes(l):
    return [(x["code"], x["element"]) for x in l]


def champ(d, nom):
    return next(f for o in d["conception"]["data_model"]["standard_objects"] for f in o.get("custom_fields", []) if f["api_name"] == nom)


def test_204_exactement_les_trois_defauts_reels(d):
    r = cc.controler(d["conception"], d["migration"], d["wbs"])
    assert codes(r) == [("decimales", "Order.Taux_TVA__c"), ("regle_en_double", "Order.Transition_Statut"),
                        ("champ_absent", "Legacy_Id__c")]
    legacy = r[-1]
    for o in ("Contact", "Allocation__c", "Order", "Creneau__c", "Reservation__c"):
        assert o in legacy["description"]
    assert "Cuvee__c" not in legacy["description"]


def test_decimales_format_suffisant_aucun_signalement(d):
    champ(d, "Taux_TVA__c")["type"] = "Percent(5,2)"
    assert "decimales" not in [c for c, _ in codes(cc.controler(d["conception"]))]


def test_decimales_deja_corrigees_dans_le_wbs_defaut_mineur_et_dit(d):
    r = [x for x in cc.controler(d["conception"], None, d["wbs"]) if x["code"] == "decimales"][0]
    assert r["gravite"] == "mineure" and "TASK-007" in r["description"]
    sans = [x for x in cc.controler(d["conception"]) if x["code"] == "decimales"][0]
    assert sans["gravite"] == "majeure"


@pytest.mark.parametrize("texte,vu", [("Valeur par défaut 20 %", True), ("Default value: 20", True), ("Défaut : 5,5 %", False),
                                      ("De 0 à 100, sans valeur par défaut", False), ("Taux de 20 % observé", False)])
def test_decimales_lit_la_valeur_par_defaut_pas_un_autre_nombre(texte, vu):
    c = {"data_model": {"custom_objects": [{"api_name": "A__c", "fields": [{"api_name": "T__c", "type": "Percent(3,2)", "description": texte}]}]}}
    assert bool(cc.controler(c)) is vu


def test_decimales_attribut_default_value():
    c = {"data_model": {"custom_objects": [{"api_name": "A__c", "fields": [{"api_name": "T__c", "type": "Number(3, 2)", "default_value": "10"}]}]}}
    assert codes(cc.controler(c)) == [("decimales", "A__c.T__c")]


def test_regle_identique_a_deux_endroits_n_est_pas_un_defaut(d):
    maj = d["conception"]["security_model"]["custom_permissions"][0]["validation_rule_update"]
    regle = next(r for r in d["conception"]["automation_design"]["validation_rules"] if r["name"] == "Transition_Statut")
    maj["formula"] = " " + regle["formula"].replace(",", " , ")
    assert "regle_en_double" not in [c for c, _ in codes(cc.controler(d["conception"]))]


def test_meme_nom_sur_deux_objets_n_est_pas_un_defaut():
    c = {"automation_design": {"validation_rules": [{"object": "A__c", "name": "R", "formula": "X"}, {"object": "B__c", "name": "R", "formula": "Y"}]}}
    assert cc.controler(c) == []


def test_champ_ajoute_au_modele_n_est_plus_signale(d):
    for groupe in d["conception"]["data_model"].values():
        for o in groupe:
            o.setdefault("custom_fields" if "custom_fields" in o else "fields", []).append({"api_name": "Legacy_Id__c", "type": "Text(50)"})
    assert "champ_absent" not in [c for c, _ in codes(cc.controler(d["conception"], d["migration"]))]


def test_champ_standard_de_la_migration_jamais_signale(d):
    assert all("Name" not in x["element"] and "OwnerId" not in x["element"] for x in cc.controler(d["conception"], d["migration"]))


def test_champ_cree_par_le_wbs_seul_defaut_mineur(d):
    d["wbs"]["phases"][0]["tasks"].append({"id": "TASK-900", "task_type": "dev_data_model", "name": "Créer Legacy_Id__c"})
    r = [x for x in cc.controler(d["conception"], d["migration"], d["wbs"]) if x["code"] == "champ_absent"][0]
    assert r["gravite"] == "mineure" and "TASK-900" in r["description"]


@pytest.mark.parametrize("c", [None, {}, [], "texte", {"data_model": None}, {"data_model": {"custom_objects": ["Compte"]}}])
def test_entrees_vides_ou_anciennes(c):
    assert cc.controler(c, None, None) == [] and cc.controler(c, {"field_mapping": ["x", {"target_object": None}]}, {"phases": None}) == []


def test_consigne_pour_marcus(d):
    assert cc.consigne([]) == ""
    t = cc.consigne(cc.controler(d["conception"]))
    assert "Order.Taux_TVA__c" in t and "Order.Transition_Statut" in t


def _reprise(objet, champ, champs=()):
    c = {"data_model": {"standard_objects": [{"api_name": "Account", "custom_fields": [{"api_name": n, "type": "Text(10)"} for n in champs]}]}}
    return cc.controler(c, {"field_mapping": [{"target_object": objet, "mappings": [{"target_field": champ}]}]})


def test_objet_annote_lu_par_son_nom_d_api():
    """Execution 200 : « Account (Person Account – RecordType X) » faisait 29 faux signalements."""
    assert _reprise("Account (Person Account – RecordType Client)", "Type_Client__c", ["Type_Client__c"]) == []
    assert "sur Account," in _reprise("Account (B2B)", "Absent__c")[0]["description"]


def test_champ_de_paquet_gere_hors_controle():
    """Execution 203 : `SBQQ__Quantity__c` vient avec le paquet, la conception n'a pas a le creer."""
    assert _reprise("Account", "SBQQ__Quantity__c") == []
