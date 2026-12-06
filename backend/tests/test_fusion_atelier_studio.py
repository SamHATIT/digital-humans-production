"""Mission FUSION (06/12/2026) — atelier/finition-sds dans la branche du studio.

Ce que la fusion doit garder des deux côtés, et que ni les tests du studio ni l'atelier
(qui n'a versionné aucun test) ne vérifiaient :

1. profil ``atelier_inkling`` (profil de l'atelier, resté non versionné) chargé par le routeur ;
2. une seule tête Alembic (``031_fusion_atelier_studio``) ;
3. coffre : ``DH_CONNAISSANCE=coffre+rag`` de l'atelier dans le ``coffre_service`` du studio
   (fiches devant le RAG réduit à 4), avec les refus du studio ;
4. routeur : la partie commune du prompt (MARQUEUR_CACHE, atelier) ne remplace plus la
   partie variable du système (lot B2, studio) ; coût de l'écriture 1 h détaillée.

Voir docs/missions/RAPPORT_FUSION_ATELIER.md.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import coffre_service, rag_service
from app.services.llm_router_service import MARQUEUR_CACHE, LLMRequest, LLMRouterService

from tests.test_ui_lot_b2_requetes_pipeline_reference import _ClientAnthropic, _routeur

BACKEND = Path(__file__).resolve().parent.parent


# --------------------------------------------------------------------------
# 1. Profil atelier_inkling
# --------------------------------------------------------------------------

def test_profil_atelier_inkling_route_tous_les_agents_sur_inkling_sans_repli():
    r = LLMRouterService(profile="atelier_inkling")
    for agent in ("architect", "research_analyst", "pm", "qa", "devops", "trainer", "apex"):
        assert r._select_provider(LLMRequest(prompt="x", agent_type=agent)) == "gpu_inkling/inkling", agent
    assert r.config["profiles"]["atelier_inkling"]["fallback_chain"] == {}
    modele = r.providers["gpu_inkling"]["models"]["inkling"]
    assert modele["model_id"] == "inkling2-mini"
    assert modele["famille"]["fr"] == "Modèle local"   # G6 : jamais la version côté client


def test_le_profil_du_studio_ne_change_pas():
    """Contrôle négatif : l'ajout du profil de l'atelier ne touche pas au profil cloud."""
    r = LLMRouterService(profile="cloud")
    assert r._select_provider(LLMRequest(prompt="x", agent_type="architect")).startswith("anthropic/")


# --------------------------------------------------------------------------
# 2. Alembic : une seule tête
# --------------------------------------------------------------------------

def test_une_seule_tete_alembic():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == ["031_fusion_atelier_studio"]
    fusion = script.get_revision("031_fusion_atelier_studio")
    assert set(fusion.down_revision) == {"030s_studio_complement_opus", "030_executionstatus_portes"}
    assert script.get_revision("030_executionstatus_portes").down_revision == "029_pricing_inkling"


# --------------------------------------------------------------------------
# 3. Coffre : DH_CONNAISSANCE=coffre+rag
# --------------------------------------------------------------------------

FICHE = """---
titre: "{titre}"
noms_api: ["{api}"]
release: "Winter '27"
sources: ["https://developer.salesforce.com/{api}"]
verification: "ok"
---
## Essentials
{corps}

## Related
- [[autre]]
"""


@pytest.fixture
def coffre(tmp_path, monkeypatch):
    d = tmp_path / "coffre"
    d.mkdir()
    (d / "Queueable.md").write_text(FICHE.format(
        titre="Queueable Apex", api="Queueable", corps="Queueable Apex chains asynchronous jobs."))
    (d / "Rejetee.md").write_text(FICHE.format(
        titre="Queueable rejetee", api="Queueable", corps="Queueable faux.").replace(
            'verification: "ok"', 'verification: "rejet"'))
    (d / "_index.md").write_text("liste de liens Queueable")
    for v in ("DH_SOURCE_CONNAISSANCE", "DH_CONNAISSANCE", "DH_COFFRE_PATH", "DH_COFFRE_DIR"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(coffre_service, "_index_atelier", None)
    monkeypatch.setattr(coffre_service, "_signature_atelier", None)
    return d


@pytest.fixture
def rag_capture(monkeypatch):
    appels = []

    def _faux_query_rag(query, n_results=10, agent_type="default", project_id=None, **kw):
        appels.append(n_results)
        return {"documents": ["doc rag"], "sources": ["s"], "context": "CONTEXTE RAG", "count": 1,
                "scores": [1.0], "collections_used": ["apex"]}
    monkeypatch.setattr(rag_service, "query_rag", _faux_query_rag)
    return appels


def test_coffre_rag_fiches_devant_le_rag_reduit_a_4(coffre, rag_capture, monkeypatch):
    monkeypatch.setenv("DH_CONNAISSANCE", "coffre+rag")
    monkeypatch.setenv("DH_COFFRE_DIR", str(coffre))     # nom de la variable dans l'atelier
    assert coffre_service.verifier_source_connaissance()["mode"] == "coffre+rag"
    assert coffre_service.mode_connaissance() == "rag"   # query_rag, concierge, code : inchangés
    contexte = rag_service.get_salesforce_context("queueable apex jobs", n_results=10, agent_type="apex")
    assert contexte.index("=== COFFRE SALESFORCE") < contexte.index("CONTEXTE RAG")
    assert "### Queueable Apex" in contexte
    assert "Queueable faux" not in contexte               # fiche rejetée exclue
    assert "[[autre]]" not in contexte                    # section Related retirée
    assert rag_capture == [4]


def test_coffre_rag_sans_fiche_pertinente_garde_le_rag_entier(coffre, rag_capture, monkeypatch):
    monkeypatch.setenv("DH_CONNAISSANCE", "coffre+rag")
    monkeypatch.setenv("DH_COFFRE_PATH", str(coffre))
    contexte = rag_service.get_salesforce_context("zzzz inconnu", n_results=10, agent_type="apex")
    assert "COFFRE" not in contexte and "CONTEXTE RAG" in contexte
    assert rag_capture == [10]


def test_mode_rag_par_defaut_aucun_coffre(coffre, rag_capture, monkeypatch):
    """Contrôle négatif : sans interrupteur, contexte d'avant (pas de coffre, n_results intact)."""
    monkeypatch.setenv("DH_COFFRE_DIR", str(coffre))
    assert coffre_service.source_connaissance() == "rag"
    contexte = rag_service.get_salesforce_context("queueable apex jobs", n_results=10, agent_type="apex")
    assert "COFFRE" not in contexte
    assert rag_capture == [10]


def test_coffre_rag_sans_chemin_arrete_le_demarrage(coffre, monkeypatch):
    monkeypatch.setenv("DH_CONNAISSANCE", "coffre+rag")
    with pytest.raises(coffre_service.SourceConnaissanceInvalide, match="DH_COFFRE_PATH"):
        coffre_service.verifier_source_connaissance()


@pytest.mark.parametrize("env,motif", [
    ({"DH_CONNAISSANCE": "coffre"}, "repliait sur le RAG"),
    ({"DH_CONNAISSANCE": "rag+coffre"}, "valeur inconnue"),
    ({"DH_CONNAISSANCE": "coffre+rag", "DH_SOURCE_CONNAISSANCE": "mixte"}, "contradictoires"),
])
def test_reglages_refuses(coffre, monkeypatch, env, motif):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(coffre_service.SourceConnaissanceInvalide, match=motif):
        coffre_service.source_connaissance()


def test_deux_coffres_differents_refuses(coffre, tmp_path, monkeypatch):
    autre = tmp_path / "autre"
    autre.mkdir()
    monkeypatch.setenv("DH_CONNAISSANCE", "coffre+rag")
    monkeypatch.setenv("DH_COFFRE_PATH", str(coffre))
    monkeypatch.setenv("DH_COFFRE_DIR", str(autre))
    with pytest.raises(coffre_service.SourceConnaissanceInvalide, match="deux coffres"):
        coffre_service.chemin_coffre()


def test_meme_reglage_dans_les_deux_variables_accepte(coffre, monkeypatch):
    monkeypatch.setenv("DH_CONNAISSANCE", "rag")
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "rag")
    assert coffre_service.source_connaissance() == "rag"


# --------------------------------------------------------------------------
# 4. Routeur : MARQUEUR_CACHE (atelier) et partie variable du système (studio)
# --------------------------------------------------------------------------

SYSTEME_FIXE = ("Tu es Sophie, cheffe de projet Salesforce. " * 120).strip()   # > 4096 caractères


def test_partie_commune_du_prompt_ne_remplace_pas_la_partie_variable_du_systeme(monkeypatch):
    client = _ClientAnthropic()
    r = _routeur(monkeypatch, client)
    req = LLMRequest(prompt=f"PARTIE COMMUNE{MARQUEUR_CACHE}PARTIE PROPRE AU LOT", agent_type="architect",
                     system_prompt=SYSTEME_FIXE, system_prompt_variable="CONTEXTE DU PROJET",
                     subscription_tier="pro", cache_system=True, max_tokens=100)
    rep = asyncio.run(r._call_anthropic(req, "claude-opus-5-5", "anthropic/claude-opus"))
    assert rep.success, rep.error
    envoye = client.appels[0]
    textes_systeme = [b["text"] for b in envoye["system"]]
    assert textes_systeme == [SYSTEME_FIXE, "CONTEXTE DU PROJET"]
    contenu = envoye["messages"][0]["content"]
    assert contenu[0] == {"type": "text", "text": "PARTIE COMMUNE",
                          "cache_control": {"type": "ephemeral", "ttl": "1h"}}
    assert contenu[1] == {"type": "text", "text": "PARTIE PROPRE AU LOT"}


def test_sans_marqueur_le_message_reste_une_chaine(monkeypatch):
    """Contrôle négatif : sans MARQUEUR_CACHE, requête identique à celle du studio."""
    client = _ClientAnthropic()
    r = _routeur(monkeypatch, client)
    req = LLMRequest(prompt="PROMPT", agent_type="architect", system_prompt=SYSTEME_FIXE,
                     system_prompt_variable="CONTEXTE DU PROJET", subscription_tier="pro",
                     cache_system=True, max_tokens=100)
    asyncio.run(r._call_anthropic(req, "claude-opus-5-5", "anthropic/claude-opus"))
    assert client.appels[0]["messages"] == [{"role": "user", "content": "PROMPT"}]


def _routeur_tarif(ttl="5m"):
    r = LLMRouterService.__new__(LLMRouterService)
    r.config = {"prompt_caching": {"ttl": ttl}}
    r._resoudre_tarif = lambda provider: {"input": 1_000_000.0, "output": 0.0}   # 1 $ par jeton d'entrée
    return r


def test_cout_ecriture_detaillee_1h_et_5m():
    r = _routeur_tarif("5m")
    # 100 jetons écrits dont 60 en 1 h : 40 × 1,25 + 60 × 2 = 170
    assert r._calculate_cost("anthropic/claude-opus", 0, 0, cache_create=100, cache_create_1h=60) == 170.0


def test_cout_sans_detail_suit_la_duree_de_vie_configuree():
    """Contrôle négatif : sans détail d'Anthropic, règle du lot B2 inchangée."""
    assert _routeur_tarif("5m")._calculate_cost("anthropic/claude-opus", 0, 0, cache_create=100) == 125.0
    assert _routeur_tarif("1h")._calculate_cost("anthropic/claude-opus", 0, 0, cache_create=100) == 200.0
    assert _routeur_tarif("5m")._calculate_cost("anthropic/claude-opus", 0, 0, cache_create=100,
                                                ttl="1h") == 200.0


def test_detail_d_ecriture_lu_depuis_la_reponse_anthropic(monkeypatch):
    client = _ClientAnthropic()
    r = _routeur(monkeypatch, client)
    vus = []
    monkeypatch.setattr(r, "_cout_ou_zero_journalise", lambda *a, **k: vus.append(k) or 0.0)

    class _Flux:
        def __init__(self, kw):
            client.appels.append(kw)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        @property
        def text_stream(self):
            async def _gen():
                yield "ok"
            return _gen()

        async def get_final_message(self):
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text="ok")],
                usage=SimpleNamespace(input_tokens=10, output_tokens=2, cache_read_input_tokens=0,
                                      cache_creation_input_tokens=500,
                                      cache_creation=SimpleNamespace(ephemeral_1h_input_tokens=300,
                                                                     ephemeral_5m_input_tokens=200)),
                stop_reason="end_turn")

    client.messages = SimpleNamespace(stream=lambda **kw: _Flux(kw))
    req = LLMRequest(prompt=f"A{MARQUEUR_CACHE}B", agent_type="architect", max_tokens=100)
    asyncio.run(r._call_anthropic(req, "claude-opus-5-5", "anthropic/claude-opus"))
    assert vus[0]["cache_create"] == 500 and vus[0]["cache_create_1h"] == 300
