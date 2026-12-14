"""Mission Elena / WBS Agentforce (14/12/2026), §1 — Elena teste la conception, pas seulement les UC.

Défaut (diagnostic du 14/12, exécution 199, rapport RAPPORT_CORRECTIFS_SDS_ARVELLE §2) : chaque lot
d'Elena reçoit les UC d'Olivia complets, mais de l'architecture seulement le `data_model` allégé (sans
`architecture_decisions`, donc sans tables `remplace`), la traçabilité des UC du lot et, pour le reste
(flows compris), un index de noms. Elena teste donc ce que disent les UC (statut « Reportée », file de
gestion de flotte, Origin « Agentforce »…) faute de voir ce que la conception a retenu.

Correctif (décision de Sam du 14/12, 14 h 19) :
1. tables de renommage (`remplace`) des décisions AD-xx, partie commune EN TÊTE des lots, suivie de
   `MARQUEUR_CACHE` (mise en cache une fois, comme les lots du WBS) ;
2. détail des flows, classes et triggers Apex, agents Agentforce et modèles de prompt CITÉS par la
   traçabilité des UC du lot (filtrés par lot) ;
3. consigne : tester ce que la conception a retenu ; les comportements des UC absents de la conception
   vont dans une rubrique dédiée (`behaviours_not_in_design`) au lieu d'être testés.
Ordre, taille et concurrence des lots inchangés.

Données : contexte réel de la 199 (`fixtures/arvelle_ctx199.json.gz`, extrait en lecture seule par
`docs/missions/preuves-elena-wbs-agentforce/extraire_199.py` ; les entrées des 13 lots reconstruites
avec le code d'avant sont identiques à l'octet aux prompts réels de la 199, au `parent_br` du point 7
d'Arvelle près). Aucun appel de modèle : `_call_llm` est remplacé par un faux.
"""
from __future__ import annotations

import gzip
import json
import re
from pathlib import Path

import pytest

from app.services import elena_decoupe as ed
from app.services.llm_router_service import MARQUEUR_CACHE

FIXTURE = Path(__file__).parent / "fixtures" / "arvelle_ctx199.json.gz"
_C = {"ensure_ascii": False, "separators": (",", ":")}


@pytest.fixture(scope="module")
def ctx199():
    with gzip.open(FIXTURE, "rt", encoding="utf-8") as f:
        ctx = json.load(f)
    return dict(ctx, focus="quality_assurance")


def _cite(nom: str, texte: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(nom)}(?![A-Za-z0-9_])", texte) is not None


def _trace_du_lot(ctx, lot) -> str:
    trace = ctx["architecture"]["uc_traceability"]
    return json.dumps([trace.get(u["id"]) for u in lot], ensure_ascii=False)


def _ids_demandes(prompt):
    if ed.MARQUEUR_UCS not in prompt:
        return []
    bloc = prompt.split(ed.MARQUEUR_UCS, 1)[1].split(ed.MARQUEUR_FIN, 1)[0]
    return re.findall(r"`([^`]+)`", bloc)


class FauxLLM:
    """Répond un JSON valide ; un lot déclare un comportement hors conception pour son premier UC."""

    def __init__(self, sans_rubrique=()):
        self.prompts, self.sans_rubrique = [], set(sans_rubrique)

    def __call__(self, prompt, max_tokens=0, temperature=0, execution_id=0):
        self.prompts.append(prompt)
        ids = _ids_demandes(prompt)
        if not ids:
            corps = {"test_strategy": {"approach": "r"}, "test_data_strategy": {"seed_data": [1]},
                     "automation_plan": {"apex_tests": [1]}, "risk_assessment": [{"risk": "r"}]}
        else:
            corps = {"traceability_matrix": [{"uc_id": u, "test_case_ids": [f"TC-{u}-1"]} for u in ids],
                     "test_cases": [{"id": f"TC-{u}-1", "uc_ref": u, "title": "t"} for u in ids]}
            if ids[0] not in self.sans_rubrique:
                corps["behaviours_not_in_design"] = [
                    {"uc_id": ids[0], "behaviour": "statut Reportée", "acceptance_criteria_ref": "AC-01",
                     "reason": "absent de la conception"}]
        return "```json\n" + json.dumps(corps) + "\n```", 100, 50, "faux", "faux"


@pytest.fixture
def elena(monkeypatch):
    from agents.roles.salesforce_qa_tester import QATesterAgent
    agent = QATesterAgent()
    monkeypatch.setattr(agent, "_log_interaction", lambda **k: None)
    monkeypatch.setattr(agent, "_get_rag_context", lambda *a, **k: "")
    return agent


def _lancer(elena, ctx, faux, monkeypatch):
    monkeypatch.setattr(elena, "_call_llm", faux)
    return elena.run({"mode": "spec", "input_content": json.dumps(ctx, ensure_ascii=False),
                      "execution_id": 199, "project_id": 139})


@pytest.fixture
def prompts_lots(elena, ctx199, monkeypatch):
    faux = FauxLLM()
    res = _lancer(elena, ctx199, faux, monkeypatch)
    assert res["success"], res.get("error")
    # les lots partent en parallèle : prompts remis dans l'ordre des lots (« BATCH i/n »)
    lots = sorted((p for p in faux.prompts if _ids_demandes(p)),
                  key=lambda p: int(re.search(r"BATCH (\d+)/", p).group(1)))
    assert len(lots) == len(ed.decouper_ucs(ctx199["use_cases"])) == 13
    return lots, res


# ── 1. Tables de renommage, en tête, avant MARQUEUR_CACHE ───────────────────

def test_chaque_lot_recoit_toutes_les_tables_de_renommage_en_tete(prompts_lots, ctx199):
    lots, _ = prompts_lots
    decisions = [d for d in ctx199["architecture"]["data_model"]["architecture_decisions"] if d.get("remplace")]
    assert len(decisions) >= 10
    for p in lots:
        assert p.count(MARQUEUR_CACHE) == 1
        commun = p.split(MARQUEUR_CACHE, 1)[0]
        for d in decisions:
            assert d["id"] in commun
            assert json.dumps(d["remplace"], **_C) in commun, d["id"]


def test_la_partie_commune_est_identique_a_l_octet_d_un_lot_a_l_autre(prompts_lots):
    lots, _ = prompts_lots
    communs = {p.split(MARQUEUR_CACHE, 1)[0] for p in lots}
    assert len(communs) == 1
    commun = communs.pop()
    # le propre du lot (ses UC) est après le marqueur
    for p in lots:
        assert ed.MARQUEUR_UCS not in commun and ed.MARQUEUR_UCS in p.split(MARQUEUR_CACHE, 1)[1]


# ── 2. Détail de ce que la traçabilité du lot cite ──────────────────────────

def test_les_flows_cites_par_la_tracabilite_du_lot_sont_en_detail(prompts_lots, ctx199):
    lots, _ = prompts_lots
    flows = ctx199["architecture"]["automation_design"]["flows"]
    vus = 0
    for p, lot in zip(lots, ed.decouper_ucs(ctx199["use_cases"])):
        trace = _trace_du_lot(ctx199, lot)
        for f in flows:
            if _cite(f["api_name"], trace):
                assert json.dumps(f, **_C) in p, f["api_name"]
                vus += 1
    assert vus >= 30


def test_controle_negatif_un_flow_non_cite_par_le_lot_n_y_est_pas_en_detail(prompts_lots, ctx199):
    lots, _ = prompts_lots
    flows = ctx199["architecture"]["automation_design"]["flows"]
    absents = 0
    for p, lot in zip(lots, ed.decouper_ucs(ctx199["use_cases"])):
        trace = _trace_du_lot(ctx199, lot)
        for f in flows:
            if not _cite(f["api_name"], trace):
                assert json.dumps(f, **_C) not in p, f["api_name"]
                absents += 1
    assert absents > 300   # 13 lots × 43 flows : la très grande majorité n'est pas citée par un lot donné


def test_apex_agents_et_modeles_de_prompt_cites_sont_en_detail(prompts_lots, ctx199):
    lots, _ = prompts_lots
    ad = ctx199["architecture"]["automation_design"]
    lot_par_uc = {u["id"]: p for p, lot in zip(lots, ed.decouper_ucs(ctx199["use_cases"])) for u in lot}
    classe = next(c for c in ad["apex_classes"] if c["name"] == "AvailabilityService")
    assert json.dumps(classe, **_C) in lot_par_uc["UC-005-01"]
    trigger = next(t for t in ad["apex_triggers"] if t["name"] == "ContentDocumentLinkTrigger")
    assert json.dumps(trigger, **_C) in lot_par_uc["UC-019-01"]
    agent = next(a for a in ad["agentforce_agents"] if a["api_name"] == "Arvelle_Assistant_Client")
    assert json.dumps(agent, **_C) in lot_par_uc["UC-023-01"]       # cité par son nom
    assert json.dumps(agent, **_C) in lot_par_uc["UC-025-01"]       # cité par son sujet Declaration_Incident
    modele = next(m for m in ad["prompt_templates"] if m["api_name"] == "Resume_Agence")
    assert json.dumps(modele, **_C) in lot_par_uc["UC-028-01"]
    # contrôle négatif : le lot 1 (UC-001 à UC-003) ne cite ni agent ni modèle de prompt
    assert json.dumps(agent, **_C) not in lots[0] and json.dumps(modele, **_C) not in lots[0]


# ── 3. Consigne et rubrique dédiée ──────────────────────────────────────────

def test_la_consigne_demande_de_tester_la_conception_et_la_rubrique_dediee(prompts_lots):
    lots, _ = prompts_lots
    for p in lots:
        consigne = p.split(MARQUEUR_CACHE, 1)[1]
        assert "behaviours_not_in_design" in consigne
        assert "Test what the DESIGN retained" in consigne
        assert '{"uc_id", "behaviour", "acceptance_criteria_ref", "reason"} (empty list if none)' in consigne


def test_la_rubrique_est_assemblee_et_les_lots_qui_l_omettent_sont_comptes(elena, ctx199, monkeypatch):
    lots = ed.decouper_ucs(ctx199["use_cases"])
    sans = {lots[2][0]["id"], lots[5][0]["id"]}
    res = _lancer(elena, ctx199, FauxLLM(sans_rubrique=sans), monkeypatch)
    assert res["success"], res.get("error")
    md = res["content"]["raw_markdown"]
    doc = json.loads(md.split("```json", 1)[1].rsplit("```", 1)[0])
    assert len(doc["behaviours_not_in_design"]) == 13 - 2
    assert res["metadata"]["controle_completude"]["lots_sans_rubrique_hors_conception"] == [3, 6]


# ── 4. Garde-fous : ordre, nombre et taille des lots ─────────────────────────

def test_ordre_et_composition_des_lots_inchanges(prompts_lots, ctx199):
    lots, _ = prompts_lots
    attendu = [[u["id"] for u in lot] for lot in ed.decouper_ucs(ctx199["use_cases"])]
    assert [_ids_demandes(p) for p in lots] == attendu
    assert ed.UCS_PAR_LOT == 6 and ed.CONCURRENCE_LOTS_DEFAUT == 3


def test_taille_des_lots_raisonnable(prompts_lots):
    """Avant : 61 408 à 70 899 caractères par lot sur la 199 (prompts réels, llm_interactions
    2577-2589). Borne : celle du test G3 (120 000 caractères ≈ 34 000 jetons d'entrée)."""
    lots, _ = prompts_lots
    assert max(len(p) for p in lots) < 120_000


def test_controle_negatif_sans_table_de_renommage_ni_marqueur_ni_bloc(elena, ctx199, monkeypatch):
    import copy
    ctx = copy.deepcopy(ctx199)
    for d in ctx["architecture"]["data_model"]["architecture_decisions"]:
        d.pop("remplace", None)
    faux = FauxLLM()
    assert _lancer(elena, ctx, faux, monkeypatch)["success"]
    assert all(MARQUEUR_CACHE not in p and "RENAMING TABLES" not in p for p in faux.prompts)


def test_le_complement_partage_la_partie_commune(elena, ctx199, monkeypatch):
    monkeypatch.setenv("DH_ELENA_LOTS_CONCURRENCE", "1")
    oubli = ctx199["use_cases"][7]["id"]

    class Oublieux(FauxLLM):
        def __call__(self, prompt, **k):
            if ed.MARQUEUR_COMPLEMENT not in prompt and oubli in _ids_demandes(prompt):
                prompt = prompt.replace(f"`{oubli}`", "`ignoré`")
            return super().__call__(prompt, **k)

    faux = Oublieux()
    res = _lancer(elena, ctx199, faux, monkeypatch)
    assert res["success"], res.get("error")
    complement = faux.prompts[-1]
    assert ed.MARQUEUR_COMPLEMENT in complement
    assert complement.split(MARQUEUR_CACHE, 1)[0] == faux.prompts[1].split(MARQUEUR_CACHE, 1)[0]
