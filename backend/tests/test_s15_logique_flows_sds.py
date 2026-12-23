"""S15 / S2 — le SDS montre la logique des flows et dit ce que le score de couverture ne mesure pas.

Juge de la 204 (livrable 1339) : « les 15 flows sont reduits a un nom », alors que la conception
portait leurs etapes ; et « 100 %, 0 manque » a cote de 32 comportements non realises.
"""
import copy
import html
import json
import re
import sys
from pathlib import Path

import pytest
from jinja2 import ChainableUndefined, Environment, FileSystemLoader

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "tools"))
import build_sds  # noqa: E402
from lib.sds_i18n import installer_i18n  # noqa: E402

from app.services import controle_coherence  # noqa: E402

FX = json.loads((Path(__file__).parent / "fixtures" / "coherence_204.json").read_text())


def rendre(partiel, langue="fr", **ctx):
    env = Environment(loader=FileSystemLoader(str(RACINE / "docs/sds/templates")), undefined=ChainableUndefined)
    for f in ("humanize", "dot_join", "etext", "ftrim", "mermaid_safe", "mermaid_id", "mermaid_label"):
        env.filters[f] = getattr(build_sds, f)
    installer_i18n(env, langue)
    brut = env.get_template(f"partials/{partiel}.html.j2").render(**ctx)
    return brut, re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", brut)))


def conception(flows):
    return {"data_model": {"custom_objects": [], "relationships": []},
            "security_model": {"permission_sets": [], "sharing_rules": [], "owd": []}, "queues": [],
            "reporting": {"reports": [], "dashboards": []},
            "automation_design": {"flows": flows, "apex_triggers": [], "scheduled_jobs": [], "platform_events": []},
            "integration_points": [], "ui_components": {k: [] for k in ("lightning_apps", "lightning_pages", "lwc_components", "quick_actions")},
            "uc_traceability": {}, "technical_considerations": [], "risks": []}


def test_chaque_etape_du_flow_est_dans_le_sds():
    flows = FX["conception"]["automation_design"]["flows"]
    brut, texte = rendre("solution_design", **conception(flows))
    for f in flows:
        for e in f["elements"]:
            assert e["name"] in texte
            for cle in ("filter", "message", "purpose"):
                if e.get(cle):
                    assert re.sub(r"\s+", " ", e[cle]) in texte, (e["name"], cle)
            for c in e.get("conditions", []):
                assert c["criteria"] in texte
        assert f["error_handling"] in texte
    assert "varQuantiteTotale &gt; Lire_Allocation" in brut, "un « > » de formule doit être échappé"
    assert "field_assignments" not in texte and "valeurs affectées" in texte


def test_flow_sans_etape_le_dit():
    _, texte = rendre("solution_design", **conception([{"api_name": "F", "type": "Screen Flow", "trigger": {}}]))
    assert "La conception ne détaille pas les étapes de ce flow." in texte


@pytest.mark.parametrize("etapes", [["Lire le compte", "Mettre à jour"], [{"type": "Loop"}], [{"name": "X", "next": {"a": 1}}]])
def test_formes_d_etapes_plus_anciennes(etapes):
    _, texte = rendre("solution_design", **conception([{"api_name": "F", "trigger": {}, "elements": etapes}]))
    assert "Ce qu'elle fait" in texte and "{'" not in texte


COUV = {"score": 100, "verdict": "APPROVED", "by_category": {}, "critical_gaps": [], "scoring_method": "m"}


def test_score_nuance_et_comportements_non_realises_cites():
    _, texte = rendre("coverage_report", coverage=COUV, qa={"behaviours_not_in_design": [{}] * 32}, incoherences=[])
    assert "32 comportements demandés ne sont pas réalisés" in texte and "Ce score mesure la présence" in texte
    _, sain = rendre("coverage_report", coverage=COUV, qa={"behaviours_not_in_design": []}, incoherences=[])
    assert "ne sont pas réalisés" not in sain and "Aucune, d'après les contrôles automatiques" in sain


@pytest.mark.parametrize("langue,attendu", [("fr", ("formules différentes", "majeure")), ("en", ("different formulas", "major"))])
def test_incoherences_dans_la_langue_du_projet(langue, attendu):
    inc = controle_coherence.controler(FX["conception"], FX["migration"], FX["wbs"], langue)
    _, texte = rendre("coverage_report", langue, coverage=COUV, qa={}, incoherences=inc)
    assert all(a in texte for a in attendu) and "Order.Transition_Statut" in texte
    if langue == "en":
        assert not re.search(r"conception|règle|tâche|reprise", " ".join(x["description"] + x["correction"] for x in inc))


# ── Branchements ────────────────────────────────────────────────────────────

def test_rapport_d_emma_porte_les_incoherences(monkeypatch):
    from agents.roles import salesforce_research_analyst as sra
    a = sra.ResearchAnalystAgent()
    monkeypatch.setattr(sra, "generate_coverage_report_programmatic",
                        lambda *x, **k: {"overall_score": 100, "verdict": "APPROVED", "critical_gaps": [], "total_gaps": 0, "by_category": {}})
    r = a._execute_validate({"solution_design": copy.deepcopy(FX["conception"]), "use_cases": [{"id": "UC-1"}]}, 0, 0)
    assert r["success"] and [x["code"] for x in r["content"]["incoherences"]] == ["decimales", "regle_en_double"]
    assert r["content"]["overall_coverage_score"] == 100, "le score ne change pas"


@pytest.mark.parametrize("c,vu", [(FX["conception"], True), ({"data_model": {}}, False)])
def test_wbs_recoit_les_incoherences_avec_les_contraintes(monkeypatch, c, vu):
    from agents.roles import salesforce_solution_architect as ssa
    a = ssa.SolutionArchitectAgent()
    recu = []

    class Fin(Exception):
        pass

    def prompt(self, lot, constraints, conception, bloc):
        recu.append(constraints)
        raise Fin()

    monkeypatch.setattr(ssa.SolutionArchitectAgent, "_prompt_lot_wbs", prompt)
    monkeypatch.setattr(ssa.wbs_decoupe, "decouper", lambda *x: [{}])
    monkeypatch.setattr(ssa.wbs_decoupe, "bloc_lot", lambda *x: "")
    monkeypatch.setattr(ssa.wbs_par_destinataire, "separer_transverse", lambda l: (l, None))
    with pytest.raises(Fin):
        a._executer_wbs_par_lots({"architecture": c, "gaps": [], "constraints": "RGPD"}, 0, 0)
    assert recu[0].startswith("RGPD") and ("Order.Taux_TVA__c" in recu[0]) is vu
    assert vu or recu[0] == "RGPD"
