"""B13 — banc de rejeu : les vraies réponses de Sonnet au BUILD 205 (25/12/2026), des phases 1 à 5, passent par notre code
jusqu'aux fichiers envoyés à Salesforce. Question de Sam, 19 h 31 : nos tests utilisaient de fausses réponses, bien formées.

Le dernier contrôle, par Salesforce à blanc, se lance à la main : `scripts/rejeu_build_a_blanc.py`.
"""
import copy
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from agents.roles.salesforce_admin import _parse_build_v2_response
from agents.roles.salesforce_developer_apex import _parse_code_files, sanitize_apex_code
from agents.roles.salesforce_developer_lwc import parse_lwc_files_robust
from app.services.champs_metadonnees import partage_des_objets
from app.services.phase_aggregator import PhaseAggregator
from app.services.phase_context_registry import PhaseContextRegistry
from app.services.phased_build_executor import PhasedBuildExecutor
from app.services.sf_admin_service import DeployResult, SFAdminService

REPONSES = Path(__file__).resolve().parents[1] / "fixtures" / "exec205" / "reponses_sonnet"


def _lots(phase):
    sortie = []
    for f in sorted(REPONSES.glob(f"p{phase}_*.txt")):
        t = f.read_text(encoding="utf-8")
        if phase == 2:
            sortie.append({"files": {c: sanitize_apex_code(x) for c, x in _parse_code_files(t).items()}})
        elif phase == 3:
            sortie.append({"files": parse_lwc_files_robust(t)})
        else:
            sortie.append(_parse_build_v2_response(t, phase))
    return sortie


@pytest.fixture(scope="module")
def rejeu(tmp_path_factory):
    """Par phase : (agrégat, refus gratuit, dossier des fichiers écrits)."""
    racine, sortie = tmp_path_factory.mktemp("rejeu"), {}
    ex = PhasedBuildExecutor(project_id=1, execution_id=205, db=MagicMock())
    ex.context_registry = PhaseContextRegistry()
    for phase in range(1, 6):
        ag = PhaseAggregator().aggregate(phase, _lots(phase))
        if phase == 5:
            partage_des_objets(ag, ex.context_registry.data_model_operations)
        ex.context_registry.register_batch_output(phase, ag)
        refus = ex._controles_gratuits(phase, ag)
        dossier = racine / str(phase)
        svc = SFAdminService.__new__(SFAdminService)
        svc.created_components, svc.operations_ignorees, svc.execution_id, svc.persist_dir, svc.target_org, svc.env = [], [], "205", None, "x", None
        with patch.object(SFAdminService, "_deploy_via_sfdx", lambda self, d: (shutil.copytree(d, dossier), DeployResult(success=False))[1]), \
                patch.object(SFAdminService, "_version_api", lambda *a, **k: "68.0"):
            svc.execute_plan({"operations": copy.deepcopy(ag["operations"]) if ag.get("operations") else [], "files": dict(ag["files"])})
        sortie[phase] = (ag, refus, dossier, list(svc.operations_ignorees))
    return sortie


def _texte(dossier, motif):
    return "\n".join(f.read_text(encoding="utf-8") for f in sorted(dossier.rglob(motif)))


def test_toutes_les_reponses_sont_lues(rejeu):
    for phase in range(1, 6):
        assert all(l.get("files") or l.get("operations") for l in _lots(phase)), f"phase {phase}"


@pytest.mark.parametrize("phase", [1, 2, 3, 4])
def test_phases_deployees_passent_nos_controles(rejeu, phase):
    assert rejeu[phase][1] is None and rejeu[phase][3] == []


@pytest.mark.parametrize("phase", [1, 2, 3, 4, 5])
def test_chaque_fichier_xml_est_lisible(rejeu, phase):
    fichiers = list(rejeu[phase][2].rglob("*.xml"))
    assert fichiers
    for f in fichiers:
        ET.fromstring(f.read_bytes())


def test_les_champs_lus_par_le_code_existent_des_la_phase_1(rejeu):
    champs = {f.name.split(".")[0] for f in rejeu[1][2].rglob("*.field-meta.xml")} | {p.name for p in (rejeu[1][2] / "force-app/main/default/objects").iterdir()}
    code = _texte(rejeu[2][2], "*.cls") + _texte(rejeu[2][2], "*.trigger")
    assert set(re.findall(r"\b[A-Z]\w+__c\b", code)) <= champs


def test_requetes_apex_non_abimees(rejeu):
    code = _texte(rejeu[2][2], "*.cls")
    assert "ALL ROWS" in code and not re.search(r"ALL\s+ROWS\s+WITH", code) and "SECURITY_ENFORCED" not in code


def test_les_neuf_flows_sont_actifs(rejeu):
    flows = list(rejeu[4][2].rglob("*.flow-meta.xml"))
    assert len(flows) == 9 and all("<status>Active</status>" in f.read_text(encoding="utf-8") for f in flows)


def test_la_phase_5_ne_defait_pas_la_phase_1(rejeu):
    pret = _texte(rejeu[5][2], "Loan__c.object-meta.xml")
    assert "<type>AutoNumber</type>" in pret and "PRET-{00000}" in pret and "<enableHistory>true</enableHistory>" in pret
    assert pret.count("<actionOverrides>") >= 1


def test_application_et_onglets_visibles(rejeu):
    droits = _texte(rejeu[5][2], "Loan_Officer.permissionset-meta.xml")
    assert "<application>Loan_Management</application>" in droits and "<tab>Loan__c</tab>" in droits
    assert "OwnerId" not in _texte(rejeu[5][2], "*.listView-meta.xml")


def test_le_seul_manque_du_dernier_essai_est_trouve_sans_elena(rejeu):
    """Une permission que plus personne ne crée. Avec elle, Salesforce accepte toute la phase à blanc (25/12/2026)."""
    refus = rejeu[5][1]
    assert refus["validation_type"] == "structural" and len(refus["issues"]) == 1
    assert refus["issues"][0]["file"].endswith("Loan_Record_Page.flexipage-meta.xml") and "Select_Loan_Pieces" in refus["issues"][0]["issue"]


def test_la_page_de_compte_activee_par_raj_n_est_plus_jetee(rejeu):
    """Deux tâches rendaient l'application : la seconde, qui activait la page, était ignorée."""
    app = _texte(rejeu[5][2], "Loan_Management.app-meta.xml")
    assert "<content>Account_Loan_Record_Page</content>" in app and "<pageOrSobjectType>Account</pageOrSobjectType>" in app
    assert "<label>" in app
