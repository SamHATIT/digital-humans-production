"""Version Salesforce de référence (mission plateforme Fontanel, §5).

Décision de Sam (16/12/2026, 15 h 08) : « la plateforme prend l'environnement du client s'il
connecte une sandbox, sinon elle prend la dernière version ; c'est du SaaS, les clients ne peuvent
pas rester sur une ancienne ». Pas d'alerte.

Règle :
1. le projet a une org connectée (`projects.sf_connected`) → la version d'API la plus récente que
   l'org accepte, lue par le chemin qui l'a connectée (mission du 18/12/2026, 18 h 21) :
   `apiVersion` de `sf org display` sur l'utilisateur du projet si l'org est authentifiée dans
   `sf` ; sinon `GET {instance}/services/data/` avec l'identifiant stocké (jeton d'accès du wizard,
   ou Connected App → `client_credentials`) ; aucun des deux → erreur nommée ;
2. sinon → la dernière release du référentiel du coffre (`app/data/referentiel_sf.json`,
   `version_coffre.releases`), convertie par la règle ci-dessous.

Avant : `config/platform_state.yaml` portait `Summer 26` / `67.0` en dur (mis à jour le 13/07) ;
un fichier illisible coupait l'injection sans rien dire, et le BUILD (`sf_admin_service`) se
rabattait sur 67.0. Désormais une source illisible lève `VersionDeReferenceIntrouvable` (règle 6).

Règle nom de release → version d'API, sans table à maintenir : trois releases par an ; la release
d'hiver d'une année AA ouvre le cycle (« Winter '27 » sort à l'automne 2026).
API = 3 × AA + {Winter : −13, Spring : −12, Summer : −11}. Éprouvée sur les 39 paires de la fiche
du coffre `apex-dev-previous-versions-pdfs` (API 30.0 Spring '14 → 68.0 Winter '27).

Mission versions d'API (18/12/2026, décision de Sam à 10 h 05) : c'est la SEULE source des
versions de travail (BUILD, déploiement, état des lieux, prompts). Points d'entrée :
`version_de_l_execution`, `version_du_projet`, `version_api` (exécution, sinon projet, sinon
coffre) et `version_du_coffre` (appelant sans contexte, explicitement). L'état des lieux (as-is)
de Marcus, première connexion à l'org, mémorise la version lue (`memoriser_version_org`) ; le
BUILD et le déploiement s'en servent ensuite (même processus, une heure : `TTL_ORG_S`).
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
import time
from dataclasses import dataclass
from typing import Callable, Optional

logger = logging.getLogger(__name__)

DECALAGE = {"Winter": -13, "Spring": -12, "Summer": -11}
SAISONS = {v: k for k, v in DECALAGE.items()}
MOTIF_RELEASE = re.compile(r"^(Winter|Spring|Summer) '(\d{2})$")

#: Durée de vie de la version lue sur l'org d'un projet (une lecture `sf org display` par heure).
TTL_ORG_S = 3600

#: Fenêtre de support garanti d'une version d'API : « au moins trois ans à partir de la première
#: release » (coffre : `api-end-of-life`, `api-metadata--meta-api-eol`), soit 9 releases (3 par an).
#: Une version plus ancienne que la version de référence moins 9 est signalée comme ancienne.
RELEASES_SUPPORT_GARANTI = 9


class ReleaseInconnue(ValueError):
    """Nom de release hors de la forme « Winter|Spring|Summer 'AA »."""


class VersionDeReferenceIntrouvable(RuntimeError):
    """Ni l'org du projet ni le référentiel du coffre ne donnent une version : rien n'est deviné."""


@dataclass(frozen=True)
class VersionReference:
    release: str
    api_version: str
    #: « org » (org connectée au projet) ou « coffre » (dernière release du référentiel).
    source: str


def version_api_de_release(release: str) -> str:
    m = MOTIF_RELEASE.match((release or "").strip())
    if not m:
        raise ReleaseInconnue(f"release Salesforce illisible : {release!r} (attendu « Winter '27 »)")
    return f"{3 * int(m.group(2)) + DECALAGE[m.group(1)]}.0"


def release_de_version_api(api_version) -> str:
    try:
        n = int(float(str(api_version)))
    except (TypeError, ValueError):
        raise ReleaseInconnue(f"version d'API illisible : {api_version!r}") from None
    # n = 3 × AA + d, d ∈ {−13, −12, −11} : AA = (n + 13) // 3, d = n − 3 × AA.
    annee = (n + 13) // 3
    return f"{SAISONS[n - 3 * annee]} '{annee:02d}"


def derniere_release_du_coffre() -> str:
    from app.services import referentiel_sf
    try:
        brut = referentiel_sf._brut()
        releases = brut["version_coffre"]["releases"]
        if not releases:
            raise ValueError("version_coffre.releases est vide")
        return max(releases, key=lambda r: float(version_api_de_release(r)))
    except (referentiel_sf.ReferentielIntrouvable, OSError, ValueError, KeyError, TypeError) as e:
        raise VersionDeReferenceIntrouvable(
            f"version Salesforce de référence introuvable : référentiel du coffre "
            f"{referentiel_sf.FICHIER} absent ou illisible ({type(e).__name__}: {e})"
        ) from e


#: Libellé des jetons d'accès écrits par le wizard (`PUT /wizard/{id}/step/4`). C'est le seul
#: discriminant stocké entre un jeton d'accès et une Connected App, dont le libellé est la clé
#: client (`PUT /projects/{id}/settings`) : même type `SALESFORCE_TOKEN`, même colonne.
LIBELLE_JETON_D_ACCES = "Salesforce Access Token"


class UrlMyDomainRequise(ValueError):
    """L'URL de l'org n'est pas son My Domain : rien n'est deviné, l'erreur dit quoi saisir."""


class JetonOAuthRefuse(RuntimeError):
    """Salesforce a refusé le jeton `client_credentials` ; le message ne porte aucun secret."""


_LIGHTNING = ".lightning.force.com"
_MY_DOMAIN = ".my.salesforce.com"


def url_d_authentification(instance_url: str) -> str:
    """Serveur d'authentification d'une org : son My Domain (mission du 19/12/2026, 14 h 01).

    Le jeton du Client Credentials Flow se demande en `POST https://<My Domain>/services/oauth2/token`
    (documentation Salesforce) ; login.salesforce.com et test.salesforce.com ne conviennent pas à
    ce flux. Règle unique, partagée par la connexion OAuth (`POST /projects/{id}/test-salesforce`),
    la lecture de version et l'état des lieux :

    - `https://<x>.my.salesforce.com` (y compris `.develop.`, `.sandbox.`, `.scratch.`) → son
      origine (schéma + hôte), sans le chemin éventuellement copié depuis la barre d'adresse ;
    - `https://<x>.lightning.force.com` (adresse de Lightning Experience) → `UrlMyDomainRequise`
      qui nomme l'URL My Domain probable : l'utilisateur la vérifie dans Setup → My Domain ;
    - toute autre URL Salesforce (`naXX.salesforce.com`, `login.salesforce.com`…) →
      `UrlMyDomainRequise` ;
    - une URL hors Salesforce est rendue telle quelle : c'est `url_guard.valider_url_salesforce`,
      appelé par chaque appelant avant tout envoi, qui la refuse (SEC-09).
    """
    from urllib.parse import urlparse
    brut = (instance_url or "").strip()
    decoupee = urlparse(brut)
    hote = (decoupee.hostname or "").lower()
    if hote.endswith(_MY_DOMAIN) and len(hote) > len(_MY_DOMAIN):
        return f"{decoupee.scheme}://{decoupee.netloc.lower()}"
    if hote.endswith(_LIGHTNING) and len(hote) > len(_LIGHTNING):
        probable = f"https://{hote[:-len(_LIGHTNING)]}{_MY_DOMAIN}"
        raise UrlMyDomainRequise(
            f"URL My Domain requise : {decoupee.scheme}://{hote} est l'adresse de Lightning "
            f"Experience, pas celle de l'authentification. Indiquez l'URL My Domain de votre org "
            f"(Setup → My Domain) ; elle est probablement {probable}")
    if hote == "salesforce.com" or hote.endswith(".salesforce.com") or hote.endswith(".force.com"):
        raise UrlMyDomainRequise(
            f"URL My Domain requise : {hote} n'est pas l'URL My Domain d'une org. Indiquez l'URL "
            f"My Domain de votre org (Setup → My Domain), de la forme "
            f"https://<votre-domaine>.my.salesforce.com")
    return f"{decoupee.scheme}://{decoupee.netloc.lower()}" if hote else brut


def message_refus_jeton(statut: int, corps, masquer=()) -> str:
    """Message clair d'un refus du jeton `client_credentials`, sans aucun secret. `corps` : la
    réponse JSON de Salesforce (`error`, `error_description`) ou n'importe quoi d'autre."""
    corps = corps if isinstance(corps, dict) else {}
    code = str(corps.get("error") or "")[:60]
    description = str(corps.get("error_description") or "")[:200]
    d = description.lower()
    if "no client credentials user enabled" in d:
        conseil = ("dans l'External Client App (ou la Connected App), Policies → OAuth Policies : "
                   "cochez « Enable Client Credentials Flow » et désignez un utilisateur « Run As »")
    elif "not supported on this domain" in d:
        conseil = "l'URL de l'org doit être son URL My Domain (Setup → My Domain)"
    elif "invalid client credentials" in d or code == "invalid_client":
        conseil = "la clé client (Consumer Key) ou le secret client (Consumer Secret) est incorrect"
    elif "client identifier invalid" in d or code == "invalid_client_id":
        conseil = ("cette org ne connaît pas la clé client (Consumer Key) : vérifiez-la ; une "
                   "application tout juste créée peut demander quelques minutes")
    else:
        conseil = "vérifiez la configuration OAuth de l'application dans l'org"
    detail = " : ".join(x for x in (code, description) if x) or "réponse sans détail"
    message = f"Salesforce a refusé le jeton OAuth (HTTP {statut}, {detail}) — {conseil}."
    for secret in masquer:
        if secret:
            message = message.replace(secret, "***")
    return message


def _jeton_client_credentials(client, auth_url: str, cle: str, secret: str) -> str:
    r = client.post(f"{auth_url}/services/oauth2/token",
                    data={"grant_type": "client_credentials", "client_id": cle,
                          "client_secret": secret},
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
    if r.status_code != 200:
        try:
            corps = r.json()
        except Exception:  # noqa: BLE001 — corps non JSON : le statut suffit
            corps = {}
        raise JetonOAuthRefuse(message_refus_jeton(r.status_code, corps, masquer=(cle, secret)))
    jeton = (r.json() or {}).get("access_token")
    if not jeton:
        raise JetonOAuthRefuse("jeton OAuth (client_credentials) : réponse sans access_token")
    return jeton


def jeton_frais_connected_app(instance_url: str, cle: str, secret: str) -> tuple:
    """(URL My Domain, jeton d'accès frais) d'une org connectée par Connected App (chemin B).
    Destination bornée par `url_guard` avant tout envoi."""
    auth_url = url_d_authentification(instance_url)
    _valider_destination(auth_url)
    with _client_http() as client:
        return auth_url, _jeton_client_credentials(client, auth_url, cle, secret)


def nature_de_l_identifiant(projet) -> tuple:
    """Comment l'org du projet a été connectée, d'après l'identifiant stocké :
    `("connected_app", (clé, secret))` (chemin B), `("jeton_d_acces", None)` (chemin C, wizard),
    ou `(None, None)` (aucun identifiant). Le libellé est le seul discriminant stocké."""
    identifiant = _identifiant_stocke(projet)
    if identifiant is None or not identifiant[1]:
        return None, None
    libelle, valeur = identifiant
    if libelle == LIBELLE_JETON_D_ACCES:
        return "jeton_d_acces", None
    if not libelle:
        return None, None
    return "connected_app", (libelle, valeur)


def _lire_par_cli(projet) -> str:
    """`apiVersion` de `sf org display` sur l'utilisateur du projet (org authentifiée dans `sf`)."""
    from app.salesforce_config import SalesforceConfig
    cfg = SalesforceConfig.from_project(projet)
    cfg.require("org_alias")
    r = subprocess.run(["sf", "org", "display", "--target-org", cfg.org_alias, "--json"],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError(f"sf org display a échoué ({r.returncode}) : {(r.stderr or r.stdout)[:200]}")
    version = (json.loads(r.stdout).get("result") or {}).get("apiVersion")
    if not version:
        raise RuntimeError("sf org display ne donne pas apiVersion")
    return f"{float(version):.1f}"


def _identifiant_stocke(projet) -> Optional[tuple]:
    """(libellé, valeur déchiffrée) de l'identifiant Salesforce du projet, ou None."""
    from app.database import SessionLocal
    from app.models.project_credential import CredentialType, ProjectCredential
    from app.utils.encryption import decrypt_credential
    db = SessionLocal()
    try:
        cred = db.query(ProjectCredential).filter(
            ProjectCredential.project_id == getattr(projet, "id", None),
            ProjectCredential.credential_type == CredentialType.SALESFORCE_TOKEN,
        ).first()
        if cred is None:
            return None
        return cred.label, decrypt_credential(cred.encrypted_value)
    finally:
        db.close()


def _client_http():
    import httpx
    return httpx.Client(timeout=30.0, follow_redirects=False)


def _valider_destination(url: str) -> str:
    # SEC-09 : l'URL d'instance vient du client et reçoit un bearer ; bornée avant tout envoi, au
    # My Domain d'une org Salesforce (mission du 19/12/2026).
    from app.utils.url_guard import valider_url_salesforce
    return valider_url_salesforce(url)


def _lire_par_rest(projet) -> str:
    """Version la plus récente servie par l'instance (`GET {instance}/services/data/`), avec
    l'identifiant stocké : jeton d'accès (wizard) tel quel, ou Connected App → jeton frais par
    `client_credentials`, comme à la connexion. Les secrets ne figurent dans aucun message."""
    instance = (getattr(projet, "sf_instance_url", None) or "").strip().rstrip("/")
    if not instance:
        raise RuntimeError("le projet n'a pas d'URL d'instance (sf_instance_url)")
    instance = url_d_authentification(instance)
    identifiant = _identifiant_stocke(projet)
    if identifiant is None:
        raise RuntimeError("aucun identifiant Salesforce stocké pour le projet (jeton ou Connected App)")
    libelle, valeur = identifiant
    if not valeur:
        raise RuntimeError("identifiant Salesforce stocké vide")
    _valider_destination(instance)
    with _client_http() as client:
        if libelle == LIBELLE_JETON_D_ACCES:
            jeton = valeur
        else:
            if not libelle:
                raise RuntimeError("Connected App stockée sans clé client (libellé vide)")
            jeton = _jeton_client_credentials(client, instance, libelle, valeur)
        r = client.get(f"{instance}/services/data/", headers={"Authorization": f"Bearer {jeton}"})
        if r.status_code != 200:
            raise RuntimeError(f"GET /services/data/ refusé : HTTP {r.status_code}")
        try:
            plus_recente = max(float(v["version"]) for v in r.json())
        except (ValueError, KeyError, TypeError) as e:
            raise RuntimeError(f"GET /services/data/ : liste de versions illisible ({type(e).__name__})") from None
    return f"{plus_recente:.1f}"


def lire_version_org(projet) -> str:
    """Version d'API la plus récente acceptée par l'org connectée du projet, lue par le chemin qui
    l'a connectée (mission du 18/12/2026, 18 h 21) : CLI `sf` si le projet a un utilisateur
    authentifié dans `sf` ; sinon REST avec l'identifiant stocké. Aucun des deux → RuntimeError
    portant les deux motifs (`version_de_reference` la nomme `VersionDeReferenceIntrouvable`) :
    pas de repli sur le coffre pour une org connectée."""
    motifs = []
    if getattr(projet, "sf_username", None) or getattr(projet, "sf_org_id", None):
        try:
            return _lire_par_cli(projet)
        except Exception as e:  # noqa: BLE001 — le motif est rendu, pas avalé
            motifs.append(f"CLI sf org display : {type(e).__name__}: {e}")
    else:
        motifs.append("CLI sf : pas d'utilisateur Salesforce sur le projet")
    try:
        version = _lire_par_rest(projet)
    except Exception as e:  # noqa: BLE001
        motifs.append(f"REST : {type(e).__name__}: {e}")
        raise RuntimeError(" ; ".join(motifs)) from e
    if motifs:
        logger.info("[version_salesforce] projet %s : version lue par REST (%s)",
                    getattr(projet, "id", "?"), motifs[0])
    return version


_cache_org: dict = {}


def oublier() -> None:
    """Oublie les versions d'org mémorisées (tests, reconnexion d'une org)."""
    _cache_org.clear()


def memoriser_version_org(projet, api_version) -> VersionReference:
    """Mémorise la version d'API lue sur l'org d'un projet par un autre lecteur de `sf org display`.

    Mission versions d'API (18/12/2026) : l'état des lieux (as-is) de Marcus lit déjà
    `sf org display` pour ses métadonnées ; sa version d'org est mémorisée ici, pour que le BUILD
    et le déploiement de la même exécution s'en servent sans relire l'org (une heure, `TTL_ORG_S`).
    Version illisible → `VersionDeReferenceIntrouvable` (rien n'est deviné)."""
    cle = getattr(projet, "id", None)
    try:
        api = f"{float(api_version):.1f}"
        ref = VersionReference(release_de_version_api(api), api, "org")
    except (TypeError, ValueError) as e:
        raise VersionDeReferenceIntrouvable(
            f"projet {cle} : version d'API de l'org illisible ({api_version!r}) — aucune version "
            f"n'est devinée") from e
    _cache_org[cle] = (time.monotonic(), ref)
    return ref


def version_de_reference(projet=None, lecteur_org: Optional[Callable] = None) -> VersionReference:
    """La version de référence pour un projet (ou sans projet : celle du coffre)."""
    if projet is not None and getattr(projet, "sf_connected", False):
        lecteur = lecteur_org or lire_version_org
        cle = getattr(projet, "id", None)
        memo = _cache_org.get(cle)
        if memo and time.monotonic() - memo[0] < TTL_ORG_S and lecteur_org is None:
            return memo[1]
        try:
            api = f"{float(lecteur(projet)):.1f}"
            ref = VersionReference(release_de_version_api(api), api, "org")
        except Exception as e:
            raise VersionDeReferenceIntrouvable(
                f"projet {cle} : org Salesforce connectée mais sa version d'API est illisible "
                f"({type(e).__name__}: {e}) — aucune version n'est devinée"
            ) from e
        _cache_org[cle] = (time.monotonic(), ref)
        return ref
    return version_du_coffre()


def version_du_coffre() -> VersionReference:
    """La dernière release du référentiel du coffre. À appeler explicitement par un appelant qui
    n'a ni exécution ni projet (mission versions d'API, 18/12/2026 : plus de valeur en dur)."""
    release = derniere_release_du_coffre()
    return VersionReference(release, version_api_de_release(release), "coffre")


def _identifiant(valeur) -> Optional[int]:
    """`200`, `"200"` → 200 ; `None`, `0`, `"0"`, `""` → None (les rôles passent l'id en texte)."""
    try:
        n = int(valeur)
    except (TypeError, ValueError):
        return None
    return n or None


def _projet_par_id(project_id: Optional[int]):
    if not project_id:
        return None
    from app.database import SessionLocal
    from app.models.project import Project
    db = SessionLocal()
    try:
        projet = db.query(Project).filter(Project.id == project_id).first()
        if projet is not None:
            db.expunge(projet)
        return projet
    finally:
        db.close()


def _projet_de_l_execution(execution_id: Optional[int]):
    if not execution_id:
        return None
    from app.database import SessionLocal
    from app.models.execution import Execution
    from app.models.project import Project
    db = SessionLocal()
    try:
        ex = db.query(Execution).filter(Execution.id == execution_id).first()
        if not ex or not ex.project_id:
            return None
        projet = db.query(Project).filter(Project.id == ex.project_id).first()
        if projet is not None:
            db.expunge(projet)
        return projet
    finally:
        db.close()


def version_de_l_execution(execution_id: Optional[int]) -> VersionReference:
    """Version de référence pour une exécution (son projet), ou celle du coffre sans exécution."""
    return version_de_reference(_projet_de_l_execution(_identifiant(execution_id)))


def version_du_projet(project_id: Optional[int]) -> VersionReference:
    """Version de référence pour un projet (son org connectée), ou celle du coffre sans projet."""
    return version_de_reference(_projet_par_id(_identifiant(project_id)))


def version_api(execution_id=None, project_id=None) -> str:
    """La version d'API de travail : celle de l'exécution, sinon du projet, sinon (aucun des deux)
    la dernière release du coffre."""
    if _identifiant(execution_id):
        return version_de_l_execution(execution_id).api_version
    if _identifiant(project_id):
        return version_du_projet(project_id).api_version
    logger.info("[version_salesforce] ni exécution ni projet : dernière release du coffre")
    return version_du_coffre().api_version
