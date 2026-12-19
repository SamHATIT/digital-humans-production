"""Mission « connexion OAuth sur My Domain, et état des lieux d'une org connectée par OAuth »
(19/12/2026, décision de Sam à 14 h 01) — §1 ; le §2 est dans `test_etat_des_lieux_oauth.py`.

§1. Le jeton du Client Credentials Flow se demande au My Domain de l'org
(`POST https://<My Domain>/services/oauth2/token`), pas à login/test.salesforce.com. Une URL
d'instance qui n'est pas un My Domain est refusée par une erreur nommée (pas de devinette), et la
route de connexion OAuth passe par `url_guard` (SEC-09) avant tout envoi.

Faux client HTTP, faux sous-processus, résolution DNS simulée : aucun appel Salesforce.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.services import version_salesforce as vs
from app.utils import url_guard

DEVELOP = "https://orgfarm-9444748502-dev-ed.develop.my.salesforce.com"
SANDBOX = "https://acme--uat.sandbox.my.salesforce.com"
PRODUCTION = "https://acme.my.salesforce.com"
SCRATCH = "https://ruby-fox-1234.scratch.my.salesforce.com"

CLE = "3MVG-CLE-CLIENT"
SECRET = "SECRET-CLIENT-NE-DOIT-JAMAIS-SORTIR"
JETON = "00DJETON-FRAIS-NE-DOIT-JAMAIS-SORTIR"
LIBELLE_JETON = "Salesforce Access Token"


@pytest.fixture(autouse=True)
def _propre():
    vs.oublier()
    yield
    vs.oublier()


@pytest.fixture
def dns(monkeypatch):
    """Résolution simulée : toute adresse publique par défaut ; aucun DNS réel."""
    etat = SimpleNamespace(adresses={}, vus=[])

    def resoudre(hote):
        etat.vus.append(hote)
        return etat.adresses.get(hote, ["13.110.54.10"])
    monkeypatch.setattr(url_guard, "_resoudre", resoudre)
    return etat


# ── §1. Adresse d'authentification ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("instance", [DEVELOP, SANDBOX, PRODUCTION, SCRATCH],
                         ids=["develop", "sandbox", "production", "scratch"])
def test_my_domain_est_le_serveur_d_authentification(instance):
    assert vs.url_d_authentification(instance) == instance
    assert vs.url_d_authentification(instance + "/") == instance
    # Une URL copiée depuis la barre d'adresse de Setup garde son origine, sans chemin.
    assert vs.url_d_authentification(instance + "/lightning/setup/SetupOneHome/home") == instance


@pytest.mark.parametrize("ancienne,suggestion", [
    ("https://acme.lightning.force.com", "https://acme.my.salesforce.com"),
    ("https://orgfarm-9444748502-dev-ed.develop.lightning.force.com", DEVELOP),
    ("https://acme--uat.sandbox.lightning.force.com", SANDBOX),
], ids=["lightning_prod", "lightning_develop", "lightning_sandbox"])
def test_url_lightning_erreur_nommee_avec_la_suggestion(ancienne, suggestion):
    """Pas de conversion silencieuse : l'erreur nomme l'URL My Domain probable, l'utilisateur la
    vérifie dans Setup → My Domain."""
    with pytest.raises(vs.UrlMyDomainRequise) as e:
        vs.url_d_authentification(ancienne)
    msg = str(e.value)
    assert suggestion in msg and "My Domain" in msg, msg


@pytest.mark.parametrize("ancienne", [
    "https://na42.salesforce.com", "https://cs17.salesforce.com",
    "https://login.salesforce.com", "https://test.salesforce.com",
], ids=["naXX", "csXX", "login", "test"])
def test_ancienne_url_d_instance_erreur_nommee(ancienne):
    with pytest.raises(vs.UrlMyDomainRequise, match="My Domain"):
        vs.url_d_authentification(ancienne)


def test_connected_app_lecture_de_version_jeton_demande_au_my_domain(monkeypatch, dns):
    """La lecture REST de la version (org B) suit la même règle que la connexion."""
    http = _FauxHTTP()
    monkeypatch.setattr(vs, "_identifiant_stocke", lambda p: (CLE, SECRET))
    monkeypatch.setattr(vs, "_client_http", lambda: http)
    projet = SimpleNamespace(id=9, sf_connected=True, sf_instance_url=DEVELOP,
                             sf_username=None, sf_org_id=None)
    assert vs.lire_version_org(projet) == "66.0"
    assert [a[:2] for a in http.appels] == [
        ("POST", f"{DEVELOP}/services/oauth2/token"), ("GET", f"{DEVELOP}/services/data/")]


def test_lecture_de_version_url_hors_salesforce_refusee_par_url_guard(monkeypatch, dns):
    http = _FauxHTTP()
    monkeypatch.setattr(vs, "_identifiant_stocke", lambda p: (CLE, SECRET))
    monkeypatch.setattr(vs, "_client_http", lambda: http)
    projet = SimpleNamespace(id=9, sf_connected=True, sf_instance_url="https://collecte.example.com",
                             sf_username=None, sf_org_id=None)
    with pytest.raises(RuntimeError, match="(?i)destination refusee"):
        vs.lire_version_org(projet)
    assert http.appels == []


# ── §1. Route de connexion OAuth (chemin B) ────────────────────────────────────────────────────

class _Reponse:
    def __init__(self, statut, corps, type_contenu="application/json"):
        self.status_code = statut
        self._corps = corps
        self.headers = {"content-type": type_contenu}
        self.text = json.dumps(corps)

    def json(self):
        return self._corps


class _FauxHTTP:
    """Faux client HTTP, synchrone (lecture de version, état des lieux) et asynchrone (route)."""

    def __init__(self, jeton_statut=200, jeton_corps=None):
        self.appels = []
        self.jeton_statut = jeton_statut
        self.jeton_corps = jeton_corps or {"access_token": JETON, "instance_url": DEVELOP}

    # synchrone
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, data=None, headers=None, **k):
        self.appels.append(("POST", url, dict(data or {})))
        return _Reponse(self.jeton_statut, self.jeton_corps)

    def get(self, url, headers=None, **k):
        self.appels.append(("GET", url, dict(headers or {})))
        if url.endswith("/services/data/"):
            return _Reponse(200, [{"version": v} for v in ("64.0", "66.0", "65.0")])
        return _Reponse(200, {"sobjects": []})

    # asynchrone
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _FauxAsync:
    def __init__(self, http):
        self.http = http

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, *a, **k):
        return self.http.post(*a, **k)

    async def get(self, *a, **k):
        return self.http.get(*a, **k)


class _FauxDB:
    def __init__(self, projet):
        self.projet = projet
        self.commits = 0

    def query(self, *a):
        return self

    def filter(self, *a):
        return self

    def first(self):
        return self.projet

    def commit(self):
        self.commits += 1


def _route(monkeypatch, instance, http, cle=CLE, secret=SECRET):
    import httpx
    from app.api.routes import projects as routes
    clients = []

    def fabrique(*a, **k):
        clients.append(k)
        return _FauxAsync(http)
    monkeypatch.setattr(httpx, "AsyncClient", fabrique)
    monkeypatch.setattr(routes, "_read_salesforce_oauth_credentials", lambda db, pid: (cle, secret))
    projet = SimpleNamespace(id=5, user_id=1, sf_instance_url=instance, sf_username=None,
                             sf_connected=False, sf_connection_date=None)
    db = _FauxDB(projet)
    r = asyncio.run(routes.test_salesforce_connection(
        5, {"auth_method": "oauth"}, db=db, current_user=SimpleNamespace(id=1)))
    return r, projet, clients


@pytest.mark.parametrize("instance", [DEVELOP, SANDBOX, PRODUCTION],
                         ids=["develop", "sandbox", "production"])
def test_route_oauth_jeton_demande_au_my_domain(monkeypatch, dns, instance):
    http = _FauxHTTP()
    r, projet, _ = _route(monkeypatch, instance, http)
    assert r["success"] is True, r
    (m1, url1, donnees) = http.appels[0]
    assert (m1, url1) == ("POST", f"{instance}/services/oauth2/token")
    assert donnees == {"grant_type": "client_credentials", "client_id": CLE, "client_secret": SECRET}
    assert all(u.startswith(instance + "/") for _, u, _ in http.appels), http.appels
    assert projet.sf_connected is True
    # SEC-09 : l'hôte a été contrôlé par url_guard avant tout envoi.
    assert instance.split("//")[1] in dns.vus


@pytest.mark.parametrize("instance,motif", [
    ("https://collecte.example.com", "(?i)destination refusee"),
    ("http://acme.my.salesforce.com", "(?i)destination refusee"),
], ids=["hors_salesforce", "http_clair"])
def test_route_oauth_destination_refusee_par_url_guard_aucun_appel(monkeypatch, dns, instance, motif):
    http = _FauxHTTP()
    r, projet, clients = _route(monkeypatch, instance, http)
    assert r["success"] is False
    import re
    assert re.search(motif, r["message"]), r["message"]
    assert http.appels == [] and clients == [], "aucun appel ne doit partir"
    assert projet.sf_connected is False


def test_route_oauth_my_domain_resolu_en_adresse_privee_refuse(monkeypatch, dns):
    dns.adresses["acme.my.salesforce.com"] = ["10.0.0.7"]
    http = _FauxHTTP()
    r, _, clients = _route(monkeypatch, PRODUCTION, http)
    assert r["success"] is False and "non publique" in r["message"], r
    assert http.appels == [] and clients == []


def test_route_oauth_url_lightning_message_clair_aucun_appel(monkeypatch, dns):
    http = _FauxHTTP()
    r, _, clients = _route(monkeypatch, "https://acme.lightning.force.com", http)
    assert r["success"] is False
    assert "https://acme.my.salesforce.com" in r["message"] and "My Domain" in r["message"], r
    assert http.appels == [] and clients == []


@pytest.mark.parametrize("corps,attendus", [
    ({"error": "invalid_grant", "error_description": "no client credentials user enabled"},
     ["Client Credentials", "Run As"]),
    ({"error": "invalid_grant", "error_description": "request not supported on this domain"},
     ["My Domain"]),
    ({"error": "invalid_client", "error_description": "invalid client credentials"},
     ["clé", "secret"]),
    ({"error": "invalid_client_id", "error_description": "client identifier invalid"},
     ["clé"]),
], ids=["run_as_absent", "domaine", "secret_faux", "cle_inconnue"])
def test_route_oauth_jeton_refuse_message_clair_sans_secret(monkeypatch, dns, corps, attendus):
    http = _FauxHTTP(jeton_statut=400, jeton_corps=corps)
    r, projet, _ = _route(monkeypatch, DEVELOP, http)
    assert r["success"] is False
    for mot in attendus:
        assert mot in r["message"], (mot, r["message"])
    assert corps["error"] in r["message"]
    for secret in (SECRET, CLE, JETON):
        assert secret not in r["message"]
    assert projet.sf_connected is False
