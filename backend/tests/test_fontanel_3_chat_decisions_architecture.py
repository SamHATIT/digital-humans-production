"""§3 mission plateforme Fontanel (16/12/2026) — le chat de Marcus voit toutes les décisions d'architecture.

Défaut (exécution 200, fil du chat de Marcus) : `contexte_projet_chat._conception` plafonnait le
résumé à 3 000 caractères, objets d'abord, chaque décision coupée à 240 caractères : Marcus ne
voyait ni AD-06 en entier ni AD-07 à AD-10.

Fixture : `fixtures/fontanel_conception_1276.json`, décisions, objets (api_name/label) et risques
du livrable 1276 (`dh_ui_db`, lecture seule ; texte fictif, sans secret).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

CONCEPTION = json.loads((Path(__file__).parent / "fixtures" / "fontanel_conception_1276.json").read_text(encoding="utf-8"))
ADS = CONCEPTION["data_model"]["architecture_decisions"]


class _Livrable:
    id = 1276
    deliverable_type = "architect_solution_design"

    def __init__(self, contenu):
        self.content = json.dumps({"content": contenu}, ensure_ascii=False)


@pytest.fixture
def conception(monkeypatch):
    from app.services import version_en_vigueur

    def poser(contenu):
        monkeypatch.setattr(version_en_vigueur, "conception_en_vigueur", lambda db, eid: _Livrable(contenu))
    return poser


def _texte(troncatures=None):
    from app.services.contexte_projet_chat import _conception
    return _conception(None, 200, troncatures if troncatures is not None else [])


def test_fixture_dix_decisions():
    assert [a["id"] for a in ADS] == [f"AD-{i:02d}" for i in range(1, 11)]


def test_les_dix_decisions_en_entier(conception):
    conception(CONCEPTION)
    troncatures = []
    texte = _texte(troncatures)
    for a in ADS:
        assert a["decision"] in texte, a["id"]
        assert a["topic"] in texte, a["id"]
        for ancien, nouveau in (a.get("remplace") or {}).items():
            assert f"{ancien} → {nouveau}" in texte, (a["id"], ancien)
    assert troncatures == []


def test_les_decisions_passent_en_premier(conception):
    conception(CONCEPTION)
    texte = _texte()
    assert texte.index("AD-10") < texte.index("Objets standard")
    assert texte.index("AD-10") < texte.index("Risques")


def test_au_dela_du_plafond_coupe_annoncee_jamais_au_milieu_d_une_decision(conception):
    """Contrôle : 40 décisions de 1 500 caractères dépassent le plafond ; chaque décision montrée
    l'est en entier, les autres sont nommées dans l'annonce faite au modèle."""
    from app.services import contexte_projet_chat as cpc
    grosses = [{"id": f"AD-{i:02d}", "topic": f"Sujet {i}", "decision": f"Début {i}. " + "y" * 1500 + f" Fin {i}."}
               for i in range(1, 41)]
    conception({"data_model": {"architecture_decisions": grosses}, "risks": [{"risk": "R"}]})
    troncatures = []
    texte = _texte(troncatures)
    assert len(texte) <= cpc.PLAFOND_CONCEPTION + 1000
    montrees = [a for a in grosses if f"{a['id']} {a['topic']}" in texte]
    assert 0 < len(montrees) < 40
    for a in montrees:
        assert a["decision"] in texte, a["id"]
    omises = [a["id"] for a in grosses if a not in montrees]
    assert "décisions d'architecture non montrées" in texte
    assert ", ".join(omises) in texte
    assert troncatures and "conception" in troncatures[0]
    for i in range(1, 41):  # aucune décision coupée : début et fin vont ensemble
        assert (f"Début {i}." in texte) == (f"Fin {i}." in texte), i
