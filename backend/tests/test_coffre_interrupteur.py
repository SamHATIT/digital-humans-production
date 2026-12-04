"""Mission « coffre derrière un interrupteur » (04/12/2026), K2/K3.

`DH_SOURCE_CONNAISSANCE` : `rag` (défaut, identique à l'octet — voir
`test_coffre_reference_contextes_rag.py`), `coffre`, `mixte`.
"""
import asyncio
import json
import logging
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("chromadb")

from app.services import coffre_service, rag_service  # noqa: E402
from tests.test_coffre_reference_contextes_rag import banc_rag  # noqa: E402,F401  (fixture)

FICHE = """---
titre: "{titre}"
type: "{type}"
domaine: "{domaine}"
noms_api: [{apis}]
verification: "{verif}"
---
# {titre}

## Essentials
{essentiel}

## Facts
- {fait}

## Edge cases and pitfalls
None stated in source.

## Example
```apex
// exemple {titre}
```

## Related
None.

## Source
- [x](https://developer.salesforce.com/x)
"""


def _ecrire(dossier: Path, nom: str, titre: str, essentiel: str, fait: str, *, domaine="apex-dev",
            type_="guide", apis='"Apex"', verif="ok"):
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / f"{nom}.md").write_text(FICHE.format(titre=titre, type=type_, domaine=domaine, apis=apis,
                                                    verif=verif, essentiel=essentiel, fait=fait))


@pytest.fixture
def coffre(tmp_path, monkeypatch):
    d = tmp_path / "coffre"
    # Titre proche de la vraie fiche `apex-dev--apex-triggers-bestpract`, que la
    # requête réelle de Diego trouve en tête sur le coffre (mesure du 04/12).
    _ecrire(d, "apex-dev--triggers-bulk", "Apex Trigger Best Practices: Bulk Triggers and Governor Limits",
            "Triggers must be bulkified: no SOQL or DML inside loops over Trigger.new. Enforce security.",
            "A synchronous transaction allows 100 SOQL queries and 150 DML statements.",
            apis='"Trigger", "Trigger.new"')
    _ecrire(d, "lwc--wire-adapters", "Wire Adapters in Lightning Web Components",
            "The @wire decorator reads Salesforce data reactively in a Lightning web component.",
            "Import wire from the lwc module.", domaine="lwc", apis='"wire", "LightningElement"')
    _ecrire(d, "api--validation-rules", "Validation Rules",
            "Validation rules verify that data meets standards before a record is saved.",
            "A validation rule formula that evaluates to true blocks the save.", domaine="api-metadata",
            type_="api_reference", apis='"ValidationRule"')
    _ecrire(d, "apex-dev--rejetee", "Queueable Apex rejected sheet",
            "Queueable chaining depth wrongly stated.", "Queueable rejected.", verif="rejet")
    _ecrire(d, "index--apex", "Apex index", "Queueable Apex governor triggers.", "index", type_="index",
            verif="sans_objet")
    _ecrire(d / "_exclus", "apex-dev--ancienne", "Queueable Apex old", "Queueable old version.", "old")
    _ecrire(d / ".obsidian", "config", "Queueable config", "Queueable obsidian.", "config")
    monkeypatch.setenv("DH_COFFRE_PATH", str(d))
    coffre_service.reinitialiser()
    yield d
    coffre_service.reinitialiser()


# ─────────────────────────── valeurs de l'interrupteur ───────────────────────────

def test_defaut_rag_sans_variable(monkeypatch):
    monkeypatch.delenv("DH_SOURCE_CONNAISSANCE", raising=False)
    assert coffre_service.mode_connaissance() == "rag"
    assert coffre_service.verifier_source_connaissance()["mode"] == "rag"


@pytest.mark.parametrize("valeur", ["Coffre", "rag ", "chroma", "1", "true", "coffre,rag"])
def test_valeur_inconnue_refusee_pas_devinee(monkeypatch, valeur):
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", valeur)
    with pytest.raises(coffre_service.SourceConnaissanceInvalide):
        coffre_service.mode_connaissance()
    with pytest.raises(coffre_service.SourceConnaissanceInvalide):
        coffre_service.verifier_source_connaissance()


@pytest.mark.parametrize("mode", ["coffre", "mixte"])
def test_coffre_absent_refuse(monkeypatch, tmp_path, mode):
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", mode)
    monkeypatch.delenv("DH_COFFRE_PATH", raising=False)
    with pytest.raises(coffre_service.SourceConnaissanceInvalide, match="DH_COFFRE_PATH"):
        coffre_service.verifier_source_connaissance()
    monkeypatch.setenv("DH_COFFRE_PATH", str(tmp_path / "nexistepas"))
    with pytest.raises(coffre_service.SourceConnaissanceInvalide, match="introuvable"):
        coffre_service.verifier_source_connaissance()


@pytest.mark.parametrize("mode", ["coffre", "mixte"])
def test_coffre_vide_refuse(monkeypatch, tmp_path, mode):
    vide = tmp_path / "vide"
    _ecrire(vide / "_exclus", "x", "Exclue", "e", "f")   # seules des fiches exclues : vide
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", mode)
    monkeypatch.setenv("DH_COFFRE_PATH", str(vide))
    with pytest.raises(coffre_service.SourceConnaissanceInvalide, match="vide"):
        coffre_service.verifier_source_connaissance()


def test_mode_rag_ne_lit_pas_le_coffre(monkeypatch, tmp_path):
    """Contrôle négatif : en mode rag, un DH_COFFRE_PATH faux n'arrête rien."""
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "rag")
    monkeypatch.setenv("DH_COFFRE_PATH", str(tmp_path / "nexistepas"))
    assert coffre_service.verifier_source_connaissance()["mode"] == "rag"


def test_demarrage_du_backend_arrete_sur_valeur_inconnue(monkeypatch):
    from app import main
    appels = []

    async def espion():
        appels.append(1)

    monkeypatch.setattr(main, "get_notification_service", espion)
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "coffee")
    with pytest.raises(coffre_service.SourceConnaissanceInvalide):
        asyncio.run(main.startup_event())
    assert appels == [], "le démarrage a continué après une valeur refusée"


def test_demarrage_du_worker_arrete_sur_coffre_absent(monkeypatch):
    from app.workers import worker
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "coffre")
    monkeypatch.delenv("DH_COFFRE_PATH", raising=False)
    with pytest.raises(coffre_service.SourceConnaissanceInvalide):
        asyncio.run(worker.startup({}))


# ─────────────────────────── index et recherche ───────────────────────────

def test_index_ignore_exclus_obsidian_rejet_et_index(coffre):
    idx = coffre_service.obtenir_index()
    noms = set(idx.noms())
    assert noms == {"apex-dev--triggers-bulk", "lwc--wire-adapters", "api--validation-rules"}
    st = idx.stats()
    assert st["fiches"] == 3 and st["ignorees"]["rejet"] == 1 and st["ignorees"]["index"] == 1
    assert st["construction_s"] >= 0 and st["memoire_octets"] > 0


def test_recherche_classe_et_cite_la_fiche(coffre):
    res = coffre_service.rechercher("bulkify trigger SOQL governor limits", 2)
    assert res[0].nom == "apex-dev--triggers-bulk"
    assert res[0].couverture > 0.5
    assert "100 SOQL" in res[0].extrait
    assert "## Related" not in res[0].extrait and "## Source" not in res[0].extrait


def test_extrait_borne_et_troncature_dite(coffre, monkeypatch):
    _ecrire(coffre, "apex-dev--long", "Long sheet about Platform Cache", "cache " * 2000, "fact")
    coffre_service.reinitialiser()
    monkeypatch.setattr(coffre_service, "EXTRAIT_MAX", 500)
    res = coffre_service.rechercher("platform cache", 1)
    assert res[0].nom == "apex-dev--long"
    assert len(res[0].extrait) <= 500
    assert "tronqu" in res[0].extrait


def test_index_construit_une_seule_fois_sous_concurrence(coffre, monkeypatch):
    constructions = []
    original = coffre_service.IndexCoffre.construire

    def compter(cls, chemin):
        constructions.append(1)
        time.sleep(0.2)
        return original.__func__(cls, chemin)

    monkeypatch.setattr(coffre_service.IndexCoffre, "construire", classmethod(compter))
    fils = [threading.Thread(target=coffre_service.obtenir_index) for _ in range(8)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert len(constructions) == 1


def test_recherche_ne_bloque_pas_la_boucle(coffre, monkeypatch):
    """La recherche passe par un thread : la boucle continue de tourner.

    Contrôle négatif dans le même test : la même recherche appelée
    directement dans la boucle l'immobilise (le test sait voir un blocage).
    """
    coffre_service.obtenir_index()
    original = coffre_service.IndexCoffre.rechercher

    def lente(self, requete, k, domaines=None):
        fin = time.perf_counter() + 0.6
        while time.perf_counter() < fin:   # calcul Python pur, comme le BM25
            sum(range(200))
        return original(self, requete, k, domaines)

    monkeypatch.setattr(coffre_service.IndexCoffre, "rechercher", lente)

    async def mesurer(appel):
        ecarts, fini = [], False

        async def battement():
            t = time.perf_counter()
            while not fini:
                await asyncio.sleep(0.01)
                n = time.perf_counter()
                ecarts.append(n - t)
                t = n

        tache = asyncio.create_task(battement())
        await asyncio.sleep(0.02)
        await appel()
        fini = True
        await tache
        return max(ecarts)

    async def en_thread():
        res = await coffre_service.rechercher_async("trigger governor", 2)
        assert res[0].nom == "apex-dev--triggers-bulk"

    async def dans_la_boucle():
        coffre_service.rechercher("trigger governor", 2)

    ecart_thread = asyncio.run(mesurer(en_thread))
    ecart_boucle = asyncio.run(mesurer(dans_la_boucle))
    assert ecart_boucle > 0.5, f"contrôle négatif : la boucle aurait dû geler ({ecart_boucle:.3f} s)"
    assert ecart_thread < 0.2, f"la boucle a gelé {ecart_thread:.3f} s pendant la recherche"


# ─────────────────────────── branchement dans le RAG ───────────────────────────

def test_mode_coffre_contexte_vient_du_coffre_et_du_projet(banc_rag, coffre, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "coffre")
    r = rag_service.query_rag("bulkify trigger SOQL governor limits Apex", n_results=3,
                              agent_type="apex_developer", project_id=7)
    assert r["source_connaissance"] == "coffre"
    assert "coffre" in r["collections_used"]
    assert "--- Source: coffre:apex-dev--triggers-bulk" in r["context"]
    # document propre au projet 7 : toujours depuis Chroma, privé seulement
    assert "PROJET-7" in r["context"] and "--- Source: projet:" in r["context"]
    assert "PROJET-8" not in r["context"]
    # aucune connaissance générale du RAG (documents publics de Chroma)
    for coll in banc_rag_publics():
        assert coll not in r["context"]
    assert r["count"] == len(r["documents"]) == len(r["extraits"])
    assert {e["origine"] for e in r["extraits"]} == {"coffre", "projet"}


def banc_rag_publics():
    from tests.test_coffre_reference_contextes_rag import DOCS_PUBLICS
    return [d for docs in DOCS_PUBLICS.values() for d in docs]


def test_mode_coffre_sans_projet_ne_touche_pas_chroma(banc_rag, coffre, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "coffre")
    appels = []
    monkeypatch.setattr(rag_service, "get_collection", lambda *a: appels.append(a))
    r = rag_service.query_rag("validation rule formula", n_results=2, agent_type="admin", project_id=None)
    assert appels == []
    assert r["documents"] and r["extraits"][0]["source"] == "coffre:api--validation-rules"


def test_mode_coffre_domaine_non_couvert_est_dit(banc_rag, coffre, monkeypatch, caplog):  # noqa: F811
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "coffre")
    with caplog.at_level(logging.WARNING):
        r = rag_service.query_rag("formation des conseillers en agence adoption utilisateurs",
                                  n_results=3, agent_type="trainer", project_id=None)
    assert r["couverture"]["couvert"] is False
    assert r["count"] == 0 and not any(e["origine"] == "rag" for e in r["extraits"])
    assert any("ne couvre pas" in m for m in caplog.messages)
    ctx = rag_service.get_salesforce_context("formation des conseillers en agence adoption utilisateurs",
                                             n_results=3, agent_type="trainer")
    assert "ne couvre pas" in ctx, "le prompt doit dire que le coffre ne couvre pas la requête"
    assert not any(d in ctx for d in banc_rag_publics())


def test_mode_mixte_complete_par_le_rag_au_dela_du_seuil(banc_rag, coffre, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "mixte")
    couvert = rag_service.query_rag("bulkify trigger SOQL governor limits", n_results=3,
                                    agent_type="apex_developer", project_id=None)
    origines = [e["origine"] for e in couvert["extraits"]]
    assert origines[0] == "coffre"
    non_couvert = rag_service.query_rag("formation des conseillers adoption utilisateurs", n_results=3,
                                        agent_type="trainer", project_id=None)
    assert non_couvert["couverture"]["couvert"] is False
    assert non_couvert["count"] == 3
    assert {e["origine"] for e in non_couvert["extraits"]} == {"rag"}
    assert all(e["source"].startswith("rag:") for e in non_couvert["extraits"])
    assert "--- Source: rag:" in non_couvert["context"]


def test_mode_mixte_ne_sert_que_le_public_et_le_projet(banc_rag, coffre, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "mixte")
    r = rag_service.query_rag("formation contrainte Apex triggers Case projet", n_results=6,
                              agent_type="apex_developer", project_id=7)
    assert "PROJET-8" not in json.dumps(r)
    assert "PROJET-7" in r["context"]


def test_agents_inchanges_lisent_le_coffre(banc_rag, coffre, monkeypatch):  # noqa: F811
    from agents.roles.salesforce_developer_apex import ApexDeveloperAgent
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "coffre")
    agent = ApexDeveloperAgent.__new__(ApexDeveloperAgent)
    ctx = agent._get_rag_context(project_id=0)
    assert "--- Source: coffre:apex-dev--triggers-bulk" in ctx
    assert "source: coffre" in ctx.splitlines()[1]


def test_get_code_context_en_mode_coffre(banc_rag, coffre, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "coffre")
    ctx = rag_service.get_code_context("wire LightningElement", "lwc", 2)
    assert "coffre:lwc--wire-adapters" in ctx
    assert not any(d in ctx for d in banc_rag_publics())


def test_concierge_lit_le_coffre(banc_rag, coffre, monkeypatch):  # noqa: F811
    from app.services.sophie_concierge_service import _recherche_rag
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "coffre")
    texte = _recherche_rag("validation rule formula blocks the save")
    assert "Validation rules verify" in texte
    assert not any(d in texte for d in banc_rag_publics())


def test_fiche_partiellement_touchee_sous_le_seuil_n_est_pas_servie(banc_rag, coffre, monkeypatch):  # noqa: F811
    """Contre la mutation M9 (seuil ignoré) : la fiche des triggers est touchée
    par deux mots sur six, sa couverture est sous le seuil, elle n'est pas servie."""
    monkeypatch.setenv("DH_SOURCE_CONNAISSANCE", "coffre")
    requete = "governor limits formation adoption conseillers agence"
    fiches = coffre_service.rechercher(requete, 3)
    assert fiches and fiches[0].nom == "apex-dev--triggers-bulk"
    assert 0 < fiches[0].couverture < coffre_service.SEUIL_COUVERTURE_DEFAUT
    r = rag_service.query_rag(requete, n_results=3, agent_type="trainer", project_id=None)
    assert r["couverture"]["couvert"] is False and r["count"] == 0
    assert r["couverture"]["meilleure"] == fiches[0].couverture
