"""Essai 205 (24/12/2026) : chaque écart a sa tâche dans le WBS. Données réelles de la 205 (brief fictif).

Le WBS livré n'avait aucune tâche pour créer les 10 règles de validation, le type de notification et le
groupe, ni le contrôleur Apex ; le contrôle de complétude répondait « rien ne manque ».
"""
import copy
import inspect
import json
from pathlib import Path

import pytest

from app.services import wbs_decoupe as wd
from app.services import wbs_ecarts as we
from app.services import wbs_par_destinataire as wp

F = Path(__file__).parent / "fixtures" / "exec205"


@pytest.fixture
def d205():
    return {n: json.loads((F / f"{n}.json").read_text()) for n in ("conception", "ecarts", "wbs_dev")}


def _dev(ecarts):
    return [e for e in ecarts if e["assigned_agent"] in ("Raj", "Diego", "Zara")]


def test_205_l_ancien_controle_ne_voit_rien_le_nouveau_nomme_les_oublis(d205):
    assert wd.elements_manquants(d205["wbs_dev"], wd.inventaire(d205["conception"])) == {}
    we.rattacher(d205["wbs_dev"], d205["ecarts"])
    ids = {e["id"] for e in we.sans_tache(d205["wbs_dev"], _dev(d205["ecarts"]))}
    assert {f"GAP-001-{n}" for n in ("07", "08", "09", "14", "24", "27")} <= ids
    texte = we.libelle(we.sans_tache(d205["wbs_dev"], _dev(d205["ecarts"])))
    for n in ("AvailablePiecesController", "Loan_Initial_Status", "Loan_Return_Reminder", "findUnavailablePieceIds"):
        assert n in texte


def test_205_les_ecarts_apex_vont_au_lot_apex_et_les_rapports_a_l_interface(d205):
    lots = {l["groupe"]: [g["id"][-2:] for g in l["gaps"]] for l in wd.decouper(d205["conception"], d205["ecarts"])}
    assert lots["apex"] == ["24", "25", "26", "27"]
    assert {"35", "36"} <= set(lots["interface"])
    assert {"07", "08", "09", "14"} <= set(lots["automatisation"])
    assert sorted(x for v in lots.values() for x in v) == sorted(g["id"][-2:] for g in d205["ecarts"])


def test_un_groupe_sans_section_garde_ses_ecarts():
    c = {"data_model": {"custom_objects": [{"api_name": "A__c"}]}}
    e = [{"id": "G1", "category": "AUTOMATION", "assigned_agent": "Diego", "target_state": "Classe AController"}]
    assert [l["groupe"] for l in wd.decouper(c, e) if l["gaps"]] == ["apex"]


def test_les_decisions_partent_avec_chaque_lot(d205):
    b = we.bloc_decisions(d205["conception"])
    assert "Les statuts En préparation, Confirmé, En cours et En retard bloquent la pièce" in b   # AD-07
    assert "WITH SHARING" in b and "findUnavailablePieceIds" in b
    assert we.bloc_decisions({}) == ""


def _t(id_, agent="Raj", **k):
    return {"id": id_, "name": id_, "assigned_agent": agent, **k}


ECART = {"id": "G1", "assigned_agent": "Raj", "target_state": "Validation Rules VR_Un et VR_Deux"}


def _wbs(*ts):
    return {"phases": [{"tasks": list(ts)}]}


def test_rattachement_par_annonce_et_controles_negatifs():
    assert we.rattacher(_wbs(_t("T1", deliverables=["VR_Un"]), _t("T2", deliverables=["VR_Deux"])), [ECART]) == {"G1": ["T1", "T2"]}
    for w in (_wbs(_t("T1", deliverables=["VR_Un"])),                              # il en manque une
              _wbs(_t("T1", prerequisites=["VR_Un", "VR_Deux"])),                  # simple prérequis
              _wbs(_t("T1", implementation_spec="VR_Un VR_Deux")),                 # simple mention
              _wbs(_t("T1", "Elena", deliverables=["VR_Un", "VR_Deux"]))):         # testée, pas construite
        assert we.rattacher(w, [ECART]) == {}
        assert we.sans_tache(w, [ECART]) == [ECART]


def test_un_test_qui_cite_l_ecart_ne_le_construit_pas():
    assert we.sans_tache(_wbs(_t("T1", "Elena", gap_refs=["G1"])), [ECART]) == [ECART]
    assert we.sans_tache(_wbs(_t("T1", "Raj", gap_refs=["G1"])), [ECART]) == []
    transverse = {"id": "G2", "assigned_agent": "Jordan"}   # hors développement : cité suffit
    assert we.sans_tache(_wbs(_t("T1", "Raj", gap_refs=["G2"])), [transverse]) == []


def test_liens_du_complement_verifies():
    lien = {"gap_links": [{"gap": "G1", "tasks": ["T1"]}]}
    bon = _wbs(_t("T1", implementation_spec="VR_Un VR_Deux"))
    assert we.appliquer_liens(bon, [ECART], lien) == {"G1": ["T1"]} and we.sans_tache(bon, [ECART]) == []
    for w, l in ((_wbs(_t("T1", implementation_spec="VR_Un")), lien),
                 (_wbs(_t("T1", "Elena", implementation_spec="VR_Un VR_Deux")), lien),
                 (bon and _wbs(_t("T9", implementation_spec="VR_Un VR_Deux")), lien),
                 (_wbs(_t("T1", implementation_spec="VR_Un VR_Deux")), {"gap_links": "T1"}),
                 (_wbs(_t("T1", implementation_spec="VR_Un VR_Deux")), None)):
        assert we.appliquer_liens(w, [ECART], l) == {}


def test_identifiants_locaux_renumerotes_dans_les_textes():
    partie = {"phases": [{"id": "PHASE-L4-01", "name": "Flows", "tasks": [
        {"id": "L4-001", "name": "A", "assigned_agent": "Raj", "gap_refs": ["GAP-001-08"]},
        {"id": "L4-002", "name": "B", "assigned_agent": "Elena", "dependencies": ["L4-001"],
         "validation_criteria": ["après L4-001 et UC-011-01, pas XL4-001"]}]}],
        "milestones": [{"id": "M", "criteria": "Fin de PHASE-L4-01, L4-002 réussi"}],
        "risks_and_mitigations": ["voir L4-001"]}
    w = wd.assembler([partie])
    t = w["phases"][0]["tasks"][1]
    assert t["validation_criteria"] == ["après TASK-001 et UC-011-01, pas XL4-001"] and t["dependencies"] == ["TASK-001"]
    assert w["milestones"][0]["criteria"] == "Fin de PHASE-01, TASK-002 réussi"
    assert w["risks_and_mitigations"] == ["voir TASK-001"]
    assert w["phases"][0]["tasks"][0]["gap_refs"] == ["GAP-001-08"]
    assert partie["phases"][0]["id"] == "PHASE-L4-01", "l'entrée n'est pas modifiée"


# ── Boucle de Marcus ───────────────────────────────────────────────────────

from tests.test_f1_1a_wbs_decoupe import architecte  # noqa: E402,F401
from tests.test_wbs_passes import FauxLLMPasses  # noqa: E402


class Faux205(FauxLLMPasses):
    """Oublie l'écart 27 dans les lots ; `aussi_au_complement` : l'oublie encore ensuite."""
    def __init__(self, aussi_au_complement=False):
        super().__init__()
        self.aussi = aussi_au_complement

    def __call__(self, prompt, *a, **k):
        r = super().__call__(prompt, *a, **k)
        if wp.MARQUEUR_PASSE in prompt or (wd.MARQUEUR_COMPLEMENT in prompt and not self.aussi):
            return r
        return (r[0].replace('"GAP-001-27"', '"GAP-000-00"'), *r[1:])


def _run(architecte, d205, faux, monkeypatch):  # noqa: F811
    monkeypatch.setattr(architecte, "_call_llm", faux)
    return architecte.run({"mode": "wbs", "execution_id": 205, "project_id": 1, "input_content": json.dumps(
        {"gaps": {"gaps": d205["ecarts"]}, "architecture": d205["conception"], "constraints": ""})})


def test_marcus_205_l_ecart_oublie_part_au_complement(architecte, d205, monkeypatch):  # noqa: F811
    faux = Faux205()
    r = _run(architecte, d205, faux, monkeypatch)
    assert r["success"], r.get("error")
    c = [p for p in faux.prompts if wd.MARQUEUR_COMPLEMENT in p]
    assert len(c) == 1 and "- GAP-001-27" in c[0].split(we.MARQUEUR_ECARTS)[1]
    assert we.sans_tache(r["content"], d205["ecarts"]) == []


def test_marcus_205_arret_nomme_si_l_ecart_reste_sans_tache(architecte, d205, monkeypatch):  # noqa: F811
    r = _run(architecte, d205, Faux205(aussi_au_complement=True), monkeypatch)
    assert not r["success"] and "GAP-001-27" in r["error"] and "AvailablePiecesController" in r["error"]


def test_la_conception_est_toujours_presentee():
    """Décision de Sam du 24/12 : plus d'approbation automatique, quel que soit le score."""
    from app.services import pm_orchestrator_service_v2 as pm
    src = inspect.getsource(pm)
    assert not hasattr(pm, "COVERAGE_AUTO_APPROVE") and "auto-approved" not in src
    assert src.count("porte_franchie = ") == 1, "seule l'approbation d'une personne franchit la porte"
