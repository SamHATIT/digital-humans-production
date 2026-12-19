"""Exécution 201 (19/12/2026, projet 141, org Developer connectée par OAuth) : la phase 3.0 a constaté
« Type declare 'greenfield' contredit par l'org : renseignee. On suit l'org — mode existing », puis
`_get_salesforce_metadata` a refusé (`greenfield_or_not_connected`) parce qu'il testait encore le type
déclaré (ARCH-001), contrairement à la règle de la phase 3.0 posée après l'exécution 167 : le fait qui
compte est la présence d'une org, pas la case cochée. Marcus a fait l'état des lieux sur un état vide.

Faux client HTTP et faux sous-processus (fixtures de `test_etat_des_lieux_oauth`) : aucun appel Salesforce.
"""
from __future__ import annotations

from types import SimpleNamespace

from tests.test_etat_des_lieux_oauth import _FauxSf, _etat_des_lieux, _orchestrateur, org_b  # noqa: F401
from tests.test_oauth_mydomain import dns  # noqa: F401


def test_org_connectee_projet_declare_greenfield_est_lue(org_b):
    org_b.projet.project_type = "greenfield"
    sf = _FauxSf()
    moi, sauves = _orchestrateur(sf)
    r = _etat_des_lieux(moi, org_b.projet)
    assert r.get("error") != "greenfield_or_not_connected", r
    assert r["success"] is True, r
    assert r["full_metadata"]["objects"] == ["Account", "Vehicule__c"]
    assert sf.commandes()[-1] == "sf org logout"


def test_controle_negatif_org_non_connectee_aucune_lecture(org_b):
    org_b.projet.project_type = "greenfield"
    org_b.projet.sf_connected = False
    sf = _FauxSf()
    moi, sauves = _orchestrateur(sf)
    r = _etat_des_lieux(moi, org_b.projet)
    assert r["success"] is False and r["error"] == "greenfield_or_not_connected"
    assert sf.appels == [] and sauves == []


def test_org_presente_par_connexion_ou_utilisateur():
    from app.services.pm_orchestrator_service_v2 import org_presente
    p = lambda **k: SimpleNamespace(**{"sf_connected": False, "sf_username": None, **k})  # noqa: E731
    assert org_presente(p(sf_connected=True)) is True, "org OAuth sans utilisateur saisi"
    assert org_presente(p(sf_username="admin@org.test")) is True, "règle de l'exécution 167 inchangée"
    assert org_presente(p()) is False
    assert org_presente(None) is False
