"""Mission « parcours org / mention IA » (19/12/2026), §4 — test SFDX : la vraie erreur.

Constat : `sfdx_auth_service` rendait `SFDX failed: {stderr}` ; l'utilisateur voyait
l'avertissement de mise à jour du CLI (« Warning: @salesforce/cli update available… ») au lieu
de la cause. La cause est dans la sortie `--json` (stdout), même en échec.

Forme mesurée le 19/12 (`sfdx force:org:display --target-org personne@exemple.invalid --json`,
HOME vide, CLI 2.113.6, aucune authentification donc aucun échange avec une org) : code de
sortie 2, stdout `{"name": "NamedOrgNotFoundError", "message": "Parsing --target-org \\n\\tNo
authorization information found for personne@exemple.invalid.\\nSee more help with --help",
"status": 2, ...}`.

Faux sous-processus : aucun CLI lancé, aucun appel Salesforce.
"""
from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

from app.services import sfdx_auth_service as mod

AVERTISSEMENT = (" ›   Warning: @salesforce/cli update available from 2.113.6 to 2.120.1.\n")
NON_AUTHENTIFIE = {
    "name": "NamedOrgNotFoundError",
    "message": "Parsing --target-org \n\tNo authorization information found for admin@client.test.\n"
               "See more help with --help",
    "exitCode": 2, "context": "OrgDisplayCommand", "code": "NamedOrgNotFoundError", "status": 2,
    "warnings": ["The \"force org display\" command has been deprecated. Use \"org display\" instead."],
}


@pytest.fixture
def faux_cli(monkeypatch):
    etat = SimpleNamespace(appels=[], rc=2, stdout=json.dumps(NON_AUTHENTIFIE), stderr=AVERTISSEMENT,
                           leve=None)

    def run(args, **k):
        etat.appels.append((args, k))
        if etat.leve:
            raise etat.leve
        return subprocess.CompletedProcess(args, etat.rc, etat.stdout, etat.stderr)
    monkeypatch.setattr(mod.subprocess, "run", run)
    return etat


def test_utilisateur_non_connecte_au_cli_message_reel(faux_cli):
    r = mod.sfdx_auth.test_connection("admin@client.test")
    assert r["success"] is False
    assert r["message"] == ("Cet utilisateur n'est pas connecté au CLI Salesforce du serveur. "
                            "Utilisez plutôt la méthode OAuth.")
    assert "Warning" not in r["message"] and "update available" not in r["message"]


def test_le_cli_est_lance_sans_mise_a_jour_ni_verification_de_version(faux_cli):
    mod.sfdx_auth.test_connection("admin@client.test")
    args, k = faux_cli.appels[0]
    assert "--json" in args
    env = k.get("env") or {}
    assert env.get("SF_DISABLE_AUTOUPDATE") == "true"
    assert env.get("SF_SKIP_NEW_VERSION_CHECK") == "true"
    assert "PATH" in env, "l'environnement du processus est conservé"


def test_autre_erreur_du_cli_rend_son_message_sans_l_avertissement(faux_cli):
    faux_cli.stdout = json.dumps({"name": "AuthInfoRefreshError", "status": 1,
                                  "message": "Error authenticating with the refresh token due to: expired access/refresh token"})
    r = mod.sfdx_auth.test_connection("admin@client.test")
    assert r["success"] is False
    assert "expired access/refresh token" in r["message"]
    assert "AuthInfoRefreshError" in r["message"]
    assert "Warning" not in r["message"]


def test_sortie_non_json_avertissement_filtre(faux_cli):
    faux_cli.stdout = ""
    faux_cli.stderr = AVERTISSEMENT + "Error: something broke\n"
    r = mod.sfdx_auth.test_connection("admin@client.test")
    assert r["success"] is False
    assert "something broke" in r["message"]
    assert "Warning" not in r["message"]


def test_sortie_vide_echec_nomme_jamais_vide(faux_cli):
    faux_cli.stdout, faux_cli.stderr, faux_cli.rc = "", AVERTISSEMENT, 1
    r = mod.sfdx_auth.test_connection("admin@client.test")
    assert r["success"] is False
    assert "code de sortie 1" in r["message"]
    assert "Warning" not in r["message"]


def test_cli_absent_du_serveur(faux_cli):
    faux_cli.leve = FileNotFoundError("sfdx")
    r = mod.sfdx_auth.test_connection("admin@client.test")
    assert r["success"] is False
    assert "n'est pas installé" in r["message"]


def test_controle_succes_inchange(faux_cli):
    faux_cli.rc, faux_cli.stderr = 0, AVERTISSEMENT
    faux_cli.stdout = json.dumps({"status": 0, "result": {
        "accessToken": "00DJETON", "instanceUrl": "https://acme.my.salesforce.com",
        "username": "admin@client.test", "id": "00D000000000001"}})
    r = mod.sfdx_auth.test_connection("admin@client.test")
    assert r == {"success": True, "message": "Connected to admin@client.test",
                 "org_id": "00D000000000001", "instance_url": "https://acme.my.salesforce.com"}
