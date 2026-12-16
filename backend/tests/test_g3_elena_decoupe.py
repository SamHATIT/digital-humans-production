"""
Mission G / G3 — décision 5 de Sam : Elena (QA, mode spec) « à découper, et à fiabiliser ».

Constat F1 (rejeu Bolt de 196) : un seul appel, 600,7 s, délai dépassé, livrable vide. Mesure
G : l'entrée F1.2 fait ~310 000 caractères (architecture 161 K, 57 UC et 208 critères 112 K) ;
avec ~55 000 jetons de sortie (Sonnet, 05/12), un appel ne tient pas dans les 131 072 jetons
de Bolt. Découpage choisi : un appel « socle » (stratégie, données de test, automatisation,
risques) puis des lots de cas d'usage (matrice de traçabilité et cas de test). Complétude par
script : chaque UC de l'entrée a au moins un cas de test et une ligne de matrice ; un appel de
complément ; sinon arrêt nommé. Un lot illisible est redemandé une fois avec la cause.
"""
from __future__ import annotations

import json
import math
import re

import pytest

from app.services import elena_decoupe as ed
from app.services import troncature
from tests.f1_donnees import contenu_livrable, donnees_exec196


@pytest.fixture(scope="module")
def contexte():
    d = donnees_exec196()
    ucs = [i["content_parsed"] for i in d["deliverable_items"]
           if i.get("agent_id") == "ba" and i.get("item_type") == "use_case" and i.get("parse_success")]
    return {"project": {"name": d["projects"][0]["name"]}, "architecture": contenu_livrable(d, 1222),
            "use_cases": ucs, "gaps": contenu_livrable(d, 1224)["gaps"], "wbs": contenu_livrable(d, 1225),
            "focus": "quality_assurance"}


def _ids_demandes(prompt):
    if ed.MARQUEUR_UCS not in prompt:
        return []
    bloc = prompt.split(ed.MARQUEUR_UCS, 1)[1].split(ed.MARQUEUR_FIN, 1)[0]
    return re.findall(r"`([^`]+)`", bloc)


class FauxLLM:
    def __init__(self, oublier=(), oublier_au_complement=False, illisibles=(), tronquer_au=None):
        self.prompts, self.oublier, self.illisibles = [], set(oublier), set(illisibles)
        self.oublier_complement, self.tronquer_au = oublier_au_complement, tronquer_au

    def __call__(self, prompt, max_tokens=0, temperature=0, execution_id=0):
        self.prompts.append(prompt)
        n = len(self.prompts)
        if self.tronquer_au == n:
            troncature.signaler({"agent_type": "qa", "max_tokens": max_tokens, "stop_reason": "max_tokens"})
        if n in self.illisibles:
            return '{"test_cases": [ {"id": "TC-1", ', 10, 5, "faux", "faux"
        ids = _ids_demandes(prompt)
        if not ids:  # socle
            corps = {"test_strategy": {"approach": "risques"}, "test_data_strategy": {"seed_data": [1]},
                     "automation_plan": {"apex_tests": [1]}, "risk_assessment": [{"risk": "r"}]}
        else:
            complement = ed.MARQUEUR_COMPLEMENT in prompt
            garder = [u for u in ids if (complement and not self.oublier_complement) or u not in self.oublier]
            corps = {"traceability_matrix": [{"uc_id": u, "test_case_ids": [f"TC-{u}-1"]} for u in garder],
                     "test_cases": [{"id": f"TC-{u}-1", "uc_ref": u, "title": "t"} for u in garder]}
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
    return elena.run({"mode": "spec", "input_content": json.dumps(contexte, ensure_ascii=False),
                      "execution_id": 196, "project_id": 1})


def _doc(res):
    md = res["content"]["raw_markdown"]
    return json.loads(md.split("```json", 1)[1].rsplit("```", 1)[0])


def test_lots_sans_perte_ni_doublon(contexte):
    lots = ed.decouper_ucs(contexte["use_cases"])
    ids = [u["id"] for lot in lots for u in lot]
    assert sorted(ids) == sorted(u["id"] for u in contexte["use_cases"]) and len(ids) == len(set(ids))
    assert all(len(lot) <= ed.UCS_PAR_LOT for lot in lots)


def test_spec_complete_un_socle_puis_un_appel_par_lot(elena, contexte, monkeypatch):
    faux = FauxLLM()
    res = _lancer(elena, contexte, faux, monkeypatch)
    assert res["success"], res.get("error")
    n_lots = math.ceil(len(contexte["use_cases"]) / ed.UCS_PAR_LOT)
    assert len(faux.prompts) == 1 + n_lots
    doc = _doc(res)
    for cle in ("test_strategy", "traceability_matrix", "test_cases", "test_data_strategy",
                "automation_plan", "risk_assessment"):
        assert doc.get(cle), cle
    assert {t["uc_ref"] for t in doc["test_cases"]} == {u["id"] for u in contexte["use_cases"]}
    assert res["metadata"]["controle_completude"]["ucs_sans_cas"] == []


def test_chaque_appel_tient_dans_le_contexte_de_bolt(elena, contexte, monkeypatch):
    faux = FauxLLM()
    _lancer(elena, contexte, faux, monkeypatch)
    # ~3,5 caractères par jeton : 120 000 caractères ≈ 34 000 jetons, laissant la place aux
    # 32 000 de sortie dans 131 072. L'appel unique d'avant en faisait ~310 000.
    assert max(len(p) for p in faux.prompts) < 240_000
    assert max(len(p) for p in faux.prompts[1:]) < 120_000


def test_un_uc_oublie_est_redemande_par_un_complement(elena, contexte, monkeypatch):
    oubli = contexte["use_cases"][3]["id"]
    faux = FauxLLM(oublier={oubli})
    res = _lancer(elena, contexte, faux, monkeypatch)
    assert res["success"], res.get("error")
    assert _ids_demandes(faux.prompts[-1]) == [oubli]
    assert oubli in {t["uc_ref"] for t in _doc(res)["test_cases"]}


def test_encore_incomplet_apres_complement_arret_nomme(elena, contexte, monkeypatch):
    oubli = contexte["use_cases"][3]["id"]
    res = _lancer(elena, contexte, FauxLLM(oublier={oubli}, oublier_au_complement=True), monkeypatch)
    assert not res["success"] and "ElenaIncompleteError" in res["error"] and oubli in res["error"]


def test_lot_illisible_redemande_une_fois_puis_arret(elena, contexte, monkeypatch):
    # Correctifs Vauclerc, lot C : les lots sont en parallèle ; ce test compte les appels dans
    # l'ordre (appel 2 = lot 1, appel 3 = sa reprise) : il s'exécute en série.
    monkeypatch.setenv("DH_ELENA_LOTS_CONCURRENCE", "1")
    faux = FauxLLM(illisibles={2})
    res = _lancer(elena, contexte, faux, monkeypatch)
    assert res["success"], res.get("error")
    assert faux.prompts[2].startswith(faux.prompts[1]) and "illisible" in faux.prompts[2].lower()
    faux = FauxLLM(illisibles={2, 3})
    res = _lancer(elena, contexte, faux, monkeypatch)
    assert not res["success"] and "ElenaIncompleteError" in res["error"] and len(faux.prompts) == 3


def test_troncature_d_un_lot_le_redecoupe(elena, contexte, monkeypatch):
    """Mission plateforme Fontanel (16/12/2026, §6) : ce test vérifiait l'arrêt de l'exécution au
    premier lot coupé (exécution 200, lot 5). Un lot de plus d'un UC coupé est désormais redécoupé
    en deux moitiés ; l'arrêt ne vaut plus que pour un UC seul encore coupé
    (tests/test_fontanel_6_elena_redecoupe.py)."""
    monkeypatch.setenv("DH_ELENA_LOTS_CONCURRENCE", "1")   # lot C : ordre des appels compté
    faux = FauxLLM(tronquer_au=2)
    with troncature.registre() as reg:
        res = _lancer(elena, contexte, faux, monkeypatch)
    lots = ed.decouper_ucs(contexte["use_cases"])
    assert res["success"] and reg == []
    assert len(faux.prompts) == 1 + len(lots) + 2   # socle, lots, puis les deux moitiés du lot 1
    assert res["metadata"]["redecoupages"][0]["partie"] == "lot_1"


def test_entree_texte_garde_l_appel_unique(elena, monkeypatch):
    """Contrôle : une entrée qui n'est pas le contexte de l'orchestrateur garde l'ancien chemin."""
    faux = FauxLLM()
    monkeypatch.setattr(elena, "_call_llm", faux)
    res = elena.run({"mode": "spec", "input_content": "Projet simple : tester la création de compte.",
                     "execution_id": 1, "project_id": 1})
    assert res["success"] and len(faux.prompts) == 1
