"""Correctifs Arvelle (14/12/2026), point 4 — le WBS visait « 31 UC » au lieu de 76.

Origine retrouvée sur la 199 (lecture seule de `llm_interactions`) :
- TASK-245 / TASK-281 du WBS recopient GAP-001-95 de l'analyse d'écarts : « Plan de recette
  fonctionnelle et UAT couvrant les 31 UC » ;
- la porte `after_architecture` a été approuvée (16:51:02) : le gap est parti par
  `resume_from_architecture_validation`, qui passait `use_cases` limité à 50, ni digest d'Emma ni
  exigences ; `_build_uc_context` n'en mettait alors que **10** dans le prompt (`use_cases[:10]`),
  sans total. Le prompt du gap (476 702 caractères) ne contient aucun total (ni « 76 use cases » ni
  « 31 UC ») ; les identifiants n'y figurent que dispersés dans la traçabilité de la conception.
  D'où vient « 31 » : déduction non prouvée (vraisemblablement une lecture « un UC par exigence »).

Correctif : le chemin de reprise donne au gap la même entrée que le chemin principal (digest relu en
base, exigences, tous les UC), et le contexte des UC dit le périmètre exact (« 76 use cases, 31
business requirements ») et liste tous les UC, sans troncature.
"""
from __future__ import annotations

import json

from agents.roles.salesforce_solution_architect import SolutionArchitectAgent


def _ucs(n_br=31, par_br=(2, 3)):
    ucs, k = [], 0
    for b in range(1, n_br + 1):
        for j in range(1, par_br[b % 2] + 1):
            ucs.append({"id": f"UC-{b:03d}-{j:02d}", "title": f"Cas {b}.{j}", "parent_br": f"BR-{b:03d}"})
            k += 1
    return ucs


def _prompt_gap(**entree):
    agent = SolutionArchitectAgent.__new__(SolutionArchitectAgent)
    prompt, _, _ = agent._build_prompt("gap", dict({"solution_design": {"data_model": {}}, "as_is": {}}, **entree), "")
    return prompt


def test_sans_digest_le_gap_recoit_tous_les_uc_et_leur_nombre():
    ucs = _ucs()
    assert len(ucs) == 78
    p = _prompt_gap(use_cases=ucs)
    assert all(u["id"] in p for u in ucs), "le contexte des UC est tronqué"
    assert "78 use cases" in p and "31 business requirements" in p


def test_avec_digest_le_gap_recoit_le_nombre_d_uc():
    digest = {"total_use_cases_analyzed": 76, "by_requirement": {
        f"BR-{b:03d}": {"title": f"Exigence {b}", "uc_count": 2 if b < 31 else 16, "sf_objects": []}
        for b in range(1, 32)}}
    p = _prompt_gap(uc_digest=digest)
    assert "76 use cases" in p and "31 business requirements" in p


def test_controle_negatif_sans_uc_ni_digest_aucun_perimetre_invente():
    p = _prompt_gap()
    assert "USE CASE REQUIREMENTS" not in p and "use cases," not in p


def test_reprise_apres_porte_architecture_le_gap_a_l_entree_du_chemin_principal(db_session, monkeypatch):
    """`resume_from_architecture_validation` : digest relu, exigences, tous les UC."""
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    s = PMOrchestratorServiceV2.__new__(PMOrchestratorServiceV2)
    digest = {"by_requirement": {"BR-001": {"title": "x", "uc_count": 1}}}
    monkeypatch.setattr(PMOrchestratorServiceV2, "_load_uc_digest", lambda self, e: digest)
    ucs = _ucs()
    monkeypatch.setattr(PMOrchestratorServiceV2, "_get_use_cases",
                        lambda self, e, limit=None: ucs if limit is None else ucs[:limit])
    monkeypatch.setattr(PMOrchestratorServiceV2, "_get_business_requirements_for_sds",
                        lambda self, e: [{"id": "BR-001", "priority": "MUST"}])
    entree = s._entree_gap(199, {"data_model": {}}, {"organization": {}})
    assert entree["uc_digest"] == digest
    assert len(entree["use_cases"]) == len(ucs)
    assert entree["requirements"] == [{"id": "BR-001", "priority": "MUST"}]
    json.dumps(entree)  # sérialisable tel quel pour l'agent
