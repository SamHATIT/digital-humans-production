"""Mission WBS reprise (16/12/2026), §1 — le WBS ne perd plus les classes Apex groupées par la conception.

Défaut (studio, exécution 200, 14:32:05 UTC) : `WbsIncompletError : éléments de la conception sans
tâche : apex : ErpStockClient / SyncStockErpQueueable / SyncStockErpService / JournalSynchroService`.

Cause (rejeu des entrées et sorties enregistrées dans `llm_interactions`, fixture ci-dessous) : la
conception 1276 décrit les quatre classes de la synchronisation ERP dans UNE entrée de
`automation_design.apex_classes`, dont le `name` est « ErpStockClient / SyncStockErpQueueable /
SyncStockErpService / JournalSynchroService ». `wbs_decoupe.inventaire` prenait ce libellé entier pour
un seul élément, et `elements_manquants` le cherchait tel quel (mot entier) dans les tâches. Les
lots 2 et 3 nommaient pourtant chacune des quatre classes (15 à 18 fois chacune dans la réponse du
lot 2), et les deux réponses du complément aussi : aucune tâche ne pouvait contenir le libellé
composé, le complément était voué à l'échec.

Correctif : un nom fait de plusieurs noms d'API séparés par « / », « , », « ; », « + » ou « & » est
inventorié comme autant d'éléments ; chacun doit avoir sa tâche. Un nom qui n'a pas cette forme
reste entier (rien n'est deviné). Le contexte d'un lot garde l'entrée de la conception dès qu'il
porte un de ses noms.

Fixture `wbs_exec200.json.gz` : conception 1276, écarts 1278, contraintes du projet 140 (vides) et
réponses brutes des 7 lots et des 2 appels du complément (llm_interactions 2645 à 2653), extraites
de `dh_ui_db` en lecture seule. Avec le code d'avant (67b0b6c), les 7 prompts de lots et le prompt du
complément régénérés depuis cette fixture sont identiques à l'octet aux prompts enregistrés
(docs/missions/preuves-wbs-reprise/fixture_exec200.py).
"""
from __future__ import annotations

import gzip
import json
import re
from pathlib import Path

import pytest

from app.services import wbs_decoupe as wd
from app.services import wbs_par_destinataire as wp
from tests.test_f1_1a_wbs_decoupe import _agent_ecart, _ecarts_demandes, architecte  # noqa: F401
from tests.test_wbs_passes import FauxLLMPasses

FIXTURE = Path(__file__).parent / "fixtures" / "wbs_exec200.json.gz"
ERP = ["ErpStockClient", "SyncStockErpQueueable", "SyncStockErpService", "JournalSynchroService"]
COMPOSE = " / ".join(ERP)
#: Lots enregistrés de la 200 (code d'avant) : groupe de chaque lot, dans l'ordre.
GROUPES_200 = ["modele_donnees", "securite", "apex", "automatisation", "automatisation",
               "automatisation", "interface"]


@pytest.fixture(scope="module")
def r200():
    with gzip.open(FIXTURE, "rt", encoding="utf-8") as f:
        return json.load(f)


def _parse(texte):
    from agents.roles.salesforce_solution_architect import _parse_json_content
    return _parse_json_content(texte)


def _lots_enregistres(r200, retirer=None):
    out = []
    for i in range(1, 8):
        texte = r200["reponses"][f"lot_{i}"]
        if retirer:
            texte = texte.replace(retirer, "Xx")
        out.append(_parse(texte))
    return out


# ── Inventaire ──────────────────────────────────────────────────────────────

def test_inventaire_200_separe_les_classes_groupees(r200):
    inv = wd.inventaire(r200["architecture"])
    assert COMPOSE not in inv["apex"]
    for n in ERP:
        assert n in inv["apex"], n
    assert len(inv["apex"]) == 15   # 9 classes seules + 4 groupées + 2 triggers


def test_nom_compose_seulement_s_il_ne_contient_que_des_noms_d_api():
    assert wd._scinder("A / B") == ["A", "B"]
    assert wd._scinder("Alpha_1,Beta; Gamma + Delta & Eps") == ["Alpha_1", "Beta", "Gamma", "Delta", "Eps"]
    # contrôle négatif : rien n'est deviné
    assert wd._scinder("Classe de synchro / ERP") == ["Classe de synchro / ERP"]
    assert wd._scinder("PilotageAgenceActions.getResumeDuJour") == ["PilotageAgenceActions.getResumeDuJour"]
    assert wd._scinder("Seul") == ["Seul"]


def test_le_lot_apex_garde_l_entree_groupee_de_la_conception(r200):
    lots, _ = wp.separer_transverse(wd.decouper(r200["architecture"], r200["gaps"]["gaps"]))
    porteurs = [l for l in lots if any(n in ERP for _, n in l["elements"])]
    assert porteurs, "les classes ERP sont dans un lot"
    for l in porteurs:
        noms = [x.get("name") for x in l["contexte"]["automation_design"]["apex_classes"]]
        assert COMPOSE in noms, "la description des classes suit leur lot"
    elements = [(c, n) for l in lots for c, n in l["elements"]]
    assert len(elements) == len(set(elements)), "chaque élément dans un seul lot"


# ── Garde sur les sorties enregistrées ──────────────────────────────────────

def test_sorties_enregistrees_des_lots_couvrent_toute_la_conception(r200):
    """Le cas qui échouait : les 7 réponses enregistrées des lots, assemblées, couvrent l'inventaire."""
    wbs = wd.assembler(_lots_enregistres(r200))
    assert wd.elements_manquants(wbs, wd.inventaire(r200["architecture"])) == {}


def test_controle_negatif_un_element_reellement_absent_reste_manquant(r200):
    wbs = wd.assembler(_lots_enregistres(r200, retirer="SyncStockErpQueueable"))
    assert wd.elements_manquants(wbs, wd.inventaire(r200["architecture"])) == {
        "apex": ["SyncStockErpQueueable"]}


# ── Boucle de Marcus rejouée ────────────────────────────────────────────────

class RejeuLots200(FauxLLMPasses):
    """Faux routeur : chaque lot de conception reçoit la réponse ENREGISTRÉE de la 200 pour son groupe
    (le complément, les réponses enregistrées du complément, dans l'ordre) ; les passes transverses,
    jamais atteintes par la 200, sont simulées par FauxLLMPasses.

    Le correctif fait passer l'Apex de 12 à 15 éléments, donc de 1 à 2 lots (plafond de 12) : chaque
    tâche de la réponse enregistrée du lot Apex va au premier sous-lot dont elle nomme un élément (au
    premier sous-lot si elle n'en nomme aucun). Aucune tâche n'est inventée ni dupliquée."""

    def __init__(self, r200, retirer=None):
        super().__init__()
        self.retirer = retirer
        self.r200 = r200
        self.complements = 0
        self.complements_ecarts = []
        self.lots_appeles = []
        lots, _ = wp.separer_transverse(wd.decouper(r200["architecture"], r200["gaps"]["gaps"]))
        self.reponses = self._repartir(lots)

    def _texte(self, cle):
        t = self.r200["reponses"][cle]
        return t.replace(self.retirer, "Xx") if self.retirer else t

    def _repartir(self, lots):
        par_groupe = {}
        for i, g in enumerate(GROUPES_200, 1):
            par_groupe.setdefault(g, []).append(_parse(self._texte(f"lot_{i}")))
        out = {}
        for g in dict.fromkeys(l["groupe"] for l in lots):
            nouveaux = [i for i, l in enumerate(lots, 1) if l["groupe"] == g]
            anciens = par_groupe[g]
            if len(nouveaux) == len(anciens):
                out.update(zip(nouveaux, (json.dumps(a, ensure_ascii=False) for a in anciens)))
                continue
            assert len(anciens) == 1, "seul l'Apex change de nombre de lots"
            noms = {i: {n for _, n in lots[i - 1]["elements"]} for i in nouveaux}
            taches = {i: [] for i in nouveaux}
            for t in wp.taches(anciens[0]):
                texte = json.dumps(t, ensure_ascii=False)
                cible = next((i for i in nouveaux if any(wd._present(n, texte) for n in noms[i])), nouveaux[0])
                taches[cible].append(t)
            for i in nouveaux:
                out[i] = json.dumps({"phases": [{"id": f"P{i}", "name": lots[i - 1]["titre"],
                                                 "tasks": taches[i]}]}, ensure_ascii=False)
        return out

    def __call__(self, prompt, system_prompt="", max_tokens=0, temperature=0, execution_id=0, tache=None):
        if wp.MARQUEUR_PASSE in prompt or wp.MARQUEUR_COMPLEMENT_TRANSVERSE in prompt:
            return super().__call__(prompt, system_prompt, max_tokens, temperature, execution_id, tache)
        self.prompts.append(prompt)
        if wd.MARQUEUR_COMPLEMENT in prompt:
            self.complements += 1
            if not re.search(r"^- `", prompt.split(wd.MARQUEUR_ELEMENTS)[1].split(wd.MARQUEUR_FIN)[0], re.M):
                # Essai 205 (24/12) : tous les éléments ont leur tâche, seuls des écarts n'étaient cités par
                # aucune (4 sur le WBS livré de la 200) ; les enregistrements sont antérieurs à ce contrôle.
                self.complements_ecarts = _ecarts_demandes(prompt)
                ts = [{"id": f"C-{i:03d}", "name": g, "assigned_agent": _agent_ecart(prompt, g), "gap_refs": [g]}
                      for i, g in enumerate(self.complements_ecarts, 1)]
                return json.dumps({"phases": [{"id": "C-P1", "name": "c", "tasks": ts}]}), 100, 50, "rejeu-200", "rejeu", 0.0
            cle = "complement" if self.complements == 1 else "complement_r"
            return self._texte(cle), 100, 50, "rejeu-200", "rejeu", 0.0
        n = int(re.search(r"## SCOPE OF THIS CALL — LOT (\d+)/\d+", prompt).group(1))
        self.lots_appeles.append(n)
        return self.reponses[n], 100, 50, "rejeu-200", "rejeu", 0.0


def _lancer(architecte, r200, faux, monkeypatch):
    monkeypatch.setattr(architecte, "_call_llm", faux)
    entree = json.dumps({"gaps": r200["gaps"], "architecture": r200["architecture"], "constraints": ""})
    return architecte.run({"mode": "wbs", "input_content": entree, "execution_id": 200, "project_id": 140})


def test_marcus_wbs_200_rejoue_aboutit_sans_complement(architecte, r200, monkeypatch):  # noqa: F811
    faux = RejeuLots200(r200)
    res = _lancer(architecte, r200, faux, monkeypatch)
    assert res["success"], res.get("error")
    assert faux.complements <= 1 and faux.complements_ecarts, "aucun élément au complément : les lots enregistrés " \
        "couvraient déjà les quatre classes ; seuls des écarts non cités y partent (essai 205)"
    md = res["metadata"]
    assert md["controle_completude"]["manquants"] == {}
    taches = wp.taches(res["content"])
    for n in ERP:
        # chaque classe a une tâche de développement ET un test unitaire (passe Elena)
        assert any(wd._present(n, json.dumps(t, ensure_ascii=False)) for t in taches
                   if t.get("task_type") != "test_unit"), n
        assert any(wd._present(n, json.dumps(t, ensure_ascii=False)) for t in taches
                   if t.get("task_type") == "test_unit"), n


def test_marcus_wbs_200_controle_negatif_classe_absente_arret_nomme(architecte, r200, monkeypatch):  # noqa: F811
    """Une classe réellement absente des lots ET du complément : l'arrêt nomme la classe, pas un libellé."""
    faux = RejeuLots200(r200, retirer="SyncStockErpQueueable")
    res = _lancer(architecte, r200, faux, monkeypatch)
    assert not res["success"]
    assert faux.complements >= 1, "un appel de complément a été tenté"
    assert "WbsIncompletError" in res["error"]
    assert "apex : SyncStockErpQueueable" in res["error"]
    assert COMPOSE not in res["error"]
