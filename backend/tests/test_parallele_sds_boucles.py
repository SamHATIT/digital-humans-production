"""Mission parallélisme dans les phases du SDS (09/12/2026) — les trois boucles branchées sur
`app/services/parallele.py` : Olivia (phase 2), lots de conception du WBS (3.5), sous-lots de la
section 3 d'Emma (5).

Pour chacune, au plafond 4 : concurrence maximale **mesurée** = 4 (le test échoue en série :
c'est le contrôle négatif exigé, règle 2) ; une
troncature arrête les lots en attente ; au plafond 1, la série. Les passes par destinataire du WBS
(dépendance réelle) restent en série. Une valeur de plafond invalide arrête l'exécution avant tout
appel d'agent, et le worker au démarrage.

Suite du 09/12 au soir (décision de Sam) : amorce jusqu'au début de la réponse, et seulement là où
une partie commune est marquée pour le cache — les lots du WBS ; Olivia et la section 3 partent
sans amorce.

La sortie (ordre, contenu) est couverte, à l'octet, par `test_parallele_sds_requetes_reference.py`.
"""
import asyncio
import json
import re
import threading
import time

import pytest

from app.services import troncature
from tests.test_parallele_mecanisme import Sonde


# ── Olivia ──────────────────────────────────────────────────────────────────

N_BR_OLIVIA = 11  # 6 lots → 4 à la fois au plafond 4


@pytest.fixture
def projet(db_session):
    from app.models.agent import Agent
    from app.models.business_requirement import BRStatus, BusinessRequirement
    from app.models.execution import Execution, ExecutionStatus
    from app.models.project import Project
    from app.models.user import User

    for nom in ("Sophie", "Olivia", "Emma", "Marcus"):
        db_session.add(Agent(name=nom, description=f"Agent {nom}"))
    user = User(email="parallele-boucles@example.test", hashed_password="x", name="P", subscription_tier="team")
    db_session.add(user)
    db_session.commit()
    project = Project(user_id=user.id, name="Boucles")
    db_session.add(project)
    db_session.commit()
    execution = Execution(project_id=project.id, user_id=user.id, selected_agents=["pm", "ba", "architect"],
                          agent_execution_status={}, status=ExecutionStatus.FAILED, execution_state="failed",
                          last_completed_phase="phase1_pm", logs="")
    db_session.add(execution)
    db_session.commit()
    for i in range(N_BR_OLIVIA):
        db_session.add(BusinessRequirement(project_id=project.id, execution_id=execution.id,
                                           br_id=f"BR-{i + 1:03d}", requirement=f"Exigence {i + 1}",
                                           order_index=i, status=BRStatus.VALIDATED))
    db_session.commit()
    return {"project": project, "execution": execution}


def _olivia(db_session, projet, monkeypatch, tronquer_lot=None):
    from app.models.deliverable_item import DeliverableItem
    from app.models.execution import Execution
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2

    sonde = Sonde()
    appels = []

    async def faux_run_agent(self, agent_id, input_data=None, execution_id=None, project_id=None, mode=None, **kw):
        if agent_id != "ba":
            raise RuntimeError(f"arrêt contrôlé : {agent_id}")
        brs = input_data.get("business_requirements") or [input_data["business_requirement"]]
        lot = (int(brs[0]["id"][3:]) - 1) // 2
        appels.append(lot)
        sonde.debut(lot)
        try:
            await asyncio.sleep(0.05)
            if lot == tronquer_lot:
                raise troncature.SortieTronqueeError(f"lot {lot} tronqué")
        finally:
            sonde.fin(lot)
        ucs = [{"id": f"UC-{br['id'][3:]}-01", "parent_br": br["id"], "title": "t"} for br in brs]
        return {"success": True, "output": {"content": {"use_cases": ucs}, "metadata": {"tokens_used": 1}}}

    async def pas_de_metadata(self, execution_id, project=None):
        return {"success": False, "error": "test", "full_metadata": {}, "summary": {}}

    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent", faux_run_agent)
    monkeypatch.setattr(PMOrchestratorServiceV2, "_get_salesforce_metadata", pas_de_metadata)
    ex_id = projet["execution"].id
    res = asyncio.run(PMOrchestratorServiceV2(db_session).execute_workflow(
        execution_id=ex_id, project_id=projet["project"].id, selected_agents=["pm", "ba", "architect"],
        resume_from="phase2"))
    items = [i.item_id for i in db_session.query(DeliverableItem).filter(
        DeliverableItem.execution_id == ex_id, DeliverableItem.agent_id == "ba").order_by(DeliverableItem.id)]
    db_session.expire_all()
    logs = db_session.get(Execution, ex_id).logs or ""
    return sonde, appels, items, res, logs


def test_olivia_plafond_4_concurrence_sans_amorce(db_session, projet, monkeypatch):
    monkeypatch.setenv("DH_CONCURRENCE_UC", "4")
    sonde, appels, items, _, _ = _olivia(db_session, projet, monkeypatch)
    assert sorted(appels) == list(range(6))
    assert sonde.max == 4, f"concurrence maximale mesurée {sonde.max}"
    # pas de partie commune marquée : pas d'amorce, les 4 premiers lots partent ensemble
    assert all(sonde.instant("debut", i) < sonde.instant("fin", 0) for i in range(1, 4)), "amorce présente"
    assert items == [f"UC-{i:03d}-01" for i in range(1, N_BR_OLIVIA + 1)], "UC en base dans l'ordre des BR"


def test_olivia_plafond_1_en_serie(db_session, projet, monkeypatch):
    monkeypatch.setenv("DH_CONCURRENCE_UC", "1")
    sonde, appels, items, _, _ = _olivia(db_session, projet, monkeypatch)
    assert appels == list(range(6)) and sonde.max == 1
    assert items == [f"UC-{i:03d}-01" for i in range(1, N_BR_OLIVIA + 1)]


def test_olivia_troncature_arrete_les_lots_en_attente(db_session, projet, monkeypatch):
    """Plafond 2 : lot 1 tronqué ; les lots en attente ne partent pas, l'exécution s'arrête, et
    seuls les UC des lots qui précèdent la troncature sont en base (comme en série)."""
    monkeypatch.setenv("DH_CONCURRENCE_UC", "2")
    sonde, appels, items, res, _ = _olivia(db_session, projet, monkeypatch, tronquer_lot=1)
    assert res.get("success") is False
    assert len(appels) < 6, f"lots lancés : {appels}"
    assert items == ["UC-001-01", "UC-002-01"], items


def test_plafond_invalide_arrete_l_execution_avant_tout_agent(db_session, projet, monkeypatch):
    monkeypatch.setenv("DH_CONCURRENCE_SECTIONS", "zero")
    sonde, appels, items, res, logs = _olivia(db_session, projet, monkeypatch)
    assert res.get("success") is False
    assert appels == [], "aucun agent ne doit partir avec un plafond invalide"
    assert "DH_CONCURRENCE_SECTIONS" in (res.get("error") or "") + logs


def test_plafond_invalide_arrete_le_worker_au_demarrage(monkeypatch):
    from app.workers import worker
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "-3")
    with pytest.raises(ValueError, match="DH_CONCURRENCE_WBS"):
        asyncio.run(worker.startup({}))


# ── Marcus, WBS ─────────────────────────────────────────────────────────────

def _wbs(monkeypatch, tronquer_lot=None, signaler_debut=False, tous_ensemble=False):
    from tests.test_f1_1a_wbs_decoupe import FIXTURE, _noms_demandes
    from app.services import wbs_par_destinataire as wp
    from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
    import gzip

    d = json.load(gzip.open(FIXTURE))
    lignes = {r["id"]: r for r in d["agent_deliverables"]}

    def contenu(i):
        c = lignes[i]["content"]
        c = json.loads(c) if isinstance(c, str) else c
        return c.get("content", c)

    agent = SolutionArchitectAgent()
    monkeypatch.setattr(agent, "_log_interaction", lambda **k: None)
    sonde_lots, sonde_passes = Sonde(), Sonde()
    lances = []
    tous_partis = threading.Event()

    def faux(prompt, system_prompt="", max_tokens=0, temperature=0, execution_id=0, tache=None):
        if wp.MARQUEUR_PASSE in prompt or wp.MARQUEUR_COMPLEMENT_TRANSVERSE in prompt:
            k = len(sonde_passes.evenements)
            sonde_passes.debut(k)
            time.sleep(0.01)
            sonde_passes.fin(k)
            from tests.test_wbs_passes import FauxLLMPasses
            return FauxLLMPasses()(prompt)
        numero = int(re.search(r"LOT (\d+)/(\d+)", prompt).group(1))
        lances.append(numero)
        sonde_lots.debut(numero)
        try:
            if signaler_debut:  # comme le routeur au premier jeton du flux Anthropic
                time.sleep(0.01)
                sonde_lots.evenements.append((time.monotonic(), "signal", numero))
                from app.services import parallele
                parallele.signaler_debut_reponse()
            if tous_ensemble:
                # S10 (23/12/2026) : chaque lot dure jusqu'au départ du dernier, et non 50 ms (délai
                # dépassé sur une machine chargée). Si les lots n'étaient pas libérés au signal, le
                # premier finirait seul au bout du délai et le test échouerait.
                if len(set(lances)) >= n_lots:
                    tous_partis.set()
                tous_partis.wait(10)
            time.sleep(0.05)
            if numero == tronquer_lot:
                troncature.signaler({"agent_type": "architect", "stop_reason": "max_tokens", "max_tokens": 1})
        finally:
            sonde_lots.fin(numero)
        taches = [{"id": f"L{numero}-{i:03d}", "name": f"Construire {x}", "assigned_agent": "Raj",
                   "dependencies": []} for i, x in enumerate(_noms_demandes(prompt), 1)]
        # Essai 205 (24/12/2026) : chaque écart du lot reçoit sa tâche, chez son agent.
        from tests.test_f1_1a_wbs_decoupe import _agent_ecart, _ecarts_demandes
        taches += [{"id": f"L{numero}-9{i:02d}", "name": f"Traiter {g}", "assigned_agent": _agent_ecart(prompt, g),
                    "gap_refs": [g], "dependencies": []} for i, g in enumerate(_ecarts_demandes(prompt), 1)]
        return json.dumps({"phases": [{"id": "P", "name": "p", "tasks": taches}]}), 1, 1, "faux", "faux", 0.0

    monkeypatch.setattr(agent, "_call_llm", faux)
    entree = json.dumps({"gaps": contenu(1224), "architecture": contenu(1222), "constraints": ""})
    from app.services import wbs_decoupe as wd
    n_lots = sum(1 for l in wd.decouper(contenu(1222), contenu(1224)["gaps"]) if l["groupe"] != "transverse")
    with troncature.registre() as reg:
        res = agent.run({"mode": "wbs", "input_content": entree, "execution_id": 196, "project_id": 1})
    res["_n_lots"] = n_lots
    return sonde_lots, sonde_passes, lances, res, reg


def test_wbs_plafond_4_lots_paralleles_passes_en_serie(monkeypatch):
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "4")
    lots, passes, lances, res, _ = _wbs(monkeypatch)
    assert res["success"], res.get("error")
    assert len(lances) >= 6
    assert lots.max == 4, f"concurrence maximale mesurée des lots : {lots.max}"
    assert all(lots.instant("debut", n) >= lots.instant("fin", 1) for n in set(lances) - {1}), "amorce"
    assert passes.max == 1, "les passes par destinataire (dépendance réelle) restent en série"


def test_wbs_amorce_jusqu_au_debut_puis_tous_les_lots_d_un_coup(monkeypatch):
    """Plafond = nombre de lots : le lot 1 part seul, son début de réponse libère tous les autres,
    qui partent avant sa fin."""
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "9")
    lots, passes, lances, res, _ = _wbs(monkeypatch, signaler_debut=True, tous_ensemble=True)
    assert res["success"], res.get("error")
    assert res["_n_lots"] == 9 and sorted(lances) == list(range(1, 10))
    signal, fin1 = lots.instant("signal", 1), lots.instant("fin", 1)
    for n in range(2, 10):
        assert signal <= lots.instant("debut", n) < fin1, f"lot {n} : pas parti entre le début et la fin du lot 1"
    assert lots.max == 9, f"concurrence maximale mesurée des lots : {lots.max}"
    assert passes.max == 1


def test_wbs_controle_negatif_sans_signal_de_debut_les_lots_attendent_la_fin_du_premier(monkeypatch):
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "9")
    lots, _, lances, res, _ = _wbs(monkeypatch, signaler_debut=False)
    assert res["success"], res.get("error")
    assert all(lots.instant("debut", n) >= lots.instant("fin", 1) for n in range(2, 10))


def test_wbs_plafond_1_en_serie(monkeypatch):
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "1")
    lots, _, lances, res, _ = _wbs(monkeypatch)
    assert res["success"] and lots.max == 1 and lances == sorted(lances)


def test_wbs_lot_tronque_deux_fois_arrete_les_lots_en_attente(monkeypatch):
    """Lot 2 coupé deux fois (même entrée rejouée) : WbsIncompletError, les lots en attente ne
    partent pas, les deux coupures remontent au registre de l'appelant (F1.1)."""
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "2")
    lots, passes, lances, res, reg = _wbs(monkeypatch, tronquer_lot=2)
    assert not res["success"]
    assert "lot 2" in res.get("error", "")
    assert len(set(lances)) < res["_n_lots"], f"lots lancés : {sorted(set(lances))} sur {res['_n_lots']}"
    assert len(reg) == 2 and not passes.evenements


# ── Emma, section 3 ─────────────────────────────────────────────────────────

def _section3(monkeypatch, n_uc=101, tronquer_lot=None):
    from app.services import llm_service, sds_section_writer

    sonde = Sonde()
    progression = []

    async def faux(**kw):
        numero = int(re.search(r"batch (\d+)/(\d+)", kw["prompt"]).group(1))
        sonde.debut(numero)
        try:
            await asyncio.sleep(0.05)
        finally:
            sonde.fin(numero)
        stop = "max_tokens" if numero == tronquer_lot else "end_turn"
        return {"success": True, "content": f"lot {numero}", "tokens_used": 1, "stop_reason": stop}

    monkeypatch.setattr(llm_service, "generate_llm_response_async", faux)
    monkeypatch.setattr(sds_section_writer, "log_llm_interaction", None, raising=False)
    ucs = [{"id": f"UC-{i:03d}"} for i in range(1, n_uc + 1)]
    coro = sds_section_writer.generate_uc_section_batched(
        all_ucs=ucs, project_name="P", progress_callback=lambda n, t: progression.append((n, t)), execution_id=1)
    return sonde, progression, coro


def test_section3_plafond_4_concurrence_sans_amorce_ordre(monkeypatch):
    monkeypatch.setenv("DH_CONCURRENCE_SECTIONS", "4")
    sonde, progression, coro = _section3(monkeypatch)
    res = asyncio.run(coro)
    assert sonde.max == 4, f"concurrence maximale mesurée {sonde.max}"
    # pas de partie commune marquée (§8.1 du rapport) : pas d'amorce
    assert all(sonde.instant("debut", n) < sonde.instant("fin", 1) for n in range(2, 5)), "amorce présente"
    assert res["content"] == "\n\n".join(f"lot {n}" for n in range(1, 7)) and res["batch_count"] == 6
    assert progression == [(n, 6) for n in range(1, 7)]


def test_section3_plafond_1_en_serie(monkeypatch):
    monkeypatch.setenv("DH_CONCURRENCE_SECTIONS", "1")
    sonde, _, coro = _section3(monkeypatch)
    asyncio.run(coro)
    assert sonde.max == 1


def test_section3_troncature_arrete_les_lots_en_attente(monkeypatch):
    monkeypatch.setenv("DH_CONCURRENCE_SECTIONS", "2")
    sonde, progression, coro = _section3(monkeypatch, tronquer_lot=2)
    with pytest.raises(troncature.SortieTronqueeError, match="2/6"):
        asyncio.run(coro)
    lances = {j for _, q, j in sonde.evenements if q == "debut"}
    assert len(lances) < 6, f"lots lancés : {sorted(lances)}"
    assert progression == [(1, 6)], "la progression s'arrête au dernier lot réussi avant la coupure"
