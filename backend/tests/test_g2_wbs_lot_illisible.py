"""
Mission G / G2 — un lot de WBS au JSON illisible est redemandé UNE fois, avec la cause ;
au second échec, arrêt nommé (`WbsIncompletError`). Tous les appels du WBS portent la tâche
« wbs » (routage par tâche, sur Bolt).

Constat F1 (rejeu Bolt de 196) : le lot 2 manquait d'une accolade fermante ; le code refusait
d'assembler sans redemander (issue c). Décision de Sam (06/12) : un nouvel essai, oui.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import wbs_decoupe as wd
from tests.test_f1_1a_wbs_decoupe import (  # noqa: F401
    N_PASSES_196, FauxLLM, _entree, _n_lots, architecte, donnees)


#: Réponse réelle de Bolt au lot 2 du rejeu F1 (05/12) : accolade oubliée ligne 233, que le
#: nettoyeur JSON ne sait pas réparer (copie de preuves-f1/rejeu_bolt/lot2_reponse_brute.txt).
ILLISIBLE = (Path(__file__).parent / "fixtures" / "g2_wbs_lot2_bolt_illisible.txt").read_text()


class FauxLLMIllisible(FauxLLM):
    """Rend la réponse illisible réelle de Bolt aux appels dont le numéro est dans `illisibles`."""

    def __init__(self, illisibles=(), **kw):
        super().__init__(**kw)
        self.illisibles = set(illisibles)
        self.taches = []

    def __call__(self, prompt, system_prompt="", max_tokens=0, temperature=0, execution_id=0, tache=None):
        self.taches.append(tache)
        contenu, *reste = super().__call__(prompt, system_prompt, max_tokens, temperature, execution_id)
        if len(self.prompts) in self.illisibles:
            contenu = ILLISIBLE
        return (contenu, *reste)


def _lancer(architecte, donnees, faux, monkeypatch):
    monkeypatch.setattr(architecte, "_call_llm", faux)
    return architecte.run({"mode": "wbs", "input_content": _entree(donnees), "execution_id": 196,
                           "project_id": 1})


def test_lot_illisible_redemande_une_fois_avec_la_cause(architecte, donnees, monkeypatch):
    # Mission parallélisme SDS (09/12) : ce faux numérote les appels par ordre d'arrivée, défini
    # en série seulement ; l'arrêt en parallèle est porté par tests/test_parallele_sds_boucles.py.
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "1")
    faux = FauxLLMIllisible(illisibles={2})
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert res["success"], res.get("error")
    assert len(faux.prompts) == _n_lots(donnees) + 1 + N_PASSES_196, \
        "un seul nouvel essai, pour le seul lot illisible"
    reprise = faux.prompts[2]
    assert reprise.startswith(faux.prompts[1]), "la reprise repart du prompt du lot"
    assert "illisible" in reprise.lower() and "JSON" in reprise, "la cause est donnée au modèle"
    assert wd.elements_manquants(res["content"], wd.inventaire(donnees["conception"])) == {}
    assert res["metadata"]["reprises"] == [{"lot": "2", "cause": res["metadata"]["reprises"][0]["cause"]}]
    assert res["metadata"]["reprises"][0]["cause"]


def test_second_echec_arret_nomme_sans_appeler_la_suite(architecte, donnees, monkeypatch):
    # Mission parallélisme SDS (09/12) : ce faux numérote les appels par ordre d'arrivée, défini
    # en série seulement ; l'arrêt en parallèle est porté par tests/test_parallele_sds_boucles.py.
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "1")
    faux = FauxLLMIllisible(illisibles={2, 3})
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert not res["success"]
    assert "WbsIncompletError" in res["error"] and "lot 2" in res["error"]
    assert len(faux.prompts) == 3, "aucun lot après l'arrêt"


def test_tous_les_appels_du_wbs_portent_la_tache_wbs(architecte, donnees, monkeypatch):
    faux = FauxLLMIllisible(illisibles={1}, oublier={"DH_Draft_Reply"})
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert res["success"], res.get("error")
    assert faux.taches and set(faux.taches) == {"wbs"}, faux.taches


def test_cause_lisible_pour_un_lot_sans_phases():
    assert "phases" in wd.cause_illisible({"tasks": []})
    assert "JSON" in wd.cause_illisible({"raw": "{", "parse_error": "Expecting '}'"})
    assert wd.cause_illisible({"phases": []}) is None
    assert json  # (import gardé pour les messages)
