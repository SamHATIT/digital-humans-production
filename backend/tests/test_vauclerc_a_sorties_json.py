"""Correctifs Vauclerc — lot A : les livrables d'Aisha et de Jordan sont analysés.

Constat (exécution 198, livrables 1253 et 1255) : rangés `{"raw_markdown": "```json …```"}`.
`salesforce_devops.py` et `salesforce_data_migration.py` gardaient la réponse brute ; Lucas
l'analysait, mais rangeait un échec d'analyse en silence (`{"raw_content", "parse_error"}`),
et la section 10 du SDS sortait vide sans rien dire.

Règle (mission §1.A) : le JSON entre balises est analysé par UNE fonction commune ; un échec
d'analyse est dit (l'agent rend `success: False` avec la cause), jamais rangé en silence.

Second constat (lu dans le code, puis exécuté ici) : les sections 12.7 « Testing Strategy » et
12.8 « Release Schedule » du SDS lisent `testing_strategy` et `release_schedule` dans le
livrable de Jordan, mais le prompt `jordan_devops/spec` ne demandait aucune de ces deux clés.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]

JORDAN = {
    "artifact_id": "DEVOPS-001",
    "environment_strategy": {"environments": [{"name": "DEV"}]},
    "metadata_inventory": [{"component_type": "CustomObject", "components": ["Commande__c"]}],
    "deployment_sequence": [{"phase": 1, "name": "Objets"}],
    "testing_strategy": {"unit_testing": {"coverage": "85 % minimum MARQUE-12-7"}},
    "release_schedule": {"cadence": "Toutes les deux semaines MARQUE-12-8",
                         "maintenance_window": "Samedi 22 h",
                         "release_phases": [], "hotfix_process": "Branche hotfix"},
}
AISHA = {"artifact_id": "DATA-001", "data_assessment": {"source_systems": [{"name": "ERP"}]},
         "migration_strategy": {"approach": "Big bang MARQUE-9"}}
LUCAS = {"artifact_id": "TRAIN-001", "curriculum": [{"module_id": "M1", "title": "Commandes"}]}


def _en_balises(obj) -> str:
    return "Voici la spécification :\n```json\n" + json.dumps(obj, ensure_ascii=False, indent=2) + "\n```\n"


def _agent(nom, monkeypatch, reponse):
    if nom == "jordan":
        from agents.roles.salesforce_devops import DevOpsAgent as C
        mode = "spec"
    elif nom == "aisha":
        from agents.roles.salesforce_data_migration import DataMigrationAgent as C
        mode = "spec"
    else:
        from agents.roles.salesforce_trainer import TrainerAgent as C
        mode = "sds_strategy"
    agent = C()
    monkeypatch.setattr(agent, "_call_llm", lambda *a, **k: (reponse, 10, 5, "faux", "faux"))
    monkeypatch.setattr(agent, "_get_rag_context", lambda *a, **k: "")
    monkeypatch.setattr(agent, "_log_interaction", lambda *a, **k: None)
    return agent.run({"mode": mode, "input_content": json.dumps({"project": {"name": "x"}}),
                      "execution_id": 1, "project_id": 1})


@pytest.mark.parametrize("nom,attendu", [("jordan", JORDAN), ("aisha", AISHA), ("lucas", LUCAS)])
def test_le_json_entre_balises_est_analyse(nom, attendu, monkeypatch):
    sortie = _agent(nom, monkeypatch, _en_balises(attendu))
    assert sortie["success"] is True, sortie.get("error")
    assert sortie["content"] == attendu, "le livrable doit être l'objet analysé, pas la réponse brute"
    assert "raw_markdown" not in sortie["content"]


@pytest.mark.parametrize("nom", ["jordan", "aisha", "lucas"])
def test_une_reponse_illisible_est_un_echec_dit(nom, monkeypatch):
    sortie = _agent(nom, monkeypatch, "```json\n{\"artifact_id\": \"X\", \"oubli\" \"virgule\"}\n```")
    assert sortie["success"] is False, "un JSON illisible ne doit pas devenir un livrable"
    assert "JSON" in sortie["error"] and nom in sortie["error"].lower(), sortie["error"]


@pytest.mark.parametrize("nom", ["jordan", "aisha", "lucas"])
def test_controle_positif_json_sans_balises(nom, monkeypatch):
    """Contrôle : un JSON nu (sans balises) reste accepté."""
    sortie = _agent(nom, monkeypatch, json.dumps({"artifact_id": "NU"}))
    assert sortie["success"] is True and sortie["content"] == {"artifact_id": "NU"}


def test_fonction_commune():
    from app.services.sortie_json import lire_sortie_json, SortieIllisibleError
    assert lire_sortie_json(_en_balises({"a": [1, 2]}), "jordan") == {"a": [1, 2]}
    # une chaîne contenant des balises dans une valeur ne coupe pas l'objet
    obj = {"note": "exemple : ```bash\nsf deploy\n```", "n": 1}
    assert lire_sortie_json(_en_balises(obj), "jordan") == obj
    with pytest.raises(SortieIllisibleError):
        lire_sortie_json("pas de JSON ici", "aisha")
    with pytest.raises(SortieIllisibleError):
        lire_sortie_json("```json\n[1, 2]\n```", "aisha")   # un objet est attendu
    # un JSON tronqué n'est pas « réparé » en silence (il manquerait la fin)
    with pytest.raises(SortieIllisibleError):
        lire_sortie_json('```json\n{"a": [1, 2], "b": {"c": "coup', "jordan")


# ── Rendu du SDS : sections 9 et 12 depuis le livrable analysé ─────────────────

@pytest.fixture
def exec196(db_session):
    from tests.f1_donnees import charger_exec196
    return charger_exec196(db_session)


def _livrable(db, type_, contenu):
    from app.models.agent_deliverable import AgentDeliverable
    d = AgentDeliverable(execution_id=196, agent_id=2, deliverable_type=type_,
                         content=json.dumps({"content": contenu}, ensure_ascii=False))
    db.add(d); db.commit()
    return d.id


def _sds(execution_id=196):
    outils = str(RACINE / "tools")
    if outils not in sys.path:
        sys.path.insert(0, outils)
    from build_sds import build_sds
    return build_sds(execution_id)


def _sous_section(html, ident):
    debut = html.index(f"id='{ident}'")
    fin = html.find("<h2 id='sub-", debut + 10)
    return html[debut:fin if fin != -1 else len(html)]


def test_sds_sections_12_7_et_12_8_remplies_depuis_le_livrable_analyse(exec196, db_session):
    _livrable(db_session, "devops_devops_specifications", JORDAN)
    _livrable(db_session, "data_data_specifications", AISHA)
    html = _sds()
    assert "MARQUE-12-7" in _sous_section(html, "sub-12-7")
    assert "MARQUE-12-8" in _sous_section(html, "sub-12-8")
    assert "Commande__c" in _sous_section(html, "sub-12-2")
    assert "MARQUE-9" in html


def test_sds_lit_encore_les_anciens_livrables_raw_markdown(exec196, db_session):
    """Contrôle : les livrables déjà en base (196 : `raw_markdown` entre balises) se rendent encore."""
    _livrable(db_session, "devops_devops_specifications", {"raw_markdown": _en_balises(JORDAN)})
    html = _sds()
    assert "MARQUE-12-7" in _sous_section(html, "sub-12-7")


def test_le_prompt_de_jordan_demande_les_cles_des_sections_12_7_et_12_8():
    from prompts.prompt_service import PromptService
    texte = PromptService().render("jordan_devops", "spec", {"requirements": "{}"})
    assert '"testing_strategy"' in texte, "12.7 lit testing_strategy : le prompt doit la demander"
    assert '"release_schedule"' in texte, "12.8 lit release_schedule : le prompt doit la demander"
    for cle in ("cadence", "maintenance_window", "release_phases", "hotfix_process",
                "unit_testing", "integration_testing", "uat_testing"):
        assert f'"{cle}"' in texte, cle
