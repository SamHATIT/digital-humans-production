"""S3 — la conception technique d'un gros projet part en deux appels (execution 202 coupee a 128 000 jetons)."""
import asyncio

import pytest

from agents.roles.salesforce_solution_architect import get_design_prompt
from app.services import pm_orchestrator_service_v2 as orch
from app.services import troncature

COEUR = {"data_model": {"custom_objects": [{"api_name": "A__c"}]}, "security_model": {"owd": []}, "queues": []}
AUTO = {"automation_design": {"flows": [{"api_name": "F1"}]}}
INTER = {"integration_points": [{"name": "I"}], "ui_components": {"lwc_components": [1]}, "uc_traceability": {"UC-1": ["F1"]},
         "technical_considerations": ["t"], "risks": ["r"]}
VIDES = {"data_model": {}, "automation_design": {}, "integration_points": [], "ui_components": {}, "uc_traceability": {}}


def service(reponses):
    s = object.__new__(orch.PMOrchestratorServiceV2)
    s.appels = []

    async def agent(agent_id, mode, input_data, execution_id, project_id):
        s.appels.append(input_data)
        r = reponses[input_data["design_focus"]]
        if isinstance(r, Exception):
            raise r
        return {"success": True, "output": {"content": r, "metadata": {"tokens_used": 10, "model_used": "m"}}}

    s._run_agent = agent
    return s


def digest(n):
    return {"uc_digest": {"by_requirement": {f"BR-{i}": {"uc_count": 1} for i in range(n)}}, "client_brief": "b"}


def lancer(s, n):
    return asyncio.run(s._concevoir_technique(digest(n), COEUR, 1, 1))


def focus(s):
    return [a["design_focus"] for a in s.appels]


REPONSES = {"technical": {**AUTO, **INTER}, "technical_automation": {**VIDES, **AUTO}, "technical_interfaces": {**VIDES, **INTER}}


@pytest.mark.parametrize("n", [1, 60, 70])
def test_projet_courant_un_seul_appel_identique(n):
    s = service(REPONSES)
    assert lancer(s, n)["output"]["content"] == {**AUTO, **INTER}
    assert focus(s) == ["technical"]
    assert s.appels[0]["data_model_context"] == COEUR and s.appels[0]["client_brief"] == "b"


def test_volume_de_la_202_deux_appels_rien_ne_manque():
    s = service(REPONSES)
    r = lancer(s, 82)
    assert focus(s) == ["technical_automation", "technical_interfaces"]
    assert r["success"] and r["output"]["content"] == {**AUTO, **INTER}
    assert r["output"]["metadata"]["tokens_used"] == 20
    # le second appel connait les automatisations du premier
    assert s.appels[1]["data_model_context"]["automation_design"] == AUTO["automation_design"]
    assert "automation_design" not in s.appels[0]["data_model_context"]


def test_appel_unique_coupe_refait_en_deux():
    s = service({**REPONSES, "technical": troncature.SortieTronqueeError("coupee")})
    assert lancer(s, 60)["output"]["content"] == {**AUTO, **INTER}
    assert focus(s) == ["technical", "technical_automation", "technical_interfaces"]


def test_moitie_coupee_arrete_toujours_l_execution():
    s = service({**REPONSES, "technical_interfaces": troncature.SortieTronqueeError("coupee")})
    with pytest.raises(troncature.SortieTronqueeError):
        lancer(s, 82)


@pytest.mark.parametrize("cle,section", [("technical_automation", "automation_design"), ("technical_interfaces", "uc_traceability")])
def test_moitie_vide_dite_en_echec(cle, section):
    r = lancer(service({**REPONSES, cle: VIDES}), 82)
    assert r["success"] is False and section in r["error"]


def test_alerte_execution_arretee_seulement_si_elle_s_arrete(monkeypatch):
    from app.services import admin_alert_service
    alertes = []
    monkeypatch.setattr(admin_alert_service, "alerter_admin", lambda *a, **k: alertes.append(a))
    s = service(REPONSES)
    for rattrapable, attendu in ((True, 0), (False, 1)):
        s._troncature_rattrapable = rattrapable
        with pytest.raises(troncature.SortieTronqueeError):
            s._arreter_sur_troncature(1, "architect", "design", [{"max_tokens": 128000}])
        assert len(alertes) == attendu


def test_nombre_de_cas_sans_condense():
    assert orch._nombre_cas_usage({"uc_digest": None, "use_cases": [{}] * 5}) == 5
    assert orch._nombre_cas_usage({}) == 0


def test_consignes_de_chaque_moitie():
    p = {f: get_design_prompt([], "s", design_focus=f, data_model_context={**COEUR, **AUTO}) for f in REPONSES}
    assert "THIS CALL" not in p["technical"]
    assert "AUTOMATION ONLY" in p["technical_automation"] and "EXCEPT AUTOMATION" in p["technical_interfaces"]
    assert '"F1"' in p["technical_interfaces"]
