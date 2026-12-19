"""Mission « connexion OAuth sur My Domain, et état des lieux d'une org connectée par OAuth »
(19/12/2026, décision de Sam à 14 h 01) — §2 ; le §1 est dans `test_oauth_mydomain.py`.

Une org connectée par OAuth (chemin B : Connected App / External Client App) reçoit un état des
lieux : jeton frais, `sf org login access-token` (jeton par `SF_ACCESS_TOKEN`, jamais dans les
arguments), lectures sur l'alias, `sf org logout` dans tous les cas. Org A (CLI) inchangée ; org C
(jeton d'accès du wizard) : erreur nommée « reconnectez votre org par OAuth ».

Faux client HTTP, faux sous-processus, résolution DNS simulée : aucun appel Salesforce.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
from types import SimpleNamespace

import pytest

from app.services import version_salesforce as vs
from tests.test_oauth_mydomain import (  # noqa: F401 — fixtures et faux partagés
    CLE, DEVELOP, JETON, LIBELLE_JETON, SECRET, _FauxHTTP, _propre, dns,
)


# ── §2. État des lieux d'une org connectée par OAuth ───────────────────────────────────────────

class _FauxSf:
    """Faux CLI `sf` : rejoue des réponses par commande, enregistre arguments et environnement."""

    def __init__(self, authentifies=(), login_rc=0, panne_sur=None, annulation_sur=None):
        self.authentifies = set(authentifies)
        self.login_rc = login_rc
        self.panne_sur = panne_sur
        self.annulation_sur = annulation_sur
        self.appels = []

    async def __call__(self, args, timeout=30, env=None):
        args = list(args)
        self.appels.append((args, dict(env) if env is not None else None))
        cmd = " ".join(args[:3])
        if self.panne_sur and self.panne_sur in " ".join(args):
            raise RuntimeError("panne simulée au milieu de l'état des lieux")
        if self.annulation_sur and self.annulation_sur in " ".join(args):
            raise asyncio.CancelledError()
        cible = args[args.index("--target-org") + 1] if "--target-org" in args else None
        if cmd == "sf org login":
            if self.login_rc == 0:
                self.authentifies.add(args[args.index("--alias") + 1])
                return subprocess.CompletedProcess(args, 0, stdout=json.dumps(
                    {"status": 0, "result": {"username": "runas@demo.test"}}), stderr="")
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="INVALID_SESSION_ID")
        if cmd == "sf org logout":
            self.authentifies.discard(cible)
            return subprocess.CompletedProcess(args, 0, stdout="{}", stderr="")
        if cible not in self.authentifies:
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="No authorization information found")
        if cmd == "sf org display":
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps({"result": {
                "apiVersion": "66.0", "edition": "Developer Edition", "id": "00D000000000001",
                "instanceUrl": DEVELOP, "username": "runas@demo.test", "accessToken": JETON}}), stderr="")
        if args[:3] == ["sf", "sobject", "list"]:
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(
                {"result": ["Account", "Vehicule__c"]}), stderr="")
        if args[:3] in (["sf", "org", "list"], ["sf", "sobject", "describe"]):
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps({"result": {}}), stderr="")
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps({"result": []}), stderr="")

    def commandes(self):
        return [" ".join(a[:3]) for a, _ in self.appels]


def _orchestrateur(sf):
    sauves = []
    moi = SimpleNamespace(_run_sfdx_async=sf, db=None,
                          _save_deliverable=lambda **k: sauves.append(k),
                          _create_metadata_summary=lambda md: {
                              "total_objects": len(md.get("objects", [])),
                              "api_version": md.get("api_version")})
    return moi, sauves


@pytest.fixture
def org_b(monkeypatch, dns):
    """Projet connecté par OAuth (chemin B) : Connected App stockée, utilisateur Run As saisi dans
    la modale mais non authentifié dans `sf`."""
    etat = SimpleNamespace(http=_FauxHTTP(), identifiant=(CLE, SECRET))
    monkeypatch.setattr(vs, "_identifiant_stocke", lambda p: etat.identifiant)
    monkeypatch.setattr(vs, "_client_http", lambda: etat.http)
    monkeypatch.setattr(vs.subprocess, "run",
                        lambda cmd, *a, **k: pytest.fail(f"sous-processus réel interdit : {cmd}"))
    etat.projet = SimpleNamespace(id=140, sf_connected=True, sf_instance_url=DEVELOP,
                                  sf_username="runas@demo.test", sf_org_id=None,
                                  project_type="existing")
    return etat


def _etat_des_lieux(moi, projet, execution_id=201):
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    return asyncio.run(PMOrchestratorServiceV2._get_salesforce_metadata(moi, execution_id, project=projet))


def test_org_b_login_lectures_sur_l_alias_logout(org_b, caplog):
    sf = _FauxSf()
    moi, sauves = _orchestrateur(sf)
    with caplog.at_level(logging.DEBUG):
        r = _etat_des_lieux(moi, org_b.projet)
    assert r["success"] is True, r
    alias = "dh-asis-140-201"
    cmds = sf.commandes()
    # 1. l'utilisateur du projet n'est pas dans `sf` ; 2. login ; lectures ; logout en dernier.
    assert cmds[0] == "sf org display" and sf.appels[0][0][-2:] == ["runas@demo.test", "--json"]
    assert cmds[1] == "sf org login"
    login, env_login = sf.appels[1]
    assert login == ["sf", "org", "login", "access-token", "--instance-url", DEVELOP,
                     "--alias", alias, "--no-prompt", "--json"]
    assert env_login["SF_ACCESS_TOKEN"] == JETON
    assert cmds[-1] == "sf org logout"
    assert sf.appels[-1][0] == ["sf", "org", "logout", "--target-org", alias, "--no-prompt", "--json"]
    lectures = sf.appels[2:-1]
    assert len(lectures) >= 6
    for args, env in lectures:
        assert args[args.index("--target-org") + 1] == alias, args
        assert "SF_ACCESS_TOKEN" not in env, "le jeton ne sert qu'au login"
    # Le trousseau du CLI du serveur n'est pas touché : HOME temporaire, supprimé à la fin.
    homes = {env["HOME"] for _, env in sf.appels[1:]}
    assert len(homes) == 1 and homes != {os.environ.get("HOME")}
    assert not os.path.exists(homes.pop())
    # Le jeton : obtenu au My Domain, jamais dans les arguments, ni dans les journaux, ni dans le résultat.
    assert org_b.http.appels[0][:2] == ("POST", f"{DEVELOP}/services/oauth2/token")
    for args, _ in sf.appels:
        assert JETON not in " ".join(args) and SECRET not in " ".join(args)
    assert JETON not in caplog.text and SECRET not in caplog.text
    assert JETON not in json.dumps(r, default=str)
    assert r["full_metadata"]["objects"] == ["Account", "Vehicule__c"]
    assert r["full_metadata"]["api_version"] == "66.0"
    assert len(sauves) == 1
    assert sf.authentifies == set(), "aucune authentification ne survit à l'état des lieux"


def test_org_b_erreur_au_milieu_logout_quand_meme(org_b):
    sf = _FauxSf(panne_sur="sobject list")
    moi, sauves = _orchestrateur(sf)
    r = _etat_des_lieux(moi, org_b.projet)
    assert r["success"] is False and "panne simulée" in r["error"], r
    assert sf.commandes()[-1] == "sf org logout"
    assert sf.authentifies == set() and sauves == []


def test_org_b_annulation_logout_quand_meme(org_b):
    sf = _FauxSf(annulation_sur="package installed")
    moi, _ = _orchestrateur(sf)
    with pytest.raises(asyncio.CancelledError):
        _etat_des_lieux(moi, org_b.projet)
    assert sf.commandes()[-1] == "sf org logout"
    assert sf.authentifies == set()


def test_org_b_login_refuse_erreur_nommee_logout_quand_meme(org_b):
    sf = _FauxSf(login_rc=1)
    moi, sauves = _orchestrateur(sf)
    r = _etat_des_lieux(moi, org_b.projet)
    assert r["success"] is False and r["error"].startswith("org_oauth_login_sf_refuse"), r
    assert sf.commandes() == ["sf org display", "sf org login", "sf org logout"]
    assert sauves == []


def test_org_b_jeton_refuse_aucun_login(org_b):
    org_b.http = _FauxHTTP(jeton_statut=400, jeton_corps={
        "error": "invalid_grant", "error_description": "no client credentials user enabled"})
    sf = _FauxSf()
    moi, _ = _orchestrateur(sf)
    r = _etat_des_lieux(moi, org_b.projet)
    assert r["success"] is False and r["error"].startswith("org_oauth_jeton_refuse"), r
    assert "Run As" in r["error"] and SECRET not in r["error"]
    assert sf.commandes() == ["sf org display"], "pas de jeton : ni login ni logout"


def test_org_b_sans_utilisateur_sur_le_projet(org_b):
    org_b.projet.sf_username = None
    sf = _FauxSf()
    moi, _ = _orchestrateur(sf)
    r = _etat_des_lieux(moi, org_b.projet)
    assert r["success"] is True, r
    assert sf.commandes()[0] == "sf org login" and sf.commandes()[-1] == "sf org logout"


def test_org_a_cli_aucun_login_ni_logout(org_b):
    sf = _FauxSf(authentifies={"runas@demo.test"})
    moi, _ = _orchestrateur(sf)
    r = _etat_des_lieux(moi, org_b.projet)
    assert r["success"] is True, r
    assert "sf org login" not in sf.commandes() and "sf org logout" not in sf.commandes()
    assert all(a[a.index("--target-org") + 1] == "runas@demo.test" for a, _ in sf.appels)
    assert org_b.http.appels == [], "org A : aucun jeton demandé"


def test_org_c_jeton_du_wizard_erreur_nommee_sans_essai(org_b):
    org_b.identifiant = (LIBELLE_JETON, "00DJETON-DU-WIZARD")
    sf = _FauxSf()
    moi, _ = _orchestrateur(sf)
    r = _etat_des_lieux(moi, org_b.projet)
    assert r["success"] is False and r["error"].startswith("org_connectee_par_jeton"), r
    assert "reconnectez votre org par OAuth" in r["error"]
    assert sf.commandes() == ["sf org display"] and org_b.http.appels == []
    assert "00DJETON-DU-WIZARD" not in r["error"]


def test_org_sans_identifiant_erreur_nommee_inchangee(org_b):
    org_b.identifiant = None
    sf = _FauxSf()
    moi, _ = _orchestrateur(sf)
    r = _etat_des_lieux(moi, org_b.projet)
    assert r["success"] is False and r["error"].startswith("org_non_authentifiee_dans_sf"), r
    assert sf.commandes() == ["sf org display"]
