"""G7 — sans llm_service, un agent échoue franchement : aucun repli muet vers gpt-4o-mini
(OpenAI direct) ni vers Anthropic direct (hors routeur, hors consentement, hors facturation)."""
import inspect
import sys
import types

import pytest

from agents.roles import (salesforce_admin, salesforce_data_migration, salesforce_developer_apex,
                          salesforce_developer_lwc, salesforce_qa_tester, salesforce_research_analyst,
                          salesforce_solution_architect)

MODULES = [salesforce_admin, salesforce_data_migration, salesforce_developer_apex,
           salesforce_developer_lwc, salesforce_qa_tester, salesforce_research_analyst,
           salesforce_solution_architect]


@pytest.fixture
def clients_interdits(monkeypatch):
    """Tout client OpenAI/Anthropic construit directement par un agent est noté."""
    construits = []

    class Interdit:
        def __init__(self, *a, **k):
            construits.append(type(self).__name__)
            raise AssertionError("client LLM direct construit par un agent")

    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=type("OpenAI", (Interdit,), {})))
    monkeypatch.setitem(sys.modules, "anthropic",
                        types.SimpleNamespace(Anthropic=type("Anthropic", (Interdit,), {})))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-factice")
    return construits


CAS_METHODES = [
    (salesforce_qa_tester, "QATesterAgent", {"prompt": "p"}),
    (salesforce_data_migration, "DataMigrationAgent", {"prompt": "p"}),
    (salesforce_developer_lwc, "LWCDeveloperAgent", {"prompt": "p"}),
    (salesforce_solution_architect, "SolutionArchitectAgent", {"prompt": "p", "system_prompt": "s"}),
    (salesforce_research_analyst, "ResearchAnalystAgent", {"prompt": "p", "system_prompt": "s"}),
]


@pytest.mark.parametrize("module, classe, kwargs", CAS_METHODES, ids=[c[1] for c in CAS_METHODES])
def test_call_llm_sans_llm_service_echoue_franchement(monkeypatch, clients_interdits, module, classe, kwargs):
    monkeypatch.setattr(module, "LLM_SERVICE_AVAILABLE", False)
    agent = getattr(module, classe)()
    with pytest.raises(RuntimeError) as exc:
        agent._call_llm(**kwargs)
    assert "llm_service" in str(exc.value) and "aucun repli" in str(exc.value), str(exc.value)
    assert clients_interdits == []


CAS_FONCTIONS = [
    (salesforce_admin.generate_spec, ("req", "projet", "1")),
    (salesforce_admin.generate_build, ({"task_id": "T1", "name": "t"}, "", "1")),
    (salesforce_admin.generate_build_v2, (1, "Account", "t", {}, "1")),
    (salesforce_developer_apex.generate_spec, ("req", "projet", "1")),
    (salesforce_developer_apex.generate_build, ({"task_id": "T1", "name": "t"}, "", "1")),
    (salesforce_developer_lwc.generate_build, ({"task_id": "T1", "name": "t"}, "", "1")),
]


@pytest.mark.parametrize("fonction, args", CAS_FONCTIONS,
                         ids=[f"{f.__module__.split('.')[-1]}.{f.__name__}" for f, _ in CAS_FONCTIONS])
def test_fonctions_de_generation_sans_llm_service(monkeypatch, clients_interdits, fonction, args):
    module = sys.modules[fonction.__module__]
    monkeypatch.setattr(module, "LLM_SERVICE_AVAILABLE", False)
    # Mission versions d'API (18/12/2026) : generate_build lit la version de l'execution (son
    # projet, en base) avant l'appel LLM. Ici, pas de base : execution sans projet → coffre.
    from app.services import version_salesforce
    monkeypatch.setattr(version_salesforce, "_projet_de_l_execution", lambda eid: None)
    appel = lambda: fonction(*args)  # noqa: E731
    try:
        appel()
    except RuntimeError as e:
        assert "llm_service" in str(e) and "aucun repli" in str(e), str(e)
    except AssertionError:
        raise
    except Exception as e:  # une autre erreur AVANT l'appel LLM ne prouve rien : on le dit
        pytest.fail(f"erreur avant l'appel LLM, le test ne discrimine pas : {type(e).__name__}: {e}")
    else:
        pytest.fail("aucune erreur sans llm_service")
    assert clients_interdits == []


def test_plus_aucun_client_direct_dans_les_agents():
    for m in MODULES:
        src = inspect.getsource(m)
        assert "gpt-4o-mini" not in src and "from openai import" not in src, m.__name__
        assert "Anthropic(api_key" not in src, m.__name__


# ─────────────────────────────────────────────────────────────────────
# G7 — le journal garde le prompt complet (l'entrée d'Elena sur 196 : ~310 000 caractères)
# ─────────────────────────────────────────────────────────────────────
def test_le_journal_garde_le_prompt_et_la_reponse_complets(monkeypatch):
    from app.services import llm_logger
    from tests.test_f1_6_comptage_jetons import _SessionFactice
    lignes = []
    monkeypatch.setattr(llm_logger, "SessionLocal", lambda: _SessionFactice(lignes))
    monkeypatch.setattr(llm_logger, "DB_AVAILABLE", True)
    prompt = "P" * 310_000 + "FIN"
    reponse = "R" * 600_000 + "FIN"
    llm_logger.log_llm_interaction(agent_id="elena", prompt=prompt, response=reponse,
                                   rag_context="C" * 60_000, tokens_input=1, tokens_output=1)
    assert lignes[0].prompt == prompt  # rejouable tel quel
    assert lignes[0].response == reponse
    assert len(lignes[0].rag_context) == 60_000


@pytest.mark.parametrize("module, classe", [(salesforce_qa_tester, "QATesterAgent"),
                                            (salesforce_data_migration, "DataMigrationAgent"),
                                            (salesforce_developer_lwc, "LWCDeveloperAgent")])
def test_le_fournisseur_rapporte_est_celui_qui_a_servi(monkeypatch, module, classe):
    """Un appel servi par Bolt n'est pas journalisé « anthropic »."""
    monkeypatch.setattr(module, "LLM_SERVICE_AVAILABLE", True)
    monkeypatch.setattr(module, "generate_llm_response", lambda **kw: {
        "success": True, "content": "x", "tokens_used": 3, "input_tokens": 1,
        "model": "nemotron-bolt", "provider": "gpu_nemotron", "cost_usd": 0.0}, raising=False)
    sortie = getattr(module, classe)()._call_llm(prompt="p")
    assert sortie[3:5] == ("nemotron-bolt", "gpu_nemotron")
