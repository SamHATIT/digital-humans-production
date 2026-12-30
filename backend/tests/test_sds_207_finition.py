"""30/12/2026 — finitions relevées sur le SDS de la 207 : décision de mise en service, charges de quelques secondes, objectifs du brief
perdus en 1.2, JSON brut en 10.4, note interne recopiée."""
import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "tools"))
from app.services import mise_en_production as mp  # noqa: E402
from lib.collect_sds import _parse_initial_needs, _sans_note_interne  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def _wbs(n):
    return json.loads((FIX / n / "wbs.json").read_text(encoding="utf-8"))


def _t(w):
    return {t["id"]: t for p in w["phases"] for t in p["tasks"]}


def test_decision_puis_production_puis_controle():
    w = mp.completer(_wbs("exec207"))
    ts = _t(w)
    prod = next(i for i, t in ts.items() if mp.est_mise_en_production(t))
    assert "TASK-088" in ts[prod]["dependencies"]  # go/no-go
    for apres in ("TASK-055", "TASK-071"):  # chargement et contrôle faits en production
        assert prod in ts[apres]["dependencies"] and apres not in mp.ancetres(list(ts.values()), [prod])
    assert prod not in ts["TASK-054"]["dependencies"]  # la sauvegarde précède
    assert not mp.cycle({i: t.get("dependencies") or [] for i, t in ts.items()})


def test_sans_decision_ni_controle_rien_ne_change():
    w = {"phases": [{"id": "P", "tasks": [
        {"id": "TASK-001", "name": "Créer", "task_type": "dev_data_model", "assigned_agent": "Raj", "dependencies": [], "effort_days": 0.5},
        {"id": "TASK-002", "name": "Préparer le contrôle en production", "task_type": "test_integration", "assigned_agent": "Elena", "dependencies": ["TASK-001"], "effort_days": 0.1}]}]}
    ts = _t(mp.completer(w))
    assert ts["TASK-002"]["dependencies"] == ["TASK-001"] and (ts["TASK-001"]["effort_days"], ts["TASK-002"]["effort_days"]) == (0.5, 0.1)


def test_plus_de_revue_de_quelques_secondes():
    w = mp.completer(_wbs("exec207"))
    marcus = [t for t in _t(w).values() if t["assigned_agent"] == "Marcus"]
    assert min(t["effort_days"] for t in marcus) == mp.JOURS_MINIMUM
    assert abs(w["resource_allocation"]["Marcus"]["effort_days"] - sum(t["effort_days"] for t in marcus)) < 0.01


OBJECTIFS = "Atelier.\n\n## Contexte\n- Secteur : Autre\n\n## Objectifs métier\nNous voulons :\n\nUn catalogue.\nUn rappel.\n\n## Contraintes\nBudget serré.\n"


def test_les_objectifs_sans_puce_sont_dans_la_section_1_2():
    assert _parse_initial_needs(OBJECTIFS) == ["Secteur : Autre", "Un catalogue.", "Un rappel."]


def test_une_section_a_puces_garde_ses_lignes_libres_dehors():
    assert _parse_initial_needs("## Objectifs métier\n- Un catalogue.\nUne remarque.\n") == ["Un catalogue."]


def test_note_interne_retiree():
    assert _sans_note_interne({"a": ["Rapport (Reporting, section déjà générée)", "Fiche, déjà générée par le client"]}) == {
        "a": ["Rapport (Reporting)", "Fiche, déjà générée par le client"]}


def test_plus_de_json_brut_en_10_4():
    from tests.test_sds_206_derniers import _rendu
    h = _rendu("training.html.j2", training={"adoption_plan": {"champions_program": {"count": 1, "responsibilities": ["Répondre à l'accueil", "Noter"], "suivi": {"par": "Lucas"}}}})
    assert "\\u00" not in h and "[" not in h.split("Répondre")[0][-40:] and "Répondre à l'accueil ; Noter" in h and "Lucas" in h
