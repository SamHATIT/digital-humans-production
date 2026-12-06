"""API routes for SDS version management."""
from fastapi import APIRouter, Depends, HTTPException, status, Body
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy.orm import Session
from sqlalchemy import func as sa_func
from sqlalchemy import text as sa_text
from pathlib import Path
from pathlib import Path as _Path
import os
import sys
import logging

from app.config import settings
from app.database import get_db
from app.utils.dependencies import get_current_user, get_current_user_from_token_or_header
from app.utils.feature_access import ensure_feature
from app.models.user import User
from app.models.project import Project
from app.models.execution import Execution
from app.models.sds_version import SDSVersion
from app.schemas.sds_version import (
    SDSVersionResponse,
    SDSVersionList
)

logger = logging.getLogger(__name__)

# Build_sds path setup (extracted to public function in iter 7)
_REPO_ROOT = _Path(__file__).resolve().parents[4]
_TOOLS_PATH = str(_REPO_ROOT / "tools")
if _TOOLS_PATH not in sys.path:
    sys.path.insert(0, _TOOLS_PATH)
# SEC-06 / vague 0 (AS-02) : le repertoire etait code en dur sur le depot
# (`<repo>/outputs`). Il suit desormais `settings.OUTPUT_DIR`, que le
# bootstrap hermetique des tests pointe sur un tmp de session — sinon les
# snapshots d'une execution de tests s'ecrivent dans l'arbre de travail et
# se percutent entre eux (mesure du 16/09 : 409 au deuxieme run).
_OUTPUTS_DIR = Path(settings.OUTPUT_DIR)
_OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

# SEC-06 : espace de noms du verrou consultatif d'allocation de version.
_VERROU_SDS_VERSIONS = 6006

router = APIRouter(prefix="/api/projects", tags=["sds-versions"])


@router.get("/{project_id}/sds-versions", response_model=SDSVersionList)
def get_sds_versions(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get all SDS versions for a project."""
    # Verify project exists and belongs to user
    project = db.query(Project).filter(
        Project.id == project_id,
        Project.user_id == current_user.id
    ).first()
    
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    # Get versions
    versions = db.query(SDSVersion).filter(
        SDSVersion.project_id == project_id
    ).order_by(SDSVersion.version_number.desc()).all()
    
    # Build response with download URLs
    version_responses = []
    for v in versions:
        resp = SDSVersionResponse.model_validate(v)
        if v.file_path:
            resp.download_url = f"/api/projects/{project_id}/sds-versions/{v.version_number}/download"
        version_responses.append(resp)
    
    return SDSVersionList(
        versions=version_responses,
        current_version=project.current_sds_version or 1,
        total_count=len(versions)
    )


def _type_mime_sds(chemin: str) -> str:
    """Type annonce selon le fichier reellement servi.

    Depuis le 28/11 le livrable SDS est un PDF ; les versions anterieures sont
    des .docx. Annoncer du Word pour un PDF ferait enregistrer au client un
    fichier que Word refuse d'ouvrir.
    """
    return {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".md": "text/markdown; charset=utf-8",
        ".html": "text/html; charset=utf-8",
    }.get(Path(chemin).suffix.lower(), "application/octet-stream")


# IMPORTANT: /current routes MUST be defined BEFORE /{version_number} routes
# otherwise FastAPI will try to parse "current" as an integer

@router.get("/{project_id}/sds-versions/current/download")
def download_current_sds(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_from_token_or_header)
):
    """Download the current (latest) SDS version."""
    # Verify project exists and belongs to user
    project = db.query(Project).filter(
        Project.id == project_id,
        Project.user_id == current_user.id
    ).first()
    
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    current_version = project.current_sds_version or 1
    
    # Get version
    version = db.query(SDSVersion).filter(
        SDSVersion.project_id == project_id,
        SDSVersion.version_number == current_version
    ).first()
    
    if not version:
        raise HTTPException(status_code=404, detail="Current SDS version not found")
    
    if not version.file_path or not os.path.exists(version.file_path):
        raise HTTPException(status_code=404, detail="SDS file not found")
    
    filename = version.file_name or f"SDS_v{current_version}{Path(version.file_path).suffix}"
    
    return FileResponse(
        path=version.file_path,
        filename=filename,
        media_type=_type_mime_sds(version.file_path),
    )


@router.get("/{project_id}/sds-versions/{version_number}")
def get_sds_version(
    project_id: int,
    version_number: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get a specific SDS version."""
    # Verify project exists and belongs to user
    project = db.query(Project).filter(
        Project.id == project_id,
        Project.user_id == current_user.id
    ).first()
    
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    # Get version
    version = db.query(SDSVersion).filter(
        SDSVersion.project_id == project_id,
        SDSVersion.version_number == version_number
    ).first()
    
    if not version:
        raise HTTPException(status_code=404, detail="SDS version not found")
    
    resp = SDSVersionResponse.model_validate(version)
    if version.file_path:
        resp.download_url = f"/api/projects/{project_id}/sds-versions/{version_number}/download"
    
    return resp


@router.get("/{project_id}/sds-versions/{version_number}/download")
def download_sds_version(
    project_id: int,
    version_number: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_from_token_or_header)
):
    """Download an SDS version file."""
    # Verify project exists and belongs to user
    project = db.query(Project).filter(
        Project.id == project_id,
        Project.user_id == current_user.id
    ).first()
    
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    # Get version
    version = db.query(SDSVersion).filter(
        SDSVersion.project_id == project_id,
        SDSVersion.version_number == version_number
    ).first()
    
    if not version:
        raise HTTPException(status_code=404, detail="SDS version not found")
    
    if not version.file_path or not os.path.exists(version.file_path):
        raise HTTPException(status_code=404, detail="SDS file not found")
    
    filename = version.file_name or f"SDS_v{version_number}{Path(version.file_path).suffix}"
    
    return FileResponse(
        path=version.file_path,
        filename=filename,
        media_type=_type_mime_sds(version.file_path),
    )


@router.post("/{project_id}/approve-sds")
def approve_sds(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Approve SDS and move to BUILD_READY status."""
    from app.models.project import ProjectStatus
    
    # Verify project exists and belongs to user
    project = db.query(Project).filter(
        Project.id == project_id,
        Project.user_id == current_user.id
    ).first()
    
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    # Check there's at least one SDS version
    version_count = db.query(SDSVersion).filter(
        SDSVersion.project_id == project_id
    ).count()
    
    if version_count == 0:
        raise HTTPException(status_code=400, detail="No SDS version available to approve")
    
    # Check no pending CRs
    from app.models.change_request import ChangeRequest
    pending_crs = db.query(ChangeRequest).filter(
        ChangeRequest.project_id == project_id,
        ChangeRequest.status.in_(['draft', 'submitted', 'analyzed', 'approved', 'processing'])
    ).count()
    
    if pending_crs > 0:
        raise HTTPException(
            status_code=400, 
            detail=f"Cannot approve SDS with {pending_crs} pending change request(s)"
        )
    
    # Update project status
    project.status = ProjectStatus.SDS_APPROVED
    db.commit()
    
    return {
        "message": "SDS approved successfully",
        "project_id": project_id,
        "status": "sds_approved",
        "current_sds_version": project.current_sds_version
    }


@router.post("/{project_id}/sds-versions", response_model=SDSVersionResponse, status_code=status.HTTP_201_CREATED)
def create_sds_version_from_execution(
    project_id: int,
    payload: dict = Body(..., example={"execution_id": 146, "notes": "Snapshot pre-merge"}),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Snapshot freeze d'un SDS depuis une execution.
    
    Build le SDS depuis la DB via build_sds(), ecrit dans outputs/SDS_<project>_v<n>.html,
    cree une row sds_versions immuable. Le fichier ne doit JAMAIS etre modifie apres
    creation (immutabilite garantie par convention + pas de PUT/PATCH sur cette ressource).
    """
    # BILL-05 (vague 1 / file A) : la creation de snapshot SDS ne portait
    # pas sa porte Free — la capacite se verifiait ailleurs, pas ici.
    ensure_feature(current_user, "sds_document")

    execution_id = payload.get("execution_id")
    notes = payload.get("notes", "")
    if not execution_id:
        raise HTTPException(status_code=400, detail="execution_id is required")
    
    # Verify project belongs to user
    project = db.query(Project).filter(
        Project.id == project_id,
        Project.user_id == current_user.id
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    # Verify execution belongs to this project
    execution = db.query(Execution).filter(
        Execution.id == execution_id,
        Execution.project_id == project_id
    ).first()
    if not execution:
        raise HTTPException(status_code=404, detail="Execution not found in this project")
    
    # Compute next version_number
    #
    # SEC-06 : deux snapshots concurrents lisaient le meme max(version)+1. On
    # serialise l'allocation par un verrou CONSULTATIF de transaction, pas par
    # un FOR UPDATE sur la ligne du projet : mesure du 16/09, ce dernier bloque
    # les verifications de cle etrangere des autres transactions — audit_logs
    # porte une FK vers projects, et le middleware d'audit attendait
    # indefiniment (pg_blocking_pids l'a montre). La contrainte unique
    # (project_id, version_number) ferme la course restante, y compris entre
    # processus qui ne prendraient pas ce verrou.
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(
            sa_text("SELECT pg_advisory_xact_lock(:espace, :projet)"),
            {"espace": _VERROU_SDS_VERSIONS, "projet": project_id},
        )
    max_v = db.query(sa_func.max(SDSVersion.version_number)).filter(
        SDSVersion.project_id == project_id
    ).scalar() or 0
    version_number = max_v + 1
    
    # Build SDS
    try:
        from build_sds import build_sds
        html = build_sds(execution_id)
    except Exception as e:
        logger.error(f"build_sds failed for execution {execution_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"SDS rendering failed: {type(e).__name__}: {e}"
        )
    
    # Ecrire dans outputs/
    #
    # SEC-06 : le nom etait `SDS_<nom_projet>_v<n>.html` dans un repertoire
    # COMMUN. Deux projets homonymes a la meme version designaient le meme
    # fichier : le second ecrasait le premier, et le premier client relisait
    # ensuite le document du second malgre un controle SQL correct. Le chemin
    # porte desormais l'identifiant du projet, et l'ecriture est exclusive
    # ("x") : on n'ecrase jamais un snapshot existant, on le dit.
    file_name = f"SDS_v{version_number}.html"
    dossier = _OUTPUTS_DIR / "projects" / str(project_id)
    dossier.mkdir(parents=True, exist_ok=True)
    file_path = dossier / file_name
    try:
        with open(file_path, "x", encoding="utf-8") as f:
            f.write(html)
    except FileExistsError:
        logger.error(
            f"SEC-06 : le snapshot {file_path} existe deja pour le projet "
            f"{project_id} — allocation de version incoherente, refus"
        )
        raise HTTPException(
            status_code=409,
            detail=f"SDS version v{version_number} already exists for this project",
        )
    file_size = file_path.stat().st_size
    
    # Persist DB row
    sds_version = SDSVersion(
        project_id=project_id,
        execution_id=execution_id,
        version_number=version_number,
        file_path=str(file_path),
        file_name=file_name,
        file_size=file_size,
        notes=notes or None,
    )
    db.add(sds_version)
    db.commit()
    db.refresh(sds_version)
    
    logger.info(f"SDS version v{version_number} created for project {project_id} from execution {execution_id} ({file_size:,} bytes)")
    
    resp = SDSVersionResponse.model_validate(sds_version)
    resp.download_url = f"/api/projects/{project_id}/sds-versions/{version_number}/view"
    return resp


@router.get("/{project_id}/sds-versions/{version_number}/view", response_class=HTMLResponse)
def view_sds_version_inline(
    project_id: int,
    version_number: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_from_token_or_header),
):
    """Retourne le HTML d'une version frozen inline (vs /download qui force le DL).
    
    Lit le fichier outputs/SDS_<project>_v<n>.html et retourne HTMLResponse.
    Le fichier est immuable depuis sa creation par POST /sds-versions.
    """
    project = db.query(Project).filter(
        Project.id == project_id,
        Project.user_id == current_user.id
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    sds_version = db.query(SDSVersion).filter(
        SDSVersion.project_id == project_id,
        SDSVersion.version_number == version_number
    ).first()
    if not sds_version:
        raise HTTPException(status_code=404, detail=f"SDS version v{version_number} not found")
    
    if not sds_version.file_path or not os.path.exists(sds_version.file_path):
        raise HTTPException(status_code=410, detail="SDS version file is no longer available on disk")
    
    with open(sds_version.file_path, "r", encoding="utf-8") as f:
        html = f.read()
    
    return HTMLResponse(content=html, status_code=200)
