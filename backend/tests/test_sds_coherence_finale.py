"""29/12/2026 — SDS prêt pour la production : constats du contrôle qualité de la 205 (10 erreurs majeures)."""
import asyncio
import copy
import json
import re
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services import aiguillage_build, mise_en_production as mep, passe_coherence as pc, registre_projet as rp

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "tools"))

# ── 1. Le registre des faits n'invente plus de fusion ───────────────────────────────────────────────
AD11 = {"id": "AD-11", "topic": "Disponibilité affichée", "decision": "Availability__c indique la situation du jour. Le recalcul doit "
        "couvrir le retrait et le remplacement d'une ligne ; la suppression est traitée depuis Loan__c."}


def _conception(ads):
    return {"data_model": {"architecture_decisions": ads, "custom_objects": [
        {"api_name": "Loan__c", "fields": [{"api_name": "Status__c"}]},
        {"api_name": "Exhibition_Piece__c", "fields": [{"api_name": "Availability__c"}]}]}}


def test_un_champ_n_est_pas_un_objet_fusionne():
    assert rp.fusions_declarees(_conception([AD11]), 1) == []


def test_une_vraie_fusion_reste_un_fait():
    ad = {"id": "AD-01", "decision": "Piece__c et Item__c sont fusionnés dans Exhibition_Piece__c, champ Availability__c compris."}
    f = rp.fusions_declarees(_conception([ad]), 1)
    assert [(x.sources, x.cibles) for x in f] == [(["Piece__c", "Item__c"], ["Exhibition_Piece__c"])]


def test_les_agents_ne_citent_pas_nos_numeros_de_livrables():
    reg = rp.RegistreProjet(1, demandes_changement=[{"cr_number": "CR-1", "statut": "approved", "titre": "t", "description": "d"}])
    assert "never quote deliverable numbers" in rp.bloc_prompt(reg)


# ── 2. Mise en production dans le WBS ───────────────────────────────────────────────────────────────
def _t(i, type_, agent, nom, deps=(), **k):
    return {"id": f"TASK-{i:03d}", "name": nom, "task_type": type_, "assigned_agent": agent, "dependencies": list(deps), "effort_days": 1, **k}


def _wbs():
    return {"phases": [{"id": "PHASE-01", "name": "Build", "tasks": [_t(1, "dev_data_model", "Raj", "Objet"), _t(2, "deploy_execute", "Jordan", "Deploy BUILD phase 1", ["TASK-001"])]},
                       {"id": "PHASE-02", "name": "Reprise", "tasks": [_t(3, "test_integration", "Aisha", "Répéter l'import en recette", ["TASK-002"]),
                                                                       _t(4, "deploy_execute", "Aisha", "Importer le catalogue en production", ["TASK-003"])]},
                       {"id": "PHASE-03", "name": "Recette", "tasks": [_t(5, "test_uat", "Elena", "Animer la recette", ["TASK-002"]),
                                                                       _t(6, "test_uat", "Elena", "Obtenir le procès-verbal", ["TASK-005"])]}],
            "resource_allocation": {"Jordan": {"task_count": 1, "effort_days": 1.0, "percentage": "20%"}}}


def _par_id(w):
    return {t["id"]: t for p in w["phases"] for t in p["tasks"]}


def test_mise_en_production_ajoutee_apres_la_recette_et_avant_les_donnees():
    w = mep.completer(_wbs(), "fr")
    ts = _par_id(w)
    neuve = ts["TASK-007"]
    assert neuve["assigned_agent"] == "Jordan" and "production" in neuve["name"] and neuve["dependencies"] == ["TASK-002", "TASK-006"]
    assert set(ts["TASK-004"]["dependencies"]) == {"TASK-003", "TASK-007"} and ts["TASK-003"]["dependencies"] == ["TASK-002"]
    assert w["resource_allocation"]["Jordan"]["task_count"] == 2
    assert mep.completer(copy.deepcopy(w), "fr") == w  # rejouable


def test_une_mise_en_production_deja_prevue_est_gardee():
    w = _wbs()
    w["phases"][2]["tasks"].append(_t(7, "deploy_execute", "Jordan", "Promotion en PROD", ["TASK-002"]))
    ts = _par_id(mep.completer(w, "fr"))
    assert len(ts) == 7 and set(ts["TASK-007"]["dependencies"]) == {"TASK-002", "TASK-006"}


def test_aucun_cycle_cree():
    w = _wbs()
    _par_id(w)["TASK-005"]["dependencies"] = ["TASK-004"]  # la recette attendait l'import fait en production
    ts = _par_id(mep.completer(w, "fr"))
    # 30/12 (207) : l'attente impossible est retirée, la recette garde ce qui précédait l'import.
    assert "TASK-007" in ts["TASK-004"]["dependencies"] and ts["TASK-005"]["dependencies"] == ["TASK-003"]
    assert mep.cycle({t: x["dependencies"] for t, x in ts.items()}) is False


def test_le_build_ne_dit_pas_la_mise_en_production_faite():
    t = _par_id(mep.completer(_wbs(), "fr"))["TASK-007"]
    assert aiguillage_build.nature(t)[0] == aiguillage_build.HUMAINE
    assert aiguillage_build.nature(_t(2, "deploy_execute", "Jordan", "Deploy BUILD phase 1"))[0] == aiguillage_build.SERVICE


# ── 3. Passe de cohérence ───────────────────────────────────────────────────────────────────────────
QA = {"test_cases": [{"id": "TC-014-01-04", "title": "Catalogue", "expected": "Le chargé de prêt ne peut pas modifier le catalogue."},
                     {"id": "TC-2", "title": "Autre", "expected": "Le prêt est enregistré."}]}


def _livrables():
    return {"tests": copy.deepcopy(QA), "taches": _wbs(), "ecarts": {"risk_areas": ["Champ fusionné (livrable 1352) à confirmer."]}}


def _corr(**k):
    return {"livrable": "tests", "repere": "TC-014-01-04", "ancien": "ne peut pas modifier le catalogue", "nouveau": "peut modifier le catalogue", "motif": "AD-18",
            "preuve": "Loan_Officer tient le catalogue", **k}


DOC = "Section 6 : Loan_Officer tient le catalogue. Section 11 : le reste."


def test_correction_appliquee_au_bon_endroit_seulement():
    neufs, bilan = pc.appliquer(_livrables(), {"corrections": [_corr()]}, DOC)
    assert neufs["tests"]["test_cases"][0]["expected"] == "Le chargé de prêt peut modifier le catalogue."
    assert neufs["tests"]["test_cases"][1] == QA["test_cases"][1] and set(neufs) == {"tests"}
    assert len(bilan["appliquees"]) == 1 and not bilan["refusees"]


@pytest.mark.parametrize("c, mot", [
    ({"livrable": "conception"}, "valide"), ({"livrable": "cas_usage"}, "valide"), ({"livrable": "inconnu"}, "inconnu"),
    ({"ancien": "texte absent du document"}, "introuvable"), ({"repere": "TC-999"}, "repere"),
    ({"ancien": "pas"}, "court"), ({"nouveau": ""}, "vide"), ({"nouveau": "x" * 5000}, "long"),
    ({"preuve": "phrase inventée par le modèle"}, "preuve"), ({"preuve": ""}, "preuve"), ({"ancien": "Loan_Officer tient le catalogue"}, "lui-meme"),
    ({"repere": "", "ancien": "Le "}, "court"), ({"ancien": "TC-014-01-04", "repere": ""}, "identifiant")])
def test_corrections_refusees(c, mot):
    avant = _livrables()
    neufs, bilan = pc.appliquer(avant, {"corrections": [_corr(**c)]}, DOC)
    assert neufs == {} and mot in bilan["refusees"][0]["raison"] and avant == _livrables()


def test_preuve_precedee_de_son_identifiant_acceptee():
    assert pc.appliquer(_livrables(), {"corrections": [_corr(preuve="AD-18 : Loan_Officer tient le catalogue")]}, DOC)[0]
    assert not pc.appliquer(_livrables(), {"corrections": [_corr(preuve="AD-18 : tient")]}, DOC)[0]


def test_remplacement_identique_refuse():
    b = pc.appliquer(_livrables(), {"corrections": [_corr(nouveau="ne peut pas  modifier le catalogue")]}, DOC)[1]
    assert "identique" in b["refusees"][0]["raison"]


def test_les_etapes_des_tests_sont_relues_et_corrigeables():
    tests = {"test_cases": [{"id": "TC-1", "preconditions": ["Un prêt"], "steps": [{"action": "Modifier par API", "expected": "Refus attendu"}]}]}
    annexe = pc.annexe_des_tests(tests)
    assert "TC-1 | Un prêt | Modifier par API -> Refus attendu" in annexe and "never a proof" in annexe
    neufs, _ = pc.appliquer({"tests": tests}, {"corrections": [_corr(repere="TC-1", ancien="Refus attendu", nouveau="Modification acceptée")]}, DOC)
    assert neufs["tests"]["test_cases"][0]["steps"][0]["expected"] == "Modification acceptée"
    assert pc.annexe_des_tests(None) == "" == pc.annexe_des_tests({"test_cases": []})


def test_repere_inconnu_mais_extrait_long_et_unique():
    long_ = "Le fait établi indique une fusion que la conception ne prévoit pas ; à confirmer."
    c = _corr(repere="CustomObject", ancien=long_, nouveau="Le champ est porté par la pièce.")
    assert pc.appliquer({"tests": {"notes": long_}}, {"corrections": [c]}, DOC)[0]["tests"]["notes"] == "Le champ est porté par la pièce."
    assert not pc.appliquer({"tests": {"a": long_, "b": long_}}, {"corrections": [c]}, DOC)[0]


def test_extrait_ambigu_refuse():
    l = {"tests": {"a": "Le prêt est enregistré.", "b": "Le prêt est enregistré."}}
    assert "plusieurs" in pc.appliquer(l, {"corrections": [_corr(repere="", ancien="Le prêt est enregistré.")]}, DOC)[1]["refusees"][0]["raison"]


def test_espaces_et_apostrophes_du_rendu_toleres():
    l = {"tests": {"id": "T", "x": "L'agent  relit\nle prêt demain."}}
    neufs, _ = pc.appliquer(l, {"corrections": [_corr(repere="", ancien="L’agent relit le prêt", nouveau="L'agent ferme le prêt")]}, DOC)
    assert neufs["tests"]["x"] == "L'agent ferme le prêt demain."


def test_dependances_sans_cycle():
    neufs, b = pc.appliquer(_livrables(), {"dependances": [{"tache": "TASK-004", "ajouter": ["TASK-006"], "motif": "recette"},
                                                           {"tache": "TASK-001", "ajouter": ["TASK-004"], "motif": "cycle"},
                                                           {"tache": "TASK-004", "ajouter": ["TASK-999"], "motif": "inconnue"}]}, DOC)
    assert "TASK-006" in _par_id(neufs["taches"])["TASK-004"]["dependencies"] and len(b["refusees"]) == 2


def test_questions_gardees_et_bornees():
    q = {"sujet": "Retard", "question": "Réservable ?", "hypothese": "Non"}
    _, b = pc.appliquer({}, {"a_confirmer": [q] * 40 + [{"sujet": "sans question"}]}, DOC)
    assert b["a_confirmer"] == [q]  # doublons et questions vides retirés


def test_references_internes_retirees_sans_modele():
    neufs = pc.nettoyer(_livrables())
    assert neufs["ecarts"]["risk_areas"] == ["Champ fusionné à confirmer."] and set(neufs) == {"ecarts"}


def test_consigne_dit_ce_qui_est_verrouille():
    p = pc.prompt("TEXTE DU SDS", "fr")
    assert "TEXTE DU SDS" in p and "Never correct them" in p and "a_confirmer" in p and "French" in p


def _service():
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    s = PMOrchestratorServiceV2.__new__(PMOrchestratorServiceV2)
    s.db, s._save_deliverable, s._tracer_degradation = MagicMock(), MagicMock(return_value=True), MagicMock()
    s._texte_du_sds, s._coherence_deja_faite = MagicMock(return_value=DOC), MagicMock(return_value=False)
    return s


def _resultats():
    fenced = "```json\n" + json.dumps(QA, ensure_ascii=False) + "\n```"
    return {"artifacts": {"WBS": {"content": _wbs()}, "GAP": {"content": {"gaps": []}}, "QA_SPECS": {"content": {"raw_markdown": fenced}, "metadata": {"m": 1}}},
            "agent_outputs": {"qa": {"content": {"raw_markdown": fenced}}}}


def test_l_orchestrateur_enregistre_ce_qui_change_et_rien_d_autre():
    s, r = _service(), _resultats()
    with patch.object(pc, "demander", return_value={"corrections": [_corr()], "a_confirmer": []}) as demande:
        asyncio.run(s._passe_coherence(MagicMock(id=205), MagicMock(language="fr"), r))
    assert "ANNEX" in demande.call_args.args[0]
    types = [c.args[1:3] for c in s._save_deliverable.call_args_list]
    assert types == [("qa", "qa_specifications"), ("research_analyst", "coherence_review")]
    garde = s._save_deliverable.call_args_list[0].args[3]
    assert garde["metadata"] == {"m": 1} and "peut modifier le catalogue" in garde["content"]["raw_markdown"]
    assert r["artifacts"]["QA_SPECS"] is garde and r["agent_outputs"]["qa"] is garde


def test_une_panne_de_la_passe_est_dite_et_n_arrete_pas_le_sds():
    s, r = _service(), _resultats()
    avant = copy.deepcopy(r)
    with patch.object(pc, "demander", side_effect=RuntimeError("panne")):
        asyncio.run(s._passe_coherence(MagicMock(id=205), MagicMock(language="fr"), r))
    s._tracer_degradation.assert_called_once()
    assert r == avant


def test_annulation_et_reponse_coupee_remontent():
    from app.services import annulation, troncature
    s = _service()
    for exc in (asyncio.CancelledError(),):
        with patch.object(pc, "demander", side_effect=exc), pytest.raises(asyncio.CancelledError):
            asyncio.run(s._passe_coherence(MagicMock(id=205), MagicMock(language="fr"), _resultats()))


# ── 4. Rendu ────────────────────────────────────────────────────────────────────────────────────────
def _partiel(nom, langue="fr", **ctx):
    from jinja2 import ChainableUndefined, Environment, FileSystemLoader
    import build_sds as b
    env = Environment(loader=FileSystemLoader(str(b.TEMPLATES_DIR)), undefined=ChainableUndefined, autoescape=False)
    for f in ("humanize", "dot_join", "etext", "ftrim", "mermaid_safe", "mermaid_id", "mermaid_label"):
        env.filters[f] = getattr(b, f)
    b.installer_i18n(env, langue)
    return env.get_template(f"partials/{nom}.html.j2").render(**ctx)


def _conception_rendue(**k):
    base = {"data_model": {"standard_objects": [], "custom_objects": [], "relationships": [{"from": "Loan_Item__c", "to": "Loan__c", "type": "MasterDetail", "field": "Loan__c"}]},
            "security_model": {"sharing_rules": [], "owd": []}, "queues": [], "integration_points": [], "reporting": {}, "automation_design": {},
            "ui_components": {}, "uc_traceability": {}, "technical_considerations": [], "risks": [], "agents": {}, "matrice_droits": {}}
    base["security_model"].update(k)
    return _partiel("solution_design", **base)


def test_parent_et_enfant_a_l_endroit():
    ligne = re.search(r"sub-6-4.*?<tbody>\s*<tr>(.*?)</tr>", _conception_rendue(), re.S).group(1)
    assert re.findall(r"<strong>(.*?)</strong>", ligne) == ["Loan__c", "Loan_Item__c"]


def test_pas_de_tableau_vide():
    h = _conception_rendue()
    for section in ("Règles de partage", "sub-6-6", "sub-6-9"):
        assert re.search(re.escape(section) + r".{0,260}?<p>Aucun", h, re.S), section


def test_donnees_personnelles_et_authentification_affichees():
    h = _conception_rendue(data_protection={"personal_data": [{"object": "Contact", "fields": ["Email"], "purpose": "Suivi", "retention": "3 ans", "end_of_retention": "Anonymisation"}],
                                            "rights_requests": "Export sur demande", "to_confirm": ["Durée"]}, authentication={"mfa": "Obligatoire"})
    assert all(x in h for x in ("Données personnelles", "3 ans", "Anonymisation", "Export sur demande", "Durée", "Obligatoire"))
    assert "Non traité" in _conception_rendue()  # l'absence se dit


def test_charge_rapprochee():
    h = _partiel("gap_analysis", gap={"summary": {"total_gaps": 2, "total_effort_days": 47}, "gaps": []}, wbs_total={"jours": 54, "taches": 84})
    assert "47" in h and "54" in h and "84" in h and "fait foi" in h


def test_points_a_confirmer_affiches():
    h = _partiel("coverage_report", coverage={"score": 90, "by_category": {}, "critical_gaps": []}, incoherences=[], a_confirmer=[{"sujet": "Retard", "question": "Réservable ?", "hypothese": "Non"}])
    assert "Réservable ?" in h and "Hypothèse retenue" in h
    assert "Hypothèse retenue" not in _partiel("coverage_report", coverage={"score": 90, "by_category": {}, "critical_gaps": []}, incoherences=[], a_confirmer=[])


def test_marcus_doit_traiter_donnees_personnelles_et_mfa():
    texte = (RACINE / "backend/prompts/agents/marcus_architect.yaml").read_text(encoding="utf-8")
    assert '"data_protection"' in texte and '"mfa"' in texte
    assert "data_protection" in (RACINE / "backend/agents/roles/salesforce_solution_architect.py").read_text(encoding="utf-8")
