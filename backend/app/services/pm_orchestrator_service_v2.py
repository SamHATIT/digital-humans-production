"""
PM Orchestrator Service V2 - Complete SDS Workflow

Workflow:
1. Sophie PM → extract_br (atomic BRs from raw requirements)
2. Olivia BA → called N times (1 per BR) → generates UCs
2.5. Emma Research Analyst → analyze mode → generates UC Digest for Marcus
3. Marcus Architect → 4 sequential calls (as_is, gap, design, wbs)
   - Now receives UC Digest instead of raw UCs (context optimization)
4. SDS Experts (systematic):
   - Aisha (Data) → Data Migration Strategy
   - Lucas (Trainer) → Training & Change Management Plan
   - Elena (QA) → Test Strategy & QA Approach
   - Jordan (DevOps) → CI/CD & Deployment Strategy
5. Sophie PM → consolidate_sds (final DOCX document)

Note: Diego (Apex), Zara (LWC), Raj (Admin) are BUILD phase agents,
not included in SDS generation but available for implementation tasks.

Features:
- Token tracking per agent
- Real-time SSE progress updates
- Salesforce metadata retrieval for Marcus
- Professional DOCX generation
- Error recovery with fallback
- Artifact persistence in PostgreSQL
- UC Digest via Emma (context compression for large projects)
"""

import os
import json
import re
import asyncio
import subprocess
import sys
import time
import tempfile
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path

from sqlalchemy import func
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

# PERF-001: Notification service for real-time updates
try:
    from app.services.notification_service import get_notification_service
    NOTIFICATIONS_ENABLED = True
except ImportError:
    NOTIFICATIONS_ENABLED = False


from app.services.audit_service import audit_service, ActorType, ActionCategory
from app.models.project import Project
from app.models.execution import Execution, ExecutionStatus
from app.models.agent_deliverable import AgentDeliverable
from app.models.deliverable_item import DeliverableItem
from app.models.business_requirement import BusinessRequirement, BRStatus, BRPriority, BRSource
from app.models.artifact import ValidationGate
from app.models.change_request import ChangeRequest
from app.models.sds_version import SDSVersion
from app.services.execution_state import ExecutionStateMachine
import logging
from app.config import settings
from app.salesforce_config import salesforce_config
from app.services.document_generator import generate_professional_sds
from app.services import troncature
from app.services.couverture_typee import compte_besoins
from app.services import annulation  # Correctifs Vauclerc — lot C
from app.services import parallele  # Mission parallélisme SDS (09/12) — phase 2 en parallèle
from app.services.extraits_experts import complements_contexte  # Correctifs Vauclerc — lot B
from app.services import lecture_org
from app.services import noms_cas_usage
from app.services import passe_coherence
from app.services import relance_demande as rd
from app.services.sds_section_writer import DIGITAL_HUMANS_AGENTS, UC_BATCH_SIZE, generate_uc_section_batched
# VAGUE B / LOT B1 — proprietaire des credits propage depuis executions.user_id.
from app.services.llm_service import credit_owner, reset_credit_owner, set_credit_owner
# VAGUE 1 / FILE C (GL-10) — l'execution courante suit le fil d'execution, pour
# que les services appeles en aval (RAG) sachent quelle execution marquer
# `degraded` et nommer dans l'alerte admin, sans traverser onze signatures.
from app.services.execution_context import (
    poser_execution_courante,
    reprendre_execution_courante,
)

logger = logging.getLogger(__name__)

# VAGUE 2 / LOT 1a — vocabulaire de `resume_from`, rendu explicite.
#
# `execute_workflow` ne teste que quatre valeurs, dispersees dans le corps de la
# methode (`:377` pour la phase 1, `:488` pour les phases 2-3). Tout le reste
# tombait en silence dans la branche generique. On nomme ici ce que le code
# reconnait vraiment, pour que l'ecart avec ce que les appelants envoient soit
# visible au lieu d'etre devine.
# VAGUE 3 / §3.1 — `phase2_5` et `phase3` rejoignent les points d'entree.
#
# Il n'existait aucune reprise entre `phase2` et `phase4`. Un echec de Marcus
# a son quatrieme appel ne laissait que `phase2`, qui refait tous les UC
# d'Olivia : le cas le plus frequent etait aussi le plus couteux.
SDS_RESUME_POINTS = frozenset({
    "phase1",      # tout depuis Sophie
    "phase1_pm",   # idem — alias historique
    "phase2",      # depuis Olivia, les BR sont conserves
    "phase2_5",    # UC conserves, digest d'Emma refait
    "phase3",      # UC et digest conserves, Marcus reprend ses 4 appels
    # Mission WBS reprise (16/12/2026) : conception approuvee, couverture et ecarts conserves ;
    # seul le WBS de Marcus (Sonnet) part, puis les experts. Voir `reprise_wbs_possible`.
    "phase3_5",
    "phase4",      # saute 2, 2.5 et 3 — reprend aux experts
    "phase5",      # saute 2 a 4 — reprend a l'ecriture du SDS
})

# Reprises de phase BUILD : elles ne passent pas par `execute_workflow`, qui est
# le workflow SDS. Elles ont leur propre job ARQ, `execute_build_task`.
#
# VAGUE 3 / §3.4 — `deploy` et `build`, emis par les portes de validation,
# rejoignent `build_tasks` : meme mecanique, meme chaine.
BUILD_RESUME_POINTS = frozenset({"build_tasks", "build", "deploy"})

# Reprises qui ne relancent aucun agent. `phase6_export` se traite sur l'etat de
# l'execution et le document deja produit — voir §3.3 et `resolve_export_action`.
EXPORT_RESUME_POINTS = frozenset({"phase6_export"})

# VAGUE 3 / §3.2 — table de correspondance des valeurs emises.
#
# Les quatre appelants d'`execute_workflow` parlent un vocabulaire qui n'est pas
# le sien. Jusqu'a la vague 2 l'ecart tombait dans la branche generique « saute
# la phase 1 » ; §3.5 le refuse ; voici la traduction.
#
# Elle vit **au bord** : les routes traduisent avant d'enfiler, et
# `execute_workflow` continue de n'accepter que SDS_RESUME_POINTS. La table
# alimente le vocabulaire, elle ne l'affaiblit pas.
#
# Les quatre valeurs d'experts reprennent toutes en `phase5` parce qu'aucun
# point de reprise ne distingue les experts entre eux.
#
# La specification prevenait qu'avec la selection par Marcus (§4), ce point
# serait a revoir : « une reprise devra relire la selection en base, pas la
# recalculer ». C'est fait — `decide_sds_experts` relit `expert_selection`
# quand elle existe et se declare `decided_by="resumed"`. Une reprise en
# `phase4` ne relance donc que les experts que Marcus avait retenus, et ne
# ressuscite pas ceux qu'il avait ecartes.
EMITTED_TO_RESUME_POINT = {
    # retry_routes.py:67 — `phase_{agent suivant}`, apres l'echec d'un agent
    "phase_ba": "phase2_5",         # Olivia a fini les UC
    "phase_architect": "phase4",    # Marcus a fini
    "phase_data": "phase5",         # un expert a fini
    "phase_trainer": "phase5",
    "phase_qa": "phase5",
    "phase_devops": "phase5",
    # validation_gate_routes.py — approbation et rejet d'une porte
    "phase4_experts": "phase4",     # rejeu des experts demande
    "phase5_sds": "phase5",         # SDS ecrit, ou a reecrire
    # execution_routes.py:190 — reprise apres validation des BR
    "phase2_ba": "phase2",
}


# VAGUE 1 / FILE C — PROD-05 = CAL-03 : le dernier checkpoint atteint donne le
# point de reprise. Une seule table, publique, lue par les DEUX reprises :
# la reprise automatique (`execute_workflow`, BUG-010) et la reprise demandee
# (`/resume`, `execution_routes`). Elle vivait en variable locale dans
# `execute_workflow` : la route n'y avait pas acces et rendait `phase2` pour
# tout — l'execution 172 du 15/09, arretee apres Emma, a du etre reprise a la
# main en `phase3`.
#
# Regle (Sam) : on repart **a la suite** du dernier qui a reussi, jamais au
# dernier qui a reussi.
CHECKPOINT_TO_RESUME_POINT = {
    "phase1_pm": "phase2",              # Sophie a fini -> Olivia
    "phase2_ba": "phase2_5",            # Olivia a fini -> Emma
    "phase2_5_emma": "phase3",          # Emma a fini -> Marcus
    # La porte de couverture n'est pas un point de reprise SDS : l'architecture
    # est produite mais non validee. `resume_from_architecture_validation` la
    # traite quand l'execution attend la decision ; pour une execution FAILED a
    # cet endroit, le moins couteux qui reste juste est de laisser Marcus
    # reprendre ses appels — UC et digest sont conserves.
    "phase3_3_coverage_gate": "phase3",
    "phase3_3_coverage_gate_low": "phase3",
    # Mission WBS reprise (16/12/2026) : porte franchie et ecarts produits -> le WBS seul.
    "phase3_4_gap": "phase3_5",
    "phase3_wbs": "phase4",             # Marcus a fini -> les experts
    "phase4_experts": "phase5",         # les experts ont fini -> ecriture du SDS
    "phase5_write_sds": "phase5",       # SDS a reecrire
    "phase6_export": "phase5",          # l'export seul reste a refaire (voir §3.3)
}


#: Ordre d'avancement des checkpoints. Sert a une seule chose : empecher un
#: checkpoint de RECULER (PROD-05, dernier point : « ne jamais faire reculer le
#: dernier checkpoint valide »).
#:
#: La reprise repasse par la branche « Phase 1 SKIPPED », qui reposait
#: `phase1_pm` : une execution arretee apres Emma retombait a `phase1_pm` des
#: la premiere seconde de sa reprise. Si cette reprise echouait avant le
#: checkpoint suivant, la reprise d'apres rejouait Olivia ET Emma — le travail
#: conserve par la vague 3 etait reperdu au deuxieme essai.
ORDRE_CHECKPOINTS = (
    "phase1_pm",
    "phase2_ba",
    "phase2_5_emma",
    "phase3_3_coverage_gate",
    "phase3_3_coverage_gate_low",
    "phase3_4_gap",
    "phase3_wbs",
    "phase4_experts",
    "phase5_write_sds",
    "phase6_export",
)


def checkpoint_recule(precedent: Optional[str], nouveau: str) -> bool:
    """Le nouveau checkpoint est-il en arriere du precedent ?

    Rend False des qu'un des deux noms est inconnu : on ne compare pas ce que
    l'on ne sait pas ordonner, et on n'empeche pas une ecriture sur une
    supposition.
    """
    if not precedent or precedent == nouveau:
        return False
    if precedent not in ORDRE_CHECKPOINTS or nouveau not in ORDRE_CHECKPOINTS:
        return False
    return ORDRE_CHECKPOINTS.index(nouveau) < ORDRE_CHECKPOINTS.index(precedent)


def resume_point_depuis_checkpoint(last_completed_phase: Optional[str]) -> Optional[str]:
    """Point de reprise correspondant au dernier checkpoint atteint.

    Rend None si le checkpoint est absent ou inconnu : l'appelant decide alors
    de sa regle par defaut. On ne devine pas un point de reprise a partir d'un
    nom qu'on ne connait pas — une valeur fausse ici rejouerait des phases
    deja payees (regle 6).
    """
    if not last_completed_phase:
        return None
    return CHECKPOINT_TO_RESUME_POINT.get(last_completed_phase)



def org_presente(project) -> bool:
    """Une org est présente pour l'état des lieux : connectée (OAuth ou CLI) ou utilisateur saisi
    (règle de l'exécution 167). Le type déclaré par l'utilisateur n'entre pas en compte."""
    return bool(project and (getattr(project, "sf_connected", False) or getattr(project, "sf_username", None)))


class CheckpointInconnu(ValueError):
    """Mission F5 — CAL-03 : `last_completed_phase` ne figure pas dans `CHECKPOINT_TO_RESUME_POINT`.

    Une reprise ne repart jamais du debut faute de savoir ou elle en etait (regle 6). Avant, un
    checkpoint inconnu etait journalise puis ignore : `/resume` repartait des BR validees,
    `/retry` du statut par agent ou de `phase1`, `execute_workflow` de la phase 1 — des phases
    deja payees etaient rejouees et refacturees.
    """


def point_de_reprise_exige(last_completed_phase: Optional[str]) -> Optional[str]:
    """Point de reprise du dernier checkpoint ; None s'il n'y a pas de checkpoint.

    Raises:
        CheckpointInconnu: checkpoint present mais absent de la table.
    """
    if not last_completed_phase:
        return None
    point = CHECKPOINT_TO_RESUME_POINT.get(last_completed_phase)
    if point is None:
        raise CheckpointInconnu(
            f"Reprise refusee : le dernier checkpoint {last_completed_phase!r} est inconnu "
            f"(points connus : {sorted(CHECKPOINT_TO_RESUME_POINT)}). L'execution n'est pas "
            f"rejouee depuis le debut ; un administrateur doit corriger le checkpoint."
        )
    return point


#: Mission WBS reprise (16/12/2026) — checkpoints de la porte d'architecture d'avant ce point de
#: reprise : une execution qui y est restee (studio, execution 200) peut reprendre au WBS si l'etat
#: reel le prouve (`reprise_wbs_possible`).
CHECKPOINTS_PORTE_ARCHITECTURE = ("phase3_3_coverage_gate", "phase3_3_coverage_gate_low")
PORTE_ARCHITECTURE = "after_architecture"


def _instant(valeur: Any) -> Optional[datetime]:
    if isinstance(valeur, datetime):
        return valeur if valeur.tzinfo else valeur.replace(tzinfo=timezone.utc)
    try:
        d = datetime.fromisoformat(str(valeur))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def approbation_porte_architecture(validation_history: Any) -> Optional[datetime]:
    """Instant de l'approbation de la porte d'architecture si la DERNIERE decision tracee pour
    cette porte est une approbation ; None sinon (aucune decision, rejet, date illisible)."""
    decisions = [h for h in (validation_history or [])
                 if isinstance(h, dict) and h.get("gate") == PORTE_ARCHITECTURE]
    if not decisions or decisions[-1].get("approved") is not True:
        return None
    return _instant(decisions[-1].get("decided_at"))


def reprise_wbs_possible(db, execution) -> Tuple[bool, str]:
    """Mission WBS reprise (16/12/2026) : l'execution peut-elle reprendre AU WBS (`phase3_5`) ?

    Il faut que la porte d'architecture ait laisse passer la conception en vigueur, et que
    l'analyse d'ecarts ait ete produite sur elle :
    - checkpoint `phase3_4_gap` (pose apres les ecarts quand la porte a ete franchie,
      approbation de Sam ou approbation automatique) ; ou, pour une execution d'avant ce
      checkpoint (`phase3_3_coverage_gate*`), derniere decision `after_architecture` = approuvee ;
    - une conception en vigueur, et une analyse d'ecarts enregistree APRES elle (et apres
      l'approbation, dans le second cas).
    Rend (possible, raison) ; la raison dit ce qui manque.
    """
    checkpoint = execution.last_completed_phase
    approuvee_le = None
    if checkpoint != "phase3_4_gap":
        if checkpoint not in CHECKPOINTS_PORTE_ARCHITECTURE:
            return False, f"checkpoint {checkpoint!r} : ni la porte d'architecture ni l'analyse d'ecarts"
        approuvee_le = approbation_porte_architecture(execution.validation_history)
        if approuvee_le is None:
            return False, "la porte d'architecture n'a pas ete approuvee (validation_history)"
    return _conception_et_ecarts(db, execution, approuvee_le)


def _conception_et_ecarts(db, execution, approuvee_le: Optional[datetime]) -> Tuple[bool, str]:
    """Une conception en vigueur, et une analyse d'ecarts enregistree APRES elle (et apres
    l'approbation de la porte quand `approuvee_le` est donne). Partage par la reprise au WBS
    (16/12) et la relance au WBS d'un SDS termine (23/12)."""
    from app.services import version_en_vigueur as vev

    conception = vev.conception_en_vigueur(db, execution.id)
    if conception is None:
        return False, "aucune conception en vigueur"
    gap = (db.query(AgentDeliverable)
           .filter(AgentDeliverable.execution_id == execution.id,
                   AgentDeliverable.deliverable_type == "architect_gap_analysis",
                   AgentDeliverable.id > conception.id)
           .order_by(AgentDeliverable.id.desc()).first())
    if gap is None:
        return False, f"aucune analyse d'ecarts enregistree apres la conception en vigueur ({conception.id})"
    if approuvee_le is not None and (_instant(gap.created_at) or approuvee_le) < approuvee_le:
        return False, (f"l'analyse d'ecarts {gap.id} precede l'approbation de la porte "
                       f"({approuvee_le.isoformat()})")
    return True, (f"conception {conception.id} et ecarts {gap.id} conserves"
                  + (f", porte approuvee le {approuvee_le.isoformat()}" if approuvee_le else
                     ", checkpoint phase3_4_gap"))


#: Relance au WBS d'un SDS termine (demande de Sam du 23/12/2026, execution 204) : etat de la machine
#: a etats exige (SDS fini, aucun BUILD), et checkpoints au-dela des ecarts (porte franchie).
ETAT_RELANCE_WBS = "sds_complete"
CHECKPOINTS_APRES_ECARTS = ORDRE_CHECKPOINTS[ORDRE_CHECKPOINTS.index("phase3_4_gap"):]
CHECKPOINT_RELANCE_WBS = "phase3_4_gap"


def relance_wbs_possible(db, execution) -> Tuple[bool, str]:
    """Un SDS termine peut-il repartir du WBS (WBS de Marcus, experts, ecriture du SDS) ?

    Il faut : etat `sds_complete` (pas de BUILD, rien en cours, aucune porte en attente) ;
    un checkpoint au-dela de l'analyse d'ecarts (la porte d'architecture a ete franchie) ;
    une conception en vigueur et une analyse d'ecarts posterieure. Rend (possible, raison).
    """
    etat = execution.execution_state
    if etat != ETAT_RELANCE_WBS:
        return False, (f"etat {etat!r} : seul un SDS termine ({ETAT_RELANCE_WBS!r}), sans BUILD "
                       f"et sans phase en cours, repart du WBS")
    checkpoint = execution.last_completed_phase
    if checkpoint not in CHECKPOINTS_APRES_ECARTS:
        return False, f"checkpoint {checkpoint!r} : l'analyse d'ecarts n'a pas ete atteinte"
    return _conception_et_ecarts(db, execution, None)


def point_de_reprise_execution(db, execution) -> Optional[str]:
    """Point de reprise d'une execution : celui de son checkpoint (`point_de_reprise_exige`,
    qui refuse un checkpoint inconnu), ou `phase3_5` quand l'etat reel prouve qu'elle peut
    reprendre au WBS (`reprise_wbs_possible`) alors que son checkpoint est celui de la porte
    d'architecture. Seule source pour `/retry`, `/resume` et la reprise automatique."""
    point = point_de_reprise_exige(execution.last_completed_phase)
    if execution.last_completed_phase in CHECKPOINTS_PORTE_ARCHITECTURE:
        possible, raison = reprise_wbs_possible(db, execution)
        logger.info(f"[Reprise] execution {execution.id} : reprise au WBS "
                    f"{'possible' if possible else 'impossible'} ({raison})")
        if possible:
            return "phase3_5"
    return point


#: Extensions qui constituent un livrable remettable au client.
#:
#: VAGUE 3 / §3.3 — arbitrage Sam : **le Markdown n'est pas un livrable**. La
#: phase 6 le renseigne en repli quand l'export DOCX echoue (voir le
#: `except` de `_execute_from_phase4`) ; il sert la vue HTML. Un
#: `sds_document_path` en `.md` signifie donc que l'export a echoue ou n'a pas
#: eu lieu — c'est un cas de regeneration, pas de mise a disposition.
DELIVERABLE_EXTENSIONS = (".docx", ".pdf")

#: Etat a partir duquel tout le contenu necessaire a la redaction est present.
#: Critere du point de reprise `phase5` (arbitrage Sam), a ne pas confondre avec
#: la finalisation du document.
STATE_CONTENT_READY = "sds_phase4_complete"
STATE_SDS_COMPLETE = "sds_complete"

#: VAGUE 1 / FILE C — PROD-06, deuxieme point. Les etats d'ATTENTE DE PORTE
#: comptent aussi comme « contenu pret » : ce sont les etats reels au moment ou
#: le client decide.
#:
#: `waiting_sds_validation` en particulier etait absent, alors que c'est l'etat
#: de toute execution qui attend la validation de la porte
#: `after_sds_generation` — laquelle emet `phase6_export` a l'approbation.
#: `resolve_export_action` rendait donc `resume_upstream` pour la totalite des
#: approbations de cette porte, soit un 409 systematique, apres consommation.
#:
#: `waiting_expert_validation` y figure pour la meme raison : la porte
#: `after_expert_specs` est posee depuis `sds_phase4_complete`, et l'etat
#: devient l'attente. Le contenu, lui, n'a pas bouge.
STATES_CONTENT_READY = frozenset({
    STATE_CONTENT_READY,
    "waiting_expert_validation",
    "sds_phase5_running",
    "waiting_sds_validation",
})


class ConceptionNonProduiteError(RuntimeError):
    """Mission plateforme Fontanel (§7) : sans conception de Marcus, l'exécution ne continue pas
    vers la couverture, les écarts, le WBS, les experts et le SDS."""


class WbsNonProduitError(RuntimeError):
    """Mission F1 — F1.1(a) : sans WBS complet, l'exécution ne continue pas vers les experts et le BUILD."""


class ExecutionAnnulee(Exception):
    """Une annulation a ete demandee : on s'arrete proprement.

    VAGUE 1 / FILE C — CAL-07. Levee par le point d'arret cooperatif, entre
    deux phases. Elle n'est pas un echec : le travail deja produit est
    conserve, l'execution se ferme en CANCELLED, et aucun agent de plus n'est
    appele.
    """


def resolve_export_action(
    state: Optional[str],
    sds_document_path: Optional[str],
    fichier_present: Optional[bool] = None,
) -> Dict[str, Any]:
    """Que faire d'une demande de reprise d'export (`phase6_export`) ?

    VAGUE 3 / §3.3. `phase6_export` n'entre pas dans `execute_workflow` : c'est
    le seul cas ou une reprise ne relance aucun agent. La decision se lit sur
    deux signaux, tous deux disponibles sans rien recalculer — l'etat de la
    machine et le chemin du document produit.

    Returns:
        dict avec `action`, `path`, `resume_from`, `reason`. `action` vaut :

        - ``serve``             — le livrable existe, ne rien relancer ;
        - ``regenerate_export`` — les donnees sont la, refabriquer le document
          seul (aucun agent) ;
        - ``resume_workflow``   — Emma reprend l'ecriture (`phase5`) ;
        - ``resume_upstream``   — ce n'est pas un cas d'export, il manque du
          contenu en amont.

    Chaque decision porte sa `reason` : une decision d'export qui ne dit pas
    pourquoi est indistinguable d'un repli silencieux.
    """
    chemin = (sds_document_path or "").strip()
    extension = ("." + chemin.rsplit(".", 1)[1].lower()) if "." in chemin else ""

    # VAGUE 1 / FILE C — PROD-12 : « la decision "livrable present" verifie
    # l'extension, pas l'existence du fichier ». Un chemin en base ne prouve
    # pas un fichier sur le disque : l'export avorte de la phase 6 laissait un
    # `.docx` enregistre que personne n'avait ecrit, et il etait servi.
    #
    # `fichier_present` permet a un appelant de trancher lui-meme (decision
    # jouee a blanc, test de la logique d'extension seule) ; a defaut, on
    # regarde le disque.
    if fichier_present is None:
        try:
            fichier_present = bool(chemin) and Path(chemin).is_file()
        except OSError:
            fichier_present = False

    est_livrable = (
        bool(chemin) and extension in DELIVERABLE_EXTENSIONS and fichier_present
    )

    if state == STATE_SDS_COMPLETE:
        if est_livrable:
            return {
                "action": "serve",
                "path": sds_document_path,
                "resume_from": None,
                "reason": (
                    f"SDS termine et livrable present ({extension}) : "
                    f"mise a disposition, aucun agent relance."
                ),
            }
        if not chemin:
            constat = "chemin absent"
        elif extension not in DELIVERABLE_EXTENSIONS:
            constat = (
                f"extension {extension} non remettable"
                if extension
                else "fichier sans extension"
            )
        else:
            constat = f"fichier {chemin} absent du disque"
        return {
            "action": "regenerate_export",
            "path": None,
            "resume_from": None,
            "reason": (
                f"SDS termine mais aucun livrable : {constat}. Le Markdown est "
                f"un repli d'export rate, pas un livrable — l'export est "
                f"refabrique depuis les donnees existantes."
            ),
        }

    if state in STATES_CONTENT_READY:
        return {
            "action": "resume_workflow",
            "path": None,
            "resume_from": "phase5",
            "reason": (
                f"Etat {state!r} : le contenu est complet mais le livrable n'est "
                f"pas exporte. Emma reprend la redaction (phase5), puis l'export "
                f"suit. Aucun agent d'amont n'est relance."
            ),
        }

    return {
        "action": "resume_upstream",
        "path": None,
        "resume_from": None,
        "reason": (
            f"Etat {state!r} : le contenu necessaire a la redaction n'est pas "
            f"complet ({STATE_CONTENT_READY} non atteint). Ce n'est pas un cas "
            f"d'export — fabriquer un document ici produirait une coquille. "
            f"Reprendre en amont."
        ),
    }


def resolve_resume_point(emitted: Optional[str]) -> Optional[str]:
    """Traduit une valeur emise par une route en point de reprise canonique.

    VAGUE 3 / §3.2. Idempotente : une valeur deja canonique traverse inchangee,
    de sorte qu'une route qui parle deja le bon vocabulaire (`phase1` dans
    `retry_routes`) n'a pas besoin d'etre distinguee.

    Raises:
        ValueError: pour une reprise BUILD (elle a son propre job ARQ), pour
            l'export (il ne relance aucun agent), et pour toute valeur hors
            table. La table ne doit pas devenir un nouveau repli silencieux.
    """
    if emitted is None:
        return None

    if emitted in SDS_RESUME_POINTS:
        return emitted

    if emitted in EMITTED_TO_RESUME_POINT:
        return EMITTED_TO_RESUME_POINT[emitted]

    if emitted in BUILD_RESUME_POINTS:
        raise ValueError(
            f"resume_from={emitted!r} est une reprise de phase BUILD : elle "
            f"n'a pas d'equivalent SDS et passe par le job ARQ "
            f"'execute_build_task', qui reprend les TaskExecution non "
            f"terminees. Voir SPEC_VAGUE3 §3.4."
        )

    if emitted in EXPORT_RESUME_POINTS:
        raise ValueError(
            f"resume_from={emitted!r} n'est pas une reprise de workflow : "
            f"l'export ne relance aucun agent. Se decide sur l'etat de "
            f"l'execution et l'extension de `sds_document_path` — voir "
            f"`resolve_export_action` et SPEC_VAGUE3 §3.3."
        )

    raise ValueError(
        f"resume_from={emitted!r} n'est traduisible en aucun point de reprise. "
        f"Valeurs emises connues : {sorted(EMITTED_TO_RESUME_POINT)}. "
        f"Points de reprise SDS : {sorted(SDS_RESUME_POINTS)}."
    )

# Agent script paths (centralized via config.py)
AGENTS_PATH = settings.BACKEND_ROOT / "agents" / "roles"

# H12: Coverage gate thresholds
# Décision de Sam du 24/12/2026 (essai 205) : plus d'approbation automatique à 95 %. Le score dit que chaque
# besoin a une réponse, pas que la réponse est bonne : la conception est présentée quel que soit le score.
COVERAGE_MIN_PROCEED = 70    # >= this: pause for HITL validation; below: fail

#: S3 — au-delà, la conception technique part en deux appels. Mesures (sortie technique) : 67 cas sur
#: Opus 84 125 jetons, 65 cas 68 827 ; 82 cas sur Sonnet coupés à 128 000, soit plus de 1 560 par cas.
UC_CONCEPTION_EN_DEUX = 70
SECTIONS_INTERFACES = ("integration_points", "ui_components", "uc_traceability", "technical_considerations", "risks")


def _nombre_cas_usage(entree: Dict[str, Any]) -> int:
    """Cas d'usage soumis à Marcus : somme du condensé d'Emma, sinon liste brute."""
    par_br = (entree.get("uc_digest") or {}).get("by_requirement") or {}
    compte = sum(int(b.get("uc_count") or 0) for b in par_br.values() if isinstance(b, dict))
    return compte or len(entree.get("use_cases") or [])


MAX_ARCHITECTURE_REVISIONS = 2  # Max times user can request revision

# REVISION-001 -- Mapping des categories de gaps Emma vers les sections Marcus.
# Permet de patcher uniquement les sections impactees au lieu de regenerer
# toute la solution (mode fix_gaps cassait la qualite : E2E #143 64.8% -> 54.8%).
#
# Bug-fix prompt review (E2E #144) : Emma a 2 vocabulaires de categories :
# - Code programmatique (research_analyst.py l.305-329) : UPPERCASE
#   ("DATA_MODEL", "AUTOMATION", "UI")
# - LLM fix_instructions (emma_research.yaml mode fix_instructions) : lowercase
#   ("data_model", "automation", "ui_component", "security", "integration",
#    "reporting", "uc_traceability")
# DB E2E #143 confirme les 2 casses cohabitent dans critical_gaps.
# Le mapping doit couvrir TOUTES les variantes pour eviter le no-op.
CATEGORY_TO_SECTION = {
    # Code programmatique (uppercase historique)
    "DATA_MODEL":       "data_model",
    "AUTOMATION":       "automation_design",
    "UI":               "ui_components",
    # LLM Emma fix_instructions (lowercase, vocabulaire YAML)
    "data_model":       "data_model",
    "automation":       "automation_design",
    "ui":               "ui_components",
    "ui_component":     "ui_components",
    "ui_components":    "ui_components",
    "security":         "security_model",
    "integration":      "integration_points",
    "reporting":        "reporting",
    "uc_traceability":  "uc_traceability",
}

# Agent configurations
AGENT_CONFIG = {
    "pm": {"script": "salesforce_pm.py", "tier": "pm", "display_name": "Sophie (PM)"},
    "ba": {"script": "salesforce_business_analyst.py", "tier": "ba", "display_name": "Olivia (BA)"},
    "architect": {"script": "salesforce_solution_architect.py", "tier": "architect", "display_name": "Marcus (Architect)"},
    "apex": {"script": "salesforce_developer_apex.py", "tier": "worker", "display_name": "Diego (Apex Dev)"},
    "lwc": {"script": "salesforce_developer_lwc.py", "tier": "worker", "display_name": "Zara (LWC Dev)"},
    "admin": {"script": "salesforce_admin.py", "tier": "worker", "display_name": "Raj (Admin)"},
    "qa": {"script": "salesforce_qa_tester.py", "tier": "worker", "display_name": "Elena (QA)"},
    "devops": {"script": "salesforce_devops.py", "tier": "worker", "display_name": "Jordan (DevOps)"},
    "data": {"script": "salesforce_data_migration.py", "tier": "worker", "display_name": "Aisha (Data)"},
    "trainer": {"script": "salesforce_trainer.py", "tier": "worker", "display_name": "Lucas (Trainer)"},
    "research_analyst": {"script": "salesforce_research_analyst.py", "tier": "research", "display_name": "Emma (Research Analyst)"},
}

# Validation gates configuration
VALIDATION_GATES = [
    {"gate_number": 1, "name": "Requirements Analysis", "required_artifacts": ["BR", "UC"], "agents": ["pm", "ba"]},
    {"gate_number": 2, "name": "Solution Design", "required_artifacts": ["ARCH", "GAP", "WBS"], "agents": ["architect"]},
    {"gate_number": 3, "name": "Technical Specifications", "required_artifacts": ["APEX", "LWC", "CONFIG"], "agents": ["apex", "lwc", "admin"]},
]

# ORCH-02: Parallel execution configuration
# Set to True to run agents in parallel, False for sequential
# Mission F5 — CAL-10 : la phase 4 ne lit plus ce drapeau ; son parallelisme est
# borne par `concurrence_experts()` (1 = serie).
PARALLEL_MODE = {
    "build_agents": False,  # Phase BUILD: Sequential for now (sandbox 2-user limit)
}

#: Mission F5 — CAL-10 : nombre maximal d'experts de la phase 4 en meme temps,
#: par defaut. Quatre = les quatre experts (Elena, Jordan, Aisha, Lucas) ensemble.
CONCURRENCE_EXPERTS_DEFAUT = 4


def concurrence_experts() -> int:
    """Plafond de concurrence des experts de la phase 4 (`DH_EXPERTS_CONCURRENCE`, defaut 4).

    Mission F5 — CAL-10. Les experts tournaient en serie depuis `555bb2f` (13/06, « Event loop
    is closed » : client async partage entre les boucles des threads). La cause est corrigee
    depuis le 15/11 (`62d7166`, un client par boucle). Un fournisseur qui ne supporte pas
    quatre requetes simultanees se regle ici, sans toucher au code ; 1 redonne la serie.

    Raises:
        ValueError: valeur non entiere ou inferieure a 1 (regle 6 : rien n'est devine).
    """
    brut = os.environ.get("DH_EXPERTS_CONCURRENCE", "").strip()
    if not brut:
        return CONCURRENCE_EXPERTS_DEFAUT
    try:
        valeur = int(brut)
    except ValueError:
        raise ValueError(f"DH_EXPERTS_CONCURRENCE={brut!r} : entier attendu") from None
    if valeur < 1:
        raise ValueError(f"DH_EXPERTS_CONCURRENCE={brut!r} : au moins 1")
    return valeur

# BR-FOOTGUN-FIX : le brief DOIT vivre dans `business_requirements`. La règle vit désormais dans
# une seule source nommée, `app.services.brief_projet` (mission plateforme Fontanel, §2).
from app.services.brief_projet import BR_BRIEF_MIN_CHARS, brief_du_projet, resoudre_brief  # noqa: E402,F401


def resolve_brief_text(
    business_requirements: Optional[str],
    requirements_text: Optional[str],
    description: Optional[str],
    project_id=None,
    execution_id=None,
) -> str:
    """Texte du brief pour l'extraction des BR : `brief_projet.resoudre_brief` (BR-FOOTGUN-FIX)."""
    return resoudre_brief(business_requirements, requirements_text, description,
                          project_id=project_id, execution_id=execution_id).texte


def resume_du_projet_pour_reprise(db, project, execution_id: int) -> str:
    """Résumé du projet passé à Marcus (`project_summary`) quand la phase 1 est sautée.

    Mission plateforme Fontanel (§2) : la reprise prenait `project.description or project.name`
    (projet 140 : 317 caractères, coupés à « On veut passer sur Salesforce pour : »). Le chemin
    normal passe le résumé écrit par Sophie ; la reprise le relit dans son livrable de cette
    exécution (`pm_br_extraction`). Sans ce livrable : le brief complet (source nommée), dit au journal.
    """
    livrable = (
        db.query(AgentDeliverable)
        .filter(AgentDeliverable.execution_id == execution_id,
                AgentDeliverable.deliverable_type == "pm_br_extraction")
        .order_by(AgentDeliverable.id.desc())
        .first()
    )
    if livrable is not None:
        contenu = livrable.content if isinstance(livrable.content, dict) else json.loads(livrable.content or "{}")
        resume = ((contenu.get("content") or {}).get("project_summary") or "").strip()
        if resume:
            return resume
    brief = brief_du_projet(project, execution_id=execution_id)
    logger.warning(
        "[Reprise] execution %s : pas de résumé de Sophie enregistré ; Marcus reçoit le brief "
        "complet (%s, %d caractères) comme résumé du projet", execution_id, brief.source, len(brief.texte))
    return brief.texte or project.name or ""

# Note: Resume capability is limited to Phase 1 (BR validation pause/resume)
# Full phase-by-phase resume was attempted but removed due to complexity

# I1.1.1: Zombie job exclusion — these statuses are legitimate waits, not zombies
ZOMBIE_EXCLUSIONS = [
    ExecutionStatus.WAITING_BR_VALIDATION,
    ExecutionStatus.WAITING_USE_CASE_VALIDATION,
    ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION,
]
ZOMBIE_TIMEOUT_HOURS = 2       # RUNNING executions older than this are zombies
ABANDONED_TIMEOUT_HOURS = 24   # WAITING_* executions older than this are abandoned



def _merge_patched_section(current: dict, patched: dict, section_key: str, logger_=None) -> dict:
    """PATCH-MERGE-001 — merge preservant les cles.

    Le patch LLM est cense renvoyer la section COMPLETE, mais peut omettre des
    cles top-level (exec 159 : automation_design v2 a perdu apex_triggers/
    scheduled_jobs/platform_events — seul flows etait renvoye). Semantique :
    - cle presente dans le patch  -> le patch fait foi (remplace)
    - cle absente du patch        -> on conserve la valeur courante
    """
    if not isinstance(current, dict) or not current:
        return patched
    merged = dict(patched)
    preserved = []
    for key, value in current.items():
        if key not in merged:
            merged[key] = value
            preserved.append(key)
    if preserved and logger_ is not None:
        logger_.warning(
            f"[PATCH-MERGE-001] {section_key}: patch incomplet — cles preservees "
            f"depuis la version courante : {preserved}"
        )
    return merged


def charger_asis_standard(execution_id) -> Dict[str, Any]:
    """Etat des lieux d'une org vierge (`data/standard_salesforce_asis.json`), a la version de
    reference de l'execution.

    Mission versions d'API (18/12/2026) : le fichier portait `Summer '26` / `67.0` en dur (mis a
    jour en juillet). Il ne porte plus de version ; elle vient de `version_salesforce`.
    """
    from app.services.version_salesforce import version_de_l_execution
    chemin = Path(__file__).parent.parent.parent / "data" / "standard_salesforce_asis.json"
    with open(chemin, encoding="utf-8") as f:
        asis = json.load(f)
    ref = version_de_l_execution(execution_id)
    asis.setdefault("_metadata", {})["salesforce_release"] = f"{ref.release} (API {ref.api_version})"
    organisation = asis.setdefault("organization", {})
    organisation["api_version"] = ref.api_version
    organisation["release"] = ref.release
    return asis


class PMOrchestratorServiceV2:
    """
    Refactored orchestrator with atomic BR workflow
    Maintains all essential features from V1
    """
    
    def __init__(self, db: Session):
        self.db = db
        self.temp_dir = Path(tempfile.mkdtemp(prefix="dh_exec_"))
        self.token_tracking = {}  # Per-agent token tracking

    def cleanup_zombie_executions(self) -> Dict[str, Any]:
        """
        I1.1.1: Clean up zombie executions at startup.

        Rules:
        - RUNNING since > ZOMBIE_TIMEOUT_HOURS → FAILED (zombie)
        - WAITING_* since < ABANDONED_TIMEOUT_HOURS → skip (legitimate wait)
        - WAITING_* since > ABANDONED_TIMEOUT_HOURS → FAILED (abandoned)
        """
        now = datetime.now(timezone.utc)
        zombie_cutoff = now - timedelta(hours=ZOMBIE_TIMEOUT_HOURS)
        abandoned_cutoff = now - timedelta(hours=ABANDONED_TIMEOUT_HOURS)
        cleaned = {"zombies": 0, "abandoned": 0, "skipped": 0}

        # 1. RUNNING executions older than zombie cutoff → FAILED
        running_execs = self.db.query(Execution).filter(
            Execution.status == ExecutionStatus.RUNNING,
            Execution.started_at < zombie_cutoff
        ).all()
        for ex in running_execs:
            logger.warning(f"[Zombie Cleanup] Execution {ex.id} RUNNING since {ex.started_at} → marking FAILED")
            ex.status = ExecutionStatus.FAILED
            ex.completed_at = now
            cleaned["zombies"] += 1

        # 2. WAITING_* executions — check age
        for wait_status in ZOMBIE_EXCLUSIONS:
            waiting_execs = self.db.query(Execution).filter(
                Execution.status == wait_status
            ).all()
            for ex in waiting_execs:
                exec_time = ex.started_at or ex.created_at
                if exec_time and exec_time < abandoned_cutoff:
                    logger.warning(
                        f"[Zombie Cleanup] Execution {ex.id} {wait_status.value} since {exec_time} "
                        f"(>{ABANDONED_TIMEOUT_HOURS}h) → marking FAILED (abandoned)"
                    )
                    ex.status = ExecutionStatus.FAILED
                    ex.completed_at = now
                    cleaned["abandoned"] += 1
                else:
                    logger.info(f"[Zombie Cleanup] Execution {ex.id} {wait_status.value} — legitimate wait, skipping")
                    cleaned["skipped"] += 1

        if cleaned["zombies"] or cleaned["abandoned"]:
            self.db.commit()

        logger.info(
            f"[Zombie Cleanup] Done: {cleaned['zombies']} zombies, "
            f"{cleaned['abandoned']} abandoned, {cleaned['skipped']} skipped"
        )
        return cleaned

    async def execute_workflow(
        self,
        execution_id: int,
        project_id: int,
        selected_agents: List[str] = None,
        include_as_is: bool = False,
        sfdx_metadata: Optional[Dict] = None,
        resume_from: Optional[str] = None  # "phase2" to skip Phase 1
    ) -> Dict[str, Any]:
        """
        Main execution method - new atomic workflow
        
        Args:
            execution_id: Execution record ID
            project_id: Project ID
            selected_agents: List of worker agents to include (apex, lwc, admin, etc.)
            include_as_is: Whether to include As-Is analysis (requires SFDX)
            sfdx_metadata: Optional SFDX metadata for As-Is analysis
        """
        # VAGUE 2 / LOT 1a — refus explicite d'un point de reprise BUILD.
        #
        # `retry_routes` posait `resume_from="build_tasks"` et enfilait ce
        # workflow. Aucune branche ne reconnaissait la valeur : elle tombait
        # dans le `if resume_from and resume_from not in (None, "phase1",
        # "phase1_pm")` plus bas, qui saute la phase 1 puis **rejoue le SDS a
        # partir de la phase 2**. Le retry BUILD repayait la chaine SDS.
        #
        # L'appelant est corrige (il enfile `execute_build_task`), mais le repli
        # silencieux reste un piege pour tout futur appelant : on l'arrete ici et
        # on dit pourquoi, plutot que de degrader sans le dire.
        if resume_from in BUILD_RESUME_POINTS:
            raise ValueError(
                f"resume_from={resume_from!r} n'est pas un point de reprise SDS : "
                f"c'est une reprise de phase BUILD. execute_workflow ne sait pas "
                f"la traiter et rejouerait le SDS a partir de la phase 2. "
                f"Utiliser le job ARQ 'execute_build_task', qui reprend les "
                f"TaskExecution non terminees."
            )
        if resume_from is not None and resume_from not in SDS_RESUME_POINTS:
            # VAGUE 3 / §3.5 — refus, la ou la vague 2 se contentait d'un WARNING.
            #
            # Cause commune des douze valeurs mortes : une valeur non reconnue
            # tombait dans le `if resume_from and resume_from not in (None,
            # "phase1", "phase1_pm")` plus bas, c'est-a-dire « saute la phase 1,
            # rejoue a partir de la phase 2 ». Le WARNING de la vague 2 les a
            # rendues visibles ; il ne les a pas empechees, et la plus couteuse
            # est dans le chemin nominal du client (approuver `after_build_code`
            # rejouait toute la chaine SDS).
            #
            # Un point de reprise faux vaut mieux refuse que devine : une
            # exception coute un job en echec, un repli silencieux coute une
            # chaine SDS entiere, facturee, sur un travail deja fait.
            #
            # Le refus est **avant le `try:`** : ce n'est pas un echec
            # d'execution a consigner mais une erreur d'appelant.
            raise ValueError(
                f"resume_from={resume_from!r} n'est pas un point de reprise "
                f"reconnu. Points valides : {sorted(SDS_RESUME_POINTS)}. "
                f"Les reprises de phase BUILD ({sorted(BUILD_RESUME_POINTS)}) "
                f"passent par le job ARQ 'execute_build_task', pas par ce "
                f"workflow. Voir SPEC_VAGUE3 §3.2 pour la correspondance entre "
                f"les valeurs emises par les routes et ces points de reprise."
            )

        # B1 : pose avant le `try:` pour que le `finally:` puisse toujours le
        # reinitialiser, meme si l'execution est introuvable.
        jeton_credits = None
        # GL-10 : pose des l'entree, pour couvrir aussi les appels qui ne
        # passent pas par `_run_agent` (sds_section_writer en phase 4).
        jeton_execution = poser_execution_courante(execution_id)

        try:
            # Get project and execution
            project = self.db.query(Project).filter(Project.id == project_id).first()
            if not project:
                raise ValueError(f"Project {project_id} not found")

            execution = self.db.query(Execution).filter(Execution.id == execution_id).first()
            if not execution:
                raise ValueError(f"Execution {execution_id} not found")

            # CAL-07 — premier point d'arret : une annulation demandee pendant
            # que le job attendait en file ne doit pas se payer une phase 1.
            self._point_d_arret(execution, "le demarrage du workflow")

            # Mission parallélisme SDS (09/12/2026) : un plafond de concurrence invalide arrête
            # l'exécution ici, avant tout appel d'agent (règle 6), et non au milieu d'une phase.
            parallele.verifier_plafonds()

            # B1 : tous les appels LLM de ce run sont factures au proprietaire
            # de l'execution. Couvre aussi les appels qui ne portent pas
            # d'execution_id (sds_section_writer en phase 4).
            jeton_credits = set_credit_owner(execution.user_id)

            # Initialize
            execution.started_at = datetime.now(timezone.utc)
            execution.agent_execution_status = self._init_agent_status(selected_agents or [])
            self.db.commit()

            # State Machine: track granular execution phases
            sm = ExecutionStateMachine(self.db, execution_id)
            try:
                sm.transition_to("queued")
            except Exception as e:
                logger.warning(f"[StateMachine] transition failed: {e}")
                execution.status = ExecutionStatus.RUNNING
            
            
            # CORE-001: Audit log - execution started
            audit_service.log(
                actor_type=ActorType.SYSTEM,
                actor_id="orchestrator",
                action=ActionCategory.EXECUTION_START,
                entity_type="execution",
                entity_id=str(execution_id),
                project_id=project_id,
                execution_id=execution_id,
                extra_data={"selected_agents": selected_agents or [], "resume_from": resume_from}
            )
            # Initialize validation gates
            # self._initialize_validation_gates(execution_id)  # Disabled - model not available
            
            # Results container
            results = {
                "execution_id": execution_id,
                "project_id": project_id,
                "artifacts": {},
                "agent_outputs": {},
                "metrics": {
                    "total_tokens": 0,
                    "tokens_by_agent": {},
                    "execution_times": {}
                }
            }
            
            # BUG-010: Auto-resume from last checkpoint if execution was previously running
            if not resume_from and execution.last_completed_phase:
                last_phase = execution.last_completed_phase
                # VAGUE 1 / FILE C — table publique `CHECKPOINT_TO_RESUME_POINT`,
                # partagee avec `/resume` (PROD-05). Elle vivait ici en local :
                # la route n'y avait pas acces et rendait `phase2` pour tout.
                # VAGUE 3 / §3.1 — la reprise automatique applique la meme regle
                # que la reprise demandee : on repart **a la suite** du dernier
                # qui a reussi, pas au dernier qui a reussi.
                #
                # Les deux premieres lignes disaient `phase2`, commentaire a
                # l'appui : « re-run Phase 2 (UCs in DB, safe to redo) ». Sans
                # danger, oui — mais entierement repaye. Un plantage apres Emma
                # refaisait Olivia ET Emma. Les points d'entree qui manquaient
                # (`phase2_5`, `phase3`) existent desormais.
                #
                # Les valeurs doivent toutes appartenir a SDS_RESUME_POINTS :
                # depuis §3.5 une valeur inconnue leve, donc une entree fausse
                # ici casserait toute reprise automatique. Un test le verifie.
                # Mission F5 — CAL-03 : un checkpoint inconnu leve (CheckpointInconnu),
                # l'execution echoue avec ce motif au lieu de repartir de la phase 1.
                # Mission WBS reprise (16/12/2026) : meme derivation que /retry et /resume
                # (`phase3_5` quand l'etat reel prouve la porte franchie et les ecarts produits).
                auto_resume = point_de_reprise_execution(self.db, execution)
                if auto_resume:
                    logger.info(f"[BUG-010] Auto-resuming from checkpoint '{last_phase}' → resume_from='{auto_resume}'")
                    resume_from = auto_resume

            # Resume support: Phase 1 (BR validation)
            # Architecture validation resume uses dedicated resume_from_architecture_validation method

            # ========================================
            # PHASE 1: Sophie PM - Extract BRs (skip if resuming)
            # ========================================
            if resume_from and resume_from not in (None, "phase1", "phase1_pm"):
                # UX-001: Reset stale agent cards on resume so frontend shows fresh status
                if execution.agent_execution_status:
                    for aid, st in execution.agent_execution_status.items():
                        if st.get("state") not in ("completed",):
                            st["state"] = "waiting"
                            st["message"] = "Waiting..."
                    flag_modified(execution, "agent_execution_status")
                    self.db.commit()

                # Resuming after BR validation or architecture validation
                logger.info(f"[Phase 1] SKIPPED - Resuming from {resume_from} with validated BRs")
                business_requirements = self._get_validated_brs(project_id, execution_id=execution_id)
                self._update_progress(execution, "pm", "completed", 15, f"Using {len(business_requirements)} validated BRs")
                self._save_checkpoint(execution, "phase1_pm")
                logger.info(f"[Phase 1] ✅ Loaded {len(business_requirements)} validated BRs from database")
                
                # Create br_result structure for compatibility with later phases
                br_result = {
                    "success": True,
                    "output": {
                        "content": {
                            "business_requirements": business_requirements,
                            # Mission plateforme Fontanel (§2) : plus `project.description`.
                            "project_summary": resume_du_projet_pour_reprise(self.db, project, execution_id)
                        },
                        "metadata": {"tokens_used": 0}
                    }
                }
                results["artifacts"]["BR_EXTRACTION"] = br_result["output"]
                results["agent_outputs"]["pm_extract"] = br_result["output"]
            else:
                # Normal flow - extract BRs with Sophie
                logger.info("[Phase 1] Sophie PM - Extracting Business Requirements")
                self._update_progress(execution, "pm", "running", 5, "Extracting Business Requirements...")
                try:
                    sm.transition_to("sds_phase1_running")
                except Exception as e:
                    logger.warning(f"[StateMachine] transition failed: {e}")
            
                br_result = await self._run_agent(
                    agent_id="pm",
                    mode="extract_br",
                    input_data={"requirements": resolve_brief_text(
                        project.business_requirements,
                        getattr(project, "requirements_text", None),
                        project.description,
                        project_id=project_id,
                        execution_id=execution_id,
                    )},  # BR-FOOTGUN-FIX: garde-fou brief business_requirements vs description
                    execution_id=execution_id,
                    project_id=project_id
                )
                
                if not br_result.get("success"):
                    raise Exception(f"BR extraction failed: {br_result.get('error')}")
                
                results["artifacts"]["BR_EXTRACTION"] = br_result["output"]
                results["agent_outputs"]["pm_extract"] = br_result["output"]
                business_requirements = br_result["output"]["content"].get("business_requirements", [])
                
                self._track_tokens("pm_extract", br_result["output"], results)
                self._save_deliverable(execution_id, "pm", "br_extraction", br_result["output"])
                
                logger.info(f"[Phase 1] ✅ Extracted {len(business_requirements)} Business Requirements")
                self._update_progress(execution, "pm", "completed", 15, f"Extracted {len(business_requirements)} BRs")
                self._save_checkpoint(execution, "phase1_pm")
                try:
                    sm.transition_to("sds_phase1_complete")
                except Exception as e:
                    logger.warning(f"[StateMachine] transition failed: {e}")

                # ========================================
                # PAUSE FOR BR VALIDATION (if full workflow)
                # ========================================
                # Save extracted BRs to database for client validation
                self._save_extracted_brs(execution_id, project_id, business_requirements)

                # Check if we should pause for BR validation
                # Pause only if other agents (ba) are selected, meaning full workflow requested
                if 'ba' in (selected_agents or []):
                    logger.info(f"[BR Validation] Pausing for client validation - {len(business_requirements)} BRs to review")
                    try:
                        sm.transition_to("waiting_br_validation")
                    except Exception as e:
                        logger.warning(f"[StateMachine] transition failed: {e}")
                        execution.status = ExecutionStatus.WAITING_BR_VALIDATION
                    self.db.commit()
                    
                    return {
                        "execution_id": execution_id,
                        "project_id": project_id,
                        "status": "waiting_br_validation",
                        "brs_extracted": len(business_requirements),
                        "message": f"Extracted {len(business_requirements)} Business Requirements. Waiting for client validation.",
                        "artifacts": results["artifacts"],
                        "metrics": results["metrics"]
                    }
            # ========================================
            # GATE: Validate BRs before Phase 2
            # ========================================
            if not business_requirements:
                # D1 : si l'annulation est demandee, retourner par le chemin
                # cooperatif — l'execution se ferme en CANCELLED, pas en FAILED
                self._annule_si_demandee(execution, "la phase 2")
                logger.error("[GATE] No Business Requirements available - cannot proceed to Phase 2")
                try:
                    sm.transition_to("failed")
                except Exception as e:
                    logger.warning(f"[StateMachine] transition failed: {e}")
                    execution.status = ExecutionStatus.FAILED
                raise Exception("No Business Requirements available. Please ensure Sophie extracts BRs first.")
            logger.info(f"[GATE] ✅ {len(business_requirements)} BRs available - proceeding to Phase 2")

            # Mission WBS reprise (16/12/2026) : reprise AU WBS. Conception en vigueur, couverture
            # d'Emma, ecarts et approbation de Sam conserves ; aucun appel d'Olivia, d'Emma ni de
            # Marcus hors WBS. Refusee si l'etat reel ne la justifie pas (regle 6 : rien n'est
            # devine, la conception non approuvee ne part pas en WBS).
            if resume_from == "phase3_5":
                possible, raison = reprise_wbs_possible(self.db, execution)
                if not possible:
                    raise ValueError(f"Reprise au WBS refusée : {raison}.")
                logger.info(f"[Reprise WBS] Phases 2 à 3.4 sautées — {raison}")
                self._update_progress(execution, "ba", "completed", 42, "Skipped (resume)")
                self._update_progress(execution, "research_analyst", "completed", 72,
                                      "Conservé (reprise au WBS)")
                results["artifacts"].update(self._load_existing_artifacts(execution_id))
                try:
                    sm.transition_to("sds_phase3_running")
                except Exception as e:
                    logger.warning(f"[StateMachine] transition failed: {e}")
                return await self._wbs_puis_experts(
                    project, execution, execution_id, project_id, results, selected_agents,
                    sm, architect_tokens=0, libelle="reprise au WBS")

            # BUG-010: Skip to later phases when resuming past phase 2/3
            if resume_from in ("phase4", "phase5"):
                logger.info(f"[BUG-010] Skipping Phases 2-3 — resuming from {resume_from}")
                self._update_progress(execution, "ba", "completed", 42, "Skipped (resume)")
                self._update_progress(execution, "research_analyst", "completed", 45, "Skipped (resume)")
                self._update_progress(execution, "architect", "completed", 75, "Skipped (resume)")
                loaded_artifacts = self._load_existing_artifacts(execution_id)
                results["artifacts"].update(loaded_artifacts)
                # BUG-011: Ensure state machine reaches sds_phase3_complete before Phase 4
                try:
                    sm.transition_to("sds_phase3_running")
                except Exception:
                    pass
                try:
                    sm.transition_to("sds_phase3_complete")
                except Exception:
                    pass
                return await self._execute_from_phase4(
                    project, execution, execution_id, project_id, results, selected_agents,
                    skip_phase4=(resume_from == "phase5")
                )

            # VAGUE 3 / §3.1 — reprise en phase 2.5 ou 3 : Olivia n'est pas rejouee.
            #
            # Regle retenue (Sam) : « on garde ce qui est termine correctement,
            # et on reprend a la suite du dernier qui a reussi. »
            #
            # Avant, aucun point d'entree n'existait entre `phase2` et `phase4`.
            # Un echec de Marcus a son quatrieme appel — le cas le plus frequent
            # et le plus couteux — ne laissait que `phase2` comme reprise, donc
            # **tous les UC d'Olivia refaits et repayes**. Un echec de Marcus
            # detruisait le travail d'Olivia.
            if resume_from in ("phase2_5", "phase3"):
                uc_stats = self._get_use_case_count(execution_id)
                logger.info(
                    f"[Phase 2] SAUTEE — reprise en {resume_from} : "
                    f"{uc_stats['parsed']} UC relus en base"
                )
                results["artifacts"]["USE_CASES"] = {
                    "artifact_id": "UC-001",
                    "total_ucs": uc_stats["parsed"],
                    "raw_saved": uc_stats["raw_saved"],
                    "metadata": {"tokens_used": 0},
                    "storage": "database-first",
                    "table": "deliverable_items",
                    "resumed": True,
                }
                results["agent_outputs"]["ba"] = results["artifacts"]["USE_CASES"]
                self._update_progress(
                    execution, "ba", "completed", 42,
                    f"{uc_stats['parsed']} UC conserves (reprise)"
                )
                try:
                    sm.transition_to("sds_phase2_running")
                except Exception:
                    pass
                try:
                    sm.transition_to("sds_phase2_complete")
                except Exception:
                    pass
            else:
                # ========================================
                # PHASE 2: Olivia BA - Generate UCs per BR (DATABASE-FIRST)
                # ========================================
                logger.info("[Phase 2] Olivia BA - Generating Use Cases (database-first)")
                self._update_progress(execution, "ba", "running", 18, "Starting Use Case generation...")
                try:
                    sm.transition_to("sds_phase2_running")
                except Exception as e:
                    logger.warning(f"[StateMachine] transition failed: {e}")
            
                ba_tokens_total = 0
                ba_ucs_saved = 0
            
                # F-081: Process BRs in batches of 2 to reduce API calls
                BATCH_SIZE = 2
                total_batches = (len(business_requirements) + BATCH_SIZE - 1) // BATCH_SIZE
                logger.info(f"[Phase 2] Processing {len(business_requirements)} BRs in {total_batches} batches of {BATCH_SIZE}")
            
                # Mission parallélisme SDS (09/12/2026) : un lot ne lit rien des autres (UC
                # numérotés d'après l'id du BR) ; les lots partent en parallèle sous
                # DH_CONCURRENCE_UC, sans amorce (aucune partie commune marquée pour le cache :
                # décision de Sam, 09/12 au soir). La sauvegarde reste immédiate
                # (database-first) et dans l'ordre des BR : chaque lot est enregistré dès que lui
                # et les précédents sont revenus. Une exception (troncature, F1.1) était fatale :
                # elle arrête les lots en attente, et rien n'est enregistré après elle. 1 = série.
                lots_br = [(k, i, business_requirements[i:i + BATCH_SIZE])
                           for k, i in enumerate(range(0, len(business_requirements), BATCH_SIZE))]

                # S7 : maximum de cas par exigence, choisi par le client à la validation des exigences.
                max_cas = noms_cas_usage.cas_par_exigence_de(execution.validation_history)
                besoins_sans_nom = 0

                def _ids_lot(i: int, batch_brs: list) -> list:
                    return [br.get("id", f"BR-{i+j+1:03d}") for j, br in enumerate(batch_brs)]

                def _tache_uc(batch_idx: int, i: int, batch_brs: list):
                    async def tache():
                        br_ids = _ids_lot(i, batch_brs)
                        progress = 18 + ((batch_idx + 1) / total_batches) * 27  # 18-45%

                        self._update_progress(execution, "ba", "running", int(progress),
                                              f"Processing {', '.join(br_ids)} (batch {batch_idx+1}/{total_batches})...")

                        # Send batch or single BR based on count
                        if len(batch_brs) > 1:
                            input_data = {"business_requirements": batch_brs}
                        else:
                            input_data = {"business_requirement": batch_brs[0]}
                        input_data["max_cas_par_exigence"] = max_cas

                        return await self._run_agent(
                            agent_id="ba",
                            input_data=input_data,
                            execution_id=execution_id,
                            project_id=project_id
                        )
                    return tache

                uc_rompu = False

                def _sauver_uc(issue) -> None:
                    nonlocal ba_ucs_saved, ba_tokens_total, uc_rompu, besoins_sans_nom
                    uc_rompu = uc_rompu or not issue.ok
                    if uc_rompu:
                        return
                    _, i, batch_brs = lots_br[issue.indice]
                    uc_result = issue.valeur
                    # For compatibility with existing code, use first BR's id
                    br_id = _ids_lot(i, batch_brs)[0]

                    if uc_result.get("success"):
                        # Extract metadata
                        metadata = uc_result["output"].get("metadata", {})
                        tokens_used = metadata.get("tokens_used", 0)
                        model_used = metadata.get("model", "unknown")
                        exec_time = metadata.get("execution_time_seconds", 0)
                        besoins_sans_nom += metadata.get("besoins_sans_nom", 0)

                        # SAVE IMMEDIATELY TO DATABASE (database-first)
                        saved = self._save_use_cases_from_result(
                            execution_id=execution_id,
                            br_id=br_id,
                            ba_result=uc_result,
                            tokens_used=tokens_used,
                            model_used=model_used,
                            execution_time=exec_time,
                            brs_du_lot=_ids_lot(i, batch_brs),
                        )

                        ba_ucs_saved += saved
                        ba_tokens_total += tokens_used
                        logger.info(f"[Phase 2] {br_id}: {saved} UCs saved to DB")
                    else:
                        logger.warning(f"[Phase 2] {br_id}: Failed - {uc_result.get('error')}")

                issues_uc = await parallele.executer(
                    [_tache_uc(k, i, b) for k, i, b in lots_br], parallele.plafond("uc"), nom="uc",
                    noms=[f"lot {k + 1}/{total_batches} ({', '.join(_ids_lot(i, b))})" for k, i, b in lots_br],
                    arreter_sur=(Exception,), en_ordre=_sauver_uc)
                erreur_uc = parallele.premiere_erreur(issues_uc)
                if erreur_uc is not None:
                    raise erreur_uc
                # S4 : un seul nom par objet entre les lots, avant toute lecture des cas.
                registre, jetons_noms = await self._accorder_noms_objets(
                    execution_id, project_id, {br: k for k, i, b in lots_br for br in _ids_lot(i, b)})
                ba_tokens_total += jetons_noms
                bilan_noms = self._bilan_cas_usage(execution_id, registre, besoins_sans_nom, max_cas)

                # Get final stats from database
                uc_stats = self._get_use_case_count(execution_id)
            
                # Store summary in artifacts (for compatibility)
                results["artifacts"]["USE_CASES"] = {
                    "artifact_id": "UC-001",
                    "total_ucs": uc_stats["parsed"],
                    "raw_saved": uc_stats["raw_saved"],
                    "metadata": {"tokens_used": ba_tokens_total},
                    "storage": "database-first",
                    "table": "deliverable_items",
                    **bilan_noms,
                }
                results["agent_outputs"]["ba"] = results["artifacts"]["USE_CASES"]
                results["metrics"]["tokens_by_agent"]["ba"] = ba_tokens_total
                results["metrics"]["total_tokens"] += ba_tokens_total
            
                # Save summary to deliverables (for backward compatibility)
                self._save_deliverable(execution_id, "ba", "use_cases", results["artifacts"]["USE_CASES"])
            
                logger.info(f"[Phase 2] Saved {uc_stats['parsed']} UCs + {uc_stats['raw_saved']} raw to database")
                self._update_progress(execution, "ba", "completed", 42, f"Generated {uc_stats['parsed']} UCs")
                self._save_checkpoint(execution, "phase2_ba")
                try:
                    sm.transition_to("sds_phase2_complete")
                except Exception as e:
                    logger.warning(f"[StateMachine] transition failed: {e}")

            # ========================================
            # GATE: Validate UCs before Phase 2.5
            # ========================================
            all_ucs_count = uc_stats.get("parsed", 0) + uc_stats.get("raw_saved", 0)
            if all_ucs_count == 0:
                # VAGUE 3 / §3.1 — le message distingue les deux causes. Sur une
                # reprise, Olivia n'a pas echoue : elle n'a simplement pas tourne,
                # et il n'y a rien en base a reprendre. Reprendre plus haut est
                # la seule issue — la dire evite de chercher une panne d'Olivia
                # qui n'a pas eu lieu.
                if resume_from in ("phase2_5", "phase3"):
                    self._annule_si_demandee(execution, f"la reprise en {resume_from}")
                    logger.error(
                        f"[GATE] Reprise en {resume_from} impossible : aucun Use "
                        f"Case en base pour l'execution {execution_id}."
                    )
                    try:
                        sm.transition_to("failed")
                    except Exception as e:
                        logger.warning(f"[StateMachine] transition failed: {e}")
                        execution.status = ExecutionStatus.FAILED
                    raise Exception(
                        f"No Use Cases in database: cannot resume from "
                        f"{resume_from}. Olivia n'a pas produit d'UC pour cette "
                        f"execution — reprendre en 'phase2' pour les generer."
                    )
                self._annule_si_demandee(execution, "la phase 2.5")
                logger.error("[GATE] No Use Cases generated - cannot proceed")
                try:
                    sm.transition_to("failed")
                except Exception as e:
                    logger.warning(f"[StateMachine] transition failed: {e}")
                    execution.status = ExecutionStatus.FAILED
                raise Exception("No Use Cases generated. Business Analyst failed to produce outputs.")
            logger.info(f"[GATE] ✅ {all_ucs_count} UCs available - proceeding to Phase 2.5")

            # Mission porte des cas d'usage (20/12/2026) : revue des UC par le client avant Emma.
            # Posée après Olivia (porte `after_use_cases`, active par défaut) ; reposée sur toute
            # reprise tant qu'elle n'a pas été franchie (redémarrage, reprise d'une exécution FAILED :
            # le checkpoint `phase2_ba` mène à `phase2_5`). Une exécution d'avant la porte (aucune
            # revue ouverte) et une reprise en `phase3` (Emma déjà faite) continuent comme avant.
            if resume_from != "phase3" and self._porte_cas_usage_due(
                    execution, project_id, olivia_vient_de_finir=resume_from not in ("phase2_5", "phase3")):
                return self._poser_porte_cas_usage(execution, project_id, sm, uc_stats, results)
            
            
            # VAGUE 3 / §3.1 — reprise en phase 3 : Emma n'est pas rejouee.
            #
            # Le digest est relu depuis `agent_deliverables`. Sans cette
            # relecture, une reprise `phase3` serait PIRE que `phase2` : Marcus
            # concevrait avec `uc_digest = {}`, donc sans la synthese des UC, et
            # en silence — le repli « Marcus utilisera les UC bruts » ci-dessous
            # est prevu pour un echec d'Emma, pas pour une reprise.
            if resume_from == "phase3":
                uc_digest = self._load_uc_digest(execution_id)
                if uc_digest:
                    logger.info(
                        "[Phase 2.5] SAUTEE — reprise en phase3 : digest d'Emma "
                        "relu en base"
                    )
                    results["artifacts"]["UC_DIGEST"] = {"content": uc_digest}
                else:
                    # Regle 5 : ne pas continuer en pretendant que tout va bien.
                    logger.warning(
                        "[Phase 2.5] Reprise en phase3 mais AUCUN digest d'Emma "
                        "en base : Marcus va travailler sur les UC bruts. "
                        "Reprendre en 'phase2_5' pour le reconstruire."
                    )
                self._update_progress(
                    execution, "research_analyst", "completed", 45,
                    "Digest conserve (reprise)" if uc_digest else "Digest absent (reprise)"
                )
                try:
                    sm.transition_to("sds_phase2_5_running")
                except Exception:
                    pass
                try:
                    sm.transition_to("sds_phase2_5_complete")
                except Exception:
                    pass
            else:
                # ========================================
                # PHASE 2.5: Emma Research Analyst - UC Digest Generation
                # ========================================
                # Emma analyzes ALL UCs and creates a structured digest for Marcus
                # This replaces the old approach of passing raw UCs (limited to 15)
                logger.info("[Phase 2.5] Emma Research Analyst - Generating UC Digest")
                self._update_progress(execution, "research_analyst", "running", 43, "Analyzing Use Cases...")
                try:
                    sm.transition_to("sds_phase2_5_running")
                except Exception as e:
                    logger.warning(f"[StateMachine] transition failed: {e}")
            
                # Get ALL use cases (no limit) and business requirements
                all_use_cases = self._get_use_cases(execution_id, limit=None)
            
                emma_result = await self._run_agent(
                    agent_id="research_analyst",
                    mode="analyze",
                    input_data={
                        "use_cases": all_use_cases,
                        "business_requirements": business_requirements
                    },
                    execution_id=execution_id,
                    project_id=project_id
                )
            
                uc_digest = {}
                emma_tokens = 0
            
                if emma_result.get("success"):
                    uc_digest = emma_result["output"].get("content", {})
                    emma_tokens = emma_result["output"].get("metadata", {}).get("tokens_used", 0)
                
                    # Save Emma's deliverable
                    self._save_deliverable(execution_id, "research_analyst", "uc_digest", emma_result["output"])
                    results["artifacts"]["UC_DIGEST"] = emma_result["output"]
                    results["agent_outputs"]["research_analyst"] = emma_result["output"]
                    results["metrics"]["tokens_by_agent"]["research_analyst"] = emma_tokens
                    results["metrics"]["total_tokens"] += emma_tokens

                    logger.info(f"[Phase 2.5] ✅ UC Digest generated ({len(all_use_cases)} UCs analyzed, {emma_tokens} tokens)")
                    self._update_progress(execution, "research_analyst", "completed", 45, f"Analyzed {len(all_use_cases)} UCs")
                    self._save_checkpoint(execution, "phase2_5_emma")
                else:
                    logger.warning(f"[Phase 2.5] ⚠️ Emma failed: {emma_result.get('error', 'Unknown error')} - Marcus will use raw UCs")
                    self._update_progress(execution, "research_analyst", "failed", 45, "Analysis failed - using fallback")
                    # Fallback: Marcus will receive raw UCs (old behavior)
            
                try:
                    sm.transition_to("sds_phase2_5_complete")
                except Exception as e:
                    logger.warning(f"[StateMachine] transition failed: {e}")

            # PHASE 3: Marcus Architect - 4 Sequential Calls
            # ========================================
            logger.info("[Phase 3] Marcus Architect - Solution Design")
            self._update_progress(execution, "architect", "running", 46, "Retrieving Salesforce metadata...")
            try:
                sm.transition_to("sds_phase3_running")
            except Exception as e:
                logger.warning(f"[StateMachine] transition failed: {e}")
            
            # 3.0: Get Salesforce org metadata (skip for greenfield projects)
            # ARCH-001 fix: Don't attempt SFDX commands for greenfield projects
            # ── FIX-GREENFIELD-001 (10/08/2026) ─────────────────────────
            # Regle posee par Sam : « normalement, is_greenfield, c'est quand
            # tu ne renseignes pas d'org ».
            #
            # Le type de projet est saisi a la main dans l'assistant et n'est
            # JAMAIS revu ensuite. Or une org devient chargee des le premier
            # BUILD reussi. Constate sur l'execution 167 : le projet portait
            # encore "greenfield" alors que 10 champs avaient ete deployes le
            # matin meme — Marcus a produit un etat des lieux d'org VIERGE,
            # ignorant tout l'existant. Sans consequence ici (org de
            # developpement quasi vide), redhibitoire chez un client charge :
            # toute l'analyse d'ecart aurait ete fausse.
            #
            # Le fait qui compte n'est donc pas la case cochee, mais la
            # PRESENCE D'UNE ORG. Sans org renseignee, il n'y a rien a
            # analyser — c'est la definition meme d'un projet vierge.
            # 19/12/2026 : une org connectée par OAuth peut n'avoir aucun utilisateur saisi.
            org_renseignee = org_presente(project)
            type_declare = project and project.project_type == "greenfield"

            is_greenfield = not org_renseignee

            if type_declare != is_greenfield:
                logger.warning(
                    f"[Phase 3.0] Type declare '{project.project_type}' contredit par "
                    f"l'org : {'renseignee' if org_renseignee else 'absente'}. "
                    f"On suit l'org — mode {'greenfield' if is_greenfield else 'existing'}."
                )
            if is_greenfield:
                org_metadata = {}
                org_summary = {"note": "Greenfield project — no existing org to analyze"}
                logger.info("[Phase 3.0] ✅ Greenfield mode — skipping Salesforce metadata retrieval")
            else:
                sf_metadata_result = await self._get_salesforce_metadata(execution_id, project=project)
                if sf_metadata_result["success"]:
                    org_metadata = sf_metadata_result["full_metadata"]
                    org_summary = sf_metadata_result["summary"]
                    self._suivre_l_org(project, org_metadata.get("inventaire"))
                    if org_metadata.get("lectures_en_echec"):
                        self._tracer_degradation(execution_id, "lecture_org_incomplete",
                                                 lecture_org.texte_echecs(org_metadata))
                    logger.info(f"[Phase 3.0] ✅ Salesforce metadata retrieved: {org_summary.get('org_edition', 'Unknown')} edition")
                else:
                    org_metadata = {}
                    org_summary = {"note": "Metadata retrieval failed - proceeding with empty state"}
                    logger.warning(f"[Phase 3.0] ⚠️ Metadata retrieval failed: {sf_metadata_result.get('error', 'Unknown')}")
            
            self._update_progress(execution, "architect", "running", 48, "Starting architecture analysis...")
            architect_tokens = 0
            
            # HELPER: Validate UC Digest is properly parsed (ADDED 19/12/2025)
            def is_digest_valid(digest: dict) -> bool:
                """Check if UC Digest was properly parsed (not just raw data)"""
                if not digest:
                    return False
                # Check for parse error indicators
                if digest.get('parse_error') or digest.get('raw'):
                    return False
                # Check for required structure
                if digest.get('by_requirement'):
                    return True
                return False
            
            # Validate UC Digest before using it
            uc_digest_valid = is_digest_valid(uc_digest)
            if uc_digest and not uc_digest_valid:
                logger.warning("[Phase 3] ⚠️ UC Digest is corrupted (parse_error or missing by_requirement), falling back to raw UCs")
                logger.warning(f"[Phase 3]    Digest keys: {list(uc_digest.keys())}")
            
            # 3.1: As-Is Analysis
            # Check if greenfield — use standard As-Is instead of analyzing org
            if is_greenfield:
                # Load standard Salesforce As-Is (no org to analyze)
                standard_asis = charger_asis_standard(execution_id)

                results["artifacts"]["AS_IS"] = {
                    "artifact_id": "ASIS-001",
                    "content": standard_asis,
                    "metadata": {"tokens_used": 0, "source": "standard_greenfield"}
                }
                self._save_deliverable(execution_id, "architect", "as_is", results["artifacts"]["AS_IS"])
                logger.info("[Phase 3.1] ✅ Greenfield mode — using standard Salesforce As-Is (no org analysis)")
                self._update_progress(execution, "architect", "running", 55,
                                     "Greenfield mode — standard Salesforce baseline")
            else:
                # EXISTING org — run Marcus As-Is analysis as before
                self._update_progress(execution, "architect", "running", 50, "Analyzing Salesforce org...")

                asis_result = await self._run_agent(
                    agent_id="architect",
                    mode="as_is",
                    input_data={
                        "sfdx_metadata": json.dumps(org_metadata),
                        "org_summary": org_summary,
                        "org_info": org_summary
                    },
                    execution_id=execution_id,
                    project_id=project_id
                )

                if asis_result.get("success"):
                    if isinstance(asis_result["output"].get("content"), dict):
                        asis_result["output"]["content"].update(self._faits_de_l_org(org_metadata))
                    results["artifacts"]["AS_IS"] = asis_result["output"]
                    architect_tokens += asis_result["output"]["metadata"].get("tokens_used", 0)
                    self._save_deliverable(execution_id, "architect", "as_is", asis_result["output"])
                    logger.info("[Phase 3.1] ✅ As-Is Analysis (ASIS-001)")
                else:
                    # L'analyse de Marcus manque, pas les faits lus dans l'org : la conception les reçoit quand même.
                    results["artifacts"]["AS_IS"] = {"artifact_id": "ASIS-001", "content": self._faits_de_l_org(org_metadata),
                                                     "note": "Org analysis pending"}
                    self._save_deliverable(execution_id, "architect", "as_is", results["artifacts"]["AS_IS"])
                    self._tracer_degradation(execution_id, "etat_des_lieux_incomplet", str(asis_result.get("error"))[:300])
                    logger.warning("[Phase 3.1] ⚠️ As-Is Analysis failed, using placeholder")
            
            # Gap Analysis moved to Phase 3.4 (after Emma Validate)
            
            # Gap success handling moved to Phase 3.4
            
            # ========================================
            # 3.2: Solution Design — SPLIT INTO 2 CALLS (TRUNC-001)
            # ========================================
            # Call 1: Core (data_model, security, queues, reporting)
            # Call 2: Technical (automation, integration, UI, traceability)
            # Then deep-merge both results
            self._update_progress(execution, "architect", "running", 56, "Designing core data model & security...")
            
            # Use valid digest or fallback to raw UCs
            design_uc_digest = uc_digest if uc_digest_valid else None
            design_use_cases = [] if uc_digest_valid else self._get_use_cases(execution_id, limit=50)
            
            if design_uc_digest:
                logger.info(f"[Phase 3.2] Using UC Digest ({len(design_uc_digest.get('by_requirement', {}))} BRs)")
            else:
                logger.info(f"[Phase 3.2] Using raw UCs ({len(design_use_cases)} UCs)")
            
            # FEAT-CONSTRAINTS-TO-MARCUS : on passe le brief BRUT (qui contient les
            # contraintes/impératifs, ex: Agentforce) que Sophie ne propage pas.
            design_input_base = {
                "project_summary": br_result["output"]["content"].get("project_summary", ""),
                "client_brief": resolve_brief_text(
                    project.business_requirements,
                    getattr(project, "requirements_text", None),
                    project.description,
                    project_id=project_id,
                    execution_id=execution_id,
                ),
                "uc_digest": design_uc_digest,
                "use_cases": design_use_cases,
                "as_is": results["artifacts"].get("AS_IS", {}).get("content", {})
            }
            
            # --- Call 1: Core architecture (data model, security, queues, reporting) ---
            logger.info("[Phase 3.2a] Marcus designing CORE architecture (data model + security)...")
            core_result = await self._run_design_until_parsed(
                "3.2a",
                input_data={**design_input_base, "design_focus": "core"},
                execution_id=execution_id,
                project_id=project_id
            )
            
            erreur_conception = None
            if not core_result.get("success"):
                logger.error(f"[Phase 3.2a] ❌ Core design failed: {core_result.get('error')}")
                # Fallback: try single-shot (old behavior)
                logger.info("[Phase 3.2] Falling back to single-shot design...")
                design_result = await self._run_agent(
                    agent_id="architect",
                    mode="design",
                    input_data=design_input_base,
                    execution_id=execution_id,
                    project_id=project_id
                )
                if design_result.get("success"):
                    results["artifacts"]["ARCHITECTURE"] = design_result["output"]
                    architect_tokens += design_result["output"]["metadata"].get("tokens_used", 0)
                    self._save_deliverable(execution_id, "architect", "solution_design", design_result["output"])
                    logger.info("[Phase 3.2] ✅ Solution Design (single-shot fallback)")
                else:
                    erreur_conception = (f"conception en deux appels : {core_result.get('error')} ; "
                                         f"conception en un appel : {design_result.get('error')}")
            else:
                core_content = core_result["output"].get("content", {})
                core_tokens = core_result["output"]["metadata"].get("tokens_used", 0)
                architect_tokens += core_tokens
                logger.info(f"[Phase 3.2a] ✅ Core design: {len(str(core_content))} chars, {core_tokens} tokens")
                
                # --- Call 2: Technical architecture (automation, integration, UI) ---
                self._update_progress(execution, "architect", "running", 60, "Designing automation, integrations & UI...")
                logger.info("[Phase 3.2b] Marcus designing TECHNICAL architecture (automation + UI)...")
                
                tech_result = await self._concevoir_technique(
                    design_input_base, core_content, execution_id, project_id)
                
                if tech_result.get("success"):
                    tech_content = tech_result["output"].get("content", {})
                    tech_tokens = tech_result["output"]["metadata"].get("tokens_used", 0)
                    architect_tokens += tech_tokens
                    logger.info(f"[Phase 3.2b] ✅ Technical design: {len(str(tech_content))} chars, {tech_tokens} tokens")
                    
                    # --- Deep merge: core sections + tech sections ---
                    merged_design = {}
                    # Core sections (from call 1)
                    for key in ("data_model", "security_model", "queues", "reporting"):
                        if core_content.get(key):
                            merged_design[key] = core_content[key]
                    # Technical sections (from call 2)
                    for key in ("automation_design", "integration_points", "ui_components", 
                                "uc_traceability", "technical_considerations", "risks"):
                        if tech_content.get(key):
                            merged_design[key] = tech_content[key]
                    # Copy any remaining keys from either
                    for src in (core_content, tech_content):
                        for key, val in src.items():
                            if key not in merged_design and val:
                                merged_design[key] = val
                    
                    # Build merged output
                    merged_output = {
                        "content": merged_design,
                        "metadata": {
                            "tokens_used": core_tokens + tech_tokens,
                            "model_used": core_result["output"]["metadata"].get("model_used", "unknown"),
                            "design_mode": "split_2_calls",
                        }
                    }
                    results["artifacts"]["ARCHITECTURE"] = merged_output
                    self._save_deliverable(execution_id, "architect", "solution_design", merged_output)
                    logger.info(f"[Phase 3.2] ✅ Solution Design MERGED (core+tech, {core_tokens + tech_tokens} total tokens)")
                else:
                    # Tech call failed — use core only (partial but better than nothing)
                    logger.warning("[Phase 3.2b] ⚠️ Technical design failed, using core-only design")
                    results["artifacts"]["ARCHITECTURE"] = core_result["output"]
                    self._save_deliverable(execution_id, "architect", "solution_design", core_result["output"])
                    logger.info("[Phase 3.2] ⚠️ Solution Design PARTIAL (core only)")
            
            design_result = {"success": bool(results["artifacts"].get("ARCHITECTURE"))}
            
            if design_result.get("success"):
                logger.info("[Phase 3.2] ✅ Solution Design complete (TRUNC-001 split)")
                
                # ========================================
                # PHASE 3.3: Emma Validate — HITL Coverage Gate (H12)
                # ========================================
                # Emma validates that the solution design covers all UCs
                # 2 zones : >= 70 % pause pour relecture (toujours), < 70 % révision automatique

                self._update_progress(execution, "research_analyst", "running", 68, "Validating UC coverage...")

                # Prepare validation input
                all_use_cases = self._get_use_cases(execution_id, limit=None)
                solution_design = results["artifacts"]["ARCHITECTURE"].get("content", {})

                validate_result = await self._run_agent(
                    agent_id="research_analyst",
                    mode="validate",
                    input_data=self._entree_validation(execution_id, solution_design, all_use_cases,
                                                       uc_digest=uc_digest),
                    execution_id=execution_id,
                    project_id=project_id
                )

                emma_validate_tokens = 0
                if validate_result.get("success"):
                    coverage_report = validate_result["output"].get("content", {})
                    # H12a: Fix field name — Emma returns overall_coverage_score, not coverage_percentage
                    coverage_pct = coverage_report.get("overall_coverage_score",
                                    coverage_report.get("coverage_percentage", 0))
                    emma_validate_tokens = validate_result["output"].get("metadata", {}).get("tokens_used", 0)

                    self._save_deliverable(execution_id, "research_analyst", "coverage_report", validate_result["output"])
                    results["artifacts"]["COVERAGE"] = validate_result["output"]

                    logger.info(f"[Phase 3.3] Emma Validate - Coverage: {coverage_pct}%")

                    # Track tokens
                    results["metrics"]["tokens_by_agent"]["research_analyst"] = results["metrics"]["tokens_by_agent"].get("research_analyst", 0) + emma_validate_tokens
                    results["metrics"]["total_tokens"] += emma_validate_tokens

                    # H12b: Fix field name — Emma returns critical_gaps, not gaps
                    critical_gaps = coverage_report.get("critical_gaps",
                                     coverage_report.get("gaps", []))
                    uncovered_ucs = coverage_report.get("uncovered_use_cases", [])

                    # ── PAUSE : la conception est toujours présentée (décision de Sam du 24/12/2026) ──
                    if coverage_pct >= COVERAGE_MIN_PROCEED:
                        logger.info(f"[Phase 3.3] ⏸️ Coverage {coverage_pct}% — pausing for human validation")

                        # Store coverage data in agent_execution_status for frontend
                        coverage_data = {
                            "approval_type": "architecture_coverage",
                            "coverage_score": coverage_pct,
                            "critical_gaps": critical_gaps,
                            **compte_besoins(coverage_report),
                            "uncovered_use_cases": uncovered_ucs,
                            "revision_count": 0,
                            "max_revisions": MAX_ARCHITECTURE_REVISIONS,
                        }

                        if execution.agent_execution_status is None:
                            execution.agent_execution_status = {}
                        execution.agent_execution_status.setdefault("research_analyst", {})
                        execution.agent_execution_status["research_analyst"]["state"] = "waiting_approval"
                        execution.agent_execution_status["research_analyst"]["extra_data"] = coverage_data
                        execution.agent_execution_status["research_analyst"]["message"] = (
                            f"Coverage {coverage_pct}% — awaiting validation"
                        )
                        flag_modified(execution, "agent_execution_status")

                        try:
                            sm.transition_to("waiting_architecture_validation")
                        except Exception as e:
                            logger.warning(f"[StateMachine] transition failed: {e}")
                            execution.status = ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION
                        self._save_checkpoint(execution, "phase3_3_coverage_gate")

                        logger.info("[Phase 3.3] ⏸️ Execution paused — WAITING_ARCHITECTURE_VALIDATION")
                        return results  # <-- PAUSE: execution stops here

                    # ── Zone 3: AUTO-REVISE (< 70%) ──
                    # Marcus revises automatically, Emma re-validates. Loop up to MAX_ARCHITECTURE_REVISIONS.
                    else:
                        revision_count = 0
                        current_coverage = coverage_pct
                        current_gaps = critical_gaps
                        current_uncovered = uncovered_ucs

                        while current_coverage < COVERAGE_MIN_PROCEED and revision_count < MAX_ARCHITECTURE_REVISIONS:
                            revision_count += 1
                            logger.warning(
                                f"[Phase 3.3] ⚠️ Coverage {current_coverage}% < {COVERAGE_MIN_PROCEED}% "
                                f"— auto-revision {revision_count}/{MAX_ARCHITECTURE_REVISIONS}"
                            )

                            # REVISION-001 -- Mode patch (par section) au lieu de fix_gaps (regenere tout)
                            self._update_progress(execution, "architect", "running", 68,
                                                 f"Patching architecture (attempt {revision_count})...")

                            # Grouper les gaps par section impactee (via CATEGORY_TO_SECTION).
                            gaps_by_section = {}
                            unmapped_gaps = []
                            for gap in current_gaps:
                                category = gap.get("category", "")
                                section_key = CATEGORY_TO_SECTION.get(category)
                                if section_key:
                                    gaps_by_section.setdefault(section_key, []).append(gap)
                                else:
                                    unmapped_gaps.append(gap)

                            if unmapped_gaps:
                                unmapped_cats = sorted({g.get("category", "?") for g in unmapped_gaps})
                                logger.info(
                                    f"[REVISION-001] {len(unmapped_gaps)} gaps with unmapped categories "
                                    f"({unmapped_cats}) skipped this iteration"
                                )

                            if not gaps_by_section:
                                # Rien de patchable -> fallback fix_gaps (filet de securite)
                                logger.warning(
                                    "[REVISION-001] No mappable gaps for patch mode "
                                    "-> fallback to fix_gaps (regenere tout)"
                                )
                                revision_result = await self._run_agent(
                                    agent_id="architect",
                                    mode="fix_gaps",
                                    input_data={
                                        "current_solution": results["artifacts"]["ARCHITECTURE"].get("content", {}),
                                        "coverage_gaps": current_gaps,
                                        "uncovered_use_cases": current_uncovered,
                                        "iteration": revision_count,
                                        "previous_score": current_coverage,
                                    },
                                    execution_id=execution_id,
                                    project_id=project_id
                                )
                                if revision_result.get("success"):
                                    results["artifacts"]["ARCHITECTURE"] = revision_result["output"]
                                    architect_tokens += revision_result["output"]["metadata"].get("tokens_used", 0)
                                    self._save_deliverable(execution_id, "architect", f"solution_design_rev{revision_count}", revision_result["output"])
                                    logger.info(f"[Phase 3.3] Marcus fallback fix_gaps revision {revision_count} completed")
                                else:
                                    logger.warning(f"[Phase 3.3] Marcus fallback fix_gaps revision {revision_count} failed, keeping previous")
                                    break
                            else:
                                # Mode patch : un appel par section impactee.
                                logger.info(
                                    f"[REVISION-001] Patching {len(gaps_by_section)} section(s): "
                                    f"{list(gaps_by_section.keys())} ({sum(len(g) for g in gaps_by_section.values())} gaps)"
                                )
                                arch_artifact = results["artifacts"]["ARCHITECTURE"]
                                current_solution = arch_artifact.get("content", {})
                                if not isinstance(current_solution, dict):
                                    logger.error(
                                        "[REVISION-001] current_solution is not a dict (type=%s) - aborting patch",
                                        type(current_solution).__name__,
                                    )
                                    break

                                patched_solution = dict(current_solution)
                                any_patch_success = False

                                for section_key, section_gaps in gaps_by_section.items():
                                    current_section = patched_solution.get(section_key, {})

                                    patch_result = await self._run_agent(
                                        agent_id="architect",
                                        mode="patch",
                                        input_data={
                                            "section_key": section_key,
                                            "current_section": current_section,
                                            "fix_instructions": section_gaps,
                                        },
                                        execution_id=execution_id,
                                        project_id=project_id,
                                    )

                                    if patch_result.get("success"):
                                        patched_section = patch_result["output"].get("content", {})
                                        # Le mode patch peut retourner soit la section directement,
                                        # soit un wrapper {section_key: {...}}.
                                        if isinstance(patched_section, dict):
                                            if section_key in patched_section and isinstance(patched_section[section_key], dict):
                                                patched_section = patched_section[section_key]
                                            patched_solution[section_key] = _merge_patched_section(
                                                patched_solution.get(section_key, {}), patched_section, section_key, logger
                                            )
                                        else:
                                            logger.warning(
                                                f"[REVISION-001] Patch result for {section_key} "
                                                f"is not a dict, skipping merge"
                                            )
                                            continue

                                        architect_tokens += patch_result["output"].get("metadata", {}).get("tokens_used", 0)
                                        self._save_deliverable(
                                            execution_id, "architect",
                                            f"solution_design_rev{revision_count}_patch_{section_key}",
                                            patch_result["output"],
                                        )
                                        any_patch_success = True
                                        logger.info(
                                            f"[REVISION-001] Patched section '{section_key}' "
                                            f"({len(section_gaps)} gaps) successfully"
                                        )
                                    else:
                                        logger.warning(
                                            f"[REVISION-001] Patch failed for section '{section_key}' "
                                            f"- keeping previous version of this section"
                                        )

                                if not any_patch_success:
                                    logger.error(
                                        f"[REVISION-001] All {len(gaps_by_section)} section patches failed "
                                        f"- aborting revision loop"
                                    )
                                    break

                                # Reconstituer l'artifact avec le solution patche.
                                results["artifacts"]["ARCHITECTURE"]["content"] = patched_solution
                                self._save_deliverable(
                                    execution_id, "architect",
                                    f"solution_design_rev{revision_count}",
                                    {"content": patched_solution, "metadata": arch_artifact.get("metadata", {})},
                                )
                                logger.info(
                                    f"[Phase 3.3] Marcus revision {revision_count} completed "
                                    f"({len(gaps_by_section)} sections patched)"
                                )

                            # Emma re-validates
                            self._update_progress(execution, "research_analyst", "running", 70,
                                                 f"Re-validating coverage (attempt {revision_count})...")

                            revalidate_result = await self._run_agent(
                                agent_id="research_analyst",
                                mode="validate",
                                input_data=self._entree_validation(
                                    execution_id, results["artifacts"]["ARCHITECTURE"].get("content", {}),
                                    all_use_cases),
                                execution_id=execution_id,
                                project_id=project_id
                            )

                            if revalidate_result.get("success"):
                                new_report = revalidate_result["output"].get("content", {})
                                current_coverage = new_report.get("overall_coverage_score",
                                                    new_report.get("coverage_percentage", 0))
                                current_gaps = new_report.get("critical_gaps", new_report.get("gaps", []))
                                current_uncovered = new_report.get("uncovered_use_cases", [])
                                results["artifacts"]["COVERAGE"] = revalidate_result["output"]
                                self._save_deliverable(execution_id, "research_analyst",
                                                      f"coverage_report_rev{revision_count}", revalidate_result["output"])
                                logger.info(f"[Phase 3.3] Re-validation: {current_coverage}%")
                            else:
                                logger.warning("[Phase 3.3] Re-validation failed, using previous score")
                                break

                        # After revision loop — apply zones again
                        if current_coverage >= COVERAGE_MIN_PROCEED:
                            logger.info(f"[Phase 3.3] ⏸️ Coverage {current_coverage}% after revision — pausing for HITL")
                            coverage_data = {
                                "approval_type": "architecture_coverage",
                                "coverage_score": current_coverage,
                                "critical_gaps": current_gaps,
                                **compte_besoins(results["artifacts"].get("COVERAGE", {}).get("content")),
                                "uncovered_use_cases": current_uncovered,
                                "revision_count": revision_count,
                                "max_revisions": MAX_ARCHITECTURE_REVISIONS,
                            }
                            if execution.agent_execution_status is None:
                                execution.agent_execution_status = {}
                            execution.agent_execution_status.setdefault("research_analyst", {})
                            execution.agent_execution_status["research_analyst"]["state"] = "waiting_approval"
                            execution.agent_execution_status["research_analyst"]["extra_data"] = coverage_data
                            execution.agent_execution_status["research_analyst"]["message"] = (
                                f"Coverage {current_coverage}% after {revision_count} revision(s) — awaiting validation"
                            )
                            flag_modified(execution, "agent_execution_status")
                            try:
                                sm.transition_to("waiting_architecture_validation")
                            except Exception as e:
                                logger.warning(f"[StateMachine] transition failed: {e}")
                                execution.status = ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION
                            self._save_checkpoint(execution, "phase3_3_coverage_gate")
                            return results
                        else:
                            # BUG-013: HITL instead of crash — let user decide to proceed or reject
                            logger.warning(
                                f"[Phase 3.3] ⏸️ Coverage {current_coverage}% after "
                                f"{revision_count} revision(s) — pausing for HITL approval"
                            )
                            coverage_data = {
                                "approval_type": "architecture_coverage",
                                "coverage_score": current_coverage,
                                "critical_gaps": current_gaps,
                                **compte_besoins(results["artifacts"].get("COVERAGE", {}).get("content")),
                                "uncovered_use_cases": current_uncovered,
                                "revision_count": revision_count,
                                "max_revisions": MAX_ARCHITECTURE_REVISIONS,
                                "below_minimum": True,
                            }
                            if execution.agent_execution_status is None:
                                execution.agent_execution_status = {}
                            execution.agent_execution_status.setdefault("research_analyst", {})
                            execution.agent_execution_status["research_analyst"]["state"] = "waiting_approval"
                            execution.agent_execution_status["research_analyst"]["extra_data"] = coverage_data
                            execution.agent_execution_status["research_analyst"]["message"] = (
                                f"Coverage {current_coverage}% after {revision_count} revision(s) — awaiting validation"
                            )
                            flag_modified(execution, "agent_execution_status")
                            try:
                                sm.transition_to("waiting_architecture_validation")
                            except Exception as e:
                                logger.warning(f"[StateMachine] transition failed: {e}")
                                execution.status = ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION
                            self._save_checkpoint(execution, "phase3_3_coverage_gate_low")
                            return results

                else:
                    # 15/11/2026 — decision Sam (option 2) : quand la validation
                    # d'Emma PLANTE (panne, reponse illisible), le SDS continue
                    # mais n'est plus presente comme verifie : execution marquee
                    # degradee (rejouable) et alerte admin immediate. Avant, on
                    # ecrivait qu'il avait saute le controle et le client recevait
                    # un SDS dont personne n'avait controle la couverture.
                    self._signaler_validation_emma_impossible(
                        execution_id, validate_result.get('error') or 'erreur inconnue'
                    )
                    self._update_progress(execution, "research_analyst", "completed", 72,
                                          "Contrôle de couverture indisponible — exécution marquée dégradée")
                    
                # ========================================
                # 3.4: Gap Analysis (Compare As-Is vs Final Design) - REORDERED
                # ========================================
                # NOW we do Gap Analysis with the FINAL validated design
                self._update_progress(execution, "architect", "running", 70, "Analyzing implementation gaps...")
                
                # Get the final solution design (original or revised)
                final_solution_design = results["artifacts"]["ARCHITECTURE"].get("content", {})
                
                gap_result = await self._run_agent(
                    agent_id="architect",
                    mode="gap",
                    input_data={
                        "requirements": br_result["output"]["content"].get("business_requirements", []),
                        "uc_digest": design_uc_digest,
                        "use_cases": design_use_cases,
                        "as_is": results["artifacts"].get("AS_IS", {}).get("content", {}),
                        # FIXED: Pass the solution design for proper gap analysis
                        "solution_design": final_solution_design
                    },
                    execution_id=execution_id,
                    project_id=project_id
                )
                
                if gap_result.get("success"):
                    results["artifacts"]["GAP"] = gap_result["output"]
                    architect_tokens += gap_result["output"]["metadata"].get("tokens_used", 0)
                    self._save_deliverable(execution_id, "architect", "gap_analysis", gap_result["output"])
                    logger.info("[Phase 3.4] ✅ Gap Analysis (GAP-001)")
                else:
                    results["artifacts"]["GAP"] = {"artifact_id": "GAP-001", "content": {"gaps": []}}
                    logger.warning("[Phase 3.4] ⚠️ Gap Analysis failed")
                
                # ========================================
                # 3.5: WBS (Break down gaps into tasks)
                # ========================================
                self._update_progress(execution, "architect", "running", 74, "Creating work breakdown...")
                
                # Fusion atelier/studio (06/12) : le WBS reste celui du studio (F1.1a par lots de
                # sections, contrôle de complétude, G2 routé par tâche — décision de Sam du 05/12,
                # « lent et bien »). Mission WBS (07/12) : le lot transverse unique y est remplacé
                # par les passes par destinataire (app/services/wbs_par_destinataire.py), dans le
                # même mode « wbs » de Marcus, avec contrôle transverse par script.
                wbs_result = await self._run_agent(
                    agent_id="architect",
                    mode="wbs",
                    input_data={
                        "gaps": results["artifacts"].get("GAP", {}).get("content", {}),
                        "architecture": results["artifacts"].get("ARCHITECTURE", {}).get("content", {}),
                        "constraints": project.compliance_requirements or project.architecture_notes or ""
                    },
                    execution_id=execution_id,
                    project_id=project_id
                )
                
                self._exiger_wbs(wbs_result)
                results["artifacts"]["WBS"] = wbs_result["output"]
                architect_tokens += wbs_result["output"]["metadata"].get("tokens_used", 0)
                self._save_deliverable(execution_id, "architect", "wbs", wbs_result["output"])
                logger.info("[Phase 3.5] ✅ WBS (WBS-001)")


            else:
                # Mission plateforme Fontanel (16/12/2026, §7) : ici la course continuait avec une
                # conception vide (« Solution Design failed » en avertissement) jusqu'aux experts et
                # au SDS — repli silencieux (règle 6). Elle s'arrête en échec nommé ; le checkpoint
                # reste avant la conception, la reprise repartira en phase 3.
                raise ConceptionNonProduiteError(
                    f"Conception de Marcus non produite ({erreur_conception or 'cause inconnue'}). "
                    "L'exécution s'arrête : couverture, écarts, WBS, experts et SDS ne partent pas "
                    "sans conception.")
            
            
            results["agent_outputs"]["architect"] = {
                "design": results["artifacts"].get("ARCHITECTURE"),
                "as_is": results["artifacts"].get("AS_IS"),
                "gap": results["artifacts"].get("GAP"),
                "wbs": results["artifacts"].get("WBS")
            }
            results["metrics"]["tokens_by_agent"]["architect"] = architect_tokens
            results["metrics"]["total_tokens"] += architect_tokens

            self._update_progress(execution, "architect", "completed", 75, "Architecture complete")
            self._save_checkpoint(execution, "phase3_wbs")
            try:
                sm.transition_to("sds_phase3_complete")
            except Exception as e:
                logger.warning(f"[StateMachine] transition failed: {e}")

            # H12: Phases 4-6 + Finalize extracted to _execute_from_phase4
            return await self._execute_from_phase4(
                project, execution, execution_id, project_id, results, selected_agents
            )
            
        except ExecutionAnnulee as annulation:
            # CAL-07 — ce n'est pas un echec : l'execution s'arrete ou on le lui
            # a demande, au bord d'une phase, et ce qui est produit reste en
            # base. Le dire comme un echec ferait croire a une panne.
            logger.info(f"[Annulation] Execution {execution_id} : {annulation}")
            execution = self.db.query(Execution).filter(
                Execution.id == execution_id
            ).first()
            if execution is not None:
                self._clore_annulee(execution, str(annulation))
            audit_service.log(
                actor_type=ActorType.SYSTEM,
                actor_id="orchestrator",
                action=ActionCategory.EXECUTION_FAIL,
                entity_type="execution",
                entity_id=str(execution_id),
                project_id=project_id,
                execution_id=execution_id,
                success="false",
                error_message=f"annulation demandee : {annulation}",
            )
            return {
                "success": False,
                "cancelled": True,
                "status": "cancelled",
                "execution_id": execution_id,
                "message": str(annulation),
            }
        except Exception as e:
            logger.error(f"Execution {execution_id} failed: {str(e)}")
            import traceback
            traceback.print_exc()

            # D1 : une execution deja terminale n'est jamais reecrite. On rel
            # l'execution en base (l'objet en memoire peut etre stale) et on
            # re-lit l'etat effectif avant de fermer.
            execution = self.db.query(Execution).filter(
                Execution.id == execution_id
            ).first()
            if execution is not None and execution.status in (
                ExecutionStatus.COMPLETED,
                ExecutionStatus.FAILED,
                ExecutionStatus.CANCELLED,
            ):
                logger.info(
                    f"Execution {execution_id} deja terminale ({execution.status.value}) — "
                    f"fermeture ignoree"
                )
                return {
                    "success": False,
                    "execution_id": execution_id,
                    "error": str(e),
                }

            # D1 : si l'annulation est demandee, l'execution ferme en CANCELLED —
            # jamais en FAILED. Le travail deja produit est conserve.
            if execution is not None and execution.cancel_requested_at:
                message = (
                    f"Annulation demandee le {execution.cancel_requested_at.isoformat()} — "
                    f"l'execution ferme avant la phase courante. Le travail deja produit est conserve."
                )
                logger.info(f"[Annulation] Execution {execution_id} : {message}")
                self._clore_annulee(execution, message)
                audit_service.log(
                    actor_type=ActorType.SYSTEM,
                    actor_id="orchestrator",
                    action=ActionCategory.EXECUTION_FAIL,
                    entity_type="execution",
                    entity_id=str(execution_id),
                    project_id=project_id,
                    execution_id=execution_id,
                    success="false",
                    error_message=f"annulation demandee : {message}",
                )
                return {
                    "success": False,
                    "cancelled": True,
                    "status": "cancelled",
                    "execution_id": execution_id,
                    "message": message,
                }

            # CORE-001: Audit log - execution failed
            audit_service.log(
                actor_type=ActorType.SYSTEM,
                actor_id="orchestrator",
                action=ActionCategory.EXECUTION_FAIL,
                entity_type="execution",
                entity_id=str(execution_id),
                project_id=project_id,
                execution_id=execution_id,
                success="false",
                error_message=str(e)
            )
            
            # P7: Error state commit — must not fail silently or leave dirty session
            try:
                try:
                    sm.transition_to("failed")
                except Exception:
                    execution.status = ExecutionStatus.FAILED
                # error_message not in model, using logs instead
                if execution.logs:
                    import json as json_module
                    try:
                        log_list = json_module.loads(execution.logs)
                    except Exception:
                        log_list = []
                else:
                    log_list = []
                    import json as json_module
                log_list.append({"type": "error", "message": str(e), "timestamp": datetime.now(timezone.utc).isoformat()})
                execution.logs = json_module.dumps(log_list)
                execution.completed_at = datetime.now(timezone.utc)
                self.db.commit()
            except Exception as commit_err:
                logger.error(f"Failed to commit FAILED status: {commit_err}")
                self.db.rollback()
            
            return {
                "success": False,
                "execution_id": execution_id,
                "error": str(e)
            }
        finally:
            # B1 : le proprietaire des credits ne survit pas au run.
            if jeton_credits is not None:
                reset_credit_owner(jeton_credits)
            reprendre_execution_courante(jeton_execution)

            # Cleanup temp files
            import shutil
            if self.temp_dir.exists():
                shutil.rmtree(self.temp_dir, ignore_errors=True)


    @staticmethod
    async def _run_sfdx_async(args: List[str], timeout: int = 30, env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess:
        """Run a Salesforce CLI command without blocking the asyncio event loop.

        P3 (May 2026) — wraps the (sync, blocking) ``subprocess.run`` call in a
        thread so that other async jobs (other SDS pipelines, SSE progress,
        DB I/O, …) can keep running during the 30-60 s SFDX call.

        LOT-C (kim:SEC-02) — ``cmd: str`` avec le shell actif est devenu
        ``args: List[str]`` avec ``shell=False``. Les appelants composaient leur
        commande par f-string a partir de l'alias d'org et de noms d'objets :
        tout ce qui arrivait la etait relu par un shell. La signature impose
        desormais la forme sure — on ne peut plus passer une ligne de commande
        a interpreter, seulement une liste d'arguments.
        """
        if isinstance(args, str):
            raise TypeError(
                "_run_sfdx_async attend une liste d'arguments, pas une ligne de "
                "commande (LOT-C : plus de shell)."
            )
        # Mission OAuth My Domain (19/12/2026) : `env` sert à l'état des lieux d'une org B (HOME
        # temporaire, jeton par SF_ACCESS_TOKEN au seul login) ; None = environnement du processus.
        return await asyncio.to_thread(
            subprocess.run, list(args),
            shell=False, capture_output=True, text=True, timeout=timeout, env=env,
        )

    async def _get_salesforce_metadata(self, execution_id: int, project: "Project" = None) -> Dict[str, Any]:
        """
        Retrieve Salesforce org metadata for Marcus as_is analysis.

        Returns:
            Dict with:
            - summary: Condensed info for Marcus prompt
            - full_metadata: Complete data stored in DB
            - success: bool
        """
        # ARCH-001: Skip metadata retrieval for greenfield or non-connected orgs
        if project is None:
            execution = self.db.query(Execution).filter(Execution.id == execution_id).first()
            if execution:
                project = self.db.query(Project).filter(Project.id == execution.project_id).first()
        if project:
            # 19/12/2026 (exécution 201) : le type déclaré n'est plus un motif de refus. La phase 3.0
            # suit l'org quand elle contredit la case cochée (règle posée après l'exécution 167) ;
            # ce test-ci refusait encore un projet « greenfield » à l'org connectée, et Marcus
            # faisait l'état des lieux sur un état vide. Seule l'absence de connexion refuse.
            if not getattr(project, 'sf_connected', False):
                logger.info(f"[Metadata] Skipping SF metadata: project_type={getattr(project, 'project_type', 'unknown')}, sf_connected={getattr(project, 'sf_connected', False)}")
                return {"success": False, "error": "greenfield_or_not_connected", "full_metadata": {}, "summary": {}}

        # VAGUE 2 / LOT 2 — refus explicite quand aucun projet n'est resolu.
        #
        # Le bloc ARCH-001 ci-dessus tente de retrouver le projet depuis
        # l'execution. S'il echoue — execution inconnue, projet supprime — on
        # arrivait ici avec `project is None` et on prenait `salesforce_config`,
        # la config globale. Depuis LOT-E bis cette config n'emprunte plus
        # d'identite : `require("org_alias")` echouera plus bas. Mais elle
        # echouera *apres* avoir traverse le bloc, sur un message parlant de
        # l'org par defaut, alors que le vrai defaut est qu'on ne sait pas de
        # quel projet il s'agit. On le dit ici.
        if project is None:
            logger.error(
                "[Metadata] Aucun projet resolu pour l'execution %s : refus de "
                "retomber sur la configuration Salesforce globale. Une analyse "
                "as-is sans projet n'a pas d'org legitime a interroger.",
                execution_id,
            )
            return {
                "success": False,
                "error": "no_project_resolved",
                "full_metadata": {},
                "summary": {},
            }

        # ARCH-002: Per-project SF config instead of global singleton
        if getattr(project, 'sf_instance_url', None):
            from app.salesforce_config import SalesforceConfig
            sf_cfg = SalesforceConfig.from_project(project)
            logger.info(f"[Metadata] Using per-project SF config: {sf_cfg.instance_url}")
        else:
            # Projet connu mais sans org propre : l'org par defaut du deploiement
            # est un choix legitime (voir EXECUTION.md §6.6). Elle est vide par
            # defaut, et `require("org_alias")` refusera explicitement plus bas.
            logger.info(
                "[Metadata] Projet %s sans sf_instance_url : recours a l'org par "
                "defaut du deploiement.",
                getattr(project, "id", "?"),
            )
            sf_cfg = salesforce_config

        logger.info("[Metadata] Retrieving Salesforce org metadata...")

        metadata = {
            "org_info": {},
            "metadata_types": [],
            "objects": [],
            "installed_packages": [],
            "limits": {},
            "retrieved_at": datetime.now(timezone.utc).isoformat()
        }
        
        async def _lire(cible: str, org_result, kw: Dict[str, Any]) -> Dict[str, Any]:
            """Lectures de l'etat des lieux sur `cible` (utilisateur `sf` du projet, ou alias
            temporaire d'une org OAuth), apres un `sf org display` reussi. `kw` porte l'`env` du
            CLI pour une org OAuth (vide sinon : appel inchange)."""
            org_data = json.loads(org_result.stdout)
            # SEC-15 (diff de la file A) : liste blanche. `sf org display
            # --json` rend `accessToken` — et selon les versions
            # `refreshToken`, `clientId`, `sfdxAuthUrl`. Ce dictionnaire
            # etait copie integralement dans un livrable, donc dans un
            # prompt, donc dans tout ce qui conserve ce prompt. Aucun de ces
            # champs n'est utile a une analyse d'architecture.
            from app.utils.redaction import filtrer_resultat_org_salesforce

            metadata["org_info"] = filtrer_resultat_org_salesforce(
                org_data.get("result", {})
            )
            # S5 : `sf org display` ne donne pas l'édition ; elle se lit dans l'objet Organization.
            valeur, cause = lecture_org.resultat(
                await self._run_sfdx_async(lecture_org.commande_organisation(cible), timeout=30, **kw), dict)
            organisation = lecture_org.decrire_organisation(valeur)
            metadata["org_info"].update(organisation)
            if not organisation.get("edition"):
                lecture_org.noter_echec(metadata, "édition", cause or "absente de la réponse")
            logger.info(f"[Metadata] ✅ Org info retrieved: {metadata['org_info'].get('edition', 'non lue')}")
            # Mission versions d'API (18/12/2026) : cette lecture est la premiere connexion a
            # l'org (decision de Sam). Sa version est memorisee par version_salesforce : le
            # BUILD et le deploiement de l'execution s'en servent sans relire l'org.
            from app.services import version_salesforce
            version_salesforce.memoriser_version_org(
                project, metadata["org_info"].get("apiVersion"))

            # La version de l'org (memorisee ci-dessus ; sinon lue par version_salesforce, qui
            # leve une erreur nommee plutot que de deviner). Avant : la variable globale de config.
            from app.services.version_salesforce import version_de_reference
            metadata["api_version"] = version_de_reference(project).api_version

            # 2. List available metadata types
            types_cmd = [
                "sf", "org", "list", "metadata-types",
                "--api-version", metadata["api_version"],
                "--target-org", cible, "--json",
            ]
            types_result = await self._run_sfdx_async(types_cmd, timeout=60, **kw)
            if types_result.returncode == 0:
                types_data = json.loads(types_result.stdout)
                metadata["metadata_types"] = types_data.get("result", {}).get("metadataObjects", [])
                logger.info(f"[Metadata] ✅ {len(metadata['metadata_types'])} metadata types available")

            # 3. List all objects (standard + custom)
            objets, cause = lecture_org.resultat(
                await self._run_sfdx_async(lecture_org.commande_objets(cible), timeout=60, **kw), list)
            if objets is None:
                lecture_org.noter_echec(metadata, "objets", cause)
                metadata["objects"] = None  # pas lu, et non « aucun »
            else:
                metadata["objects"] = objets
                custom_count = len([o for o in metadata["objects"] if o.endswith("__c")])
                logger.info(f"[Metadata] ✅ {len(metadata['objects'])} objects ({custom_count} custom)")

            # 4. List installed packages (ISV)
            pkg_cmd = [
                "sf", "package", "installed", "list",
                "--target-org", cible, "--json",
            ]
            pkg_result = await self._run_sfdx_async(pkg_cmd, timeout=30, **kw)
            if pkg_result.returncode == 0:
                pkg_data = json.loads(pkg_result.stdout)
                metadata["installed_packages"] = pkg_data.get("result", [])
                logger.info(f"[Metadata] ✅ {len(metadata['installed_packages'])} installed packages")
            else:
                lecture_org.noter_echec(metadata, "paquets installés", lecture_org.resultat(pkg_result, list)[1])

            # 5. Get org limits
            limits_cmd = [
                "sf", "limits", "api", "display",
                "--target-org", cible, "--json",
            ]
            limits_result = await self._run_sfdx_async(limits_cmd, timeout=30, **kw)
            if limits_result.returncode == 0:
                limits_data = json.loads(limits_result.stdout)
                # Only keep key limits
                all_limits = limits_data.get("result", [])
                key_limits = ["DailyApiRequests", "DataStorageMB", "FileStorageMB", "DailyAsyncApexExecutions"]
                metadata["limits"] = {l["name"]: l for l in all_limits if l.get("name") in key_limits}
                logger.info("[Metadata] ✅ Org limits retrieved")

            # 6. BUG-047: Describe key standard objects (Case, Contact, Account, Lead, Opportunity)
            # This gives Marcus the actual fields available, preventing redundant custom fields
            key_objects = ["Case", "Contact", "Account", "Lead", "Opportunity"]
            metadata["object_fields"] = {}
            for obj_name in key_objects:
                try:
                    describe_cmd = [
                        "sf", "sobject", "describe", "--sobject", obj_name,
                        "--target-org", cible, "--json",
                    ]
                    describe_result = await self._run_sfdx_async(describe_cmd, timeout=30, **kw)
                    if describe_result.returncode == 0:
                        describe_data = json.loads(describe_result.stdout)
                        fields = describe_data.get("result", {}).get("fields", [])
                        # Extract key field info (name, type, label, nillable, createable)
                        metadata["object_fields"][obj_name] = [
                            {
                                "name": f.get("name"),
                                "type": f.get("type"),
                                "label": f.get("label"),
                                "nillable": f.get("nillable"),
                                "createable": f.get("createable"),
                                "referenceTo": f.get("referenceTo", []),
                                **({"valeurs": [v.get("label") for v in f.get("picklistValues") or [] if v.get("active")][:40]}
                                   if f.get("picklistValues") else {})
                            }
                            for f in fields
                            if f.get("createable") or f.get("name") in ["Id", "Name", "CreatedDate", "LastModifiedDate"]
                        ]
                        logger.info(f"[Metadata] ✅ {obj_name}: {len(metadata['object_fields'][obj_name])} fields")
                except Exception as e:
                    logger.warning(f"[Metadata] ⚠️ Could not describe {obj_name}: {e}")

            # 29/12 (206) : ce que le client a déjà construit, nommément.
            from app.services import inventaire_org

            async def _requete(soql: str, outillage: bool):
                r = await self._run_sfdx_async(["sf", "data", "query", "--query", soql, "--target-org", cible, "--json",
                                                *(["--use-tooling-api"] if outillage else [])], timeout=60, **kw)
                valeur, cause = lecture_org.resultat(r, dict)
                return (None, cause) if valeur is None else (valeur.get("records") or [], None)
            metadata["inventaire"] = await inventaire_org.lire(_requete)
            inventaire_org.ajouter_valeurs(metadata["inventaire"], metadata["object_fields"])
            for rubrique, cause in metadata["inventaire"]["non_lu"].items():
                lecture_org.noter_echec(metadata, f"inventaire, {rubrique}", cause)

            # Create summary for Marcus
            summary = self._create_metadata_summary(metadata)

            # Store full metadata in DB as a deliverable.
            # 23/12/2026 (agent fantôme du fil) : au nom de Marcus (« architect »), qui fait l'analyse de
            # l'existant. Avant : « system », clé absente du registre des agents → agent_id NULL et
            # « Unknown agent » dans le fil (202, 203). Le lecteur (like '%salesforce_metadata') est inchangé.
            self._save_deliverable(
                execution_id=execution_id,
                agent_id="architect",
                deliverable_type="salesforce_metadata",
                content={
                    "full_metadata": metadata,
                    "summary": summary
                }
            )
            logger.info("[Metadata] ✅ Full metadata stored in DB")

            return {
                "success": True,
                "summary": summary,
                "full_metadata": metadata
            }

        try:
            from app.services import version_salesforce

            # Org A : l'utilisateur du projet est authentifie dans `sf` (inchange).
            cible = sf_cfg.org_alias
            org_result = None
            if cible:
                org_cmd = ["sf", "org", "display", "--target-org", cible, "--json"]
                org_result = await self._run_sfdx_async(org_cmd, timeout=30)
                if org_result.returncode == 0:
                    return await _lire(cible, org_result, {})

            # Mission OAuth My Domain (19/12/2026, 14 h 01) : une org connectee par OAuth (B)
            # recoit un acces `sf` temporaire le temps de l'etat des lieux ; une org connectee par
            # le jeton du wizard (C) est refusee nommement ; sans identifiant, comme avant.
            nature, identifiant = await asyncio.to_thread(
                version_salesforce.nature_de_l_identifiant, project)
            if nature == "connected_app":
                from app.services.etat_des_lieux_oauth import (
                    EtatDesLieuxOAuthRefuse, session_sf_oauth,
                )
                try:
                    async with session_sf_oauth(project, execution_id, identifiant,
                                                self._run_sfdx_async) as (alias, env):
                        org_cmd = ["sf", "org", "display", "--target-org", alias, "--json"]
                        org_result = await self._run_sfdx_async(org_cmd, timeout=30, env=env)
                        if org_result.returncode != 0:
                            raise EtatDesLieuxOAuthRefuse(
                                "org_oauth_org_display_refuse",
                                f"sf org display sur l'alias temporaire a echoue "
                                f"({org_result.returncode}) : {(org_result.stderr or '')[:200]}")
                        return await _lire(alias, org_result, {"env": env})
                except EtatDesLieuxOAuthRefuse as e:
                    logger.error("[Metadata] ❌ org OAuth du projet %s : %s",
                                 getattr(project, "id", "?"), e)
                    return {"success": False, "summary": {}, "full_metadata": {}, "error": str(e)}
            if nature == "jeton_d_acces":
                logger.error("[Metadata] ❌ org du projet %s connectee par jeton d'acces (wizard) : "
                             "pas d'etat des lieux possible", getattr(project, "id", "?"))
                return {"success": False, "summary": {}, "full_metadata": {},
                        "error": "org_connectee_par_jeton: l'org a ete connectee par un jeton "
                                 "d'acces, qui expire sans pouvoir etre renouvele — reconnectez "
                                 "votre org par OAuth (Parametres du projet → Salesforce → OAuth)"}

            # LOT-E bis : depuis le retrait des identites codees en dur,
            # `org_alias` peut valoir None. On refuse ici, avec un message
            # explicite (capte par le `except Exception` en fin de bloc), plutot
            # que de passer None au CLI `sf`.
            sf_cfg.require("org_alias")
            # Mission org/version (18/12/2026) : une org non authentifiee dans `sf` et sans
            # identifiant OAuth. Avant, les six commandes echouaient l'une apres l'autre et
            # l'etat des lieux rendait `success: True` avec 0 objet et 0 paquet : Marcus
            # concevait sur une org vide. Regle 6 : on le dit.
            motif = (org_result.stderr or org_result.stdout or "")[:200]
            logger.error("[Metadata] ❌ org du projet %s non authentifiee dans sf : %s",
                         getattr(project, "id", "?"), motif)
            return {"success": False, "summary": {}, "full_metadata": {},
                    "error": f"org_non_authentifiee_dans_sf: sf org display a echoue "
                             f"({org_result.returncode}) : {motif}"}

        except subprocess.TimeoutExpired:
            logger.error("[Metadata] ❌ Timeout retrieving metadata")
            return {"success": False, "summary": {}, "full_metadata": {}, "error": "Timeout"}
        except Exception as e:
            logger.error(f"[Metadata] ❌ Error: {str(e)}")
            return {"success": False, "summary": {}, "full_metadata": {}, "error": str(e)}
    
    def _suivre_l_org(self, project, inventaire: Optional[Dict]) -> None:
        """Un projet déclaré neuf dont l'org porte déjà du travail devient « existing » : la fiche lue par les agents, le
        document et le BUILD (qui ne règle jamais une org en service) suivent ce champ."""
        from app.models.project import ProjectType
        from app.services import inventaire_org
        if inventaire_org.deja_construite(inventaire) and project.project_type != ProjectType.EXISTING.value:
            logger.warning(f"[Phase 3.0] Projet {project.id} déclaré neuf, org déjà construite : traité comme existant")
            project.project_type = ProjectType.EXISTING.value
            self.db.commit()

    @staticmethod
    def _faits_de_l_org(metadata: Dict) -> Dict[str, Any]:
        """Ce qui a été lu, sans passer par le modèle : inventaire et identité de l'org (section 5, conception)."""
        info = metadata.get("org_info") or {}
        inv = metadata.get("inventaire")
        return {"inventaire": inv, "organization": {k: v for k, v in {
            "edition": info.get("edition"), "api_version": metadata.get("api_version"), "sandbox": info.get("isSandbox"),
            "time_zone": ((inv or {}).get("partage_standard") or {}).get("TimeZoneSidKey")}.items() if v is not None}} if inv else {}

    def _create_metadata_summary(self, metadata: Dict) -> Dict:
        """Create a condensed summary of metadata for Marcus prompt"""
        org_info = metadata.get("org_info", {})
        objets = metadata.get("objects")  # None : pas lus (S5), à ne pas confondre avec une org vide
        personnalises = [o for o in objets or [] if o.endswith("__c")]
        echecs = lecture_org.texte_echecs(metadata)
        
        summary = {
            "org_edition": org_info.get("edition", "not read"),
            "org_type": org_info.get("instanceName", "not read"),
            "is_sandbox": org_info.get("isSandbox"),
            "api_version": metadata.get("api_version") or org_info.get("apiVersion"),
            "username": org_info.get("username", ""),
            "instance_url": org_info.get("instanceUrl", ""),
            
            # Object counts
            "total_objects": None if objets is None else len(objets),
            "custom_objects": personnalises,
            "custom_object_count": None if objets is None else len(personnalises),
            
            # Installed packages
            "installed_packages": [
                {"name": p.get("SubscriberPackageName", ""), "namespace": p.get("SubscriberPackageNamespace", "")}
                for p in metadata.get("installed_packages", [])
            ],
            
            # Key limits
            "limits": {
                name: {"max": info.get("max", 0), "remaining": info.get("remaining", 0)}
                for name, info in metadata.get("limits", {}).items()
            },
            
            # Metadata capabilities
            "available_metadata_types": len(metadata.get("metadata_types", [])),
            
            # BUG-047: Include standard object fields for Marcus
            "standard_object_fields": {
                obj_name: [
                    {"name": f["name"], "type": f["type"], "label": f["label"]}
                    for f in fields[:50]  # Top 50 fields per object
                ]
                for obj_name, fields in metadata.get("object_fields", {}).items()
            },
            
            # Note for Marcus
            "note": "Standard object fields (Case, Contact, Account, Lead, Opportunity) included above. Use these before creating custom fields."
        }
        if echecs:
            summary["not_read"] = f"NOT READ, say so and never conclude that the org is empty: {echecs}"
        
        return summary

    async def _concevoir_technique(self, base: dict, coeur: dict, execution_id: int, project_id: int) -> dict:
        """S3 (23/12/2026) : conception technique de Marcus, en un appel ou en deux.

        L'exécution 202 (82 cas d'usage) a été perdue : sortie coupée à 128 000 jetons. Au-delà de
        `UC_CONCEPTION_EN_DEUX` cas d'usage, les automatisations partent d'abord, puis interfaces,
        intégrations et traçabilité, qui les reçoivent en contexte. En dessous, un seul appel comme
        avant ; s'il est malgré tout coupé, il est refait en deux au lieu d'arrêter l'exécution.
        """
        contexte = {"data_model": coeur.get("data_model", {}), "security_model": coeur.get("security_model", {}),
                    "queues": coeur.get("queues", [])}

        async def appel(phase: str, focus: str, ctx: dict) -> dict:
            return await self._run_design_until_parsed(
                phase, input_data={**base, "design_focus": focus, "data_model_context": ctx},
                execution_id=execution_id, project_id=project_id)

        n_uc = _nombre_cas_usage(base)
        if n_uc <= UC_CONCEPTION_EN_DEUX:
            self._troncature_rattrapable = True
            try:
                return await appel("3.2b", "technical", contexte)
            except troncature.SortieTronqueeError as exc:
                logger.warning(f"[Phase 3.2b] conception technique coupée ({n_uc} cas d'usage) : refaite en deux appels. {exc}")
            finally:
                self._troncature_rattrapable = False
        else:
            logger.info(f"[Phase 3.2b] {n_uc} cas d'usage > {UC_CONCEPTION_EN_DEUX} : conception technique en deux appels")

        contenu: Dict[str, Any] = {}
        jetons, premier = 0, None
        for phase, focus, sections in (("3.2b1", "technical_automation", ("automation_design",)),
                                       ("3.2b2", "technical_interfaces", SECTIONS_INTERFACES)):
            r = await appel(phase, focus, {**contexte, **contenu})
            if not r.get("success"):
                return r
            recu = r["output"].get("content", {})
            # Une partie ne rend que ses sections : une clé vide de l'autre moitié ne doit rien écraser.
            contenu.update({s: recu[s] for s in sections if recu.get(s)})
            exigee = sections[0] if focus == "technical_automation" else "uc_traceability"
            if not contenu.get(exigee):
                return {"success": False, "error": f"Phase {phase} : section {exigee} absente de la réponse"}
            jetons += r["output"].get("metadata", {}).get("tokens_used", 0)
            premier = premier or r
        return {**premier, "output": {**premier["output"], "content": contenu,
                                      "metadata": {**premier["output"].get("metadata", {}), "tokens_used": jetons}}}

    async def _run_design_until_parsed(self, phase: str, input_data: dict,
                                       execution_id: int, project_id: int,
                                       attempts: int = 2) -> dict:
        """Appel de conception de Marcus (3.2a / 3.2b) dont la réponse doit être lisible.

        Un JSON illisible revient de l'agent en succès avec un contenu
        `{"raw", "parse_error"}` ; la fusion core + tech le prenait alors pour une
        conception technique vide (exécution 8 : automation_design perdu, score 85,0).
        On refait l'appel une fois ; si la réponse reste illisible, l'appel est
        rendu en échec pour que les replis existants (single-shot, core seul)
        s'appliquent au lieu d'une fusion silencieuse.
        """
        result = {"success": False, "error": "not run"}
        for attempt in range(1, attempts + 1):
            result = await self._run_agent(
                agent_id="architect",
                mode="design",
                input_data=input_data,
                execution_id=execution_id,
                project_id=project_id
            )
            if not result.get("success"):
                return result
            content = (result.get("output") or {}).get("content")
            if not (isinstance(content, dict) and "parse_error" in content and "raw" in content):
                return result
            logger.warning(
                f"[Phase {phase}] ⚠️ Design response unparseable (attempt {attempt}/{attempts}): "
                f"{str(content.get('parse_error'))[:200]}"
            )
        return {"success": False, "error": f"Phase {phase}: design response unparseable after {attempts} attempts"}

    @staticmethod
    def _delai_enveloppe(agent_id: str, mode: Optional[str] = None,
                         input_data: Optional[Dict[str, Any]] = None) -> int:
        """Délai (s) de l'enveloppe asyncio.wait_for d'un appel d'agent (dynamic timeout).

        Fusion 06/12 : le délai de transport est lu pour la tâche (`mode`), routée par
        `routage_par_tache` (G2) : le WBS de Marcus part sur Bolt quel que soit le profil.
        Avant, l'enveloppe de l'architecte (1 800 s) ignorait ce routage alors que le WBS
        de 196 sur Bolt a pris 1 818 s (G2, rejeu hors orchestrateur).
        """
        timeout_seconds = 600  # Default 10 min
        if agent_id == "research_analyst":
            timeout_seconds = 3600  # 60 min for all Emma modes (large projects)
        elif agent_id == "architect":
            # Atelier 28/11 (exec. 25, Opus 5.5) : un appel de 128 000 jetons a dure 913 s et a ete
            # abandonne a 900 s. Les appels « design » durent 10-11 min : marge portee a 30 min.
            timeout_seconds = 1800  # 30 min for architecture
        elif agent_id in ("qa", "data", "trainer", "devops"):
            # ELENA-TIMEOUT-001 : Phase 4 SDS experts (Elena/Aisha/Lucas/Jordan)
            # produisent de grosses sections avec un large contexte. STREAM-001 a
            # supprime le timeout HTTP interne d'Anthropic (~10 min) qui marquait
            # Elena "failed" alors que le LLM repondait apres ; mais ce wrapper
            # asyncio.wait_for externe est independant du streaming et coupait
            # toujours a 600s. On l'aligne sur les autres agents a gros contexte.
            timeout_seconds = 1200  # 20 min for SDS expert sections
            # Correctifs Vauclerc, lot C : la spec d'Elena n'est pas UN appel mais un socle, des
            # lots (en parallèle sous un plafond) et un complément éventuel. 1 200 s ne
            # couvraient pas 198 (socle 283 s + 10 lots en série de 230-300 s).
            if agent_id == "qa" and mode == "spec":
                from app.services import elena_decoupe
                timeout_seconds = max(timeout_seconds, elena_decoupe.delai_spec(input_data))

        # AGENT-TIMEOUT-002 (28/11/2026, atelier) : l'enveloppe ne doit jamais
        # couper avant le delai de lecture du fournisseur. Sur Inkling (gpu_local,
        # 1 800 s), l'architecte etait coupe a 900 s alors que l'appel aboutissait :
        # conception 3.2a et WBS 3.5 perdues sur les executions 7, 8 et 9, et le
        # fil continuait de charger le Spark. Marge de 120 s pour la preparation
        # du prompt et l'analyse du JSON. Inchange quand le transport ne depasse pas
        # l'enveloppe (cas Anthropic, 600 s).
        try:
            from app.services.llm_router_service import get_llm_router
            transport_s = get_llm_router().get_transport_timeout_for_agent(agent_id, tache=mode)
            if transport_s > timeout_seconds:
                timeout_seconds = transport_s + 120
        except Exception as e:
            logger.warning(f"[AGENT-TIMEOUT-002] transport timeout lookup failed: {e}")
        # Mission WBS (07/12) : le WBS n'est pas UN appel mais une chaîne (lots de conception puis
        # passes par destinataire : 16 appels sur 196), chacun déjà borné par le délai de transport
        # et par la détection de troncature. Une enveloppe d'un seul appel (2 520 s mesurés) le
        # coupait ; la seule borne au-dessus de la chaîne est celle du job (tâche « architecture »).
        if agent_id == "architect" and mode == "wbs":
            from app.workers.job_timeout import delai_tache
            timeout_seconds = max(timeout_seconds, delai_tache("architecture"))
        return timeout_seconds

    async def _run_agent(
        self,
        agent_id: str,
        input_data: Dict,
        execution_id: int,
        project_id: int,
        mode: Optional[str] = None
    ) -> Dict[str, Any]:
        """Run an agent via direct import (P3: no subprocess)"""
        # B1 : proprietaire des credits pose pour toute la duree de l'agent.
        # Les agents passent `execution_id` a `generate_llm_response`, qui
        # resout deja `executions.user_id` ; cette variable de contexte couvre
        # en plus les appels du meme run qui ne portent pas d'execution_id.
        jeton_credits = set_credit_owner(self._proprietaire_credits(execution_id))
        # GL-10 : meme portee que le proprietaire des credits — tout ce que cet
        # agent declenche appartient a cette execution, y compris ses requetes
        # RAG.
        jeton_execution = poser_execution_courante(execution_id)
        # F4.1 : les questions de cet agent à un autre passent par ce médiateur, lié à cette
        # exécution et à ce projet (tours, crédits et délai comptés pour cette tâche).
        from app.services import questions_agents
        jeton_mediateur = questions_agents.poser_mediateur(questions_agents.Mediateur(
            execution_id=execution_id, project_id=project_id, demandeur=agent_id, mode=mode))
        try:
            # F1.1 : registre des réponses tronquées de cet appel d'agent.
            with troncature.registre() as troncatures:
                resultat = await self._run_agent_interne(
                    agent_id, input_data, execution_id, project_id, mode
                )
            if troncatures:
                self._arreter_sur_troncature(execution_id, agent_id, mode, troncatures)
            return resultat
        finally:
            questions_agents.retirer_mediateur(jeton_mediateur)
            reprendre_execution_courante(jeton_execution)
            reset_credit_owner(jeton_credits)

    @staticmethod
    def _exiger_wbs(wbs_result: Dict[str, Any]) -> None:
        """Mission F1 — F1.1(a) : un WBS absent ou incomplet arrête l'exécution.

        Avant : un avertissement de journal, puis les experts et le BUILD partaient
        sans WBS (règle 6 : jamais de repli silencieux).
        """
        if not wbs_result.get("success"):
            raise WbsNonProduitError(
                f"WBS non produit : {wbs_result.get('error') or 'erreur inconnue'}. "
                "L'exécution s'arrête : les étapes suivantes ne partent pas sans WBS complet.")

    def _arreter_sur_troncature(
        self, execution_id: int, agent_id: str, mode: Optional[str], troncatures: List[Dict]
    ) -> None:
        """F1.1 (issue c) : alerte admin puis arrêt — la sortie tronquée n'est pas transmise.

        L'exception remonte jusqu'à `execute_workflow`, qui passe l'exécution en échec avec
        ce message (journal de l'exécution, lu par le studio).
        """
        message = troncature.message_client(agent_id, mode, troncatures)
        if mode == "design" and getattr(self, "_troncature_rattrapable", False):
            # S3 : l'appel va être refait en deux ; l'alerte « exécution arrêtée » serait fausse.
            raise troncature.SortieTronqueeError(message, troncatures)
        try:
            from app.services import admin_alert_service
            admin_alert_service.alerter_admin(
                "Réponse tronquée : exécution arrêtée",
                f"Exécution {execution_id} : {message} Détail : {troncatures}",
                cle_deduplication=f"troncature-{execution_id}-{agent_id}-{mode}",
                execution_id=execution_id,
            )
        except Exception as e:  # l'alerte ne doit pas masquer l'arrêt
            logger.error(f"[F1.1] alerte admin impossible : {e}")
        raise troncature.SortieTronqueeError(message, troncatures)

    def _retour_client(
        self, execution_id: int, agent_id: str, mode: Optional[str], input_data: Dict
    ) -> Optional[str]:
        """Bloc de retour client pour cet appel (UI lot A / A3), ou None."""
        from app.services.retour_client import retour_client_pour

        execution = self.db.query(Execution).filter(Execution.id == execution_id).first()
        if execution is None:
            return None
        retour = retour_client_pour(
            execution.validation_history, agent_id, mode, input_data
        )
        if retour:
            logger.info(
                "[RetourClient] execution %s : retour client injecte dans le "
                "prompt de %s (mode=%s, %d caracteres)",
                execution_id, agent_id, mode, len(retour),
            )
        return retour

    def _fiche_projet(self, execution_id: int, project_id: int) -> Optional[str]:
        """Correctifs Vauclerc, lot D — bloc « fiche projet en vigueur », relu en base (pas
        l'objet `Project` de la session, qui peut être périmé). Une fiche illisible n'arrête pas
        l'agent mais est tracée en ERREUR et sur l'exécution (règle 6 : jamais en silence)."""
        from app.services import fiche_projet
        try:
            return fiche_projet.bloc_prompt(fiche_projet.lire(self.db, project_id))
        except Exception as e:
            logger.error(f"[Vauclerc D] fiche du projet {project_id} illisible : {e}")
            self._tracer_degradation(execution_id, "fiche_projet_illisible", str(e))
            return None

    def _faits_projet(self, execution_id: int, project_id: int) -> Optional[str]:
        """F1.4 — bloc « faits établis du projet » pour le prompt, ou None.

        Un registre illisible n'arrête pas l'agent, mais il est tracé en ERREUR et
        sur l'exécution (règle 6 : jamais en silence).
        """
        from app.services import registre_projet
        try:
            return registre_projet.bloc_prompt(
                registre_projet.construire(self.db, project_id, execution_id))
        except Exception as e:
            logger.error(f"[F1.4] registre du projet {project_id} illisible : {e}")
            self._tracer_degradation(execution_id, "registre_projet_illisible", str(e))
            return None

    def _savoir_faire(self, agent_id: str, mode: Optional[str], texte_tache: str, execution_id: int) -> list:
        """F4.2 — leçons admises pour cet agent, ce mode et cette tâche. Un dépôt illisible
        n'arrête pas l'agent, mais il est tracé sur l'exécution (jamais en silence)."""
        from app.services import savoir_faire
        try:
            return savoir_faire.lecons_pour(agent_id, mode, texte_tache)
        except Exception as e:
            logger.error(f"[F4.2] savoir-faire illisible : {e}")
            self._tracer_degradation(execution_id, "savoir_faire_illisible", str(e))
            return []

    def _controler_faits_projet(self, execution_id: int) -> None:
        """F1.4 — une conception qui réintroduit sans le dire un élément fusionné est
        tracée sur l'exécution et signalée à l'admin. Le défaut de 196 était que ce
        conflit n'était soumis à personne."""
        from app.services import registre_projet
        execution = self.db.query(Execution).filter(Execution.id == execution_id).first()
        if execution is None:
            return
        reg = registre_projet.construire(self.db, execution.project_id, execution_id)
        derniere = (reg.versions.get("conception") or {}).get("id")
        muettes = [r for r in reg.reintroductions if not r.declaree and r.livrable_id == derniere]
        if not muettes:
            return
        detail = "; ".join(
            f"{r.element} (fusionné par {r.fusion_ad}, livrable {r.fusion_livrable_id}) "
            f"réapparaît dans le livrable {r.livrable_id} sans décision qui le dise"
            for r in muettes)
        logger.error(f"[F1.4] Execution {execution_id} : {detail}")
        self._tracer_degradation(execution_id, "reintroduction_non_declaree", detail)
        try:
            from app.services import admin_alert_service
            admin_alert_service.alerter_admin(
                f"Réintroduction non déclarée — exécution {execution_id}", detail,
                cle_deduplication=f"f14-reintro-{execution_id}-{derniere}",
                execution_id=execution_id,
            )
        except Exception as e:  # l'alerte ne doit pas masquer la trace
            logger.error(f"[F1.4] alerte admin impossible : {e}")

    def _proprietaire_credits(self, execution_id: int) -> Optional[int]:
        """`executions.user_id` — a qui les appels LLM de ce run sont factures."""
        execution = self.db.query(Execution).filter(Execution.id == execution_id).first()
        if execution is None:
            logger.warning(
                "[B1] execution %s introuvable : aucun proprietaire de credits",
                execution_id,
            )
            return None
        return execution.user_id

    async def _run_agent_interne(
        self,
        agent_id: str,
        input_data: Dict,
        execution_id: int,
        project_id: int,
        mode: Optional[str] = None
    ) -> Dict[str, Any]:
        # P1.2: Circuit breaker check before running agent
        try:
            from app.services.budget_service import CircuitBreaker
            cb = CircuitBreaker(self.db)
            if not cb.check_agent_retry(execution_id, agent_id):
                return {
                    "success": False,
                    "error": f"CircuitBreaker: agent {agent_id} exceeded max retries"
                }
            if not cb.check_total_calls(execution_id):
                return {
                    "success": False,
                    "error": f"CircuitBreaker: execution {execution_id} exceeded max LLM calls"
                }
        except Exception as e:
            logger.warning(f"[CircuitBreaker] check failed: {e}")

        timeout_seconds = self._delai_enveloppe(agent_id, mode, input_data)

        try:
            from app.services.agent_executor import MIGRATED_AGENTS

            agent_class = MIGRATED_AGENTS.get(agent_id)
            if not agent_class:
                return {"success": False, "error": f"Unknown agent: {agent_id}"}

            agent_instance = agent_class()

            # Build task_data matching agent .run() interface
            # input_content = JSON string of input_data (same as CLI reads from file)
            task_data = {
                "input_content": json.dumps(input_data, ensure_ascii=False),
                "execution_id": execution_id,
                "project_id": project_id,
            }
            if mode:
                task_data["mode"] = mode

            # UI lot A / A3 — le retour du client est relu par l'agent qui
            # relance. Il vient de la derniere decision de
            # `execution.validation_history` ; il passe a part de
            # `input_content` pour que l'agent le presente comme une demande a
            # traiter, et pour qu'un appel sans retour garde un prompt
            # identique a l'octet pres.
            retour = self._retour_client(execution_id, agent_id, mode, input_data)
            # F1.4 : les faits établis du projet (registre) sont lus par tous les
            # agents, au même point d'injection que le retour client. Sans fait
            # établi, le prompt reste identique à l'octet près.
            faits = self._faits_projet(execution_id, project_id)
            # F4.2 : leçons admises du savoir-faire, choisies par agent, mode et tâche. Sans
            # leçon admise qui s'applique, le prompt reste identique à l'octet près.
            lecons = self._savoir_faire(agent_id, mode, task_data["input_content"], execution_id)
            from app.services import savoir_faire
            # Correctifs Vauclerc, lot D : la fiche projet en vigueur, relue en base à chaque
            # appel d'agent (décision de Sam du 07/12 : une CR peut tomber à n'importe quelle étape).
            fiche = self._fiche_projet(execution_id, project_id)
            bloc = "\n\n".join(x for x in (fiche, faits, savoir_faire.bloc_prompt(lecons), retour) if x)
            if bloc:
                task_data["retour_client"] = bloc

            logger.debug(f"[P3] Running {agent_id} via direct import (mode={mode})")

            # Run in thread pool (agents do blocking LLM calls)
            # Correctifs Vauclerc, lot C : le jeton suit le thread (contexte copié par
            # to_thread) ; il est annulé au délai, à l'annulation du job et à la sortie, et la
            # barrière du routeur refuse alors tout nouvel appel LLM. Avant : wait_for
            # abandonnait l'attente et le thread continuait d'appeler Sonnet (exécution 198).
            jeton = annulation.Jeton()
            marque = annulation.poser(jeton)
            try:
                # Correctifs Vauclerc, lot E : l'enveloppe recule du temps passé en pause par
                # l'agent (consentement Opus, `pause_opus`) ; sans pause, identique à wait_for.
                output_data = await annulation.attendre_agent(
                    asyncio.ensure_future(asyncio.to_thread(agent_instance.run, task_data)),
                    timeout_seconds, jeton)
            except asyncio.TimeoutError:
                jeton.annuler(f"délai de {timeout_seconds} s dépassé pour {agent_id}")
                raise
            except asyncio.CancelledError:
                jeton.annuler(f"job annulé pendant {agent_id}")
                raise
            finally:
                jeton.annuler(f"appel de {agent_id} terminé")
                annulation.retirer(marque)

            if output_data.get("success"):
                if lecons:   # F4.2 : où chaque leçon a servi (métadonnées du livrable sauvegardé)
                    output_data.setdefault("metadata", {})["savoir_faire"] = [
                        {"nom": l.nom, "version": l.version} for l in lecons]
                return {"success": True, "output": output_data}
            else:
                error_msg = output_data.get("error", "Agent returned failure")
                logger.error(f"Agent {agent_id} failed: {error_msg}")
                return {"success": False, "error": error_msg}

        except asyncio.TimeoutError:
            logger.error(f"Agent {agent_id} timed out after {timeout_seconds}s")
            return {"success": False, "error": f"Timeout ({timeout_seconds // 60} min)"}
        except Exception as e:
            logger.error(f"Agent {agent_id} exception: {e}", exc_info=True)
            return {"success": False, "error": str(e)}

    def _init_agent_status(self, selected_agents: List[str]) -> Dict:
        """Initialize agent execution status - ORCH-01: respects selected_agents"""
        # Core agents always included (mandatory for SDS)
        agents = ["pm", "ba", "research_analyst", "architect"]
        
        # SDS Expert agents - only include if selected (or if no selection for backward compat)
        ALL_SDS_EXPERTS = ["data", "trainer", "qa", "devops"]
        if selected_agents:
            # Only add SDS experts that were selected
            sds_selected = [a for a in ALL_SDS_EXPERTS if a in selected_agents]
            agents.extend(sds_selected)
            # Add any BUILD agents that were selected
            agents.extend([a for a in selected_agents if a not in agents])
        else:
            # No selection = include all for backward compatibility
            agents.extend(ALL_SDS_EXPERTS)
        
        return {
            agent_id: {
                "state": "waiting",
                "progress": 0,
                "message": "Waiting...",
                "started_at": None,
                "completed_at": None,
                "tokens_used": 0
            }
            for agent_id in agents
        }

    # ============================================================================
    # CHECKPOINT/RESUME METHODS
    # ============================================================================
    
    # ========================================================================
    # DEGRADATIONS ET FINALISATION (VAGUE 1 / FILE C — PROD-07, GL-10)
    # ========================================================================

    #: Degradations qui interdisent de declarer un SDS termine. Astra : « une
    #: etape obligatoire ou une persistance echouee interdit la finalisation ».
    #: Les autres (RAG tombe, expert en echec) sont tolerees — mais visibles.
    DEGRADATIONS_BLOQUANTES = ("deliverable_not_persisted",)

    #: Correctifs Vauclerc, lot C — expert de la phase 4 → (prénom, section du SDS).
    SECTIONS_EXPERTS_SDS = {
        "data": ("Aisha", "9", "Reprise des données"),
        "trainer": ("Lucas", "10", "Formation et accompagnement du changement"),
        "qa": ("Elena", "11", "Stratégie de test"),
        "devops": ("Jordan", "12", "Déploiement et CI/CD"),
    }

    def _signaler_echec_expert(self, execution_id: int, project_id: int, agent_id: str, cause: str) -> None:
        """Correctifs Vauclerc, lot C : un expert en échec est dit dans le fil de Sophie et dans
        le sien. Avant (exécution 198) : seul `executions.degraded` le savait, et le SDS disait
        « Elena : intervenu » au-dessus d'une stratégie de test vide."""
        from app.models.project_conversation import ProjectConversation
        from app.services.agents_registry import try_resolve_agent_id
        prenom, num, titre = self.SECTIONS_EXPERTS_SDS.get(agent_id, (agent_id, "?", agent_id))
        texte = (f"{prenom} n'a pas produit sa partie du SDS : {cause}. La section {num} « {titre} » "
                 "est signalée comme non produite dans le document ; elle doit être relancée avant "
                 "validation du SDS.")
        meta = json.dumps({"type": "expert_en_echec", "agent": agent_id, "section": num, "cause": cause},
                          ensure_ascii=False)
        fils = []
        for nom in ("sophie", prenom.lower()):
            fil = try_resolve_agent_id(nom) or nom
            if fil not in fils:
                fils.append(fil)
        try:
            for fil in fils:
                self.db.add(ProjectConversation(project_id=project_id, execution_id=execution_id, agent_id=fil,
                                                role="alerte_execution", message=texte, context_summary=meta))
            self.db.commit()
        except Exception as e:  # l'échec est déjà tracé sur l'exécution : on le dit, on ne masque rien
            self.db.rollback()
            logger.error(f"[Phase 4] échec de {agent_id} non écrit dans le fil : {e}")

    def _tracer_degradation(self, execution_id: int, motif: str, detail: str) -> None:
        """Note sur l'execution ce qui s'est mal passe sans l'arreter.

        PROD-07 : « pas de succes partiel cache ». Un lot BA perdu, un expert
        en echec, un livrable non persiste etaient journalises puis oublies :
        l'API annoncait un SDS termine, et rien ne disait ce qui manquait.

        Meme colonne que GL-10 (`executions.degraded`) : c'est la meme
        question — qu'est-ce qui n'a pas ete fait, et faut-il rejouer ?
        """
        from sqlalchemy.orm.attributes import flag_modified

        try:
            execution = self.db.query(Execution).filter(
                Execution.id == execution_id
            ).first()
            if execution is None:
                return
            degradations = list(execution.degraded or [])
            if any(
                d.get("motif") == motif and d.get("detail") == detail
                for d in degradations
            ):
                return
            degradations.append({
                "motif": motif,
                "detail": detail,
                "at": datetime.now(timezone.utc).isoformat(),
            })
            execution.degraded = degradations
            flag_modified(execution, "degraded")
            self.db.commit()
            logger.warning(
                f"[Degradation] Execution {execution_id} : {motif} — {detail}"
            )
        except Exception as e:
            logger.error(
                f"[Degradation] Trace impossible sur l'execution {execution_id} : {e}"
            )
            try:
                self.db.rollback()
            except Exception:
                pass

    #: Motif de degradation quand Emma ne peut pas valider la couverture.
    MOTIF_COUVERTURE_NON_VERIFIEE = "coverage_unverified"

    def _signaler_validation_emma_impossible(self, execution_id: int, erreur: str) -> None:
        """Validation d'Emma en echec technique : degradation tracee + alerte admin.

        Non bloquante (le SDS reste livrable), mais jamais silencieuse : la
        trace est sur l'execution (rejouable) et l'exploitant est prevenu.
        """
        logger.warning(f"[Phase 3.3] Emma Validate en echec : {erreur}")
        self._tracer_degradation(
            execution_id, self.MOTIF_COUVERTURE_NON_VERIFIEE,
            f"validation de couverture d'Emma impossible : {str(erreur)[:300]}",
        )
        try:
            from app.services.admin_alert_service import alerter_admin
            alerter_admin(
                "Couverture SDS non verifiee",
                f"La validation d'Emma a echoue sur l'execution {execution_id} "
                f"({str(erreur)[:300]}). Le SDS continue, marque degrade : a rejouer.",
                cle_deduplication=f"emma-validate-{execution_id}",
                execution_id=execution_id,
            )
        except Exception as e:  # l'alerte ne doit jamais casser le pipeline
            logger.error(f"[Phase 3.3] alerte admin impossible : {e}")

    def _verifier_finalisation_possible(self, execution_id: int) -> None:
        """Interdit de finaliser sur une degradation bloquante (PROD-07).

        Raises:
            Exception: si un livrable obligatoire n'a pas ete persiste. Le
                message nomme ce qui manque : un echec qui ne dit pas quoi
                refaire est aussi couteux qu'un succes menteur.
        """
        execution = self.db.query(Execution).filter(
            Execution.id == execution_id
        ).first()
        if execution is None:
            return
        bloquantes = [
            d for d in (execution.degraded or [])
            if d.get("motif") in self.DEGRADATIONS_BLOQUANTES
        ]
        if not bloquantes:
            return
        details = " ; ".join(str(d.get("detail", d.get("motif"))) for d in bloquantes)
        raise Exception(
            f"Finalisation refusee : un livrable obligatoire n'a pas ete "
            f"persiste ({details}). Un SDS annonce termine dont le livrable "
            f"n'est pas en base n'est pas un SDS termine (PROD-07)."
        )

    # ========================================================================
    # ANNULATION COOPERATIVE (VAGUE 1 / FILE C — CAL-07)
    # ========================================================================

    def _point_d_arret(self, execution: Execution, etape: str) -> None:
        """Releve l'annulation demandee, entre deux phases.

        CAL-07 : « aucun point d'arret cooperatif dans `execute_workflow` :
        seul un redemarrage du worker interrompt une execution, et il tue
        toutes les autres ». L'abandon ARQ (`allow_abort_jobs`) coupe le job ;
        ce point d'arret-ci ferme l'execution proprement, au bord d'une phase,
        sans perdre ce qui est deja en base.

        Lit l'etat **en base** et non l'objet en memoire : la demande arrive par
        une autre session (la route `/cancel`), pendant que ce workflow tourne.

        Raises:
            ExecutionAnnulee: si une annulation a ete demandee.
        """
        try:
            self.db.refresh(execution, ["cancel_requested_at"])
        except Exception:  # objet detache, session recyclee : on relit a plat
            execution = self.db.query(Execution).filter(
                Execution.id == execution.id
            ).first()
            if execution is None:
                return
        if execution.cancel_requested_at:
            raise ExecutionAnnulee(
                f"Annulation demandee le "
                f"{execution.cancel_requested_at.isoformat()} — arret avant "
                f"{etape}. Le travail deja produit est conserve."
            )

    def _annule_si_demandee(self, execution: Execution, etape: str) -> None:
        """D1 : leve ExecutionAnnulee si une annulation a ete demandee avant cet arret.

        Les sorties anormales (gates, exceptions du workflow) doivent reutiliser le
        meme chemin de fermeture que le point cooperatif : si la demande existe,
        l'execution se ferme en CANCELLED et non en FAILED — meme sans job aborde.

        La demande arrive par une autre session (la route /cancel) : on rel a plat.

        Raises:
            ExecutionAnnulee: si l'annulation est demandee.
        """
        try:
            self.db.refresh(execution, ["cancel_requested_at"])
        except Exception:
            try:
                execution = self.db.query(Execution).filter(
                    Execution.id == execution.id
                ).first()
            except Exception:
                return
        if execution is not None and execution.cancel_requested_at:
            raise ExecutionAnnulee(
                f"Annulation demandee le {execution.cancel_requested_at.isoformat()} — "
                f"arret avant {etape}. Le travail deja produit est conserve."
            )

    def _clore_annulee(self, execution: Execution, message: str) -> None:
        """Ferme une execution annulee : statut, etat, journal."""
        try:
            ExecutionStateMachine(self.db, execution.id).transition_to(
                "cancelled", metadata={"raison": "annulation_demandee"}
            )
        except Exception as e:
            logger.warning(
                f"[Annulation] Transition vers 'cancelled' refusee pour "
                f"l'execution {execution.id} ({e}) — statut et etat poses "
                f"directement"
            )
            execution.status = ExecutionStatus.CANCELLED
            execution.execution_state = "cancelled"
        # Mission F5 — CAL-02 : le journal reste une liste JSON (il etait
        # rendu illisible par cet ajout en texte brut).
        from app.services.journal_execution import ajouter_entree
        ajouter_entree(execution, "[Annulation] " + message, type_="info", code="annulation")
        execution.completed_at = datetime.now(timezone.utc)
        self.db.commit()
        logger.info(f"[Annulation] Execution {execution.id} close : {message}")

    def _save_checkpoint(self, execution: Execution, phase: str):
        """Save checkpoint after successful phase completion for resume capability

        CAL-07 : c'est aussi le point d'arret cooperatif. Un checkpoint marque
        la fin d'une phase reussie — l'endroit exact ou s'arreter sans rien
        perdre ni rien repayer. La verification suit l'ecriture : le travail de
        la phase qui vient de finir est acquis avant qu'on decide d'arreter.
        """
        if checkpoint_recule(execution.last_completed_phase, phase):
            # PROD-05 — la reprise repasse par des etapes deja franchies (la
            # branche « Phase 1 SKIPPED » repose `phase1_pm`). Les reecrire
            # ferait perdre, au prochain echec, le travail que la reprise
            # venait justement de conserver.
            logger.info(
                f"Checkpoint '{phase}' ignore : l'execution {execution.id} est "
                f"deja a '{execution.last_completed_phase}' (un checkpoint ne "
                f"recule pas)"
            )
            self._point_d_arret(execution, f"la phase suivant {phase}")
            return
        try:
            execution.last_completed_phase = phase
            self.db.commit()
            logger.info(f"✅ Checkpoint saved: {phase}")
        except Exception as e:
            logger.warning(f"Failed to save checkpoint: {e}")
            self.db.rollback()
        self._point_d_arret(execution, f"la phase suivant {phase}")
    
    def _update_progress(self, execution: Execution, agent_id: str, state: str, progress: int, message: str):
        """Update execution progress for SSE and send real-time notification"""
        if execution.agent_execution_status is None:
            execution.agent_execution_status = {}
        
        now = datetime.now(timezone.utc).isoformat()
        
        if agent_id not in execution.agent_execution_status:
            execution.agent_execution_status[agent_id] = {}
        
        execution.agent_execution_status[agent_id].update({
            "state": state,
            "progress": progress,
            "message": message,
            "updated_at": now
        })
        
        if state == "running" and not execution.agent_execution_status[agent_id].get("started_at"):
            execution.agent_execution_status[agent_id]["started_at"] = now
        elif state in ["completed", "failed"]:
            execution.agent_execution_status[agent_id]["completed_at"] = now
        
        execution.current_agent = agent_id
        execution.progress = progress  # Update overall progress too
        
        # CRITICAL: Mark JSON column as modified for SQLAlchemy to detect changes
        flag_modified(execution, "agent_execution_status")
        # P7: Protect progress flush — rollback on failure to keep session usable
        try:
            self.db.commit()  # BUG-006: was flush(), needs commit for frontend visibility
        except Exception as e:
            logger.warning(f"Failed to flush progress update for {agent_id}: {e}")
            self.db.rollback()

        # PERF-001: Send real-time notification (fire-and-forget)
        self._send_progress_notification(execution.id, agent_id, state, progress, message)
    
    def _send_progress_notification(self, execution_id: int, agent_id: str, state: str, progress: int, message: str):
        """Send progress notification via PostgreSQL NOTIFY (non-blocking)"""
        if not NOTIFICATIONS_ENABLED:
            return
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._async_notify_progress(execution_id, agent_id, state, progress, message))
        except RuntimeError:
            pass  # No running loop, skip notification
    
    async def _async_notify_progress(self, execution_id: int, agent_id: str, state: str, progress: int, message: str):
        """Async helper to send notification"""
        try:
            service = await get_notification_service()
            await service.notify_execution_progress(
                execution_id=execution_id,
                status=state,
                progress=progress,
                agent=agent_id,
                message=message
            )
        except Exception as e:
            logger.debug(f"Notification failed (non-critical): {e}")

    @staticmethod
    def _calculate_cost(tokens_used: int, model: str) -> float:
        """BUG-007: Estimate cost from total tokens and model name.

        Uses the same pricing table as BudgetService.
        Since agent output only provides total tokens (not input/output split),
        assumes a 70/30 input/output ratio typical of LLM conversations.
        """
        from app.services.budget_service import MODEL_PRICING
        pricing = MODEL_PRICING.get(model)
        if not pricing:
            # Try matching by substring (e.g. "opus", "sonnet", "haiku")
            model_lower = (model or "").lower()
            if "opus" in model_lower:
                pricing = {"input": 5.0, "output": 25.0}
            elif "haiku" in model_lower:
                pricing = {"input": 1.0, "output": 5.0}
            else:
                pricing = MODEL_PRICING["default"]  # Sonnet-level
        input_tokens = int(tokens_used * 0.7)
        output_tokens = tokens_used - input_tokens
        cost = (input_tokens * pricing["input"] + output_tokens * pricing["output"]) / 1_000_000
        return round(cost, 6)

    def _track_tokens(self, agent_id: str, output: Dict, results: Dict):
        """Compteurs de jetons par agent.

        BILL-10 (diff de la file B) : cette methode n'ecrit PLUS
        `executions.total_cost`. Le cout est ecrit une seule fois, par
        `BudgetService.record_cost` appele depuis
        `llm_service.generate_llm_response`, avec le cout MESURE par le
        routeur. Ecrire ici rajoutait une estimation par-dessus la mesure : le
        meme appel comptait double (mesure : 0.018 -> 0.036) et le garde-fou de
        30 USD arretait un SDS a la moitie du budget reellement depense.

        Les compteurs de jetons restent : eux ne sont pas en double.
        """
        metadata = output.get("metadata", {})
        tokens = metadata.get("tokens_used", 0)
        results["metrics"]["tokens_by_agent"][agent_id] = tokens
        results["metrics"]["total_tokens"] += tokens
    def _accumulate_cost(self, execution: Execution, tokens: int, model: str):
        """BILL-10 — conservee sans effet sur le cout, le temps que ses cinq
        appelants soient retires.

        Elle estimait un cout a partir d'un nombre TOTAL de jetons et d'un
        ratio 70/30 suppose, parfois avec un modele vide
        (`_accumulate_cost(execution, architect_tokens, "")`, deux appels
        commentes BUG-007) : l'estimation tombait alors sur le tarif
        « default », niveau Sonnet. Ce cout s'ajoutait a celui deja ecrit par
        le wrapper LLM.

        Ne rien ecrire est correct : `BudgetService.record_cost` a deja compte
        cet appel, au cout mesure.
        """
        return

    def _save_deliverable(
        self, execution_id: int, agent_id: str, deliverable_type: str, content: Dict
    ) -> bool:
        """Save agent deliverable to database. Rend True si le livrable est en base.

        VAGUE 1 / FILE C (PROD-07) : rendait None dans tous les cas, succes
        comme echec. Un appelant ne pouvait pas distinguer les deux.
        """
        try:
            # Convert dict to JSON string for PostgreSQL
            content_json = json.dumps(content, ensure_ascii=False) if isinstance(content, dict) else content
            
            # Extract metadata if available
            content_metadata = None
            if isinstance(content, dict) and "metadata" in content:
                content_metadata = content.get("metadata")
            
            # AGENT-FK-001 : résout la clé string ("qa", "data" ...) vers agents.id (FK).
            # Retombe sur None si non résolvable (pas de régression vs comportement legacy).
            from app.services.agent_pk_resolver import resolve_agent_pk
            agent_pk = resolve_agent_pk(self.db, agent_id)

            deliverable = AgentDeliverable(
                execution_id=execution_id,
                agent_id=agent_pk,  # AGENT-FK-001: FK agents.id résolu depuis la clé agent
                deliverable_type=f"{agent_id}_{deliverable_type}",  # Include agent name in type for clarity
                content=content_json,
                content_metadata=content_metadata,  # JSONB column accepts dict directly
                created_at=datetime.now(timezone.utc)
            )
            self.db.add(deliverable)
            self.db.commit()  # BUG-006: was flush(), needs commit for frontend visibility
            logger.info(f"✅ Saved deliverable: {agent_id}_{deliverable_type} (execution {execution_id})")
            from app.services.version_en_vigueur import MOTIF_CONCEPTION
            if MOTIF_CONCEPTION.match(f"{agent_id}_{deliverable_type}"):
                try:
                    self._controler_faits_projet(execution_id)  # F1.4
                except Exception as e:
                    logger.error(f"[F1.4] contrôle des faits établis impossible : {e}")
                    self._tracer_degradation(execution_id, "registre_projet_illisible", str(e))
            return True
        except Exception as e:
            logger.error(f"❌ Failed to save deliverable {agent_id}_{deliverable_type}: {e}")
            import traceback
            traceback.print_exc()
            self.db.rollback()
            # VAGUE 1 / FILE C — PROD-07 : l'echec etait journalise puis avale,
            # et la methode ne rendait rien. Le workflow continuait jusqu'a
            # COMPLETED sur un livrable qui n'existe pas. Il rend desormais
            # False et laisse une trace lisible sur l'execution.
            self._tracer_degradation(
                execution_id,
                "deliverable_not_persisted",
                f"{agent_id}_{deliverable_type} : {type(e).__name__}: {e}",
            )
            return False


    # ============================================================================
    # DATABASE-FIRST ITEM METHODS
    # ============================================================================
    
    def _save_deliverable_item(
        self,
        execution_id: int,
        agent_id: str,
        parent_ref: str,
        item_id: str,
        item_type: str,
        content: Dict,
        tokens_used: int = 0,
        model_used: str = None,
        execution_time: float = None
    ):
        """
        Save individual item to deliverable_items table (database-first approach).
        Always saves raw content for recovery.
        """
        try:
            # Determine if parsing was successful
            parse_success = False
            content_parsed = None
            content_raw = None
            parse_error = None
            
            if isinstance(content, dict):
                if "raw" in content and "parse_error" in content:
                    # Parsing failed - store raw
                    content_raw = content.get("raw", "")
                    parse_error = content.get("parse_error", "")
                    parse_success = False
                else:
                    # Parsing succeeded - store both
                    content_parsed = content
                    content_raw = json.dumps(content, ensure_ascii=False)
                    parse_success = True
            else:
                content_raw = str(content)
            
            item = DeliverableItem(
                execution_id=execution_id,
                agent_id=agent_id,
                parent_ref=parent_ref,
                item_id=item_id,
                item_type=item_type,
                content_parsed=content_parsed,
                content_raw=content_raw,
                parse_success=parse_success,
                parse_error=parse_error,
                tokens_used=tokens_used,
                model_used=model_used,
                execution_time_seconds=execution_time
            )
            self.db.add(item)
            self.db.commit()  # BUG-006: was flush(), needs commit for frontend visibility
            logger.debug(f"Saved item {item_id} (parse_success={parse_success})")
            return True
        except Exception as e:
            logger.error(f"Failed to save item {item_id}: {e}")
            self.db.rollback()
            return False
    
    @staticmethod
    def br_du_uc(uc: Dict, brs_du_lot: List[str]) -> Optional[str]:
        """Correctifs Arvelle (14/12/2026), point 7 : exigence d'un UC dont le modèle n'a pas écrit
        `parent_br` (199 : le lot de BR-031, seul, part en mode « une exigence » et ses 5 UC n'en
        portaient pas). L'exigence du lot si elle est seule ; sinon celle que désigne l'identifiant
        du UC (UC-031-xx → BR-031) si elle est dans le lot ; sinon None (rien n'est deviné)."""
        if uc.get("parent_br"):
            return uc["parent_br"]
        lot = [b for b in brs_du_lot or [] if b]
        if len(lot) == 1:
            return lot[0]
        m = re.match(r"^UC-(\d+)-", str(uc.get("id") or ""))
        if m:
            candidat = f"BR-{m.group(1)}"
            if candidat in lot:
                return candidat
        return None

    @staticmethod
    def br_coherent(item_id: Optional[str], parent_ref: Optional[str]) -> Optional[str]:
        """Lecture d'un UC déjà en base sans `parent_br` : `parent_ref` s'il est cohérent avec
        l'identifiant du UC (UC-031-xx et BR-031), sinon None."""
        m = re.match(r"^UC-(\d+)-", str(item_id or ""))
        if m and parent_ref == f"BR-{m.group(1)}":
            return parent_ref
        return None

    async def _accorder_noms_objets(self, execution_id: int, project_id: int, lot_de: Dict[str, int]) -> tuple:
        """S4 : (registre, jetons). Réunit les noms d'un même objet dans les cas enregistrés : d'abord
        sans modèle, puis en un appel court à Olivia s'il reste au moins deux objets personnalisés. Un
        appel en échec n'arrête pas l'exécution, mais il est tracé."""
        items = (self.db.query(DeliverableItem).filter(
            DeliverableItem.execution_id == execution_id, DeliverableItem.agent_id == "ba",
            DeliverableItem.item_type == "use_case", DeliverableItem.parse_success == True)  # noqa: E712
            .order_by(DeliverableItem.id).all())
        ucs = [i.content_parsed for i in items]
        registre, jetons = noms_cas_usage.RegistreNoms(), 0
        if len(registre.observer(ucs)) > 1:
            noms = noms_cas_usage.contexte_des_noms(ucs, registre)
            r = await self._run_agent(agent_id="ba", mode="noms_objets", input_data={"noms": noms},
                                      execution_id=execution_id, project_id=project_id)
            sortie = r.get("output") or {}
            jetons = (sortie.get("metadata") or {}).get("tokens_used", 0)
            try:
                if not r.get("success"):
                    raise ValueError(r.get("error") or "échec sans message")
                registre.reunir(noms_cas_usage.lire_groupes(
                    sortie.get("content"), noms, noms_cas_usage.noms_distincts(ucs, registre, lot_de)))
            except ValueError as e:
                logger.error(f"[S4] regroupement des noms d'objets non fait : {e}")
                self._tracer_degradation(execution_id, "noms_objets_non_regroupes", str(e))
        if registre.renommes:
            for item in items:
                neuf = registre.appliquer(item.content_parsed)
                if neuf != item.content_parsed:
                    item.content_parsed = neuf
                    item.content_raw = json.dumps(neuf, ensure_ascii=False)
            self.db.commit()
        return registre, jetons

    def _bilan_cas_usage(self, execution_id: int, registre, sans_nom: int, max_cas: int) -> Dict[str, Any]:
        """S4 / S7 : ce qui a été renommé, ce qui reste sans nom, les exigences au-dessus du maximum.
        Rien n'est supprimé : le client retire ou fusionne à la porte des cas d'usage."""
        depassements = noms_cas_usage.exigences_au_dessus(self._get_use_cases(execution_id), max_cas)
        if sans_nom:
            self._tracer_degradation(execution_id, "besoins_sans_nom", f"{sans_nom} besoin(s) Salesforce sans nom")
        if depassements:
            self._tracer_degradation(
                execution_id, "cas_au_dessus_du_maximum",
                f"maximum choisi {max_cas} : " + ", ".join(f"{br} {n}" for br, n in sorted(depassements.items())))
        if registre.renommes:
            logger.info(f"[S4] objets renommés : {registre.renommes}")
        return {"cas_par_exigence": max_cas, "objets_renommes": dict(registre.renommes),
                "besoins_sans_nom": sans_nom, "exigences_au_dessus": depassements}

    def _save_use_cases_from_result(
        self,
        execution_id: int,
        br_id: str,
        ba_result: Dict,
        tokens_used: int = 0,
        model_used: str = None,
        execution_time: float = None,
        brs_du_lot: Optional[List[str]] = None,
    ) -> int:
        """
        Parse BA result and save each UC individually.
        Returns count of successfully saved UCs.
        """
        saved_count = 0
        content = ba_result.get("output", {}).get("content", {})
        
        # Case 1: Parsing succeeded - use_cases array present
        if "use_cases" in content:
            use_cases = content.get("use_cases", [])
            for uc in use_cases:
                # F-081: Support batch mode - UC may have its own parent_br
                # Correctifs Arvelle, point 7 : `parent_br` absent → exigence établie par le lot.
                etabli = self.br_du_uc(uc, brs_du_lot if brs_du_lot is not None else [br_id])
                if etabli and not uc.get("parent_br"):
                    uc = dict(uc, parent_br=etabli)
                elif not etabli:
                    logger.error(f"[Phase 2] UC {uc.get('id')!r} sans parent_br, exigence non établie "
                                 f"(lot {brs_du_lot}) : parent_ref={br_id}, contenu laissé sans parent_br")
                uc_parent_br = uc.get("parent_br", br_id)
                uc_id = uc.get("id", f"UC-{uc_parent_br[3:]}-{saved_count+1:02d}")
                if self._save_deliverable_item(
                    execution_id=execution_id,
                    agent_id="ba",
                    parent_ref=uc_parent_br,
                    item_id=uc_id,
                    item_type="use_case",
                    content=uc,
                    tokens_used=tokens_used // max(len(use_cases), 1),
                    model_used=model_used,
                    execution_time=execution_time
                ):
                    saved_count += 1
        
        # Case 2: Parsing failed - save raw with parent_ref for recovery
        elif "raw" in content:
            raw_item_id = f"UC-RAW-{br_id[3:]}"
            self._save_deliverable_item(
                execution_id=execution_id,
                agent_id="ba",
                parent_ref=br_id,
                item_id=raw_item_id,
                item_type="use_case_raw",
                content=content,  # Contains raw + parse_error
                tokens_used=tokens_used,
                model_used=model_used,
                execution_time=execution_time
            )
            logger.warning(f"Saved raw content for {br_id} (parsing failed)")
        
        return saved_count
    
    def _porte_cas_usage_due(self, execution: Execution, project_id: int, olivia_vient_de_finir: bool) -> bool:
        """Mission porte des cas d'usage : la porte se pose-t-elle ici ?

        - déjà ouverte et non franchie (`revue_cas_usage.attente_due`) : oui, toujours ;
        - Olivia vient de rédiger les UC et le projet n'a pas coupé `after_use_cases` : oui ;
        - sinon non (exécution d'avant la porte, porte franchie, projet qui l'a coupée)."""
        from app.services import revue_cas_usage
        from app.services.validation_gate_service import ValidationGateService
        self.db.refresh(execution)
        if revue_cas_usage.attente_due(execution):
            return True
        if not olivia_vient_de_finir or revue_cas_usage.porte_approuvee(execution):
            return False
        return bool(ValidationGateService(self.db).get_project_gates(project_id).get(revue_cas_usage.PORTE))

    def _poser_porte_cas_usage(self, execution: Execution, project_id: int, sm, uc_stats: Dict[str, int],
                               results: Dict[str, Any]) -> Dict[str, Any]:
        """Arrête l'exécution sur « Revue des cas d'usage » : état, statut, revue ouverte (une fois),
        `pending_validation` pour l'écran. Emma, Marcus et la suite attendent la décision (`/resume`)."""
        from app.services import revue_cas_usage
        from app.services.validation_gate_service import GATE_LABELS
        try:
            sm.transition_to(revue_cas_usage.ETAT_PORTE)
        except Exception as e:
            logger.warning(f"[StateMachine] transition failed: {e}")
        execution = self.db.query(Execution).get(execution.id)
        execution.execution_state = revue_cas_usage.ETAT_PORTE
        execution.status = ExecutionStatus.WAITING_USE_CASE_VALIDATION
        revue_cas_usage.ouvrir(self.db, execution, uc_stats.get("parsed", 0))
        execution.pending_validation = {
            "gate": revue_cas_usage.PORTE, "gate_label": GATE_LABELS.get(revue_cas_usage.PORTE),
            "deliverables": {"use_cases": uc_stats.get("parsed", 0)},
            "paused_at": datetime.now(timezone.utc).isoformat()}
        flag_modified(execution, "pending_validation")
        self.db.commit()
        logger.info(f"[Porte UC] Execution {execution.id} : revue des cas d'usage "
                    f"({uc_stats.get('parsed', 0)} UC) — Emma attend la décision du client")
        return {
            "execution_id": execution.id, "project_id": project_id,
            "status": revue_cas_usage.ETAT_PORTE, "use_cases": uc_stats.get("parsed", 0),
            "message": "Use cases written. Waiting for the client's review.",
            "artifacts": results["artifacts"], "metrics": results["metrics"]}

    def _get_use_cases(self, execution_id: int, limit: int = None) -> List[Dict]:
        """
        Retrieve Use Cases from deliverable_items table.
        Only returns successfully parsed UCs.

        Mission porte des cas d'usage (20/12/2026) : seulement les UC RETENUS à la revue — un cas
        retiré ou fondu dans un cas fusionné n'est vu ni d'Emma, ni de Marcus, ni d'Elena, ni du
        WBS, ni du SDS (tous lisent ici).
        """
        try:
            from app.services.revue_cas_usage import ids_exclus
            exclus = ids_exclus(self.db, execution_id)
            query = self.db.query(DeliverableItem).filter(
                DeliverableItem.execution_id == execution_id,
                DeliverableItem.agent_id == "ba",
                DeliverableItem.item_type == "use_case",
                DeliverableItem.parse_success == True
            ).order_by(DeliverableItem.id)
            if exclus:
                query = query.filter(DeliverableItem.item_id.notin_(sorted(exclus)))
            
            if limit:
                query = query.limit(limit)
            
            items = query.all()
            ucs = []
            for item in items:
                uc = item.content_parsed
                # Correctifs Arvelle, point 7 : UC déjà en base sans parent_br (199 : UC-031-xx).
                if isinstance(uc, dict) and not uc.get("parent_br"):
                    br = self.br_coherent(uc.get("id") or item.item_id, item.parent_ref)
                    if br:
                        uc = dict(uc, parent_br=br)
                ucs.append(uc)
            return ucs
        except Exception as e:
            logger.error(f"Failed to get use cases: {e}")
            return []
    
    
    def _entree_validation(self, execution_id: int, solution_design: Dict, use_cases: List[Dict],
                           **extra) -> Dict[str, Any]:
        """Mission F2 : entrée unique des trois appels de validation de couverture d'Emma.

        - `business_requirements` (id, priorité) : la priorité d'un écart est celle de
          l'exigence d'origine (une exigence MUST ne produit pas d'écart « low ») ;
        - `objets_org` : objets de l'org du projet (personnalisés et de paquets), lus en lecture
          seule à l'analyse de l'existant (`system_salesforce_metadata`), qui complètent le
          référentiel officiel. Vide pour un projet sans org.
        """
        exigences = [{"id": b.get("id"), "priority": str(b.get("priority") or "").upper() or None}
                     for b in self._get_business_requirements_for_sds(execution_id)]
        return {"solution_design": solution_design, "use_cases": use_cases,
                "business_requirements": exigences, "objets_org": self._objets_org(execution_id), **extra}

    def _objets_org(self, execution_id: int) -> List[str]:
        """Objets de l'org relevés à l'analyse de l'existant (`sf sobject list`, lecture seule)."""
        ligne = (self.db.query(AgentDeliverable)
                 .filter(AgentDeliverable.execution_id == execution_id,
                         AgentDeliverable.deliverable_type.like("%salesforce_metadata"))
                 .order_by(AgentDeliverable.id.desc()).first())
        if not ligne or not ligne.content:
            return []
        contenu = ligne.content
        if isinstance(contenu, str):
            try:
                contenu = json.loads(contenu)
            except json.JSONDecodeError:
                logger.error(f"[F2] salesforce_metadata illisible (livrable {ligne.id}) : objets de l'org ignorés")
                return []
        objets = ((contenu or {}).get("full_metadata") or {}).get("objects") or []
        return [o for o in objets if isinstance(o, str)]

    def _contexte_projet_section3(self, project, execution_id: int) -> Dict[str, Any]:
        """Contexte du projet pour la section 3 d'Emma, dans la structure qu'attend
        `generate_uc_section_batched` : `{"project": {...}, "business_requirements": [...]}`.

        Correctifs du 11/12/2026 (A, rapport §8.1) : l'appel passait `{"name", "description", ...}`
        a plat ; la fonction lit `project_context["project"]` et `["business_requirements"]`, donc
        son bloc `PROJECT CONTEXT` etait toujours vide (198 : 25 prompts sur 25 sans contexte ni
        `MARQUEUR_CACHE`). Memes champs projet qu'avant. BR : ceux de CETTE execution, dans l'ordre
        des id, avec `category` et `requirement` (les colonnes que la fonction resume) ; une
        categorie vide n'est pas transmise (la fonction se rabat alors sur le debut de l'exigence,
        au lieu de joindre un `None`).
        """
        brs = (
            self.db.query(BusinessRequirement)
            .filter(BusinessRequirement.execution_id == execution_id)
            .order_by(BusinessRequirement.id)
            .all()
        )
        resume_brs = []
        for br in brs:
            entree = {"requirement": br.requirement or ""}
            if br.category:
                entree["category"] = br.category
            resume_brs.append(entree)
        if not resume_brs:
            logger.warning(
                f"[Phase 5] Section 3 : aucun BR en base pour l'execution {execution_id} ; "
                f"le contexte du projet part sans resume des BR"
            )
        return {
            "project": {
                "name": project.name,
                "description": project.description or "",
                "salesforce_product": getattr(project, 'salesforce_product', '') or "",
                "organization_type": getattr(project, 'project_type', 'existing') or "existing",
            },
            "business_requirements": resume_brs,
        }

    def _get_business_requirements_for_sds(self, execution_id: int) -> List[Dict]:
        """
        Get Business Requirements for SDS generation.
        First tries business_requirements table, then falls back to agent_deliverables.
        
        FIX for BUG: When multiple executions exist for same project, 
        _save_extracted_brs may skip saving due to project-level duplicate check,
        leaving business_requirements empty for the current execution.
        """
        try:
            # First try: Get from business_requirements table
            brs_from_table = self.db.query(BusinessRequirement).filter(
                BusinessRequirement.execution_id == execution_id
            ).all()
            
            if brs_from_table:
                logger.info(f"[SDS] Found {len(brs_from_table)} BRs in business_requirements table")
                return [
                    {
                        "id": br.br_id,
                        "title": br.requirement[:100] if br.requirement else br.br_id,
                        "description": br.requirement or "",
                        "priority": br.priority.value if br.priority else "SHOULD"
                    }
                    for br in brs_from_table
                ]
            
            # Fallback: Get from agent_deliverables (Sophie's extraction)
            logger.warning(f"[SDS] No BRs in table for execution {execution_id}, checking agent_deliverables...")
            
            br_deliverable = self.db.query(AgentDeliverable).filter(
                AgentDeliverable.execution_id == execution_id,
                AgentDeliverable.deliverable_type.in_(["br_extraction", "pm_br_extraction", "business_requirements_extraction"])
            ).first()
            
            if br_deliverable and br_deliverable.content:
                content_data = br_deliverable.content
                if isinstance(content_data, str):
                    import json
                    content_data = json.loads(content_data)
                
                # Navigate to business_requirements in the nested structure
                brs = content_data.get("content", {}).get("business_requirements", [])
                if not brs:
                    brs = content_data.get("business_requirements", [])
                
                if brs:
                    logger.info(f"[SDS] Found {len(brs)} BRs in agent_deliverables (fallback)")
                    return [
                        {
                            "id": br.get("id", f"BR-{i+1:03d}"),
                            "title": br.get("title", br.get("requirement", "")[:100]),
                            "description": br.get("description", br.get("requirement", "")),
                            "priority": br.get("priority", "SHOULD")
                        }
                        for i, br in enumerate(brs)
                    ]
            
            logger.error(f"[SDS] No BRs found for execution {execution_id} in any source!")
            return []
            
        except Exception as e:
            logger.error(f"[SDS] Failed to get business requirements: {e}")
            return []

    def _get_use_case_count(self, execution_id: int) -> Dict[str, int]:
        """
        Get statistics about saved Use Cases.
        """
        try:
            total = self.db.query(DeliverableItem).filter(
                DeliverableItem.execution_id == execution_id,
                DeliverableItem.agent_id == "ba"
            ).count()
            
            parsed = self.db.query(DeliverableItem).filter(
                DeliverableItem.execution_id == execution_id,
                DeliverableItem.agent_id == "ba",
                DeliverableItem.parse_success == True
            )
            # Mission porte des cas d'usage : un UC retiré à la revue n'est plus compté.
            from app.services.revue_cas_usage import ids_exclus
            exclus = ids_exclus(self.db, execution_id)
            if exclus:
                parsed = parsed.filter(DeliverableItem.item_id.notin_(sorted(exclus)))
            parsed = parsed.count()
            
            raw = self.db.query(DeliverableItem).filter(
                DeliverableItem.execution_id == execution_id,
                DeliverableItem.agent_id == "ba",
                DeliverableItem.item_type == "use_case_raw"
            ).count()
            
            return {"total": total, "parsed": parsed, "raw_saved": raw}
        except Exception as e:
            logger.error(f"Failed to get UC stats: {e}")
            return {"total": 0, "parsed": 0, "raw_saved": 0}
    def _initialize_validation_gates(self, execution_id: int):
        """Initialize validation gates for the execution"""
        try:
            for gate_config in VALIDATION_GATES:
                gate = ValidationGate(
                    execution_id=execution_id,
                    gate_number=gate_config["gate_number"],
                    gate_name=gate_config["name"],
                    status="pending",
                    required_artifacts=gate_config["required_artifacts"],
                    created_at=datetime.now(timezone.utc)
                )
                self.db.add(gate)
            self.db.commit()  # BUG-006: was flush(), needs commit for frontend visibility
        except Exception as e:
            logger.warning(f"Could not initialize gates: {e}")
            self.db.rollback()

    def _update_gate_progress(self, execution_id: int, gate_number: int, artifact_type: str, count: int):
        """Update validation gate progress"""
        try:
            gate = self.db.query(ValidationGate).filter(
                ValidationGate.execution_id == execution_id,
                ValidationGate.gate_number == gate_number
            ).first()
            
            if gate:
                if gate.artifacts_collected is None:
                    gate.artifacts_collected = {}
                gate.artifacts_collected[artifact_type] = count
                
                # Check if gate complete
                required = gate.required_artifacts or []
                collected = gate.artifacts_collected.keys()
                if all(r in collected for r in required):
                    gate.status = "passed"
                    gate.completed_at = datetime.now(timezone.utc)
                else:
                    gate.status = "in_progress"

                self.db.commit()  # BUG-006: was flush(), needs commit for frontend visibility
        except Exception as e:
            logger.warning(f"Gate update failed: {e}")

    async def _generate_sds_document(
        self,
        project: Project,
        agent_outputs: Dict,
        artifacts: Dict,
        execution_id: int,
        sds_markdown: str = None
    ) -> str:
        """Generate professional DOCX SDS document
        
        If sds_markdown is provided (from Emma write_sds), uses it as the source.
        Otherwise falls back to the professional generator.
        """
        output_dir = str(settings.OUTPUT_DIR)
        os.makedirs(output_dir, exist_ok=True)

        # Fusion atelier -> studio (06/12/2026), regle 2 de la mission : le .docx
        # qui recopiait le code source HTML (vu par Sam le 28/11) a recu deux
        # reponses. Atelier (28/11) : PDF livrable + .docx editable a cote
        # (sds_export). Studio (05/12, F1.7a/b) : .docx depuis le HTML structure
        # (export_sds.convertir_docx) et PDF a la demande par la route /sds-pdf.
        # La plus recente l'emporte ; la route /sds-editable de l'atelier sert
        # ce .docx, le PDF reste disponible par /sds-pdf.
        # If Emma provided markdown, convert to DOCX
        if sds_markdown:
            try:
                from app.services.markdown_to_docx import convert_markdown_to_docx
                output_path = f"{output_dir}/SDS_Exec{execution_id}.docx"
                from app.services import export_sds
                if export_sds.separer_sds(sds_markdown)[0] is not None:
                    # F1.7(a) : le SDS est du HTML (build_sds) suivi de markdown. Il ne
                    # passe plus par le lecteur markdown, qui recopiait le code source.
                    chemin_produit = export_sds.convertir_docx(sds_markdown, output_path, project.name)
                    logger.info(f"✅ SDS .docx produit depuis le HTML structuré : {chemin_produit}")
                    return chemin_produit
                # VAGUE 1 / FILE C — PROD-12 : le chemin rendu par le
                # convertisseur etait **jete** au profit du `.docx` compose
                # ci-dessus. Or `convert_markdown_to_docx` ecrit un `.md` et
                # rend son propre chemin quand python-docx manque : la base
                # enregistrait alors un fichier qui n'existait pas, et la route
                # de telechargement pointait dans le vide.
                chemin_produit = convert_markdown_to_docx(
                    sds_markdown, output_path, project.name
                ) or output_path
                if not Path(chemin_produit).is_file():
                    # Regle 6 : un export qui n'a rien ecrit ne rend pas un
                    # chemin comme si de rien n'etait. Le repli Markdown reste
                    # possible — mais il ecrit vraiment un fichier.
                    raise RuntimeError(
                        f"l'export n'a produit aucun fichier a {chemin_produit!r}"
                    )
                logger.info(f"✅ SDS genere depuis le markdown d'Emma : {chemin_produit}")
                return chemin_produit
            except ImportError:
                logger.warning("markdown_to_docx not available, saving as markdown")
                output_path = f"{output_dir}/SDS_Exec{execution_id}.md"
                with open(output_path, 'w', encoding='utf-8') as f:
                    f.write(sds_markdown)
                return output_path
            except Exception as e:
                logger.error(f"DOCX conversion failed: {e}, saving as markdown")
                output_path = f"{output_dir}/SDS_Exec{execution_id}.md"
                with open(output_path, 'w', encoding='utf-8') as f:
                    f.write(sds_markdown)
                return output_path
        
        # Fallback: Use professional generator
        output_path = generate_professional_sds(
            project=project,
            agent_outputs=agent_outputs,
            execution_id=execution_id,
            output_dir=output_dir
        )
        
        return output_path

    def _generate_markdown_sds(self, project: Project, artifacts: Dict, execution_id: int) -> str:
        """Fallback: Generate Markdown SDS"""
        output_dir = str(settings.OUTPUT_DIR)
        os.makedirs(output_dir, exist_ok=True)
        
        md_content = f"""# Solution Design Specification
## {project.name}

**Generated by:** Digital Humans System  
**Date:** {datetime.now().strftime('%B %d, %Y')}

---

## Executive Summary
{artifacts.get('BR_EXTRACTION', {}).get('content', {}).get('project_summary', 'N/A')}

## Business Requirements
{self._format_brs(artifacts.get('BR_EXTRACTION', {}).get('content', {}).get('business_requirements', []))}

## Use Cases
Total: {artifacts.get('USE_CASES', {}).get('total_ucs', 0)} Use Cases generated.

## Architecture
See ARCH-001 artifact for details.

## Gap Analysis
See GAP-001 artifact for details.

## Work Breakdown Structure
See WBS-001 artifact for details.
"""
        
        output_path = f"{output_dir}/SDS_Exec{execution_id}.md"
        with open(output_path, "w") as f:
            f.write(md_content)
        
        return output_path

    def _format_brs(self, brs: List[Dict]) -> str:
        """Format BRs as markdown table"""
        if not brs:
            return "No requirements extracted."
        
        lines = ["| ID | Title | Category | Priority |", "|---|---|---|---|"]
        for br in brs[:10]:  # Limit to 10
            lines.append(f"| {br.get('id', 'N/A')} | {br.get('title', 'N/A')} | {br.get('category', 'N/A')} | {br.get('priority', 'N/A')} |")
        
        return "\n".join(lines)


    def _save_extracted_brs(self, execution_id: int, project_id: int, business_requirements: List[Dict]) -> int:
        """
        Save extracted BRs to business_requirements table for client validation.
        Returns number of BRs saved.
        """
        from app.models.business_requirement import BusinessRequirement
        
        saved_count = 0
        for i, br in enumerate(business_requirements):
            br_id = br.get("id", f"BR-{i+1:03d}")
            
            # Check if already exists FOR THIS EXECUTION (not project-level)
            # FIX: Use execution_id instead of project_id to allow re-runs
            existing = self.db.query(BusinessRequirement).filter(
                BusinessRequirement.execution_id == execution_id,
                BusinessRequirement.br_id == br_id
            ).first()
            
            if existing:
                continue  # Skip if already exists for this execution
            
            # Map priority - EMMA-P1-001: Support all priority formats from Sophie
            priority_map = {
                # Format court (MoSCoW standard)
                "must": BRPriority.MUST,
                "should": BRPriority.SHOULD,
                "could": BRPriority.COULD,
                "wont": BRPriority.WONT,
                # Format long (généré par Sophie)
                "must_have": BRPriority.MUST,
                "should_have": BRPriority.SHOULD,
                "could_have": BRPriority.COULD,
                "nice_to_have": BRPriority.COULD,
                "wont_have": BRPriority.WONT,
                "won't_have": BRPriority.WONT,
                # Autres variantes possibles
                "critical": BRPriority.MUST,
                "high": BRPriority.MUST,
                "medium": BRPriority.SHOULD,
                "low": BRPriority.COULD,
                "optional": BRPriority.COULD,
            }
            # Normalize priority string (handle spaces, hyphens, underscores)
            priority_str = br.get("priority", "should").lower().replace("-", "_").replace(" ", "_")
            priority = priority_map.get(priority_str, BRPriority.SHOULD)
            
            # PRPT-01: Extract metadata for detailed BRs
            br_metadata = br.get("metadata", {})
            if not br_metadata:
                # Build metadata from old format for backward compatibility
                br_metadata = {
                    "fields": [],
                    "validation_rules": [],
                    "dependencies": [],
                    "acceptance_criteria": [],
                    "stakeholder": br.get("stakeholder", ""),
                    "title": br.get("title", ""),
                }
            
            br_record = BusinessRequirement(
                execution_id=execution_id,
                project_id=project_id,
                br_id=br_id,
                category=br.get("category", "General"),
                requirement=br.get("requirement", br.get("description", "")),
                priority=priority,
                source=BRSource.EXTRACTED,
                original_text=br.get("requirement", br.get("description", "")),
                status=BRStatus.PENDING,
                order_index=i,
                br_metadata=br_metadata,  # PRPT-01: Store detailed metadata
            )
            
            self.db.add(br_record)
            saved_count += 1

        self.db.commit()  # BUG-006: was flush(), needs commit for frontend visibility
        logger.info(f"Saved {saved_count} BRs to database for validation")
        return saved_count

    def _get_validated_brs(self, project_id: int, execution_id: int = None) -> List[Dict]:
        """
        Get validated BRs from database.
        Returns list of BR dicts compatible with agent input.

        Args:
            project_id: Project ID
            execution_id: If provided, filter BRs by execution_id (H1)
        """
        from app.models.business_requirement import BusinessRequirement

        query = self.db.query(BusinessRequirement).filter(
            BusinessRequirement.project_id == project_id,
            BusinessRequirement.status != BRStatus.DELETED
        )
        if execution_id is not None:
            query = query.filter(BusinessRequirement.execution_id == execution_id)
        brs = query.order_by(BusinessRequirement.order_index).all()

        return [
            {
                "id": br.br_id,
                "title": br.requirement or br.br_id,
                "description": br.requirement,
                "original_text": br.original_text or br.requirement or "",
                "category": br.category or "OTHER",
                "priority": (br.priority.value.upper() + "_HAVE") if br.priority else "SHOULD_HAVE",
                "stakeholder": "Business User"
            }
            for br in brs
        ]

    async def execute_targeted_regeneration(
        self,
        execution_id: int,
        project_id: int,
        agents_to_run: List[str],
        change_request: 'ChangeRequest'
    ) -> Dict[str, Any]:
        """
        Execute targeted re-generation for a Change Request.
        Only runs specified agents and regenerates the SDS.
        """
        logger.info("[Targeted Regen] ========== START ==========")
        logger.info(f"[Targeted Regen] Execution: {execution_id}, Project: {project_id}")
        logger.info(f"[Targeted Regen] CR: {change_request.cr_number} - {change_request.title}")
        logger.info(f"[Targeted Regen] Agents to run: {agents_to_run}")
        
        try:
            # Get existing execution and project
            execution = self.db.query(Execution).filter(Execution.id == execution_id).first()
            project = self.db.query(Project).filter(Project.id == project_id).first()
            
            if not execution or not project:
                logger.error("[Targeted Regen] Execution or project not found")
                return {"success": False, "error": "Execution or project not found"}
            
            # Load existing artifacts from previous execution
            logger.info("[Targeted Regen] Loading existing artifacts...")
            existing_artifacts = self._load_existing_artifacts(execution_id)
            logger.info(f"[Targeted Regen] Found {len(existing_artifacts)} existing artifacts")
            
            # Initialize results
            results = {
                "artifacts": existing_artifacts.copy(),
                "agent_outputs": {},
                "metrics": {"total_tokens": 0, "tokens_by_agent": {}}
            }
            
            # Get validated BRs
            business_requirements = self._get_validated_brs(project_id, execution_id=execution_id)
            logger.info(f"[Targeted Regen] Loaded {len(business_requirements)} validated BRs")
            
            a_lancer, au_build, inconnus = rd.repartir(agents_to_run)
            if inconnus:
                raise rd.RelanceEnEchec(f"agent(s) inconnu(s) : {', '.join(inconnus)}")
            if not a_lancer:
                raise rd.RelanceEnEchec("aucun agent à relancer : l'analyse d'impact n'en cite aucun")

            # Rien n'est écrit tant que tous n'ont pas réussi : un échec laisse le SDS intact.
            ecritures = []
            demande = rd.texte_demande(change_request)
            for agent_id in a_lancer:
                logger.info(f"[Targeted Regen] Running {agent_id}...")
                if agent_id == "ba":
                    await self._relancer_olivia(execution, project_id, business_requirements, change_request,
                                                demande, results, ecritures)
                elif agent_id == "architect":
                    await self._relancer_marcus(execution_id, project_id, change_request, demande, results, ecritures)
                else:
                    await self._relancer_expert(project, execution_id, agent_id, demande, results, ecritures)
            for ecrire in ecritures:
                if ecrire() is False:
                    raise rd.RelanceEnEchec("enregistrement refusé par la base ; voir le journal de l'exécution")

            # Le document vient de la base, comme le SDS du studio.
            outils = str(Path(__file__).resolve().parents[3] / "tools")
            if outils not in sys.path:
                sys.path.insert(0, outils)
            from build_sds import build_sds
            html = await asyncio.to_thread(build_sds, execution_id)
            new_version, sds_path = self._create_sds_version_for_cr(project, execution, html, change_request)

            logger.info(f"[Targeted Regen] COMPLETE — SDS v{new_version}, "
                        f"{results['metrics']['total_tokens']} tokens")

            return {
                "success": True,
                "new_sds_version": new_version,
                "agents_run": a_lancer,
                "agents_au_build": au_build,
                "total_tokens": results["metrics"]["total_tokens"],
                "sds_path": sds_path
            }
            
        except Exception as e:
            logger.error(f"[Targeted Regen] Failed: {str(e)}")
            import traceback
            traceback.print_exc()
            return {"success": False, "error": str(e)}
    
    # ========================================================================
    # VAGUE 3 / §4 — selection des experts SDS par Marcus
    # ========================================================================

    def decide_sds_experts(
        self,
        execution: Execution,
        artifacts_source: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Decide — ou relit — quels experts SDS doivent tourner en phase 4.

        VAGUE 3 / §4. Trois regles se croisent ici, dans cet ordre :

        1. **Une decision deja prise est relue, jamais recalculee**
           (contrainte 2). Une reprise en `phase4` qui recalculerait
           relancerait des experts que Marcus avait ecartes. La relecture se
           declare comme telle (`decided_by="resumed"`) plutot que de se faire
           passer pour une nouvelle decision.
        2. **Un choix explicite de l'utilisateur prime** (contrainte 4).
        3. Sinon **Marcus decide**, au vu des artefacts qu'il vient de produire.

        Args:
            execution: l'execution, dont `expert_selection` porte la decision.
            artifacts_source: artefacts deja en memoire. `None` -> relus en base.

        Returns:
            Le dict de `select_sds_experts`, augmente de `decided_by="resumed"`
            quand il s'agit d'une relecture.
        """
        from app.services.expert_selection import select_sds_experts

        deja_decide = execution.expert_selection
        if deja_decide and deja_decide.get("selected") is not None:
            relu = dict(deja_decide)
            relu["decided_by"] = "resumed"
            logger.info(
                f"[Phase 4] Selection d'experts relue en base "
                f"(decidee par {deja_decide.get('decided_by')}) : "
                f"{relu['selected']} — ecartes : {sorted(relu.get('excluded', {}))}"
            )
            return relu

        artifacts = (
            artifacts_source
            if artifacts_source is not None
            else self._load_existing_artifacts(execution.id)
        )
        choix = select_sds_experts(
            artifacts=artifacts, selected_agents=execution.selected_agents
        )

        execution.expert_selection = choix
        flag_modified(execution, "expert_selection")
        self.db.commit()

        logger.info(
            f"[Phase 4] Experts retenus ({choix['decided_by']}) : "
            f"{choix['selected']} — ecartes : {sorted(choix['excluded'])}"
        )
        for agent, raison in choix["excluded"].items():
            logger.info(f"[Phase 4] {raison}")

        return choix

    def _sds_approuve_a_reprendre(self, execution: Execution):
        """Le SDS deja approuve a la porte `after_sds_generation`, s'il existe.

        Rend ``(livrable, markdown)`` quand la derniere decision de cette porte
        est une approbation et que le dernier livrable `sds_document`, ecrit
        avant elle, porte le document complet. Sinon ``None`` : la phase 5
        ecrit le document (premiere passe, ou relance apres un rejet).
        """
        decisions = [d for d in (execution.validation_history or [])
                     if isinstance(d, dict) and d.get("gate") == "after_sds_generation"]
        if not decisions or not decisions[-1].get("approved"):
            return None
        livrable = (
            self.db.query(AgentDeliverable)
            .filter(AgentDeliverable.execution_id == execution.id,
                    AgentDeliverable.deliverable_type == "research_analyst_sds_document")
            .order_by(AgentDeliverable.id.desc())
            .first()
        )
        if livrable is None or not livrable.content:
            return None
        try:
            contenu = livrable.content if isinstance(livrable.content, dict) else json.loads(livrable.content)
        except (TypeError, ValueError):
            return None
        corps = contenu.get("content") if isinstance(contenu, dict) else None
        markdown = corps.get("sds_markdown_final") if isinstance(corps, dict) else None
        if not markdown:
            return None
        return contenu, markdown

    def render_expert_coverage(self, execution: Execution) -> str:
        """Section de couverture des experts, destinee au SDS.

        VAGUE 3 / §4, contrainte 3 : **un expert ecarte doit etre justifie dans
        le SDS, pas absent.**

        « Une absence justifiee est une couverture explicite : le client voit
        que le volet a ete analyse et ecarte, pas oublie. Un silence ne dit rien
        et ressemble a un oubli. » (Sam)

        Rend une chaine vide quand aucune decision n'a ete prise — mieux vaut
        pas de section qu'une section trompeuse.
        """
        from app.services.expert_selection import AGENT_DISPLAY_NAMES

        choix = execution.expert_selection
        if not choix or choix.get("selected") is None:
            return ""

        lignes = ["## Couverture des specialistes", ""]

        retenus = choix.get("selected") or []
        # Correctifs Vauclerc, lot C : un expert retenu mais en échec n'est pas « intervenu ».
        echecs = {}
        for d in execution.degraded or []:
            if isinstance(d, dict) and d.get("motif") == "expert_failed" and d.get("detail"):
                detail = str(d["detail"])
                echecs[detail.split(" ", 1)[0]] = detail.split(" : ", 1)[-1]
        if retenus:
            lignes.append("**Specialistes intervenus**")
            lignes.append("")
            for agent in retenus:
                nom = AGENT_DISPLAY_NAMES.get(agent, agent)
                if agent in echecs:
                    num = self.SECTIONS_EXPERTS_SDS.get(agent, (None, "?"))[1]
                    lignes.append(f"- {nom} : **en échec** ({echecs[agent]}) — section {num} non produite.")
                else:
                    lignes.append(f"- {nom} : intervenu.")
            lignes.append("")

        ecartes = choix.get("excluded") or {}
        if ecartes:
            lignes.append("**Specialistes non intervenus**")
            lignes.append("")
            for agent in sorted(ecartes):
                lignes.append(f"- {ecartes[agent]}")
            lignes.append("")

        return "\n".join(lignes).rstrip() + "\n"

    def _entree_gap(self, execution_id: int, solution_design: Dict, as_is: Dict) -> Dict[str, Any]:
        """Entrée du gap au chemin de reprise (porte `after_architecture` approuvée).

        Correctifs Arvelle (14/12/2026), point 4 : ce chemin passait `use_cases` limité à 50, ni digest
        ni exigences ; le prompt n'en montrait que 10 (199 : 10 sur 76) et le gap a écrit « 31 UC »,
        recopié par le WBS. Désormais : digest d'Emma relu en base (s'il est lisible), exigences et
        tous les UC, comme le chemin principal."""
        digest = self._load_uc_digest(execution_id)
        if not (isinstance(digest, dict) and digest.get("by_requirement")):
            logger.warning("[Phase 3.4] reprise : digest d'Emma absent ou illisible, le gap reçoit les UC bruts")
            digest = None
        return {
            "requirements": self._get_business_requirements_for_sds(execution_id),
            "uc_digest": digest,
            "use_cases": self._get_use_cases(execution_id, limit=None),
            "as_is": as_is,
            "solution_design": solution_design,
        }

    def _load_uc_digest(self, execution_id: int) -> Dict[str, Any]:
        """Relit le digest d'Emma depuis `agent_deliverables`.

        VAGUE 3 / §3.1 — sert la reprise en `phase3`, qui conserve la phase 2.5.
        Marcus doit recevoir le digest reel : sans lui il concevrait sur les UC
        bruts, silencieusement et sans que rien ne le signale.

        Rend `{}` si aucun digest n'est trouve — l'appelant le journalise, il ne
        fait pas comme si de rien n'etait.
        """
        deliverable = (
            self.db.query(AgentDeliverable)
            .filter(
                AgentDeliverable.execution_id == execution_id,
                AgentDeliverable.deliverable_type.like("%uc_digest%"),
            )
            .order_by(AgentDeliverable.id.desc())
            .first()
        )
        if not deliverable or not deliverable.content:
            return {}

        try:
            content = (
                deliverable.content
                if isinstance(deliverable.content, dict)
                else json.loads(deliverable.content)
            )
        except (TypeError, ValueError) as exc:
            logger.warning(
                f"[Phase 2.5] Digest d'Emma illisible pour l'execution "
                f"{execution_id} : {exc}"
            )
            return {}

        # `_save_deliverable` enregistre l'`output` complet de l'agent ; le
        # digest utile est sous "content", comme en phase 2.5 nominale.
        return content.get("content", content) if isinstance(content, dict) else {}

    def _load_existing_artifacts(self, execution_id: int) -> Dict[str, Any]:
        """Load existing artifacts from a previous execution."""
        artifacts = {}
        
        # Correctifs Vauclerc, lot D : tri par id explicite (le plus récent l'emporte, même
        # après une mise à jour qui déplace une ligne ancienne en fin de table) ; les
        # correctifs partiels (`_patch_`) ne sont jamais un artefact ; conception, couverture
        # et WBS ne viennent QUE de la règle unique version_en_vigueur (plus bas). Avant : sans
        # conception complète, un patch de section devenait ARCHITECTURE.
        deliverables = self.db.query(AgentDeliverable).filter(
            AgentDeliverable.execution_id == execution_id
        ).order_by(AgentDeliverable.id).all()
        
        for d in deliverables:
            if "_patch_" in (d.deliverable_type or ""):
                continue
            if d.content:
                content = d.content if isinstance(d.content, dict) else json.loads(d.content)
                
                # Map deliverable_type to artifact key
                if "br_extraction" in d.deliverable_type:
                    artifacts["BR_EXTRACTION"] = content
                elif "uc_digest" in d.deliverable_type:
                    artifacts["UC_DIGEST"] = content
                elif "coverage_report" in d.deliverable_type:
                    continue   # Vauclerc D : version_en_vigueur seule (plus bas)
                elif "use_cases" in d.deliverable_type:
                    artifacts["USE_CASES"] = content
                elif "as_is" in d.deliverable_type:
                    artifacts["AS_IS"] = content
                elif "gap" in d.deliverable_type:
                    artifacts["GAP"] = content
                elif "solution_design" in d.deliverable_type or "architecture" in d.deliverable_type:
                    continue   # Vauclerc D : version_en_vigueur seule (plus bas)
                elif "wbs" in d.deliverable_type:
                    continue   # Vauclerc D : version_en_vigueur seule (plus bas)
                elif "apex" in d.deliverable_type:
                    artifacts["APEX_SPECS"] = content
                elif "lwc" in d.deliverable_type:
                    artifacts["LWC_SPECS"] = content
                elif "admin" in d.deliverable_type:
                    artifacts["ADMIN_SPECS"] = content
                elif "qa" in d.deliverable_type:
                    artifacts["QA_SPECS"] = content
                elif "devops" in d.deliverable_type:
                    artifacts["DEVOPS_SPECS"] = content
                elif "data" in d.deliverable_type:
                    artifacts["DATA_SPECS"] = content
                elif "trainer" in d.deliverable_type:
                    artifacts["TRAINER_SPECS"] = content

        # F1.3 (05/12/2026) : conception, couverture et WBS EN VIGUEUR (règle unique,
        # app/services/version_en_vigueur.py). La boucle ci-dessus gardait « la dernière
        # ligne itérée » d'une requête sans ordre — un patch de section pouvait devenir
        # ARCHITECTURE.
        from app.services import version_en_vigueur as vev
        for cle, livrable in (("ARCHITECTURE", vev.conception_en_vigueur(self.db, execution_id)),
                              ("COVERAGE", vev.couverture_en_vigueur(self.db, execution_id)),
                              ("WBS", vev.wbs_en_vigueur(self.db, execution_id))):
            if livrable is None:
                continue
            artifacts[cle] = (livrable.content if isinstance(livrable.content, dict)
                              else json.loads(livrable.content))
        return artifacts
    
    @staticmethod
    def _sortie_de_relance(agent: str, resultat: Dict[str, Any], results: Dict) -> Dict:
        """La sortie d'un agent relancé ; ``RelanceEnEchec`` s'il a échoué. Compte ses jetons."""
        if not resultat.get("success"):
            raise rd.RelanceEnEchec(f"{agent} : {resultat.get('error') or 'échec sans message'}")
        sortie = resultat["output"]
        jetons = (sortie.get("metadata") or {}).get("tokens_used", 0)
        results["metrics"]["total_tokens"] += jetons
        par_agent = results["metrics"]["tokens_by_agent"]
        par_agent[agent] = par_agent.get(agent, 0) + jetons
        return sortie

    async def _relancer_olivia(self, execution: Execution, project_id: int, exigences: List[Dict], cr,
                               demande: str, results: Dict, ecritures: List) -> None:
        """Olivia reprend les cas des exigences touchées, par lots de 2 comme au premier passage."""
        from app.services.revue_cas_usage import ids_exclus
        cas = self._get_use_cases(execution.id)
        visees = rd.exigences_visees(cr.impact_analysis, exigences)
        if not visees:
            raise rd.RelanceEnEchec("Olivia : aucune exigence enregistrée pour cette exécution")
        max_cas = noms_cas_usage.cas_par_exigence_de(execution.validation_history)
        rendus: List[Dict] = []
        for i in range(0, len(visees), 2):
            lot = visees[i:i + 2]
            ids = {b["id"] for b in lot}
            sortie = self._sortie_de_relance("ba", await self._run_agent(
                agent_id="ba", mode="generate_uc", execution_id=execution.id, project_id=project_id,
                input_data={"business_requirements": lot, "max_cas_par_exigence": max_cas,
                            "demande_changement": rd.bloc_olivia(
                                demande, [u for u in cas if u.get("parent_br") in ids])}), results)
            rendus += rd.cas_revises((sortie.get("content") or {}).get("use_cases"),
                                     [b["id"] for b in lot], ids_exclus(self.db, execution.id),
                                     [u.get("id") for u in cas])
        brs = {b["id"] for b in visees}
        results["use_cases"] = [u for u in cas if u.get("parent_br") not in brs] + rendus
        ecritures.append(lambda: self._remplacer_cas(execution.id, brs, cas, rendus, cr))

    def _remplacer_cas(self, execution_id: int, brs: set, avant: List[Dict], apres: List[Dict], cr) -> bool:
        """Remplace les cas des exigences ``brs`` ; l'état d'avant est gardé dans un livrable. Les cas
        retirés par le client restent retirés."""
        anciens = [u for u in avant if u.get("parent_br") in brs]
        if not self._save_deliverable(execution_id, "ba", f"cas_avant_{cr.cr_number}", {
                "content": {"demande": cr.cr_number, "avant": anciens, "apres": apres}}):
            return False
        lignes = {i.item_id: i for i in self.db.query(DeliverableItem).filter(
            DeliverableItem.execution_id == execution_id, DeliverableItem.agent_id == "ba",
            DeliverableItem.item_type == "use_case",
            DeliverableItem.item_id.in_([u.get("id") for u in anciens] or [""]))}
        for uc in apres:
            ligne = lignes.pop(uc["id"], None)
            if ligne is None:
                ligne = DeliverableItem(execution_id=execution_id, agent_id="ba", item_id=uc["id"], item_type="use_case")
                self.db.add(ligne)
            ligne.parent_ref = uc["parent_br"]
            ligne.content_parsed = uc
            ligne.content_raw = json.dumps(uc, ensure_ascii=False)
            ligne.parse_success = True
        for ligne in lignes.values():
            self.db.delete(ligne)
        self.db.commit()
        return True

    async def _relancer_marcus(self, execution_id: int, project_id: int, cr, demande: str,
                               results: Dict, ecritures: List) -> None:
        """Marcus corrige les sections touchées de la conception en vigueur (mode ``patch`` des
        révisions). Avant : une conception entière refaite sans cas d'usage aurait remplacé la bonne."""
        artefact = results["artifacts"].get("ARCHITECTURE") or {}
        conception = artefact.get("content")
        if not isinstance(conception, dict) or not conception:
            raise rd.RelanceEnEchec("architect : aucune conception en vigueur à corriger")
        cas = results.get("use_cases") or self._get_use_cases(execution_id)
        brs = {b["id"] for b in rd.exigences_visees(
            cr.impact_analysis, [{"id": b} for b in dict.fromkeys(u.get("parent_br") for u in cas)])}
        consigne = {
            "what_is_missing": f"Change request approved by the client: {demande}",
            "fix_instruction": "Apply this change to the section wherever it is concerned, and only there. If it is "
                               "not concerned, return it unchanged. Use cases of the affected requirements:\n"
                               + json.dumps([u for u in cas if u.get("parent_br") in brs], ensure_ascii=False)}
        neuve = dict(conception)
        for section in rd.sections_visees(cr.impact_analysis, cr.category):
            sortie = self._sortie_de_relance("architect", await self._run_agent(
                agent_id="architect", mode="patch", execution_id=execution_id, project_id=project_id,
                input_data={"section_key": section, "current_section": neuve.get(section, {}),
                            "fix_instructions": [consigne]}), results)
            rendue = sortie.get("content")
            if isinstance(rendue, dict) and isinstance(rendue.get(section), dict):
                rendue = rendue[section]
            if not isinstance(rendue, dict) or not rendue or "parse_error" in rendue:
                raise rd.RelanceEnEchec(f"architect : section {section} illisible")
            neuve[section] = _merge_patched_section(neuve.get(section, {}), rendue, section, logger)
        artefact = {"content": neuve, "metadata": artefact.get("metadata", {})}
        results["artifacts"]["ARCHITECTURE"] = artefact
        ecritures.append(lambda: self._save_deliverable(execution_id, "architect", "solution_design_cr", artefact))

    #: Experts du SDS → thème de leur partie (phase 4 et demandes de changement).
    FOCUS_EXPERTS = {"data": "data_migration", "trainer": "training_adoption",
                     "qa": "quality_assurance", "devops": "deployment_cicd"}

    def _contexte_experts(self, project, execution_id: int, artifacts: Dict,
                          use_cases: Optional[List[Dict]] = None) -> Dict[str, Any]:
        """Ce que lisent les experts du SDS. ``use_cases`` : cas révisés pas encore enregistrés."""
        return {
            "project": {
                "name": project.name,
                "description": project.description or "",
                # Mission plateforme Fontanel (§2) : le brief par sa source nommée.
                "requirements": brief_du_projet(project, execution_id=execution_id).texte,
                "product": project.salesforce_product,
                "compliance": project.compliance_requirements or ""
            },
            "architecture": artifacts.get("ARCHITECTURE", {}).get("content", {}),
            # F1.2 : tous les cas d'usage ; la règle écrite (entree_bornee) les compacte par sujet.
            "use_cases": self._get_use_cases(execution_id) if use_cases is None else use_cases,
            "gaps": artifacts.get("GAP", {}).get("content", {}).get("gaps", []),
            "wbs": artifacts.get("WBS", {}).get("content", {}),
            # Correctifs Vauclerc, lot B : volumes et effectifs (synthèse d'Emma), règles de
            # reprise (analyse d'écarts), que les experts déclaraient manquants sur 198.
            **complements_contexte(artifacts.get("UC_DIGEST", {}).get("content", {}),
                                   artifacts.get("GAP", {}).get("content", {})),
        }

    async def _relancer_expert(self, project, execution_id: int, agent_id: str, demande: str,
                               results: Dict, ecritures: List) -> None:
        """Un expert du SDS refait sa section, avec le contexte et le mode de la phase 4. La demande
        elle-même lui parvient par les faits établis du projet (``registre_projet``)."""
        entree = dict(self._contexte_experts(project, execution_id, results["artifacts"], results.get("use_cases")),
                      focus=self.FOCUS_EXPERTS[agent_id], change_request=demande)
        sortie = self._sortie_de_relance(agent_id, await self._run_agent(
            agent_id=agent_id, mode=rd.MODES_EXPERTS[agent_id], input_data=entree,
            execution_id=execution_id, project_id=project.id), results)
        results["artifacts"][f"{agent_id.upper()}_SPECS"] = sortie
        ecritures.append(lambda: self._save_deliverable(execution_id, agent_id, f"{agent_id}_specifications", sortie))

    def _create_sds_version_for_cr(
        self,
        project: 'Project',
        execution: 'Execution',
        html: str,
        change_request: 'ChangeRequest'
    ) -> tuple:
        """(numéro, chemin) de la nouvelle version du SDS, écrite comme la route de snapshot."""
        from app.models.sds_version import SDSVersion

        # SEC-06 (diff de la file A) : serialiser l'allocation du numero de
        # version comme le fait la route de snapshot (`api/routes/sds_versions.py`,
        # verrou consultatif 6006). Sans lui, deux creations concurrentes lisent
        # le meme `current_sds_version` et allouent le meme numero ; avec la
        # contrainte unique posee par la file A, la course se solde par une
        # IntegrityError — le job echoue au lieu de produire un doublon, mais il
        # echoue. Le verrou evite les deux.
        from sqlalchemy import text as sa_text

        if self.db.bind is not None and self.db.bind.dialect.name == "postgresql":
            self.db.execute(
                sa_text("SELECT pg_advisory_xact_lock(:espace, :projet)"),
                {"espace": 6006, "projet": project.id},
            )
        plus_haute = self.db.query(func.max(SDSVersion.version_number)).filter(
            SDSVersion.project_id == project.id).scalar() or 0
        new_version = max(plus_haute, project.current_sds_version or 0) + 1

        dossier = Path(str(settings.OUTPUT_DIR)) / "projects" / str(project.id)
        dossier.mkdir(parents=True, exist_ok=True)
        fichier = dossier / f"SDS_v{new_version}.html"
        with open(fichier, "x", encoding="utf-8") as f:  # jamais d'écrasement d'une version
            f.write(html)

        sds_version = SDSVersion(
            project_id=project.id,
            execution_id=execution.id,
            version_number=new_version,
            file_path=str(fichier),
            file_name=fichier.name,
            file_size=fichier.stat().st_size,
            change_request_id=change_request.id,
            notes=f"Generated for {change_request.cr_number}: {change_request.title}"
        )
        self.db.add(sds_version)
        
        project.current_sds_version = new_version
        self.db.commit()
        
        logger.info(f"[SDS Version] Created v{new_version} for CR {change_request.cr_number}")
        
        return new_version, str(fichier)


    def _create_sds_version(self, project: 'Project', execution: 'Execution', sds_path: Optional[str]) -> None:
        """
        Create SDS version entry and update project status.
        Called after successful execution completion.
        """
        from app.models.sds_version import SDSVersion
        from app.models.project import ProjectStatus
        import os
        
        try:
            # Determine version number
            # SEC-06 (diff de la file A) : serialiser l'allocation du numero de
            # version comme le fait la route de snapshot (`api/routes/sds_versions.py`,
            # verrou consultatif 6006). Sans lui, deux creations concurrentes lisent
            # le meme `current_sds_version` et allouent le meme numero ; avec la
            # contrainte unique posee par la file A, la course se solde par une
            # IntegrityError — le job echoue au lieu de produire un doublon, mais il
            # echoue. Le verrou evite les deux.
            from sqlalchemy import text as sa_text

            if self.db.bind is not None and self.db.bind.dialect.name == "postgresql":
                self.db.execute(
                    sa_text("SELECT pg_advisory_xact_lock(:espace, :projet)"),
                    {"espace": 6006, "projet": project.id},
                )
            current_version = project.current_sds_version or 0
            new_version = current_version + 1
            
            # Get file info
            file_name = None
            file_size = None
            if sds_path and os.path.exists(sds_path):
                file_name = os.path.basename(sds_path)
                file_size = os.path.getsize(sds_path)
            
            # Create SDS version
            sds_version = SDSVersion(
                project_id=project.id,
                execution_id=execution.id,
                version_number=new_version,
                file_path=sds_path,
                file_name=file_name or f"SDS_v{new_version}.docx",
                file_size=file_size,
                notes=f"Generated from execution #{execution.id}"
            )
            self.db.add(sds_version)
            
            # Update project
            project.current_sds_version = new_version
            project.status = ProjectStatus.SDS_GENERATED
            
            logger.info(f"[SDS] Created version {new_version} for project {project.id}")
            
        except Exception as e:
            logger.error(f"[SDS] Failed to create version: {e}")
            # Don't fail the execution, just log the error


    async def _execute_from_phase4(
        self,
        project,
        execution,
        execution_id: int,
        project_id: int,
        results: Dict[str, Any],
        selected_agents: List[str],
        skip_phase4: bool = False
    ) -> Dict[str, Any]:
        """
        Execute Phases 4, 5, 6, and Finalize.
        Extracted from execute_workflow so it can be called from both
        normal flow and architecture validation resume (H12).
        """
        # State Machine for phase 4+
        sm = ExecutionStateMachine(self.db, execution_id)

        # ========================================
        # PHASE 4: SDS Expert Agents (Conditional)
        # ========================================
        # BUG-010: Skip Phase 4 experts if resuming from Phase 5
        if skip_phase4:
            logger.info("[Phase 4] SKIPPED — resuming from Phase 5 checkpoint")
            try:
                sm.transition_to("sds_phase4_running")
                sm.transition_to("sds_phase4_complete")
            except Exception as e:
                logger.warning(f"[StateMachine] skip transition: {e}")
            # Load expert outputs from DB
            loaded_artifacts = self._load_existing_artifacts(execution_id)
            results["artifacts"].update(loaded_artifacts)
            results["agent_outputs"].update({
                k.replace("_SPECS", "").lower(): v 
                for k, v in loaded_artifacts.items() 
                if k.endswith("_SPECS")
            })
        else:
            try:
                sm.transition_to("sds_phase4_running")
            except Exception as e:
                logger.warning(f"[StateMachine] transition failed: {e}")

        # VAGUE 3 / §4 — c'est Marcus qui decide des experts necessaires.
        #
        # Avant : le filtre portait sur `selected_agents`, une colonne JSON
        # renseignee **au lancement**, donc avant que quiconque ait analyse le
        # projet. Vide, les quatre experts tournaient — et en pratique elle
        # etait toujours vide. Le mecanisme existait mais etait alimente par le
        # mauvais bout : un dispositif inerte, meme famille que
        # `BuildEnabledMiddleware` avant la vague 1.
        #
        # Desormais la decision est prise ici, apres la phase 3, au vu des
        # artefacts que Marcus vient de produire — et **persistee**, pour
        # qu'une reprise en `phase4` la relise au lieu de la recalculer
        # (contrainte 2). Un choix explicite de l'utilisateur continue de
        # primer (contrainte 4), et Elena reste inamovible (contrainte 1).
        selection = self.decide_sds_experts(execution, artifacts_source=results["artifacts"])

        if skip_phase4:
            SDS_EXPERTS = []  # Skip all experts — outputs loaded from DB above
            expert_results = []
        else:
            SDS_EXPERTS = list(selection["selected"])
            for agent, raison in selection["excluded"].items():
                # Contrainte 3 : jamais une absence muette. La justification
                # part aussi dans le SDS via `render_expert_coverage`.
                logger.info(f"[Phase 4] Ecarte — {raison}")

        if SDS_EXPERTS:
            logger.info(f"[Phase 4] SDS Expert Agents to execute: {SDS_EXPERTS}")
        else:
            logger.info("[Phase 4] No SDS Expert Agents selected - skipping Phase 4")

        common_context = self._contexte_experts(project, execution_id, results["artifacts"])

        async def run_sds_expert(agent_id: str) -> dict:
            agent_name = AGENT_CONFIG[agent_id]["display_name"]
            self._update_progress(execution, agent_id, "running", 80, f"{agent_name} creating specifications...")
            expert_input = dict(common_context, focus=self.FOCUS_EXPERTS.get(agent_id, agent_id))
            try:
                agent_mode = rd.MODES_EXPERTS.get(agent_id, "spec")
                expert_result = await self._run_agent(
                    agent_id=agent_id,
                    input_data=expert_input,
                    execution_id=execution_id,
                    project_id=project_id,
                    mode=agent_mode
                )
                return {"agent_id": agent_id, "result": expert_result}
            except troncature.SortieTronqueeError:
                # F1.1 : une réponse tronquée arrête l'exécution, elle ne devient pas
                # un « expert en échec non fatal ».
                raise
            except Exception as e:
                return {"agent_id": agent_id, "result": {"success": False, "error": str(e)}}

        if SDS_EXPERTS:
            # Mission F5 — CAL-10 : en parallele sous un plafond. Chaque expert est
            # isole : son exception devient un echec trace (plus bas) sans arreter
            # les autres ; seule une reponse tronquee arrete l'execution (F1.1).
            plafond = concurrence_experts()
            logger.info(
                f"[Phase 4] {len(SDS_EXPERTS)} SDS experts, {min(plafond, len(SDS_EXPERTS))} "
                f"a la fois (DH_EXPERTS_CONCURRENCE={plafond})"
            )
            semaphore = asyncio.Semaphore(plafond)
            # Une reponse tronquee arrete la phase (F1.1) : un expert encore en
            # attente ne demarre plus, son travail serait paye puis jete (rejeu
            # Bolt du 06/12 : Jordan lance apres la troncature d'Elena).
            troncature_vue = []

            async def run_sds_expert_borne(agent_id: str) -> dict:
                async with semaphore:
                    if troncature_vue:
                        logger.info(f"[Phase 4] {agent_id} non lance : reponse tronquee d'un autre expert")
                        return {"agent_id": agent_id, "result": {
                            "success": False, "error": "non lance : phase arretee par une reponse tronquee"}}
                    try:
                        return await run_sds_expert(agent_id)
                    except troncature.SortieTronqueeError:
                        troncature_vue.append(agent_id)
                        raise

            debut_phase4 = time.monotonic()
            bruts = await asyncio.gather(
                *(run_sds_expert_borne(agent_id) for agent_id in SDS_EXPERTS),
                return_exceptions=True,
            )
            logger.info(f"[Phase 4] experts termines en {time.monotonic() - debut_phase4:.1f} s")
            expert_results = []
            for agent_id, result in zip(SDS_EXPERTS, bruts):
                if isinstance(result, troncature.SortieTronqueeError):
                    raise result  # F1.1 : arrêt, pas de dégradation tolérée
                if isinstance(result, asyncio.CancelledError):
                    raise result  # l'annulation du job n'est pas l'echec d'un expert
                if isinstance(result, BaseException):
                    logger.warning(f"[Phase 4] ⚠️ {AGENT_CONFIG[agent_id]['display_name']} raised exception: {result}")
                    expert_results.append({"agent_id": agent_id, "result": {"success": False, "error": str(result)}})
                else:
                    expert_results.append(result)

            for item in expert_results:
                agent_id = item["agent_id"]
                expert_result = item["result"]
                agent_name = AGENT_CONFIG[agent_id]["display_name"]
                if expert_result.get("success"):
                    results["agent_outputs"][agent_id] = expert_result["output"]
                    results["artifacts"][f"{agent_id.upper()}_SPECS"] = expert_result["output"]
                    self._track_tokens(agent_id, expert_result["output"], results)
                    self._save_deliverable(execution_id, agent_id, f"{agent_id}_specifications", expert_result["output"])
                    logger.info(f"[Phase 4] ✅ {agent_name} completed")
                    self._update_progress(execution, agent_id, "completed", 88, f"{agent_name} done")
                else:
                    # PROD-07 : l'echec reste non fatal (choix produit), mais il
                    # cesse d'etre invisible — il est trace sur l'execution et
                    # expose par l'API.
                    self._tracer_degradation(
                        execution_id,
                        "expert_failed",
                        f"{agent_id} ({agent_name}) : "
                        f"{expert_result.get('error', 'echec sans message')}",
                    )
                    # Correctifs Vauclerc, lot C : l'échec se voit aussi dans le fil (Sophie et
                    # l'expert), pas seulement dans `executions.degraded`.
                    self._signaler_echec_expert(execution_id, project_id, agent_id,
                                                expert_result.get('error') or 'échec sans message')
                    # H21: Expert failures are non-fatal — warn and skip
                    logger.warning(f"[Phase 4] ⚠️ {agent_name} failed (non-fatal): {expert_result.get('error')}")
                    self._update_progress(execution, agent_id, "failed", 88, f"Skipped: {str(expert_result.get('error', 'Unknown'))[:50]}")

        try:
            sm.transition_to("sds_phase4_complete")
        except Exception as e:
            logger.warning(f"[StateMachine] transition failed: {e}")

        # BUG-010: Save checkpoint after Phase 4 so Phase 5 crash resumes here
        self._save_checkpoint(execution, "phase4_experts")

        # ========================================
        # P2-Full: Configurable gate — after expert specs
        # ========================================
        from app.services.validation_gate_service import ValidationGateService
        gate_service = ValidationGateService(self.db)
        if skip_phase4:
            # Reprise en phase5 : les experts ne sont pas rejoues, leurs
            # livrables viennent d'etre relus en base. Le resume soumis a la
            # porte doit decrire ces livrables-la ; construit sur une liste
            # vide, il changeait d'empreinte, la porte deja approuvee se
            # reposait aussitot et l'execution tournait en boucle sur
            # `after_expert_specs` sans jamais ecrire le SDS.
            experts_relus = list(selection.get("selected") or [])
            expert_summary = {
                "completed_experts": [
                    a for a in experts_relus
                    if f"{a.upper()}_SPECS" in results["artifacts"]
                ],
                "failed_experts": [
                    a for a in experts_relus
                    if f"{a.upper()}_SPECS" not in results["artifacts"]
                ],
                "phase": "Phase 4 — Expert Specifications",
            }
        else:
            expert_summary = {
                "completed_experts": [
                    item["agent_id"] for item in (expert_results if SDS_EXPERTS else [])
                    if item.get("result", {}).get("success")
                ],
                "failed_experts": [
                    item["agent_id"] for item in (expert_results if SDS_EXPERTS else [])
                    if not item.get("result", {}).get("success")
                ],
                "phase": "Phase 4 — Expert Specifications",
            }
        # PROD-06 : le livrable est passe a `should_pause`, qui refuse de
        # reposer une porte deja approuvee pour ce meme contenu.
        if gate_service.should_pause(execution_id, "after_expert_specs", expert_summary):
            gate_service.pause_for_validation(
                execution_id=execution_id,
                gate_name="after_expert_specs",
                deliverables_summary=expert_summary,
            )
            try:
                sm.transition_to("waiting_expert_validation")
            except Exception as e:
                logger.warning(f"[StateMachine] transition failed: {e}")
            logger.info("[Phase 4] ⏸️ Paused at after_expert_specs gate")
            return results

        # ========================================
        # PHASE 5: Emma Write_SDS - Generate Professional SDS Document
        # ========================================
        sds_markdown = ""
        uc_section_3_content = ""
        # Atelier finition SDS : approuver la porte `after_sds_generation` reprend
        # en phase 5. Reecrire ici le document (annexe A regeneree par le LLM)
        # exportait un SDS que personne n'avait valide, et sa longueur changee
        # faisait reposer la porte deja approuvee. Le document approuve est repris.
        sds_approuve = self._sds_approuve_a_reprendre(execution)
        if sds_approuve is not None:
            emma_output, sds_markdown = sds_approuve
            annexe_presente = bool(emma_output["content"].get("annexe_a_presente"))
            results["artifacts"]["SDS"] = emma_output
            try:
                sm.transition_to("sds_phase5_running")
            except Exception as e:
                logger.warning(f"[StateMachine] transition failed: {e}")
            logger.info(
                f"[Phase 5] SDS deja approuve repris tel quel ({len(sds_markdown)} chars), "
                f"aucune reecriture"
            )
        else:
            logger.info("[Phase 5] Emma Research Analyst - Writing SDS Document")
            self._update_progress(execution, "research_analyst", "running", 85, "Writing SDS Document...")
            try:
                sm.transition_to("sds_phase5_running")
            except Exception as e:
                logger.warning(f"[StateMachine] transition failed: {e}")

            # 29/12 : relecture d'ensemble avant l'assemblage. Le BUILD lira les mêmes livrables corrigés.
            await self._passe_coherence(execution, project, results)
            self._point_d_arret(execution, "passe_coherence")

            wbs_artifact = results["artifacts"].get("WBS", {})
            wbs_content = wbs_artifact.get("content", {})
            if wbs_content:
                logger.info(f"[Phase 5] WBS has {len(wbs_content.get('phases', []))} phases")
            else:
                logger.warning("[Phase 5] WBS content is EMPTY!")

            all_use_cases_for_sds = self._get_use_cases(execution_id, limit=None)
            # Correctifs Arvelle (14/12/2026), point 3 : plus d'annexe A. Elle était rédigée par le
            # modèle (`generate_uc_section_batched`, 4 appels sur la 199) à partir des UC d'Olivia,
            # écrits avant la consolidation de l'architecture, et ajoutée après « Fin de la
            # spécification » : le SDS portait deux modèles contradictoires (Rental__c, Asset,
            # WorkOrder, ReservationOverlapService, Bypass_Statut_Loue… contre les noms retenus par
            # les décisions AD-xx). Un alignement par les tables AD-xx ne couvrait pas les noms
            # absents de ces tables. Les UC restent indexés en 3.1 et tracés en 6.11 (build_sds).
            uc_section_3_content = ""
            uc_section_3_tokens = 0

            emma_write_input = {
                "agent_list": DIGITAL_HUMANS_AGENTS,
                "project_info": {
                    "name": project.name,
                    "description": project.description or "",
                    "client_name": getattr(project, 'client_name', '') or "",
                    "objectives": project.architecture_notes or ""
                },
                "business_requirements": self._get_business_requirements_for_sds(execution_id),
                "uc_digest": results["artifacts"].get("UC_DIGEST", {}).get("content", {}),
                "solution_design": results["artifacts"].get("ARCHITECTURE", {}).get("content", {}),
                "coverage_report": results["artifacts"].get("COVERAGE", {}).get("content", {}),
                "gap_analysis": results["artifacts"].get("GAP", {}).get("content", {}),
                "wbs": results["artifacts"].get("WBS", {}).get("content", {}),
                "qa_plan": results["agent_outputs"].get("qa", {}).get("content", {}) if results["agent_outputs"].get("qa") else {},
                "devops_plan": results["agent_outputs"].get("devops", {}).get("content", {}) if results["agent_outputs"].get("devops") else {},
                "training_plan": results["agent_outputs"].get("trainer", {}).get("content", {}) if results["agent_outputs"].get("trainer") else {},
                "data_migration_plan": results["agent_outputs"].get("data", {}).get("content", {}) if results["agent_outputs"].get("data") else {}
            }

            emma_write_input["use_cases"] = all_use_cases_for_sds

            # BUG-014: progress update before the main LLM call
            self._update_progress(execution, "research_analyst", "running", 90, "Emma generating SDS document...")

            emma_write_result = await self._run_agent(
                agent_id="research_analyst",
                mode="write_sds",
                input_data=emma_write_input,
                execution_id=execution_id,
                project_id=project_id
            )

            emma_write_tokens = 0
            if emma_write_result.get("success"):
                emma_output = emma_write_result["output"]
                emma_write_tokens = emma_output.get("metadata", {}).get("tokens_used", 0)
                sds_markdown = emma_output.get("content", {}).get("raw_markdown", "") or emma_output.get("content", {}).get("document", "")

                # VAGUE 3 / §4, contrainte 3 — un expert ecarte est justifie dans le
                # SDS, pas absent.
                #
                # « Une absence justifiee est une couverture explicite : le client
                # voit que le volet a ete analyse et ecarte, pas oublie. Un silence
                # ne dit rien et ressemble a un oubli. » (Sam)
                #
                # La section est ajoutee ici plutot que confiee au prompt d'Emma :
                # la couverture est un fait de l'execution, pas une redaction. Elle
                # ne doit pas dependre de ce que le LLM a bien voulu reprendre.
                couverture = self.render_expert_coverage(execution)
                if couverture:
                    sds_markdown += "\n\n---\n\n" + couverture
                    logger.info("[Phase 5] Section de couverture des specialistes ajoutee")

                emma_write_tokens += uc_section_3_tokens
                # Document complet tel que presente a la porte `after_sds_generation`
                # (couverture des specialistes et annexe A comprises) : c'est lui qui
                # sera exporte une fois approuve, sans etre reecrit.
                if isinstance(emma_output.get("content"), dict):
                    emma_output["content"]["sds_markdown_final"] = sds_markdown
                    emma_output["content"]["annexe_a_presente"] = bool(uc_section_3_content)
                self._save_deliverable(execution_id, "research_analyst", "sds_document", emma_output)
                results["artifacts"]["SDS"] = emma_output
                results["metrics"]["tokens_by_agent"]["research_analyst"] = results["metrics"]["tokens_by_agent"].get("research_analyst", 0) + emma_write_tokens
                results["metrics"]["total_tokens"] += emma_write_tokens
                logger.info(f"[Phase 5] ✅ Emma SDS Document generated ({len(sds_markdown)} chars)")
            else:
                error_msg = emma_write_result.get('error', 'Unknown error')
                logger.error(f"[Phase 5] ❌ Emma write_sds failed: {error_msg}")
                self._update_progress(execution, "research_analyst", "failed", 92, f"Write SDS failed: {error_msg[:50]}")
                raise Exception(f"SDS Document generation failed: {error_msg}")

            annexe_presente = bool(uc_section_3_content)
        self._update_progress(execution, "research_analyst", "completed", 92, "SDS Document written")
        self._save_checkpoint(execution, "phase5_write_sds")

        # ========================================
        # P2-Full: Configurable gate — after SDS generation
        # ========================================
        sds_summary = {
            "sds_length": len(sds_markdown),
            "has_annexe": annexe_presente,
            "phase": "Phase 5 — SDS Document Generation",
        }

        # Porte de qualite par juge expert (decision de Sam du 29/11) : le SDS tel que presente a
        # l'approbation est evalue sur la grille de Sam ; le resultat accompagne la porte. Elle
        # informe, ne bloque pas, et sa panne n'empeche jamais la presentation du SDS.
        from app.services import porte_qualite_sds
        if porte_qualite_sds.active():
            self._update_progress(execution, "research_analyst", "running", 93, "Revue qualité du SDS...")
            try:
                # Correctifs Arvelle (14/12), point 1 : par le routeur, rattaché à l'exécution et
                # débité sur le compte du projet (consentement Opus compris).
                revue = await asyncio.to_thread(
                    porte_qualite_sds.evaluer_sds, sds_markdown, execution_id=execution_id,
                    project_id=project_id, user_id=self._proprietaire_credits(execution_id))
                self._save_deliverable(execution_id, "research_analyst", "quality_review",
                                       {"success": True, "content": revue})
                sds_summary["porte_qualite"] = {
                    "verdict": revue["verdict"], "moyenne": revue["moyenne"],
                    "erreurs_bloquantes": revue["erreurs_bloquantes"],
                    "erreurs": len(revue.get("erreurs", [])), "modele": revue["modele"],
                    "modele_demande": revue.get("modele_demande"), "avis_repli": revue.get("avis_repli"),
                    "cout_usd": revue["cout_usd"],
                }
                logger.info(f"[Phase 5] Porte qualite : {revue['verdict']} ({revue['moyenne']}/10, "
                            f"{revue['erreurs_bloquantes']} bloquante(s), {revue['cout_usd']} $)")
            except Exception as e:
                sds_summary["porte_qualite"] = {"erreur": f"{type(e).__name__}: {str(e)[:200]}"}
                logger.warning(f"[Phase 5] Porte qualite indisponible (SDS presente quand meme) : {e}")

        if gate_service.should_pause(execution_id, "after_sds_generation", sds_summary):
            gate_service.pause_for_validation(
                execution_id=execution_id,
                gate_name="after_sds_generation",
                deliverables_summary=sds_summary,
            )
            try:
                sm.transition_to("waiting_sds_validation")
            except Exception as e:
                logger.warning(f"[StateMachine] transition failed: {e}")
            logger.info("[Phase 5] ⏸️ Paused at after_sds_generation gate")
            return results

        # ========================================
        # PHASE 6: Export SDS to DOCX/PDF
        # ========================================
        logger.info("[Phase 6] Exporting SDS Document")
        self._update_progress(execution, "pm", "running", 94, "Exporting SDS Document...")

        md_path = f"/tmp/sds_{execution_id}.md"
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(sds_markdown)
        results["sds_markdown_path"] = md_path

        try:
            sds_path = await self._generate_sds_document(
                project=project,
                agent_outputs=results["agent_outputs"],
                artifacts=results["artifacts"],
                execution_id=execution_id,
                sds_markdown=sds_markdown
            )
            results["sds_path"] = sds_path
            execution.sds_document_path = sds_path
            logger.info(f"[Phase 6] ✅ SDS Document: {sds_path}")
        except Exception as e:
            logger.error(f"[Phase 6] DOCX export failed: {e}")
            results["sds_path"] = md_path
            execution.sds_document_path = md_path
            logger.info(f"[Phase 6] ⚠️ Using Markdown instead: {md_path}")

        self._update_progress(execution, "pm", "completed", 98, "SDS Document exported")
        self._save_checkpoint(execution, "phase6_export")

        # ========================================
        # FINALIZE
        # ========================================
        # PROD-07 — une persistance obligatoire ratee interdit la finalisation.
        # Leve avant toute ecriture d'etat terminal : l'exception remonte au
        # `except` d'`execute_workflow`, qui ferme l'execution en FAILED avec
        # le motif, au lieu d'annoncer COMPLETED sur un livrable absent.
        self._verifier_finalisation_possible(execution_id)

        try:
            sm.transition_to("sds_complete")
        except Exception as e:
            logger.warning(f"[StateMachine] transition failed: {e}")
            execution.status = ExecutionStatus.COMPLETED
        execution.completed_at = datetime.now(timezone.utc)
        execution.total_tokens_used = results["metrics"]["total_tokens"]

        self._create_sds_version(project, execution, results.get("sds_path"))
        try:
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        logger.info(f"[Complete] Execution {execution_id} finished")
        logger.info(f"[Metrics] Total tokens: {results['metrics']['total_tokens']}")
        logger.info(f"[Metrics] By agent: {results['metrics']['tokens_by_agent']}")

        audit_service.log(
            actor_type=ActorType.SYSTEM,
            actor_id="orchestrator",
            action=ActionCategory.EXECUTION_COMPLETE,
            entity_type="execution",
            entity_id=str(execution_id),
            project_id=project_id,
            execution_id=execution_id,
            extra_data={"total_tokens": results["metrics"]["total_tokens"], "artifacts_count": len(results["artifacts"])}
        )
        return {
            "success": True,
            "execution_id": execution_id,
            "artifacts_count": len(results["artifacts"]),
            "total_tokens": results["metrics"]["total_tokens"],
            "tokens_by_agent": results["metrics"]["tokens_by_agent"],
            "sds_path": results.get("sds_path")
        }

    @staticmethod
    def _texte_du_sds(execution_id: int) -> str:
        """Le document tel que le client le lira, assemblé depuis la base, sans modèle."""
        outils = str(Path(__file__).resolve().parents[3] / "tools")
        if outils not in sys.path:
            sys.path.insert(0, outils)
        from build_sds import build_sds
        from app.services.porte_qualite_sds import sds_en_texte
        return sds_en_texte(build_sds(execution_id, statut_document="WAITING_SDS_VALIDATION"))

    def _coherence_deja_faite(self, execution_id: int) -> bool:
        """Reprise après une panne d'assemblage : la passe n'est pas repayée si rien n'a changé depuis."""
        types = {f"{agent}_{type_}" for agent, type_, _ in passe_coherence.CORRIGEABLES.values()}
        lignes = self.db.query(AgentDeliverable.id, AgentDeliverable.deliverable_type).filter(
            AgentDeliverable.execution_id == execution_id).all()
        revue = max((i for i, t in lignes if t == "research_analyst_coherence_review"), default=0)
        return bool(revue) and revue > max((i for i, t in lignes if t in types), default=0)

    async def _passe_coherence(self, execution, project, results: Dict[str, Any]) -> None:
        """Corrige ce qui contredit la conception validée (`passe_coherence`). Une panne laisse les livrables
        intacts ; elle est tracée sur l'exécution, et le SDS part quand même."""
        execution_id = execution.id
        if not passe_coherence.active() or self._coherence_deja_faite(execution_id):
            return
        try:
            artefacts = {nom: results["artifacts"].get(cle) for nom, (_, _, cle) in passe_coherence.CORRIGEABLES.items()}
            contenus = {n: passe_coherence.lire(a.get("content")) for n, a in artefacts.items() if isinstance(a, dict)}
            contenus = {n: c for n, c in contenus.items() if c is not None}
            texte = await asyncio.to_thread(self._texte_du_sds, execution_id)
            reponse = await asyncio.to_thread(passe_coherence.demander,
                                              texte + passe_coherence.annexe_des_tests(contenus.get("tests")), getattr(project, "language", None) or "fr", execution_id)
            corriges, bilan = passe_coherence.appliquer(contenus, reponse, texte)
            propres = passe_coherence.nettoyer({**contenus, **corriges})
        except (annulation.AppelAnnuleError, ExecutionAnnulee):
            raise
        except Exception as e:
            logger.error(f"[Cohérence] passe impossible, livrables inchangés : {type(e).__name__}: {e}")
            self._tracer_degradation(execution_id, "passe_coherence_impossible", f"{type(e).__name__}: {str(e)[:300]}")
            return
        for nom, contenu in {**corriges, **propres}.items():
            agent, type_, cle = passe_coherence.CORRIGEABLES[nom]
            neuf = {**artefacts[nom], "content": passe_coherence.ecrire(artefacts[nom]["content"], contenu)}
            if self._save_deliverable(execution_id, agent, type_, neuf):
                results["artifacts"][cle] = neuf
                if agent in results.get("agent_outputs", {}) and cle.endswith("_SPECS"):
                    results["agent_outputs"][agent] = neuf
        self._save_deliverable(execution_id, "research_analyst", "coherence_review", {"success": True, "content": bilan})
        logger.info(f"[Cohérence] {len(bilan['appliquees'])} correction(s), {len(bilan['refusees'])} refusée(s), "
                    f"{len(bilan['a_confirmer'])} point(s) à confirmer")

    async def resume_from_architecture_validation(
        self,
        execution_id: int,
        project_id: int,
        action: str  # "approve_architecture" or "revise_architecture"
    ) -> Dict[str, Any]:
        """
        H12: Resume workflow after HITL architecture coverage validation.

        - approve_architecture: skip to Phase 3.4 (gap analysis)
        - revise_architecture: run Marcus revision + Emma re-validate, then continue
        """
        project = self.db.query(Project).filter(Project.id == project_id).first()
        if not project:
            raise ValueError(f"Project {project_id} not found")
        execution = self.db.query(Execution).filter(Execution.id == execution_id).first()
        if not execution:
            raise ValueError(f"Execution {execution_id} not found")

        logger.info(f"[Architecture Resume] action={action}, execution={execution_id}")

        # UX-001: Reset stale agent card states so frontend shows fresh status
        if execution.agent_execution_status:
            for agent_id, status in execution.agent_execution_status.items():
                if status.get("state") in ("completed", "failed", "waiting_approval"):
                    # Keep completed phases, only reset active/stale states
                    pass
                else:
                    status["state"] = "waiting"
                    status["message"] = "Waiting..."
            flag_modified(execution, "agent_execution_status")
            self.db.commit()

        sm = ExecutionStateMachine(self.db, execution_id)
        try:
            sm.transition_to("sds_phase3_running")
        except Exception as e:
            logger.warning(f"[StateMachine] transition failed: {e}")
            execution.status = ExecutionStatus.RUNNING
        self.db.commit()

        # Load all previously saved artifacts
        loaded_artifacts = self._load_existing_artifacts(execution_id)
        results = {
            "execution_id": execution_id,
            "project_id": project_id,
            "artifacts": loaded_artifacts,
            "agent_outputs": {},
            "metrics": {
                "total_tokens": execution.total_tokens_used or 0,
                "tokens_by_agent": {},
                "execution_times": {}
            }
        }

        architect_tokens = 0

        # Mission WBS reprise (16/12/2026) : la porte laisse passer la conception si Sam l'approuve,
        # ou si la couverture revalidée après révision atteint l'approbation automatique.
        porte_franchie = action == "approve_architecture"

        # Get revision count from extra_data
        ra_status = (execution.agent_execution_status or {}).get("research_analyst", {})
        extra_data = ra_status.get("extra_data", {})
        revision_count = extra_data.get("revision_count", 0)

        # ── REVISE: Marcus revises → Emma re-validates ──
        if action == "revise_architecture":
            if revision_count >= MAX_ARCHITECTURE_REVISIONS:
                logger.warning(f"[Architecture Resume] Max revisions ({MAX_ARCHITECTURE_REVISIONS}) reached")
                raise ValueError(f"Maximum architecture revisions ({MAX_ARCHITECTURE_REVISIONS}) reached")

            revision_count += 1
            logger.info(f"[Architecture Resume] Running revision {revision_count}/{MAX_ARCHITECTURE_REVISIONS}")

            # Get coverage gaps from stored data
            critical_gaps = extra_data.get("critical_gaps", [])
            uncovered_ucs = extra_data.get("uncovered_use_cases", [])

            self._update_progress(execution, "architect", "running", 70,
                                 f"Revising design (revision {revision_count})...")

            previous_design = results["artifacts"].get("ARCHITECTURE", {}).get("content", {})

            # REVISION-001 -- Mode patch (par section) au lieu de fix_gaps (regenere tout)
            # Identique a la boucle AUTO-REVISE (Phase 3.3, score < 70%) pour coherence
            # entre les 2 chemins de revision (HITL et auto).
            gaps_by_section = {}
            unmapped_gaps = []
            for gap in critical_gaps:
                category = gap.get("category", "")
                section_key = CATEGORY_TO_SECTION.get(category)
                if section_key:
                    gaps_by_section.setdefault(section_key, []).append(gap)
                else:
                    unmapped_gaps.append(gap)

            # UI lot A / A3 — les sections que le client a marquees « a
            # modifier » sont patchees meme si Emma n'y voit pas d'ecart ; le
            # commentaire lui-meme arrive dans le prompt par `_run_agent`.
            from app.services.retour_client import sections_a_reviser

            sections_avant = set(gaps_by_section)
            gaps_by_section = sections_a_reviser(gaps_by_section, execution.validation_history)
            if set(gaps_by_section) - sections_avant:
                logger.info(
                    f"[REVISION-001][HITL] Sections ajoutees par le retour client : "
                    f"{sorted(set(gaps_by_section) - sections_avant)}"
                )

            if unmapped_gaps:
                unmapped_cats = sorted({g.get("category", "?") for g in unmapped_gaps})
                logger.info(
                    f"[REVISION-001][HITL] {len(unmapped_gaps)} gaps with unmapped categories "
                    f"({unmapped_cats}) skipped this revision"
                )

            if not gaps_by_section:
                # Rien de patchable -> fallback fix_gaps (filet de securite)
                logger.warning(
                    "[REVISION-001][HITL] No mappable gaps for patch mode "
                    "-> fallback to fix_gaps (regenere tout)"
                )
                revision_result = await self._run_agent(
                    agent_id="architect",
                    mode="fix_gaps",
                    input_data={
                        "current_solution": previous_design,
                        "coverage_gaps": critical_gaps,
                        "uncovered_use_cases": uncovered_ucs,
                        "iteration": revision_count,
                        "previous_score": extra_data.get("coverage_score", 0),
                    },
                    execution_id=execution_id,
                    project_id=project_id
                )
                if revision_result.get("success"):
                    results["artifacts"]["ARCHITECTURE"] = revision_result["output"]
                    architect_tokens += revision_result["output"]["metadata"].get("tokens_used", 0)
                    self._save_deliverable(execution_id, "architect", "solution_design_revised", revision_result["output"])
                    logger.info("[Architecture Resume] Marcus fallback fix_gaps revision completed")
                else:
                    logger.warning("[Architecture Resume] Marcus fallback fix_gaps revision failed, keeping original")
            else:
                # Mode patch : un appel par section impactee.
                logger.info(
                    f"[REVISION-001][HITL] Patching {len(gaps_by_section)} section(s): "
                    f"{list(gaps_by_section.keys())} ({sum(len(g) for g in gaps_by_section.values())} gaps)"
                )
                arch_artifact = results["artifacts"].get("ARCHITECTURE", {})
                if not isinstance(previous_design, dict):
                    logger.error(
                        "[REVISION-001][HITL] previous_design is not a dict (type=%s) - aborting patch",
                        type(previous_design).__name__,
                    )
                else:
                    patched_solution = dict(previous_design)
                    any_patch_success = False

                    for section_key, section_gaps in gaps_by_section.items():
                        current_section = patched_solution.get(section_key, {})

                        patch_result = await self._run_agent(
                            agent_id="architect",
                            mode="patch",
                            input_data={
                                "section_key": section_key,
                                "current_section": current_section,
                                "fix_instructions": section_gaps,
                            },
                            execution_id=execution_id,
                            project_id=project_id,
                        )

                        if patch_result.get("success"):
                            patched_section = patch_result["output"].get("content", {})
                            if isinstance(patched_section, dict):
                                if section_key in patched_section and isinstance(patched_section[section_key], dict):
                                    patched_section = patched_section[section_key]
                                patched_solution[section_key] = _merge_patched_section(
                                    patched_solution.get(section_key, {}), patched_section, section_key, logger
                                )
                            else:
                                logger.warning(
                                    f"[REVISION-001][HITL] Patch result for {section_key} "
                                    f"is not a dict, skipping merge"
                                )
                                continue

                            architect_tokens += patch_result["output"].get("metadata", {}).get("tokens_used", 0)
                            self._save_deliverable(
                                execution_id, "architect",
                                f"solution_design_revised_patch_{section_key}",
                                patch_result["output"],
                            )
                            any_patch_success = True
                            logger.info(
                                f"[REVISION-001][HITL] Patched section '{section_key}' "
                                f"({len(section_gaps)} gaps) successfully"
                            )
                        else:
                            logger.warning(
                                f"[REVISION-001][HITL] Patch failed for section '{section_key}' "
                                f"- keeping previous version"
                            )

                    if any_patch_success:
                        # Reconstituer l'artifact ARCHITECTURE avec le solution patche.
                        results["artifacts"]["ARCHITECTURE"] = {
                            "content": patched_solution,
                            "metadata": arch_artifact.get("metadata", {}) if isinstance(arch_artifact, dict) else {},
                        }
                        self._save_deliverable(
                            execution_id, "architect",
                            "solution_design_revised",
                            {"content": patched_solution, "metadata": arch_artifact.get("metadata", {}) if isinstance(arch_artifact, dict) else {}},
                        )
                        logger.info(
                            f"[Architecture Resume] Marcus revision completed "
                            f"({len(gaps_by_section)} sections patched)"
                        )
                    else:
                        logger.error(
                            f"[REVISION-001][HITL] All {len(gaps_by_section)} section patches failed "
                            f"- keeping original architecture"
                        )

            # Re-validate with Emma
            self._update_progress(execution, "research_analyst", "running", 68,
                                 "Re-validating coverage after revision...")

            all_use_cases = self._get_use_cases(execution_id, limit=None)
            solution_design = results["artifacts"].get("ARCHITECTURE", {}).get("content", {})

            validate_result = await self._run_agent(
                agent_id="research_analyst",
                mode="validate",
                input_data=self._entree_validation(execution_id, solution_design, all_use_cases),
                execution_id=execution_id,
                project_id=project_id
            )

            if validate_result.get("success"):
                coverage_report = validate_result["output"].get("content", {})
                coverage_pct = coverage_report.get("overall_coverage_score",
                                coverage_report.get("coverage_percentage", 0))
                emma_tokens = validate_result["output"].get("metadata", {}).get("tokens_used", 0)
                results["metrics"]["total_tokens"] += emma_tokens

                self._save_deliverable(execution_id, "research_analyst", "coverage_report", validate_result["output"])
                results["artifacts"]["COVERAGE"] = validate_result["output"]

                new_gaps = coverage_report.get("critical_gaps", coverage_report.get("gaps", []))
                new_uncovered = coverage_report.get("uncovered_use_cases", [])

                logger.info(f"[Architecture Resume] Re-validation coverage: {coverage_pct}%")

                # Même porte : toujours une pause au-dessus du minimum
                if coverage_pct >= COVERAGE_MIN_PROCEED:
                    # Pause again for another HITL decision
                    coverage_data = {
                        "approval_type": "architecture_coverage",
                        "coverage_score": coverage_pct,
                        "critical_gaps": new_gaps,
                        **compte_besoins(coverage_report),
                        "uncovered_use_cases": new_uncovered,
                        "revision_count": revision_count,
                        "max_revisions": MAX_ARCHITECTURE_REVISIONS,
                    }
                    execution.agent_execution_status.setdefault("research_analyst", {})
                    execution.agent_execution_status["research_analyst"]["state"] = "waiting_approval"
                    execution.agent_execution_status["research_analyst"]["extra_data"] = coverage_data
                    execution.agent_execution_status["research_analyst"]["message"] = (
                        f"Coverage {coverage_pct}% after revision {revision_count}"
                    )
                    flag_modified(execution, "agent_execution_status")
                    try:
                        sm.transition_to("waiting_architecture_validation")
                    except Exception as e:
                        logger.warning(f"[StateMachine] transition failed: {e}")
                        execution.status = ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION
                    self.db.commit()

                    logger.info(f"[Architecture Resume] ⏸️ Re-paused — {coverage_pct}%")
                    return results  # Pause again
                else:
                    # D1 : si l'annulation est demandee, retourner par le chemin
                    # cooperatif — l'execution se ferme en CANCELLED, pas en FAILED
                    self._annule_si_demandee(execution, "la reprise d'architecture")
                    try:
                        sm.transition_to("failed")
                    except Exception as e:
                        logger.warning(f"[StateMachine] transition failed: {e}")
                        execution.status = ExecutionStatus.FAILED
                    self._update_progress(execution, "research_analyst", "failed", 72,
                                         f"Coverage still too low ({coverage_pct}%)")
                    self.db.commit()
                    raise Exception(f"Architecture coverage too low after revision: {coverage_pct}%")
            else:
                logger.warning("[Architecture Resume] Emma re-validation failed, proceeding anyway")

        # ── APPROVE or POST-REVISE: Continue from Phase 3.4 ──
        logger.info("[Architecture Resume] Continuing from Phase 3.4 (Gap Analysis)")
        self._update_progress(execution, "architect", "running", 70, "Analyzing implementation gaps...")

        final_solution_design = results["artifacts"].get("ARCHITECTURE", {}).get("content", {})

        # Phase 3.4: Gap Analysis
        gap_result = await self._run_agent(
            agent_id="architect",
            mode="gap",
            input_data=self._entree_gap(execution_id, final_solution_design,
                                        results["artifacts"].get("AS_IS", {}).get("content", {})),
            execution_id=execution_id,
            project_id=project_id
        )

        if gap_result.get("success"):
            results["artifacts"]["GAP"] = gap_result["output"]
            architect_tokens += gap_result["output"]["metadata"].get("tokens_used", 0)
            self._save_deliverable(execution_id, "architect", "gap_analysis", gap_result["output"])
            logger.info("[Phase 3.4] ✅ Gap Analysis (resume)")
            if porte_franchie:   # mission WBS reprise : un échec du WBS reprendra au WBS
                self._save_checkpoint(execution, "phase3_4_gap")
        else:
            results["artifacts"]["GAP"] = {"artifact_id": "GAP-001", "content": {"gaps": []}}
            logger.warning("[Phase 3.4] ⚠️ Gap Analysis failed (resume)")

        # Continue with Phase 3.5 (WBS), then 4, 5, 6 — même chemin que la reprise au WBS.
        selected_agents = execution.selected_agents
        if isinstance(selected_agents, str):
            selected_agents = json.loads(selected_agents)
        return await self._wbs_puis_experts(
            project, execution, execution_id, project_id, results, selected_agents or [],
            sm, architect_tokens=architect_tokens, libelle="resume")

    async def _wbs_puis_experts(self, project, execution, execution_id: int, project_id: int,
                                results: Dict[str, Any], selected_agents: List[str], sm,
                                architect_tokens: int = 0, libelle: str = "resume") -> Dict[str, Any]:
        """Phase 3.5 (WBS de Marcus) puis phases 4 à 6. Partagé par la reprise après la porte
        d'architecture et par la reprise au WBS (`phase3_5`, mission WBS reprise du 16/12/2026) :
        le WBS lit la conception et les écarts de `results["artifacts"]`, rien d'autre ne part."""
        self._update_progress(execution, "architect", "running", 74, "Creating work breakdown...")
        # Fusion atelier/studio (06/12) : WBS du studio (F1.1a/G2), voir la phase 3.5 ci-dessus.
        wbs_result = await self._run_agent(
            agent_id="architect",
            mode="wbs",
            input_data={
                "gaps": results["artifacts"].get("GAP", {}).get("content", {}),
                "architecture": results["artifacts"].get("ARCHITECTURE", {}).get("content", {}),
                "constraints": project.compliance_requirements or project.architecture_notes or ""
            },
            execution_id=execution_id,
            project_id=project_id
        )

        self._exiger_wbs(wbs_result)
        results["artifacts"]["WBS"] = wbs_result["output"]
        architect_tokens += wbs_result["output"]["metadata"].get("tokens_used", 0)
        self._save_deliverable(execution_id, "architect", "wbs", wbs_result["output"])
        logger.info(f"[Phase 3.5] ✅ WBS ({libelle})")

        results["metrics"]["tokens_by_agent"]["architect"] = architect_tokens
        results["metrics"]["total_tokens"] += architect_tokens

        self._save_checkpoint(execution, "phase3_wbs")
        self._update_progress(execution, "architect", "completed", 78, f"Architecture complete ({libelle})")

        # BUG-011 fix: Transition to phase3_complete before entering phase4
        try:
            sm.transition_to("sds_phase3_complete")
        except Exception as e:
            logger.warning(f"[StateMachine] transition to sds_phase3_complete failed: {e}")

        return await self._execute_from_phase4(
            project, execution, execution_id, project_id, results, selected_agents or []
        )


# ════════════════════════════════════════════════════════════════════════════════
# BUILD PHASE METHODS - Refactored from pm_orchestrator.py
# ════════════════════════════════════════════════════════════════════════════════

class BuildPhaseService:
    """
    Service pour gérer la phase BUILD.
    Séparé de PMOrchestratorServiceV2 pour clarté.
    """
    
    def __init__(self, db: Session):
        self.db = db
    
    def prepare_build_phase(self, project_id: int, user_id: int) -> Dict[str, Any]:
        """
        Prépare la phase BUILD : vérifie le projet, parse le WBS, crée les TaskExecution.
        
        Returns:
            Dict avec execution_id, tasks_created, ou erreur
        """
        from app.models.project import Project, ProjectStatus
        from app.models.execution import Execution, ExecutionStatus
        from app.models.task_execution import TaskExecution, TaskStatus
        from app.models.wbs_task_type import infer_task_type
        from app.models.agent_deliverable import AgentDeliverable
        
        # 1. Vérifier le projet
        project = self.db.query(Project).filter(
            Project.id == project_id,
            Project.user_id == user_id
        ).first()
        
        if not project:
            return {"success": False, "error": "Project not found", "code": 404}
        
        # D2 : un projet BUILD_IN_PROGRESS est admis si la derniere execution
        # (le BUILD qui l'a bloque) est terminale (FAILED / CANCELLED / COMPLETED) —
        # c'est le cas d'un BUILD interrompu ou echoue. Un projet jamais approuve
        # reste refuse (DRAFT, READY, active...), tout comme une BUILD qui tourne.
        if project.status != ProjectStatus.SDS_APPROVED and project.status != ProjectStatus.BUILD_IN_PROGRESS:
            return {
                "success": False,
                "error": f"Project must be in SDS_APPROVED status. Current: {project.status.value}",
                "code": 400
            }

        # 2. Récupérer la dernière exécution
        execution = self.db.query(Execution).filter(
            Execution.project_id == project_id
        ).order_by(Execution.id.desc()).first()

        if not execution:
            return {"success": False, "error": "No execution found for this project", "code": 400}

        if project.status == ProjectStatus.BUILD_IN_PROGRESS:
            terminal_statuses = (
                ExecutionStatus.COMPLETED,
                ExecutionStatus.FAILED,
                ExecutionStatus.CANCELLED,
            )
            if execution.status not in terminal_statuses:
                return {
                    "success": False,
                    "error": f"Project already has a BUILD in progress. Current: {execution.status.value}",
                    "code": 400,
                }
        
        # 3. Récupérer le WBS de Marcus
        # F1.3 : le WBS en vigueur (le dernier), plus `.first()` sans ordre.
        from app.services.version_en_vigueur import wbs_en_vigueur
        wbs_deliverable = wbs_en_vigueur(self.db, execution.id)
        
        if not wbs_deliverable:
            return {"success": False, "error": "No WBS found. Run the Design phase first.", "code": 400}
        
        # 4. Parser le WBS
        wbs_data = self._parse_wbs_content(wbs_deliverable.content)
        if not wbs_data:
            return {"success": False, "error": "Failed to parse WBS content", "code": 400}
        
        # 5. Extraire les tâches
        tasks = self._extract_tasks_from_wbs(wbs_data)
        if not tasks:
            return {"success": False, "error": "WBS contains no tasks", "code": 400}
        
        # 5b. Vérifier si des tasks existent déjà pour cette exécution
        existing_tasks = self.db.query(TaskExecution).filter(
            TaskExecution.execution_id == execution.id
        ).count()
        
        if existing_tasks > 0:
            # Tasks already exist - just reuse them
            # Reset status for retry
            self.db.query(TaskExecution).filter(
                TaskExecution.execution_id == execution.id,
                TaskExecution.status.in_([TaskStatus.FAILED, TaskStatus.RUNNING])
            ).update({"status": TaskStatus.PENDING, "attempt_count": 0, "last_error": None}, synchronize_session=False)
            # B9 : taches creees avant le 23/12/2026, sans leur contenu.
            from app.services import contenu_tache_build
            contenu_tache_build.completer(
                self.db.query(TaskExecution).filter(TaskExecution.execution_id == execution.id).all(), tasks)
            
            execution.status = ExecutionStatus.RUNNING
            project.status = ProjectStatus.BUILD_IN_PROGRESS
            self.db.commit()
            
            return {
                "success": True,
                "execution_id": execution.id,
                "project_id": project_id,
                "tasks_created": existing_tasks
            }
        
        # 6. Créer les TaskExecution (seulement si aucune n'existe)
        agent_mapping = {
            "jordan": "devops", "raj": "admin", "diego": "apex", 
            "zara": "lwc", "elena": "qa", "aisha": "data", 
            "lucas": "trainer", "marcus": "architect"
        }
        
        from app.services import contenu_tache_build
        created_tasks = 0
        for task in tasks:
            assigned = task.get("assigned_agent", task.get("assigned_to", "")).lower()
            agent_id = agent_mapping.get(assigned, assigned)
            
            # FIX-TASKTYPE-001 (05/08) : le task_type etait perdu a l'insertion.
            # Le WBS de Marcus le fournit pourtant pour 100% des taches ("dev_apex",
            # "test_unit", "dev_flow"...), mais il n'etait jamais recopie ici : la
            # colonne restait NULL (413 lignes sur 476 en base). En aval,
            # phased_build_executor._group_apex_classes lisait
            # task.get("task_type", "") — le defaut ne s'applique QUE si la cle est
            # absente ; ici elle existe a None — puis appelait .lower() dessus, d'ou
            # 'NoneType' object has no attribute 'lower' et le crash instantane de la
            # phase 2 (execution 165, premier passage historique en phase 2).
            # La donnee n'etait donc pas manquante en amont : elle etait perdue ici.
            # C'est pourquoi le correctif est la persistance, pas un `or ""` defensif :
            # sans task_type, le regroupement classe/test de la phase 2 serait de toute
            # facon degrade meme sans crash.
            # Repli sur infer_task_type() (deja present dans le depot, jamais appele)
            # si un WBS plus ancien ne portait pas le champ.
            wbs_task_type = task.get("task_type") or task.get("type")
            if not wbs_task_type:
                wbs_task_type = infer_task_type(
                    task.get("name", task.get("title", "")) or "",
                    task.get("description", "") or ""
                ).value

            task_exec = TaskExecution(
                execution_id=execution.id,
                task_id=task.get("id", task.get("task_id", f"TASK-{created_tasks+1:03d}")),
                task_name=task.get("name", task.get("title", "Unnamed task")),
                phase_name=task.get("phase_name", task.get("phase", "Build")),
                assigned_agent=agent_id,
                task_type=wbs_task_type,
                status=TaskStatus.PENDING,
                depends_on=task.get("dependencies", []),
                **contenu_tache_build.champs(task),  # B9 : la specification, pas seulement le titre
            )
            self.db.add(task_exec)
            created_tasks += 1
        
        # 7. Mettre à jour les statuts
        execution.status = ExecutionStatus.RUNNING
        project.status = ProjectStatus.BUILD_IN_PROGRESS
        
        self.db.commit()
        
        return {
            "success": True,
            "execution_id": execution.id,
            "project_id": project_id,
            "tasks_created": created_tasks
        }
    
    def _parse_wbs_content(self, content: Any) -> Optional[Dict]:
        """
        Parse le contenu WBS qui peut être dans plusieurs formats.
        """
        import json
        import re
        
        try:
            # Si c'est déjà un dict
            if isinstance(content, dict):
                wbs_content = content
            else:
                wbs_content = json.loads(content)
            
            # Naviguer dans la structure imbriquée
            if "content" in wbs_content and isinstance(wbs_content["content"], dict):
                inner_content = wbs_content["content"]
                
                if "raw" in inner_content and isinstance(inner_content["raw"], str):
                    raw_json = inner_content["raw"]
                    
                    # Nettoyer les fences markdown
                    if raw_json.startswith("```json"):
                        raw_json = raw_json[7:].lstrip()
                    elif raw_json.startswith("```"):
                        raw_json = raw_json[3:].lstrip()
                    
                    if "```" in raw_json:
                        raw_json = raw_json[:raw_json.index("```")]
                    
                    try:
                        return json.loads(raw_json)
                    except json.JSONDecodeError:
                        # Essayer de trouver un objet JSON valide
                        match = re.search(r'\{.*\}', raw_json, re.DOTALL)
                        if match:
                            return json.loads(match.group())
                        return None
                else:
                    return inner_content
            else:
                return wbs_content
                
        except Exception as e:
            logger.error(f"Failed to parse WBS content: {e}")
            return None
    
    # FIX-TASKVIS-001 : correspondance groupe WBS -> phase technique BUILD v2.
    _WBS_PHASE_RULES = [
        (1, ["modele de donnees", "modèle de données", "data model", "initialisation", "environnement", "depot", "dépôt", "validation", "owd"]),
        (2, ["apex", "trigger", "batch", "scheduler", "test"]),
        (3, ["interface", "lwc", "lightning", "reporting"]),
        (4, ["flow", "declarative", "déclarative"]),
        (5, ["securite", "sécurité", "permission", "partage"]),
        (6, ["migration", "documentation", "deploiement", "déploiement"]),
    ]

    def _build_phase_for_wbs(self, wbs_name: str) -> str:
        """Devine la phase BUILD v2 (1-6) d'un groupe WBS, defaut 6."""
        low = (wbs_name or "").lower()
        for num, kws in self._WBS_PHASE_RULES:
            if any(k in low for k in kws):
                return f"Phase {num}"
        return "Phase 6"

    def _extract_tasks_from_wbs(self, wbs_data: Dict) -> List[Dict]:
        """
        Extrait les tâches du WBS parsé.
        """
        tasks = []
        
        if "phases" in wbs_data and isinstance(wbs_data["phases"], list):
            for phase in wbs_data["phases"]:
                phase_name = phase.get("name", "Unknown Phase")
                # FIX-TASKVIS-001 (02/08) : prefixer le groupe WBS par sa phase BUILD v2.
                # L'interface de suivi filtre les taches d'une phase en cherchant
                # "phase N" dans phase_name ; sans ce prefixe le panneau reste vide.
                phase_name = f"{self._build_phase_for_wbs(phase_name)} \u00b7 {phase_name}"
                for task in phase.get("tasks", []):
                    task["phase_name"] = phase_name
                    tasks.append(task)
        elif "tasks" in wbs_data:
            tasks = wbs_data["tasks"]
        
        return tasks
    
    def get_build_tasks(self, execution_id: int) -> Dict[str, Any]:
        """
        Récupère les tâches BUILD pour une exécution.
        """
        from app.models.task_execution import TaskExecution
        
        tasks = self.db.query(TaskExecution).filter(
            TaskExecution.execution_id == execution_id
        ).order_by(TaskExecution.id).all()
        
        result = []
        for task in tasks:
            result.append({
                "id": task.id,
                "task_id": task.task_id,
                "task_name": task.task_name,
                "phase_name": task.phase_name,
                "assigned_agent": task.assigned_agent,
                "status": task.status.value if task.status else "pending",
                "attempt_count": task.attempt_count or 0,
                "depends_on": task.depends_on or [],
                "started_at": task.started_at.isoformat() if task.started_at else None,
                "completed_at": task.completed_at.isoformat() if task.completed_at else None
            })
        
        return {
            "execution_id": execution_id,
            "tasks": result,
            "total": len(result),
            "completed": sum(1 for t in result if t["status"] == "completed"),
            "failed": sum(1 for t in result if t["status"] == "failed"),
            "running": sum(1 for t in result if t["status"] == "running")
        }
    
    def pause_build(self, execution_id: int) -> Dict[str, Any]:
        """
        Met en pause la phase BUILD.
        """
        from app.models.execution import Execution
        from sqlalchemy.orm.attributes import flag_modified

        
        execution = self.db.query(Execution).filter(Execution.id == execution_id).first()
        if not execution:
            return {"success": False, "error": "Execution not found", "code": 404}
        
        if execution.status.value not in ["running", "building"]:
            return {"success": False, "error": f"Cannot pause. Status is {execution.status.value}", "code": 400}
        
        # Set pause flag
        if not execution.agent_execution_status:
            execution.agent_execution_status = {}
        execution.agent_execution_status["build_paused"] = True
        execution.agent_execution_status["paused_at"] = datetime.now(timezone.utc).isoformat()
        flag_modified(execution, "agent_execution_status")
        
        self.db.commit()
        
        return {
            "success": True,
            "status": "paused",
            "message": "BUILD paused. Current task will complete, then execution will wait.",
            "execution_id": execution_id
        }
    
    def resume_build(self, execution_id: int) -> Dict[str, Any]:
        """
        Reprend la phase BUILD après une pause.
        """
        from app.models.execution import Execution
        from sqlalchemy.orm.attributes import flag_modified

        
        execution = self.db.query(Execution).filter(Execution.id == execution_id).first()
        if not execution:
            return {"success": False, "error": "Execution not found", "code": 404}
        
        if not execution.agent_execution_status or not execution.agent_execution_status.get("build_paused"):
            return {"success": False, "error": "BUILD is not paused", "code": 400}
        
        # Clear pause flag
        execution.agent_execution_status["build_paused"] = False
        execution.agent_execution_status["resumed_at"] = datetime.now(timezone.utc).isoformat()
        flag_modified(execution, "agent_execution_status")
        
        self.db.commit()
        
        return {
            "success": True,
            "status": "resumed",
            "message": "BUILD resumed",
            "execution_id": execution_id
        }

