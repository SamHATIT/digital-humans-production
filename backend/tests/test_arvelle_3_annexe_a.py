"""Correctifs Arvelle (14/12/2026), point 3 — l'annexe A ne réintroduit plus un modèle abandonné.

Défaut (exécution 199, livrable 1270) : la phase 5 faisait rédiger par le modèle (4 appels
`sds_uc_batch`, 2 sur Opus, 2 sur Sonnet) les spécifications des cas d'usage à partir des UC
d'Olivia, écrits AVANT la consolidation de l'architecture, et les ajoutait après « Fin de la
spécification » en « Annexe A ». Le SDS portait alors deux modèles : Rental__c, Vehicle__c,
Maintenance__c, Asset, ServiceContract, WorkOrder (annexe) contre Contrat_Location__c,
Vehicule__c, Intervention__c (architecture). `Bypass_Statut_Loue` et `ReservationOverlapService`
ne figurent que dans l'annexe et dans AUCUNE table de correspondance AD-xx : un alignement par les
tables laissait des noms abandonnés. Correctif retenu : l'annexe n'est plus produite (ni appel, ni
ajout). Les UC restent indexés en 3.1 et tracés vers l'architecture en 6.11.
"""
from __future__ import annotations

import pytest

from tests.test_fusion_atelier_studio import _phase5_resume  # noqa: F401
from tests.test_vague3_selection_phase4 import _artefacts_sans_migration, contexte  # noqa: F401


@pytest.mark.asyncio
async def test_phase5_ne_produit_plus_l_annexe_a(db_session, contexte, monkeypatch):
    from app.services import pm_orchestrator_service_v2 as orch
    from app.services import porte_qualite_sds
    appels = []

    async def _section3(**kw):
        appels.append(kw)
        return {"content": "## UC-001-01 Rental__c\n", "tokens_used": 10, "batch_count": 2}

    ucs = [{"id": f"UC-{i:03d}-01", "title": f"UC {i}", "parent_br": "BR-001"}
           for i in range(1, orch.UC_BATCH_SIZE + 6)]
    monkeypatch.setattr(orch, "generate_uc_section_batched", _section3)
    monkeypatch.setattr(orch.PMOrchestratorServiceV2, "_get_use_cases", lambda self, e, limit=None: ucs)
    monkeypatch.setenv("DH_PORTE_QUALITE", "off")
    assert porte_qualite_sds.active() is False

    resume = await _phase5_resume(db_session, contexte, monkeypatch)

    assert appels == [], "la section 3 est encore rédigée par le modèle pour une annexe"
    assert resume["has_annexe"] is False
    from app.models.agent_deliverable import AgentDeliverable
    db_session.expire_all()
    sds = (db_session.query(AgentDeliverable)
           .filter(AgentDeliverable.execution_id == contexte["execution"].id,
                   AgentDeliverable.deliverable_type.like("%sds_document")).one())
    contenu = sds.content if isinstance(sds.content, dict) else __import__("json").loads(sds.content)
    final = contenu["content"]["sds_markdown_final"]
    assert "Annexe A" not in final and "Rental__c" not in final
    assert contenu["content"]["annexe_a_presente"] is False
