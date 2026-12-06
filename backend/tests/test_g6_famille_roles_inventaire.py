"""G6 — famille du modèle venant du routeur, libellés des rôles depuis agents_registry.yaml,
inventaire des modèles au démarrage avec alerte admin et sans bascule, tarifs à jour."""
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml

RACINE = Path(__file__).resolve().parents[1]
FRONT = RACINE.parent / "frontend"


# ── Famille du modèle : une seule source, le routeur (llm_routing.yaml) ──────────────
@pytest.mark.parametrize("model_id, attendu", [
    ("claude-opus-5-5", {"fr": "Opus", "en": "Opus"}),
    ("claude-sonnet-5-5", {"fr": "Sonnet", "en": "Sonnet"}),
    ("claude-haiku-4-5-20251001", {"fr": "Haiku", "en": "Haiku"}),
    ("nemotron-bolt", {"fr": "Modèle local", "en": "Local model"}),
    # identifiants anciens encore en base : rattachés par la clé de famille déclarée
    ("claude-sonnet-4-5-20250929", {"fr": "Sonnet", "en": "Sonnet"}),
    ("claude-opus-5", {"fr": "Opus", "en": "Opus"}),
])
def test_famille_du_modele(model_id, attendu):
    from app.services.llm_router_service import famille_modele
    assert famille_modele(model_id) == attendu


def test_famille_inconnue_refusee_pas_devinee():
    from app.services.llm_router_service import famille_modele
    assert famille_modele("gpt-17-ultra") is None
    assert famille_modele("claude-mythos-5-2") is None   # famille non déclarée
    assert famille_modele(None) is None


def test_chaque_modele_des_fournisseurs_actifs_declare_sa_famille():
    cfg = yaml.safe_load((RACINE / "config/llm_routing.yaml").read_text())
    manquants = [f"{p}/{k}" for p, pc in cfg["providers"].items() if pc.get("enabled")
                 for k, m in (pc.get("models") or {}).items() if not (m or {}).get("famille")]
    assert manquants == []


def test_l_activite_du_studio_porte_la_famille():
    src = (RACINE / "app/services/studio_activite.py").read_text()
    assert '"famille": famille_modele(a.model)' in src


# ── Rôles des agents : agents_registry.yaml, FR et EN ────────────────────────────────
RELEVES = ("Business Analyste", "Ingénieure QA", "Analyste recherche")


def test_libelles_releves_corriges_dans_le_registre():
    reg = yaml.safe_load((RACINE / "config/agents_registry.yaml").read_text())["agents"]
    for aid, a in reg.items():
        lib = a.get("libelle_role") or {}
        assert lib.get("fr") and lib.get("en"), aid
        assert not any(r in lib["fr"] for r in RELEVES), (aid, lib["fr"])


def test_le_front_lit_les_roles_generes_depuis_le_registre():
    r = subprocess.run([sys.executable, str(RACINE.parent / "tools/exporter_roles_agents.py"), "--verifier"],
                       capture_output=True, text=True, cwd=RACINE)
    assert r.returncode == 0, r.stdout + r.stderr
    agents_ts = (FRONT / "src/lib/agents.ts").read_text()
    assert not re.search(r"role: \{ en: '", agents_ts), "libellés de rôle encore écrits en dur dans le front"
    assert "ROLES_AGENTS" in agents_ts


# ── Inventaire au démarrage (MOD40 étendu) : liste, alerte, aucune bascule ───────────
def _m(mid, created):
    return types.SimpleNamespace(id=mid, created_at=created, display_name=mid)


class _Client:
    def __init__(self, modeles):
        self.models = types.SimpleNamespace(list=lambda limit=1000: types.SimpleNamespace(data=modeles),
                                            retrieve=lambda mid: types.SimpleNamespace(capabilities={}))


def test_version_plus_recente_alerte_l_admin_sans_basculer(monkeypatch, tmp_path):
    from app.services import capability_resolver as cr
    alertes = []
    monkeypatch.setattr("app.services.admin_alert_service.alerter_admin",
                        lambda sujet, corps, **k: alertes.append((sujet, corps, k)) or False)
    cfg = {"claude-haiku": {"model_id": "claude-haiku-4-5-20251001"},
           "claude-sonnet": {"model_id": "claude-sonnet-5-5"},
           "claude-opus": {"model_id": "claude-opus-5-5"}}
    client = _Client([_m("claude-opus-5-5", 300), _m("claude-sonnet-5-5", 290), _m("claude-haiku-5-5", 280),
                      _m("claude-haiku-4-5-20251001", 100), _m("claude-fable-5-2", 310)])
    for mode in (cr.MODE_WARN, cr.MODE_APPLY):
        alertes.clear()
        cr.warm_anthropic_capabilities(client, cfg, mode=mode, cache_path=str(tmp_path / f"c{mode}.json"))
        assert cfg["claude-haiku"]["model_id"] == "claude-haiku-4-5-20251001"   # pas de bascule
        assert len(alertes) == 1, alertes
        sujet, corps, k = alertes[0]
        assert "claude-haiku-5-5" in corps and "claude-haiku-4-5-20251001" in corps
        assert "claude-opus-5-5" not in corps.split("Familles")[0]
        assert "fable" in corps   # famille disponible non configurée : dite, pas basculée
        assert k.get("categorie") == "modeles"


def test_a_jour_pas_d_alerte(monkeypatch, tmp_path):
    from app.services import capability_resolver as cr
    alertes = []
    monkeypatch.setattr("app.services.admin_alert_service.alerter_admin",
                        lambda *a, **k: alertes.append(a))
    cfg = {"claude-opus": {"model_id": "claude-opus-5-5"}}
    cr.warm_anthropic_capabilities(_Client([_m("claude-opus-5-5", 300)]), cfg, mode=cr.MODE_WARN,
                                   cache_path=str(tmp_path / "c.json"))
    assert alertes == []


def test_modeles_locaux_servis_listes_et_non_servis_signales(monkeypatch):
    from app.services import capability_resolver as cr
    alertes = []
    monkeypatch.setattr("app.services.admin_alert_service.alerter_admin",
                        lambda sujet, corps, **k: alertes.append(corps))
    providers = {"gpu_local": {"enabled": True, "base_url": "http://x:1/v1", "base_url_nemotron": "http://x:1/v1",
                               "base_url_muse": "http://x:1/v1",
                               "models": {"nemotron": {"model_id": "nemotron-bolt"},
                                          "muse": {"model_id": "muse-glimmer"}}}}
    res = cr.inventorier_locaux(providers, lister=lambda url: ["nemotron-bolt"], mode=cr.MODE_WARN)
    assert res["gpu_local"]["servis"] == ["nemotron-bolt"]
    assert res["gpu_local"]["non_servis"] == ["muse-glimmer"]
    assert len(alertes) == 1 and "muse-glimmer" in alertes[0]
    assert cr.inventorier_locaux(providers, lister=lambda url: [], mode=cr.MODE_OFF) == {}


# ── Tarifs (vérifiés en ligne le 06/12/2026, platform.claude.com/docs/en/about-claude/pricing) ──
def test_tarifs_du_routeur_a_jour():
    p = yaml.safe_load((RACINE / "config/llm_routing.yaml").read_text())["pricing"]
    assert (p["anthropic/claude-opus"]["input"], p["anthropic/claude-opus"]["output"]) == (4.0, 20.0)
    assert (p["anthropic/claude-sonnet"]["input"], p["anthropic/claude-sonnet"]["output"]) == (2.0, 10.0)
    assert (p["anthropic/claude-haiku"]["input"], p["anthropic/claude-haiku"]["output"]) == (1.0, 5.0)
