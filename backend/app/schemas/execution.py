"""
Pydantic schemas for Execution model validation and serialization.
"""
from datetime import datetime
from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field

from app.models.execution import ExecutionStatus


class ExecutionCreate(BaseModel):
    """Schema for creating a new execution via PM Orchestrator."""
    project_id: int
    selected_agents: List[str] = Field(..., min_length=1, description="List of agent IDs (e.g., ['ba', 'architect', 'pm'])")
    # GL-22 : decision de l'ecran de consentement Opus. Exigee quand Marcus
    # serait servi par un modele a opt-in ; `credits_opus_acceptes` doit etre
    # le montant affiche (sinon 409 : l'estimation a change).
    consentement_opus: Optional[Literal["accepte", "refuse"]] = None
    credits_opus_acceptes: Optional[int] = Field(None, ge=0)
    # Reprise R3 : version du texte de l'ecran que le client a affiche ; le
    # serveur refuse (409) une autre version que la sienne, et la trace.
    texte_version_opus: Optional[str] = Field(None, max_length=32)


class ExecutionUpdate(BaseModel):
    """Schema for updating execution information."""
    status: Optional[ExecutionStatus] = None
    progress: Optional[int] = Field(None, ge=0, le=100)
    current_agent: Optional[str] = None
    agent_execution_status: Optional[Dict[str, Any]] = None


class AgentStatus(BaseModel):
    """Schema for individual agent execution status."""
    state: str = Field(..., description="waiting, running, completed, error")
    progress: int = Field(default=0, ge=0, le=100)
    message: str = Field(default="", description="Current status message")


class ExecutionInDB(BaseModel):
    """Schema for execution stored in database."""
    id: int
    project_id: int
    user_id: int
    status: ExecutionStatus
    progress: int
    current_agent: Optional[str] = None

    # PM Orchestrator fields
    selected_agents: Optional[List[str]] = None
    # Statuts par agent ({agent: {state, progress, ...}}) ET clés à plat écrites
    # par la pause / reprise du BUILD (build_paused: bool, paused_at / resumed_at :
    # texte ISO) : chaque valeur n'est donc pas forcément un dictionnaire.
    agent_execution_status: Optional[Dict[str, Any]] = None
    sds_document_path: Optional[str] = None
    total_tokens_used: int = 0

    # Costs and timing
    total_cost: float
    duration_seconds: Optional[int] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime

    # Logs
    logs: Optional[str] = None

    class Config:
        from_attributes = True


class Execution(ExecutionInDB):
    """Schema for execution response (public)."""
    pass


class ExecutionStartResponse(BaseModel):
    """Response when starting a new execution."""
    execution_id: int
    status: str
    message: str


class ExecutionResultResponse(BaseModel):
    """Response for completed execution."""
    execution_id: int
    status: ExecutionStatus
    sds_document_url: Optional[str] = None
    execution_time: Optional[int] = None
    agents_used: int
    total_cost: float
    completed_at: Optional[datetime] = None


class ExecutionLog(BaseModel):
    """Schema for execution log entry."""
    timestamp: datetime
    level: str  # info, warning, error
    message: str
    agent: Optional[str] = None


class ExecutionProgress(BaseModel):
    """Schema for SSE execution progress updates."""
    execution_id: int
    status: ExecutionStatus
    progress: int
    current_agent: Optional[str] = None
    agent_statuses: Dict[str, AgentStatus]
    message: str
