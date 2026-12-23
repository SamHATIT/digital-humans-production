"""Correctifs Vauclerc — lot C : Elena tient dans son délai, un agent coupé s'arrête vraiment,
un expert en échec se voit.

Constat (exécution 198) :
- Elena (socle ≈ 283 s puis ~10 lots EN SÉRIE de 230-300 s) dépassait l'enveloppe de 1 200 s :
  « Agent qa timed out after 1200s » → `expert_failed` « non-fatal » → SDS sans tests ;
- la tâche n'était pas annulée : les lots 4 à 9 ont appelé Sonnet jusqu'à 17:57 UTC, après la
  fin de l'exécution (17:47). Cause (lue, vérifiée ici) : `asyncio.wait_for` autour de
  `asyncio.to_thread(agent.run)` abandonne l'attente, pas le thread ;
- l'échec n'était visible que dans `executions.degraded` ; la section « Couverture des
  spécialistes » du SDS disait même « Elena : intervenu ».
"""
from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from unittest.mock import MagicMock

import pytest

from app.services import llm_router_service as routeur_mod
from app.services.llm_router_service import LLMRequest, LLMResponse, LLMRouterService

# ── C1 : annulation effective ─────────────────────────────────────────────────

APPELS: list = []


def _routeur(monkeypatch):
    APPELS.clear()

    async def _faux_appel(self, request, provider_str):
        APPELS.append(time.monotonic())
        return LLMResponse(content="{}", provider=provider_str, model_id="m", tokens_in=1, tokens_out=1,
                           cost_usd=0.0, latency_ms=1, success=True, stop_reason="end_turn")
    monkeypatch.setattr(LLMRouterService, "_call_provider", _faux_appel)
    monkeypatch.setattr(LLMRouterService, "_select_provider", lambda self, r: "gpu_local/x")
    monkeypatch.setattr(routeur_mod, "_router_instance", None, raising=False)


class _AgentLent:
    """Faux agent lent : 20 appels LLM espacés de 50 ms (comme les lots d'Elena, en accéléré)."""
    PAUSE = 0.05

    def run(self, task_data):
        for _ in range(20):
            routeur_mod.get_llm_router().complete_sync(LLMRequest(
                prompt="lot", agent_type="qa", execution_id=task_data["execution_id"], sans_compte=True))
            time.sleep(self.PAUSE)
        return {"success": True, "content": {}, "metadata": {}}


class _AgentRapide(_AgentLent):
    PAUSE = 0.001


def _service(monkeypatch, agent_cls, delai):
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    from app.services import agent_executor
    monkeypatch.setitem(agent_executor.MIGRATED_AGENTS, "faux_lent", agent_cls)
    service = PMOrchestratorServiceV2(MagicMock())
    monkeypatch.setattr(service, "_proprietaire_credits", lambda eid: None)
    monkeypatch.setattr(service, "_retour_client", lambda *a, **k: None)
    monkeypatch.setattr(service, "_faits_projet", lambda *a, **k: "")
    monkeypatch.setattr(service, "_savoir_faire", lambda *a, **k: [])
    monkeypatch.setattr(service, "_delai_enveloppe", lambda *a, **k: delai)
    return service


def test_aucun_appel_llm_apres_le_delai(monkeypatch):
    _routeur(monkeypatch)
    service = _service(monkeypatch, _AgentLent, 0.2)
    debut = time.monotonic()

    async def scenario():
        res = await service._run_agent("faux_lent", {"x": 1}, 198, 138, mode="spec")
        fin_attente = time.monotonic()
        await asyncio.sleep(1.2)          # le temps que le faux agent aurait mis à finir
        return res, fin_attente

    res, fin_attente = asyncio.run(scenario())
    assert res["success"] is False and "Timeout" in res["error"]
    apres = [t - fin_attente for t in APPELS if t > fin_attente + 0.02]
    assert not apres, f"{len(apres)} appel(s) LLM émis après l'annulation (sur {len(APPELS)})"
    assert len(APPELS) < 20


def test_aucun_appel_llm_apres_l_annulation_du_job(monkeypatch):
    _routeur(monkeypatch)
    service = _service(monkeypatch, _AgentLent, 60)

    async def scenario():
        tache = asyncio.create_task(service._run_agent("faux_lent", {"x": 1}, 198, 138, mode="spec"))
        await asyncio.sleep(0.15)
        tache.cancel()
        with pytest.raises(asyncio.CancelledError):
            await tache
        fin = time.monotonic()
        await asyncio.sleep(1.2)
        return fin

    fin = asyncio.run(scenario())
    apres = [t for t in APPELS if t > fin + 0.02]
    assert not apres, f"{len(apres)} appel(s) LLM émis après l'annulation du job"


def test_controle_negatif_un_agent_dans_son_delai_fait_tous_ses_appels(monkeypatch):
    _routeur(monkeypatch)
    service = _service(monkeypatch, _AgentRapide, 30)
    res = asyncio.run(service._run_agent("faux_lent", {"x": 1}, 198, 138, mode="spec"))
    assert res["success"] is True and len(APPELS) == 20


def test_la_barriere_du_routeur_refuse_un_appel_annule(monkeypatch):
    from app.services import annulation
    _routeur(monkeypatch)
    jeton = annulation.Jeton()
    marque = annulation.poser(jeton)
    try:
        r = routeur_mod.get_llm_router()
        asyncio.run(r.complete(LLMRequest(prompt="x", agent_type="qa", sans_compte=True)))
        assert len(APPELS) == 1                       # contrôle : non annulé, l'appel part
        jeton.annuler("délai de l'agent dépassé")
        with pytest.raises(annulation.AppelAnnuleError, match="délai"):
            asyncio.run(r.complete(LLMRequest(prompt="x", agent_type="qa", sans_compte=True)))
        assert len(APPELS) == 1
    finally:
        annulation.retirer(marque)


# ── C2 : délai d'Elena et lots en parallèle ───────────────────────────────────

def _ucs(n):
    return [{"id": f"UC-{i:03d}-01", "title": f"Cas {i}", "acceptance_criteria": ["GIVEN a WHEN b THEN c"]}
            for i in range(1, n + 1)]


def _contexte_qa(n):
    return {"project": {"name": "P"}, "architecture": {"data_model": {}}, "use_cases": _ucs(n),
            "gaps": [], "wbs": {"phases": []}, "focus": "quality_assurance"}


def test_delai_d_elena_suit_le_nombre_de_lots():
    """Durée prévue sur 198 (95 UC, 10 lots), aux durées mesurées (socle 283 s, lot ≤ 300 s) et
    avec 3 lots à la fois : 283 + 4 vagues × 300 + 1 complément × 300 = 1 783 s > 1 200 s."""
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2 as S
    d95 = S._delai_enveloppe("qa", "spec", _contexte_qa(95))
    d10 = S._delai_enveloppe("qa", "spec", _contexte_qa(10))
    assert d95 >= 1783, d95
    assert d10 < d95, "le délai suit le nombre de lots"
    from app.workers.job_timeout import delai_tache
    assert d95 < delai_tache("sds"), "l'enveloppe d'Elena tient dans celle du job"


def _faux_llm_elena(enregistre):
    from app.services import elena_decoupe as ed
    verrou = threading.Lock()
    en_cours = [0]

    def faux(prompt, *a, **k):
        with verrou:
            en_cours[0] += 1
            enregistre["max"] = max(enregistre.get("max", 0), en_cours[0])
        try:
            time.sleep(0.05)
            if ed.MARQUEUR_UCS not in prompt:      # socle
                return json.dumps({s: {} for s in ed.SECTIONS_SOCLE}), 1, 1, "faux", "faux"
            bloc = prompt.split(ed.MARQUEUR_UCS, 1)[1].split(ed.MARQUEUR_FIN, 1)[0]
            ids = [l.split("`")[1] for l in bloc.splitlines() if l.startswith("- `")]
            enregistre.setdefault("ordre", []).append(ids[0])
            return json.dumps({
                "traceability_matrix": [{"uc_id": i, "test_case_ids": [f"TC-{i}"]} for i in ids],
                "test_cases": [{"id": f"TC-{i}", "uc_ref": i} for i in ids]}), 1, 1, "faux", "faux"
        finally:
            with verrou:
                en_cours[0] -= 1
    return faux


@pytest.mark.parametrize("plafond,attendu", [("3", 3), ("1", 1)])
def test_lots_d_elena_en_parallele_sous_un_plafond(plafond, attendu, monkeypatch):
    from agents.roles.salesforce_qa_tester import QATesterAgent
    monkeypatch.setenv("DH_ELENA_LOTS_CONCURRENCE", plafond)
    agent = QATesterAgent()
    vu = {}
    monkeypatch.setattr(agent, "_call_llm", _faux_llm_elena(vu))
    monkeypatch.setattr(agent, "_get_rag_context", lambda *a, **k: "")
    monkeypatch.setattr(agent, "_log_interaction", lambda *a, **k: None)
    from app.services.llm_router_service import get_llm_router
    monkeypatch.setattr(get_llm_router(), "get_max_tokens_for_agent", lambda *a, **k: 1000)
    sortie = agent.run({"mode": "spec", "input_content": json.dumps(_contexte_qa(95)),
                        "execution_id": 1, "project_id": 1})
    assert sortie["success"] is True, sortie.get("error")
    assert vu["max"] == attendu, f"appels simultanés : {vu['max']} (plafond {plafond})"
    doc = json.loads(sortie["content"]["raw_markdown"].split("```json\n", 1)[1].rsplit("```", 1)[0])
    assert [t["uc_ref"] for t in doc["test_cases"]] == [u["id"] for u in _ucs(95)], "ordre des lots conservé"


def test_plafond_illisible_refuse():
    from app.services import elena_decoupe as ed
    import os
    os.environ["DH_ELENA_LOTS_CONCURRENCE"] = "trois"
    try:
        with pytest.raises(ValueError, match="DH_ELENA_LOTS_CONCURRENCE"):
            ed.concurrence_lots()
    finally:
        del os.environ["DH_ELENA_LOTS_CONCURRENCE"]


def test_l_annulation_atteint_les_lots(monkeypatch):
    """Les lots tournent dans des threads : le jeton d'annulation doit les suivre."""
    from agents.roles.salesforce_qa_tester import QATesterAgent
    from app.services import annulation
    monkeypatch.setenv("DH_ELENA_LOTS_CONCURRENCE", "3")
    agent = QATesterAgent()
    vus = []
    base = _faux_llm_elena({})

    def faux(prompt, *a, **k):
        vus.append(annulation.courant())
        return base(prompt, *a, **k)
    monkeypatch.setattr(agent, "_call_llm", faux)
    monkeypatch.setattr(agent, "_get_rag_context", lambda *a, **k: "")
    monkeypatch.setattr(agent, "_log_interaction", lambda *a, **k: None)
    from app.services.llm_router_service import get_llm_router
    monkeypatch.setattr(get_llm_router(), "get_max_tokens_for_agent", lambda *a, **k: 1000)
    jeton = annulation.Jeton()
    marque = annulation.poser(jeton)
    try:
        agent.run({"mode": "spec", "input_content": json.dumps(_contexte_qa(30)), "execution_id": 1,
                   "project_id": 1})
    finally:
        annulation.retirer(marque)
    from app.services import elena_decoupe as ed
    attendus = 1 + -(-30 // ed.UCS_PAR_LOT)  # socle + lots (11/12 : 6 UC par lot)
    assert len(vus) == attendus and all(v is jeton for v in vus)


# ── C3 : un expert en échec est visible ───────────────────────────────────────

@pytest.fixture
def contexte(db_session):
    from app.models.agent import Agent
    from app.models.execution import Execution, ExecutionStatus
    from app.models.project import Project
    from app.models.user import User
    from app.services.agent_pk_resolver import reset_cache
    reset_cache()
    for nom in ("Sophie", "Olivia", "Emma", "Marcus", "Aisha", "Lucas", "Elena", "Jordan"):
        db_session.add(Agent(name=nom, description=f"Agent {nom}"))
    user = User(email="vauclerc-c@example.test", hashed_password="x", name="C", subscription_tier="team")
    db_session.add(user); db_session.commit()
    project = Project(user_id=user.id, name="Vauclerc C")
    db_session.add(project); db_session.commit()
    execution = Execution(project_id=project.id, user_id=user.id, selected_agents=[],
                          agent_execution_status={}, status=ExecutionStatus.RUNNING)
    db_session.add(execution); db_session.commit()
    return {"project": project, "execution": execution}


class _Arret(Exception):
    pass


@pytest.mark.asyncio
async def test_un_expert_en_echec_se_voit_dans_le_fil_le_statut_et_le_sds(db_session, contexte, monkeypatch):
    from app.models.project_conversation import ProjectConversation
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    rendu = {}

    async def _run(self, agent_id, mode=None, input_data=None, **kwargs):
        if agent_id == "qa":
            return {"success": False, "error": "Timeout (20 min)"}
        if agent_id == "research_analyst" and mode == "write_sds":
            return {"success": True, "output": {"content": {"raw_markdown": "# SDS\n"}, "metadata": {}}}
        return {"success": True, "output": {"content": {}, "metadata": {"tokens_used": 1}}}

    async def _export(self, project, agent_outputs, artifacts, execution_id, sds_markdown):
        rendu["md"] = sds_markdown
        raise _Arret()

    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent", _run)
    monkeypatch.setattr(PMOrchestratorServiceV2, "_generate_sds_document", _export)
    service = PMOrchestratorServiceV2(db_session)
    ex = contexte["execution"]
    results = {"execution_id": ex.id, "project_id": contexte["project"].id,
               "artifacts": {"WBS": {"content": {"phases": []}}}, "agent_outputs": {},
               "metrics": {"total_tokens": 0, "tokens_by_agent": {}, "execution_times": {}}}
    try:
        await service._execute_from_phase4(project=contexte["project"], execution=ex, execution_id=ex.id,
                                           project_id=contexte["project"].id, results=results,
                                           selected_agents=[])
    except Exception:
        pass
    db_session.refresh(ex)
    # statut : la dégradation est tracée (exposée par l'API)
    assert any(d["motif"] == "expert_failed" and "qa" in d["detail"] for d in ex.degraded or [])
    # fil : message dans le fil de Sophie et dans celui d'Elena
    msgs = db_session.query(ProjectConversation).filter(ProjectConversation.execution_id == ex.id).all()
    fils = {m.agent_id for m in msgs if "Elena" in (m.message or "") and "11" in (m.message or "")}
    assert len(fils) >= 2, f"messages : {[(m.agent_id, m.message) for m in msgs]}"
    # SDS : la couverture dit l'échec, pas « intervenu »
    md = rendu.get("md", "")
    assert md, "SDS non assemblé — test inopérant"
    ligne = [l for l in md.splitlines() if "Elena" in l]
    assert ligne and "échec" in ligne[0].lower() and "intervenu" not in ligne[0].lower(), ligne


@pytest.fixture
def exec196(db_session):
    from tests.f1_donnees import charger_exec196
    return charger_exec196(db_session)


def _sds():
    import sys
    from pathlib import Path
    outils = str(Path(__file__).resolve().parents[2] / "tools")
    if outils not in sys.path:
        sys.path.insert(0, outils)
    from build_sds import build_sds
    return build_sds(196)


def _section(html, ident):
    debut = html.index(f"<section id='{ident}'")
    fin = html.find("<section", debut + 10)
    return html[debut:fin if fin != -1 else len(html)]


def test_la_section_du_sds_dit_que_l_expert_a_echoue(exec196, db_session):
    from app.models.agent_deliverable import AgentDeliverable
    from app.models.execution import Execution
    ex = db_session.get(Execution, 196)
    sans = _section(_sds(), "sec-11")
    assert "non produite" not in sans.lower() and "a échoué" not in sans.lower(), "contrôle : sans échec, rien"
    ex.degraded = [{"motif": "expert_failed", "detail": "qa (Elena (QA)) : Timeout (20 min)", "at": "x"}]
    db_session.commit()
    # le livrable d'un passage précédent existe (1228) : il est rendu, avec l'avertissement
    sec11 = _section(_sds(), "sec-11")
    assert "a échoué" in sec11.lower() and "Timeout (20 min)" in sec11 and "non produite" not in sec11.lower()
    # aucun livrable : la section le dit
    db_session.query(AgentDeliverable).filter(AgentDeliverable.execution_id == 196,
                                              AgentDeliverable.deliverable_type == "qa_qa_specifications").delete()
    db_session.commit()
    sec11 = _section(_sds(), "sec-11")
    assert "non produite" in sec11.lower() and "Timeout (20 min)" in sec11


def test_une_section_vide_sans_echec_trace_le_dit_aussi(exec196, db_session):
    """Règle 6 : une section d'expert vide n'est jamais muette, même sans cause connue."""
    from app.models.agent_deliverable import AgentDeliverable
    db_session.query(AgentDeliverable).filter(AgentDeliverable.execution_id == 196,
                                              AgentDeliverable.deliverable_type == "devops_devops_specifications").delete()
    db_session.commit()
    assert "non produite" in _section(_sds(), "sec-12").lower()


def test_en_parallele_un_lot_tronque_empeche_les_lots_en_attente(monkeypatch):
    """Lots en parallèle : après une troncature, aucun lot en attente ne démarre (il serait payé
    puis jeté) ; seuls ceux déjà partis se terminent."""
    from agents.roles import salesforce_qa_tester as module
    from agents.roles.salesforce_qa_tester import QATesterAgent
    from app.services import elena_decoupe as ed, troncature
    monkeypatch.setenv("DH_ELENA_LOTS_CONCURRENCE", "3")
    agent = QATesterAgent()
    base = _faux_llm_elena({})
    appels, apres_arret, coupe_finale = [], [], threading.Event()
    lot_1 = {ed._id(u) for u in ed.decouper_ucs(_contexte_qa(95)["use_cases"])[0]}

    # S10 (23/12/2026) : « après la coupure » était daté dans le faux, avant que l'agent n'ait pu
    # poser son arrêt ; un lot parti dans cet intervalle, légitime, faisait échouer le test. Ordre
    # imposé : le lot 1 attend que les deux autres fils soient occupés, et ceux-ci ne rendent la
    # main qu'une fois l'arrêt posé par l'agent. Tout lot parti ensuite est donc une vraie faute.
    arret_pose, deux_autres, verrou, autres_partis = threading.Event(), threading.Event(), threading.Lock(), []

    class _Evenement(threading.Event):
        def set(self):
            super().set()
            arret_pose.set()

    class _Fils:
        Event = _Evenement

        def __getattr__(self, nom):
            return getattr(threading, nom)
    monkeypatch.setattr(module, "threading", _Fils())

    def faux(prompt, *a, **k):
        appels.append(prompt)
        if arret_pose.is_set():
            apres_arret.append(prompt)
        ids = set(re.findall(r"`([^`]+)`", prompt.split(ed.MARQUEUR_UCS, 1)[1].split(ed.MARQUEUR_FIN, 1)[0])) \
            if ed.MARQUEUR_UCS in prompt else set()
        if ids and not ids & lot_1:
            with verrou:
                autres_partis.append(prompt)
                if len(autres_partis) == 2:
                    deux_autres.set()
            assert arret_pose.wait(15), "l'agent n'a jamais posé l'arrêt"
        if ed.MARQUEUR_UCS in prompt and "`UC-001-01`" in prompt:      # lot 1 : coupé
            assert deux_autres.wait(15), "les deux autres fils ne sont pas partis"
            if re.findall(r"`([^`]+)`", prompt.split(ed.MARQUEUR_UCS, 1)[1].split(ed.MARQUEUR_FIN, 1)[0]) == ["UC-001-01"]:
                coupe_finale.set()   # UC seul encore coupé : la coupure définitive
            troncature.signaler({"agent_type": "qa", "max_tokens": 1000, "stop_reason": "max_tokens"})
            return '{"test_cases": [', 1, 1, "faux", "faux"
        return base(prompt, *a, **k)                                    # autres : 50 ms
    monkeypatch.setattr(agent, "_call_llm", faux)
    monkeypatch.setattr(agent, "_get_rag_context", lambda *a, **k: "")
    monkeypatch.setattr(agent, "_log_interaction", lambda *a, **k: None)
    from app.services.llm_router_service import get_llm_router
    monkeypatch.setattr(get_llm_router(), "get_max_tokens_for_agent", lambda *a, **k: 1000)
    with troncature.registre():
        sortie = agent.run({"mode": "spec", "input_content": json.dumps(_contexte_qa(95)),
                            "execution_id": 1, "project_id": 1})
    assert sortie["success"] is False and "limite de sortie" in sortie["error"]
    # Mission plateforme Fontanel (16/12/2026, §6) : une coupure d'un lot de plusieurs UC n'est plus
    # un arrêt (redécoupe) ; les autres lots continuent pendant ce temps. L'ancienne borne
    # « 1 + 3 appels » ne vaut donc plus. La propriété visée reste : après la coupure DÉFINITIVE
    # (UC-001-01 seul), aucun lot en attente ne démarre — hors la moitié sœur, partie avec elle.
    assert coupe_finale.is_set() and "UC-001-01" in sortie["error"], sortie["error"]
    assert arret_pose.is_set() and len(autres_partis) >= 2, "le scénario n'a pas eu lieu"
    autres = [p for p in apres_arret if ed.MARQUEUR_UCS in p and not lot_1 & set(
        re.findall(r"`([^`]+)`", p.split(ed.MARQUEUR_UCS, 1)[1].split(ed.MARQUEUR_FIN, 1)[0]))]
    assert autres == [], f"{len(autres)} lot(s) démarré(s) après la coupure définitive"
