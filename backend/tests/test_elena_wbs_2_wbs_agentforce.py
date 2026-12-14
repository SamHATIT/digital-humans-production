"""Mission Elena / WBS Agentforce (14/12/2026), §2 — le WBS couvre Agentforce et les modèles de prompt.

Défaut (199, conception 1262) : `wbs_decoupe.SPECS_ELEMENTS` lisait les formes `agentforce_design.agent`
et `agentforce_metadata.*`, mais Marcus a rendu `automation_design.agentforce_agents` (2 agents,
6 sujets, actions) et `automation_design.prompt_templates` (2 modèles). Inventaire : 0 élément
Agentforce, 0 modèle de prompt ; aucun lot Agentforce ; le contrôle de complétude ne pouvait rien
déclarer manquant.

Correctif : agents, sujets et actions (`agentforce`) et modèles de prompt (`modele_prompt`) sont
inventoriés et vont au groupe `agentforce` existant (après l'Apex et les flows que les actions
appellent, avant l'interface) ; leurs sections suivent ce groupe ; le contrôle de complétude les couvre.
"""
from __future__ import annotations

import copy
import gzip
import hashlib
import json
from pathlib import Path

import pytest

from app.services import wbs_decoupe as wd

FIXTURE = Path(__file__).parent / "fixtures" / "arvelle_ctx199.json.gz"

AGENTS = ["Arvelle_Assistant_Client", "Arvelle_Pilotage_Agence"]
SUJETS = ["Verification_Identite", "Reservation_Prolongation", "Declaration_Incident",
          "Information_Maintenance", "Litiges_Escalade", "Pilotage_Agence"]
ACTIONS = ["AF_Agent_Envoyer_Code", "AF_Agent_Valider_Code", "AF_Agent_Rechercher_Disponibilite",
           "AF_Agent_Creer_Reservation", "AF_Agent_Lister_Locations", "AF_Agent_Prolonger_Location",
           "AF_Agent_Declarer_Incident", "AF_Agent_Prochaine_Maintenance", "AF_Agent_Escalader_Litige",
           "AF_Agent_Enregistrer_Rappel", "Escalation", "PilotageAgenceActions.getResumeDuJour",
           "PilotageAgenceActions.listerActionsOuvertes", "PilotageAgenceActions.detailSituation"]
MODELES = ["Resume_Agence", "Libelle_Action_Recommandee"]
#: Empreinte des lots de la conception 1262 SANS agentforce_agents ni prompt_templates, calculée avec
#: le code d'avant (c345461) par docs/missions/preuves-elena-wbs-agentforce/lots_wbs_199.py.
EMPREINTE_SANS_AGENTFORCE_AVANT = "1af1f5d416b77f40"


@pytest.fixture(scope="module")
def conception():
    with gzip.open(FIXTURE, "rt", encoding="utf-8") as f:
        return json.load(f)["architecture"]


def _empreinte(lots):
    return hashlib.sha256(json.dumps(lots, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]


def test_inventaire_lit_agents_sujets_actions_et_modeles_de_prompt(conception):
    inv = wd.inventaire(conception)
    assert inv["agentforce"] == AGENTS + SUJETS + ACTIONS
    assert inv["modele_prompt"] == MODELES


def test_lots_agentforce_apres_apex_et_flows_avant_interface(conception):
    lots = wd.decouper(conception, [])
    g = [l["groupe"] for l in lots]
    assert g == ["modele_donnees", "securite", "apex", "apex", "apex", "automatisation", "automatisation",
                 "automatisation", "automatisation", "agentforce", "agentforce", "interface", "transverse"], g
    af = [(c, n) for l in lots if l["groupe"] == "agentforce" for c, n in l["elements"]]
    attendus = [("agentforce", n) for n in AGENTS + SUJETS + ACTIONS] + [("modele_prompt", n) for n in MODELES]
    assert sorted(af) == sorted(attendus) and len(af) == len(set(af))
    # aucun élément Agentforce ou modèle de prompt hors du groupe agentforce
    ailleurs = [(c, n) for l in lots if l["groupe"] != "agentforce" for c, n in l["elements"]
                if c in ("agentforce", "modele_prompt")]
    assert ailleurs == []


def test_les_sections_agentforce_suivent_le_lot_agentforce(conception):
    lots = wd.decouper(conception, [])
    for l in lots:
        ad = l["contexte"].get("automation_design", {})
        if l["groupe"] == "agentforce":
            noms = {n for _, n in l["elements"]}
            # un agent n'est donné que s'il porte un élément du lot (lui-même, un sujet ou une action)
            for a in ad.get("agentforce_agents", []):
                propres = {a["api_name"]} | {t["name"] for t in a["topics"]} | {
                    x.split(" ")[0] for t in a["topics"] for x in t["actions"]}
                assert propres & noms, a["api_name"]
            for m in ad.get("prompt_templates", []):
                assert m["api_name"] in noms
        else:
            assert "agentforce_agents" not in ad and "prompt_templates" not in ad, l["groupe"]
    tous = [a["api_name"] for l in lots if l["groupe"] == "agentforce"
            for a in l["contexte"]["automation_design"].get("agentforce_agents", [])]
    assert set(tous) == set(AGENTS)


def test_un_element_agentforce_sans_tache_est_un_manque_declare(conception):
    inv = wd.inventaire(conception)
    oublies = {"Arvelle_Pilotage_Agence", "Litiges_Escalade", "PilotageAgenceActions.detailSituation",
               "Resume_Agence"}
    noms = [n for v in inv.values() for n in v if n not in oublies]
    wbs = {"phases": [{"tasks": [{"name": f"Construire {n}"} for n in noms]}]}
    manque = wd.elements_manquants(wbs, inv)
    assert manque == {"agentforce": ["Arvelle_Pilotage_Agence", "Litiges_Escalade",
                                     "PilotageAgenceActions.detailSituation"],
                      "modele_prompt": ["Resume_Agence"]}
    lot_c = wd.lot_complement(conception, [], manque)
    agents = [a["api_name"] for a in lot_c["contexte"]["automation_design.agentforce_agents"]]
    assert agents == ["Arvelle_Assistant_Client", "Arvelle_Pilotage_Agence"]   # Litiges_Escalade → 1er agent
    assert [m["api_name"] for m in lot_c["contexte"]["automation_design.prompt_templates"]] == ["Resume_Agence"]
    assert "Arvelle_Pilotage_Agence" in wd.bloc_complement(lot_c)


def test_controle_negatif_une_conception_sans_agentforce_produit_les_memes_lots(conception):
    sans = copy.deepcopy(conception)
    for cle in ("agentforce_agents", "prompt_templates"):
        sans["automation_design"].pop(cle)
    assert _empreinte(wd.decouper(sans, [])) == EMPREINTE_SANS_AGENTFORCE_AVANT
    inv = wd.inventaire(sans)
    assert inv["agentforce"] == [] and inv["modele_prompt"] == []


def test_controle_negatif_une_liste_de_chaines_hors_agentforce_reste_ignoree_comme_avant():
    """Seules les actions (chemin imbriqué) sont nommées depuis une chaîne ; une section de premier
    niveau écrite en chaînes reste hors inventaire, comme avec le code d'avant."""
    conception = {"automation_design": {"apex_classes": ["FooService", {"name": "BarService"}],
                                        "flows": ["Flow_En_Chaine"]}}
    assert wd.inventaire(conception)["apex"] == ["BarService"]
    assert wd.inventaire(conception)["flow"] == []
