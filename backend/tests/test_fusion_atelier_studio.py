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
    # 14/12/2026 (barème des crédits, migrations 032-034) : la tête n'est plus 031. Ce qui compte
    # est qu'il n'y en ait qu'une et que la fusion 031 soit dans sa lignée.
    tetes = script.get_heads()
    assert len(tetes) == 1, tetes
    assert "031_fusion_atelier_studio" in {r.revision for r in script.iterate_revisions(tetes[0], "base")}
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

        def __aiter__(self):
            # 09/12 (suite parallélisme SDS) : le routeur lit les événements du flux, plus `text_stream`.
            async def _gen():
                yield SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text="ok"))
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


# --------------------------------------------------------------------------
# 5. Préchargement RAG du worker (atelier) : réglable, actif par défaut
# --------------------------------------------------------------------------

@pytest.fixture
def espion_prechargement(monkeypatch):
    appels = []
    monkeypatch.setattr(rag_service, "precharger_modeles_rag", lambda: appels.append(1))
    for v in ("DH_SOURCE_CONNAISSANCE", "DH_CONNAISSANCE"):
        monkeypatch.delenv(v, raising=False)
    return appels


@pytest.mark.asyncio
async def test_worker_precharge_le_rag_par_defaut(espion_prechargement, monkeypatch):
    from app.workers.worker import startup
    monkeypatch.delenv("DH_RAG_PRECHARGEMENT", raising=False)
    ctx = {}
    await startup(ctx)
    await ctx["prechargement_rag"]
    assert espion_prechargement == [1]


@pytest.mark.asyncio
async def test_worker_sans_prechargement_quand_desactive(espion_prechargement, monkeypatch):
    from app.workers.worker import startup
    monkeypatch.setenv("DH_RAG_PRECHARGEMENT", "off")
    ctx = {}
    await startup(ctx)
    assert "prechargement_rag" not in ctx and espion_prechargement == []


@pytest.mark.parametrize("valeur", ["oui", "", "Off "])
def test_valeur_inconnue_du_prechargement_refusee(monkeypatch, valeur):
    from app.workers import worker
    monkeypatch.setenv("DH_RAG_PRECHARGEMENT", valeur)
    with pytest.raises(ValueError, match="DH_RAG_PRECHARGEMENT"):
        worker.prechargement_rag_actif()


# --------------------------------------------------------------------------
# 6. Porte de qualité du SDS (atelier) en phase 5, juge bouchonné
# --------------------------------------------------------------------------

from tests.test_vague3_selection_phase4 import _artefacts_sans_migration, contexte  # noqa: E402,F401


async def _phase5_resume(db_session, contexte, monkeypatch):
    """Joue la phase 4-5 avec agents bouchonnés ; rend le résumé présenté à la porte d'approbation."""
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    from app.services.validation_gate_service import ValidationGateService

    class _Arret(Exception):
        pass

    resumes = []

    async def _run(self, agent_id, mode=None, input_data=None, **kwargs):
        if agent_id == "research_analyst" and mode == "write_sds":
            return {"success": True, "output": {"content": {"raw_markdown": "# SDS\n\nCorps.\n"},
                                                "metadata": {"tokens_used": 1}}}
        return {"success": True, "output": {"content": {"specs": []}, "metadata": {"tokens_used": 1}}}

    def _should_pause(self, execution_id, gate, resume=None, *a, **k):
        if gate == "after_sds_generation":
            resumes.append(resume)
            raise _Arret()
        return False

    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent", _run)
    monkeypatch.setattr(ValidationGateService, "should_pause", _should_pause)
    service = PMOrchestratorServiceV2(db_session)
    execution = contexte["execution"]
    results = {"execution_id": execution.id, "project_id": contexte["project"].id,
               "artifacts": dict(_artefacts_sans_migration()), "agent_outputs": {},
               "metrics": {"total_tokens": 0, "tokens_by_agent": {}, "execution_times": {}}}
    with pytest.raises(_Arret):
        await service._execute_from_phase4(project=contexte["project"], execution=execution,
                                           execution_id=execution.id, project_id=contexte["project"].id,
                                           results=results, selected_agents=execution.selected_agents)
    return resumes[0]


REVUE = {"verdict": "à réviser", "moyenne": 6.1, "erreurs_bloquantes": 0, "erreurs": [{"gravite": "majeure"}],
         "modele": "claude-opus-5-5", "cout_usd": 0.42}


@pytest.mark.asyncio
async def test_porte_qualite_active_accompagne_la_porte_d_approbation(db_session, contexte, monkeypatch):
    from app.services import porte_qualite_sds
    lus = []
    monkeypatch.setenv("DH_PORTE_QUALITE", "on")
    appels = []
    monkeypatch.setattr(porte_qualite_sds, "evaluer_sds",
                        lambda sds, **kw: lus.append(sds) or appels.append(kw) or dict(REVUE))
    resume = await _phase5_resume(db_session, contexte, monkeypatch)
    assert lus and lus[0].startswith("# SDS")
    # Correctifs Arvelle (14/12), point 1 : le juge est rattaché à l'exécution et au compte du projet.
    execution = contexte["execution"]
    assert appels == [{"execution_id": execution.id, "project_id": contexte["project"].id,
                       "user_id": execution.user_id}]
    assert resume["porte_qualite"] == {"verdict": "à réviser", "moyenne": 6.1, "erreurs_bloquantes": 0,
                                       "erreurs": 1, "modele": "claude-opus-5-5", "modele_demande": None,
                                       "avis_repli": None, "cout_usd": 0.42}


@pytest.mark.asyncio
async def test_porte_qualite_en_panne_est_dite_et_ne_bloque_pas(db_session, contexte, monkeypatch):
    from app.services import porte_qualite_sds

    def _panne(sds, **kw):
        raise RuntimeError("juge injoignable")
    monkeypatch.setenv("DH_PORTE_QUALITE", "on")
    monkeypatch.setattr(porte_qualite_sds, "evaluer_sds", _panne)
    resume = await _phase5_resume(db_session, contexte, monkeypatch)
    assert resume["porte_qualite"] == {"erreur": "RuntimeError: juge injoignable"}


@pytest.mark.asyncio
async def test_porte_qualite_coupee_n_appelle_pas_le_juge(db_session, contexte, monkeypatch):
    from app.services import porte_qualite_sds
    lus = []
    monkeypatch.setenv("DH_PORTE_QUALITE", "off")
    monkeypatch.setattr(porte_qualite_sds, "evaluer_sds", lambda sds, **kw: lus.append(sds) or dict(REVUE))
    resume = await _phase5_resume(db_session, contexte, monkeypatch)
    assert lus == [] and "porte_qualite" not in resume


# --------------------------------------------------------------------------
# 7. Enveloppe de délai d'un agent (atelier) et routage par tâche (studio, G2)
# --------------------------------------------------------------------------

def test_delai_de_transport_suit_le_routage_par_tache(monkeypatch):
    """Le délai de transport du WBS est celui du fournisseur DÉCLARÉ pour la tâche (Sonnet depuis la
    décision de Sam du 08/12 : Anthropic n'expose pas de délai, 0 = « inconnu »)."""
    r = LLMRouterService(profile="cloud")
    regle = r.config["routage_par_tache"]["marcus/wbs"]
    declare = regle["fournisseur"]
    assert declare == "anthropic/claude-sonnet"
    attendu = int(r.providers.get(declare.split("/", 1)[0], {}).get("timeout", 0) or 0)
    assert r.get_transport_timeout_for_agent("architect", tache="wbs") == attendu
    # Contrôle négatif : la même règle pointée sur Bolt donne le délai propre de Bolt, qui diffère
    # de celui du profil — le délai suit donc bien la règle de tâche.
    bolt = r.providers["gpu_nemotron"]["timeout"]
    assert bolt == 2400 != r.get_transport_timeout_for_agent("architect")   # G3 : délai propre de Bolt
    monkeypatch.setitem(regle, "fournisseur", "gpu_nemotron/nemotron")
    assert r.get_transport_timeout_for_agent("architect", tache="wbs") == bolt


def test_delai_de_transport_sans_tache_reste_celui_du_profil():
    """Contrôle négatif : hors tâche routée, le délai est celui du fournisseur de l'agent."""
    r = LLMRouterService(profile="cloud")
    # Anthropic n'expose pas de délai dans `providers` : 0 (« inconnu »), l'enveloppe garde sa valeur.
    assert r._select_provider(LLMRequest(prompt="", agent_type="architect")).startswith("anthropic/")
    assert r.get_transport_timeout_for_agent("architect") == 0
    assert r.get_transport_timeout_for_agent("architect", tache="design") == 0


def test_enveloppe_du_wbs_sur_bolt_couvre_la_duree_mesuree(monkeypatch):
    """G2 (05/12) : WBS de 196 sur Bolt mesuré à 1 818 s. L'enveloppe de l'architecte (1 800 s)
    le coupait ; elle suit désormais le délai de Bolt (2 400 s) + la marge de l'atelier."""
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    monkeypatch.setenv("DH_DEPLOYMENT_PROFILE", "cloud")
    import app.services.llm_router_service as lrs
    monkeypatch.setattr(lrs, "_router_instance", None, raising=False)
    assert PMOrchestratorServiceV2._delai_enveloppe("architect", "wbs") >= 1818
    # Mission WBS (07/12) : le WBS est une chaîne d'appels ; son enveloppe est celle du job
    # (7 200 s en cloud), au-dessus du délai de Bolt + marge (tests/test_wbs_passes.py).
    assert PMOrchestratorServiceV2._delai_enveloppe("architect", "wbs") >= 2400 + 120
    assert PMOrchestratorServiceV2._delai_enveloppe("architect", "design") == 1800
    assert PMOrchestratorServiceV2._delai_enveloppe("qa", "spec") == 1200


# --------------------------------------------------------------------------
# 8. Script de parcours de l'atelier : peut viser le studio, garde-fou conservé
# --------------------------------------------------------------------------

def _script_parcours():
    import importlib.util
    chemin = BACKEND / "scripts" / "atelier" / "parcours_sds.py"
    spec = importlib.util.spec_from_file_location("parcours_sds_fusion", chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _env(tmp_path, **valeurs):
    f = tmp_path / "env_parcours"
    f.write_text("".join(f"{k}={v}\n" for k, v in valeurs.items()))
    return f


def test_parcours_par_defaut_vise_l_atelier(tmp_path, monkeypatch):
    monkeypatch.delenv("ATELIER_BASE_URL", raising=False)
    p = _script_parcours()
    p.configurer("atelier", env_file=_env(tmp_path, DATABASE_URL="postgresql://u@h/dh_atelier_db", DH_ATELIER="1"))
    assert (p.BASE, p.SERVICE) == ("http://127.0.0.1:8012", "dh-atelier-backend")


def test_parcours_vise_le_studio(tmp_path):
    p = _script_parcours()
    p.configurer("studio", env_file=_env(tmp_path, DATABASE_URL="postgresql://u@h/dh_ui_db"))
    assert (p.BASE, p.SERVICE) == ("http://127.0.0.1:8022", "dh-ui-backend")
    p.configurer("studio", base_url="http://127.0.0.1:8032", env_file=_env(tmp_path, DATABASE_URL="postgresql://u@h/dh_ui_db"))
    assert p.BASE == "http://127.0.0.1:8032"


@pytest.mark.parametrize("instance,valeurs", [
    ("studio", {"DATABASE_URL": "postgresql://u@h/digital_humans_db"}),          # production
    ("studio", {"DATABASE_URL": "postgresql://u@h/dh_atelier_db", "DH_ATELIER": "1"}),  # mauvaise instance
    ("atelier", {"DATABASE_URL": "postgresql://u@h/dh_atelier_db"}),              # marqueur absent
    ("atelier", {"DATABASE_URL": "postgresql://u@h/dh_ui_db"}),
])
def test_parcours_refuse_une_base_qui_n_est_pas_celle_de_l_instance(tmp_path, instance, valeurs):
    p = _script_parcours()
    with pytest.raises(SystemExit, match="REFUS"):
        p.configurer(instance, env_file=_env(tmp_path, **valeurs))


def test_parcours_instance_inconnue_refusee(tmp_path):
    p = _script_parcours()
    with pytest.raises(SystemExit, match="instance inconnue"):
        p.configurer("prod", env_file=_env(tmp_path, DATABASE_URL="postgresql://u@h/dh_ui_db"))


# --------------------------------------------------------------------------
# 9. Budget par exécution (atelier) : valeur illisible refusée, plus de 30 $ deviné
# --------------------------------------------------------------------------

@pytest.mark.parametrize("valeur,attendu", [(None, 30.0), ("60", 60.0), ("200.5", 200.5)])
def test_budget_par_execution_lu(monkeypatch, valeur, attendu):
    from app.services import budget_service
    if valeur is None:
        monkeypatch.delenv("DH_BUDGET_EXECUTION_USD", raising=False)
    else:
        monkeypatch.setenv("DH_BUDGET_EXECUTION_USD", valeur)
    assert budget_service._limite_execution_usd() == attendu


@pytest.mark.parametrize("valeur", ["60$", "soixante", "", "-5", "0", "nan", "inf"])
def test_budget_par_execution_illisible_refuse(monkeypatch, valeur):
    from app.services import budget_service
    monkeypatch.setenv("DH_BUDGET_EXECUTION_USD", valeur)
    with pytest.raises(ValueError, match="DH_BUDGET_EXECUTION_USD"):
        budget_service._limite_execution_usd()


# --------------------------------------------------------------------------
# 10. Export éditable (atelier) : .docx avec avertissement, route montée dans le studio
# --------------------------------------------------------------------------

def test_export_editable_produit_un_docx_qui_porte_l_avertissement(tmp_path):
    """pandoc local, aucun réseau : le .docx sort et dit en tête qu'il est à vérifier."""
    from docx import Document

    from app.services import sds_export

    html = sds_export.composer_html("<h1>SDS Vauclerc</h1><p>Corps du document.</p>")
    sortie = tmp_path / "sds_editable.docx"
    chemin = sds_export.html_vers_docx(
        sds_export.avec_avertissement_editable(html), str(sortie), str(tmp_path)
    )
    assert Path(chemin).is_file()
    texte = "\n".join(p.text for p in Document(chemin).paragraphs)
    assert "Version éditable générée automatiquement" in texte
    assert "Corps du document." in texte


def test_route_de_la_version_editable_montee_dans_l_application_fusionnee():
    from app.main import app

    from tests.routes_montees import chemins_montes

    chemins = chemins_montes(app)
    assert any(c.endswith("/execute/{execution_id}/sds-editable") for c in chemins), sorted(
        c for c in chemins if "sds" in c
    )


# --------------------------------------------------------------------------
# 11. Plafonds de sortie : ni Jordan / Lucas (studio, 05/12) ni la rédaction (atelier) redescendus
# --------------------------------------------------------------------------

@pytest.mark.parametrize("agent", ["devops", "jordan", "trainer", "lucas"])
def test_jordan_et_lucas_pas_redescendus_sous_32000(agent):
    from app.services.llm_router_service import get_llm_router

    assert get_llm_router().get_max_tokens_for_agent(agent) >= 32000


def test_lot_de_uc_du_sds_garde_le_plafond_sonnet_55_de_l_atelier():
    from app.services import sds_section_writer

    assert sds_section_writer.MAX_TOKENS_LOT_UC == 64000


# --------------------------------------------------------------------------
# 12. Export du SDS en phase 6 : la réponse du studio (F1.7a, 05/12) l'emporte ;
#     la route /sds-editable de l'atelier sert ce .docx
# --------------------------------------------------------------------------

def test_version_editable_d_un_sds_du_studio_est_son_docx(tmp_path):
    from app.api.routes.orchestrator.execution_routes import chemin_version_editable

    docx = tmp_path / "SDS_Exec1.docx"
    docx.write_bytes(b"PK")
    assert chemin_version_editable(str(docx)) == docx


def test_version_editable_d_un_sds_de_l_atelier_est_le_docx_range_a_cote(tmp_path):
    from app.api.routes.orchestrator.execution_routes import chemin_version_editable
    from app.services.sds_export import chemin_editable_associe

    pdf = tmp_path / "SDS_Exec1.pdf"
    pdf.write_bytes(b"%PDF-")
    editable = Path(chemin_editable_associe(str(pdf)))
    editable.write_bytes(b"PK")
    assert chemin_version_editable(str(pdf)) == editable


@pytest.mark.parametrize("chemin", [None, "", "/tmp/sds_1.md", "/nulle/part/SDS_Exec1.docx", "/nulle/part/SDS.pdf"])
def test_version_editable_absente_404_explicite(chemin):
    from fastapi import HTTPException

    from app.api.routes.orchestrator.execution_routes import chemin_version_editable

    with pytest.raises(HTTPException) as e:
        chemin_version_editable(chemin)
    assert e.value.status_code == 404 and "editable" in e.value.detail.lower()
