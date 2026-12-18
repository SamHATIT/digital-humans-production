"""Version Salesforce de référence (mission plateforme Fontanel, §5).

Décision de Sam (16/12/2026, 15 h 08) : « la plateforme prend l'environnement du client s'il
connecte une sandbox, sinon elle prend la dernière version ; c'est du SaaS, les clients ne peuvent
pas rester sur une ancienne ». Pas d'alerte.

Règle :
1. le projet a une org connectée (`projects.sf_connected`) → la version d'API la plus récente que
   l'org accepte : `apiVersion` de `sf org display` sur l'alias du projet
   (`SalesforceConfig.from_project`, le service de connexion existant) ;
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


def lire_version_org(projet) -> str:
    """Version d'API la plus récente acceptée par l'org du projet (`sf org display`)."""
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
