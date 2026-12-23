"""23/12/2026 — un fichier au mauvais endroit revient à son auteur avant toute revue payée."""
import asyncio
import re
from unittest.mock import MagicMock, patch

import pytest

from app.services import chemins_metadonnees as cm
from app.services.phased_build_executor import PhasedBuildExecutor
from tests.services.test_b8_aucune_tache_perdue import _executeur

R = cm.RACINE


@pytest.mark.parametrize("chemin", [
    "flows/F.flow-meta.xml", "classes/A.cls", "classes/A.cls-meta.xml", "triggers/T.trigger-meta.xml",
    "lwc/carte/carte.js", "lwc/carte/carte.js-meta.xml", "objects/A__c/fields/B__c.field-meta.xml",
    "reports/Ventes/Mensuel.report-meta.xml", "reports/Ventes.reportFolder-meta.xml",
    "layouts/Order-Commande Layout.layout-meta.xml", "staticresources/carte.js", "customMetadata/T.X.md-meta.xml",
])
def test_chemins_valides(chemin):
    assert cm.defauts({R + chemin: "x"}) == []


@pytest.mark.parametrize("chemin,mot", [
    (R + "lightningPages/A-lightningPage-meta.xml", "lightningPages"), (R + "flexipages/A-flexipage-meta.xml", ".flexipage-meta.xml"),
    (R + "reports/V-report-meta.xml", ".report-meta.xml"), ("classes/A.cls", R), (R + "seul.xml", "seul.xml"),
])
def test_chemins_refuses(chemin, mot):
    (d,) = cm.defauts({chemin: "x"})
    assert d["file"] == chemin and mot in d["issue"]


def test_l_aide_ne_cite_que_des_chemins_valides():
    exemples = re.findall(r"[A-Za-z]+/[\w/.-]+-meta\.xml", cm.AIDE)
    assert len(exemples) >= 20 and cm.defauts({R + e: "x" for e in exemples}) == []


def test_refus_sans_appel_paye_et_correction_ciblee():
    interdit = MagicMock(side_effect=AssertionError("revue payée inutile"))
    mauvais = R + "lightningPages/A-lightningPage-meta.xml"
    with patch("agents.roles.salesforce_qa_tester.generate_test", interdit):
        r = asyncio.run(PhasedBuildExecutor._elena_review(_executeur(), 5, {"files": {mauvais: "<a/>"}}))
    assert r["verdict"] == "FAIL" and r["issues"][0]["file"] == mauvais and "flexipages/" in r["feedback_for_developer"]


def test_la_phase_6_garde_ses_scripts():
    faux = MagicMock(return_value={"verdict": "PASS"})
    with patch("agents.roles.salesforce_qa_tester.generate_test", faux):
        r = asyncio.run(PhasedBuildExecutor._elena_review(_executeur(), 6, {"files": {"scripts/data/01_comptes.apex": "x"}}))
    assert r["verdict"] == "PASS"


@pytest.mark.parametrize("ordre", [(0, 1), (1, 0)])
def test_deux_lots_pour_un_meme_ensemble_le_plus_complet_reste(ordre):
    from app.services.phase_aggregator import PhaseAggregator
    lots = [{"operations": [{"type": "create_permission_set", "api_name": "PS_A", "object_permissions": []},
                            {"type": "create_permission_set", "api_name": "PS_B", "object_permissions": [1]}]},
            {"operations": [{"type": "create_permission_set", "api_name": "PS_A", "object_permissions": [1, 2],
                             "field_permissions": [1]}]}]
    ops = PhaseAggregator().aggregate_security([lots[i] for i in ordre])["operations"]
    assert {o["api_name"]: len(o["object_permissions"]) for o in ops} == {"PS_A": 2, "PS_B": 1}
    assert [o["order"] for o in ops] == [1, 2]
