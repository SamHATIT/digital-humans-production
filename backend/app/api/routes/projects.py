import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import Dict, List, Optional
from pydantic import BaseModel
from datetime import datetime
from app.database import get_db
from app.models.project import Project
from app.models.execution import Execution
from app.models.user import User
from app.utils.dependencies import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects", tags=["projects"])


# ---------------------------------------------------------------------------
# Credentials de projet — chemin unique (VAGUE 2 / LOT 2, kim:PROD-10)
#
# L'audit relevait « deux chemins d'ecriture incompatibles pour le secret
# Salesforce (routes/projects.py, wizard.py), et lecture sans dechiffrement ».
# `wizard.py` passait par `EnvironmentService`, qui chiffre en Fernet ; ce
# fichier ecrivait la valeur brute dans la meme colonne `encrypted_value`. La
# colonne contenait donc, selon l'ecran d'origine, du clair ou du chiffre — et
# la lecture, ici, ne dechiffrait pas.
#
# Ces trois helpers sont le chemin unique. Ils delegent a EnvironmentService,
# comme `wizard.py`, pour qu'il n'y ait plus qu'une seule facon d'ecrire et une
# seule facon de lire.
# ---------------------------------------------------------------------------

def _store_project_credential(
    db: Session,
    project_id: int,
    credential_type: "CredentialType",
    value: str,
    label: Optional[str] = None,
) -> None:
    """Ecrit un credential de projet, chiffre."""
    from app.services.environment_service import get_environment_service

    get_environment_service(db).store_credential(
        project_id, credential_type, value, label
    )


def _read_project_credential(
    db: Session, project_id: int, credential_type: "CredentialType"
) -> Optional[str]:
    """Lit un credential de projet, dechiffre.

    Une valeur illisible (mauvaise cle, ligne encore en clair) rend `None` et
    laisse une trace : l'appelant repond alors « credential manquant », ce qui
    est vrai de son point de vue, plutot que d'envoyer du Fernet a un tiers.
    """
    from app.services.environment_service import get_environment_service

    try:
        return get_environment_service(db).get_credential(project_id, credential_type)
    except Exception as exc:
        logger.error(
            "[projects] credential %s du projet %s illisible : %s. "
            "Verifier CREDENTIALS_ENCRYPTION_KEY, ou migrer les lignes encore "
            "en clair : python scripts/rotate_encryption_key.py "
            "--encrypt-plaintext --apply",
            getattr(credential_type, "value", credential_type),
            project_id,
            exc,
        )
        return None


def _read_salesforce_oauth_credentials(
    db: Session, project_id: int
) -> tuple[Optional[str], Optional[str]]:
    """(consumer_key, consumer_secret) — la cle est le `label`, jamais chiffree."""
    from app.models.project_credential import ProjectCredential, CredentialType

    cred = db.query(ProjectCredential).filter(
        ProjectCredential.project_id == project_id,
        ProjectCredential.credential_type == CredentialType.SALESFORCE_TOKEN,
    ).first()

    if not cred:
        return None, None

    return cred.label, _read_project_credential(
        db, project_id, CredentialType.SALESFORCE_TOKEN
    )

# Response schemas
class ProjectResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    status: Optional[str] = None
    salesforce_product: Optional[str] = None
    organization_type: Optional[str] = None

    current_sds_version: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    
    # Connection status
    sf_connected: Optional[bool] = False
    sf_instance_url: Optional[str] = None
    sf_username: Optional[str] = None
    git_connected: Optional[bool] = False
    git_repo_url: Optional[str] = None
    git_branch: Optional[str] = None
    
    class Config:
        from_attributes = True

class ExecutionSummary(BaseModel):
    id: int
    status: str
    progress: int
    created_at: datetime
    
    class Config:
        from_attributes = True

class ProjectDetailResponse(ProjectResponse):
    executions: List[ExecutionSummary] = []

# Transitions de statuts autorisées
VALID_TRANSITIONS = {
    "Draft": ["Ready"],
    "Ready": ["Active"],
    "Active": ["SDS Completed"],
    "SDS Completed": ["Building"],
    "Building": ["Deployed"],
}


@router.get("/{project_id}", response_model=ProjectDetailResponse)
def get_project(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> ProjectDetailResponse:
    """
    Get project details by ID with execution history.
    """
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found"
        )
    
    # Vérifier que l'utilisateur possède ce projet
    if project.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view this project"
        )
    
    # Get executions for this project
    executions = db.query(Execution).filter(
        Execution.project_id == project_id
    ).order_by(Execution.created_at.desc()).limit(10).all()
    
    return ProjectDetailResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        status=project.status,
        salesforce_product=project.salesforce_product,
        organization_type=project.organization_type,
        current_sds_version=project.current_sds_version,
        created_at=project.created_at,
        sf_connected=project.sf_connected or False,
        sf_instance_url=project.sf_instance_url,
        sf_username=project.sf_username,
        git_connected=project.git_connected or False,
        git_repo_url=project.git_repo_url,
        git_branch=project.git_branch,
        updated_at=project.updated_at,
        executions=[
            ExecutionSummary(
                id=e.id,
                status=e.status or "UNKNOWN",
                progress=e.progress or 0,
                created_at=e.created_at
            ) for e in executions
        ]
    )


@router.patch("/{project_id}/status")
def update_project_status(
    project_id: int,
    status_data: Dict[str, str],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Dict:
    """
    Met à jour le statut d'un projet avec validation des transitions.
    
    Workflow de statuts :
    Draft → Ready → Active → SDS Completed → Building → Deployed
    """
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found"
        )
    
    # Vérifier que l'utilisateur possède ce projet
    if project.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to update this project"
        )
    
    new_status = status_data.get("status")
    if not new_status:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Status is required"
        )
    
    # Valider la transition
    current_status = project.status or "Draft"
    valid_next_statuses = VALID_TRANSITIONS.get(current_status, [])
    
    if new_status not in valid_next_statuses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid status transition: {current_status} → {new_status}. Valid transitions: {', '.join(valid_next_statuses)}"
        )
    
    # Mettre à jour le statut
    project.status = new_status
    db.commit()
    db.refresh(project)
    
    return {
        "project_id": project_id,
        "status": new_status,
        "previous_status": current_status,
        "message": f"Project status updated to {new_status}"
    }




# ==================== PROJECT SETTINGS ====================

@router.get("/{project_id}/settings")
def get_project_settings(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Dict:
    """Get project settings (Git and Salesforce configuration)"""
    from app.models.project_credential import ProjectCredential, CredentialType
    
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    if project.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    # Get OAuth credentials if stored
    oauth_cred = db.query(ProjectCredential).filter(
        ProjectCredential.project_id == project_id,
        ProjectCredential.credential_type == CredentialType.SALESFORCE_TOKEN
    ).first()
    
    # Mission parcours org (19/12/2026), §3 : la méthode est celle des identifiants
    # enregistrés, connectés ou non. Avant, `sf_auth_method` n'était rendu que si
    # `sf_connected` : des identifiants OAuth enregistrés mais pas encore testés
    # rouvraient la fenêtre sur « SFDX CLI » (projet 141).
    # Le libellé est le seul discriminant stocké : « Salesforce Access Token » est le
    # jeton d'accès du wizard (chemin C), pas une Consumer Key — à reconnecter par OAuth.
    from app.services.version_salesforce import LIBELLE_JETON_D_ACCES
    jeton_wizard = bool(oauth_cred and oauth_cred.label == LIBELLE_JETON_D_ACCES)
    cle_client = oauth_cred.label if (oauth_cred and oauth_cred.label and not jeton_wizard) else ""
    # Le secret n'est jamais renvoyé : seulement le fait qu'il est enregistré.
    secret_enregistre = bool(cle_client and oauth_cred.encrypted_value)

    if cle_client or jeton_wizard:
        sf_auth_method = 'oauth'
    elif project.sf_username or project.sf_connected:
        sf_auth_method = 'sfdx'
    else:
        sf_auth_method = None

    return {
        "sf_instance_url": project.sf_instance_url or "",
        "sf_username": project.sf_username or "",
        "sf_consumer_key": cle_client,
        "sf_consumer_secret_saved": secret_enregistre,
        "sf_connected": project.sf_connected or False,
        "sf_connection_date": project.sf_connection_date.isoformat() if project.sf_connection_date else None,
        "sf_auth_method": sf_auth_method,
        "git_repo_url": project.git_repo_url or "",
        "git_branch": project.git_branch or "main",
        "git_connected": project.git_connected or False,
        "git_connection_date": project.git_connection_date.isoformat() if project.git_connection_date else None,
    }


@router.put("/{project_id}/settings")
def update_project_settings(
    project_id: int,
    settings: Dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Dict:
    """Update project settings"""
    from app.models.project_credential import ProjectCredential, CredentialType
    
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    if project.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    # Mission parcours org (19/12/2026), §5 : « Continuer sans org » après un test échoué à la
    # création du projet. Sans effacement, le projet « sans org » garderait la clé et le secret
    # de l'essai raté, et l'état des lieux tenterait l'org avec eux. Rien d'autre n'est lu.
    if settings.get("sf_oauth_effacer") is True:
        db.query(ProjectCredential).filter(
            ProjectCredential.project_id == project_id,
            ProjectCredential.credential_type == CredentialType.SALESFORCE_TOKEN,
        ).delete(synchronize_session=False)
        project.sf_instance_url = None
        project.sf_connected = False
        project.sf_connection_date = None
        db.commit()
        db.refresh(project)
        return {"success": True, "message": "Salesforce OAuth credentials removed"}

    # Update basic Salesforce settings
    if "sf_instance_url" in settings:
        project.sf_instance_url = settings["sf_instance_url"]
    if "sf_username" in settings:
        project.sf_username = settings["sf_username"]
    
    # Store OAuth credentials if provided.
    #
    # VAGUE 2 / LOT 2 (kim:PROD-10) — chemin d'ecriture unifie.
    # Ce bloc ecrivait le secret **en clair** dans `encrypted_value`, la ou
    # `wizard.py` passait par EnvironmentService et le chiffrait en Fernet.
    # Deux chemins, deux formats, une seule colonne : selon l'ecran utilise, la
    # meme ligne contenait un secret lisible ou un chiffre, et la lecture ne
    # savait pas lequel. Tout passe desormais par EnvironmentService.
    if settings.get("sf_consumer_key") or settings.get("sf_consumer_secret"):
        current_key, current_secret = _read_salesforce_oauth_credentials(db, project_id)
        new_key = settings.get("sf_consumer_key") or current_key
        new_secret = settings.get("sf_consumer_secret") or current_secret

        # `store_credential` remplace la ligne entiere : ne rien ecrire tant que
        # les deux moities ne sont pas connues, sinon modifier la seule cle
        # effacerait le secret.
        if new_key and new_secret:
            _store_project_credential(
                db, project_id, CredentialType.SALESFORCE_TOKEN, new_secret, new_key
            )

    # Update Git settings
    if "git_repo_url" in settings:
        project.git_repo_url = settings["git_repo_url"]
    if "git_branch" in settings:
        project.git_branch = settings["git_branch"]
    if settings.get("git_token"):
        # Meme colonne, meme defaut : ce chemin ecrivait des `ghp_...` en clair,
        # que `jordan_deploy_service` refuse desormais au deploiement
        # (cla:SEC-03, LOT-E bis). On chiffre a l'ecriture plutot que de
        # produire des lignes que l'aval rejettera.
        _store_project_credential(
            db,
            project_id,
            CredentialType.GIT_TOKEN,
            settings["git_token"],
            "Git Personal Access Token",
        )

    db.commit()
    db.refresh(project)
    
    return {"success": True, "message": "Settings updated successfully"}


async def _sonder_api_salesforce(client, api_url: str, access_token: str):
    """Sonde le jeton OAuth sur l'API REST de l'org, sans version figee.

    Mission versions d'API (18/12/2026) : la sonde appelait `/services/data/v59.0/`. Elle lit
    desormais la liste des versions que l'org sert (`/services/data/`) et sonde la plus recente.
    Rend `(ok, statut_http)`.
    """
    entetes = {"Authorization": f"Bearer {access_token}"}
    versions = await client.get(f"{api_url}/services/data/", headers=entetes, timeout=30.0)
    if versions.status_code != 200:
        return False, versions.status_code
    try:
        plus_recente = max(versions.json(), key=lambda v: float(v["version"]))["version"]
    except (ValueError, KeyError, TypeError):
        return False, versions.status_code
    sonde = await client.get(f"{api_url}/services/data/v{plus_recente}/", headers=entetes, timeout=30.0)
    return sonde.status_code == 200, sonde.status_code


async def _avertir_sur_l_org(client, api_url: str, access_token: str, langue: str) -> str:
    """29/12 (206) : Developer Edition ou sandbox, dit dès le test de connexion. Une lecture refusée n'annule pas la
    connexion : elle est journalisée, et l'état des lieux relira l'édition."""
    from app.services import inventaire_org, lecture_org
    try:
        entetes = {"Authorization": f"Bearer {access_token}"}
        versions = await client.get(f"{api_url}/services/data/", headers=entetes, timeout=30.0)
        v = max((x["version"] for x in versions.json()), key=float)
        r = await client.get(f"{api_url}/services/data/v{v}/query/", headers=entetes, timeout=30.0,
                             params={"q": lecture_org.REQUETE_ORGANISATION})
        r.raise_for_status()
        return inventaire_org.avertissement(lecture_org.decrire_organisation(r.json()), langue) or ""
    except Exception as e:  # noqa: BLE001 — information seulement
        logger.warning(f"[test-salesforce] édition de l'org non lue : {type(e).__name__}")
        return ""


@router.post("/{project_id}/test-salesforce")
async def test_salesforce_connection(
    project_id: int,
    body: Dict = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Dict:
    """Test Salesforce connection using SFDX or OAuth"""
    import httpx
    from app.services.sfdx_auth_service import sfdx_auth
    from app.models.project_credential import ProjectCredential, CredentialType
    
    body = body or {}

    # P0: offload sync DB lookup to a worker thread.
    project = await asyncio.to_thread(
        lambda: db.query(Project).filter(Project.id == project_id).first()
    )
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    if project.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    auth_method = body.get("auth_method", "sfdx")

    if auth_method == "sfdx":
        # Use SFDX CLI authentication
        username = project.sf_username
        if not username:
            return {"success": False, "message": "Please enter a Salesforce username"}

        result = await asyncio.to_thread(sfdx_auth.test_connection, username)

        if result.get("success"):
            def _persist_sfdx_result():
                project.sf_connected = True
                project.sf_connection_date = datetime.utcnow()
                if result.get("org_id"):
                    project.sf_org_id = result["org_id"]
                if result.get("instance_url"):
                    project.sf_instance_url = result["instance_url"]
                db.commit()
            await asyncio.to_thread(_persist_sfdx_result)
            return {"success": True, "message": f"Connected via SFDX to {username}"}
        else:
            return {
                "success": False,
                "message": result.get("message", "SFDX authentication failed. Run 'sfdx auth:web:login' on the server first.")
            }

    else:  # OAuth method
        instance_url = project.sf_instance_url

        # Get OAuth credentials.
        #
        # VAGUE 2 / LOT 2 (kim:PROD-10) — troisieme volet du defaut : la
        # lecture. `cred.encrypted_value` etait pris tel quel et envoye a
        # Salesforce comme `client_secret`. Sur une ligne ecrite par le wizard,
        # cela envoyait du Fernet ("Z0FBQUFB...") et l'authentification echouait
        # sans que le message le dise. On dechiffre.
        consumer_key, consumer_secret = await asyncio.to_thread(
            _read_salesforce_oauth_credentials, db, project_id
        )

        if not consumer_key or not consumer_secret:
            return {"success": False, "message": "Please enter Consumer Key and Consumer Secret"}
        
        if not instance_url:
            return {"success": False, "message": "Indiquez l'URL My Domain de votre org (Setup → My Domain)."}
        
        # Mission OAuth My Domain (19/12/2026, 14 h 01) : le jeton du Client Credentials Flow se
        # demande au My Domain de l'org (`POST https://<My Domain>/services/oauth2/token`) ; la
        # route l'envoyait a login/test.salesforce.com, qui ne sert pas ce flux. Regle partagee
        # avec la lecture de version et l'etat des lieux. SEC-09 (Ouvert 2 du 18/12) : la
        # destination passe par url_guard avant tout envoi. L'URL du jeton et l'URL d'instance
        # sont la meme origine (le My Domain) : un seul controle couvre les deux.
        from app.services.version_salesforce import (
            UrlMyDomainRequise, message_refus_jeton, url_d_authentification,
        )
        from app.utils.url_guard import DestinationInterdite, valider_url_salesforce
        try:
            api_url = url_d_authentification(instance_url)
            await asyncio.to_thread(valider_url_salesforce, api_url)
        except (UrlMyDomainRequise, DestinationInterdite) as e:
            return {"success": False, "message": str(e)}

        try:
            async with httpx.AsyncClient(follow_redirects=False) as client:
                # OAuth 2.0 Client Credentials Flow
                token_response = await client.post(
                    f"{api_url}/services/oauth2/token",
                    data={
                        "grant_type": "client_credentials",
                        "client_id": consumer_key,
                        "client_secret": consumer_secret,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    timeout=30.0
                )
                
                if token_response.status_code == 200:
                    token_data = token_response.json()
                    access_token = token_data.get("access_token")
                    
                    # Test the token
                    test_ok, test_status = await _sonder_api_salesforce(client, api_url, access_token)

                    if test_ok:
                        def _persist_oauth_ok():
                            project.sf_connected = True
                            project.sf_connection_date = datetime.utcnow()
                            db.commit()
                        await asyncio.to_thread(_persist_oauth_ok)
                        note = await _avertir_sur_l_org(client, api_url, access_token,
                                                        "en" if (getattr(project, "language", None) or "fr") == "en" else "fr")
                        return {"success": True, "message": "Connected via OAuth!" + (f" {note}" if note else ""),
                                "avertissement": note or None}
                    else:
                        return {"success": False, "message": f"API test failed: {test_status}"}
                else:
                    try:
                        error_data = token_response.json()
                    except Exception:  # noqa: BLE001 — corps non JSON : le statut suffit
                        error_data = {}
                    return {"success": False, "message": message_refus_jeton(
                        token_response.status_code, error_data,
                        masquer=(consumer_key, consumer_secret))}
                    
        except httpx.TimeoutException:
            return {"success": False, "message": "Connection timeout. Check instance URL."}
        except Exception as e:
            return {"success": False, "message": f"Connection error: {str(e)}"}


@router.post("/{project_id}/test-git")
async def test_git_connection(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Dict:
    """Test Git repository connection"""
    import httpx
    import re
    from app.models.project_credential import ProjectCredential, CredentialType
    
    # P0: sync DB lookups offloaded to worker thread.
    project = await asyncio.to_thread(
        lambda: db.query(Project).filter(Project.id == project_id).first()
    )
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    if project.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    repo_url = project.git_repo_url

    # VAGUE 2 / LOT 2 : meme correction que pour le secret Salesforce — la
    # valeur stockee est chiffree, elle ne peut pas partir telle quelle chez
    # GitHub.
    git_token = await asyncio.to_thread(
        _read_project_credential, db, project_id, CredentialType.GIT_TOKEN
    )
    
    if not repo_url:
        return {"success": False, "message": "Please enter a repository URL"}
    if not git_token:
        return {"success": False, "message": "Please enter a Personal Access Token"}
    
    try:
        match = re.match(r'https://github\.com/([^/]+)/([^/\.]+)', repo_url)
        if not match:
            return {"success": False, "message": "Only GitHub URLs are supported currently"}
        
        owner, repo = match.groups()
        
        async with httpx.AsyncClient() as client:
            headers = {
                "Authorization": f"Bearer {git_token}",
                "Accept": "application/vnd.github.v3+json"
            }
            response = await client.get(
                f"https://api.github.com/repos/{owner}/{repo}",
                headers=headers,
                timeout=30.0
            )
            
            if response.status_code == 200:
                repo_data = response.json()
                def _persist_git_ok():
                    project.git_connected = True
                    project.git_connection_date = datetime.utcnow()
                    db.commit()
                await asyncio.to_thread(_persist_git_ok)
                return {
                    "success": True,
                    "message": f"Connected to {repo_data['full_name']}",
                }
            elif response.status_code == 401:
                return {"success": False, "message": "Authentication failed. Check your token."}
            elif response.status_code == 404:
                return {"success": False, "message": "Repository not found. Check URL and permissions."}
            else:
                return {"success": False, "message": f"Connection failed: {response.status_code}"}
                
    except httpx.TimeoutException:
        return {"success": False, "message": "Connection timeout."}
    except Exception as e:
        return {"success": False, "message": f"Connection error: {str(e)}"}
