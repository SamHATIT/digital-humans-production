"""Mission « plus aucune version d'API Salesforce en dur » (18/12/2026).

Décisions de Sam :
- 16/12, 15 h 08 : « la plateforme prend l'environnement du client s'il connecte une sandbox, sinon
  elle prend la dernière version ; c'est du SaaS ». Pas d'alerte.
- 18/12, 10 h 05 : les versions d'API encore en dur (BUILD, déploiement, état des lieux) sont à
  corriger ; la lecture synchrone `sf org display` est acceptable, une fois, au plus tôt.

Une seule source : `app.services.version_salesforce`. Org connectée simulée en 66.0 par un faux
lecteur (aucun appel Salesforce) → 66.0 partout ; sans org → 68.0 (Winter '27, référentiel du
coffre).
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import version_salesforce as vs

BACKEND = Path(__file__).resolve().parents[1]
RACINE = BACKEND.parent

ORG = "66.0"
COFFRE = "68.0"
#: Toute version d'API plausible autre que celle attendue (sert à vérifier qu'il n'en reste pas).
LITTERAL = re.compile(r"\b[2-7][0-9]\.0\b")


class _Projet:
    def __init__(self, connecte=True, pid=140):
        self.id = pid
        self.sf_connected = connecte
        self.sf_instance_url = "https://exemple.my.salesforce.com" if connecte else None
        self.sf_username = "admin@exemple.test" if connecte else None
        self.sf_org_id = None
        self.project_type = "existing"


class _Compteur:
    """Faux `sf org display` : compte les lectures, rend une org en 66.0. Aucun appel réel."""

    def __init__(self, version=ORG):
        self.version = version
        self.appels = 0

    def resultat(self):
        self.appels += 1
        return subprocess.CompletedProcess(
            ["sf", "org", "display"], 0,
            stdout=json.dumps({"result": {"apiVersion": self.version, "edition": "Developer Edition",
                                          "accessToken": "SECRET"}}),
            stderr="")


@pytest.fixture(autouse=True)
def _propre(monkeypatch):
    vs.oublier()
    yield
    vs.oublier()


@pytest.fixture
def org(monkeypatch):
    """Exécution 200 → projet 140 connecté ; `sf org display` simulé (66.0) et compté."""
    compteur = _Compteur()
    projet = _Projet(True)
    monkeypatch.setattr(vs, "_projet_de_l_execution", lambda eid: projet if eid else None)
    monkeypatch.setattr(vs, "_projet_par_id", lambda pid: projet if pid else None, raising=False)

    def faux_run(cmd, *a, **k):
        assert cmd[:3] == ["sf", "org", "display"], f"appel sf inattendu : {cmd}"
        return compteur.resultat()
    monkeypatch.setattr(vs.subprocess, "run", faux_run)
    compteur.projet = projet
    return compteur


@pytest.fixture
def sans_org(monkeypatch):
    projet = _Projet(False)
    monkeypatch.setattr(vs, "_projet_de_l_execution", lambda eid: projet if eid else None)
    monkeypatch.setattr(vs, "_projet_par_id", lambda pid: projet if pid else None, raising=False)
    monkeypatch.setattr(vs.subprocess, "run", lambda *a, **k: pytest.fail("aucune org : pas de sf"))
    return projet


def _seule_version(texte: str, attendue: str):
    """`attendue` est présente, et aucune autre version d'API ne l'est."""
    assert attendue in texte, texte[:400]
    autres = sorted(set(LITTERAL.findall(texte)) - {attendue, "1.0"})
    assert not autres, f"autres versions présentes : {autres}"


# ── 1. La source unique ─────────────────────────────────────────────────────────────────────────

def test_version_du_coffre_explicite():
    ref = vs.version_du_coffre()
    assert (ref.release, ref.api_version, ref.source) == ("Winter '27", COFFRE, "coffre")


def test_version_du_projet(org):
    assert vs.version_du_projet(140).api_version == ORG
    assert org.appels == 1


def test_execution_id_nul_ou_texte(org):
    assert vs.version_de_l_execution("200").api_version == ORG
    assert vs.version_de_l_execution("0").api_version == COFFRE
    assert vs.version_de_l_execution(0).api_version == COFFRE


def test_memoriser_la_version_lue_par_l_etat_des_lieux(org):
    ref = vs.memoriser_version_org(org.projet, "66")
    assert (ref.api_version, ref.release, ref.source) == ("66.0", "Spring '26", "org")
    assert vs.version_de_reference(org.projet).api_version == ORG
    assert org.appels == 0, "la version mémorisée sert sans relire l'org"


def test_sf_api_version_supprime():
    from app.config import settings
    from app.salesforce_config import SalesforceConfig
    assert not hasattr(settings, "SF_API_VERSION")
    assert not hasattr(SalesforceConfig(), "api_version")
    assert "SF_API_VERSION" not in (BACKEND / ".env.example").read_text(encoding="utf-8")


# ── 2. Fichiers générés (BUILD, déploiement) ────────────────────────────────────────────────────

def _sfdx(execution_id=None, project_id=None):
    from app.services.sfdx_service import SFDXService
    return SFDXService(target_org="admin@exemple.test", execution_id=execution_id, project_id=project_id)


@pytest.mark.parametrize("cas,attendue", [("org", ORG), ("sans_org", COFFRE)])
def test_paquet_sfdx_sfdx_project_et_package_xml(cas, attendue, request):
    request.getfixturevalue(cas)
    sfdx = _sfdx(execution_id=200)
    r = asyncio.run(sfdx.generate_sfdx_package(files={
        "classes/A.cls": "public class A {}", "triggers/T.trigger": "trigger T on Account (before insert) {}",
        "lwc/c/c.js": "", "objects/O__c/O__c.object-meta.xml": "<CustomObject/>"}))
    assert r["success"], r
    projet = json.loads(Path(r["project_file"]).read_text())
    assert projet["sourceApiVersion"] == attendue
    _seule_version(Path(r["manifest_path"]).read_text(), attendue)
    assert r["api_version"] == attendue


def test_paquet_sfdx_sans_execution_ni_projet_prend_le_coffre_explicitement(org):
    r = asyncio.run(_sfdx().generate_sfdx_package(files={"classes/A.cls": "x"}))
    assert json.loads(Path(r["project_file"]).read_text())["sourceApiVersion"] == COFFRE
    assert org.appels == 0


def test_paquet_sfdx_par_projet(org):
    r = asyncio.run(_sfdx(project_id=140).generate_sfdx_package(files={"classes/A.cls": "x"}))
    assert json.loads(Path(r["project_file"]).read_text())["sourceApiVersion"] == ORG


def _capturer_deploiement(monkeypatch, sfdx):
    vus = {}
    monkeypatch.setattr(sfdx, "_refuser_ecriture", lambda op: None)

    async def faux_deploy(source_path, test_level, cwd):
        for f in Path(cwd).rglob("*"):
            if f.is_file():
                vus[f.relative_to(cwd).as_posix()] = f.read_text()
        return {"success": True}
    monkeypatch.setattr(sfdx, "deploy_source", faux_deploy)
    return vus


@pytest.mark.parametrize("cas,attendue", [("org", ORG), ("sans_org", COFFRE)])
@pytest.mark.parametrize("type_", ["ApexClass", "ApexTrigger"])
def test_deploiement_unitaire_meta_xml(cas, attendue, type_, request, monkeypatch):
    request.getfixturevalue(cas)
    sfdx = _sfdx(execution_id=200)
    vus = _capturer_deploiement(monkeypatch, sfdx)
    asyncio.run(sfdx.deploy_metadata(type_, "Truc", "// code"))
    assert json.loads(vus["sfdx-project.json"])["sourceApiVersion"] == attendue
    meta = [v for k, v in vus.items() if k.endswith("-meta.xml")]
    assert len(meta) == 1
    _seule_version(meta[0], attendue)


@pytest.mark.parametrize("cas,attendue", [("org", ORG), ("sans_org", COFFRE)])
def test_deploiement_lwc_sfdx_project(cas, attendue, request, monkeypatch):
    request.getfixturevalue(cas)
    sfdx = _sfdx(execution_id=200)
    vus = _capturer_deploiement(monkeypatch, sfdx)
    asyncio.run(sfdx.deploy_lwc_bundle("compo", {"compo.js": "", "compo.html": "<template></template>"}))
    assert json.loads(vus["sfdx-project.json"])["sourceApiVersion"] == attendue


def test_recuperation_metadonnees_sfdx_project(org, monkeypatch):
    sfdx = _sfdx(execution_id=200)
    vu = {}

    async def faux_run(cmd, *a, **k):
        tmp = k["cwd"]  # B2 : la commande part du projet, seule façon d'être acceptée par `sf`
        vu["projet"] = json.loads(Path(tmp, "sfdx-project.json").read_text())
        return False, {"error": "simulé"}
    monkeypatch.setattr(sfdx, "_run_command", faux_run)
    asyncio.run(sfdx.retrieve_metadata("CustomObject", "O__c"))
    assert vu["projet"]["sourceApiVersion"] == ORG


def test_notes_de_version(org):
    notes = _sfdx(execution_id=200).generate_release_notes("D1", {"classes": ["A.cls"]})["release_notes"]
    assert f"API Version: {ORG}" in notes
    _seule_version(notes, ORG)


@pytest.mark.parametrize("cas,attendue", [("org", ORG), ("sans_org", COFFRE)])
def test_flow_de_raj(cas, attendue, request, tmp_path):
    request.getfixturevalue(cas)
    from app.services.sf_admin_service import SFAdminService
    svc = SFAdminService(target_org="admin@exemple.test", execution_id=200, persist_dir=str(tmp_path))
    svc._generate_flow({"api_name": "Mon_Flow", "label": "Mon flow"}, str(tmp_path))
    _seule_version((tmp_path / "force-app/main/default/flows/Mon_Flow.flow-meta.xml").read_text(), attendue)


@pytest.mark.parametrize("cas,attendue", [("org", ORG), ("sans_org", COFFRE)])
def test_package_xml_final_de_jordan(cas, attendue, request, monkeypatch):
    request.getfixturevalue(cas)
    from app.services.jordan_deploy_service import JordanDeployService
    j = JordanDeployService(140, db=None, execution_id=200)

    async def rien(*a, **k):
        return {"success": True}
    monkeypatch.setattr(j, "commit_files", rien)
    monkeypatch.setattr(j, "tag_phase", rien)
    r = asyncio.run(j.generate_final_package_xml([1, 2]))
    _seule_version(r["package_xml"], attendue)


def test_jordan_transmet_l_execution_au_service_admin(org, monkeypatch):
    """Avant : `getattr(self, "execution_id", None)` valait toujours None → coffre, même avec une
    org connectée. Le BUILD d'un projet connecté doit déployer dans la version de son org."""
    import app.services.sf_admin_service as admin
    from app.services.jordan_deploy_service import JordanDeployService
    vu = {}

    async def faux_create(project_id, db, execution_id=None):
        vu["execution_id"] = execution_id
        return None
    monkeypatch.setattr(admin, "create_sf_admin_service", faux_create)
    lignes = iter([SimpleNamespace(git_repo_url=None, git_branch=None, sf_username=None),  # projet
                   None])                                                                   # jeton git
    j = JordanDeployService(140, db=SimpleNamespace(
        execute=lambda *a, **k: SimpleNamespace(fetchone=lambda: next(lignes))), execution_id=200)
    async def sans_oauth(*a):
        return None
    monkeypatch.setattr(j, "_preparer_oauth", sans_oauth)  # testé dans test_b2_build_org_oauth
    asyncio.run(j.initialize())
    assert vu["execution_id"] == 200


def test_executeur_phase_transmet_l_execution_a_jordan():
    src = (BACKEND / "app/services/phased_build_executor.py").read_text(encoding="utf-8")
    assert "JordanDeployService(self.project_id, self.db, execution_id=self.execution_id)" in src


@pytest.mark.parametrize("cas,attendue", [("org", ORG), ("sans_org", COFFRE)])
def test_meta_xml_de_l_executeur_d_agents(cas, attendue, request):
    request.getfixturevalue(cas)
    from app.services.agent_executor import AgentExecutor
    ex = AgentExecutor()
    ex.execution = SimpleNamespace(id=200)
    _seule_version(ex._class_meta(), attendue)
    _seule_version(ex._trigger_meta(), attendue)


def test_route_paquet_version_de_l_execution(org, monkeypatch):
    from app.api.routes import deployment
    import app.services.sfdx_service as sfdx_mod
    assert deployment.PackageGenerateRequest(files={}).api_version is None
    vu = {}

    class _Faux:
        async def generate_sfdx_package(self, files, package_name, api_version):
            vu["api_version"] = api_version
            return {"success": True, "package_path": "p", "package_name": package_name, "components": {},
                    "manifest_path": "m", "project_file": "f"}
    monkeypatch.setattr(sfdx_mod, "get_sfdx_service", lambda *a, **k: _Faux())
    monkeypatch.setattr(deployment, "verify_execution_access", lambda *a, **k: None)
    req = deployment.PackageGenerateRequest(files={"classes/A.cls": "x"}, execution_id=200)
    asyncio.run(deployment.generate_package(req, db=None, current_user=SimpleNamespace(id=1)))
    assert vu["api_version"] == ORG
    asyncio.run(deployment.generate_package(deployment.PackageGenerateRequest(files={}), db=None,
                                            current_user=SimpleNamespace(id=1)))
    assert vu["api_version"] == COFFRE


# ── 3. Prompts des agents du BUILD ──────────────────────────────────────────────────────────────

class _Stop(Exception):
    pass


def _rendu(monkeypatch, module, appel):
    """Rend le vrai gabarit YAML avec les variables passées par le rôle, puis arrête l'appel."""
    vrai = module.PROMPT_SERVICE.render
    vu = {}

    def capture(agent, mode, variables):
        vu["prompt"] = vrai(agent, mode, variables)
        raise _Stop
    monkeypatch.setattr(module.PROMPT_SERVICE, "render", capture)
    with pytest.raises(_Stop):
        appel()
    return vu["prompt"]


TACHE = {"task_id": "T-1", "name": "Tâche", "description": "d"}


@pytest.mark.parametrize("cas,attendue", [("org", ORG), ("sans_org", COFFRE)])
@pytest.mark.parametrize("role", ["salesforce_developer_apex", "salesforce_developer_lwc", "salesforce_admin"])
def test_prompt_build(role, cas, attendue, request, monkeypatch):
    request.getfixturevalue(cas)
    import importlib
    m = importlib.import_module(f"agents.roles.{role}")
    prompt = _rendu(monkeypatch, m, lambda: m.generate_build(TACHE, "archi", "200"))
    _seule_version(prompt, attendue)
    assert "$api_version" not in prompt


@pytest.mark.parametrize("cas,attendue", [("org", ORG), ("sans_org", COFFRE)])
def test_prompt_deploiement_de_jordan(cas, attendue, request, monkeypatch):
    request.getfixturevalue(cas)
    from agents.roles import salesforce_devops as m
    agent = m.DevOpsAgent()
    prompt = _rendu(monkeypatch, m, lambda: agent._execute_deploy(json.dumps({"task": TACHE}), 200, 140))
    _seule_version(prompt, attendue)
    assert "<version>" in prompt


def test_raj_forbidden_properties_sans_version():
    import yaml
    brut = yaml.safe_load((BACKEND / "prompts/agents/raj_admin.yaml").read_text(encoding="utf-8"))
    build = brut["modes"]["build"]["prompt"]
    assert "### RULE 2: FORBIDDEN PROPERTIES\n" in build
    # Aucune interdiction ajoutée ni retirée : la liste est celle d'avant.
    bloc = build.split("### RULE 2: FORBIDDEN PROPERTIES")[1].split("### RULE 3")[0]
    assert re.findall(r"- (enable\w+)", bloc) == [
        "enableChangeDataCapture", "enableEnhancedLookup", "enableHistory", "enableBulkApi",
        "enableReports", "enableSearch", "enableFeeds", "enableStreamingApi"]
    assert "Summer 26" not in build


def test_constantes_de_prompt_mortes_retirees():
    """Les constantes Python dupliquaient les gabarits YAML (seuls lus par PromptService) avec des
    versions figées ; aucun lecteur (grep sur le dépôt)."""
    for role, nom in [("salesforce_developer_apex", "BUILD_PROMPT"), ("salesforce_developer_lwc", "BUILD_PROMPT"),
                      ("salesforce_devops", "DEPLOY_PROMPT"), ("salesforce_admin", "BUILD_PROMPT")]:
        src = (BACKEND / f"agents/roles/{role}.py").read_text(encoding="utf-8")
        assert f"\n{nom} = " not in src, (role, nom)


# ── 4. État des lieux (as-is) ───────────────────────────────────────────────────────────────────

def _faux_orchestrateur(compteur, vus):
    async def run_sfdx(args, timeout=30):
        vus.append(list(args))
        if args[:3] == ["sf", "org", "display"]:
            return compteur.resultat()
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="simulé")
    return SimpleNamespace(_run_sfdx_async=run_sfdx, db=None,
                           _save_deliverable=lambda **k: None,
                           _create_metadata_summary=lambda md: {"api_version": md.get("api_version")})


def test_etat_des_lieux_utilise_la_version_de_l_org_et_la_memorise(org):
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    vus = []
    moi = _faux_orchestrateur(org, vus)
    r = asyncio.run(PMOrchestratorServiceV2._get_salesforce_metadata(moi, 200, project=org.projet))
    assert r["success"], r
    types = next(c for c in vus if c[:4] == ["sf", "org", "list", "metadata-types"])
    assert types[types.index("--api-version") + 1] == ORG
    assert r["summary"]["api_version"] == ORG
    assert org.appels == 1


def test_resume_d_etat_des_lieux_sans_version_globale():
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    s = PMOrchestratorServiceV2._create_metadata_summary(SimpleNamespace(), {"org_info": {}, "api_version": ORG})
    assert s["api_version"] == ORG


@pytest.mark.parametrize("cas,attendue,release", [("org", ORG, "Spring '26"), ("sans_org", COFFRE, "Winter '27")])
def test_etat_des_lieux_vierge_porte_la_version_de_reference(cas, attendue, release, request):
    request.getfixturevalue(cas)
    from app.services.pm_orchestrator_service_v2 import charger_asis_standard
    asis = charger_asis_standard(200)
    assert asis["organization"]["api_version"] == attendue
    assert asis["organization"]["release"] == release
    assert asis["_metadata"]["salesforce_release"] == f"{release} (API {attendue})"
    brut = (BACKEND / "data/standard_salesforce_asis.json").read_text(encoding="utf-8")
    assert not LITTERAL.search(brut) and "Summer '26" not in brut


def test_fetcher_tooling_prend_la_version_de_l_org(monkeypatch):
    from app.services.salesforce import metadata_fetcher as mf
    monkeypatch.setattr(mf.subprocess, "run", lambda *a, **k: _Compteur().resultat())
    f = mf.MetadataFetcher("alias")
    assert f.authenticate()
    assert f.base_url.endswith(f"/services/data/v{ORG}")

    def muet(*a, **k):
        return subprocess.CompletedProcess(a, 0, stdout=json.dumps({"result": {"accessToken": "x"}}), stderr="")
    monkeypatch.setattr(mf.subprocess, "run", muet)
    assert not mf.MetadataFetcher("alias").authenticate(), "pas de version devinée"


# ── 5. Seuils d'ancienneté ──────────────────────────────────────────────────────────────────────

def _preprocesseur(tmp_path, versions, courante):
    from app.services.salesforce.metadata_preprocessor import MetadataPreprocessor
    p = MetadataPreprocessor(str(tmp_path), api_version_courante=courante)
    p.raw_data = {"apex_classes": [{"Name": f"C{v}", "ApiVersion": v, "Body": ""} for v in versions]}
    p.analyze_apex_classes()
    return {f.component: (f.severity.value, f.recommendation)
            for f in p.red_flags if f.type.value == "LOW_API_VERSION" or f.type.name == "LOW_API_VERSION"}


def test_seuils_relatifs_a_la_version_courante(tmp_path):
    flags = _preprocesseur(tmp_path, [40.0, 41.0, 58.0, 59.0, 68.0], "68.0")
    # ≤ 40.0 : dépréciées par Salesforce à partir de Summer '27 (fait historique, fixe).
    assert flags["C40.0"][0].lower() == "high"
    # Hors de la fenêtre de support garanti (3 ans = 9 releases) : avertissement.
    assert flags["C41.0"][0].lower() == "medium" and flags["C58.0"][0].lower() == "medium"
    assert "C59.0" not in flags and "C68.0" not in flags
    assert "68.0" in flags["C58.0"][1]
    # La fenêtre suit la version courante.
    flags = _preprocesseur(tmp_path, [56.0, 57.0], "66.0")
    assert flags["C56.0"][0].lower() == "medium" and "C57.0" not in flags


def test_tableau_qualite_meta001_suit_la_reference():
    from app.api.routes.quality_dashboard import _analyze_metadata
    issues, _, _ = _analyze_metadata("<apiVersion>58.0</apiVersion>", {}, api_reference="68.0")
    assert any(i["rule"] == "META001" for i in issues)
    issues, _, _ = _analyze_metadata("<apiVersion>59.0</apiVersion>", {}, api_reference="68.0")
    assert not any(i["rule"] == "META001" for i in issues)


# ── 6. Test de connexion OAuth : plus de version dans la sonde ──────────────────────────────────

def test_sonde_oauth_sans_version_figee():
    from app.api.routes.projects import _sonder_api_salesforce
    vus = []

    class _Client:
        async def get(self, url, headers=None, timeout=None):
            vus.append(url)
            if url.endswith("/services/data/"):
                return SimpleNamespace(status_code=200, json=lambda: [
                    {"version": "65.0", "url": "/services/data/v65.0"},
                    {"version": "66.0", "url": "/services/data/v66.0"}])
            return SimpleNamespace(status_code=200)
    ok, statut = asyncio.run(_sonder_api_salesforce(_Client(), "https://x.my.salesforce.com", "jeton"))
    assert ok and statut == 200
    assert vus == ["https://x.my.salesforce.com/services/data/", "https://x.my.salesforce.com/services/data/v66.0/"]


# ── 7. Un seul `sf org display` par projet et par heure, de l'as-is au BUILD ────────────────────

def test_chaine_as_is_puis_build_une_seule_lecture_de_l_org(org, monkeypatch, tmp_path):
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    from app.services.sf_admin_service import SFAdminService
    from app.services import platform_state
    vus = []
    moi = _faux_orchestrateur(org, vus)
    asyncio.run(PMOrchestratorServiceV2._get_salesforce_metadata(moi, 200, project=org.projet))
    assert org.appels == 1
    # BUILD et déploiement de la même exécution : la version mémorisée, sans relire l'org.
    assert SFAdminService._version_api(200) == ORG
    r = asyncio.run(_sfdx(execution_id=200).generate_sfdx_package(files={"classes/A.cls": "x"}))
    assert json.loads(Path(r["project_file"]).read_text())["sourceApiVersion"] == ORG
    platform_state._load_state.cache_clear()
    assert "API 66.0" in platform_state.apply_platform_state("SYS", "apex_developer", execution_id=200)
    from agents.roles import salesforce_developer_apex as m
    _seule_version(_rendu(monkeypatch, m, lambda: m.generate_build(TACHE, "a", "200")), ORG)
    assert org.appels == 1, "une seule lecture de l'org sur la chaîne as-is → BUILD"


# ── 8. Garde-fou : aucun littéral de version d'API ne réapparaît ────────────────────────────────

CONTEXTE = re.compile(
    r"(apiVersion|sourceApiVersion|<version>|api_version|ApiVersion|API_VERSION|API version|/services/data/v)"
    r"[^\n]{0,24}?\b[4-6][0-9]\.0\b")

#: Liste blanche justifiée : chemin relatif à la racine → motif toléré sur la ligne.
LISTE_BLANCHE = {
    # Fait historique : versions 31.0–40.0 dépréciées par Salesforce à partir de Summer '27
    # (coffre : api-metadata--meta-api-eol). Ce n'est pas une version de travail.
    "backend/app/services/salesforce/metadata_preprocessor.py": "DERNIERE_VERSION_DEPRECIEE",
    # Docstring : exemples de la règle release → API, éprouvée sur la table du coffre.
    "backend/app/services/version_salesforce.py": "Spring '14",
}

DOSSIERS = ["backend/app", "backend/agents", "backend/prompts", "backend/config", "backend/data", "tools"]


def _occurrences(racine=RACINE):
    trouvees = []
    for d in DOSSIERS:
        for f in (racine / d).rglob("*"):
            if not f.is_file() or f.suffix not in {".py", ".yaml", ".yml", ".json", ".xml", ".j2", ".txt", ".md"}:
                continue
            if "__pycache__" in f.parts or f.name == "referentiel_sf.json":
                continue
            rel = f.relative_to(racine).as_posix()
            for n, ligne in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if CONTEXTE.search(ligne) and not (rel in LISTE_BLANCHE and LISTE_BLANCHE[rel] in ligne):
                    trouvees.append(f"{rel}:{n}: {ligne.strip()[:120]}")
    return trouvees


def test_garde_fou_aucune_version_d_api_en_dur():
    assert _occurrences() == []


def test_garde_fou_mord(tmp_path):
    """Contrôle négatif : le garde-fou détecte bien un littéral réintroduit."""
    for d in DOSSIERS:
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
    (tmp_path / "backend/app/x.py").write_text(
        'meta = "<apiVersion>59.0</apiVersion>"\nv = {"sourceApiVersion": "65.0"}\n')
    (tmp_path / "backend/prompts/y.yaml").write_text("      <version>60.0</version>\n")
    assert len(_occurrences(tmp_path)) == 3
