"""Correctifs Arvelle (14/12/2026), point 6 — la section 1.2 restitue le besoin réel du brief.

Défaut (199, livrable 1270) : 1.2 « Besoins métier initiaux » ne montrait que trois lignes :
« Secteur : Logistique », « Produit Salesforce : Service Cloud », « Édition Salesforce : Unlimited ».
Cause (`tools/lib/collect_sds._parse_initial_needs`) : seules les lignes à puce (« - ») étaient lues ;
l'assistant écrit les besoins SANS puce sous « Besoins : » (fixture : brief réel du projet 139,
copié de `projects.business_requirements`). Les 8 besoins (parc, réservations, maintenance, alertes,
sinistres, facturation, deux agents Agentforce) étaient perdus.

« Secteur : Logistique » n'est pas un défaut de calcul : c'est la valeur choisie dans l'assistant
(liste fermée de `ProjectWizard.tsx`, sans secteur « location de véhicules / BTP »). Elle reste.
"""
from __future__ import annotations

import sys
from pathlib import Path

OUTILS = str(Path(__file__).resolve().parents[2] / "tools")
if OUTILS not in sys.path:
    sys.path.insert(0, OUTILS)

from lib.collect_sds import _parse_initial_needs  # noqa: E402

BRIEF = (Path(__file__).parent / "fixtures" / "arvelle_brief_projet_139.txt").read_text(encoding="utf-8")


def test_les_besoins_sans_puce_sous_besoins_sont_restitues():
    besoins = _parse_initial_needs(BRIEF)
    assert any(b.startswith("Parc de véhicules") for b in besoins)
    assert any(b.startswith("Agent Agentforce pour les chefs d'agence") for b in besoins)
    assert any(b.startswith("Facturation mensuelle") for b in besoins)
    assert len([b for b in besoins if not b.startswith(("Secteur", "Produit", "Édition"))]) == 8


def test_le_contexte_reste_et_l_ordre_du_brief_est_garde():
    besoins = _parse_initial_needs(BRIEF)
    assert besoins[:3] == ["Secteur : Logistique", "Produit Salesforce : Service Cloud",
                           "Édition Salesforce : Unlimited"]


def test_controle_negatif_hors_besoins_rien_n_est_ajoute():
    # Les lignes de description, de type et de contraintes ne sont pas des besoins.
    besoins = _parse_initial_needs(BRIEF)
    assert not any(b.startswith(("Description :", "Type :", "Systèmes existants", "Arvelle Utilitaires loue"))
                   for b in besoins)
    assert _parse_initial_needs("Texte libre.\n\n## Contexte\n- Secteur : Santé\n") == ["Secteur : Santé"]
