"""Relancer un SDS terminé à partir du WBS (demande de Sam du 23/12/2026).

Défaut : exécution 204 (Clos des Treilles), SDS terminé (`sds_complete`, checkpoint `phase6_export`).
Le WBS avait oublié la construction de l'agent Agent Script (corrigé le 23/12, dc962d6). Pour
refaire le WBS, les experts et le SDS sans refaire Sophie, Olivia, Emma ni la conception de Marcus,
le studio n'avait aucun chemin : « Rejouer l'acte » et `/retry` n'acceptent que FAILED / CANCELLED,
`/resume` les portes et FAILED, et `reprise_wbs_possible` refuse le checkpoint `phase6_export`.

Correctif : `POST /execute/{id}/relancer-wbs`. Seule une exécution SDS terminée, sans BUILD, dont la
conception en vigueur a une analyse d'écarts postérieure, se relance ; l'état passe `sds_complete →
queued` (transition tracée), le checkpoint revient à `phase3_4_gap`, puis la reprise `phase3_5`
existante (16/12) part : WBS de Marcus, experts, SDS.
"""
from __future__ import annotations

import pytest

from app.models.agent_deliverable import AgentDeliverable
from app.services import pm_orchestrator_service_v2 as orch
from tests.test_wbs_reprise_1_exec200 import r200  # noqa: F401
from tests.test_wbs_reprise_2_point_wbs import (  # noqa: F401
    _reprendre, agents_comptes, client_de, enfiles, etat_200,
)


@pytest.fixture
def sds_termine(etat_200):  # noqa: F811
    """L'état 200, mené au bout : SDS terminé et exporté, comme la 204."""
    from app.models.execution import ExecutionStatus
    e = etat_200["execution"]
    e.status = ExecutionStatus.COMPLETED
    e.execution_state = "sds_complete"
    e.last_completed_phase = "phase6_export"
    etat_200["db"].commit()
    return etat_200


def _relancer(ctx, client):
    return client.post(f"/api/pm-orchestrator/execute/{ctx['execution'].id}/relancer-wbs", json={})


def test_un_sds_termine_peut_repartir_du_wbs(sds_termine):
    possible, raison = orch.relance_wbs_possible(sds_termine["db"], sds_termine["execution"])
    assert possible, raison


def test_la_route_relance_au_wbs(sds_termine, enfiles, client_de):  # noqa: F811
    r = _relancer(sds_termine, client_de)
    assert r.status_code == 202, r.text
    assert [c["name"] for c in enfiles] == ["execute_sds_task"]
    assert enfiles[0]["kwargs"]["resume_from"] == "phase3_5"
    db, e = sds_termine["db"], sds_termine["execution"]
    db.refresh(e)
    assert e.execution_state == "queued"
    assert e.last_completed_phase == "phase3_4_gap"
    dernier = e.state_history[-1]
    assert (dernier["from"], dernier["to"]) == ("sds_complete", "queued")
    assert dernier["metadata"]["relance"] == "wbs" and dernier["metadata"]["checkpoint_avant"] == "phase6_export"
    # le worker acceptera la reprise au WBS sur cet état
    assert orch.reprise_wbs_possible(db, e)[0]


@pytest.mark.asyncio
async def test_apres_la_relance_seuls_le_wbs_puis_les_experts_partent(sds_termine, enfiles, client_de,  # noqa: F811
                                                                      agents_comptes):
    assert _relancer(sds_termine, client_de).status_code == 202
    await _reprendre(sds_termine, enfiles[0]["kwargs"]["resume_from"])
    agents = agents_comptes["agents"]
    assert agents[0] == ("architect", "wbs"), agents
    assert agents[-1] == ("research_analyst", "write_sds"), agents
    assert all(a not in ("pm", "ba", "research_analyst", "architect") for a, _m in agents[1:-1]), agents
    assert {t for _a, t in agents_comptes["llm"]} == {"wbs"}


def test_une_double_relance_est_refusee(sds_termine, enfiles, client_de):  # noqa: F811
    assert _relancer(sds_termine, client_de).status_code == 202
    r = _relancer(sds_termine, client_de)
    assert r.status_code == 409, r.text
    assert len(enfiles) == 1


@pytest.mark.parametrize("etat", ["waiting_build_validation", "build_complete", "sds_phase4_running",
                                  "waiting_sds_validation", "failed"])
def test_controle_negatif_hors_sds_termine_rien_ne_change(sds_termine, enfiles, client_de, etat):  # noqa: F811
    db, e = sds_termine["db"], sds_termine["execution"]
    e.execution_state = etat
    db.commit()
    r = _relancer(sds_termine, client_de)
    assert r.status_code == 409, r.text
    assert "Relance au WBS refusée" in r.json()["detail"]
    assert enfiles == []
    db.refresh(e)
    assert e.execution_state == etat and e.last_completed_phase == "phase6_export"


def test_controle_negatif_sans_ecarts_sur_la_conception_en_vigueur(sds_termine, enfiles, client_de):  # noqa: F811
    db, e = sds_termine["db"], sds_termine["execution"]
    db.query(AgentDeliverable).filter(AgentDeliverable.execution_id == e.id,
                                      AgentDeliverable.deliverable_type == "architect_gap_analysis").delete()
    db.commit()
    r = _relancer(sds_termine, client_de)
    assert r.status_code == 409, r.text
    assert "écarts" in r.json()["detail"] or "ecarts" in r.json()["detail"]
    assert enfiles == []
    db.refresh(e)
    assert e.execution_state == "sds_complete" and e.last_completed_phase == "phase6_export"
