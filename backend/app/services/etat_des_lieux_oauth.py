"""État des lieux d'une org connectée par OAuth (chemin B) — mission du 19/12/2026, 14 h 01.

Une org connectée par la modale Paramètres en « OAuth » (Connected App / External Client App,
Client Credentials Flow, utilisateur « Run As ») n'est pas authentifiée dans le CLI `sf` du
serveur : le projet ne stocke que la clé et le secret de l'application. Les lectures de l'état des
lieux passent toutes par `sf` (org, types de métadonnées, objets, paquets, limites, describe).

Décision de Sam (proposition 1 du rapport du 18/12, approuvée) : au moment de l'état des lieux,
1. un jeton frais par `client_credentials`, demandé au My Domain de l'org ;
2. `sf org login access-token --instance-url <My Domain> --alias dh-asis-<projet>-<exécution>
   --no-prompt`, le jeton passé par la variable d'environnement `SF_ACCESS_TOKEN` (syntaxe lue
   dans `sf org login access-token --help`, @salesforce/cli 2.113.6) — jamais dans les arguments
   ni dans les journaux ;
3. les lectures sur cet alias ;
4. **dans tous les cas** `sf org logout --target-org <alias> --no-prompt` (bloc `finally`, y
   compris sur erreur ou annulation).

Cloisonnement (décision prise seul, notée au rapport) : le CLI tourne avec un `HOME` temporaire
propre à cet état des lieux. Le trousseau `sf` du serveur (orgs déjà authentifiées à la main par
l'opérateur) n'est ni lu ni écrit : un utilisateur « Run As » qui serait aussi authentifié sur le
serveur ne serait ni écrasé par le login ni effacé par le logout. Le répertoire est supprimé à la
fin, avec le fichier d'authentification qu'il contient, même si le logout a échoué.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import tempfile
from contextlib import asynccontextmanager
from typing import Awaitable, Callable

from app.services import version_salesforce as vs
from app.utils.url_guard import DestinationInterdite

logger = logging.getLogger(__name__)

#: Délai des commandes de connexion et de déconnexion du CLI.
DELAI_SF_S = 60


class EtatDesLieuxOAuthRefuse(RuntimeError):
    """Échec nommé de la mise en place de l'accès `sf` d'une org B. `code` préfixe l'erreur rendue
    par l'état des lieux ; le message ne porte aucun secret."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


def alias_de_l_etat_des_lieux(projet, execution_id) -> str:
    return f"dh-asis-{getattr(projet, 'id', 'x')}-{execution_id}"


def _env_isole(home: str) -> dict:
    """Environnement du CLI : `HOME` temporaire, aucune mise à jour ni télémétrie, aucun jeton
    hérité."""
    env = dict(os.environ)
    env.pop("SF_ACCESS_TOKEN", None)
    env.update({
        "HOME": home,
        "SF_DISABLE_AUTOUPDATE": "true",
        "SF_SKIP_NEW_VERSION_CHECK": "true",
        "SF_DISABLE_TELEMETRY": "true",
    })
    return env


def _masquer(texte: str, *secrets) -> str:
    texte = (texte or "")[:300]
    for secret in secrets:
        if secret:
            texte = texte.replace(secret, "***")
    return texte


@asynccontextmanager
async def session_sf_oauth(projet, execution_id, identifiant: tuple,
                           run: Callable[..., Awaitable]):
    """Ouvre un accès `sf` temporaire à l'org B du projet et rend `(alias, env)` : chaque lecture
    passe `--target-org alias` et `env=env`. `run(args, timeout=, env=)` lance le CLI
    (`PMOrchestratorServiceV2._run_sfdx_async`). Le logout et la suppression du `HOME` temporaire
    ont lieu quoi qu'il arrive une fois le login tenté."""
    cle, secret = identifiant
    try:
        instance, jeton = await asyncio.to_thread(
            vs.jeton_frais_connected_app, getattr(projet, "sf_instance_url", None), cle, secret)
    except vs.UrlMyDomainRequise as e:
        raise EtatDesLieuxOAuthRefuse("org_oauth_url_my_domain_requise", str(e)) from None
    except vs.JetonOAuthRefuse as e:
        raise EtatDesLieuxOAuthRefuse("org_oauth_jeton_refuse", _masquer(str(e), cle, secret)) from None
    except DestinationInterdite as e:
        raise EtatDesLieuxOAuthRefuse("org_oauth_destination_refusee", str(e)) from None

    alias = alias_de_l_etat_des_lieux(projet, execution_id)
    home = tempfile.mkdtemp(prefix="dh-asis-")
    env = _env_isole(home)
    try:
        login_cmd = ["sf", "org", "login", "access-token", "--instance-url", instance,
                     "--alias", alias, "--no-prompt", "--json"]
        r = await run(login_cmd, timeout=DELAI_SF_S, env={**env, "SF_ACCESS_TOKEN": jeton})
        if r.returncode != 0:
            raise EtatDesLieuxOAuthRefuse(
                "org_oauth_login_sf_refuse",
                f"sf org login access-token a échoué ({r.returncode}) : "
                f"{_masquer(r.stderr or r.stdout, jeton, secret, cle)}")
        logger.info("[Metadata] org OAuth du projet %s : accès sf temporaire ouvert (alias %s, %s)",
                    getattr(projet, "id", "?"), alias, instance)
        yield alias, env
    finally:
        await _deconnecter(run, alias, env, home)


async def _deconnecter(run, alias: str, env: dict, home: str) -> None:
    """`sf org logout` puis suppression du `HOME` temporaire. Le logout est protégé d'une seconde
    annulation (`shield`) ; la suppression du répertoire a lieu dans tous les cas."""
    logout_cmd = ["sf", "org", "logout", "--target-org", alias, "--no-prompt", "--json"]
    try:
        r = await asyncio.shield(asyncio.ensure_future(run(logout_cmd, timeout=DELAI_SF_S, env=env)))
        if r.returncode == 0:
            logger.info("[Metadata] accès sf temporaire fermé (alias %s)", alias)
        else:
            logger.warning("[Metadata] sf org logout (alias %s) : code %s — le HOME temporaire "
                           "est supprimé quand même", alias, r.returncode)
    except asyncio.CancelledError:
        logger.warning("[Metadata] annulation pendant sf org logout (alias %s) — le HOME "
                       "temporaire est supprimé", alias)
        raise
    except Exception as e:  # noqa: BLE001 — journalisé, la suppression suit
        logger.error("[Metadata] sf org logout (alias %s) a échoué : %s", alias, type(e).__name__)
    finally:
        shutil.rmtree(home, ignore_errors=True)
