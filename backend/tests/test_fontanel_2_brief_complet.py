"""§2 mission plateforme Fontanel (16/12/2026) — le brief complet, une seule source nommée.

Défaut (exécution 200, projet 140, `dh_ui_db` en lecture) : `projects.description` = 317 caractères,
finit par « On veut passer sur Salesforce pour : » ; `business_requirements` = 1 567 caractères,
brief complet composé par l'assistant (`wizardPayload.buildProjectPayload`) avec la liste numérotée
sous « ## Objectifs métier ». Le juge (livrable 1285) : « brief tronqué », 1.2 réduite à 3 « besoins »
(secteur, produit, édition).

Fixtures : `fixtures/fontanel_brief_projet_140.txt` et `fixtures/fontanel_description_projet_140.txt`,
copiées de `dh_ui_db` (texte fictif, sans secret).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
BRIEF = (FIXTURES / "fontanel_brief_projet_140.txt").read_text(encoding="utf-8").rstrip("\n")
DESCRIPTION = (FIXTURES / "fontanel_description_projet_140.txt").read_text(encoding="utf-8").rstrip("\n")

OUTILS = str(Path(__file__).resolve().parents[2] / "tools")
if OUTILS not in sys.path:
    sys.path.insert(0, OUTILS)

OBJECTIFS = [
    "Le B2B : suivre les prospects entreprises",
    "L'atelier : prise de rendez-vous de réparation",
    "Un agent Agentforce sur le site",
    "Les stocks de pièces sont dans notre ERP (API REST)",
    "Pour les chefs d'atelier, un écran du planning",
    "Reprendre environ 12 000 clients et 3 ans d'historique",
    "Des tableaux de bord pour la direction",
]


class _Projet:
    id = 140
    name = "Cycles Fontanel Sales & Services"
    salesforce_product = "Service Cloud"
    organization_type = "New Implementation"

    def __init__(self, business_requirements=BRIEF, requirements_text=None, description=DESCRIPTION):
        self.business_requirements = business_requirements
        self.requirements_text = requirements_text
        self.description = description


def test_fixture_le_cas_reel():
    assert len(DESCRIPTION) == 317 and len(BRIEF) == 1567
    assert DESCRIPTION.endswith("On veut passer sur Salesforce pour :")
    assert BRIEF.startswith(DESCRIPTION)


# ───────────── la source nommée ─────────────

def test_source_unique_brief_du_projet():
    from app.services.brief_projet import brief_du_projet
    b = brief_du_projet(_Projet())
    assert b.source == "business_requirements" and b.texte == BRIEF
    # Ordre inchangé (BR-FOOTGUN-FIX) : requirements_text, puis description substantielle.
    assert brief_du_projet(_Projet(business_requirements="", requirements_text="RT")).texte == "RT"
    assert brief_du_projet(_Projet(business_requirements=None)).source == "description"
    assert brief_du_projet(_Projet(business_requirements=None, description="court")).texte == ""


def test_l_orchestrateur_lit_la_meme_source():
    from app.services import brief_projet, pm_orchestrator_service_v2 as pm
    assert pm.resolve_brief_text is not None
    assert pm.resolve_brief_text(BRIEF, None, DESCRIPTION) == brief_projet.resoudre_brief(BRIEF, None, DESCRIPTION).texte


# ───────────── section 1.2 du SDS (tools/lib/collect_sds) ─────────────

def test_section_1_2_restitue_les_sept_objectifs_entiers():
    from lib.collect_sds import _parse_initial_needs
    besoins = _parse_initial_needs(BRIEF)
    for debut in OBJECTIFS:
        assert any(b.startswith(debut) for b in besoins), debut
    agentforce = next(b for b in besoins if b.startswith("Un agent Agentforce"))
    assert agentforce.endswith("peut prendre ou déplacer un rendez-vous.")  # en entier


def test_section_1_2_controle_negatif_la_description_n_est_pas_un_besoin():
    from lib.collect_sds import _parse_initial_needs
    besoins = _parse_initial_needs(BRIEF)
    assert not any(b.startswith(("Cycles Fontanel est", "Aujourd'hui tout est")) for b in besoins)
    # Contraintes hors des besoins (décision Arvelle, point 6) : 3 lignes de contexte + 7 objectifs.
    assert not any("Environ 45 utilisateurs" in b for b in besoins)
    assert len(besoins) == 10
    assert besoins[:3] == ["Secteur : Autre", "Produit Salesforce : Service Cloud",
                           "Édition Salesforce : Unlimited"]
    # Une ligne numérotée hors liste (année, montant) n'est pas un besoin.
    assert _parse_initial_needs("Créée en 1998. Chiffre : 2.5 M€\n\n## Contexte\n- Secteur : Santé\n") == [
        "Secteur : Santé"]


def test_collect_sds_lit_le_brief_par_la_source_nommee():
    """Sans `business_requirements`, la 1.2 lit `requirements_text` (même règle que Sophie)."""
    from lib.collect_sds import brief_de_la_fiche
    assert brief_de_la_fiche({"business_requirements": BRIEF, "requirements_text": "",
                              "description": DESCRIPTION}) == BRIEF
    assert brief_de_la_fiche({"business_requirements": "", "requirements_text": "1. Un besoin",
                              "description": DESCRIPTION}) == "1. Un besoin"


# ───────────── chat de Sophie (ProjectDetailPage → /api/projects/{id}/chat) ─────────────

class _Requete:
    def __init__(self, resultat):
        self.resultat = resultat

    def filter(self, *a, **k):
        return self

    def order_by(self, *a, **k):
        return self

    def first(self):
        return self.resultat

    def all(self):
        return []


class _FausseBase:
    def __init__(self, projet):
        self.projet = projet

    def query(self, modele):
        from app.models.project import Project
        return _Requete(self.projet if modele is Project else None)


def test_chat_de_sophie_voit_le_brief_complet():
    from app.services.sophie_chat_service import SophieChatService
    service = SophieChatService(_FausseBase(_Projet()))
    contexte = service.get_project_context(140)
    prompt = service._build_system_prompt(contexte)
    for debut in OBJECTIFS:
        assert debut in prompt, debut
    assert "Environ 45 utilisateurs" in prompt


def test_chat_de_sophie_brief_trop_long_coupe_annoncee():
    from app.services.sophie_chat_service import SophieChatService
    long = "x" * 9000
    service = SophieChatService(_FausseBase(_Projet(business_requirements=long)))
    prompt = service._build_system_prompt(service.get_project_context(140))
    assert "brief tronqué" in prompt


# ───────────── reprise : résumé du projet passé à Marcus ─────────────

def test_reprise_le_resume_vient_de_sophie_pas_de_la_description():
    from app.services.pm_orchestrator_service_v2 import resume_du_projet_pour_reprise

    class _Livrable:
        content = {"content": {"project_summary": "Résumé de Sophie : B2B, atelier, Agentforce."}}

    class _Base:
        def query(self, modele):
            return _Requete(_Livrable())

    assert resume_du_projet_pour_reprise(_Base(), _Projet(), 200) == "Résumé de Sophie : B2B, atelier, Agentforce."


def test_reprise_sans_livrable_de_sophie_le_brief_complet():
    from app.services.pm_orchestrator_service_v2 import resume_du_projet_pour_reprise

    class _Base:
        def query(self, modele):
            return _Requete(None)

    resume = resume_du_projet_pour_reprise(_Base(), _Projet(), 200)
    assert resume == BRIEF and resume != DESCRIPTION
