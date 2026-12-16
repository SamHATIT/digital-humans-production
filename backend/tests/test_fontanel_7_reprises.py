"""§7 mission plateforme Fontanel (16/12/2026) — reprises : `retry-info` et conception en échec.

Repris du rapport WBS reprise (§ « Ouvert ») :

1. `GET /execute/{id}/retry-info` calculait son `resume_point` à part (`phase2` si Sophie avait
   fini, sinon `phase1`) : sur l'état de l'exécution 200 il annonçait `phase1` quand `/retry`
   enfile `phase3_5`. Attendu : le même point que `/retry` (une seule fonction,
   `point_de_reprise_execution`), un checkpoint inconnu dit comme tel (pas de point deviné).

2. En reprise `phase3`, une conception de Marcus en échec (« Solution Design failed ») laissait la
   course continuer jusqu'aux experts et au SDS sans conception (repli silencieux, règle 6).
   Attendu : l'exécution s'arrête en échec nommé (`ConceptionNonProduiteError`), sans appeler ni
   Emma (couverture), ni les écarts, ni le WBS, ni les experts.

Montage : l'état de la 200 (`tests/test_wbs_reprise_2_point_wbs.py`), aucun appel LLM.
"""
from __future__ import annotations

import pytest

from app.services import pm_orchestrator_service_v2 as orch
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
from tests.test_wbs_reprise_1_exec200 import r200  # noqa: F401
from tests.test_wbs_reprise_2_point_wbs import (  # noqa: F401
    _sans_approbation, client_de, enfiles, etat_200,
)


# ── 1. retry-info donne le point de /retry ──────────────────────────────────

def _info(client_de, e):
    r = client_de.get(f"/api/pm-orchestrator/execute/{e.id}/retry-info")
    assert r.status_code == 200, r.text
    return r.json()


def _retry(client_de, e, enfiles):
    r = client_de.post(f"/api/pm-orchestrator/execute/{e.id}/retry", json={})
    assert r.status_code == 202, r.text
    return enfiles[-1]["kwargs"]["resume_from"]


def test_retry_info_etat_200_annonce_le_wbs_comme_retry(etat_200, enfiles, client_de):
    e = etat_200["execution"]
    info = _info(client_de, e)
    assert info["resume_point"] == "phase3_5", info
    assert _retry(client_de, e, enfiles) == info["resume_point"]


def test_retry_info_controle_negatif_sans_approbation_phase3(etat_200, enfiles, client_de):
    _sans_approbation(etat_200)
    e = etat_200["execution"]
    info = _info(client_de, e)
    assert info["resume_point"] == "phase3", info
    assert _retry(client_de, e, enfiles) == "phase3"


def test_retry_info_suit_le_checkpoint_pas_le_statut_par_agent(etat_200, enfiles, client_de):
    """Sophie finie dans le statut par agent : l'ancien calcul disait `phase2` ; le checkpoint
    `phase2_5_emma` dit `phase3`, comme /retry."""
    db, e = etat_200["db"], etat_200["execution"]
    e.agent_execution_status = {"pm": {"state": "completed"}, "ba": {"state": "completed"}}
    e.last_completed_phase = "phase2_5_emma"
    db.commit()
    info = _info(client_de, e)
    assert info["resume_point"] == _retry(client_de, e, enfiles), info


def test_retry_info_checkpoint_inconnu_dit_le_refus(etat_200, enfiles, client_de):
    db, e = etat_200["db"], etat_200["execution"]
    e.last_completed_phase = "phase3_wbs_inconnu"
    db.commit()
    info = _info(client_de, e)
    assert info["resume_point"] is None and info["can_retry"] is False, info
    assert "phase3_wbs_inconnu" in info["resume_refusal"]
    r = client_de.post(f"/api/pm-orchestrator/execute/{e.id}/retry", json={})
    assert r.status_code == 409 and enfiles == []


# ── 2. Conception en échec en reprise phase3 → échec nommé ──────────────────

@pytest.fixture
def conception_en_echec(monkeypatch):
    """Faux `_run_agent` : la conception de Marcus échoue (ou réussit si demandé) ; tout autre
    appel est consigné et rendu en échec explicite."""
    etat = {"design_ok": False, "appels": []}

    async def _faux(self, agent_id, mode=None, input_data=None, execution_id=None, project_id=None, **kw):
        etat["appels"].append((agent_id, mode))
        if (agent_id, mode) == ("architect", "design"):
            if etat["design_ok"]:
                return {"success": True, "output": {"content": {"data_model": {"objects": [1]}},
                                                    "metadata": {"tokens_used": 1}}}
            return {"success": False, "error": "panne de conception (test)"}
        return {"success": False, "error": f"arrêt du test : {agent_id}/{mode}"}

    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent", _faux)
    return etat


async def _reprendre_phase3(ctx):
    db, e = ctx["db"], ctx["execution"]
    _sans_approbation(ctx)
    return await PMOrchestratorServiceV2(db).execute_workflow(
        execution_id=e.id, project_id=ctx["project"].id, selected_agents=e.selected_agents,
        resume_from="phase3")


@pytest.mark.asyncio
async def test_conception_en_echec_arrete_la_reprise_phase3(etat_200, conception_en_echec):
    res = await _reprendre_phase3(etat_200)
    appels = conception_en_echec["appels"]
    assert res.get("success") is False, res
    assert "ConceptionNonProduiteError" in str(res.get("error")) or "Conception" in str(res.get("error")), res
    assert "panne de conception (test)" in str(res.get("error")), res
    # Rien après la conception : ni couverture, ni écarts, ni WBS, ni experts, ni SDS.
    assert set(appels) <= {("architect", "design"), ("architect", "as_is")}, appels
    db, e = etat_200["db"], etat_200["execution"]
    db.refresh(e)
    assert e.status == orch.ExecutionStatus.FAILED
    o = orch.ORDRE_CHECKPOINTS
    assert o.index(e.last_completed_phase) < o.index("phase3_wbs"), e.last_completed_phase


@pytest.mark.asyncio
async def test_controle_negatif_conception_reussie_la_course_continue(etat_200, conception_en_echec):
    conception_en_echec["design_ok"] = True
    await _reprendre_phase3(etat_200)
    appels = conception_en_echec["appels"]
    assert ("architect", "design") in appels
    # Après la conception, la course passe à la couverture d'Emma (ou au-delà).
    apres = appels[appels.index(("architect", "design")) + 1:]
    assert any(a != "architect" or m != "design" for a, m in apres), appels
