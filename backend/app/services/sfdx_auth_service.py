"""
SFDX Authentication Service
Uses SFDX CLI for Salesforce authentication
"""
import subprocess
import json
import logging
import os
import re

logger = logging.getLogger(__name__)

# Mission parcours org (19/12/2026), §4 : sans ces variables, le CLI écrit sur stderr un
# avertissement de mise à jour (« Warning: @salesforce/cli update available… ») que
# l'utilisateur voyait à la place de la cause. Variables vérifiées par la mission OAuth My Domain.
ENV_CLI_SANS_MISE_A_JOUR = {"SF_DISABLE_AUTOUPDATE": "true", "SF_SKIP_NEW_VERSION_CHECK": "true"}

MESSAGE_NON_CONNECTE = ("Cet utilisateur n'est pas connecté au CLI Salesforce du serveur. "
                        "Utilisez plutôt la méthode OAuth.")
_CODES_NON_CONNECTE = {"NamedOrgNotFoundError", "NoAuthInfoFound", "NoOrgFound",
                       "NamedOrgNotFound"}


def _env_cli() -> dict:
    return {**os.environ, **ENV_CLI_SANS_MISE_A_JOUR}


def _sans_avertissements(texte: str) -> str:
    """Retire les lignes d'avertissement du CLI (mise à jour, dépréciation) d'un stderr."""
    lignes = [l.strip(" ›\t") for l in (texte or "").splitlines()]
    return " ".join(l for l in lignes if l and not re.match(r"(?i)warning\b", l)).strip()


def message_erreur_cli(rc: int, stdout: str, stderr: str) -> str:
    """Message réel d'un échec du CLI : la sortie `--json` (stdout), sinon stderr sans les
    avertissements, sinon un échec nommé avec le code de sortie — jamais une chaîne vide."""
    try:
        data = json.loads(stdout or "")
    except (json.JSONDecodeError, TypeError):
        data = None
    if isinstance(data, dict) and data.get("message"):
        code = data.get("code") or data.get("name") or ""
        brut = data["message"]
        if code in _CODES_NON_CONNECTE or "No authorization information found" in brut:
            return MESSAGE_NON_CONNECTE
        msg = re.sub(r"^Parsing --[\w-]+\s*", "", brut.strip())
        msg = re.sub(r"\s*See more help with --help\s*$", "", msg)
        msg = " ".join(msg.split())
        return f"Le CLI Salesforce a refusé ({code}) : {msg}" if code else f"Le CLI Salesforce a refusé : {msg}"
    reste = _sans_avertissements(stderr)
    if reste:
        return f"Le CLI Salesforce a échoué : {reste}"
    return f"Le CLI Salesforce a échoué (code de sortie {rc}), sans message."


class SFDXAuthService:
    """Service to get Salesforce access tokens via SFDX CLI"""
    
    @staticmethod
    def get_access_token(alias_or_username: str) -> dict:
        """
        Get access token for a Salesforce org using SFDX
        
        Args:
            alias_or_username: SFDX alias or Salesforce username
            
        Returns:
            dict with access_token, instance_url, username, org_id
        """
        try:
            result = subprocess.run(
                ["sfdx", "force:org:display", "--target-org", alias_or_username, "--json"],
                capture_output=True,
                text=True,
                timeout=30,
                env=_env_cli(),
            )

            if result.returncode != 0:
                message = message_erreur_cli(result.returncode, result.stdout, result.stderr)
                logger.error("SFDX error (code %s) : %s", result.returncode, message)
                return {"error": message}

            data = json.loads(result.stdout)
            
            if data.get("status") == 0:
                org_info = data.get("result", {})
                return {
                    "success": True,
                    "access_token": org_info.get("accessToken"),
                    "instance_url": org_info.get("instanceUrl"),
                    "username": org_info.get("username"),
                    "org_id": org_info.get("id"),
                }
            else:
                return {"error": data.get("message", "Unknown SFDX error")}
                
        except FileNotFoundError:
            return {"error": "Le CLI Salesforce n'est pas installé sur le serveur. Utilisez plutôt la méthode OAuth."}
        except subprocess.TimeoutExpired:
            return {"error": "SFDX command timed out"}
        except json.JSONDecodeError as e:
            return {"error": f"Invalid JSON from SFDX: {e}"}
        except Exception as e:
            logger.exception("SFDX auth error")
            return {"error": str(e)}
    
    @staticmethod
    def list_authenticated_orgs() -> list:
        """List all authenticated Salesforce orgs"""
        try:
            result = subprocess.run(
                ["sfdx", "auth:list", "--json"],
                capture_output=True,
                text=True,
                timeout=30
            )
            
            if result.returncode == 0:
                data = json.loads(result.stdout)
                return data.get("result", [])
            return []
        except Exception:
            logger.exception("Failed to list SFDX orgs")
            return []
    
    @staticmethod
    def test_connection(alias_or_username: str) -> dict:
        """Test if we can connect to a Salesforce org"""
        auth = SFDXAuthService.get_access_token(alias_or_username)
        
        if auth.get("error"):
            return {"success": False, "message": auth["error"]}
        
        if auth.get("access_token"):
            return {
                "success": True,
                "message": f"Connected to {auth.get('username')}",
                "org_id": auth.get("org_id"),
                "instance_url": auth.get("instance_url")
            }
        
        return {"success": False, "message": "Could not get access token"}


# Singleton instance
sfdx_auth = SFDXAuthService()
