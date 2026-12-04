"""Mission « coffre derrière un interrupteur » (04/12/2026), K3 — contrôle négatif.

En mode `rag` (défaut), les contextes construits par le RAG doivent rester
identiques à l'octet à ceux du code d'avant la mission (`8129f2e`).

La référence `fixtures/coffre_reference_contextes_rag.json` a été capturée sur
le code NON modifié (`COFFRE_ECRIRE_REFERENCE=1`, `git diff app/ agents/` vide)
et commitée seule, avant tout changement.

Le banc est hermétique : base Chroma temporaire (cinq collections, documents
publics et documents privés des projets 7 et 8), embeddings et reranker
déterministes, aucun réseau. Il couvre les quatre portes du RAG
(`query_collection`, `query_rag`, `get_salesforce_context`, `get_code_context`),
le `_get_rag_context` réel des neuf agents qui consultent la connaissance, et
la recherche du concierge de Sophie.
"""
import hashlib
import json
import os
from pathlib import Path

import pytest

pytest.importorskip("chromadb")

from app.services import rag_service  # noqa: E402

REFERENCE = Path(__file__).parent / "fixtures" / "coffre_reference_contextes_rag.json"

DOCS_PUBLICS = {
    "technical": [
        "Apex governor limits: 100 SOQL queries per synchronous transaction, 150 DML statements.",
        "Bulkify triggers: never put SOQL or DML inside a for loop over Trigger.new.",
        "Master-Detail relationships support roll-up summary fields; Lookup relationships do not.",
        "Salesforce DX: sf project deploy start deploys source to an org.",
        "Lightning Web Components use @wire to read data reactively.",
    ],
    "operations": [
        "Validation rules run before the record is saved and block the save when the formula is true.",
        "Data Loader handles up to 5 million records; use Bulk API 2.0 for large volumes.",
        "Change sets move metadata between related orgs only.",
    ],
    "business": [
        "User adoption: train champions first, then roll out by team.",
        "Case management: assignment rules route cases to queues.",
        "Opportunity stages map to the sales process.",
    ],
    "apex": [
        "public with sharing class AccountService { public static void run(List<Account> a) {} }",
        "@IsTest private class AccountServiceTest { @IsTest static void t() { Test.startTest(); Test.stopTest(); } }",
        "public class Queue implements Queueable { public void execute(QueueableContext c) {} }",
    ],
    "lwc": [
        "import { LightningElement, wire } from 'lwc';",
        "export default class Hello extends LightningElement { @api recordId; }",
    ],
}
DOCS_PRIVES = {
    7: {"business": ["PROJET-7 : le client veut des dossiers de formation par agence."],
        "technical": ["PROJET-7 : contrainte, pas de code Apex dans les triggers de Case."]},
    8: {"technical": ["PROJET-8 : secret du projet 8, ne doit jamais sortir ailleurs."]},
}


def _vecteur(texte: str) -> list:
    """Embedding déterministe (8 dimensions) dérivé du texte."""
    h = hashlib.sha256(texte.encode("utf-8")).digest()
    return [b / 255.0 for b in h[:8]]


class _FauxReranker:
    """Score déterministe : proportion de mots de la requête présents."""

    def predict(self, paires):
        scores = []
        for q, d in paires:
            mots = [m for m in q.lower().split() if len(m) > 2]
            d_bas = d.lower()
            touche = sum(1 for m in mots if m in d_bas)
            # départage stable par empreinte
            depart = int(hashlib.md5(d.encode()).hexdigest()[:4], 16) / 1e6
            scores.append(touche / max(1, len(mots)) + depart)
        return scores


@pytest.fixture
def banc_rag(tmp_path, monkeypatch):
    import chromadb

    monkeypatch.delenv("DH_SOURCE_CONNAISSANCE", raising=False)
    chemin = str(tmp_path / "chroma_coffre_ref")
    client = chromadb.PersistentClient(path=chemin)
    for cle, info in rag_service.COLLECTIONS.items():
        coll = client.create_collection(name=info["name"], embedding_function=None)
        ids, docs, vecs, metas = [], [], [], []
        for i, d in enumerate(DOCS_PUBLICS[cle]):
            ids.append(f"pub-{cle}-{i}")
            docs.append(d)
            vecs.append(_vecteur(d))
            metas.append({"source": f"/docs/{cle}_{i}.txt", "visibility": "public",
                          "name": f"{cle}_{i}", "pattern": "p" + str(i)})
        for pid, par_coll in DOCS_PRIVES.items():
            for i, d in enumerate(par_coll.get(cle, [])):
                ids.append(f"priv-{pid}-{cle}-{i}")
                docs.append(d)
                vecs.append(_vecteur(d))
                metas.append({"source": f"projet{pid}_{i}.pdf", "visibility": "private",
                              "project_id": str(pid), "document_id": str(100 + i)})
        coll.add(ids=ids, documents=docs, embeddings=vecs, metadatas=metas)

    monkeypatch.setattr(rag_service, "CHROMA_PATH", chemin, raising=True)
    monkeypatch.setattr(rag_service, "_client", None, raising=False)
    monkeypatch.setattr(rag_service, "_collections", {}, raising=False)
    monkeypatch.setattr(rag_service, "_collections_classees", {}, raising=False)
    monkeypatch.setattr(rag_service, "_collections_non_classees", {}, raising=False)
    monkeypatch.setattr(rag_service, "get_openai_embedding", lambda text: _vecteur(text))
    monkeypatch.setattr(rag_service, "get_nomic_embedding", lambda text, is_query=True: _vecteur(text))
    monkeypatch.setattr(rag_service, "get_reranker", lambda: _FauxReranker())
    monkeypatch.setattr(rag_service, "signaler_rag_indisponible", lambda cle, err: None)
    return chemin


def _agents():
    """Les neuf agents qui appellent `_get_rag_context`, avec leurs arguments."""
    from agents.roles.salesforce_admin import AdminAgent
    from agents.roles.salesforce_business_analyst import BusinessAnalystAgent
    from agents.roles.salesforce_data_migration import DataMigrationAgent
    from agents.roles.salesforce_developer_apex import ApexDeveloperAgent
    from agents.roles.salesforce_developer_lwc import LWCDeveloperAgent
    from agents.roles.salesforce_devops import DevOpsAgent
    from agents.roles.salesforce_qa_tester import QATesterAgent
    from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
    from agents.roles.salesforce_trainer import TrainerAgent

    br = {"category": "Service", "title": "Gestion des dossiers",
          "description": "Les conseillers traitent les Case et les comptes Account."}
    design = {"use_cases": [{"title": "Créer un Case pour un Contact"}],
              "project_summary": "Service client, Account et Opportunity."}
    return [
        ("raj_admin", AdminAgent, ()),
        ("olivia_ba", BusinessAnalystAgent, (br,)),
        ("aisha_data", DataMigrationAgent, ()),
        ("diego_apex", ApexDeveloperAgent, ()),
        ("zara_lwc", LWCDeveloperAgent, ()),
        ("jordan_devops", DevOpsAgent, ()),
        ("elena_qa", QATesterAgent, ()),
        ("marcus_architecte", SolutionArchitectAgent, (design,)),
        ("marcus_architecte_generique", SolutionArchitectAgent, ({"use_cases": [], "project_summary": "x"},)),
        ("lucas_trainer", TrainerAgent, ()),
    ]


def _capturer() -> dict:
    sortie = {}
    for cle in rag_service.COLLECTIONS:
        for pid in (None, 7):
            docs, metas = rag_service.query_collection(cle, "governor limits case", 4, project_id=pid)
            sortie[f"query_collection|{cle}|{pid}"] = {"docs": docs, "metas": metas}
    for agent_type in ("default", "pm", "ba", "architect", "apex_developer", "lwc_developer",
                       "admin", "qa_tester", "devops", "data_migration", "trainer"):
        for pid in (None, 7, 8):
            for rerank in (True, False):
                r = rag_service.query_rag("Apex triggers bulk governor Case", n_results=3,
                                          agent_type=agent_type, use_reranking=rerank,
                                          n_candidates=12, project_id=pid)
                # `sources` est construit par `list(set(...))` : son ordre dépend
                # de PYTHONHASHSEED, pas du code. Seul l'ordre est normalisé.
                r = dict(r, sources=sorted(r["sources"]))
                sortie[f"query_rag|{agent_type}|{pid}|{rerank}"] = r
        sortie[f"get_salesforce_context|{agent_type}"] = rag_service.get_salesforce_context(
            "Salesforce validation rules data loader", n_results=4, agent_type=agent_type, project_id=7)
    for langage in ("apex", "lwc"):
        for pid in (None, 7):
            sortie[f"get_code_context|{langage}|{pid}"] = rag_service.get_code_context(
                "wire queueable test", langage, 3, project_id=pid)
    for nom, classe, args in _agents():
        agent = classe.__new__(classe)
        for pid in (0, 7):
            sortie[f"agent|{nom}|{pid}"] = agent._get_rag_context(*args, project_id=pid)
    from app.services.sophie_concierge_service import _recherche_rag
    sortie["concierge|_recherche_rag"] = _recherche_rag("Agentforce et Data Cloud pour le service client")
    return sortie


def _canonique(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8")


def test_mode_rag_contextes_identiques_a_l_octet_a_la_reference(banc_rag):
    capture = json.loads(_canonique(_capturer()))
    if os.environ.get("COFFRE_ECRIRE_REFERENCE") == "1":
        REFERENCE.write_bytes(_canonique(capture))
        pytest.skip("référence écrite")
    reference = json.loads(REFERENCE.read_bytes())
    assert set(capture) == set(reference)
    differences = [k for k in reference if capture[k] != reference[k]]
    assert not differences, f"contextes modifiés en mode rag : {differences[:10]}"
    assert _canonique(capture) == REFERENCE.read_bytes()


def test_la_reference_n_est_pas_vide(banc_rag):
    """Garde-fou de la règle 2 : une référence vide serait identique à tout."""
    reference = json.loads(REFERENCE.read_bytes())
    agents = {k: v for k, v in reference.items() if k.startswith("agent|")}
    assert len(agents) == 20
    assert sum(1 for v in agents.values() if "--- Source:" in v) >= 18
    assert any("PROJET-7" in v for k, v in agents.items() if k.endswith("|7"))
    assert not any("PROJET-8" in json.dumps(v) for k, v in reference.items() if "|7" in k)
    assert "Source:" not in reference["concierge|_recherche_rag"] and reference["concierge|_recherche_rag"]
