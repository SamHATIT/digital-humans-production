"""23/12/2026 — phases 4 et 5 de Raj : un format que le déploiement sait lire (essai réel sur Bolt, 204)."""
import asyncio
import re
import xml.etree.ElementTree as ET
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import agents.roles.salesforce_admin as raj
from app.services.phased_build_executor import PhasedBuildExecutor
from app.services.sf_admin_service import OPERATIONS_PRISES_EN_CHARGE
from tests.services.test_b8_aucune_tache_perdue import _executeur

XML = '<?xml version="1.0" encoding="UTF-8"?>\n<Flow xmlns="http://soap.sforce.com/2006/04/metadata">\n</Flow>'


def _prompt(phase, monkeypatch):
    vu = {}

    def llm(prompt, **k):
        vu["p"] = prompt
        return {"success": True, "content": f"```xml\n// FILE: force-app/main/default/flows/F.flow-meta.xml\n{XML}\n```"}
    monkeypatch.setattr(raj, "generate_llm_response", llm)
    monkeypatch.setattr(raj, "LLM_LOGGER_AVAILABLE", False)
    monkeypatch.setattr("app.services.version_salesforce.version_de_l_execution", lambda e: SimpleNamespace(api_version="67.0"))
    r = raj.generate_build_v2(phase=phase, target="T", task_description="Spéc de la tâche", context={}, execution_id="1")
    assert r["success"]
    return vu["p"]


@pytest.mark.parametrize("phase", [4, 5])
def test_le_prompt_dit_ce_que_le_deploiement_sait_ecrire(phase, monkeypatch):
    p = _prompt(phase, monkeypatch)
    assert all(o in p for o in OPERATIONS_PRISES_EN_CHARGE) and "Spéc de la tâche" in p
    assert "67.0" in p and "59.0" not in p
    assert not re.search(r"\{(output_rules|operations|folders|api_version|flow_example)\}", p), "gabarit non rempli"


def test_l_exemple_de_flow_est_lu_par_l_analyseur_et_bien_forme(monkeypatch):
    """Validé par Salesforce le 23/12 (à blanc, sandbox-build) ; ici : lisible et bien formé."""
    p = _prompt(4, monkeypatch)
    fichiers = raj._parse_xml_files(p)
    flow = fichiers["force-app/main/default/flows/Example_Flow.flow-meta.xml"]
    racine = ET.fromstring(flow)
    assert racine.tag.endswith("}Flow") and "<apiVersion>67.0</apiVersion>" in flow


def test_l_exemple_de_flow_ne_sert_qu_a_la_phase_4(monkeypatch):
    assert "Example_Flow" not in _prompt(5, monkeypatch)


def test_marqueur_sans_bloc_de_code():
    a, b = "force-app/main/default/flows/A.flow-meta.xml", "force-app/main/default/flows/B.flow-meta.xml"
    assert raj._parse_build_v2_response(f"// FILE: {a}\n{XML}\n// FILE: {b}\n{XML}\n", 4)["files"] == {a: XML, b: XML}


def test_une_reponse_illisible_donne_sa_cause():
    ex = _executeur()
    r = raj._parse_build_v2_response("Je ne peux pas.", 4)
    assert r["success"] is False and "ni fichier" in r["error"]
    from unittest.mock import patch
    with patch.object(raj, "generate_build_v2", MagicMock(return_value=r)):
        assert asyncio.run(ex._generate_single_batch("raj", [{"task_id": "1", "name": "F"}], 4, "")) is None
    assert "ni fichier" in ex._cause_lot


def test_une_operation_nommee_autrement_reste_designee():
    r = asyncio.run(PhasedBuildExecutor._elena_review(_executeur(), 5, {"operations": [{"type": "create_role", "name": "Gerant"}]}))
    assert r["issues"][0]["file"] == "Gerant"
    assert PhasedBuildExecutor._noms_des_operations({"operations": [{"type": "create_role", "name": "Gerant"}]}) == ["Gerant"]
