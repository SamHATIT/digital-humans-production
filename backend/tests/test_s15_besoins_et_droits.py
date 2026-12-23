"""S15 (23/12/2026) — constats du juge sur la 204 : besoins coupés en 1.2, droits absents du document."""
import sys
from pathlib import Path

import pytest

OUTILS = str(Path(__file__).resolve().parents[2] / "tools")
if OUTILS not in sys.path:
    sys.path.insert(0, OUTILS)

from lib.collect_sds import _parse_initial_needs, matrice_des_droits  # noqa: E402

BRIEF_204 = """Nous sommes un domaine viticole.

## Contexte
- Secteur : Autre

## Objectifs métier
1. Comptes professionnels et contacts, avec catégorie (caviste, restaurant, hôtel), région,
   conditions tarifaires (grille A, B ou C) et encours autorisé.
2. Rapport mensuel des ventes.
Une ligne libre, sans retrait.
4. Un agent Agentforce : il répond sur
   l'état d'une commande,
   sans jamais modifier une commande.

   Un paragraphe en retrait après une ligne vide.

## Contraintes / hors-périmètre
Contraintes : déploiement sur notre org,
   pas de package géré.
"""


def test_un_besoin_sur_plusieurs_lignes_est_entier():
    assert _parse_initial_needs(BRIEF_204) == [
        "Secteur : Autre",
        "Comptes professionnels et contacts, avec catégorie (caviste, restaurant, hôtel), région, "
        "conditions tarifaires (grille A, B ou C) et encours autorisé.",
        "Rapport mensuel des ventes.",
        "Un agent Agentforce : il répond sur l'état d'une commande, sans jamais modifier une commande.",
    ]


ENSEMBLES = [
    {"api_name": "PS_A", "object_permissions": [
        {"object": "Account", "create": True, "read": True, "edit": True, "delete": False, "view_all": False},
        {"object": "Cuvee__c", "read": True}],
     "field_permissions": [{"object": "Account", "field": "Region__c", "readable": True, "editable": True},
                           {"object": "Account", "field": "Encours__c", "readable": True, "editable": False},
                           {"field": "Cuvee__c.Prix__c", "readable": True}, {"object": "Account", "field": "Cache__c", "readable": False}]},
    {"api_name": "PS_B", "object_permissions": [{"object": "Account", "read": True, "view_all": True}]},
    {"api_name": "PS_C"},
]


def test_matrice_objets_et_champs():
    m = matrice_des_droits(ENSEMBLES)
    assert m["ensembles"] == ["PS_A", "PS_B", "PS_C"]
    assert m["objets"] == [{"objet": "Account", "droits": [["create", "read", "edit"], ["read", "view_all"], []]},
                           {"objet": "Cuvee__c", "droits": [["read"], [], []]}]
    assert m["champs"] == [
        {"ensemble": "PS_A", "objet": "Account", "modifiables": ["Region__c"], "lecture": ["Encours__c"]},
        {"ensemble": "PS_A", "objet": "Cuvee__c", "modifiables": [], "lecture": ["Prix__c"]}]


@pytest.mark.parametrize("vide", [None, [], ["texte libre"], [{"api_name": "PS"}]])
def test_rien_n_est_invente(vide):
    m = matrice_des_droits(vide)
    assert m["objets"] == [] and m["champs"] == []


def _rendu(langue, matrice, monkeypatch):
    from tests import test_vague2_c_gl12_gabarit_sds as g
    i18n = g._i18n()
    d_origine = i18n.localiser_contexte
    monkeypatch.setattr(i18n, "localiser_contexte", lambda c, code: (c.update(matrice_droits=matrice), d_origine(c, code))[1])
    monkeypatch.setattr(g, "_i18n", lambda: i18n)
    return g._visible(g._rendre(langue))


def test_la_matrice_est_dans_le_document_dans_la_langue_du_client(monkeypatch):
    fr = _rendu("fr", matrice_des_droits(ENSEMBLES), monkeypatch)
    assert "Droits par objet" in fr and "Account C L M L VT —" in fr and "Cuvee__c L — —" in fr
    assert "PS_A Account Region__c Encours__c" in fr
    monkeypatch.undo()
    en = _rendu("en", matrice_des_droits(ENSEMBLES), monkeypatch)
    assert "Object permissions" in en and "Account C R E R VA —" in en


def test_sans_droits_dans_la_conception_pas_de_tableau_vide(monkeypatch):
    assert "Droits par objet" not in _rendu("fr", matrice_des_droits([]), monkeypatch)
