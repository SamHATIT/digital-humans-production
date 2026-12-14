"""Correctifs Arvelle (14/12/2026), point 9 — finition de l'assemblage du SDS (build_sds, sans modèle).

Défauts constatés sur le rendu de la 199 (livrable 1270 et rendu hors ligne /tmp/csa/sds_avant.html) :
- 7.4 : les risques du gap sont des chaînes ; le tableau à 3 colonnes (domaine, gravité, description)
  laissait deux colonnes vides ;
- 10.4 : le plan de communication porte `channel`/`content`, les KPI `metric`/`measurement` ; le
  gabarit lisait d'autres clés → colonnes vides ;
- couverture : « EN COURS » — le SDS est rendu en phase 5 pendant que l'exécution est RUNNING ;
- 12.1 : le nom d'environnement servait d'identifiant de nœud Mermaid
  (« DEV (DEV_Raj, DEV_Diego, DEV_Zara) ») → diagramme invalide. Même construction en 12.3 et 9.8.
"""
from __future__ import annotations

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

ID_MERMAID = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def _env():
    from jinja2 import ChainableUndefined, Environment, FileSystemLoader
    from lib.sds_i18n import installer_i18n
    env = Environment(loader=FileSystemLoader(str(build_sds.TEMPLATES_DIR)), undefined=ChainableUndefined,
                      autoescape=False)
    for nom in ("humanize", "dot_join", "etext", "ftrim", "mermaid_safe", "mermaid_id", "mermaid_label"):
        env.filters[nom] = getattr(build_sds, nom)
    installer_i18n(env, "fr")
    return env


def _rendre(partial, **contexte):
    return _env().get_template(f"partials/{partial}").render(**contexte)


def _blocs_mermaid(html):
    return re.findall(r'<pre class="mermaid">(.*?)</pre>', html, flags=re.S)


def _ids_de_noeuds(bloc):
    ids = []
    for ligne in bloc.splitlines()[1:]:
        ligne = ligne.strip()
        if not ligne:
            continue
        if "-->" in ligne:
            ids += [x.strip() for x in ligne.split("-->")]
        else:
            ids.append(ligne.split("[", 1)[0].strip())
    return ids


# ── 12.1 / 12.3 / 9.8 : identifiants de nœuds ────────────────────────────────

DEVOPS_199 = {
    "environment_strategy": {"environments": [
        {"name": "DEV (DEV_Raj, DEV_Diego, DEV_Zara)", "type": "Developer Sandbox"},
        {"name": "INT", "type": "Developer Pro"},
        {"name": "UAT/Recette", "type": "Partial Copy \"Arvelle\""},
        {"name": "PROD", "type": "Production"}]},
    "deployment_sequence": [{"phase": "1", "name": "Modèle de données"},
                            {"phase": "2 bis", "name": "Apex (avant les flows)"}],
    # sections parcourues par `.items()` dans le gabarit (présentes dans tout livrable de Jordan)
    "testing_strategy": {}, "ci_cd_pipeline": {"branching_strategy": {}}, "rollback_plan": {"data_recovery": {}},
}


def test_12_1_et_12_3_identifiants_mermaid_valides():
    html = _rendre("cicd_deployment.html.j2", devops=DEVOPS_199)
    blocs = _blocs_mermaid(html)
    assert len(blocs) == 2
    for bloc in blocs:
        ids = _ids_de_noeuds(bloc)
        assert ids and all(ID_MERMAID.match(i) for i in ids), ids
    assert 'DEV_DEV_Raj_DEV_Diego_DEV_Zara["DEV (DEV_Raj, DEV_Diego, DEV_Zara) — Developer Sandbox"]' in blocs[0]
    assert "DEV_DEV_Raj_DEV_Diego_DEV_Zara --> INT" in blocs[0]
    assert "#quot;Arvelle#quot;" in blocs[0]  # guillemet d'un libellé neutralisé
    assert "P2_bis --> " not in blocs[1] and "P1 --> P2_bis" in blocs[1]


def test_9_8_identifiants_mermaid_valides():
    data_mig = {"migration_strategy": {"phases": [{"phase": "Phase 0", "name": "Extraction - Sage"},
                                                  {"phase": "1", "name": "Chargement"}]}}
    blocs = _blocs_mermaid(_rendre("data_migration.html.j2", data_mig=data_mig))
    assert len(blocs) == 1
    ids = _ids_de_noeuds(blocs[0])
    assert ids == ["PPhase_0", "P1", "PPhase_0", "P1"], ids


def test_mermaid_id_controle_negatif_et_bords():
    # un identifiant déjà sûr est conservé tel quel
    assert build_sds.mermaid_id("PROD") == "PROD"
    assert build_sds.mermaid_id("P12") == "P12"
    assert build_sds.mermaid_id("Récette élargie") == "Recette_elargie"
    assert build_sds.mermaid_id("2-UAT") == "n_2_UAT"
    assert build_sds.mermaid_id("") == "n" and build_sds.mermaid_id(None) == "n"


# ── 7.4 et 10.4 : colonnes vides ─────────────────────────────────────────────

def _cellules(html, ancre):
    i = html.index(f"id='{ancre}'")
    table = html[html.index("<table", i):html.index("</table>", i)]
    return [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", table, flags=re.S)]


def test_7_4_risques_en_chaines_une_seule_colonne():
    gap = {"risk_areas": ["Volumétrie Sage sous-estimée", "Adoption des agences"]}
    html = _rendre("gap_analysis.html.j2", gap=gap)
    cellules = _cellules(html, "sub-7-4")
    assert cellules == ["Volumétrie Sage sous-estimée", "Adoption des agences"], cellules


def test_7_4_risques_structures_trois_colonnes_remplies():
    gap = {"risk_areas": [{"area": "Données", "severity": "HIGH", "description": "Doublons clients"}]}
    cellules = _cellules(_rendre("gap_analysis.html.j2", gap=gap), "sub-7-4")
    assert [c for c in cellules if c] == ["Données", "HIGH", "Doublons clients"], cellules


def test_10_4_plan_de_communication_et_kpi_remplis():
    # Forme du livrable 1267 (199) : `timing`/`channel`/`content`, KPI `metric`/`target`/`measurement`.
    training = {"adoption_plan": {
        "communication_plan": [{"timing": "J-30", "channel": "E-mail", "content": "Annonce du projet"}],
        "kpis": [{"metric": "Taux d'adoption", "target": "90 %", "measurement": "Connexions"}]}}
    html = _rendre("training.html.j2", training=training)
    cellules = [c for c in re.findall(r"<td[^>]*>(.*?)</td>", html.split("id='sub-10-4'", 1)[1].split("<h2", 1)[0], flags=re.S)]
    texte = [re.sub(r"<[^>]+>", "", c).strip() for c in cellules]
    for attendu in ("J-30", "E-mail", "Annonce du projet", "Taux d'adoption", "90 %", "Connexions"):
        assert attendu in texte, (attendu, texte)
    assert "" not in texte, texte


# ── Couverture : statut du document ──────────────────────────────────────────

def test_statut_du_document_rendu_en_phase_5():
    assert collect_sds.statut_couverture("RUNNING") == ("RUNNING", "ochre")  # sans surcharge : inchangé
    assert collect_sds.statut_couverture("RUNNING", "WAITING_SDS_VALIDATION") == ("IN REVIEW", "ochre")
    with pytest.raises(ValueError):
        collect_sds.statut_couverture("RUNNING", "PRESQUE_FINI")


def test_write_sds_rend_le_document_en_relecture(monkeypatch):
    from agents.roles.salesforce_research_analyst import ResearchAnalystAgent
    vus = {}

    def _faux_build_sds(execution_id, statut_document=None):
        vus.update(execution_id=execution_id, statut_document=statut_document)
        return "<html>SDS</html>"

    monkeypatch.setattr(build_sds, "build_sds", _faux_build_sds)
    monkeypatch.setattr(ResearchAnalystAgent, "_log_interaction", lambda self, **k: None)
    agent = ResearchAnalystAgent.__new__(ResearchAnalystAgent)
    agent._execute_write_sds({}, 199, 139)
    assert vus == {"execution_id": 199, "statut_document": "WAITING_SDS_VALIDATION"}
