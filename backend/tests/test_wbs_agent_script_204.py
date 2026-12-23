"""WBS de la 204 sans construction de l'agent (23/12/2026).

Constat (dh_ui_db, lecture seule) : WBS de l'exécution 204, 182 tâches, aucune pour construire l'agent
Agentforce (bundle Agent Script, sous-agents, jeu d'évaluation) ; le juge de qualité le relève
(« le WBS oublie la construction de l'agent »). Cause : Marcus, sur Winter '27, rend l'agent sous
`automation_design.agents` (vocabulaire Agent Script : `subagents`) et ses métadonnées dans une liste typée
`automation_design.metadata_components` (`AiAuthoringBundle`, `AiEvaluationDefinition`) ; `SPECS_ELEMENTS`
ne lit aucun de ces chemins → 0 élément Agentforce, pas de lot Agentforce, contrôle de complétude muet.
Même famille de défaut que la 199 (14/12 : `agentforce_agents`).

Correctif : agents et sous-agents lus à ces chemins ; tout composant typé IA (AiAuthoringBundle,
AiEvaluationDefinition, GenAi*), où qu'il soit dans la conception, est inventorié ; ces sections vont au
lot Agentforce ; les composants non IA de `metadata_components` restent avec l'automatisation.
Fixture : conception 1330 de la 204 (Clos des Treilles).
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from app.services import wbs_decoupe as wd

FIXTURE = Path(__file__).parent / "fixtures" / "clos_treilles_conception204.json.gz"
SOUS_AGENTS = ["aiguillage", "verification_identite", "suivi_commandes", "stock_cuvees", "quota_allocation",
               "refus_et_orientation"]


@pytest.fixture(scope="module")
def conception():
    with gzip.open(FIXTURE, "rt", encoding="utf-8") as f:
        return json.load(f)["architecture"]


def test_l_agent_et_ses_metadonnees_sont_inventories(conception):
    af = wd.inventaire(conception)["agentforce"]
    assert "Agent_Clients_Pro" in af                    # l'agent (et son AiAuthoringBundle, même nom)
    assert "Tests_Agent_Clients_Pro" in af              # AiEvaluationDefinition
    assert all(s in af for s in SOUS_AGENTS), af


def test_un_lot_agentforce_porte_l_agent_et_son_bundle(conception):
    lots = wd.decouper(conception, [])
    af = [l for l in lots if l["groupe"] == "agentforce"]
    assert af, [l["groupe"] for l in lots]
    noms = {n for l in af for _c, n in l["elements"]}
    assert {"Agent_Clients_Pro", "Tests_Agent_Clients_Pro"} <= noms
    ctx = json.dumps([l["contexte"] for l in af], ensure_ascii=False)
    assert '"subagents"' in ctx and "AiAuthoringBundle" in ctx and "Agent_Clients_Pro.agent" in ctx


def test_les_composants_non_ia_restent_avec_l_automatisation(conception):
    lots = wd.decouper(conception, [])
    af = json.dumps([l["contexte"] for l in lots if l["groupe"] == "agentforce"], ensure_ascii=False)
    auto = json.dumps([l["contexte"] for l in lots if l["groupe"] == "automatisation"], ensure_ascii=False)
    assert "Doublon_Compte_Professionnel" not in af and "Doublon_Compte_Professionnel" in auto


def test_le_wbs_de_la_204_aurait_ete_declare_incomplet(conception):
    """Le WBS réellement produit (182 tâches) ne nomme ni le bundle ni l'évaluation : manque déclaré."""
    wbs = {"phases": [{"tasks": [{"id": "TASK-022", "title": "Créer l'utilisateur de l'agent et le permission set PS_Agent_Consultation"},
                                 {"id": "TASK-041", "title": "Créer la classe Apex invocable ConsultationClientService"}]}]}
    manque = wd.elements_manquants(wbs, wd.inventaire(conception))
    assert "Agent_Clients_Pro" in manque.get("agentforce", [])


def test_controle_negatif_un_type_non_ia_n_est_pas_agentforce():
    conc = {"automation_design": {"metadata_components": [
        {"type": "DuplicateRule", "api_name": "Account.Doublon"},
        {"type": "GenAiFunction", "api_name": "Fn_Stock"}]}}
    assert wd.inventaire(conc)["agentforce"] == ["Fn_Stock"]


def test_controle_negatif_composant_ia_ailleurs_dans_la_conception_est_vu():
    """Une forme future (composant typé IA hors des chemins connus) est inventoriée quand même."""
    conc = {"integration_points": {"x": [{"type": "AiAuthoringBundle", "api_name": "Agent_X"}]}}
    assert wd.inventaire(conc)["agentforce"] == ["Agent_X"]
