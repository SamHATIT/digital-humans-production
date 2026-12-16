"""§6 mission plateforme Fontanel (16/12/2026) — Elena : un lot coupé se redécoupe au lieu d'arrêter.

Défaut (exécution 200, `dh_ui_db` en lecture) : `llm_interactions` `spec_lot_5` = 64 000 jetons de
sortie (la limite d'alors) ; `SortieTronqueeError` « Elena : la partie lot_5 a atteint la limite de
sortie » a arrêté l'exécution (`credit_transactions` 853 à 861). La limite est passée à 128 000
(`fb6c918`), mais un lot plus gros peut encore être coupé (lot 6 de la reprise : 67 853).

Attendu : un lot coupé est redécoupé en deux moitiés, rappelées, récursivement ; un lot d'UN seul
UC encore coupé → `SortieTronqueeError` nommée, comme aujourd'hui (le registre de l'orchestrateur
la reçoit : arrêt et alerte F1.1). Une réponse coupée n'est jamais utilisée.

Faux routeur : coupe (troncature signalée, JSON partiel) toute demande de plus de N UC.
"""
from __future__ import annotations

import json
import re
import threading

import pytest

from app.services import elena_decoupe as ed
from app.services import troncature
from tests.f1_donnees import contenu_livrable, donnees_exec196

POISON = "REPONSE-COUPEE"


@pytest.fixture(scope="module")
def contexte():
    d = donnees_exec196()
    ucs = [i["content_parsed"] for i in d["deliverable_items"]
           if i.get("agent_id") == "ba" and i.get("item_type") == "use_case" and i.get("parse_success")]
    return {"project": {"name": d["projects"][0]["name"]}, "architecture": contenu_livrable(d, 1222),
            "use_cases": ucs, "gaps": contenu_livrable(d, 1224)["gaps"], "wbs": contenu_livrable(d, 1225),
            "focus": "quality_assurance"}


def _ids(prompt):
    if ed.MARQUEUR_UCS not in prompt:
        return []
    return re.findall(r"`([^`]+)`", prompt.split(ed.MARQUEUR_UCS, 1)[1].split(ed.MARQUEUR_FIN, 1)[0])


class FauxRouteur:
    """Coupe toute demande de plus de `max_ucs` UC, ou qui contient un UC de `trop_longs`."""

    def __init__(self, max_ucs=99, trop_longs=()):
        self.max_ucs, self.trop_longs = max_ucs, set(trop_longs)
        self.demandes: list = []
        self._verrou = threading.Lock()

    def __call__(self, prompt, max_tokens=0, temperature=0, execution_id=0):
        ids = _ids(prompt)
        with self._verrou:
            self.demandes.append(ids)
        if not ids:  # socle
            corps = {"test_strategy": {"approach": "risques"}, "test_data_strategy": {"seed_data": [1]},
                     "automation_plan": {"apex_tests": [1]}, "risk_assessment": [{"risk": "r"}]}
            return "```json\n" + json.dumps(corps) + "\n```", 100, 50, "faux", "faux"
        if len(ids) > self.max_ucs or self.trop_longs & set(ids):
            troncature.signaler({"agent_type": "qa", "max_tokens": max_tokens, "stop_reason": "max_tokens"})
            # Réponse coupée mais lisible : elle ne doit JAMAIS être utilisée.
            corps = {"traceability_matrix": [{"uc_id": ids[0], "test_case_ids": ["TC-001"]}],
                     "test_cases": [{"id": "TC-001", "uc_ref": ids[0], "title": POISON}],
                     ed.SECTION_HORS_CONCEPTION: []}
            return json.dumps(corps), 100, max_tokens, "faux", "faux"
        # Identifiants locaux à l'appel (TC-001…) : l'assemblage doit les rendre uniques sans
        # casser la matrice.
        cas, matrice = [], []
        for k, u in enumerate(ids):
            a, b = f"TC-{2 * k + 1:03d}", f"TC-{2 * k + 2:03d}"
            cas += [{"id": a, "uc_ref": u, "title": "positif"}, {"id": b, "uc_ref": u, "title": "négatif"}]
            matrice.append({"uc_id": u, "test_case_ids": [a, b]})
        corps = {"traceability_matrix": matrice, "test_cases": cas, ed.SECTION_HORS_CONCEPTION: []}
        return "```json\n" + json.dumps(corps) + "\n```", 100, 50, "faux", "faux"


@pytest.fixture
def elena(monkeypatch):
    from agents.roles.salesforce_qa_tester import QATesterAgent
    agent = QATesterAgent()
    monkeypatch.setattr(agent, "_log_interaction", lambda **k: None)
    monkeypatch.setattr(agent, "_get_rag_context", lambda *a, **k: "")
    return agent


def _lancer(elena, contexte, faux, monkeypatch):
    monkeypatch.setattr(elena, "_call_llm", faux)
    with troncature.registre() as reg:  # le registre de l'orchestrateur (_run_agent)
        res = elena.run({"mode": "spec", "input_content": json.dumps(contexte, ensure_ascii=False),
                         "execution_id": 200, "project_id": 140})
    return res, reg


def _doc(res):
    md = res["content"]["raw_markdown"]
    return json.loads(md.split("```json", 1)[1].rsplit("```", 1)[0])


def _verifier_assemblage(doc, ucs):
    ids_cas = [t["id"] for t in doc["test_cases"]]
    assert len(ids_cas) == len(set(ids_cas)), "identifiants de cas en double"
    par_id = {t["id"]: t for t in doc["test_cases"]}
    for ligne in doc["traceability_matrix"]:
        for tc in ligne["test_case_ids"]:
            assert tc in par_id, tc
            assert par_id[tc]["uc_ref"] == ligne["uc_id"], (ligne, tc)
    assert {t["uc_ref"] for t in doc["test_cases"]} == {u["id"] for u in ucs}
    assert all(t["title"] != POISON for t in doc["test_cases"])
    assert len(doc["test_cases"]) == 2 * len(ucs)


def test_lot_coupe_redecoupe_en_deux_moities(elena, contexte, monkeypatch):
    faux = FauxRouteur(max_ucs=3)
    res, reg = _lancer(elena, contexte, faux, monkeypatch)
    assert res["success"], res.get("error")
    _verifier_assemblage(_doc(res), contexte["use_cases"])
    assert reg == [], "une coupure rattrapée ne doit pas arrêter l'exécution (registre de l'orchestrateur)"
    lots = ed.decouper_ucs(contexte["use_cases"])
    pleins = [lot for lot in lots if len(lot) > 3]
    assert len(res["metadata"]["redecoupages"]) == len(pleins)
    assert res["metadata"]["controle_completude"]["complement"] is False


def test_redecoupe_recursive_jusqu_a_un_uc(elena, contexte, monkeypatch):
    faux = FauxRouteur(max_ucs=1)
    res, reg = _lancer(elena, contexte, faux, monkeypatch)
    assert res["success"], res.get("error")
    _verifier_assemblage(_doc(res), contexte["use_cases"])
    assert reg == []
    # Toute demande acceptée porte un seul UC ; chaque UC a été demandé seul exactement une fois.
    seuls = [d[0] for d in faux.demandes if len(d) == 1]
    assert sorted(seuls) == sorted(u["id"] for u in contexte["use_cases"])


def test_controle_negatif_un_uc_seul_trop_long_arrete(elena, contexte, monkeypatch):
    long = contexte["use_cases"][7]["id"]
    faux = FauxRouteur(trop_longs={long})
    res, reg = _lancer(elena, contexte, faux, monkeypatch)
    assert not res["success"]
    assert "SortieTronqueeError" in res["error"] and long in res["error"]
    assert len(reg) >= 1, "l'orchestrateur doit recevoir la coupure (arrêt et alerte F1.1)"
    # Le lot de cet UC a été redécoupé jusqu'à lui seul avant l'arrêt.
    assert [long] in faux.demandes


def test_controle_negatif_sans_coupure_rien_ne_change(elena, contexte, monkeypatch):
    faux = FauxRouteur()
    res, reg = _lancer(elena, contexte, faux, monkeypatch)
    assert res["success"] and reg == []
    assert res["metadata"]["redecoupages"] == []
    assert len(faux.demandes) == 1 + len(ed.decouper_ucs(contexte["use_cases"]))
