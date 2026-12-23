"""Agent fantôme du fil (« Unknown agent ») — livrable de lecture de l'org (exécutions 202 et 203).

Constat (dh_ui_db, lecture seule, 23/12/2026) : livrable 1308 de la 203, `system_salesforce_metadata`,
`agent_id` NULL. Cause : `_get_salesforce_metadata` l'enregistre au nom de « system », clé absente du
registre des agents ; `resolve_agent_pk` laisse alors `agent_id` NULL et le fil affiche « Unknown agent ».
Correctif : le livrable est enregistré au nom de Marcus (`architect`), qui fait l'analyse de l'existant et
signe « Existing-org analysis delivered » dans le fil. Le lecteur (`like '%salesforce_metadata'`) le
retrouve comme avant.
"""
from __future__ import annotations

from app.services import agents_registry
from tests.test_etat_des_lieux_oauth import _FauxSf, _etat_des_lieux, _orchestrateur, org_b  # noqa: F401
from tests.test_oauth_mydomain import dns  # noqa: F401


def test_le_livrable_de_lecture_de_l_org_est_attribue_a_marcus(org_b):
    sf = _FauxSf()
    moi, sauves = _orchestrateur(sf)
    r = _etat_des_lieux(moi, org_b.projet)
    assert r["success"] is True, r
    (livrable,) = sauves
    assert agents_registry.try_resolve_agent_id(livrable["agent_id"]) == \
        agents_registry.try_resolve_agent_id("architect") is not None
    assert f"{livrable['agent_id']}_{livrable['deliverable_type']}".endswith("salesforce_metadata")


def test_controle_negatif_system_n_est_pas_un_agent():
    """La cause : « system » ne se résout pas — c'est ce qui laissait agent_id à NULL."""
    assert agents_registry.try_resolve_agent_id("system") is None
