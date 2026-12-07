"""Mission F1 — F1.2 : un agent ne reçoit jamais une entrée coupée sans le savoir.

Constat sur l'exécution 196 : les experts recevaient `json.dumps(common_context)[:25000]`.
Ils voyaient le projet et le début du modèle de données, mais aucun flow, aucune
classe Apex et aucun cas d'usage, sans que le prompt le dise. Lucas recevait la
conception coupée à 8 000 caractères, les cas d'usage à 5 000 et le WBS à 3 000.
"""
import gzip
import json
from pathlib import Path

import pytest

from app.services import entree_bornee as eb

FIXTURE = Path(__file__).parent / "fixtures" / "f1_exec196.json.gz"


@pytest.fixture(scope="module")
def contexte_196():
    d = json.load(gzip.open(FIXTURE))
    lignes = {r["id"]: r for r in d["agent_deliverables"]}

    def contenu(i):
        c = lignes[i]["content"]
        c = json.loads(c) if isinstance(c, str) else c
        return c.get("content", c)

    ucs = [i["content_parsed"] for i in sorted(d["deliverable_items"], key=lambda i: i["id"])
           if i.get("item_type") == "use_case" and i.get("parse_success")]
    p = d["projects"][0]
    return {
        "project": {"name": p["name"], "description": p.get("description") or "",
                    "requirements": p.get("business_requirements") or "", "product": "", "compliance": ""},
        "architecture": contenu(1222),
        "use_cases": ucs,
        "gaps": contenu(1224)["gaps"],
        "wbs": contenu(1225),
    }


# ── Règle de base ───────────────────────────────────────────────────────────

def test_une_entree_qui_tient_passe_telle_quelle():
    assert eb.borner("abc", 10, "x") == "abc"


def test_une_entree_coupee_est_declaree():
    texte = "\n".join(f"ligne {i}" for i in range(1000))
    sortie = eb.borner(texte, 100, "conception")
    assert sortie.startswith("ligne 0")
    assert "conception" in sortie and str(len(texte)) in sortie
    assert eb.CLE_DEMANDE in sortie, "le prompt dit comment demander ce qui manque"
    corps = sortie.split(eb.DEBUT_NOTE)[0]
    assert len(corps) <= 100 and corps.endswith("\n"), "coupe à une fin de ligne"


def test_une_liste_reduite_nomme_les_omis():
    ucs = [{"id": f"UC-{i:02d}"} for i in range(20)]
    gardes, note = eb.liste_bornee(ucs, 15, "UC non couvertes")
    assert len(gardes) == 15
    for i in range(15, 20):
        assert f"UC-{i:02d}" in note
    assert eb.CLE_DEMANDE in note
    assert eb.liste_bornee(ucs, 30, "x") == (ucs, "")


# ── Experts : règle écrite par sujet ────────────────────────────────────────

FLOWS_196 = 21


def test_elena_voit_tous_les_flows_tous_les_uc_et_le_wbs(contexte_196):
    texte = eb.entree_expert(contexte_196, "quality_assurance")
    for f in contexte_196["architecture"]["automation_design"]["flows"]:
        assert f["api_name"] in texte
    for uc in contexte_196["use_cases"]:
        assert uc["id"] in texte
        for critere in uc.get("acceptance_criteria") or []:
            assert critere[:60] in texte, "Elena reçoit les critères d'acceptation"
    for p in contexte_196["wbs"]["phases"]:
        for t in p["tasks"]:
            assert t["id"] in texte
    assert len(texte) <= eb.LIMITE_EXPERT


def test_ce_qui_est_resume_est_declare(contexte_196):
    texte = eb.entree_expert(contexte_196, "quality_assurance")
    notes = json.loads(texte)["_input_notes"]
    assert any("data_model" in n for n in notes), "la section résumée est nommée"
    assert any(eb.CLE_DEMANDE in n for n in notes)
    # résumé structurel : les noms d'objets restent, le détail des champs non
    co = contexte_196["architecture"]["data_model"]["custom_objects"][0]
    assert co["api_name"] in texte


def test_aisha_recoit_le_modele_de_donnees_complet(contexte_196):
    texte = eb.entree_expert(contexte_196, "data_migration")
    dm = json.loads(texte)["architecture"]["data_model"]
    assert dm == contexte_196["architecture"]["data_model"]


def test_controle_negatif_l_ancienne_coupe_ne_voyait_aucun_flow(contexte_196):
    ancien = json.dumps(contexte_196, indent=2, ensure_ascii=False)[:25000]
    assert not any(f["api_name"] in ancien
                   for f in contexte_196["architecture"]["automation_design"]["flows"])


def test_sujet_inconnu_refuse(contexte_196):
    with pytest.raises(ValueError):
        eb.entree_expert(contexte_196, "inconnu")


# ── Agents : ce que reçoit réellement le prompt ─────────────────────────────

def _prompt_capture(agent, monkeypatch, attr="_call_llm", taille=6):
    vus = []

    def faux(prompt, *a, **k):
        vus.append(prompt)
        retour = ("{}", 10, 5, "faux", "faux", 0.0)
        return retour[:taille]

    monkeypatch.setattr(agent, attr, faux)
    monkeypatch.setattr(agent, "_get_rag_context", lambda *a, **k: "", raising=False)
    return vus


@pytest.mark.parametrize("module,classe,focus,taille", [
    ("salesforce_qa_tester", "QATesterAgent", "quality_assurance", 5),
    ("salesforce_devops", "DevOpsAgent", "deployment_cicd", 5),
    ("salesforce_data_migration", "DataMigrationAgent", "data_migration", 5),
])
def test_les_experts_recoivent_l_entree_reglee(contexte_196, monkeypatch, module, classe, focus, taille):
    import importlib
    mod = importlib.import_module(f"agents.roles.{module}")
    agent = getattr(mod, classe)()
    entree = dict(contexte_196, focus=focus)
    vus = _prompt_capture(agent, monkeypatch, taille=taille)
    monkeypatch.setattr(mod, "log_llm_interaction", lambda *a, **k: None, raising=False)
    agent.run({"mode": "spec", "input_content": json.dumps(entree, ensure_ascii=False),
               "execution_id": 196, "project_id": 1})
    assert vus, "le LLM a été appelé"
    if module == "salesforce_qa_tester":
        # G3 (06/12) : la spec d'Elena est découpée ; son premier appel reçoit l'entrée
        # « socle » déclarée par elena_decoupe (les lots reçoivent entree_lot).
        from app.services import elena_decoupe
        attendu = elena_decoupe.entree_socle(entree)
    else:
        # Correctifs Vauclerc, lot B (07/12) : Jordan et Aisha reçoivent l'extrait de leur sujet
        # (extraits_experts), qui remplace pour eux la règle F1.2 (liste coupée en fin d'entrée).
        from app.services import extraits_experts
        attendu = extraits_experts.texte_expert(entree, focus)
    assert attendu in vus[0]


def test_lucas_recoit_des_entrees_declarees(contexte_196, monkeypatch):
    from agents.roles import salesforce_trainer as mod
    agent = mod.TrainerAgent()
    vus = []
    monkeypatch.setattr(agent, "_call_llm", lambda prompt, *a, **k: (vus.append(prompt) or ("{}", 10, 5, "f", "f")))
    monkeypatch.setattr(agent, "_get_rag_context", lambda *a, **k: "", raising=False)
    monkeypatch.setattr(mod, "log_llm_interaction", lambda *a, **k: None, raising=False)
    entree = dict(contexte_196, focus="training_adoption")
    agent.run({"mode": "sds_strategy", "input_content": json.dumps(entree, ensure_ascii=False),
               "execution_id": 196, "project_id": 1})
    assert vus
    prompt = vus[0]
    for lwc in contexte_196["architecture"]["ui_components"]["lwc_components"]:
        assert lwc["name"] in prompt
    for uc in contexte_196["use_cases"]:
        assert uc["id"] in prompt
    assert eb.CLE_DEMANDE in prompt


def test_emma_fix_instructions_nomme_toutes_les_uc_non_couvertes():
    from agents.roles.salesforce_research_analyst import ResearchAnalystAgent
    import inspect
    src = inspect.getsource(ResearchAnalystAgent)
    assert "uncovered_ucs[:15]" not in src


def test_plus_de_coupe_muette_dans_les_agents_de_la_chaine_sds():
    racine = Path(__file__).parents[1]
    fichiers = {
        "agents/roles/salesforce_qa_tester.py": ["input_content[:25000]"],
        "agents/roles/salesforce_devops.py": ["input_content[:25000]"],
        "agents/roles/salesforce_data_migration.py": ["input_content[:25000]"],
        "agents/roles/salesforce_trainer.py": ["solution_design[:8000]", "use_cases[:5000]", "wbs[:3000]"],
        "agents/roles/salesforce_solution_architect.py": ["solution_json[:50000]", "[:30000] if data_model_context",
                                                          "uncovered_use_cases[:15]", "use_cases[:15]"],
        "app/services/pm_orchestrator_service_v2.py": ["self._get_use_cases(execution_id, 15)"],
        "app/api/routes/hitl_routes.py": ['(deliverable.content or "")[:8000]'],
    }
    for f, motifs in fichiers.items():
        src = (racine / f).read_text()
        for m in motifs:
            assert m not in src, f"{f} : coupe muette restante « {m} »"
