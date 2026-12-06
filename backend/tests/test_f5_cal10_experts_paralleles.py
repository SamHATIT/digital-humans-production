"""Mission F5 — CAL-10 : les experts de la phase 4 (Elena, Jordan, Aisha, Lucas) en parallèle, sous un
plafond de concurrence configurable, avec un échec isolé par expert.

Mesuré le 05/12 :
- `PARALLEL_MODE["sds_experts"]` vaut False depuis `555bb2f` (13/06 : « Event loop is closed »,
  client async partagé entre les boucles des threads). La cause a été corrigée le 15/11 (`62d7166`,
  un client async par boucle d'événements), mais le mode série est resté ;
- sur l'exécution 196 (Anthropic), la phase 4 a duré environ 16 min en série (17:28 → 17:44) ;
- le mode parallèle n'avait aucun plafond : quatre appels simultanés, quel que soit le fournisseur.
"""
import asyncio
import time
from unittest.mock import MagicMock

import pytest

from app.services import pm_orchestrator_service_v2 as orch

EXPERTS = ["data", "trainer", "qa", "devops"]


def _service(monkeypatch, comportement, traces=None, sauves=None, progres=None):
    service = orch.PMOrchestratorServiceV2(MagicMock())
    monkeypatch.setattr(service, "decide_sds_experts",
                        lambda execution, artifacts_source=None: {"selected": list(EXPERTS),
                                                                  "excluded": {}})
    monkeypatch.setattr(service, "_get_use_cases", lambda *a, **k: [])
    monkeypatch.setattr(service, "_update_progress",
                        lambda ex, agent, etat, *a, **k: (progres if progres is not None else []).append((agent, etat)))
    monkeypatch.setattr(service, "_tracer_degradation",
                        lambda eid, motif, detail: (traces if traces is not None else []).append((motif, detail)))
    monkeypatch.setattr(service, "_save_deliverable",
                        lambda eid, agent, typ, out: (sauves if sauves is not None else []).append(agent))
    monkeypatch.setattr(orch, "ExecutionStateMachine", MagicMock())
    monkeypatch.setattr(service, "_run_agent", comportement)

    class _Arret(Exception):
        pass

    # Arrêt juste après la phase 4 : le checkpoint `phase4_experts` suit le traitement des résultats.
    def _checkpoint(execution, phase):
        if phase == "phase4_experts":
            raise _Arret()
    monkeypatch.setattr(service, "_save_checkpoint", _checkpoint)
    return service, _Arret


def _lancer(service, arret):
    projet = MagicMock(); projet.name = "P"; projet.description = ""
    resultats = {"artifacts": {}, "agent_outputs": {},
                 "metrics": {"tokens_by_agent": {}, "total_tokens": 0}}
    debut = time.monotonic()
    with pytest.raises(arret):
        asyncio.run(service._execute_from_phase4(projet, MagicMock(), 196, 135, resultats, []))
    return time.monotonic() - debut


def _agent_mesure(duree, etat):
    async def _run(agent_id, input_data, execution_id, project_id, mode=None):
        etat["en_cours"] += 1
        etat["max"] = max(etat["max"], etat["en_cours"])
        await asyncio.sleep(duree)
        etat["en_cours"] -= 1
        return {"success": True, "output": {"content": {}, "metadata": {"tokens_used": 1}}}
    return _run


@pytest.mark.parametrize("plafond, max_attendu", [("4", 4), ("2", 2), ("1", 1)])
def test_les_experts_tournent_sous_le_plafond(monkeypatch, plafond, max_attendu):
    monkeypatch.setenv("DH_EXPERTS_CONCURRENCE", plafond)
    etat = {"en_cours": 0, "max": 0}
    service, arret = _service(monkeypatch, _agent_mesure(0.3, etat))
    duree = _lancer(service, arret)
    assert etat["max"] == max_attendu, f"plafond {plafond} : {etat['max']} experts simultanés"
    if max_attendu == 4:
        assert duree < 0.9, f"quatre experts de 0,3 s en {duree:.2f} s : ils ne sont pas parallèles"


def test_le_plafond_par_defaut_est_quatre(monkeypatch):
    monkeypatch.delenv("DH_EXPERTS_CONCURRENCE", raising=False)
    assert orch.concurrence_experts() == 4


@pytest.mark.parametrize("valeur", ["beaucoup", "0", "-1"])
def test_un_plafond_illisible_est_refuse(monkeypatch, valeur):
    monkeypatch.setenv("DH_EXPERTS_CONCURRENCE", valeur)
    with pytest.raises(ValueError):
        orch.concurrence_experts()


def test_un_expert_en_echec_ne_fait_pas_tomber_les_autres_et_il_est_dit(monkeypatch):
    monkeypatch.setenv("DH_EXPERTS_CONCURRENCE", "4")
    traces, sauves, progres = [], [], []

    async def _run(agent_id, input_data, execution_id, project_id, mode=None):
        await asyncio.sleep(0.05)
        if agent_id == "qa":
            raise RuntimeError("fournisseur injoignable")
        if agent_id == "data":
            return {"success": False, "error": "JSON illisible"}
        return {"success": True, "output": {"content": {}, "metadata": {"tokens_used": 1}}}

    service, arret = _service(monkeypatch, _run, traces, sauves, progres)
    _lancer(service, arret)
    assert sorted(sauves) == ["devops", "trainer"], f"livrables sauvés : {sauves}"
    motifs = [d for m, d in traces if m == "expert_failed"]
    assert any(d.startswith("qa ") and "fournisseur injoignable" in d for d in motifs), motifs
    assert any(d.startswith("data ") and "JSON illisible" in d for d in motifs), motifs
    assert ("qa", "failed") in progres and ("data", "failed") in progres


def test_apres_une_troncature_aucun_expert_en_attente_ne_demarre(monkeypatch):
    """Rejeu Bolt du 06/12 (plafond 1) : Elena tronquée à 64 000 jetons, puis Jordan lancé quand même.
    Son travail était payé puis jeté, puisque la troncature arrête la phase (F1.1). L'ancien code
    série s'arrêtait au premier expert tronqué : un expert en attente ne doit plus démarrer."""
    from app.services import troncature
    monkeypatch.setenv("DH_EXPERTS_CONCURRENCE", "1")
    lances = []

    async def _run(agent_id, input_data, execution_id, project_id, mode=None):
        lances.append(agent_id)
        await asyncio.sleep(0.01)
        if len(lances) == 1:
            raise troncature.SortieTronqueeError("coupé", [{"max_tokens": 64000}])
        return {"success": True, "output": {"content": {}, "metadata": {"tokens_used": 1}}}

    service, _ = _service(monkeypatch, _run)
    projet = MagicMock(); projet.name = "P"; projet.description = ""
    resultats = {"artifacts": {}, "agent_outputs": {}, "metrics": {"tokens_by_agent": {}, "total_tokens": 0}}
    with pytest.raises(troncature.SortieTronqueeError):
        asyncio.run(service._execute_from_phase4(projet, MagicMock(), 196, 135, resultats, []))
    assert len(lances) == 1, f"experts lancés après la troncature : {lances[1:]}"
