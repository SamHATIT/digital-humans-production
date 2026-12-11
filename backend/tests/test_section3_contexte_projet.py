"""Correctifs du 11/12/2026 — A : contexte du projet de la section 3 d'Emma (rapport §8.1).

Défaut (constaté sur 198, `dh_ui_parallele`, lecture seule) : les 25 prompts `sds_uc_batch_*`
commencent par « Generate Use Case Specifications for batch k/5 », sans `PROJECT CONTEXT` ni
`MARQUEUR_CACHE`. Cause : l'orchestrateur passe `project_context={"name", "description", …}` alors
que `generate_uc_section_batched` lit `project_context["project"]` et
`project_context["business_requirements"]` : `context_block` est toujours vide.

Ces tests exécutent la phase 5 RÉELLE de l'orchestrateur (`_execute_from_phase4`, base de test,
projet et BR en base) jusqu'à la section 3, avec un faux `generate_llm_response_async` qui
capture les requêtes ; l'exécution est arrêtée à l'appel d'Emma qui suit (`write_sds`).
"""
import asyncio
import json
from unittest.mock import MagicMock

import pytest

from app.services.llm_router_service import MARQUEUR_CACHE

N_UC = 45  # 3 lots (20, 20, 5)
DESCRIPTION = "Réseau d'installateurs de pompes à chaleur : visites, devis, garanties."


class _Arret(Exception):
    pass


@pytest.fixture
def projet_198(db_session):
    from app.models.business_requirement import BRStatus, BusinessRequirement
    from app.models.execution import Execution, ExecutionStatus
    from app.models.project import Project
    from app.models.user import User

    user = User(email="section3-contexte@example.test", hashed_password="x", name="S", subscription_tier="team")
    db_session.add(user)
    db_session.commit()
    projet = Project(user_id=user.id, name="Vauclerc Thermique", description=DESCRIPTION,
                     salesforce_product="Manufacturing Cloud", project_type="greenfield")
    db_session.add(projet)
    db_session.commit()
    execution = Execution(project_id=projet.id, user_id=user.id, selected_agents=[],
                          agent_execution_status={}, status=ExecutionStatus.RUNNING, logs="")
    autre = Execution(project_id=projet.id, user_id=user.id, selected_agents=[],
                      agent_execution_status={}, status=ExecutionStatus.FAILED, logs="")
    db_session.add_all([execution, autre])
    db_session.commit()
    categories = ["AUTOMATION", "DATA_MODEL", None, "SECURITY"]
    for i, cat in enumerate(categories):
        db_session.add(BusinessRequirement(
            project_id=projet.id, execution_id=execution.id, br_id=f"BR-{i + 1:03d}", category=cat,
            requirement=f"Exigence {i + 1} : suivi des garanties des installateurs {i + 1}",
            order_index=i, status=BRStatus.VALIDATED))
    # Contrôle négatif : un BR d'une AUTRE exécution du même projet ne doit pas entrer.
    db_session.add(BusinessRequirement(
        project_id=projet.id, execution_id=autre.id, br_id="BR-999", category="AUTRE_EXECUTION",
        requirement="Exigence d'une autre exécution", order_index=0, status=BRStatus.VALIDATED))
    db_session.commit()
    return {"projet": projet, "execution": execution}


def _phase5(db_session, projet_198, monkeypatch):
    """Exécute la phase 5 réelle jusqu'à la section 3 ; rend (prompts, appels à `executer`)."""
    from app.services import llm_service, parallele, sds_section_writer
    from app.services import pm_orchestrator_service_v2 as orch

    requetes = []

    async def faux(**kw):
        requetes.append(kw)
        return {"success": True, "content": "## lot", "tokens_used": 1, "input_tokens": 1,
                "output_tokens": 1, "model": "faux", "provider": "faux", "stop_reason": "end_turn"}

    monkeypatch.setattr(llm_service, "generate_llm_response_async", faux)
    monkeypatch.setattr(sds_section_writer, "log_llm_interaction", None, raising=False)

    vrai_executer = parallele.executer
    appels_executer = []

    async def espion(taches, plafond, **kw):
        appels_executer.append(kw)
        return await vrai_executer(taches, plafond, **kw)

    monkeypatch.setattr(parallele, "executer", espion)

    service = orch.PMOrchestratorServiceV2(db_session)
    monkeypatch.setattr(service, "decide_sds_experts",
                        lambda execution, artifacts_source=None: {"selected": [], "excluded": {}})
    ucs = [{"id": f"UC-{i:03d}", "title": f"Cas {i}"} for i in range(1, N_UC + 1)]
    monkeypatch.setattr(service, "_get_use_cases", lambda *a, **k: list(ucs))
    monkeypatch.setattr(service, "_update_progress", lambda *a, **k: None)
    monkeypatch.setattr(service, "_save_checkpoint", lambda *a, **k: None)
    monkeypatch.setattr(service, "_sds_approuve_a_reprendre", lambda execution: None)
    monkeypatch.setattr(service, "_proprietaire_credits", lambda eid: None)
    monkeypatch.setattr(orch, "ExecutionStateMachine", MagicMock())

    async def _run_agent(agent_id, *a, **k):
        raise _Arret(agent_id)  # l'appel d'Emma `write_sds`, qui suit la section 3

    monkeypatch.setattr(service, "_run_agent", _run_agent)
    resultats = {"artifacts": {}, "agent_outputs": {}, "metrics": {"tokens_by_agent": {}, "total_tokens": 0}}
    execution = projet_198["execution"]
    try:
        asyncio.run(service._execute_from_phase4(projet_198["projet"], execution, execution.id,
                                                 projet_198["projet"].id, resultats, []))
    except _Arret:
        pass
    return requetes, appels_executer


@pytest.mark.parametrize("plafond", ["1", "4"])
def test_chaque_lot_porte_le_contexte_du_projet_et_le_marqueur(db_session, projet_198, monkeypatch, plafond):
    monkeypatch.setenv("DH_CONCURRENCE_SECTIONS", plafond)
    requetes, _ = _phase5(db_session, projet_198, monkeypatch)
    prompts = [r["prompt"] for r in requetes]
    assert len(prompts) == 3, f"{len(prompts)} lots appelés (attendu 3)"
    communs = set()
    for p in prompts:
        assert p.count(MARQUEUR_CACHE) == 1, "marqueur absent ou en double"
        commun, _, propre = p.partition(MARQUEUR_CACHE)
        communs.add(commun)
        assert commun.startswith("PROJECT CONTEXT:\n")
        assert "- Project: Vauclerc Thermique" in commun
        assert f"- Description: {DESCRIPTION}" in commun
        assert "- Salesforce Product: Manufacturing Cloud" in commun
        assert "- Organization Type: greenfield" in commun
        # BR réels de CETTE exécution, dans l'ordre ; catégorie absente → début de l'exigence
        assert ("- Business Requirements (4 total): AUTOMATION, DATA_MODEL, "
                "Exigence 3 : suivi des garanties des ins, SECURITY") in commun
        assert propre.startswith("Generate Use Case Specifications for batch ")
    assert len(communs) == 1, "la partie avant le marqueur diffère d'un lot à l'autre"


def test_controle_negatif_rien_d_une_autre_execution(db_session, projet_198, monkeypatch):
    requetes, _ = _phase5(db_session, projet_198, monkeypatch)
    assert requetes
    for r in requetes:
        assert "AUTRE_EXECUTION" not in r["prompt"] and "autre exécution" not in r["prompt"]


def test_le_reste_du_prompt_est_inchange(db_session, projet_198, monkeypatch):
    """Contrôle négatif : après le marqueur, le prompt est celui d'avant, à l'octet (même gabarit,
    mêmes UC, même numéro de lot) ; système, plafond et agent inchangés."""
    from app.services.sds_section_writer import MAX_TOKENS_LOT_UC, get_section_system_prompt
    monkeypatch.setenv("DH_CONCURRENCE_SECTIONS", "1")
    requetes, _ = _phase5(db_session, projet_198, monkeypatch)
    ucs = [{"id": f"UC-{i:03d}", "title": f"Cas {i}"} for i in range(1, N_UC + 1)]
    for n, (r, debut) in enumerate(zip(requetes, (0, 20, 40)), start=1):
        lot = ucs[debut:debut + 20]
        entete = ("Include section header and introduction only in batch 1." if n == 1 else
                  "Continue directly with use case specifications, no section header. "
                  "Maintain consistent formatting and numbering with previous batches.")
        attendu = f"""Generate Use Case Specifications for batch {n}/3.
Project: Vauclerc Thermique

This batch covers Use Cases {debut + 1} to {debut + len(lot)} out of {N_UC} total.
{entete}

For each Use Case, provide:
- UC ID and title
- Description and business context
- Actors involved
- Preconditions and postconditions
- Main flow (numbered steps)
- Alternative flows (if any)
- Business rules applied
- Salesforce objects involved
- Assigned agent (from the authorized list only)

Use Cases for this batch:
{json.dumps(lot, indent=2, ensure_ascii=False)}
"""
        assert r["prompt"].partition(MARQUEUR_CACHE)[2] == attendu
        assert r["system_prompt"] == get_section_system_prompt("Use Case Specifications")
        assert r["max_tokens"] == MAX_TOKENS_LOT_UC and r["agent_type"] == "research"


def test_amorce_debut_quand_la_partie_commune_est_marquee(db_session, projet_198, monkeypatch):
    """Décision de Sam du 09/12 : amorce « début » seulement s'il existe une partie commune marquée."""
    requetes, appels = _phase5(db_session, projet_198, monkeypatch)
    section3 = [kw for kw in appels if kw.get("nom") == "section3"]
    assert len(section3) == 1
    assert section3[0].get("amorce") == "debut"


def test_controle_negatif_sans_partie_commune_pas_d_amorce(monkeypatch):
    """Sans contexte (appel direct, aucune partie commune marquée) : pas d'amorce, comme avant."""
    from app.services import llm_service, parallele, sds_section_writer
    appels = []
    vrai = parallele.executer

    async def espion(taches, plafond, **kw):
        appels.append(kw)
        return await vrai(taches, plafond, **kw)

    async def faux(**kw):
        assert MARQUEUR_CACHE not in kw["prompt"]
        return {"success": True, "content": "x", "tokens_used": 1, "stop_reason": "end_turn"}

    monkeypatch.setattr(parallele, "executer", espion)
    monkeypatch.setattr(llm_service, "generate_llm_response_async", faux)
    monkeypatch.setattr(sds_section_writer, "log_llm_interaction", None, raising=False)
    asyncio.run(sds_section_writer.generate_uc_section_batched(
        [{"id": f"UC-{i}"} for i in range(45)], project_name="P", project_context=None))
    assert len(appels) == 1 and appels[0].get("amorce") is None


def test_avec_partie_commune_les_lots_partent_au_debut_de_la_reponse_du_lot_1(monkeypatch):
    """Comportement (et non seulement l'argument) : le lot 1 met 0,15 s à « commencer sa réponse »
    (signal du routeur), puis 0,25 s à finir. Avec l'amorce, les lots 2-3 partent APRÈS le signal et
    AVANT la fin du lot 1 ; sans amorce (code d'avant), ils partaient avec le lot 1, avant le signal."""
    import re
    import time
    from app.services import llm_service, parallele, sds_section_writer
    monkeypatch.setenv("DH_CONCURRENCE_SECTIONS", "4")
    t = {}

    async def faux(**kw):
        n = int(re.search(r"batch (\d+)/", kw["prompt"]).group(1))
        t[f"debut{n}"] = time.monotonic()
        if n == 1:
            await asyncio.sleep(0.15)
            t["signal"] = time.monotonic()
            parallele.signaler_debut_reponse()
            await asyncio.sleep(0.25)
        t[f"fin{n}"] = time.monotonic()
        return {"success": True, "content": f"lot {n}", "tokens_used": 1, "stop_reason": "end_turn"}

    monkeypatch.setattr(llm_service, "generate_llm_response_async", faux)
    monkeypatch.setattr(sds_section_writer, "log_llm_interaction", None, raising=False)
    contexte = {"project": {"name": "P", "description": DESCRIPTION}, "business_requirements": []}
    res = asyncio.run(sds_section_writer.generate_uc_section_batched(
        [{"id": f"UC-{i}"} for i in range(N_UC)], project_name="P", project_context=contexte))
    assert res["content"] == "lot 1\n\nlot 2\n\nlot 3"
    for n in (2, 3):
        assert t["signal"] <= t[f"debut{n}"] < t["fin1"], (n, t)
