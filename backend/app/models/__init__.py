"""
Database models package.
Import all models to ensure they are registered with SQLAlchemy.
"""
from app.models.user import User
from app.models.project import Project, ProjectStatus, ProjectType, TargetObjective
from app.models.project_credential import ProjectCredential, CredentialType
from app.models.agent import Agent
from app.models.execution import Execution, ExecutionStatus
from app.models.execution_agent import ExecutionAgent, AgentExecutionStatus
from app.models.output import Output
from app.models.pm_orchestration import PMOrchestration, PMStatus
from app.models.agent_deliverable import AgentDeliverable
from app.models.document_fusion import DocumentFusion, FusionStatus
from app.models.training_content import TrainingContent, ContentStatus, FormattingStatus
from app.models.quality_gate import QualityGate, GateStatus
from app.models.agent_iteration import AgentIteration, IterationStatus
from app.models.deliverable_item import DeliverableItem

# BR Validation
from app.models.business_requirement import (
    BusinessRequirement,
    BRStatus,
    BRPriority,
    BRSource,
)

# V2 Artifacts System
from app.models.artifact import (
    ExecutionArtifact,
    ValidationGate,
    AgentQuestion,
    ArtifactType,
    ArtifactStatus,
    GateStatus as ArtifactGateStatus,
)

# Post-SDS Workflow
from app.models.sds_version import SDSVersion

# ORCH-03a: Incremental Build
from app.models.task_execution import TaskExecution, TaskStatus
from app.models.llm_interaction import LLMInteraction
from app.models.uc_requirement_sheet import UCRequirementSheet
from app.models.change_request import ChangeRequest, CRStatus, CRCategory, CRPriority
from app.models.project_conversation import ProjectConversation

# CORE-001: Audit Logging
from app.models.audit import AuditLog, ActorType, ActionCategory

__all__ = [
    # Core models
    "User",
    "Project",
    "ProjectStatus",
    "ProjectType",
    "TargetObjective",
    "ProjectCredential",
    "CredentialType",
    "Agent",
    "Execution",
    "ExecutionStatus",
    "ExecutionAgent",
    "AgentExecutionStatus",
    "Output",
    "PMOrchestration",
    "PMStatus",
    "AgentDeliverable",
    "DocumentFusion",
    "FusionStatus",
    "TrainingContent",
    "ContentStatus",
    "FormattingStatus",
    "QualityGate",
    "GateStatus",
    "AgentIteration",
    "IterationStatus",
    "DeliverableItem",
    # BR Validation
    "BusinessRequirement",
    "BRStatus",
    "BRPriority",
    "BRSource",
    # V2 Artifacts
    "ExecutionArtifact",
    "ValidationGate",
    "AgentQuestion",
    "ArtifactType",
    "ArtifactStatus",
    "ArtifactGateStatus",
    # Post-SDS Workflow
    "SDSVersion",
    "ChangeRequest",
    "CRStatus",
    "CRCategory",
    "CRPriority",
    "ProjectConversation",
    # Incremental Build
    "TaskExecution",
    "TaskStatus",
    "LLMInteraction",
    "UCRequirementSheet",
    # Audit Logging
    "AuditLog",
    "ActorType",
    "ActionCategory",
]

# Phase 6: WBS Task Types
from app.models.wbs_task_type import (
    WBSTaskType,
    WBSTaskExecutor,
    TASK_TYPE_CONFIG,
    get_task_config,
    is_automatable,
    get_executor,
    get_automatable_task_types,
    get_manual_task_types,
    infer_task_type,
)

__all__.extend([
    "WBSTaskType",
    "WBSTaskExecutor",
    "TASK_TYPE_CONFIG",
    "get_task_config",
    "is_automatable",
    "get_executor",
    "get_automatable_task_types",
    "get_manual_task_types",
    "infer_task_type",
])

# Section 9: Subscription/Freemium Model
from app.models.subscription import (
    SubscriptionTier,
    TIER_FEATURES,
    get_tier_config,
    get_tier_features,
    has_feature,
    get_limit,
    get_required_tier,
)

# Section 6.2: Project Environments (SFDX)
from app.models.project_environment import (
    ProjectEnvironment,
    EnvironmentType,
    AuthMethod,
    ConnectionStatus,
)

# Section 6.3: Project Git Config
from app.models.project_git_config import (
    ProjectGitConfig,
    GitProvider,
    BranchStrategy,
    GitConnectionStatus,
)

# P3: Project Documents for RAG isolation
from app.models.project_document import ProjectDocument

# Phase 3.1: Credits ledger
from app.models.credit import (
    CreditBalance,
    CreditTransaction,
    ModelPricing,
    TierConfig,
)

# Section 6.4: SDS Templates
from app.models.sds_template import (
    SDSTemplate,
    DEFAULT_SDS_TEMPLATE,
    SYSTEM_TEMPLATES,
)

__all__.extend([
    # Subscription
    "SubscriptionTier",
    "TIER_FEATURES",
    "get_tier_config",
    "get_tier_features",
    "has_feature",
    "get_limit",
    "get_required_tier",
    # Project Environments
    "ProjectEnvironment",
    "EnvironmentType",
    "AuthMethod",
    "ConnectionStatus",
    # Project Git Config
    "ProjectGitConfig",
    "GitProvider",
    "BranchStrategy",
    "GitConnectionStatus",
    # P3: Project Documents
    "ProjectDocument",
    # Phase 3.1: Credits
    "CreditBalance",
    "CreditTransaction",
    "ModelPricing",
    "TierConfig",
    # SDS Templates
    "SDSTemplate",
    "DEFAULT_SDS_TEMPLATE",
    "SYSTEM_TEMPLATES",
])
from app.models.chat_log import ChatLog  # noqa: F401

# BILL-04 (vague 1 / file B) : etat Stripe persiste — deduplication des
# evenements et abonnement canonique.
from app.models.stripe_state import StripeEvent, StripeSubscription  # noqa: F401

# Packs de recharge de crédits (14/12/2026, migration 035).
from app.models.pack_credits import AchatCredits, ImputationPack  # noqa: F401

# BILL-09 (vague 1 / file B) : budget operationnel du concierge public,
# sans donnee personnelle, hors de portee de l effacement RGPD.
from app.models.concierge_budget import ConciergeBudgetJour  # noqa: F401

# RGPD-03 (vague 2 / file A) : tache durable d'effacement de compte, rejouable.
from app.models.effacement_compte import EffacementCompte  # noqa: F401
# GL-22 (vague 2 / file C) : trace du consentement Opus par exécution.
from app.models.consentement_opus import ConsentementOpus  # noqa: F401
from app.models.consentement_opus_complement import ConsentementOpusComplement  # noqa: F401
