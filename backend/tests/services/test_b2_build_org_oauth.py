"""B2 (23/12/2026) — le BUILD d'une org connectée par OAuth, et les commandes `sf` bien formées.

Jordan ne savait déployer que vers un utilisateur du trousseau `sf` du serveur. Trois commandes ajoutaient
deux fois l'exécutable (`sf sf project retrieve …`) : les scripts de données de la phase 6 ne passaient jamais.
"""
import asyncio
import json
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models.project import Project
from app.models.user import User
from app.services import aiguillage_build as ai
from app.services import version_salesforce as vs
from app.services.jordan_deploy_service import JordanDeployService
from app.services.sf_admin_service import DeployResult
from app.services.sfdx_service import SFDXService

CLE, SECRET, JETON = "CLE-B2", "SECRET-B2", "JETON-B2"
PLAN = {"operations": [{"type": "create_permission_set", "api_name": "PS", "label": "PS"}]}


@pytest.fixture
def org(db_session, monkeypatch):
    """Projet OAuth ; `sf` remplacé : on note chaque commande et son HOME."""
    u = User(email="b2@example.test", hashed_password="x", name="b2")
    db_session.add(u); db_session.flush()
    p = Project(name="b2", user_id=u.id, sf_instance_url="https://acme.my.salesforce.com")
    db_session.add(p); db_session.commit()
    o = SimpleNamespace(projet=p, commandes=[], nature=("connected_app", (CLE, SECRET)), login=0, db=db_session)
    monkeypatch.setattr(vs, "nature_de_l_identifiant", lambda projet: o.nature)
    monkeypatch.setattr(vs, "jeton_frais_connected_app", lambda url, c, s: ("https://acme.my.salesforce.com", JETON))

    def lancer(args, **k):
        o.commandes.append((list(args), (k.get("env") or {}).get("HOME")))
        return SimpleNamespace(returncode=o.login if "login" in args else 0, stdout="{}", stderr="refus")
    monkeypatch.setattr("app.services.jordan_deploy_service.subprocess.run", lancer)
    return o


def _jordan(o):
    j = JordanDeployService(o.projet.id, o.db, execution_id=7)
    asyncio.run(j.initialize())
    return j


def test_deploiement_par_une_session_temporaire_fermee_a_la_fin(org, monkeypatch, caplog):
    j = _jordan(org)
    vus = []

    def deployer(dossier):
        vus.append((j.sf_admin_service.target_org, j.sf_admin_service.env["HOME"], os.path.isdir(j.sf_admin_service.env["HOME"])))
        return DeployResult(success=True)
    monkeypatch.setattr(j.sf_admin_service, "_deploy_via_sfdx", deployer)
    monkeypatch.setattr(j.sf_admin_service, "_version_api", lambda *a: "66.0")
    for phase in (2, 3):
        assert asyncio.run(j.deploy_phase(phase, PLAN, "b"))["success"]
    assert [v[0] for v in vus] == [f"dh-asis-{org.projet.id}-build-7"] * 2 and all(v[2] for v in vus)
    assert vus[0][1] != vus[1][1], "une session par phase : un jeton ne vit pas toute la durée d'un BUILD"
    assert not any(os.path.exists(v[1]) for v in vus), "HOME temporaire supprimé"
    verbes = [c[0][2] for c in org.commandes]
    assert verbes == ["login", "logout", "login", "logout"]
    assert os.path.expanduser("~") not in {h for _, h in org.commandes}, "le trousseau du serveur n'est pas touché"
    assert j.sf_admin_service.env is None and j.sf_admin_service.target_org.startswith("org-oauth")
    texte = caplog.text + json.dumps([c[0] for c in org.commandes])
    assert not any(s in texte for s in (JETON, SECRET, CLE)), "aucun secret au journal ni dans les arguments"


def test_la_session_est_fermee_meme_si_le_deploiement_leve(org, monkeypatch):
    j = _jordan(org)
    monkeypatch.setattr(j, "deploy_source_code", AsyncMock(side_effect=RuntimeError("panne")))
    r = asyncio.run(j.deploy_phase(2, PLAN, "b"))
    assert r["success"] is False and "panne" in r["error"] and org.commandes[-1][0][2] == "logout"


def test_connexion_refusee_dite_avant_tout_appel_paye(org):
    j = _jordan(org)
    org.login = 1
    r = asyncio.run(j.verifier_connexion())
    assert r["connected"] is False and "org_oauth_login_sf_refuse" in r["error"]


@pytest.mark.parametrize("nature,username,connecte,attendu", [
    ((None, None), "u@example.test", True, False),           # contrôle négatif : projet classique
    (("jeton_d_acces", None), "u@example.test", True, False),
    (("jeton_d_acces", None), None, False, False),          # jeton du wizard : pas de session possible
    (("connected_app", (CLE, SECRET)), "u@example.test", True, False),   # authentifié dans sf : inchangé
    (("connected_app", (CLE, SECRET)), "u@example.test", False, True),
    (("connected_app", (CLE, SECRET)), None, False, True),
])
def test_quand_la_session_oauth_sert(org, monkeypatch, nature, username, connecte, attendu):
    org.nature = nature
    org.projet.sf_username = username
    org.db.commit()
    monkeypatch.setattr(SFDXService, "check_connection", AsyncMock(return_value={"connected": connecte}))
    j = _jordan(org)
    assert (j._identifiant_oauth is not None) is attendu
    if not attendu and not username:
        assert j.sfdx_service is None, "aucun service pour une org qu'on ne sait pas joindre"
    if not attendu and username:
        assert j.sfdx_service.target_org == username
        assert asyncio.run(j.verifier_connexion())["connected"] and org.commandes == []


def test_sans_org_le_build_le_dit(org):
    org.nature = (None, None)
    assert "aucune org" in asyncio.run(_jordan(org).verifier_connexion())["error"]


def test_ecritures_fermees_refusees_pour_une_org_oauth(org, monkeypatch):
    monkeypatch.delenv("DH_SALESFORCE_WRITES_ENABLED", raising=False)
    j = _jordan(org)
    monkeypatch.setattr(j.sf_admin_service, "_version_api", lambda *a: "66.0")
    r = asyncio.run(j.deploy_phase(2, PLAN, "b"))
    assert r["success"] is False and "desactivees" in r["error"]
    assert [c[0][2] for c in org.commandes] == ["login", "logout"], "rien d'autre n'a été lancé"


def test_la_preuve_d_org_passe_par_la_session(monkeypatch):
    from app.utils import build_guard
    vus = []

    def preuve(cible, env=None, **k):
        vus.append((cible, env))
        return {"organizationId": "00D000000000001", "isSandbox": True}
    monkeypatch.setattr(build_guard, "_ecritures_salesforce_activees", lambda: True)
    monkeypatch.setattr(build_guard, "obtenir_preuve_org", preuve)
    s = SFDXService(target_org="alias")
    s.env = {"HOME": "/tmp/x"}
    s._refuser_ecriture("deploy_source")
    assert vus == [("alias", {"HOME": "/tmp/x"})]
    recu = {}
    monkeypatch.undo()
    build_guard.obtenir_preuve_org("alias", executer=lambda a, **k: recu.update(k) or SimpleNamespace(stdout="{}"), env={"HOME": "h"})
    assert recu["env"] == {"HOME": "h"}


# ── Commandes bien formées ──────────────────────────────────────────────────

@pytest.fixture
def commandes(monkeypatch):
    faites = []

    class Proc:
        returncode = 0
        async def communicate(self):
            return json.dumps(commandes_reponse).encode(), b""
    commandes_reponse = {"status": 0, "result": {"logs": "DEBUG ok", "success": True}}

    async def lancer(*cmd, **k):
        faites.append((list(cmd), k))
        return Proc()
    monkeypatch.setattr("app.services.sfdx_service.asyncio.create_subprocess_exec", lancer)
    monkeypatch.setattr(SFDXService, "_refuser_ecriture", lambda *a: None)
    monkeypatch.setattr(SFDXService, "_version_api", lambda *a: "66.0")
    return SimpleNamespace(faites=faites, reponse=commandes_reponse)


@pytest.mark.parametrize("appel,sujet", [
    (lambda s: s.retrieve_metadata("CustomObject", "Account"), "project"),
    (lambda s: s.execute_anonymous("System.debug(1);"), "apex"),
    (lambda s: s.deploy_with_manifest("package.xml"), "project"),
    (lambda s: s.check_connection(), "org"),
])
def test_un_seul_executable_une_seule_org(commandes, appel, sujet):
    s = SFDXService(target_org="alias")
    s.env = {"HOME": "h"}
    asyncio.run(appel(s))
    cmd, k = commandes.faites[0]
    assert cmd[1] == sujet and cmd.count(s.sfdx_path) == 1 and cmd.count("--target-org") == 1
    assert k["env"] == {"HOME": "h"}


def test_un_script_apex_en_erreur_donne_sa_cause(commandes):
    commandes.reponse.update(status=1, result={"success": False, "exceptionMessage": "System.DmlException: REQUIRED"})
    r = asyncio.run(SFDXService(target_org="a").execute_anonymous("insert x;"))
    assert r["success"] is False and "REQUIRED" in r["error"]
    j = JordanDeployService(1, MagicMock())
    j.sfdx_service = SimpleNamespace(execute_anonymous=AsyncMock(return_value=r))
    m = asyncio.run(j.execute_data_migration({"scripts": [{"name": "Comptes", "code": "insert x;"}]}))
    assert m["success"] is False and "Comptes" in m["error"] and "REQUIRED" in m["error"]


# ── Agent Agentforce : pas encore construit, et c'est dit (B4) ──────────────

@pytest.mark.parametrize("tache,agent", [
    ({"task_type": "dev_apex", "name": "Créer l'AiAuthoringBundle Agent_X"}, True),
    ({"task_type": "dev_apex", "name": "Développer le subagent stock"}, True),
    ({"task_type": "dev_apex", "name": "Activer la version testée", "description": "2. Exécuter sf agent activate --api-name X"}, True),
    ({"task_type": "test_integration", "name": "Tests", "description": "aiEvaluationDefinitions/T.xml"}, True),
    ({"task_type": "dev_apex", "name": "VerificationIdentiteService", "description": "Appelée par le subagent d'identité"}, False),
    ({"task_type": "dev_flow", "name": "Agent_Envoyer_Code"}, False),
    ({"task_type": "setup_permissions", "name": "PS_Agent_Consultation"}, False),
])
def test_les_taches_de_l_agent_ne_cassent_plus_la_phase_apex(tache, agent):
    assert (ai.nature(tache)[1] == ai.RAISON_AGENT) is agent


def test_le_resultat_dit_ce_qui_n_est_pas_construit():
    from tests.services.test_b9_du_wbs_a_l_org import _ex_build
    ex = _ex_build()
    r = asyncio.run(ex.execute_build([{"task_id": "G", "task_type": "dev_apex", "name": "Créer l'AiAuthoringBundle X"}]))
    assert r["non_construites"] == {ai.RAISON_AGENT: ["G"]}
