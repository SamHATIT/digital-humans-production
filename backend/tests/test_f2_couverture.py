"""Mission F2 (05/12/2026) — un calcul de couverture qui dit vrai.

Constats mesurés sur l'exécution 196 (rapports 1218 et 1223) :
- objets cherchés dans `data_model` seulement : les métadonnées Agentforce que Marcus
  décrit dans `automation_design` (GenAiPromptTemplate, AiAuthoringBundle…) sont « manquantes » ;
- automatisations comparées mot à mot (phrase d'Olivia contre nom de flow) → 0 % ;
- la fusion AD-06 (Offer_Priority__mdt + Parametre_SLA__mdt → Offer_SLA_Setting__mdt) est lue
  comme deux manques ;
- `fix_instructions` invente des absences et classe « low » une exigence MUST (BR-018).

Données : jeu versionné de 196 (`tests/fixtures/f1_exec196.json.gz`), conceptions 1217 (avant
révision) et 1222 (après). Aucun appel réseau : le modèle est simulé là où il intervient.
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.f1_donnees import contenu_livrable, donnees_exec196

RACINE = Path(__file__).resolve().parents[2]
COFFRE = Path(os.environ.get("DH_COFFRE_SF", "/root/workspace/coffre-sf/coffre"))


@pytest.fixture(scope="module")
def data():
    return donnees_exec196()


@pytest.fixture(scope="module")
def ucs(data):
    return [i["content_parsed"] for i in data["deliverable_items"] if i["item_type"] == "use_case"]


@pytest.fixture(scope="module")
def brs(data):
    return [{"id": b["br_id"], "priority": b["priority"]} for b in data["business_requirements"]]


@pytest.fixture(scope="module")
def ref():
    from app.services import referentiel_sf
    return referentiel_sf.charger()


# ── F2.1 Référentiel officiel ───────────────────────────────────────────────

def test_f21_referentiel_tire_du_coffre_avec_la_casse_officielle(ref):
    assert ref.officiel("casemilestone") == "CaseMilestone"
    assert ref.officiel("GENAIPROMPTTEMPLATE") == "GenAiPromptTemplate"
    assert ref.officiel("aiauthoringbundle") == "AiAuthoringBundle"
    assert ref.officiel("Flow") == "Flow"
    assert ref.officiel("ApexClass") == "ApexClass"
    assert ref.est_objet("Case") and not ref.est_type("Case")
    assert ref.est_type("GenAiPlugin") and not ref.est_objet("GenAiPlugin")
    v = ref.version
    assert v["empreinte_sha256"] and v["releases"] == ["Winter '27"]
    assert ref.comptes["objets_standard"] > 1600 and ref.comptes["types_metadonnees"] > 700


def test_f21_familles_associees_et_noms_inconnus(ref):
    assert ref.officiel("leadhistory") == "LeadHistory"      # famille StandardObjectName History
    assert ref.officiel("CaseShare") == "CaseShare"
    assert ref.officiel("Price Rule") is None
    assert ref.officiel("Truc_Inexistant") is None
    assert ref.nature("Invoice__c") == "personnalise"
    assert ref.nature("Offer_SLA_Setting__mdt") == "personnalise"


def test_f21_complement_par_l_org_du_projet():
    from app.services import referentiel_sf
    r = referentiel_sf.charger(objets_org=["SBQQ__Quote__c", "Mon_Objet_Org"])
    assert r.officiel("mon_objet_org") == "Mon_Objet_Org"
    assert r.nature("Mon_Objet_Org") == "org"
    assert referentiel_sf.charger().officiel("Mon_Objet_Org") is None


@pytest.mark.skipif(not COFFRE.is_dir(), reason="coffre absent de cette machine")
def test_f21_referentiel_versionne_regenerable_et_a_jour():
    r = subprocess.run([sys.executable, str(RACINE / "tools" / "construire_referentiel_sf.py"), "--verifier",
                        "--coffre", str(COFFRE)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


# ── F2.2 Inventaire de la conception, par script ────────────────────────────

def test_f22_inventaire_type_deduit_de_la_section(data, ref):
    from app.services.couverture_typee import inventaire
    inv = inventaire(contenu_livrable(data, 1217), ref)
    par_type = inv.par_type()
    assert "DH_Draft_Reply" in par_type["GenAiPromptTemplate"]           # agentforce_design.prompt_templates
    assert "Facturation" in par_type["GenAiPlugin"]                       # sujets de l'agent
    assert "DH_Case_BeforeInsert_Intake" in par_type["Flow"]
    assert "EmailMessageTrigger" in par_type["ApexTrigger"]
    assert "Offer_SLA_Setting__mdt" in par_type["CustomObject"]
    assert "Case" in par_type["CustomObject"]
    assert "DH_Support_Agent_Tests" in par_type["AiEvaluationDefinition"]
    assert inv.erreurs == []
    for t in par_type:
        assert ref.officiel(t) == t, f"type {t} hors du référentiel"


def test_f22_metadata_type_explicite_et_standard_cites_a_part(data, ref):
    from app.services.couverture_typee import inventaire
    inv = inventaire(contenu_livrable(data, 1222), ref)
    par_type = inv.par_type()
    assert "DH_Support_Agent" in par_type["AiAuthoringBundle"]           # platform_metadata_components
    assert "Asset" in inv.standard_cites and "Asset" not in par_type["CustomObject"]


def test_f22_fusion_ad06_lue_dans_le_texte_quand_remplace_est_absent(data, ref):
    from app.services.couverture_typee import inventaire
    inv = inventaire(contenu_livrable(data, 1217), ref)
    f = {(s, x.cible, x.origine) for x in inv.fusions for s in x.sources}
    assert ("Offer_Priority__mdt", "Offer_SLA_Setting__mdt", "texte_decision") in f
    assert ("Parametre_SLA__mdt", "Offer_SLA_Setting__mdt", "texte_decision") in f


def test_f22_champ_remplace_de_marcus(ref):
    from app.services.couverture_typee import inventaire
    conception = {"data_model": {
        "custom_objects": [{"api_name": "Nouveau__c"}],
        "architecture_decisions": [{"id": "AD-01", "decision": "Renommage.",
                                    "remplace": {"Ancien__c": "Nouveau__c"}}]}}
    inv = inventaire(conception, ref)
    assert [(x.sources, x.cible, x.origine) for x in inv.fusions] == [(["Ancien__c"], "Nouveau__c", "champ_remplace")]


def test_f22_remplace_illisible_est_une_erreur_signalee(ref):
    from app.services.couverture_typee import inventaire
    conception = {"data_model": {"architecture_decisions": [{"id": "AD-01", "remplace": "Ancien__c"}]}}
    inv = inventaire(conception, ref)
    assert inv.fusions == [] and any("AD-01" in e for e in inv.erreurs)


# ── F2.3 Besoins typés côté Olivia ──────────────────────────────────────────

def test_f23_prompt_olivia_demande_un_type_officiel_par_besoin():
    import yaml
    p = yaml.safe_load((RACINE / "backend" / "prompts" / "agents" / "olivia_ba.yaml").read_text(encoding="utf-8"))
    for mode in ("generate", "generate_batch"):
        assert "sf_needs" in p["modes"][mode]["prompt"], mode
        assert "GenAiPromptTemplate" in p["modes"][mode]["prompt"], mode


def test_f23_besoins_types_explicites(ref):
    from app.services.couverture_typee import besoins
    uc = [{"id": "UC-1", "parent_br": "BR-1",
           "sf_needs": [{"type": "flow", "name": "DH_Relance"}, {"type": "GenAiPromptTemplate"},
                        {"type": "CustomObject", "name": "case"}, {"type": "Machin", "name": "X"}]}]
    bs, erreurs = besoins(uc, [{"id": "BR-1", "priority": "MUST"}], ref)
    cles = {(b.type, b.nom) for b in bs}
    assert cles == {("Flow", "DH_Relance"), ("GenAiPromptTemplate", None), ("CustomObject", "Case")}
    assert all(b.origine == "type_olivia" and b.priorite == "MUST" for b in bs)
    assert [e["nom"] for e in erreurs] == ["Machin"]


def test_f23_besoins_deduits_des_anciens_champs(ucs, brs, ref):
    from app.services.couverture_typee import besoins
    bs, erreurs = besoins(ucs, brs, ref)
    cles = {(b.type, b.nom) for b in bs}
    assert ("CustomObject", "Offer_Priority__mdt") in cles
    assert ("Flow", None) in cles and ("ValidationRule", None) in cles
    assert all(b.origine == "deduit" for b in bs)


# ── F2.4 Comparaison déterministe ───────────────────────────────────────────

def _rapport(data, ucs, brs, livrable, conception=None):
    from agents.roles.salesforce_research_analyst import generate_coverage_report_programmatic
    return generate_coverage_report_programmatic(conception or contenu_livrable(data, livrable), ucs,
                                                 business_requirements=brs)


def _manques(rapport):
    return {(e["element_type"], e["element_value"]) for e in rapport["critical_gaps"]}


@pytest.mark.parametrize("livrable", [1217, 1222])
def test_f24_aucune_metadonnee_agentforce_ni_automatisation_comptee_manquante(data, ucs, brs, livrable):
    r = _rapport(data, ucs, brs, livrable)
    noms = {v for _, v in _manques(r)}
    for n in ("GenAiPromptTemplate", "GenAiPlugin", "GenAiFunction", "Flow", "ValidationRule", "ApexClass"):
        assert n not in noms, (livrable, n)
    if livrable == 1222:
        assert r["by_category"]["automation"]["score"] == pytest.approx(100.0)


def test_f24_fusion_ad06_vaut_correspondance(data, ucs, brs):
    r = _rapport(data, ucs, brs, 1217)
    noms = {v for _, v in _manques(r)}
    assert "Offer_Priority__mdt" not in noms and "Parametre_SLA__mdt" not in noms
    couverts = {b["nom"]: b for b in r["besoins"] if b["statut"] == "couvert"}
    assert couverts["Offer_Priority__mdt"]["par"] == "fusion"
    assert couverts["Offer_Priority__mdt"]["element"] == "Offer_SLA_Setting__mdt"


def test_f24_meme_entree_meme_score(data, ucs, brs):
    a = _rapport(data, ucs, brs, 1217)
    b = _rapport(data, ucs, brs, 1217, conception=copy.deepcopy(contenu_livrable(data, 1217)))
    assert a["overall_score"] == b["overall_score"]
    assert json.dumps(a["critical_gaps"], sort_keys=True) == json.dumps(b["critical_gaps"], sort_keys=True)


def test_f24_nom_absent_du_referentiel_est_une_erreur_pas_un_manque(ref):
    from agents.roles.salesforce_research_analyst import generate_coverage_report_programmatic
    uc = [{"id": "UC-1", "sf_objects": ["Case", "Price Rule", "Objet_Fantome"]}]
    r = generate_coverage_report_programmatic({"data_model": {"standard_objects": [{"api_name": "Case"}]}}, uc)
    assert _manques(r) == set()
    assert {e["nom"] for e in r["erreurs_referentiel"]} == {"Price Rule", "Objet_Fantome"}


def test_f24_controle_negatif_retirer_dh_draft_reply_fait_apparaitre_le_manque(data, ucs, brs):
    conception = copy.deepcopy(contenu_livrable(data, 1222))
    uc = copy.deepcopy(ucs) + [{"id": "UC-999-01", "parent_br": "BR-018",
                                "sf_needs": [{"type": "GenAiPromptTemplate", "name": "DH_Draft_Reply"}]}]
    assert ("GenAiPromptTemplate", "DH_Draft_Reply") not in _manques(_rapport(data, uc, brs, 1222, conception))

    def retirer(o):
        if isinstance(o, dict):
            return {k: retirer(v) for k, v in o.items()
                    if not (isinstance(v, str) and v == "DH_Draft_Reply" and k in ("api_name", "developer_name"))}
        if isinstance(o, list):
            return [retirer(x) for x in o if not (isinstance(x, dict) and "DH_Draft_Reply" in
                                                  (x.get("api_name"), x.get("developer_name")))]
        return o
    sans = retirer(conception)
    from app.services.couverture_typee import inventaire
    assert "DH_Draft_Reply" not in inventaire(sans).par_type()["GenAiPromptTemplate"]
    r = _rapport(data, uc, brs, 1222, sans)
    assert ("GenAiPromptTemplate", "DH_Draft_Reply") in _manques(r)
    ecart = next(e for e in r["critical_gaps"] if e["element_value"] == "DH_Draft_Reply")
    assert ecart["severity"] == "high" and ecart["priorite_exigence"] == "MUST"


def test_f24_score_rejoue_sur_196_apres_revision(data, ucs, brs):
    """Recalcul du 05/12 à la main sur le livrable révisé : 97 %. Programme : ≥ 95, un seul écart."""
    r = _rapport(data, ucs, brs, 1222)
    assert r["overall_score"] >= 95.0
    assert _manques(r) == {("CustomObject", "BotVersion")}
    assert r["erreurs_referentiel"] == [] and r["erreurs_conception"] == []


#: Écarts du programme sur 1217 (avant révision), relus un par un dans RAPPORT_CHAINE_F2.md §1 :
#: aucun n'est une fusion AD-06 ni une métadonnée décrite dans automation_design.
ECARTS_1217 = {
    ("AiAuthoringBundle", "AiAuthoringBundle"), ("EntitlementTemplate", "EntitlementTemplate"),
    ("CustomObject", "Asset"), ("CustomObject", "BotVersion"), ("CustomObject", "ContentDocument"),
    ("CustomObject", "ContentVersion"), ("CustomObject", "Contract"), ("CustomObject", "EmailServicesAddress"),
    ("CustomObject", "KnowledgeArticle"), ("CustomObject", "KnowledgeArticleVersion"),
    ("CustomObject", "LeadHistory"), ("CustomObject", "MessagingSession"), ("CustomObject", "Order"),
    ("CustomObject", "Product2"),
}


def test_f24_score_rejoue_sur_196_avant_revision(data, ucs, brs):
    r = _rapport(data, ucs, brs, 1217)
    assert _manques(r) == ECARTS_1217
    assert r["overall_score"] == pytest.approx(91.5)
    assert r["by_category"]["uc_traceability"]["score"] == pytest.approx(100.0)


# ── F2.5 Citations vérifiées par script, priorité héritée ───────────────────

def _ecarts_simules():
    return [
        {"id": "E-001", "element_type": "AiAuthoringBundle", "element_value": None, "type_seul": True,
         "priorite_exigence": "MUST", "severity": "high", "uc_refs": ["UC-018-01"]},
        {"id": "E-002", "element_type": "CustomObject", "element_value": "MessagingSession", "type_seul": False,
         "priorite_exigence": "MUST", "severity": "high", "uc_refs": ["UC-018-02"]},
        {"id": "E-003", "element_type": "CustomObject", "element_value": "Order", "type_seul": False,
         "priorite_exigence": "SHOULD", "severity": "medium", "uc_refs": ["UC-021-01"]},
    ]


def test_f25_present_sans_citation_retrouvee_telle_quelle_est_refuse(data):
    from app.services.couverture_typee import verifier_reponse_modele
    conception = contenu_livrable(data, 1217)
    reponse = {"ecarts": [
        {"id": "E-001", "statut": "present", "element": "AiAuthoringBundle",
         "citation": "décrit en Agent Script (AiAuthoringBundle)"},                       # telle quelle
        {"id": "E-002", "statut": "present", "citation": "MessagingSession est utilisé pour le chat"},  # inventée
        {"id": "E-003", "statut": "present", "citation": "Le modèle de données couvre les commandes"},  # sans le nom
        {"id": "E-404", "statut": "manquant", "fix_instruction": {"action": "ADD_OBJECT"}},  # écart inventé
    ]}
    v = verifier_reponse_modele(_ecarts_simules(), reponse, conception)
    assert [x["id"] for x in v["leves"]] == ["E-001"]
    assert {x["id"] for x in v["refuses"]} == {"E-002", "E-003", "E-404"}
    assert [e["id"] for e in v["restants"]] == ["E-002", "E-003"]


def test_f25_le_modele_ne_baisse_jamais_la_priorite(data):
    from app.services.couverture_typee import verifier_reponse_modele
    reponse = {"ecarts": [{"id": "E-002", "statut": "manquant", "severity": "low",
                           "fix_instruction": {"action": "ADD_OBJECT", "target_path": "data_model.standard_objects"}}]}
    v = verifier_reponse_modele(_ecarts_simules(), reponse, contenu_livrable(data, 1217))
    e2 = next(e for e in v["restants"] if e["id"] == "E-002")
    assert e2["severity"] == "high" and e2["fix_instruction"]["action"] == "ADD_OBJECT"


def test_f25_validate_emma_score_ne_monte_que_par_citation_prouvee(data, ucs, brs, monkeypatch):
    """Bout en bout dans l'agent, modèle simulé : la note finale = programme + écarts levés prouvés."""
    from agents.roles import salesforce_research_analyst as m
    conception = copy.deepcopy(contenu_livrable(data, 1217))
    vus = {}

    def faux_llm(self, prompt, system_prompt, max_tokens=0, temperature=0, execution_id=0):
        vus["prompt"] = prompt
        ids = [l.split("|")[0].strip() for l in prompt.splitlines() if l.strip().startswith("E-")]
        rep = {"ecarts": [{"id": i, "statut": "present", "citation": "texte qui n'existe pas"} for i in ids]}
        return json.dumps(rep), 10, 10, "simule", "simule", 0.0
    monkeypatch.setattr(m.ResearchAnalystAgent, "_call_llm", faux_llm)
    monkeypatch.setattr(m.ResearchAnalystAgent, "_log_interaction", lambda self, **k: None)
    monkeypatch.setattr(m, "SEUIL_COUVERTURE", 101)   # force l'appel au modèle même au-dessus de 95
    agent = m.ResearchAnalystAgent()
    prog = m.generate_coverage_report_programmatic(conception, ucs, business_requirements=brs)
    res = agent._execute_validate({"solution_design": conception, "use_cases": ucs,
                                   "business_requirements": brs}, 196, 135)
    c = res["content"]
    assert c["score_programmatique"] == prog["overall_score"]
    assert c["overall_coverage_score"] == prog["overall_score"]     # aucune citation valable → aucune hausse
    assert c["ecarts_leves"] == [] and len(c["citations_refusees"]) == len(prog["critical_gaps"])
    assert prog["critical_gaps"] == [] or "E-001" in vus["prompt"]


# ── Câblage : Marcus, orchestrateur ─────────────────────────────────────────

def test_f22_prompt_marcus_demande_remplace():
    import yaml
    p = yaml.safe_load((RACINE / "backend" / "prompts" / "agents" / "marcus_architect.yaml").read_text(encoding="utf-8"))
    assert '"remplace"' in p["modes"]["design"]["prompt"]
    assert "remplace" in p["modes"]["patch"]["prompt"]


def test_f2_orchestrateur_transmet_priorites_et_objets_de_l_org(db_session):
    """Les trois appels de validation passent par une seule fonction, qui donne à Emma les
    priorités des exigences (F2.5) et les objets de l'org quand le projet en a une (F2.1)."""
    from tests.f1_donnees import charger_exec196
    from app.models.agent_deliverable import AgentDeliverable
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    charger_exec196(db_session)
    orch = PMOrchestratorServiceV2(db_session)
    entree = orch._entree_validation(196, {"data_model": {}}, [{"id": "UC-1"}])
    prio = {b["id"]: b["priority"] for b in entree["business_requirements"]}
    assert prio["BR-018"] == "MUST" and prio["BR-021"] == "SHOULD"
    assert entree["objets_org"] == []                       # 196 : projet sans org
    db_session.add(AgentDeliverable(execution_id=196, agent_id=1, deliverable_type="system_salesforce_metadata",
                                    content=json.dumps({"full_metadata": {"objects": ["Account", "SBQQ__Quote__c"]}})))
    db_session.commit()
    assert orch._entree_validation(196, {}, [])["objets_org"] == ["Account", "SBQQ__Quote__c"]
    source = (RACINE / "backend" / "app" / "services" / "pm_orchestrator_service_v2.py").read_text(encoding="utf-8")
    assert source.count('mode="validate"') == 3
    assert source.count("input_data=self._entree_validation(") == 3


def test_f25_les_identifiants_d_ecart_restent_stables_apres_levee(data, ucs, brs, monkeypatch):
    """Rejeu Bolt du 05/12 : après une levée, les écarts restants étaient renumérotés (E-006
    désignait ContentVersion dans les refus, puis Contract dans les restants)."""
    from agents.roles import salesforce_research_analyst as m
    conception = contenu_livrable(data, 1217)

    def faux_llm(self, prompt, system_prompt, max_tokens=0, temperature=0, execution_id=0):
        rep = {"ecarts": [{"id": "E-006", "statut": "present",
                           "citation": "Pièces jointes → ContentVersion liées à l'EmailMessage"}]}
        return json.dumps(rep, ensure_ascii=False), 10, 10, "simule", "simule", 0.0
    monkeypatch.setattr(m.ResearchAnalystAgent, "_call_llm", faux_llm)
    monkeypatch.setattr(m.ResearchAnalystAgent, "_log_interaction", lambda self, **k: None)
    avant = {e["id"]: (e["element_type"], e["element_value"])
             for e in m.generate_coverage_report_programmatic(conception, ucs, business_requirements=brs)["critical_gaps"]}
    c = m.ResearchAnalystAgent()._execute_validate(
        {"solution_design": conception, "use_cases": ucs, "business_requirements": brs}, 196, 135)["content"]
    assert [l["id"] for l in c["ecarts_leves"]] == ["E-006"] and avant["E-006"] == ("CustomObject", "ContentVersion")
    apres = {e["id"]: (e["element_type"], e["element_value"]) for e in c["critical_gaps"]}
    assert apres == {k: v for k, v in avant.items() if k != "E-006"}
    assert c["overall_coverage_score"] > c["score_programmatique"]
