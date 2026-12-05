"""Mission F1 — F1.1 (suite) : un appel LLM en échec ne devient jamais un livrable vide « réussi ».

Constat (rejeu Bolt de l'exécution 196, 05/12 21:02) : l'expert QA (Elena) a rendu
`success: True` avec `content = {"raw_markdown": ""}`, 0 jeton, après 600,7 s. Le
fournisseur local avait dépassé son délai (httpx, 600 s) ; le routeur a rendu
`success=False` avec l'erreur. `_call_llm` lisait `response["content"]` sans regarder
`success` — comme les 11 agents (grep : aucun ne testait le `success` de l'appel).
L'orchestrateur aurait enregistré un livrable QA vide comme réussi.
"""
import json
import re
from pathlib import Path

import pytest

AGENTS = Path(__file__).resolve().parents[1] / "agents"
ECHEC = {"success": False, "error": "ReadTimeout('')", "content": "", "tokens_used": 0,
         "input_tokens": 0, "output_tokens": 0, "model": "nemotron-bolt", "provider": "local",
         "cost_usd": 0.0}


def test_exiger_reponse_refuse_un_echec_et_un_contenu_vide():
    from app.services.llm_service import AppelLLMEchoue, exiger_reponse
    with pytest.raises(AppelLLMEchoue, match="ReadTimeout"):
        exiger_reponse(dict(ECHEC), "elena")
    with pytest.raises(AppelLLMEchoue, match="vide"):
        exiger_reponse({"success": True, "content": "  "}, "elena")


def test_controle_negatif_une_reponse_valide_passe():
    from app.services.llm_service import exiger_reponse
    r = {"success": True, "content": "{\"a\": 1}"}
    assert exiger_reponse(r, "elena") is r


EXPERTS = [
    ("salesforce_qa_tester", "QATesterAgent", "spec"),
    ("salesforce_devops", "DevOpsAgent", "spec"),
    ("salesforce_data_migration", "DataMigrationAgent", "spec"),
    ("salesforce_trainer", "TrainerAgent", "sds_strategy"),
]


@pytest.mark.parametrize("module,classe,mode", EXPERTS)
def test_expert_dont_l_appel_echoue_ne_rend_pas_un_succes_vide(module, classe, mode, monkeypatch):
    import importlib
    from app.services import llm_service
    mod = importlib.import_module(f"agents.roles.{module}")
    monkeypatch.setattr(mod, "generate_llm_response", lambda *a, **k: dict(ECHEC))
    monkeypatch.setattr(llm_service, "generate_llm_response", lambda *a, **k: dict(ECHEC))
    entree = {"project": {"name": "P"}, "architecture": {}, "use_cases": [], "wbs": {}, "gaps": [],
              "focus": "quality_assurance"}
    res = getattr(mod, classe)().run({"mode": mode, "input_content": json.dumps(entree), "execution_id": 0})
    assert res.get("success") is False, f"{classe} : échec LLM rendu comme succès ({str(res)[:200]})"
    assert "ReadTimeout" in str(res.get("error")), res.get("error")


def test_chaque_appel_llm_des_agents_est_controle():
    """Garde structurelle : chaque `generate_llm_response(` d'un agent est suivi de
    `exiger_reponse(` dans les 25 lignes."""
    fautifs = []
    for f in sorted([AGENTS / "base.py", *(AGENTS / "roles").glob("*.py")]):
        lignes = f.read_text(encoding="utf-8").splitlines()
        for i, l in enumerate(lignes):
            if re.search(r"\bgenerate_llm_response\(", l) and not l.lstrip().startswith(("#", "def ")) \
                    and "import" not in l:
                if not any("exiger_reponse(" in x for x in lignes[i:i + 25]):
                    fautifs.append(f"{f.name}:{i + 1}")
    assert not fautifs, f"appels LLM non contrôlés : {fautifs}"
