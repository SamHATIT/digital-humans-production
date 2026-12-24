"""Mission F1 — F1.1(a) : le WBS est produit par lots de sections de la conception,
assemblé par le code, et contrôlé par script : chaque flow, classe/trigger Apex,
modèle de prompt, LWC et métadonnée Agentforce de la conception en vigueur a sa tâche.

Mesure de départ (exécution 196, WBS 1225 contre conception 1222) : 15 flows sur 21,
9 éléments Apex sur 15, 3 modèles de prompt sur 3, 3 LWC sur 3 et toutes les
métadonnées Agentforce sans tâche.
"""
import gzip
import json
import re
from pathlib import Path

import pytest

from app.services import troncature
from app.services import wbs_decoupe as wd

FIXTURE = Path(__file__).parent / "fixtures" / "f1_exec196.json.gz"


@pytest.fixture(scope="module")
def donnees():
    d = json.load(gzip.open(FIXTURE))
    lignes = {r["id"]: r for r in d["agent_deliverables"]}

    def contenu(i):
        c = lignes[i]["content"]
        c = json.loads(c) if isinstance(c, str) else c
        return c.get("content", c)

    return {"conception": contenu(1222), "wbs": contenu(1225), "gap": contenu(1224)}


# ── Inventaire et contrôle ──────────────────────────────────────────────────

def test_inventaire_de_la_conception_revisee(donnees):
    inv = wd.inventaire(donnees["conception"])
    assert len(inv["flow"]) == 21
    assert len(inv["apex"]) == 15  # 12 classes + 3 triggers
    assert inv["modele_prompt"] == ["DH_Case_Summary", "DH_Draft_Reply", "DH_Case_Classification"]
    assert inv["lwc"] == ["dhAiProposalPanel", "dhCaseAlertsBanner", "dhAiAdoptionTile"]
    # 7 GenAiFunction + 4 GenAiPlugin + agent (planner/authoring : même nom) + évaluation
    assert len(inv["agentforce"]) == 13
    assert "DH_Support_Agent" in inv["agentforce"]
    assert "DH_Support_Agent_Tests" in inv["agentforce"]


def test_le_wbs_1225_est_mesure_incomplet(donnees):
    """Contrôle négatif : le script trouve les trous du WBS produit le 05/12."""
    inv = wd.inventaire(donnees["conception"])
    manque = wd.elements_manquants(donnees["wbs"], inv)
    assert {c: len(v) for c, v in manque.items()} == {
        "flow": 15, "apex": 9, "modele_prompt": 3, "lwc": 3, "agentforce": 13,
    }


def test_le_controle_est_en_mot_entier():
    inv = {"agentforce": ["DH_Support_Agent", "DH_Support_Agent_Tests"]}
    wbs = {"phases": [{"tasks": [{"name": "Créer DH_Support_Agent_Tests"}]}]}
    assert wd.elements_manquants(wbs, inv) == {"agentforce": ["DH_Support_Agent"]}


# ── Découpage ───────────────────────────────────────────────────────────────

def test_decoupage_sans_perte(donnees):
    conception, gaps = donnees["conception"], donnees["gap"]["gaps"]
    lots = wd.decouper(conception, gaps)
    inv = wd.inventaire(conception)

    tous = [(c, n) for c, noms in inv.items() for n in noms]
    vus = [(c, n) for lot in lots for c, n in lot["elements"]]
    assert sorted(vus) == sorted(tous), "chaque élément dans exactement un lot"

    ids_gaps = [g["id"] for lot in lots for g in lot["gaps"]]
    assert sorted(ids_gaps) == sorted(g["id"] for g in gaps), "chaque écart dans exactement un lot"

    for cle in conception:
        if cle in ("artifact_id", "title"):
            continue
        assert any(cle in lot["contexte"] for lot in lots), f"section {cle} perdue"

    assert all(len(lot["elements"]) <= wd.MAX_ELEMENTS_PAR_LOT for lot in lots)
    assert lots[-1]["groupe"] == "transverse"


def test_un_lot_ne_porte_que_ses_elements(donnees):
    lots = wd.decouper(donnees["conception"], donnees["gap"]["gaps"])
    lots_flows = [l for l in lots if l["groupe"] == "automatisation"]
    assert len(lots_flows) == 2
    for lot in lots_flows:
        noms = {n for _, n in lot["elements"]}
        flows = lot["contexte"]["automation_design"]["flows"]
        assert {f["api_name"] for f in flows} == noms


# ── Assemblage ──────────────────────────────────────────────────────────────

def _partie(prefixe, n, deps=None):
    taches = [{"id": f"{prefixe}-{i:03d}", "name": f"t{prefixe}{i}", "assigned_agent": "Raj",
               "effort_days": 1, "dependencies": []} for i in range(1, n + 1)]
    if deps:
        taches[-1]["dependencies"] = deps
    return {"phases": [{"id": "PHASE-01", "name": prefixe, "tasks": taches}],
            "critical_path": [taches[0]["id"]], "risks_and_mitigations": [{"risk": prefixe}]}


def test_assemblage_renumerote_et_garde_les_prerequis():
    wbs = wd.assembler([_partie("L1", 2), _partie("L2", 2, deps=["L2-001", "Objet_X__c"])])
    taches = [t for p in wbs["phases"] for t in p["tasks"]]
    assert [t["id"] for t in taches] == ["TASK-001", "TASK-002", "TASK-003", "TASK-004"]
    assert [p["id"] for p in wbs["phases"]] == ["PHASE-01", "PHASE-02"]
    assert taches[3]["dependencies"] == ["TASK-003"]
    assert taches[3]["prerequisites"] == ["Objet_X__c"], "une dépendance inconnue n'est pas jetée"
    assert wbs["critical_path"] == ["TASK-001", "TASK-003"]
    assert wbs["resource_allocation"]["Raj"]["task_count"] == 4
    assert len(wbs["risks_and_mitigations"]) == 2


def test_assemblage_refuse_un_lot_illisible():
    with pytest.raises(wd.WbsIncompletError):
        wd.assembler([_partie("L1", 1), {"raw": "{tronq", "parse_error": "x"}])


# ── Agent : boucle par lots, complément, arrêt ──────────────────────────────

def _noms_demandes(prompt):
    bloc = prompt.split(wd.MARQUEUR_ELEMENTS, 1)[1].split(wd.MARQUEUR_FIN, 1)[0]
    return re.findall(r"`([^`]+)`", bloc)


def _ecarts_demandes(prompt):
    """Essai 205 : identifiants d'écarts qu'un lot (ou le complément) doit couvrir."""
    from app.services import wbs_ecarts as we
    if we.MARQUEUR_ECARTS not in prompt:
        return []
    return re.findall(r"^- (\S+)$", prompt.split(we.MARQUEUR_ECARTS, 1)[1].split(we.MARQUEUR_FIN_ECARTS, 1)[0], re.M)


def _agent_ecart(prompt, g):
    """Agent de l'écart `g`, lu dans l'analyse d'écart du prompt."""
    m = re.search(rf'"id": ?"{re.escape(g)}".*?"assigned_agent": ?"(\w+)"', prompt, re.S)
    return m.group(1) if m else "Raj"


class FauxLLM:
    def __init__(self, oublier=(), oublier_aussi_au_complement=False, tronquer_au=None):
        self.prompts = []
        self.oublier = set(oublier)
        self.oublier_complement = oublier_aussi_au_complement
        self.tronquer_au = tronquer_au

    def __call__(self, prompt, system_prompt="", max_tokens=0, temperature=0, execution_id=0, tache=None):
        self.prompts.append(prompt)
        n = len(self.prompts)
        # Mission WBS (07/12) : les passes par destinataire et leur complément ne sont pas l'objet
        # de ces tests (lots de conception) ; elles reçoivent une réponse conforme
        # (tests/test_wbs_passes.py porte leurs règles).
        from app.services import wbs_par_destinataire as wp
        if wp.MARQUEUR_PASSE in prompt or wp.MARQUEUR_COMPLEMENT_TRANSVERSE in prompt:
            from tests.test_wbs_passes import FauxLLMPasses
            return FauxLLMPasses()(prompt)
        if n in (self.tronquer_au if isinstance(self.tronquer_au, (set, list, tuple)) else {self.tronquer_au}):
            troncature.signaler({"agent_type": "architect", "max_tokens": max_tokens,
                                 "stop_reason": "max_tokens", "model": "faux"})
        complement = wd.MARQUEUR_COMPLEMENT in prompt
        noms = [x for x in _noms_demandes(prompt)
                if complement and not self.oublier_complement or x not in self.oublier]
        taches = [{"id": f"L-{i:03d}", "name": f"Construire {x}", "assigned_agent": "Raj",
                   "dependencies": []} for i, x in enumerate(noms, 1)]
        taches += [{"id": f"L-E{i}", "name": f"Traiter {g}", "assigned_agent": _agent_ecart(prompt, g), "gap_refs": [g],
                    "dependencies": []} for i, g in enumerate(_ecarts_demandes(prompt), 1)]
        taches.append({"id": "L-999", "name": "revue", "assigned_agent": "Marcus", "dependencies": []})
        contenu = json.dumps({"phases": [{"id": "PHASE-01", "name": f"lot {n}", "tasks": taches}]})
        return contenu, 100, 50, "faux", "faux", 0.0


def _n_lots(donnees):
    """Lots de conception (le lot `transverse` est remplacé par les passes) ; les appels des
    lots précèdent toujours ceux des passes."""
    return sum(1 for l in wd.decouper(donnees["conception"], donnees["gap"]["gaps"]) if l["groupe"] != "transverse")


N_PASSES_196 = 7  # Jordan, Aisha, Elena ×3 (15 Apex → 2 sous-passes + intégration), Lucas, Marcus


def _prompts_lots(faux):
    from app.services import wbs_par_destinataire as wp
    return [p for p in faux.prompts if wp.MARQUEUR_PASSE not in p and wp.MARQUEUR_COMPLEMENT_TRANSVERSE not in p]


@pytest.fixture
def architecte(monkeypatch):
    from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
    agent = SolutionArchitectAgent()
    monkeypatch.setattr(agent, "_log_interaction", lambda **k: None)
    return agent


def _entree(donnees):
    return json.dumps({"gaps": donnees["gap"], "architecture": donnees["conception"], "constraints": ""})


def test_wbs_par_lots_complet(architecte, donnees, monkeypatch):
    faux = FauxLLM()
    monkeypatch.setattr(architecte, "_call_llm", faux)
    res = architecte.run({"mode": "wbs", "input_content": _entree(donnees), "execution_id": 196,
                          "project_id": 1})
    assert res["success"], res.get("error")
    assert len(_prompts_lots(faux)) == _n_lots(donnees), "un appel par lot, aucun complément"
    assert len(faux.prompts) == _n_lots(donnees) + N_PASSES_196
    wbs = res["content"]
    inv = wd.inventaire(donnees["conception"])
    assert wd.elements_manquants(wbs, inv) == {}
    assert res["metadata"]["controle_completude"]["manquants"] == {}


def test_wbs_un_oubli_est_complete_par_un_appel(architecte, donnees, monkeypatch):
    faux = FauxLLM(oublier={"DH_Draft_Reply", "dhAiAdoptionTile"})
    monkeypatch.setattr(architecte, "_call_llm", faux)
    res = architecte.run({"mode": "wbs", "input_content": _entree(donnees), "execution_id": 196,
                          "project_id": 1})
    assert res["success"], res.get("error")
    lots = _prompts_lots(faux)
    assert len(lots) == _n_lots(donnees) + 1
    assert sorted(_noms_demandes(lots[-1])) == ["DH_Draft_Reply", "dhAiAdoptionTile"]
    assert wd.elements_manquants(res["content"], wd.inventaire(donnees["conception"])) == {}


def test_wbs_encore_incomplet_apres_complement_echoue(architecte, donnees, monkeypatch):
    faux = FauxLLM(oublier={"DH_Draft_Reply"}, oublier_aussi_au_complement=True)
    monkeypatch.setattr(architecte, "_call_llm", faux)
    res = architecte.run({"mode": "wbs", "input_content": _entree(donnees), "execution_id": 196,
                          "project_id": 1})
    assert not res["success"]
    assert "DH_Draft_Reply" in res["error"]
    assert len(faux.prompts) == _n_lots(donnees) + 1, "un seul complément, aucune passe ensuite"


def test_wbs_s_arrete_au_premier_lot_tronque_deux_fois(architecte, donnees, monkeypatch):
    """Décision de Sam du 07/12 (complément reprise) : un lot coupé est rejoué UNE fois ; coupé
    deux fois, le WBS s'arrête sans appeler la suite. Avant : arrêt dès la première coupure."""
    # Mission parallélisme SDS (09/12) : ce faux numérote les appels par ordre d'arrivée, défini
    # en série seulement ; l'arrêt en parallèle est porté par tests/test_parallele_sds_boucles.py.
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "1")
    faux = FauxLLM(tronquer_au={2, 3})
    monkeypatch.setattr(architecte, "_call_llm", faux)
    with troncature.registre() as reg:
        res = architecte.run({"mode": "wbs", "input_content": _entree(donnees), "execution_id": 196,
                              "project_id": 1})
    assert not res["success"]
    assert len(faux.prompts) == 3, "aucun lot appelé après la seconde coupure"
    assert len(reg) == 2, "les deux coupures remontent au registre de l'orchestrateur (arrêt F1.1)"


# ── Orchestrateur : pas de suite sans WBS ───────────────────────────────────

def test_orchestrateur_s_arrete_sans_wbs():
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2, WbsNonProduitError
    with pytest.raises(WbsNonProduitError, match="incomplet"):
        PMOrchestratorServiceV2._exiger_wbs({"success": False, "error": "WBS incomplet : X"})
    PMOrchestratorServiceV2._exiger_wbs({"success": True})


def test_les_deux_sites_wbs_exigent_le_wbs():
    src = (Path(__file__).parents[1] / "app/services/pm_orchestrator_service_v2.py").read_text()
    assert src.count("self._exiger_wbs(wbs_result)") == 2
    assert "WBS generation failed" not in src
    assert "WBS failed (resume)" not in src
