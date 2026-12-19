"""Mission « parcours org / mention IA » (19/12/2026), §3 — la fenêtre Réglages se rouvre sur
la méthode des identifiants enregistrés.

Constat (projet 141, 19/12) : `GET /projects/{id}/settings` ne rendait `sf_auth_method` que si
`sf_connected` ; des identifiants OAuth enregistrés mais pas encore testés rouvraient la fenêtre
sur « SFDX CLI ». Le secret n'est jamais renvoyé ; la route dit seulement qu'il est enregistré.
« Test Connection » avec le champ secret vide doit utiliser le secret enregistré.

Faux client HTTP, résolution DNS simulée : aucun appel Salesforce.
"""
from __future__ import annotations

import pytest

from app.main import app
from app.models.project import Project
from app.models.project_credential import CredentialType
from app.models.user import User
from app.utils.dependencies import get_current_user, get_current_user_from_token_or_header

URL = "/api/projects/{pid}/settings"
DEVELOP = "https://orgfarm-1234-dev-ed.develop.my.salesforce.com"
CLE = "3MVG-CLE-PARCOURS"
SECRET = "SECRET-PARCOURS-NE-DOIT-JAMAIS-SORTIR"


@pytest.fixture
def projet(db_session):
    user = User(email="parcours-org@example.test", hashed_password="x", name="P", subscription_tier="team")
    db_session.add(user)
    db_session.commit()
    p = Project(user_id=user.id, name="Parcours org")
    db_session.add(p)
    db_session.commit()
    db_session.refresh(p)

    async def _moi():
        return user
    app.dependency_overrides[get_current_user] = _moi
    app.dependency_overrides[get_current_user_from_token_or_header] = _moi
    return p


def test_oauth_enregistre_non_teste_se_rouvre_sur_oauth(client, projet):
    r = client.put(URL.format(pid=projet.id), json={
        "sf_instance_url": DEVELOP, "sf_consumer_key": CLE, "sf_consumer_secret": SECRET})
    assert r.status_code == 200, r.text
    g = client.get(URL.format(pid=projet.id))
    assert g.status_code == 200
    corps = g.json()
    assert corps["sf_connected"] is False
    assert corps["sf_auth_method"] == "oauth", corps
    assert corps["sf_consumer_key"] == CLE
    assert corps["sf_consumer_secret_saved"] is True
    assert SECRET not in g.text, "le secret ne doit jamais être renvoyé"


def test_sans_identifiant_ni_utilisateur_aucune_methode(client, projet):
    corps = client.get(URL.format(pid=projet.id)).json()
    assert corps["sf_auth_method"] is None
    assert corps["sf_consumer_secret_saved"] is False
    assert corps["sf_consumer_key"] == ""


def test_utilisateur_sfdx_enregistre_non_teste_se_rouvre_sur_sfdx(client, projet):
    client.put(URL.format(pid=projet.id), json={"sf_username": "admin@client.test"})
    corps = client.get(URL.format(pid=projet.id)).json()
    assert corps["sf_auth_method"] == "sfdx"
    assert corps["sf_consumer_secret_saved"] is False


def test_jeton_d_acces_du_wizard_n_est_pas_une_cle_client(client, db_session, projet):
    """Chemin C (wizard, ancien) : le libellé « Salesforce Access Token » n'est pas une Consumer
    Key ; il ne doit pas remplir le champ, ni passer pour un secret client enregistré."""
    from app.services.environment_service import get_environment_service
    get_environment_service(db_session).store_credential(
        projet.id, CredentialType.SALESFORCE_TOKEN, "00DJETON", label="Salesforce Access Token")
    corps = client.get(URL.format(pid=projet.id)).json()
    assert corps["sf_consumer_key"] == ""
    assert corps["sf_consumer_secret_saved"] is False
    assert corps["sf_auth_method"] == "oauth"  # à reconnecter par OAuth (rapport du 19/12, org C)
    assert "00DJETON" not in str(corps)


class _Rep:
    def __init__(self, statut, corps):
        self.status_code, self._c = statut, corps

    def json(self):
        return self._c


class _FauxClient:
    def __init__(self, appels):
        self.appels = appels

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, data=None, **k):
        self.appels.append(("POST", url, data))
        return _Rep(200, {"access_token": "00DFRAIS"})

    async def get(self, url, **k):
        self.appels.append(("GET", url, None))
        if url.endswith("/services/data/"):
            return _Rep(200, [{"version": "62.0"}])
        return _Rep(200, {})


def test_test_connection_avec_champ_secret_vide_utilise_le_secret_enregistre(
        client, projet, monkeypatch):
    """Ce que fait la fenêtre : `PUT` de tout le formulaire (secret vide), puis le test."""
    import httpx
    from app.utils import url_guard
    appels: list = []
    monkeypatch.setattr(url_guard, "_resoudre", lambda h: ["13.110.54.10"])
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: _FauxClient(appels))

    client.put(URL.format(pid=projet.id), json={
        "sf_instance_url": DEVELOP, "sf_consumer_key": CLE, "sf_consumer_secret": SECRET})
    # Réouverture : le formulaire renvoie la clé lue et un secret vide.
    r = client.put(URL.format(pid=projet.id), json={
        "sf_instance_url": DEVELOP, "sf_username": "", "sf_consumer_key": CLE,
        "sf_consumer_secret": "", "sf_auth_method": "oauth"})
    assert r.status_code == 200
    t = client.post(f"/api/projects/{projet.id}/test-salesforce", json={"auth_method": "oauth"})
    assert t.json()["success"] is True, t.json()
    assert appels[0] == ("POST", f"{DEVELOP}/services/oauth2/token",
                         {"grant_type": "client_credentials", "client_id": CLE, "client_secret": SECRET})
    assert SECRET not in t.text


# ── §5. « Continuer sans org » après un test échoué : les identifiants enregistrés s'effacent ──

def test_effacer_l_org_oauth_retire_identifiants_et_url(client, db_session, projet):
    """Sans cela, un projet « sans org » garderait la clé et le secret d'un essai raté, et
    l'état des lieux tenterait l'org B avec eux (rapport OAuth My Domain, §2)."""
    from app.models.project_credential import ProjectCredential
    client.put(URL.format(pid=projet.id), json={
        "sf_instance_url": DEVELOP, "sf_consumer_key": CLE, "sf_consumer_secret": SECRET})
    r = client.put(URL.format(pid=projet.id), json={"sf_oauth_effacer": True})
    assert r.status_code == 200, r.text
    db_session.expire_all()
    restants = db_session.query(ProjectCredential).filter(
        ProjectCredential.project_id == projet.id,
        ProjectCredential.credential_type == CredentialType.SALESFORCE_TOKEN).count()
    assert restants == 0
    corps = client.get(URL.format(pid=projet.id)).json()
    assert corps["sf_instance_url"] == "" and corps["sf_auth_method"] is None
    assert corps["sf_connected"] is False


def test_controle_sans_le_drapeau_rien_n_est_efface(client, db_session, projet):
    client.put(URL.format(pid=projet.id), json={
        "sf_instance_url": DEVELOP, "sf_consumer_key": CLE, "sf_consumer_secret": SECRET})
    client.put(URL.format(pid=projet.id), json={"sf_consumer_key": CLE, "sf_consumer_secret": ""})
    corps = client.get(URL.format(pid=projet.id)).json()
    assert corps["sf_consumer_secret_saved"] is True and corps["sf_instance_url"] == DEVELOP
