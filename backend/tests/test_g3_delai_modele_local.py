"""
Mission G / G3 — aucun délai dépassé sur Bolt.

Constat F1 : Elena (QA) sur Bolt, 600,7 s puis « délai dépassé » ; le délai de 600 s du bloc
`gpu_local` vaut pour tous les modèles locaux, et `complete_sync` coupe aussi à 600 s, quel
que soit le délai du fournisseur. Bolt sort ~42 jetons/s : 32 000 jetons demandent ~760 s.
Correctif attendu : délai par modèle (`timeout_seconds` sous le modèle, dans le YAML), et
l'attente de `complete_sync` dérivée des délais déclarés, pas une constante.
"""
from __future__ import annotations

import yaml
from pathlib import Path

from app.services.llm_router_service import LLMRouterService

CONF = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "llm_routing.yaml").read_text())


def test_bolt_a_son_propre_delai_tire_du_yaml():
    attendu = CONF["providers"]["gpu_local"]["models"]["nemotron"]["timeout_seconds"]
    assert attendu >= 32000 / 30, "le délai doit couvrir 32 000 jetons à 30 jetons/s"
    r = LLMRouterService(profile="cloud")
    assert r.providers["gpu_nemotron"]["timeout"] == attendu
    # Contrôle : un modèle sans délai propre garde celui du bloc.
    sans = [n for n, m in CONF["providers"]["gpu_local"]["models"].items() if "timeout_seconds" not in m]
    assert sans and r.providers[f"gpu_{sans[0]}"]["timeout"] == CONF["providers"]["gpu_local"]["timeout_seconds"]


def test_l_attente_synchrone_couvre_le_plus_long_delai_declare():
    r = LLMRouterService(profile="cloud")
    plus_long = max(p.get("timeout") or 0 for p in r.providers.values())
    assert r.attente_synchrone_s() > plus_long
