"""§1 mission plateforme Fontanel (16/12/2026) — ouverture concurrente de la base Chroma.

Défaut constaté sur le worker du studio (exécution 200) : deux fils appellent
``rag_service.get_client()`` au même moment, ouvrent chacun un
``chromadb.PersistentClient`` et l'un d'eux reçoit
``ValueError: Could not connect to tenant default_tenant`` ; l'appel perd son contexte RAG.

Le test ouvre une base Chroma temporaire (réelle, aucune donnée de prod) et lance N fils
synchronisés par une barrière sur ``get_client()`` puis ``get_collection()``. Attendu : aucune
erreur et une seule instance de client.
"""
import threading

import chromadb
import pytest

from app.services import rag_service


@pytest.fixture
def base_chroma_temporaire(tmp_path, monkeypatch):
    chemin = str(tmp_path / "chroma")
    client = chromadb.PersistentClient(path=chemin)
    nom = rag_service.COLLECTIONS["business"]["name"]
    client.get_or_create_collection(nom)
    # Le cache système de chromadb garderait l'instance ouverte ci-dessus : on l'oublie pour
    # que les fils partent d'un processus « froid », comme le worker au démarrage.
    from chromadb.api.shared_system_client import SharedSystemClient
    SharedSystemClient.clear_system_cache()
    monkeypatch.setattr(rag_service, "CHROMA_PATH", chemin)
    monkeypatch.setattr(rag_service, "_client", None)
    monkeypatch.setattr(rag_service, "_collections", {})
    yield chemin
    SharedSystemClient.clear_system_cache()


def _lancer(n, cible):
    barriere = threading.Barrier(n)
    erreurs, resultats = [], []

    def fil():
        barriere.wait()
        try:
            resultats.append(cible())
        except Exception as e:  # noqa: BLE001 — on veut voir l'erreur exacte
            erreurs.append(f"{type(e).__name__}: {e}")

    fils = [threading.Thread(target=fil) for _ in range(n)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    return erreurs, resultats


@pytest.mark.parametrize("essai", range(5))
def test_get_client_concurrent_une_seule_instance_sans_erreur(base_chroma_temporaire, essai):
    erreurs, clients = _lancer(16, rag_service.get_client)
    assert erreurs == []
    assert len({id(c) for c in clients}) == 1


@pytest.mark.parametrize("essai", range(5))
def test_get_collection_concurrent_sans_erreur(base_chroma_temporaire, essai):
    erreurs, collections = _lancer(16, lambda: rag_service.get_collection("business"))
    assert erreurs == []
    assert len(collections) == 16
    assert len({id(c) for c in collections}) == 1


def test_get_openai_client_concurrent_une_seule_instance(monkeypatch):
    """Même défaut, lu dans le même fichier : ``get_openai_client`` sans verrou."""
    import openai

    crees = []

    class FauxOpenAI:
        def __init__(self, api_key):
            import time
            time.sleep(0.05)  # la construction prend du temps : la fenêtre de course s'ouvre
            crees.append(self)

    monkeypatch.setattr(openai, "OpenAI", FauxOpenAI)
    monkeypatch.setattr(rag_service.settings, "OPENAI_API_KEY", "dh-test-fake-openai")
    monkeypatch.setattr(rag_service, "_openai_client", None)
    erreurs, clients = _lancer(8, rag_service.get_openai_client)
    assert erreurs == []
    assert len(crees) == 1
    assert len({id(c) for c in clients}) == 1
