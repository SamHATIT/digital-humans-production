"""Mission « version d'une org connectée par OAuth ou jeton ; consignes PLATFORM STATE de Sophie,
Olivia et Marcus » (18/12/2026, décision de Sam à 18 h 21).

§1. La version d'une org connectée est lue par le chemin qui l'a connectée : CLI `sf` si l'org y
est authentifiée ; sinon REST avec l'identifiant stocké (jeton d'accès du wizard, ou Connected App
→ `client_credentials`, comme `POST /projects/{id}/test-salesforce`). Aucun des deux → erreur
nommée, avec les deux motifs ; jamais le coffre en silence. Faux sous-processus et faux client
HTTP : aucun appel Salesforce.

Le §2 (portées PLATFORM STATE) est dans `test_portees_platform_state.py`.
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import platform_state
from app.services import version_salesforce as vs

BACKEND = Path(__file__).resolve().parents[1]

INSTANCE = "https://client--uat.sandbox.my.salesforce.com"
JETON = "00D-JETON-SECRET"
SECRET_CA = "SECRET-DE-L-APPLICATION"
CLE_CA = "3MVG-CLE-DE-L-APPLICATION"
#: Libellé des lignes écrites par le wizard (étape 4) — tel quel dans `dh_ui_db` (projets 85, 88, 105, 122, 125).
LIBELLE = "Salesforce Access Token"


class _Projet:
    def __init__(self, connecte=True, username="admin@client.test", pid=77):
        self.id = pid
        self.sf_connected = connecte
        self.sf_instance_url = INSTANCE if connecte else None
        self.sf_username = username
        self.sf_org_id = None
        self.project_type = "existing"


class _Reponse:
    def __init__(self, statut, corps):
        self.status_code = statut
        self._corps = corps

    def json(self):
        return self._corps


class _FauxHTTP:
    """Faux client HTTP : enregistre les appels, rend des réponses prévues. Aucun réseau."""

    def __init__(self, versions=("64.0", "66.0", "65.0"), statut_get=200, statut_jeton=200):
        self.versions = versions
        self.statut_get = statut_get
        self.statut_jeton = statut_jeton
        self.appels = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get(self, url, headers=None, **k):
        self.appels.append(("GET", url, dict(headers or {})))
        corps = [{"version": v, "url": f"/services/data/v{v}"} for v in self.versions]
        return _Reponse(self.statut_get, corps if self.statut_get == 200 else [{"errorCode": "INVALID_SESSION_ID"}])

    def post(self, url, data=None, headers=None, **k):
        self.appels.append(("POST", url, dict(data or {})))
        if self.statut_jeton != 200:
            return _Reponse(self.statut_jeton, {"error": "invalid_client"})
        return _Reponse(200, {"access_token": "JETON-FRAIS", "instance_url": INSTANCE})


def _sf_ok(version="65.0"):
    def run(cmd, *a, **k):
        assert cmd[:3] == ["sf", "org", "display"], cmd
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"result": {"apiVersion": version}}), stderr="")
    return run


def _sf_non_authentifie(cmd, *a, **k):
    assert cmd[:3] == ["sf", "org", "display"], cmd
    return subprocess.CompletedProcess(
        cmd, 1, stdout=json.dumps({"name": "NamedOrgNotFoundError"}), stderr="No authorization information found")


def _sf_absent(cmd, *a, **k):
    raise FileNotFoundError(2, "No such file or directory", "sf")


@pytest.fixture(autouse=True)
def _propre():
    vs.oublier()
    yield
    vs.oublier()


@pytest.fixture
def monde(monkeypatch):
    """Branche faux `sf`, faux identifiant stocké, faux client HTTP ; la garde d'URL est neutre."""
    etat = SimpleNamespace(http=_FauxHTTP(), identifiant=None, lectures_identifiant=0)

    def identifiant(projet):
        etat.lectures_identifiant += 1
        return etat.identifiant

    monkeypatch.setattr(vs, "_identifiant_stocke", identifiant, raising=False)
    monkeypatch.setattr(vs, "_client_http", lambda: etat.http, raising=False)
    monkeypatch.setattr(vs, "_valider_destination", lambda url: url, raising=False)
    etat.sf = lambda f: monkeypatch.setattr(vs.subprocess, "run", f)
    # Par défaut, tout vrai sous-processus est refusé (aucun `sf` réel, même local).
    etat.sf(lambda cmd, *a, **k: pytest.fail(f"sous-processus réel interdit : {cmd}"))
    return etat


# ── §1. Version d'une org connectée ───────────────────────────────────────────────────────────

def test_cli_authentifie_la_cli_seule(monde):
    monde.sf(_sf_ok("65.0"))
    monde.identifiant = (LIBELLE, JETON)
    ref = vs.version_de_reference(_Projet())
    assert (ref.api_version, ref.source) == ("65.0", "org")
    assert monde.http.appels == [], "la CLI a répondu : aucun appel REST"


@pytest.mark.parametrize("sf", [_sf_absent, _sf_non_authentifie], ids=["sf_absent", "org_hors_sf"])
def test_cli_absente_jeton_stocke_rest(monde, sf):
    monde.sf(sf)
    monde.identifiant = (LIBELLE, JETON)
    ref = vs.version_de_reference(_Projet())
    assert (ref.api_version, ref.release, ref.source) == ("66.0", "Spring '26", "org")
    assert monde.http.appels == [("GET", f"{INSTANCE}/services/data/", {"Authorization": f"Bearer {JETON}"})]


def test_connected_app_client_credentials_puis_rest(monde):
    """Le chemin OAuth de la modale Paramètres : jeton frais par `client_credentials`, puis REST."""
    monde.sf(_sf_non_authentifie)
    monde.identifiant = (CLE_CA, SECRET_CA)
    ref = vs.version_de_reference(_Projet())
    assert ref.api_version == "66.0"
    (m1, url1, donnees), (m2, url2, entetes) = monde.http.appels
    # Mission OAuth My Domain (19/12/2026) : le jeton se demande au My Domain de l'org (ici une
    # sandbox), plus à test.salesforce.com.
    assert (m1, url1) == ("POST", f"{INSTANCE}/services/oauth2/token")
    assert donnees == {"grant_type": "client_credentials", "client_id": CLE_CA, "client_secret": SECRET_CA}
    assert (m2, url2, entetes) == ("GET", f"{INSTANCE}/services/data/", {"Authorization": "Bearer JETON-FRAIS"})


def test_sans_utilisateur_pas_de_cli_rest_directement(monde):
    monde.sf(lambda *a, **k: pytest.fail("pas d'utilisateur : pas de `sf`"))
    monde.identifiant = (LIBELLE, JETON)
    assert vs.version_de_reference(_Projet(username=None)).api_version == "66.0"


def test_ni_cli_ni_identifiant_erreur_nommee_sans_repli(monde):
    monde.sf(_sf_non_authentifie)
    monde.identifiant = None
    with pytest.raises(vs.VersionDeReferenceIntrouvable) as e:
        vs.version_de_reference(_Projet())
    msg = str(e.value)
    assert "sf org display" in msg and "aucun identifiant Salesforce stocké" in msg, msg
    assert monde.http.appels == []


@pytest.mark.parametrize("ident,attendu", [
    ((LIBELLE, JETON), "401"),
    ((CLE_CA, SECRET_CA), "400"),
], ids=["jeton_expire", "connected_app_refusee"])
def test_rest_refuse_erreur_nommee_sans_secret(monde, ident, attendu):
    monde.sf(_sf_absent)
    monde.identifiant = ident
    monde.http = _FauxHTTP(statut_get=401, statut_jeton=400)
    with pytest.raises(vs.VersionDeReferenceIntrouvable) as e:
        vs.version_de_reference(_Projet())
    msg = str(e.value)
    assert attendu in msg and "sf" in msg, msg
    for secret in (JETON, SECRET_CA, CLE_CA, "JETON-FRAIS"):
        assert secret not in msg


def test_destination_refusee_erreur_nommee(monde, monkeypatch):
    from app.utils.url_guard import DestinationInterdite
    monde.sf(_sf_absent)
    monde.identifiant = (LIBELLE, JETON)

    def refuse(url):
        raise DestinationInterdite("Destination refusee : adresse non publique")
    monkeypatch.setattr(vs, "_valider_destination", refuse)
    with pytest.raises(vs.VersionDeReferenceIntrouvable, match="Destination refusee"):
        vs.version_de_reference(_Projet())
    assert monde.http.appels == []


def test_controle_negatif_projet_non_connecte_coffre_sans_lecture(monde):
    monde.sf(lambda *a, **k: pytest.fail("projet non connecté : aucune lecture `sf`"))
    monde.http = SimpleNamespace(get=lambda *a, **k: pytest.fail("aucun appel REST"),
                                 post=lambda *a, **k: pytest.fail("aucun appel REST"))
    ref = vs.version_de_reference(_Projet(connecte=False))
    assert (ref.api_version, ref.source) == ("68.0", "coffre")
    assert monde.lectures_identifiant == 0


def test_tout_appel_d_expert_d_un_projet_connecte_par_jeton(monde, monkeypatch):
    """Le défaut constaté : `VersionDeReferenceIntrouvable` sur tout appel d'expert."""
    monde.sf(_sf_absent)
    monde.identifiant = (LIBELLE, JETON)
    monkeypatch.setattr(vs, "_projet_de_l_execution", lambda eid: _Projet())
    bloc = platform_state.apply_platform_state("SYS", "apex_developer", execution_id=200)
    assert "PLATFORM STATE (reference: Salesforce Spring '26, API 66.0)" in bloc


def test_le_wizard_et_la_lecture_partagent_le_libelle_du_jeton():
    """Le seul discriminant stocké entre jeton d'accès et Connected App est le libellé."""
    assert vs.LIBELLE_JETON_D_ACCES == LIBELLE
    source = (BACKEND / "app/api/routes/wizard.py").read_text(encoding="utf-8")
    assert '"Salesforce Access Token"' not in source
    assert "LIBELLE_JETON_D_ACCES" in source


def test_connexion_oauth_et_lecture_meme_url_d_authentification():
    # Mission OAuth My Domain (19/12/2026) : le serveur d'authentification est le My Domain.
    assert vs.url_d_authentification(INSTANCE) == INSTANCE
    assert vs.url_d_authentification("https://client.my.salesforce.com") == "https://client.my.salesforce.com"
    source = (BACKEND / "app/api/routes/projects.py").read_text(encoding="utf-8")
    assert "url_d_authentification" in source and "'.sandbox.my.salesforce.com' in api_url" not in source


# ── §1 bis. État des lieux d'une org connectée sans `sf` ──────────────────────────────────────

def test_etat_des_lieux_sans_sf_echoue_nomme_au_lieu_d_une_org_vide(monde):
    """Avant : `sf org display` échouait, les cinq commandes suivantes aussi, et l'état des lieux
    rendait `success: True` avec 0 objet, 0 paquet — Marcus aurait conçu sur une org vide."""
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    monde.sf(_sf_non_authentifie)
    vus, sauves = [], []

    async def run_sfdx(args, timeout=60):
        vus.append(args)
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="No authorization information found")
    moi = SimpleNamespace(_run_sfdx_async=run_sfdx, db=None,
                          _save_deliverable=lambda **k: sauves.append(k),
                          _create_metadata_summary=lambda md: {"total_objects": len(md.get("objects", []))})
    r = asyncio.run(PMOrchestratorServiceV2._get_salesforce_metadata(moi, 200, project=_Projet()))
    assert r["success"] is False, r
    assert "sf" in r["error"] and "authentifi" in r["error"], r["error"]
    assert len(vus) == 1 and sauves == [], "rien d'autre n'est tenté ni enregistré"

