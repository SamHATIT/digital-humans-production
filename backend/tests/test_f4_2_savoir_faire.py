"""Mission F4 §2 (05/12/2026) — savoir-faire validé : une leçon n'entre que prouvée.

Exemple du 05/12 (exécution 196, conception révisée 1222, constat n° 14 de Sam) : la règle
`Case_Closed_Requires_Resolution` teste `ISPICKVAL(Status, 'Closed')` alors que les statuts sont
en français ; il faut tester `IsClosed`. Une leçon candidate en naît.

Règles testées : origine = fait vérifié par script ; généralité contrôlée par script en plus du
modèle ; validateur sur critères fixes, citation de la documentation officielle (coffre)
vérifiée par script dans la fiche ; décision par script, pas par le modèle ; réglage du rôle de
validateur ; non-régression qui refuse une leçon qui dégrade ; format agentskills.io, versionné,
réversible ; chargement par agent et par tâche ; on sait où chaque leçon a servi ; l'appel Opus
du validateur est un appel plateforme explicite. Aucun appel réseau.
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import re
from pathlib import Path

import pytest
import yaml

from tests.f1_donnees import charger_exec196, contenu_livrable, donnees_exec196

COFFRE = Path(os.environ.get("DH_COFFRE_SF", "/root/workspace/coffre-sf/coffre"))
FICHE_CASE = "object-reference--object-case.md"
CITATION_CASE = ("`IsClosed` is controlled by the `Status` field and cannot be set directly; each predefined "
                 "`Status` value implies an `IsClosed` flag value (see CaseStatus).")


def candidat_isclosed(**k):
    from app.services.savoir_faire import Candidat
    d = dict(
        nom="statut-ferme-isclosed",
        titre="Tester IsClosed plutôt qu'un libellé de statut",
        regle=("Dans une règle de validation ou un flow qui réagit à la fermeture d'un Case, tester le champ "
               "booléen IsClosed (par exemple ISCHANGED(IsClosed) && IsClosed) plutôt qu'une valeur de la liste "
               "Status (ISPICKVAL(Status, 'Closed')) : les valeurs de statut sont propres à chaque org, souvent "
               "traduites, et plusieurs valeurs peuvent représenter un Case fermé."),
        pourquoi="Une valeur de statut renommée ou traduite rend la règle inopérante sans erreur visible.",
        agents=["architect"], modes=["design", "patch", "fix_gaps"],
        mots_cles=["validation_rules", "validation rule", "règle de validation"],
        origine={"type": "constat_client", "execution_id": 196, "livrable_id": 1222,
                 "avant": "ISPICKVAL(Status, 'Closed')", "correction": "tester IsClosed",
                 "auteur": "client (constat n° 14 du 05/12)"},
        impact="normal",
        controle={"chemin": "automation_design.validation_rules", "motif_interdit": r"ISPICKVAL\(\s*Status\s*,",
                  "motif_attendu": r"IsClosed"},
    )
    d.update(k)
    return Candidat(**d)


@pytest.fixture(scope="module")
def data():
    return donnees_exec196()


@pytest.fixture
def depot(tmp_path, monkeypatch):
    monkeypatch.setenv("DH_SAVOIR_FAIRE_DIR", str(tmp_path / "savoir_faire"))
    return tmp_path / "savoir_faire"


# ── Origine : un fait vérifié ───────────────────────────────────────────────

def test_f42_origine_constat_client_verifiee_dans_le_livrable(db_session):
    from app.services import savoir_faire as sf
    charger_exec196(db_session)
    ok, detail = sf.verifier_origine(db_session, candidat_isclosed())
    assert ok, detail
    faux = candidat_isclosed(origine=dict(candidat_isclosed().origine, avant="ISPICKVAL(Status, 'Fermé')"))
    ok, detail = sf.verifier_origine(db_session, faux)
    assert not ok and "introuvable" in detail


def test_f42_origine_correction_client_lue_dans_l_historique_de_validation(db_session):
    """Porte d'architecture du 05/12 : commentaire « à modifier » puis approbation de la révision."""
    from app.services import savoir_faire as sf
    charger_exec196(db_session)
    c = candidat_isclosed(origine={"type": "correction_client", "execution_id": 196,
                                   "extrait": "Ne pas modéliser les objets standard non modifiés"})
    ok, detail = sf.verifier_origine(db_session, c)
    assert ok, detail
    assert "approuvée" in detail
    c2 = candidat_isclosed(origine={"type": "correction_client", "execution_id": 196,
                                    "extrait": "phrase que le client n'a jamais écrite"})
    assert not sf.verifier_origine(db_session, c2)[0]


def test_f42_origine_non_verifiable_est_refusee_pas_devinee(db_session):
    from app.services import savoir_faire as sf
    charger_exec196(db_session)
    for t in ("rejet_qa_corrige", "correction_testee", "intuition"):
        ok, detail = sf.verifier_origine(db_session, candidat_isclosed(origine={"type": t, "execution_id": 196}))
        assert not ok, t
    assert "inconnu" in sf.verifier_origine(db_session, candidat_isclosed(origine={"type": "intuition"}))[1]


# ── Généralité : contrôle par script ────────────────────────────────────────

def test_f42_generalite_refuse_les_donnees_du_client(db_session):
    from app.services import savoir_faire as sf
    charger_exec196(db_session)
    assert sf.controler_generalite(db_session, candidat_isclosed()) == []
    for texte, attendu in [
        ("Renseigner Resolution_Summary__c avant clôture.", "Resolution_Summary__c"),
        ("Ajouter la permission DH_Bypass_Case_Validation.", "DH_Bypass_Case_Validation"),
        ("Comme demandé en BR-018, tester IsClosed.", "BR-018"),
        ("Écrire à support@client-exemple.fr.", "support@client-exemple.fr"),
        ("Pour Support client Digital·Humans dans Salesforce, tester IsClosed.", "Support client Digital·Humans"),
    ]:
        v = sf.controler_generalite(db_session, candidat_isclosed(regle=texte))
        assert any(attendu in x for x in v), (texte, v)


# ── Citation de la documentation officielle (coffre) ───────────────────────

@pytest.mark.skipif(not (COFFRE / FICHE_CASE).exists(), reason="coffre absent")
def test_f42_citation_verifiee_dans_la_fiche_du_coffre(monkeypatch):
    from app.services import savoir_faire as sf
    monkeypatch.setenv("DH_COFFRE_PATH", str(COFFRE))
    fournies = [FICHE_CASE, "object-reference--object-casestatus.md"]
    assert sf.verifier_citation_coffre(FICHE_CASE, CITATION_CASE, fournies) == (True, "citation retrouvée")
    # espaces et retours à la ligne normalisés, rien d'autre
    assert sf.verifier_citation_coffre(FICHE_CASE, CITATION_CASE.replace("; each", ";\n  each"), fournies)[0]
    ok, motif = sf.verifier_citation_coffre(FICHE_CASE, CITATION_CASE.replace("cannot", "can"), fournies)
    assert not ok and "introuvable" in motif
    ok, motif = sf.verifier_citation_coffre("object-reference--object-task--p1.md", "IsClosed: boolean", fournies)
    assert not ok and "fournie" in motif
    assert not sf.verifier_citation_coffre(FICHE_CASE, "IsClosed", fournies)[0]       # trop courte
    assert not sf.verifier_citation_coffre("../../etc/passwd", "root:x:0:0:root", ["../../etc/passwd"])[0]


@pytest.mark.skipif(not (COFFRE / FICHE_CASE).exists(), reason="coffre absent")
def test_f42_extraits_du_coffre_pour_la_lecon(monkeypatch):
    from app.services import coffre_service, savoir_faire as sf
    monkeypatch.setenv("DH_COFFRE_PATH", str(COFFRE))
    coffre_service.reinitialiser()
    ex = sf.extraits_coffre(candidat_isclosed(), k=8)
    assert any(e["fiche"] in (FICHE_CASE, "object-reference--object-casestatus.md",
                              "field-reference--salesforce-field-reference-case.md") for e in ex), \
        [e["fiche"] for e in ex]


# ── Décision : par script, sur critères fixes ──────────────────────────────

def _verdict_modele(**k):
    v = {"vraie": {"verdict": True, "fiche": FICHE_CASE, "citation": CITATION_CASE},
         "generale": {"verdict": True, "motif": "aucune donnée client"},
         "contradiction": {"verdict": False, "lecon": None, "motif": "aucune"},
         "decision": "admettre", "motif": "ok"}
    for cle, val in k.items():
        v[cle] = dict(v[cle], **val) if isinstance(val, dict) else val
    return v


@pytest.mark.skipif(not (COFFRE / FICHE_CASE).exists(), reason="coffre absent")
def test_f42_decision_par_script_et_non_par_le_modele(monkeypatch):
    from app.services import savoir_faire as sf
    monkeypatch.setenv("DH_COFFRE_PATH", str(COFFRE))
    fournies = [FICHE_CASE]
    d = sf.decider(_verdict_modele(), [], fournies)
    assert d["admissible"], d
    # le modèle dit « admettre » mais la citation n'est pas dans la fiche → refus
    d = sf.decider(_verdict_modele(vraie={"citation": "IsClosed is always writable by the API user."}), [], fournies)
    assert not d["admissible"] and "vraie" in d["motifs"][0]
    # contradiction déclarée → refus
    d = sf.decider(_verdict_modele(contradiction={"verdict": True, "lecon": "autre"}), [], fournies)
    assert not d["admissible"] and any("contradiction" in m for m in d["motifs"])
    # violation de généralité trouvée par script → refus, même si le modèle la juge générale
    d = sf.decider(_verdict_modele(), ["BR-018"], fournies)
    assert not d["admissible"] and any("générale" in m for m in d["motifs"])
    # réponse illisible → refus
    assert not sf.decider({"n'importe": "quoi"}, [], fournies)["admissible"]


def test_f42_reglage_du_validateur(monkeypatch):
    from app.services import savoir_faire as sf
    monkeypatch.delenv("DH_SAVOIR_FAIRE_VALIDATEUR", raising=False)
    assert sf.reglage_validateur() == "modele"
    for v in ("modele", "humain", "les_deux_si_fort_impact"):
        monkeypatch.setenv("DH_SAVOIR_FAIRE_VALIDATEUR", v)
        assert sf.reglage_validateur() == v
    monkeypatch.setenv("DH_SAVOIR_FAIRE_VALIDATEUR", "Sam")
    with pytest.raises(ValueError):
        sf.reglage_validateur()
    assert sf.validateurs_requis("modele", "fort") == ["modele"]
    assert sf.validateurs_requis("humain", "normal") == ["humain"]
    assert sf.validateurs_requis("les_deux_si_fort_impact", "normal") == ["modele"]
    assert sf.validateurs_requis("les_deux_si_fort_impact", "fort") == ["modele", "humain"]


# ── Non-régression : une leçon qui dégrade est refusée ──────────────────────

def _regles(*formules):
    return [{"rule_name": f"R{i}", "object": "Case", "formula": f, "error_message": "x"}
            for i, f in enumerate(formules)]


def test_f42_non_regression_refuse_une_lecon_qui_perd_des_elements(data):
    from app.services import savoir_faire as sf
    conception = contenu_livrable(data, 1222)
    avant = conception["automation_design"]["validation_rules"]
    c = candidat_isclosed()
    ok = sf.evaluer_non_regression(c, conception, sans=copy.deepcopy(avant),
                                   avec=json.loads(json.dumps(avant, ensure_ascii=False)
                                                   .replace("ISPICKVAL(Status, 'Closed')", "IsClosed")))
    assert ok["decision"] in ("ameliore", "neutre"), ok
    perte = sf.evaluer_non_regression(c, conception, sans=copy.deepcopy(avant), avec=avant[1:])
    assert perte["decision"] == "degrade" and any("perdu" in m for m in perte["motifs"]), perte
    reste = sf.evaluer_non_regression(c, conception, sans=copy.deepcopy(avant), avec=copy.deepcopy(avant))
    assert reste["decision"] == "degrade" and any("interdit" in m for m in reste["motifs"]), reste


def test_f42_non_regression_compare_le_score_de_couverture(data):
    """Une leçon qui fait baisser la couverture programmatique (F2) est refusée. Mesuré : vider
    `automation_design` ne fait passer 1222 que de 99,4 à 98,5 % (besoins de type seul) ;
    vider les listes de `data_model` la fait tomber à 91,8 %."""
    from app.services import savoir_faire as sf
    conception = contenu_livrable(data, 1222)
    c = candidat_isclosed(controle={"chemin": "data_model"})
    ucs = [i["content_parsed"] for i in data["deliverable_items"] if i["item_type"] == "use_case"]
    brs = [{"id": b["br_id"], "priority": b["priority"]} for b in data["business_requirements"]]
    sans = copy.deepcopy(conception["data_model"])
    avec = {k: ([] if isinstance(v, list) else v) for k, v in sans.items()}      # listes vidées
    r = sf.evaluer_non_regression(c, conception, sans=sans, avec=avec, use_cases=ucs, exigences=brs)
    assert r["decision"] == "degrade" and r["score_avec"] < r["score_sans"], r


# ── Format, versions, retrait, chargement, traçage ─────────────────────────

def _admettre(sf, c, **k):
    validation = {"validateur": "modele", "modele": "claude-opus-5-5", "fiche": FICHE_CASE,
                  "citation": CITATION_CASE, "decision": {"admissible": True, "motifs": []}}
    nr = {"decision": "ameliore", "livrables": [1222], "motifs": []}
    return sf.admettre(c, validation, nr, **k)


def test_f42_admission_au_format_agentskills_versionnee_et_reversible(depot):
    from app.services import savoir_faire as sf
    chemin = _admettre(sf, candidat_isclosed())
    assert chemin == depot / "statut-ferme-isclosed" / "SKILL.md"
    texte = chemin.read_text(encoding="utf-8")
    entete = yaml.safe_load(texte.split("---")[1])
    assert entete["name"] == chemin.parent.name and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", entete["name"])
    assert len(entete["name"]) <= 64 and 0 < len(entete["description"]) <= 1024
    assert all(isinstance(v, str) for v in entete["metadata"].values())     # spécification : chaînes
    assert entete["metadata"]["version"] == "1" and entete["metadata"]["statut"] == "admise"
    assert CITATION_CASE in texte and "IsClosed" in texte
    dossier = json.loads((chemin.parent / "references" / "dossier.json").read_text(encoding="utf-8"))
    assert dossier["origine"]["livrable_id"] == 1222 and dossier["non_regression"]["decision"] == "ameliore"
    # nouvelle version
    _admettre(sf, candidat_isclosed(regle=candidat_isclosed().regle + " Valable aussi pour WorkOrder."))
    assert yaml.safe_load(chemin.read_text(encoding="utf-8").split("---")[1])["metadata"]["version"] == "2"
    assert (chemin.parent / "versions" / "v1.md").exists()
    # retrait : la leçon reste lisible, elle n'est plus chargée
    sf.retirer("statut-ferme-isclosed", "contredite par un test de déploiement")
    meta = yaml.safe_load(chemin.read_text(encoding="utf-8").split("---")[1])["metadata"]
    assert meta["statut"] == "retiree" and meta["version"] == "3"
    assert sf.lecons_pour("architect", "patch", "validation_rules") == []
    journal = [json.loads(l) for l in (depot / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["evenement"] for e in journal] == ["admission", "admission", "retrait"]


def test_f42_un_nom_invalide_est_refuse(depot):
    from app.services import savoir_faire as sf
    with pytest.raises(ValueError):
        _admettre(sf, candidat_isclosed(nom="Statut Fermé"))
    with pytest.raises(ValueError):
        _admettre(sf, candidat_isclosed(nom="../evasion"))


def test_f42_chargement_par_agent_mode_et_tache(depot):
    from app.services import savoir_faire as sf
    _admettre(sf, candidat_isclosed())
    assert [l.nom for l in sf.lecons_pour("architect", "patch", '{"validation_rules": []}')] == ["statut-ferme-isclosed"]
    assert sf.lecons_pour("architect", "wbs", "validation_rules") == []            # autre mode
    assert sf.lecons_pour("qa", "patch", "validation_rules") == []                  # autre agent
    assert sf.lecons_pour("architect", "patch", '{"flows": []}') == []             # tâche sans rapport
    bloc = sf.bloc_prompt(sf.lecons_pour("solution_architect", "patch", "validation_rules"))
    assert "Savoir-faire validé" in bloc and "IsClosed" in bloc and "statut-ferme-isclosed v1" in bloc


def test_f42_orchestrateur_injecte_et_trace_les_lecons(db_session, depot, monkeypatch):
    from app.services import agent_executor, savoir_faire as sf
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    charger_exec196(db_session)
    vus = []

    class Faux:
        def run(self, task_data):
            vus.append(task_data)
            return {"success": True, "content": {}, "metadata": {"tokens_used": 1}}
    monkeypatch.setitem(agent_executor.MIGRATED_AGENTS, "architect", Faux)
    orch = PMOrchestratorServiceV2(db_session)
    # sans leçon admise : rien d'ajouté (prompt identique à l'octet)
    r0 = asyncio.run(orch._run_agent_interne("architect", {"section_key": "validation_rules"}, 196, 135, "patch"))
    assert "Savoir-faire" not in (vus[-1].get("retour_client") or "")
    assert "savoir_faire" not in r0["output"]["metadata"]
    _admettre(sf, candidat_isclosed())
    r = asyncio.run(orch._run_agent_interne("architect", {"section_key": "validation_rules"}, 196, 135, "patch"))
    assert "IsClosed" in vus[-1]["retour_client"]
    assert r["output"]["metadata"]["savoir_faire"] == [{"nom": "statut-ferme-isclosed", "version": "1"}]
    # où la leçon a servi : livrable sauvegardé avec ses métadonnées
    orch._save_deliverable(196, "architect", "solution_design_patch_validation_rules", r["output"])
    servi = sf.ou_a_servi(db_session, "statut-ferme-isclosed")
    assert servi and servi[0]["execution_id"] == 196 and servi[0]["version"] == "1"


# ── Appel plateforme : Opus pour le validateur, sans consentement client ───

from tests.test_vague2_c_gl22_consentement_opus import (  # noqa: E402
    OPUS, _compte, _modeles_debites, socle, transport)  # noqa: F401


def _appel_validateur(user, plateforme="validation savoir-faire", execution_id=None):
    from app.services.llm_router_service import LLMRequest, LLMRouterService
    routeur = LLMRouterService(profile="cloud")
    return asyncio.run(routeur.complete(LLMRequest(
        prompt="x", agent_type="validateur_savoir_faire", max_tokens=4000, user_id=user.id,
        execution_id=execution_id, force_provider="anthropic/claude-opus", appel_plateforme=plateforme)))


def test_f42_appel_plateforme_sert_opus_au_compte_plateforme(db_session, socle, transport, monkeypatch):
    u = _compte(db_session)
    monkeypatch.setenv("DH_COMPTE_PLATEFORME_ID", str(u.id))
    r = _appel_validateur(u)
    assert r.success and transport == ["anthropic/claude-opus"]
    assert _modeles_debites(db_session, u) == [OPUS]


def test_f42_appel_plateforme_refuse_hors_compte_plateforme_ou_avec_execution(db_session, socle, transport,
                                                                                monkeypatch):
    from app.services.consentement_opus_service import ConsentementOpusConfigError
    u, autre = _compte(db_session), _compte(db_session)
    monkeypatch.delenv("DH_COMPTE_PLATEFORME_ID", raising=False)
    with pytest.raises(ConsentementOpusConfigError):
        _appel_validateur(u)                                   # compte plateforme non configuré
    monkeypatch.setenv("DH_COMPTE_PLATEFORME_ID", str(u.id))
    with pytest.raises(ConsentementOpusConfigError):
        _appel_validateur(autre)                               # un client ne peut pas s'en servir
    with pytest.raises(ConsentementOpusConfigError):
        _appel_validateur(u, execution_id=196)                 # jamais sur une exécution client
    assert transport == []


def test_f42_non_regression_neutre_sur_un_livrable_sans_l_erreur():
    """Livrable passé sans règle sur Case.Status (ex. exécution 148) : la leçon ne doit rien y
    changer. Le motif attendu n'est exigé que là où le motif interdit figurait à l'origine."""
    from app.services import savoir_faire as sf
    regles = _regles("AND(ISPICKVAL(Status__c, 'Closed'), ISBLANK(Narrative__c))")
    conception = {"data_model": {"validation_rules": regles}}
    r = sf.evaluer_non_regression(candidat_isclosed(), conception, sans=copy.deepcopy(regles),
                                  avec=copy.deepcopy(regles), chemin="data_model.validation_rules")
    assert r["decision"] == "neutre", r


def test_f42_non_regression_juge_par_rapport_a_l_origine_et_au_temoin():
    """Rejeu Bolt du 05/12 (livrables 1128 et 697) : le TÉMOIN (sans leçon) inventait une règle avec
    ISPICKVAL(Status, 'Closed') ; l'évaluation concluait « améliore » sur ce bruit. Et la leçon faisait
    AJOUTER une règle absente de l'origine. Règles : « améliore » seulement si l'erreur figurait à
    l'origine ; un ajout non demandé avec la leçon dégrade ; un témoin instable rend le rejeu non concluant."""
    from app.services import savoir_faire as sf
    origine = _regles("NOT(ISBLANK(Reviewer__c))")
    conception = {"automation_design": {"validation_rules": origine}}
    ch = "automation_design.validation_rules"
    temoin_bruite = origine + [{"rule_name": "Invente", "formula": "ISPICKVAL(Status, 'Closed')"}]
    r = sf.evaluer_non_regression(candidat_isclosed(), conception, sans=temoin_bruite,
                                  avec=copy.deepcopy(origine), chemin=ch)
    assert r["decision"] == "non_concluant", r
    ajout = origine + [{"rule_name": "Closed_Case_Requires_Resolution", "formula": "IsClosed"}]
    r = sf.evaluer_non_regression(candidat_isclosed(), conception, sans=copy.deepcopy(origine), avec=ajout,
                                  chemin=ch)
    assert r["decision"] == "degrade" and any("ajouté" in m for m in r["motifs"]), r
    r = sf.evaluer_non_regression(candidat_isclosed(), conception, sans=[], avec=copy.deepcopy(origine), chemin=ch)
    assert r["decision"] == "non_concluant", r                         # témoin vide : rien à comparer
    r = sf.evaluer_non_regression(candidat_isclosed(), conception, sans=copy.deepcopy(origine),
                                  avec=copy.deepcopy(origine), chemin=ch)
    assert r["decision"] == "neutre", r
