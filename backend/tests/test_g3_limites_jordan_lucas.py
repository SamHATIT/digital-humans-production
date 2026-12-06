"""
Mission G / G3 — décision 4 de Sam : relever les limites de sortie de Jordan et de Lucas, « à
la même source que les autres limites si possible » (le bloc `max_tokens` de llm_routing.yaml).

État trouvé : F1 (05/12) les avait déjà portées à 64 000, mais EN DUR dans le code
(salesforce_devops.py, salesforce_trainer.py). Le test exige qu'elles viennent du YAML : une
valeur changée dans la configuration doit arriver à l'appel, sans toucher au code.
"""
from __future__ import annotations

import json

import pytest

from app.services.llm_router_service import get_llm_router


@pytest.fixture
def limite(monkeypatch):
    routeur = get_llm_router()
    par_agent = routeur.config.setdefault("max_tokens", {}).setdefault("par_agent", {})

    def poser(agent, valeur):
        monkeypatch.setitem(par_agent, agent, valeur)
    return poser


def _capturer(agent, monkeypatch):
    vus = []

    def faux(prompt, *a, **kw):
        vus.append(kw.get("max_tokens"))
        return json.dumps({"ok": True}), 10, 5, "faux", "faux"
    monkeypatch.setattr(agent, "_call_llm", faux)
    monkeypatch.setattr(agent, "_get_rag_context", lambda *a, **k: "")
    return vus


def test_la_limite_de_jordan_vient_du_yaml(limite, monkeypatch):
    from agents.roles.salesforce_devops import DevOpsAgent
    limite("devops", 12345)
    agent = DevOpsAgent()
    vus = _capturer(agent, monkeypatch)
    agent.run({"mode": "spec", "input_content": json.dumps({"project": {"name": "x"}}),
               "execution_id": 1, "project_id": 1})
    assert vus == [12345]


def test_la_limite_de_lucas_vient_du_yaml(limite, monkeypatch):
    from agents.roles.salesforce_trainer import TrainerAgent
    limite("trainer", 23456)
    agent = TrainerAgent()
    vus = _capturer(agent, monkeypatch)
    agent.run({"mode": "sds_strategy", "input_content": json.dumps({"project": {"name": "x"}}),
               "execution_id": 1, "project_id": 1})
    assert vus == [23456]


def test_valeurs_du_yaml_au_moins_la_sortie_mesuree_de_jordan():
    """F1 (rejeu Sonnet de 196) : Jordan a produit 50 933 jetons. Une limite plus basse
    recréerait la troncature que la décision 4 voulait supprimer."""
    r = get_llm_router()
    assert r.get_max_tokens_for_agent("devops") >= 50933
    assert r.get_max_tokens_for_agent("trainer") >= 32000
