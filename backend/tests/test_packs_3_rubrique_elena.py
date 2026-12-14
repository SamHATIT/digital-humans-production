"""Mission packs / estimation / rubrique d'Elena (14/12/2026), §3 — rubrique hors conception en section 11.

Défaut (rapport Elena/WBS §5, lu) : Elena rend `behaviours_not_in_design` (comportements demandés par
les UC et absents de la conception : {uc_id, behaviour, acceptance_criteria_ref, reason}) dans son
livrable, mais ni `collect_test_strategy` ni `test_strategy.html.j2` ne la lisent : le SDS ne la montre pas.

Attendu :
- collecte : la liste est rendue telle quelle ; **absente** du livrable (SDS d'avant la rubrique) →
  ``None``, distinct de la liste vide (Elena a déclaré « rien ») — jamais deviné vide ;
- rendu : un tableau UC / comportement / critère / raison ; liste vide → une phrase sobre, pas de
  tableau vide ; rubrique absente → aucune sous-section (contrôle négatif) ;
- sommaire : l'entrée 11.7 suit la même règle ; catalogue FR complet (rendu strict).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
OUTILS = str(RACINE / "tools")
if OUTILS not in sys.path:
    sys.path.insert(0, OUTILS)

import build_sds  # noqa: E402
from lib import collect_sds  # noqa: E402

HORS_CONCEPTION = [
    {"uc_id": "UC-012", "behaviour": "Relance automatique du client après 48 h sans réponse",
     "acceptance_criteria_ref": "AC-3", "reason": "Aucun flow planifié ni tâche dans la conception"},
    {"uc_id": "UC-031", "behaviour": "Export PDF de l'historique <b>signé</b>",
     "acceptance_criteria_ref": "AC-1", "reason": "Pas de composant de génération PDF"},
]


def _env(langue="fr"):
    from jinja2 import ChainableUndefined, Environment, FileSystemLoader
    from lib.sds_i18n import installer_i18n
    env = Environment(loader=FileSystemLoader(str(build_sds.TEMPLATES_DIR)), undefined=ChainableUndefined,
                      autoescape=False)
    for nom in ("humanize", "dot_join", "etext", "ftrim", "mermaid_safe", "mermaid_id", "mermaid_label"):
        env.filters[nom] = getattr(build_sds, nom)
    installer_i18n(env, langue)
    return env


def _qa(**extra):
    qa = {"test_strategy": {"approach": "Tests par UC"}, "traceability_matrix": [], "test_cases": [],
          "test_data_strategy": {}, "automation_plan": {}, "risk_assessment": []}
    qa.update(extra)
    return qa


def _rendre_section(qa, langue="fr"):
    return _env(langue).get_template("partials/test_strategy.html.j2").render(qa=qa, etat_experts={})


def _sous_section_11_7(html):
    m = re.search(r"<h2 id='sub-11-7'.*?(?=<h2 |</section>)", html, flags=re.S)
    return m.group(0) if m else None


# ── collecte ─────────────────────────────────────────────────────────────────

def _collecter(monkeypatch, contenu):
    monkeypatch.setattr(collect_sds, "_load_deliverable", lambda eid, typ: contenu)
    return collect_sds.collect_test_strategy(199)


def test_collecte_rend_la_rubrique(monkeypatch):
    qa = _collecter(monkeypatch, {"test_cases": [], "behaviours_not_in_design": HORS_CONCEPTION})
    assert qa["behaviours_not_in_design"] == HORS_CONCEPTION


def test_collecte_forme_ancienne_raw_markdown(monkeypatch):
    md = "```json\n" + json.dumps({"test_cases": [], "behaviours_not_in_design": HORS_CONCEPTION[:1]}) + "\n```"
    qa = _collecter(monkeypatch, {"raw_markdown": md})
    assert qa["behaviours_not_in_design"] == HORS_CONCEPTION[:1]


def test_collecte_liste_vide_distincte_de_absente(monkeypatch):
    assert _collecter(monkeypatch, {"test_cases": [], "behaviours_not_in_design": []})["behaviours_not_in_design"] == []
    # contrôle négatif : livrable d'avant la rubrique → None, pas []
    assert _collecter(monkeypatch, {"test_cases": []})["behaviours_not_in_design"] is None


def test_collecte_element_chaine_garde_le_texte(monkeypatch):
    qa = _collecter(monkeypatch, {"behaviours_not_in_design": ["Relance à 48 h", {"uc_id": "UC-1"}]})
    assert qa["behaviours_not_in_design"][0] == {"behaviour": "Relance à 48 h"}
    assert qa["behaviours_not_in_design"][1] == {"uc_id": "UC-1"}


# ── rendu de la section 11 ───────────────────────────────────────────────────

def test_rendu_tableau_fr():
    bloc = _sous_section_11_7(_rendre_section(_qa(behaviours_not_in_design=HORS_CONCEPTION)))
    assert bloc is not None, "la sous-section 11.7 doit être rendue"
    assert "Comportements hors conception" in bloc
    for entete in ("UC ID", "Comportement", "Critère", "Raison"):  # « UC ID » : en-tête neutre de 11.2
        assert f"<strong>{entete}</strong>" in bloc
    assert bloc.count("<tr>") == 1 + len(HORS_CONCEPTION)
    assert "UC-012" in bloc and "AC-3" in bloc and "Aucun flow planifié" in bloc
    assert "Relance automatique du client après 48 h sans réponse" in bloc


def test_rendu_echappe_le_html_du_modele():
    bloc = _sous_section_11_7(_rendre_section(_qa(behaviours_not_in_design=HORS_CONCEPTION)))
    assert "<b>signé</b>" not in bloc and "&lt;b&gt;signé&lt;/b&gt;" in bloc


def test_rendu_en():
    bloc = _sous_section_11_7(_rendre_section(_qa(behaviours_not_in_design=HORS_CONCEPTION), langue="en"))
    assert bloc is not None and "Behaviours not in the design" in bloc
    assert "<strong>Behaviour</strong>" in bloc and "<strong>Reason</strong>" in bloc


def test_liste_vide_phrase_sobre_sans_tableau():
    bloc = _sous_section_11_7(_rendre_section(_qa(behaviours_not_in_design=[])))
    assert bloc is not None
    assert "<table" not in bloc
    assert "Aucun comportement demandé par les cas d'usage n'est absent de la conception." in bloc


def test_rubrique_absente_aucune_sous_section():
    """Contrôle négatif : SDS d'avant la rubrique — ni titre, ni phrase « rien »."""
    html = _rendre_section(_qa(behaviours_not_in_design=None))
    assert "sub-11-7" not in html
    assert "hors conception" not in html.lower()
    html2 = _rendre_section(_qa())  # clé manquante
    assert "sub-11-7" not in html2


def test_sommaire_11_7_conditionnel():
    source = (Path(build_sds.TEMPLATES_DIR) / "sds_shell.html.j2").read_text(encoding="utf-8")
    m = re.search(r"\{%\s*if\s+[^%]*behaviours_not_in_design[^%]*%\}\s*<li><a href='#sub-11-7'>", source)
    assert m, "l'entrée 11.7 du sommaire doit dépendre de la présence de la rubrique"
    env = _env("fr")
    gabarit = env.from_string(source[m.start():source.index("{% endif %}", m.end()) + len("{% endif %}")])
    assert "#sub-11-7" in gabarit.render(qa={"behaviours_not_in_design": []})
    assert "#sub-11-7" not in gabarit.render(qa={"behaviours_not_in_design": None})
    assert "Comportements hors conception" in gabarit.render(qa={"behaviours_not_in_design": []})
