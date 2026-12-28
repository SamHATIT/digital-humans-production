"""
Phased Build Executor - BUILD v2
Orchestrateur principal du BUILD par phases.
"""
import logging
import json
import re
from typing import Dict, List, Any, Optional
from datetime import datetime
from enum import Enum

from app.services import tests_apex
from app.services import aiguillage_build
from app.services.phase_context_registry import PhaseContextRegistry
from app.services.phase_aggregator import PhaseAggregator
from app.services.jordan_deploy_service import JordanDeployService, PHASE_CONFIGS

logger = logging.getLogger(__name__)


class LotEnEchec(RuntimeError):
    """B8 : un lot du BUILD n'a rien rendu apres un nouvel essai. La phase s'arrete et le dit."""

    def __init__(self, agent: str, tasks: List[Dict], cause: str):
        self.taches = [str(t.get("task_id") or t.get("id") or t.get("name")) for t in tasks]
        super().__init__(f"Lot en echec ({agent}, taches {', '.join(self.taches)}) : {cause}")


class PhaseStatus(str, Enum):
    PENDING = "pending"
    GENERATING = "generating"
    AGGREGATING = "aggregating"
    REVIEWING = "reviewing"
    PR_CREATED = "pr_created"
    DEPLOYING = "deploying"
    RETRIEVING = "retrieving"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRY = "retry"


# Mapping task_type → phase
TASK_TYPE_TO_PHASE = {
    # ── FIX-PHASEMAP-001 (08/08/2026) ──────────────────────────────────────
    # Le WBS de Marcus a change de vocabulaire : il produit "dev_data_model",
    # "dev_apex", "dev_flow"... la ou cette table n'attendait que
    # "create_object", "apex_class", "flow". Aucun terme ne correspondait, tout
    # retombait sur le repli par agent — qui classe Diego en phase 2 et
    # n'atteint jamais Raj. Consequence observee sur l'execution 166 : les 7
    # taches de modele de donnees restaient PENDING pendant que Diego generait
    # de l'Apex contre des objets inexistants. Detecte par Sam a l'oeil nu.
    # Les deux vocabulaires sont desormais reconnus : les anciennes executions
    # restent lisibles, les nouvelles fonctionnent.
    "dev_data_model": 1,
    "setup_environment": 1,
    "setup_repository": 1,
    "devops_setup": 1,

    "dev_apex": 2,
    "test_unit": 2,
    "test_integration": 2,

    # B9 (23/12/2026) : mises en page, applications et rapports sont des taches de Raj. En phase 3 et 6,
    # elles partaient chez Zara et Aisha. En phase 5, Raj les ecrit apres les composants qu'elles placent.
    "config_layouts": 5,
    "config_apps": 5,

    "dev_flow": 4,
    "dev_validation": 4,

    "config_profiles": 5,
    # ── FIX-PHASEMAP-002 (10/08/2026) ────────────────────────────────────
    # Trois types ANNONCES a Marcus dans son prompt n'etaient pas routes
    # ici. Constate sur l'execution 167 : le prompt marcus_architect.yaml
    # declare 23 types de taches, cette table n'en reconnaissait que 20.
    # Les orphelins retombaient sur le repli par agent — qui fonctionne,
    # mais classe approximativement.
    #
    # dev_lwc est le plus genant : c'est le composant Lightning, phase 3.
    # Le repli par agent l'aurait envoye ailleurs.
    #
    # REGLE A TENIR : tout type ajoute au prompt de Marcus doit etre ajoute
    # ici le meme jour. Le prompt et cette table sont un seul contrat.
    "dev_lwc": 3,          # Zara — composants Lightning
    # BUILD 205 (25/12/2026) : en phase 4, le code de la phase 2 lisait un cumul qui n'existait pas encore. Une
    # formule ou un cumul ne dépend que de champs : il se crée avec eux.
    "dev_formula": 1,
    "doc_training": 6,     # Lucas — supports de formation, en fin de cycle
    "setup_permissions": 5,
    "config_sharing": 5,

    "config_reports": 5,
    "test_uat": 6,
    "doc_technical": 6,
    "doc_user": 6,
    "deploy_prepare": 6,
    "deploy_validate": 6,
    "deploy_execute": 6,

    # Phase 1: Data Model
    "create_object": 1,
    "create_field": 1,
    "record_type": 1,
    "list_view": 1,
    "simple_validation_rule": 1,
    "object_configuration": 1,
    "custom_object": 1,
    "custom_field": 1,
    
    # Phase 2: Business Logic
    "apex_class": 2,
    "apex_trigger": 2,
    "apex_test": 2,
    "apex_helper": 2,
    "apex_batch": 2,
    "apex_scheduler": 2,
    "apex_service": 2,
    "apex_controller": 2,
    
    # Phase 3: UI Components
    "lwc_component": 3,
    "aura_component": 3,
    "flexipage": 3,
    "custom_tab": 3,
    "lightning_page": 3,
    
    # Phase 4: Automation
    "flow": 4,
    "complex_validation_rule": 4,
    "approval_process": 4,
    "workflow_rule": 4,
    "process_builder": 4,
    
    # Phase 5: Security & Access
    "permission_set": 5,
    "profile": 5,
    "sharing_rule": 5,
    "page_layout": 5,
    "page_layout_assignment": 5,
    
    # Phase 6: Data Migration
    "data_migration": 6,
    "data_load": 6,
    "data_transform": 6,
    "data_validation": 6,
}


class PhasedBuildExecutor:
    """
    Orchestrateur principal du BUILD v2.
    Exécute les 6 phases séquentiellement avec sub-batching.
    """
    
    BUILD_PHASES = [
        {"phase": 1, "name": "data_model", "agent": "raj"},
        {"phase": 2, "name": "business_logic", "agent": "diego"},
        {"phase": 3, "name": "ui_components", "agent": "zara"},
        {"phase": 4, "name": "automation", "agent": "raj"},
        {"phase": 5, "name": "security", "agent": "raj"},
        {"phase": 6, "name": "data_migration", "agent": "aisha"},
    ]
    
    MAX_RETRIES = 3
    #: Salesforce ne signale qu'une erreur par composant à la fois, et seul le lot visé est refait : essais plus nombreux.
    MAX_REFUS_SALESFORCE = 5
    MAX_REFUS_STRUCTURE = 5
    # B14/B15 : passages des tests Apex dans l'org en fin de BUILD (donc trois corrections au plus par classe).
    MAX_ESSAIS_TESTS = 4
    
    def __init__(self, project_id: int, execution_id: int, db):
        self.project_id = project_id
        self.execution_id = execution_id
        self.db = db
        
        self.context_registry = PhaseContextRegistry()
        self.aggregator = PhaseAggregator()
        self.jordan_service = None
        
        self._hors_perimetre: List[Dict[str, str]] = []
        self._cause_lot = ""
        self.phase_results: Dict[int, Dict] = {}
        self.current_phase = 0
        self._refs_par_phase: Dict[int, List[str]] = {}  # B9 : taches reelles de chaque phase
        self._taches_du_build: List[Dict] = []  # B15 : l'auteur d'un test lit les regles et les droits du WBS
        self._reglages: List[Dict[str, str]] = []  # fuseau, alertes, groupes : regles par le BUILD lui-meme
        self._registres: Dict[int, Dict] = {}  # B14 : ce que chaque phase a deploye
    
    async def initialize(self):
        """Initialise les services."""
        self.jordan_service = JordanDeployService(self.project_id, self.db, execution_id=self.execution_id)
        await self.jordan_service.initialize()
        logger.info(f"[PhasedBuild] Initialized for project {self.project_id}, execution {self.execution_id}")
    
    async def close(self):
        """Ferme les connexions."""
        if self.jordan_service:
            await self.jordan_service.close()
    
    # ═══════════════════════════════════════════════════════════════
    # MAIN EXECUTION
    # ═══════════════════════════════════════════════════════════════
    
    async def execute_build(self, wbs_tasks: List[Dict]) -> Dict[str, Any]:
        """
        Exécute le BUILD complet.
        
        Args:
            wbs_tasks: Liste des tâches WBS
            
        Returns:
            Résultat global du BUILD
        """
        logger.info(f"[PhasedBuild] Starting BUILD with {len(wbs_tasks)} tasks")
        
        result = {
            "success": True,
            "execution_id": self.execution_id,
            "phases_completed": 0,
            "phases_failed": 0,
            "phase_results": {},
            "total_time_seconds": 0,
            "deployed_components": [],
        }
        
        start_time = datetime.now()
        self._taches_du_build = wbs_tasks
        
        try:
            # Group tasks by phase
            a_construire, services = self._trier(wbs_tasks)
            result["non_construites"] = self._non_construites  # ce que le BUILD laisse a une personne
            if not a_construire:
                raise RuntimeError("Aucune tache a construire dans ce WBS")
            # L'org d'abord : injoignable, rien ne pourra etre deploye et chaque lot serait paye pour rien.
            org = await self.jordan_service.verifier_connexion()
            if not org.get("connected"):
                raise RuntimeError(f"Org Salesforce injoignable : {org.get('error') or 'raison inconnue'}")
            # Avant la premiere automatisation : elle garde l'heure de l'org au jour de son activation.
            try:
                self._reglages = await self.jordan_service.regler_l_org(wbs_tasks)
            except Exception as e:
                logger.exception("[PhasedBuild] Reglages de l'org impossibles")
                self._reglages = [{"reglage": "org", "statut": "echec", "detail": f"{type(e).__name__}: {e}"}]
            result["reglages_org"] = self._reglages
            logger.info(f"[PhasedBuild] Reglages de l'org : {self._reglages}")
            self._marquer([self._ref(t) for t in services if aiguillage_build.phase_deployee_par(t) is None],
                          "COMPLETED")
            tasks_by_phase = self.group_tasks_by_phase(a_construire)
            self._refs_par_phase = {n: [self._ref(t) for t in ts] for n, ts in tasks_by_phase.items()}
            phases_deja_deployees = self._charger_phases_deployees()
            logger.info(f"[PhasedBuild] Tasks grouped: {[(p, len(t)) for p, t in tasks_by_phase.items()]}")
            
            # Execute each phase sequentially
            for phase_config in self.BUILD_PHASES:
                phase_num = phase_config["phase"]
                phase_name = phase_config["name"]
                
                phase_tasks = tasks_by_phase.get(phase_num, [])
                if not phase_tasks:
                    logger.info(f"[PhasedBuild] Phase {phase_num} ({phase_name}): no tasks, skipping")
                    continue

                # REPRISE-BUILD-001 (15/11/2026, BUILD exec 185) : une phase
                # deja deployee n'est pas regeneree a la relance. La refaire
                # produisait un AUTRE plan (Raj n'est pas deterministe) qui
                # entrait en conflit avec ce qui est deja dans l'org :
                # « Duplicate label: Économie » sur une liste de valeurs
                # redeclaree sous d'autres noms d'API. On recharge le registre
                # de contexte de la phase, dont les suivantes ont besoin.
                snapshot = phases_deja_deployees.get(phase_num)
                if snapshot is not None and self._taches_toutes_terminees(phase_tasks):
                    self.context_registry.register_batch_output(phase_num, snapshot)
                    self._registres[phase_num] = snapshot
                    self.phase_results[phase_num] = {
                        "phase": phase_num, "phase_name": phase_name,
                        "success": True, "reprise": "deja_deployee",
                    }
                    result["phase_results"][phase_num] = self.phase_results[phase_num]
                    result["phases_completed"] += 1
                    logger.info(f"[PhasedBuild] Phase {phase_num} ({phase_name}) deja deployee — reprise sans regeneration")
                    continue
                
                deja = None
                if snapshot is not None:
                    restantes = self._taches_restantes(phase_tasks)
                    if 0 < len(restantes) < len(phase_tasks):
                        # Phase déployée à laquelle des tâches se sont ajoutées (205 : les formules) : on ne fait
                        # qu'elles, en sachant ce qui est déjà dans l'org.
                        deja, phase_tasks = snapshot, restantes
                        self.context_registry.register_batch_output(phase_num, snapshot)
                        self._refs_par_phase[phase_num] = [self._ref(t) for t in restantes]
                        logger.info(f"[PhasedBuild] Phase {phase_num} deja deployee : {len(restantes)} tache(s) a ajouter")

                self.current_phase = phase_num
                logger.info(f"[PhasedBuild] Phase {phase_num} ({phase_name}): {len(phase_tasks)} tasks")
                
                # Update phase status in DB
                await self._update_phase_status(phase_num, phase_name, PhaseStatus.GENERATING)
                
                # Execute phase
                refuses = self._charger_lots_refuses(phase_num)
                phase_result = await (self.execute_phase(phase_config, phase_tasks, lots_refuses=refuses) if refuses
                                      else self.execute_phase(phase_config, phase_tasks))
                lots_refuses = phase_result.pop("lots_refuses", None)
                self.phase_results[phase_num] = phase_result
                result["phase_results"][phase_num] = phase_result
                
                if phase_result.get("success"):
                    result["phases_completed"] += 1
                    result["deployed_components"].extend(phase_result.get("deployed_components", []))
                    await self._update_phase_status(phase_num, phase_name, PhaseStatus.COMPLETED)
                    registre = phase_result.pop("aggregated_snapshot", None)
                    if deja and registre:
                        registre = {**deja, **registre,
                                    "operations": (deja.get("operations") or []) + (registre.get("operations") or []),
                                    "files": {**(deja.get("files") or {}), **(registre.get("files") or {})}}
                    if registre:
                        self._registres[phase_num] = registre
                    self._sauver_phase_deployee(phase_num, registre)
                    self._marquer([self._ref(t) for t in services
                                   if aiguillage_build.phase_deployee_par(t) == phase_num], "COMPLETED")
                else:
                    result["phases_failed"] += 1
                    result["success"] = False
                    await self._update_phase_status(phase_num, phase_name, PhaseStatus.FAILED, 
                                                    error=phase_result.get("error"))
                    self._sauver_lots_refuses(phase_num, lots_refuses)
                    # Stop on failure
                    logger.error(f"[PhasedBuild] Phase {phase_num} failed, stopping BUILD")
                    break
            
            if result["success"]:
                vides = [self._ref(t) for t in services
                         if (n := aiguillage_build.phase_deployee_par(t)) is not None and not tasks_by_phase.get(n)]
                self._marquer(vides, "SKIPPED", "Aucune tache a deployer dans cette phase.")

            # B14 : « déployé » n'est pas « ça marche ». Les tests tournent dans l'org avant de dire le BUILD réussi.
            if result["success"] and self._registres:
                controle = await self._controler_l_org()
                result["controle_org"] = controle
                if not controle["ok"]:
                    result["success"] = False
                    result["error"] = f"Tout est deploye, mais le controle de l'org echoue : {controle['erreur']}"

            # Final packaging if all phases succeeded
            if result["success"] and result["phases_completed"] > 0:
                package_result = await self.jordan_service.generate_final_package_xml(
                    list(self.phase_results.keys())
                )
                result["package"] = package_result
            
        except Exception as e:
            logger.exception("[PhasedBuild] BUILD failed with exception")
            result["success"] = False
            result["error"] = str(e)
        
        result["total_time_seconds"] = (datetime.now() - start_time).total_seconds()
        
        logger.info(f"[PhasedBuild] BUILD complete: {result['phases_completed']} phases, "
                   f"success={result['success']}, time={result['total_time_seconds']:.1f}s")
        
        return result
    
    @staticmethod
    def _ref(task: Dict) -> str:
        return str(task.get("task_id") or task.get("id"))

    def _trier(self, tasks: List[Dict]):
        """B9 : (taches a construire, taches que le BUILD fait lui-meme). Les autres reviennent a une
        personne : marquees SKIPPED avec leur raison, jamais envoyees a un agent."""
        a_construire, services, humaines = [], [], {}
        for t in tasks:
            nature, raison = aiguillage_build.nature(t)
            if nature == aiguillage_build.CONSTRUCTION:
                a_construire.append(t)
            elif nature == aiguillage_build.SERVICE:
                services.append(t)
            else:
                humaines.setdefault(raison, []).append(self._ref(t))
        self._non_construites = {raison: list(refs) for raison, refs in humaines.items()}
        for raison, refs in humaines.items():
            self._marquer(refs, "SKIPPED", raison)
        logger.info(f"[PhasedBuild] {len(a_construire)} taches a construire, {len(services)} du ressort du BUILD, "
                    f"{sum(map(len, humaines.values()))} a faire par une personne")
        return a_construire, services

    def _marquer(self, refs: List[str], statut: str, raison: Optional[str] = None) -> None:
        if not refs:
            return
        try:
            from sqlalchemy import bindparam, text
            self.db.execute(text(
                "UPDATE task_executions SET status = CAST(:statut AS taskstatus), last_error = :raison "
                "WHERE execution_id = :exec_id AND task_id IN :refs"
            ).bindparams(bindparam("refs", expanding=True)),
                {"statut": statut, "raison": raison, "exec_id": self.execution_id, "refs": refs})
            self.db.commit()
        except Exception as e:
            self.db.rollback()
            logger.error(f"[PhasedBuild] Taches {refs} non marquees {statut} : {e}")

    async def execute_phase(self, phase_config: Dict, tasks: List[Dict], lots_refuses: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Exécute une phase complète.
        
        Flow:
        1. Generate batches (sub-batching)
        2. Aggregate outputs
        3. Elena review
        4. Jordan deploy
        """
        phase_num = phase_config["phase"]
        phase_name = phase_config["name"]
        agent = phase_config["agent"]
        
        result = {
            "phase": phase_num,
            "phase_name": phase_name,
            "agent": agent,
            "success": False,
            "batches": [],
            "deployed_components": [],
        }
        
        retry_count = 0
        # Compté à part (BUILD 205) : deux remarques d'Elena ne laissaient plus aucun essai pour corriger un refus de
        # Salesforce, le plus précis des deux.
        refus_salesforce = 0
        # Contrôles gratuits (format, cohérence) : ils ne consomment pas les essais d'Elena.
        refus_structure = 0
        # Règle de Sam (25/12/2026, 20 h 37) : une phase acceptée par Elena n'est plus relue par elle ; les corrections
        # demandées par Salesforce sont jugées par Salesforce et par les contrôles gratuits.
        elena_a_accepte = False
        retry_feedback = ""
        self._hors_perimetre: List[Dict[str, str]] = []
        # Lots précédents (indexés comme dans l'output précédent) :
        previous_batches: List[Dict] = []
        previous_task_batches: List[List[Dict]] = []
        previous_issues: List[Dict] = []
        a_relire = self._lots_repris(lots_refuses, tasks, phase_num)

        while retry_count < self.MAX_RETRIES:
            try:
                # Step 1: Generate batches
                await self._update_phase_status(phase_num, phase_name, PhaseStatus.GENERATING)
                
                if a_relire:
                    # Relance d'une phase refusée : ses lots sont relus tels quels, et seul un lot visé sera refait.
                    batches, task_batches_records = a_relire
                    a_relire = None
                elif not previous_batches:
                    batches, task_batches_records = await self._generate_phase_batches_records(
                        agent, tasks, phase_num, retry_feedback
                    )
                else:
                    # RELANCE CIBLEE (D3) : ne regenerer que les lots dont un
                    # fichier est cite dans les issues Elena ; les autres lots
                    # conservent leur output tel quel.
                    batches, task_batches_records = await self._generate_retry_batches(
                        agent, tasks, phase_num, retry_feedback,
                        previous_batches, previous_task_batches, previous_issues,
                    )
                result["lots_refuses"] = {"lots": batches, "taches": [[self._ref(t) for t in ts] for ts in task_batches_records]}
                result["batches"] = batches
                result["total_batches"] = len(batches)
                
                if not batches:
                    result["error"] = "No batches generated"
                    if self._hors_perimetre:  # B8 : on dit pourquoi
                        result["error"] = (f"Aucun lot : toutes les taches de la phase sont hors du perimetre "
                                           f"de {agent} — {self._hors_perimetre[0]['raison']}")
                        result["taches_hors_perimetre"] = list(self._hors_perimetre)
                    return result
                
                # Step 2: Aggregate
                await self._update_phase_status(phase_num, phase_name, PhaseStatus.AGGREGATING)
                
                aggregated = self.aggregator.aggregate(phase_num, batches)
                if phase_num == 5:
                    from app.services.champs_metadonnees import partage_des_objets
                    partage_des_objets(aggregated, self.context_registry.data_model_operations)
                if phase_num == 6:
                    aggregated["data_model_operations"] = self.context_registry.data_model_operations
                result["aggregated"] = {
                    "operations_count": len(aggregated.get("operations", [])),
                    "files_count": len(aggregated.get("files", {})),
                }
                
                # Register in context for subsequent phases
                self.context_registry.register_batch_output(phase_num, aggregated)
                
                # Step 3: Elena review
                await self._update_phase_status(phase_num, phase_name, PhaseStatus.REVIEWING)
                
                if elena_a_accepte:
                    review_result = self._controles_gratuits(phase_num, aggregated) or {"verdict": "PASS", "validation_type": "structural"}
                else:
                    review_result = await self._elena_review(phase_num, aggregated)
                result["review"] = review_result
                
                if review_result.get("verdict") == "FAIL":
                    gratuit = review_result.get("validation_type") == "structural"
                    if gratuit:
                        refus_structure += 1
                        logger.warning(f"[PhasedBuild] Phase {phase_num} : controle refuse, essai {refus_structure}/"
                                       f"{self.MAX_REFUS_STRUCTURE} : {review_result.get('issues')}")
                    else:
                        retry_count += 1
                        logger.warning(f"[PhasedBuild] Phase {phase_num} review FAIL, retry {retry_count}/{self.MAX_RETRIES}")
                    retry_feedback = review_result.get("feedback_for_developer", "") or ""
                    result["retry_feedback"] = retry_feedback
                    result["retry_issues"] = review_result.get("issues", []) or []
                    previous_batches = batches
                    previous_task_batches = task_batches_records
                    previous_issues = review_result.get("issues", []) or []

                    if retry_count >= self.MAX_RETRIES or refus_structure >= self.MAX_REFUS_STRUCTURE:
                        essais = refus_structure if gratuit else retry_count
                        result["error"] = f"Review failed after {essais} retries"
                        return result

                    # Retry with feedback
                    continue
                
                elena_a_accepte = True
                # Step 4: Create PR and deploy via Jordan
                await self._update_phase_status(phase_num, phase_name, PhaseStatus.DEPLOYING)
                
                # Create branch and PR
                branch_result = await self.jordan_service.create_phase_branch(phase_num, phase_name)
                branch_name = branch_result.get("branch_name", f"build/phase-{phase_num}")
                
                # Write files to branch
                files_to_commit = aggregated.get("files", {})
                if files_to_commit:
                    await self.jordan_service.commit_files(
                        files_to_commit,
                        f"feat(phase-{phase_num}): {phase_name} - {len(files_to_commit)} files"
                    )
                
                # Create PR
                pr_result = await self.jordan_service.create_phase_pr(
                    branch_name, phase_num, phase_name,
                    len(files_to_commit)
                )
                result["pr"] = pr_result
                
                # Deploy
                deploy_result = await self.jordan_service.deploy_phase(
                    phase_num,
                    aggregated,
                    branch_name,
                    pr_result.get("url")
                )
                result["deploy"] = deploy_result
                
                if deploy_result.get("success"):
                    result["success"] = True
                    result["deployed_components"] = deploy_result.get("deployed_components", [])
                    result["aggregated_snapshot"] = aggregated
                    
                    # Mark tasks as completed — sauf celles que l'agent a declarees hors de son
                    # perimetre (B8) : elles sont SKIPPED avec leur raison, pas terminees.
                    ecartees = {h["task_id"] for h in self._hors_perimetre}
                    result["taches_hors_perimetre"] = list(self._hors_perimetre)
                    self._marquer_hors_perimetre(self._hors_perimetre)
                    await self._mark_tasks_completed(
                        [t for t in tasks if str(t.get("task_id") or t.get("id")) not in ecartees])
                    
                    logger.info(f"[PhasedBuild] Phase {phase_num} completed successfully")
                    return result

                result["error"] = deploy_result.get("error", "Deploy failed")
                # B9 : une erreur portee par un composant (compilation, champ inconnu) revient a son auteur,
                # comme un refus d'Elena. Le deploiement est tout ou rien : l'org n'a pas change. Un refus
                # sans composant (org, droits, ecritures fermees) ne se corrige pas en reecrivant le code.
                fautifs = deploy_result.get("composants_en_echec") or []
                refus_salesforce += 1
                if not fautifs or refus_salesforce >= self.MAX_REFUS_SALESFORCE:
                    return result
                logger.warning(f"[PhasedBuild] Phase {phase_num} : deploiement refuse, {len(fautifs)} composant(s), "
                               f"essai {refus_salesforce}/{self.MAX_REFUS_SALESFORCE}")
                retry_feedback = "Salesforce a refuse le deploiement :\n" + "\n".join(
                    f"- {c.get('file')} : {c.get('issue')}" for c in fautifs)
                previous_batches, previous_task_batches, previous_issues = batches, task_batches_records, fautifs
                
            except LotEnEchec as e:
                # B8 : le lot a deja eu son nouvel essai ; refaire la phase entiere paierait a
                # nouveau tous les autres lots. Arret, avec les taches nommees.
                logger.error(f"[PhasedBuild] Phase {phase_num} arretee : {e}")
                result["error"] = str(e)
                result["taches_en_echec"] = e.taches
                return result

            except Exception as e:
                logger.exception(f"[PhasedBuild] Phase {phase_num} error")
                retry_count += 1
                result["error"] = str(e)
                
                if retry_count >= self.MAX_RETRIES:
                    return result
        
        return result
    
    # ═══════════════════════════════════════════════════════════════
    # BATCH GENERATION
    # ═══════════════════════════════════════════════════════════════
    
    def _publish_batch_progress(self, phase: int, done: int, total: int) -> None:
        """Publie l'avancement des lots en DB (lecture directe par l'interface)."""
        try:
            from sqlalchemy import text
            self.db.execute(text("""
                UPDATE build_phase_executions
                SET completed_batches = :done, total_batches = :total
                WHERE execution_id = :exec_id AND phase_number = :phase
            """), {"done": done, "total": total, "exec_id": self.execution_id, "phase": phase})
            self.db.commit()
        except Exception as e:
            logger.warning("[BATCHPROG] publication avancement echouee (non bloquant): %s", e)

    async def generate_phase_batches(
        self,
        agent: str,
        tasks: List[Dict],
        phase: int,
        retry_feedback: str = ""
    ) -> List[Dict]:
        """
        Génère les sous-lots pour une phase.

        Compat facade : renvoie uniquement les outputs des lots produits.
        """
        batches, _ = await self._generate_phase_batches_records(agent, tasks, phase, retry_feedback)
        return batches

    async def _generate_phase_batches_records(
        self,
        agent: str,
        tasks: List[Dict],
        phase: int,
        retry_feedback: str = ""
    ):
        """
        Similaire a generate_phase_batches, mais renvoie aussi la tache de chaque lot.

        Returns:
            (batches, task_batches) — lots produits et leurs taches, indexes pareil. Un lot hors
            perimetre est absent (note dans `_hors_perimetre`) ; un lot en echec leve LotEnEchec.
        """
        batches = []
        task_batches_records: List[List[Dict]] = []
        
        # Get context for this phase
        context = self.context_registry.get_context_for_batch(phase)
        
        # Group tasks into batches (1 object/class/component per batch)
        task_batches = self._create_task_batches(tasks, phase)
        
        logger.info(f"[PhasedBuild] Generating {len(task_batches)} batches for phase {phase}")
        # FIX-BATCHPROG-001 (02/08) : publier l'avancement lot par lot. Sans cela
        # l'interface affiche 0/0 pendant toute la phase (20-25 min) et parait figee.
        self._publish_batch_progress(phase, 0, len(task_batches))
        
        for i, batch_tasks in enumerate(task_batches):
            logger.debug(f"[PhasedBuild] Generating batch {i+1}/{len(task_batches)}")

            self._lots_voisins = list(batches)
            batch_result = await self._lot_ou_echec(agent, batch_tasks, phase, context, retry_feedback)
            if batch_result is None:  # hors perimetre : note, rien a agreger
                continue
            batches.append(batch_result)
            task_batches_records.append(batch_tasks)
            self._publish_batch_progress(phase, len(batches), len(task_batches))

            # Update context with this batch's output
            self.context_registry.register_batch_output(phase, batch_result)
            context = self.context_registry.get_context_for_batch(phase)

        return batches, task_batches_records

    async def _lot_ou_echec(self, agent: str, batch_tasks: List[Dict], phase: int, context: str,
                            retry_feedback: str = "") -> Optional[Dict]:
        """B8 : un lot, avec UN nouvel essai s'il ne rend rien ; puis LotEnEchec.

        Avant, un lot en echec etait ignore : la phase continuait sans lui et ses taches etaient
        marquees terminees. Rend None pour un lot que l'agent declare hors de son perimetre : ses
        taches sont notees avec la raison, et la phase continue.
        """
        self._cause_lot = ""
        for essai in (1, 2):
            lot = await self._generate_single_batch(agent, batch_tasks, phase, context, retry_feedback)
            if isinstance(lot, dict) and lot.get("out_of_scope"):
                raison = str(lot.get("reason") or "raison non donnee par l'agent")
                for t in batch_tasks:
                    ref = str(t.get("task_id") or t.get("id"))
                    if ref not in {h["task_id"] for h in self._hors_perimetre}:
                        self._hors_perimetre.append({"task_id": ref, "raison": raison})
                logger.warning(f"[PhasedBuild] Lot hors perimetre de {agent} : {raison}")
                return None
            if lot:
                return lot
            logger.warning(f"[PhasedBuild] Lot sans resultat ({agent}, essai {essai}/2) : {self._cause_lot}")
        raise LotEnEchec(agent, batch_tasks, self._cause_lot or "l'agent n'a rendu ni fichier ni operation")

    @staticmethod
    def _tache_du_lot(tasks: List[Dict]) -> Dict:
        """B8 : la tache transmise a l'agent porte TOUT le lot (la classe et ses tests).

        Les agents de code recoivent une seule tache : les suivantes sont ajoutees a sa description
        et a ses criteres. Une tache seule est transmise telle quelle.
        """
        if len(tasks) == 1:
            return tasks[0]
        principale = dict(tasks[0])
        lignes = [str(principale.get("description") or principale.get("name") or ""),
                  "", "Also required in this same batch (produce every item):"]
        criteres = []
        for t in tasks:
            c = t.get("validation_criteria", t.get("acceptance_criteria")) or []
            criteres += c if isinstance(c, list) else [str(c)]
        for t in tasks[1:]:
            lignes.append(f"- [{t.get('task_id') or t.get('id')}] {t.get('name')} "
                          f"({t.get('task_type')}): {t.get('description') or ''}")
        principale["description"] = "\n".join(lignes)
        if criteres:
            principale["validation_criteria"] = criteres
        return principale

    # ═══════════════════════════════════════════════════════════════
    # RELANCE CIBLEE (D3)
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def _issues_files(issues) -> set:
        """Extrait les chemins de fichiers cites dans les issues Elena."""
        cibles = set()
        for issue in issues or []:
            if isinstance(issue, dict):
                f = issue.get("file")
                if isinstance(f, str) and f.strip():
                    cibles.update(c.strip() for c in f.split(",") if c.strip())  # « A.cls, B.cls » (205)
        return cibles

    @staticmethod
    def _normaliser_chemin_cible(path: str) -> str:
        """Normalise un chemin pour le comparaison sans casse."""
        p = path.strip().replace("\\", "/").lstrip("/")
        # Un composant LWC est cité `markup://c:nom` par Salesforce (répétition 205).
        p = p[len("markup://c:"):] if p.startswith("markup://c:") else p
        prefix = "force-app/main/default/"
        if p.startswith(prefix):
            p = p[len(prefix):]
        return p.lower()

    @staticmethod
    def _chemin_cible_matche(path_produit: str, path_cible: str) -> bool:
        """Compare deux chemins : égalité, suffixe, ou basename identique."""
        import os
        a = path_produit
        b = path_cible
        if not a or not b:
            return False
        if a == b:
            return True
        if a.endswith("/" + b) or b.endswith("/" + a):
            return True
        base_a, base_b = os.path.basename(a), os.path.basename(b)
        # B9 : Salesforce nomme un composant sans extension (« QuotaService »).
        return base_a == base_b or base_a.split(".")[0] == base_b

    @staticmethod
    def _noms_des_operations(batch: Any) -> List[str]:
        """B9 : un lot de Raj est fait d'operations ; Elena et Salesforce les citent par leur nom."""
        ops = (batch.get("operations") or []) if isinstance(batch, dict) else []
        noms = []
        for op in ops:
            nom = str(op.get("api_name") or op.get("developer_name") or op.get("name") or op.get("label") or "")
            objet = str(op.get("object") or "")
            noms += [n for n in (nom, f"{objet}.{nom}" if objet and nom else "") if n]
        return noms

    @classmethod
    def _nommer_dans_le_plan(cls, issues: List[Dict], lots: List[Dict]) -> List[Dict]:
        """Elena lit les opérations de Raj dans `plan.json` et les vise sous ce nom, le composant étant dans sa phrase.
        Non reconnu, il faisait refaire toute la phase : 13 lots au lieu d'un (BUILD 205). Le premier composant cité est
        celui dont elle parle."""
        import re
        noms = {n for lot in lots or [] for n in cls._noms_des_operations(lot) if "." not in n}
        sortie = []
        for i in issues or []:
            if isinstance(i, dict) and str(i.get("file") or "").strip().endswith("plan.json"):
                texte = f"{i.get('description') or i.get('issue') or ''} {i.get('line') or ''}"
                trouves = [(m.start(), n) for n in noms for m in [re.search(rf"(?<!\w){re.escape(n)}(?!\w)", texte)] if m]
                if trouves:
                    i = {**i, "file": min(trouves)[1]}
            sortie.append(i)
        return sortie

    @classmethod
    def _remarques_du_lot(cls, retour: str, issues: List[Dict], lot: Dict) -> str:
        """Le retour sans les puces qui visent les composants d'autres lots. Une ligne qui ne nomme aucun composant,
        ou qui en nomme un de ce lot, est gardée. Répétition 205 : un lot de vues recréait l'alerte d'un autre."""
        noms = [cls._normaliser_chemin_cible(str(n)) for n in
                list((lot.get("files") or {}) if isinstance(lot, dict) else {}) + cls._noms_des_operations(lot)]
        siens, autres = set(), set()
        for cible in cls._issues_files(issues):
            n = cls._normaliser_chemin_cible(cible)
            court = cible.rsplit("/", 1)[-1].split(".")[0] if "/" in cible else cible
            (siens if any(cls._chemin_cible_matche(x, n) for x in noms) else autres).update({cible, court})
        autres -= siens
        return "\n".join(l for l in str(retour or "").split("\n") if not (
            re.match(r"\s*(?:[-*•]|\d+[.)])", l) and any(c in l for c in autres) and not any(c in l for c in siens)))

    @classmethod
    def _lot_complete(cls, avant: Dict, neuf: Dict, issues: List[Dict]) -> Dict:
        """Ce que le lot avait rendu, qui n'était pas visé et que la reprise n'a pas rendu, est gardé. BUILD 205 : une page
        refaite seule avait perdu la permission créée avec elle."""
        cibles = {cls._normaliser_chemin_cible(c) for c in cls._issues_files(issues)}

        def vise(nom) -> bool:
            return any(cls._chemin_cible_matche(cls._normaliser_chemin_cible(str(nom)), c) for c in cibles)

        def cle(o):
            return (o.get("type"), o.get("object"), o.get("api_name"))
        rendues = {cle(o) for o in neuf.get("operations") or []}
        fichiers = {c: t for c, t in (avant.get("files") or {}).items() if c not in (neuf.get("files") or {}) and not vise(c)}
        ops = [o for o in avant.get("operations") or [] if cle(o) not in rendues
               and not any(vise(n) for n in cls._noms_des_operations({"operations": [o]}))]
        return {**neuf, "files": {**(neuf.get("files") or {}), **fichiers}, "operations": list(neuf.get("operations") or []) + ops}

    @staticmethod
    def _sans_les_voisins(lot: Dict, voisins: List[Dict]) -> Dict:
        """Un lot refait ne redéfinit pas le composant d'un autre (BUILD 205 : deux vues du même nom). Les ensembles
        d'autorisations et les objets, eux, sont réunis à l'agrégation."""
        reunis = ("create_permission_set", "create_object")

        def cle(o):
            return (o.get("type"), o.get("object"), o.get("api_name"))
        prises = {cle(o) for v in voisins or [] for o in v.get("operations") or [] if o.get("type") not in reunis}
        chemins = {c for v in voisins or [] for c in v.get("files") or {} if not c.endswith((".object-meta.xml", ".app-meta.xml"))}
        retires = [str(cle(o)) for o in lot.get("operations") or [] if cle(o) in prises] + [c for c in lot.get("files") or {} if c in chemins]
        if retires:
            logger.warning(f"[PhasedBuild] Lot refait : composants d'autres lots ignores : {retires}")
        return {**lot, "operations": [o for o in lot.get("operations") or [] if cle(o) not in prises],
                "files": {c: t for c, t in (lot.get("files") or {}).items() if c not in chemins}}

    def _lots_repris(self, garde: Optional[Dict], tasks: List[Dict], phase: int):
        """Les lots d'une phase refusée, s'ils couvrent exactement les tâches d'aujourd'hui ; sinon None (tout est refait)."""
        if not garde:
            return None
        par_ref = {self._ref(t): t for t in tasks}
        refs = garde.get("taches") or []
        lots = garde.get("lots") or []
        if len(refs) != len(lots) or sorted(x for g in refs for x in g) != sorted(par_ref):
            logger.info(f"[PhasedBuild] Phase {phase} : lots gardes inutilisables, taches differentes")
            return None
        logger.info(f"[PhasedBuild] Phase {phase} : {len(lots)} lots repris de l'essai precedent, sans les refaire")
        return lots, [[par_ref[x] for x in g] for g in refs]

    @classmethod
    def _version_precedente(cls, lot: Dict, issues: List[Dict], limite: int = 60000) -> str:
        """Ce que le lot avait rendu et qui vient d'être refusé. Sans lui, l'agent « corrige » un code qu'il ne voit
        pas et repart de zéro : même faute trois fois, ou nouvelle faute ailleurs (répétition 205)."""
        cibles = {cls._normaliser_chemin_cible(c) for c in cls._issues_files(issues)}

        def cite(nom) -> bool:
            n = cls._normaliser_chemin_cible(str(nom))
            return any(cls._chemin_cible_matche(n, c) for c in cibles)

        morceaux, reste = [], limite
        for chemin, texte in (lot.get("files") or {}).items():
            if not cite(chemin):
                continue
            if len(str(texte)) > reste:
                morceaux.append(f"// FILE: {chemin}\n(too long to show here: {len(str(texte))} characters)")
                continue
            reste -= len(str(texte))
            morceaux.append(f"```\n// FILE: {chemin}\n{texte}\n```")
        ops = [o for o in lot.get("operations") or [] if any(cite(n) for n in cls._noms_des_operations({"operations": [o]}))]
        if ops:
            morceaux.append("```json\n" + json.dumps(ops, ensure_ascii=False)[:reste] + "\n```")
        if not morceaux:
            return ""
        return ("\n\nYOUR PREVIOUS VERSION, REFUSED — start from it, change only what the remarks require, and return your "
                "complete answer again:\n" + "\n".join(morceaux))

    @staticmethod
    def _deja_produit(lots: List[Dict], limite: int = 20000) -> str:
        """Ce que les autres tâches de la phase ont produit : noms exacts, partages, colonnes. Sans cela, les treize lots
        de la phase 5 s'ignoraient (BUILD 205)."""
        import re
        lignes = []
        for lot in lots:
            for op in lot.get("operations") or []:
                nom = f"{op.get('object') + '.' if op.get('object') else ''}{op.get('api_name') or ''}"
                plus = {k: op[k] for k in ("application_visibilities", "tab_settings", "custom_permissions") if op.get(k)}
                lignes.append(f"- {op.get('type')} {nom}{' ' + json.dumps(plus, ensure_ascii=False) if plus else ''}")
            for chemin, texte in (lot.get("files") or {}).items():
                court = str(chemin).replace("force-app/main/default/", "")
                if court.endswith(".report-meta.xml"):
                    champs = re.findall(r"<(?:columns|groupingsDown|groupingsAcross)>.*?<field>([^<]+)</field>", str(texte), re.DOTALL)
                    lignes.append(f"- {court} — columns and groupings: {', '.join(champs)}")
                elif len(str(texte)) <= 1800 and "/lwc/" not in chemin:
                    lignes.append(f"- {court}:\n```\n{texte}\n```")
                else:
                    lignes.append(f"- {court}")
        if not lignes:
            return ""
        texte = "\n".join(lignes)
        if len(texte) > limite:
            logger.warning(f"[PhasedBuild] Productions des autres lots : {len(texte)} caracteres, noms seuls transmis")
            texte = "\n".join(l.split(":\n```")[0] for l in lignes)
        return ("### ALREADY PRODUCED IN THIS PHASE BY OTHER TASKS — reuse these exact names, shares and columns; do not return "
                "them again\n" + texte)

    async def _generate_retry_batches(
        self,
        agent: str,
        tasks: List[Dict],
        phase: int,
        retry_feedback: str,
        previous_batches: List[Dict],
        previous_task_batches: List[List[Dict]],
        previous_issues: List[Dict],
    ):
        """
        Refait uniquement les lots dont un fichier est cite dans les issues Elena.

        Les autres lots conservent leur output tel quel (byte-identiques).
        Fallback : issues sans fichier, ou fichier produit par aucun lot —
        on régénère tout (comportement actuel).
        """
        previous_issues = self._nommer_dans_le_plan(previous_issues, previous_batches)
        # Ce qui a fait refuser la phase, seulement : un avertissement ne vaut pas de refaire un lot (BUILD 205).
        bloquants = [i for i in previous_issues or [] if str(i.get("severity") or "").lower() == "critical"]
        cibles = self._issues_files(bloquants or previous_issues)
        if not cibles:
            for b in previous_batches:
                self.context_registry.oublier_lot(b)
            logger.info(f"[PhasedBuild] Phase {phase}: issues sans fichier — regéneration de tous les lots")
            return await self._generate_phase_batches_records(agent, tasks, phase, retry_feedback)

        cibles_norm = {self._normaliser_chemin_cible(c) for c in cibles}

        # Identifie les indices de lots precedents a régénerer
        indices_cibles = set()
        for i, batch in enumerate(previous_batches):
            files = batch.get("files", {}) if isinstance(batch, dict) else {}
            noms = list(files or {}) + self._noms_des_operations(batch)
            for path in noms:
                normalized = self._normaliser_chemin_cible(str(path))
                for cible in cibles_norm:
                    if self._chemin_cible_matche(normalized, cible):
                        indices_cibles.add(i)
                        break

        for i, b in enumerate(previous_batches):  # 205 : le lot refait doit pouvoir recreer son objet
            if not indices_cibles or i in indices_cibles:
                self.context_registry.oublier_lot(b)
        if not indices_cibles:
            logger.info(f"[PhasedBuild] Phase {phase}: aucun fichier cite n'a ete produit — regéneration de tous les lots")
            return await self._generate_phase_batches_records(agent, tasks, phase, retry_feedback)

        logger.info(f"[PhasedBuild] Phase {phase}: relance ciblée — {len(indices_cibles)}/{len(previous_batches)} lots à régénerer")
        context = self.context_registry.get_context_for_batch(phase)
        new_batches: List[Dict] = []
        new_tasks_records: List[List[Dict]] = []
        for i, previous_batch in enumerate(previous_batches):
            batch_tasks = previous_task_batches[i] if i < len(previous_task_batches) else []
            if i in indices_cibles:
                # B8 : un echec leve LotEnEchec. Reprendre la version qu'Elena vient de refuser
                # paierait une revue de plus pour le meme refus.
                self._lots_voisins = new_batches + list(previous_batches[i + 1:])
                new_batch = await self._lot_ou_echec(agent, batch_tasks, phase, context,
                                                      self._remarques_du_lot(retry_feedback, previous_issues, previous_batch)
                                                      + self._version_precedente(previous_batch, previous_issues))
                if new_batch is None:
                    continue
                new_batch = self._lot_complete(previous_batch, new_batch, previous_issues)
                new_batch = self._sans_les_voisins(new_batch, self._lots_voisins)
                new_batches.append(new_batch)
                new_tasks_records.append(batch_tasks)
            else:
                # Lot deja tourne : conserve tel quel (byte-identiques)
                new_batches.append(previous_batch)
                new_tasks_records.append(batch_tasks)
        return new_batches, new_tasks_records
    
    def _create_task_batches(self, tasks: List[Dict], phase: int) -> List[List[Dict]]:
        """
        Regroupe les tâches en lots selon la phase.
        
        Phase 1: 1 objet + ses champs par lot
        Phase 2: 1 classe + son test par lot
        Phase 3: 1 composant LWC par lot
        Phase 4: 1 flow ou groupe de VRs par lot
        Phase 5: 1 permission set par lot
        Phase 6: 1 objet cible par lot
        """
        if phase == 1:
            # Group by target object
            return self._group_by_object(tasks)
        elif phase == 2:
            # Group service class + test class
            return self._group_apex_classes(tasks)
        elif phase == 3:
            # One LWC component per batch
            return [[t] for t in tasks]
        elif phase == 4:
            # Group VRs by object, Flows individually
            return self._group_automations(tasks)
        elif phase in (5, 6):
            # One per batch
            return [[t] for t in tasks]
        else:
            return [[t] for t in tasks]
    
    def _group_by_object(self, tasks: List[Dict]) -> List[List[Dict]]:
        """Groupe les tâches Phase 1 par objet cible."""
        objects = {}
        for task in tasks:
            # Try to extract target object from task
            obj = task.get("target_object") or task.get("object_name") or "default"
            if obj not in objects:
                objects[obj] = []
            objects[obj].append(task)
        return list(objects.values())
    
    def _group_apex_classes(self, tasks: List[Dict]) -> List[List[Dict]]:
        """Groupe les classes Apex avec leurs tests."""
        batches = []
        tests = {}
        classes = []
        
        for task in tasks:
            # FIX-TASKTYPE-001 (05/08) : ligne exacte du crash de l'execution 165.
            # get(k, "") ne rend "" que si la cle est ABSENTE ; ici elle existait a
            # None (task_type non persiste en amont, corrige dans
            # pm_orchestrator_service_v2.prepare_build_phase). Meme idiome `or ""`
            # que group_tasks_by_phase. Conserve pour les 413 lignes deja NULL en
            # base, qui doivent pouvoir etre rejouees sans crash.
            task_type = (task.get("task_type") or "")
            name = (task.get("class_name") or task.get("name") or "")
            
            if "test" in task_type.lower() or "test" in name.lower():
                # This is a test, find its target
                target = name.replace("Test", "").replace("_Test", "")
                tests.setdefault(target, []).append(task)
            else:
                classes.append(task)
        
        # Pair classes with their tests
        for cls_task in classes:
            name = cls_task.get("class_name") or cls_task.get("name", "")
            batch = [cls_task]
            batch.extend(tests.pop(name, []))
            batches.append(batch)

        # B8 : un test dont le nom ne designe aucune classe du lot garde son propre lot (il etait
        # ecarte sans erreur, puis marque termine avec la phase).
        batches.extend([t] for groupe in tests.values() for t in groupe)

        return batches
    
    def _group_automations(self, tasks: List[Dict]) -> List[List[Dict]]:
        """Groupe les automatisations Phase 4."""
        flows = []
        vrs_by_object = {}
        
        for task in tasks:
            # FIX-TASKTYPE-001 (05/08) : meme defaut latent qu'en phase 2, jamais
            # declenche car aucune execution n'a atteint la phase 4 a ce jour.
            task_type = (task.get("task_type") or "")
            if "flow" in task_type.lower():
                flows.append([task])
            else:
                obj = task.get("object") or task.get("target_object") or "default"
                if obj not in vrs_by_object:
                    vrs_by_object[obj] = []
                vrs_by_object[obj].append(task)
        
        return flows + list(vrs_by_object.values())
    
    async def _generate_single_batch(
        self,
        agent: str,
        tasks: List[Dict],
        phase: int,
        context: str,
        retry_feedback: str = ""
    ) -> Optional[Dict]:
        """Génère un seul lot via l'agent approprié."""
        # Import agent modules dynamically
        try:
            if agent == "raj":
                from agents.roles.salesforce_admin import generate_build_v2
                
                target = tasks[0].get("target_object") or tasks[0].get("name", "unknown")
                tache = self._tache_du_lot(tasks)
                description = str(tache.get("description") or tache.get("name") or "")
                criteres = tache.get("validation_criteria") or []
                if criteres:
                    description += "\n\n### Validation criteria\n" + "\n".join(f"- {c}" for c in criteres)
                # Lus par les prompts des phases 4 et 5, jamais fournis : Raj voyait « Not provided ».
                registre = {
                    "existing_context": context,
                    "data_model_context": self.context_registry.get_full_data_model(),
                    "apex_context": self.context_registry.get_class_signatures(),
                    "components_context": self.context_registry.get_component_signatures(),
                }
                voisins = self._deja_produit(getattr(self, "_lots_voisins", None) or []) if phase in (4, 5) else ""
                if voisins:
                    cle = "apex_context" if phase == 4 else "components_context"
                    registre[cle] = f"{registre[cle] or ''}\n\n{voisins}".strip()
                
                result = generate_build_v2(
                    phase=phase,
                    target=target,
                    task_description=description,
                    context={k: v for k, v in registre.items() if v},
                    execution_id=str(self.execution_id),
                    previous_feedback=retry_feedback
                )
                if not result.get("success") and not result.get("out_of_scope"):
                    self._cause_lot = str(result.get("error") or "")
                    return None
                return result
                
            elif agent == "diego":
                from agents.roles.salesforce_developer_apex import generate_build

                task = self._tache_du_lot(tasks)
                if any(tests_apex.tache_de_test(t) for t in tasks):
                    task = self._avec_ce_que_le_test_doit_savoir(task, getattr(self, "_lots_voisins", None) or [])
                result = generate_build(
                    task=task,
                    architecture_context=context,
                    execution_id=str(self.execution_id),
                    previous_feedback=retry_feedback
                )
                self._cause_lot = str(result.get("error") or "")
                return {"files": result.get("content", {}).get("files", {})} if result.get("success") else None
                
            elif agent == "zara":
                from agents.roles.salesforce_developer_lwc import generate_build

                task = self._tache_du_lot(tasks)
                result = generate_build(
                    task=task,
                    architecture_context=context,
                    execution_id=str(self.execution_id),
                    previous_feedback=retry_feedback
                )
                self._cause_lot = str(result.get("error") or "")
                return {"files": result.get("content", {}).get("files", {})} if result.get("success") else None
                
            elif agent == "aisha":
                from agents.roles.salesforce_data_migration import generate_build
                
                task = self._tache_du_lot(tasks)
                result = generate_build(
                    task=task,
                    architecture_context=context,
                    execution_id=str(self.execution_id),
                    previous_feedback=retry_feedback
                )
                self._cause_lot = str(result.get("error") or "")
                return result.get("content", {}) if result.get("success") else None
                
        except Exception as e:
            logger.exception(f"[PhasedBuild] Agent {agent} failed")
            self._cause_lot = f"{type(e).__name__}: {e}"
            return None
        
        return None
    
    # ═══════════════════════════════════════════════════════════════
    # TESTS APEX DANS L'ORG (B14, B15)
    # ═══════════════════════════════════════════════════════════════

    def _avec_ce_que_le_test_doit_savoir(self, tache: Dict, lots: List[Dict]) -> Dict:
        """La tache (copie), avec les regles, droits et flows du WBS et le code a tester."""
        parties = [str(tache.get("description") or tache.get("name") or ""),
                   tests_apex.regles_actives(self._taches_du_build), tests_apex.code_teste(lots)]
        return {**tache, "description": "\n\n".join(p for p in parties if p)}

    async def _controler_l_org(self) -> Dict[str, Any]:
        """Fin de BUILD : tests Apex livres, couverture, automatisations actives. Un test rouge revient a Diego
        (essais bornes). Ce qu'il ne peut pas corriger est rendu tel quel, jamais passe sous silence."""
        fichiers = {c: t for reg in self._registres.values() for c, t in (reg.get("files") or {}).items()}
        apex = {c.rsplit("/", 1)[-1].rsplit(".", 1)[0]: c for c in fichiers if c.endswith((".cls", ".trigger"))}
        classes_de_test = sorted(n for n, c in apex.items() if tests_apex.est_un_test(fichiers[c]))
        flows = sorted({c.rsplit("/", 1)[-1].split(".flow-meta")[0] for c in fichiers if c.endswith(".flow-meta.xml")})
        ennuis, bilan = [], {"ok": True, "lances": 0, "echecs": [], "couverture": None, "erreur": None}
        if apex and not classes_de_test:
            ennuis.append("du code Apex est livre sans aucune classe de test")
        elif classes_de_test:
            bilan = await self._tests_jusqu_au_vert(classes_de_test, list(apex))
            if bilan["erreur"]:
                ennuis.append(f"les tests n'ont pas pu etre lances ({bilan['erreur']})")
            elif bilan["echecs"]:
                ennuis.append(f"{len(bilan['echecs'])} test(s) en echec sur {bilan['lances']} : " + " ; ".join(
                    f"{e['classe']}.{e['methode']} ({e['message'][:150]})" for e in bilan["echecs"][:5]))
            elif not bilan["ok"]:
                ennuis.append(f"couverture {bilan['couverture']} %, minimum {tests_apex.COUVERTURE_MIN} %")
            # Salesforce ne liste pas une classe qu'aucun test n'exécute : la couverture affichée l'ignore.
            muettes = [n for n, c in apex.items() if n.lower() in bilan.get("jamais_executees", [])
                       and n not in classes_de_test and not re.search(r"\b(?:interface|enum)\s+" + re.escape(n), fichiers[c], re.I)]
            if muettes:
                ennuis.append(f"aucun test n'execute : {', '.join(sorted(muettes))}")
        groupes = sorted({c.rsplit("/", 1)[-1].split(".group-meta")[0] for c in fichiers if c.endswith(".group-meta.xml")})
        if groupes:
            self._reglages.extend(await self.jordan_service.peupler_groupes(groupes))
        ennuis += [f"reglage {r['reglage']} : {r['detail']}" for r in self._reglages if r["statut"] == "echec"]
        if flows:
            inactifs = await self.jordan_service.flows_inactifs(flows)
            if inactifs:
                ennuis.append(f"automatisations inactives : {', '.join(inactifs)}")
        logger.info(f"[PhasedBuild] Controle de l'org : {bilan['lances']} tests, {len(bilan['echecs'])} echec(s), "
                    f"couverture {bilan['couverture']}, {'OK' if not ennuis else ' ; '.join(ennuis)}")
        return {**bilan, "ok": not ennuis, "erreur": " ; ".join(ennuis) or None}

    async def _tests_jusqu_au_vert(self, classes_de_test: List[str], livrees: List[str]) -> Dict[str, Any]:
        bilan = tests_apex.resultat(await self.jordan_service.lancer_tests(classes_de_test), livrees)
        refus: Dict[str, str] = {}
        for essai in range(1, self.MAX_ESSAIS_TESTS):
            if not bilan["echecs"]:
                break
            logger.warning(f"[PhasedBuild] {len(bilan['echecs'])} test(s) Apex en echec, correction {essai}/{self.MAX_ESSAIS_TESTS - 1}")
            deploye = False
            for classe in sorted({e["classe"] for e in bilan["echecs"]}):
                refus[classe] = await self._corriger_un_test(classe, [e for e in bilan["echecs"] if e["classe"] == classe],
                                                             refus.get(classe, ""))
                deploye = deploye or not refus[classe]
            if deploye:
                bilan = tests_apex.resultat(await self.jordan_service.lancer_tests(classes_de_test), livrees)
        return bilan

    async def _corriger_un_test(self, classe: str, echecs: List[Dict[str, str]], refus: str) -> str:
        """Une correction par Diego, controlee puis deployee. Rend la raison du refus, ou une chaine vide."""
        from agents.roles.salesforce_developer_apex import generate_build
        phase = next((n for n, reg in self._registres.items()
                      if any(c.endswith(f"/{classe}.cls") for c in reg.get("files") or {})), None)
        if phase is None:
            return f"{classe} n'a pas ete livree par ce BUILD"
        registre = self._registres[phase]
        fichiers = registre["files"]
        chemin = next(c for c in fichiers if c.endswith(f"/{classe}.cls"))
        tache = self._avec_ce_que_le_test_doit_savoir(
            {"task_id": f"tests-{classe}", "name": f"Corriger {classe}", "task_type": "test_unit",
             "description": f"Fix the Apex test class {classe}."}, [registre])
        retour = tests_apex.consigne(classe, echecs, fichiers[chemin])
        if refus:
            retour += f"\n\nYOUR LAST CORRECTION WAS REFUSED, NOT DEPLOYED:\n{refus}"
        try:
            rendu = generate_build(task=tache, architecture_context=self.context_registry.get_context_for_batch(phase),
                                   execution_id=str(self.execution_id), previous_feedback=retour)
        except Exception as e:
            logger.exception(f"[PhasedBuild] Correction de {classe} impossible")
            return f"{type(e).__name__}: {e}"
        # Seuls des fichiers deja livres par ce BUILD : jamais une classe de l'org du client.
        connus = {c.rsplit("/", 1)[-1]: c for c in fichiers}
        neufs = {connus[c.rsplit("/", 1)[-1]]: t for c, t in ((rendu.get("content") or {}).get("files") or {}).items()
                 if c.rsplit("/", 1)[-1] in connus}
        neufs = {c: t for c, t in neufs.items() if t.strip() != str(fichiers[c]).strip()}
        if not any(c.endswith((".cls", ".trigger")) for c in neufs):
            return str(rendu.get("error") or "no change was returned")
        for c, t in neufs.items():
            faiblesse = tests_apex.affaibli(fichiers[c], t) if c.endswith(".cls") and tests_apex.est_un_test(fichiers[c]) else ""
            if faiblesse:
                return f"{c.rsplit('/', 1)[-1]} is weaker than before: {faiblesse}"
        lot = {"files": neufs}
        production = [c for c in neufs if c.endswith((".cls", ".trigger")) and not tests_apex.est_un_test(fichiers[c])]
        # Le code de production repasse devant Elena ; un test seul est juge par Salesforce (regle de Sam, 25/12).
        avis = await self._elena_review(phase, lot) if production else self._controles_gratuits(phase, lot)
        if avis and avis.get("verdict") != "PASS":
            return str(avis.get("feedback_for_developer") or avis.get("issues") or "review refused")
        deploiement = await self.jordan_service.deploy_phase(phase, lot, f"build/phase-{phase}")
        if not deploiement.get("success"):
            return f"Salesforce refused the deployment: {deploiement.get('composants_en_echec') or deploiement.get('error')}"
        self._registres[phase] = {**registre, "files": {**fichiers, **neufs}}
        self._sauver_phase_deployee(phase, self._registres[phase])
        return ""

    # ═══════════════════════════════════════════════════════════════
    # ELENA REVIEW
    # ═══════════════════════════════════════════════════════════════
    
    @staticmethod
    def _avis_d_elena(result: Dict) -> Dict:
        """Avis d'Elena au format de la boucle. 205 : `generate_test` range son avis sous `content.code_review` ;
        il etait lu a la racine, donc toujours vide. Aucune remarque d'Elena n'arrivait au developpeur, et la phase
        entiere etait refaite a l'aveugle. Un refus sans raison lisible le dit."""
        revue = (result.get("content") or {}).get("code_review") if isinstance(result.get("content"), dict) else None
        revue = revue if isinstance(revue, dict) else {}
        issues = result.get("issues") or revue.get("issues") or []
        retour = result.get("feedback_for_developer") or revue.get("feedback_for_developer") or result.get("feedback") or ""
        verdict = result.get("verdict") or revue.get("verdict") or "FAIL"
        if verdict == "FAIL":
            # Les remarques secondaires (warning, info) n'appellent pas a refaire un lot.
            graves = [i for i in issues if isinstance(i, dict)
                      and str(i.get("severity", "")).lower() not in ("warning", "info", "minor", "low")]
            issues = graves or issues
            if not issues and not retour:
                retour = "Refus d'Elena sans raison lisible."
                logger.error("[PhasedBuild] Refus d'Elena sans remarque ni consigne")
        return {"verdict": verdict, "issues": issues, "feedback_for_developer": retour, "validation_type": "llm"}

    def _perimetre_de_revue(self, phase: int) -> str:
        """Ce qu'Elena doit savoir pour ne pas refuser a tort (205 : ordre des etapes, regles et droits d'autres phases)."""
        autres = [f"phase {c['phase']} ({c['name']})" for c in self.BUILD_PHASES if c["phase"] != phase]
        return ("Everything below is deployed in ONE all-or-nothing Salesforce transaction: the order of the operations "
                "and references between them are NOT defects. Components planned in the other phases ("
                + ", ".join(autres) + ") are out of scope here: do not fail this phase because they are absent. "
                "FAIL only for a defect that breaks the deployment or contradicts the specification.")

    def _controles_gratuits(self, phase: int, aggregated: Dict) -> Optional[Dict]:
        """Format, chemins, cohérence entre lots : refus motivé, ou None. Aucun appel payé."""
        from agents.roles.salesforce_qa_tester import structural_validation
        
        # B9 : une operation que le deploiement ne sait pas ecrire etait ignoree, phase « reussie ».
        from app.services.sf_admin_service import OPERATIONS_PRISES_EN_CHARGE
        inconnues = [op for op in aggregated.get("operations") or []
                     if op.get("type") not in OPERATIONS_PRISES_EN_CHARGE]
        if inconnues:
            return {
                "verdict": "FAIL",
                "validation_type": "structural",
                "issues": [{"severity": "critical", "file": str(op.get("api_name") or op.get("developer_name") or op.get("name")
                                                                   or op.get("label") or ""),
                            "issue": f"operation {op.get('type')!r} non prise en charge"} for op in inconnues],
                "feedback_for_developer":
                    "Operation types that cannot be deployed as JSON: "
                    + ", ".join(sorted({str(op.get("type")) for op in inconnues}))
                    + ". Return each of these components as a metadata XML file instead, in a ```xml block whose "
                      "first line is // FILE: force-app/main/default/<folder>/<Name>.<type>-meta.xml. JSON "
                      "operations accepted: " + ", ".join(sorted(OPERATIONS_PRISES_EN_CHARGE)) + ".",
            }

        # 205 : ce que la traduction JSON -> XML ne saurait pas ecrire fidelement est refuse ici, sans payer
        # Elena, avec la forme attendue.
        from app.services import champs_metadonnees
        intraduisibles = champs_metadonnees.defauts(aggregated.get("operations") or [])
        if intraduisibles:
            return {
                "verdict": "FAIL", "validation_type": "structural", "issues": intraduisibles,
                "feedback_for_developer": "These operations cannot be written as Salesforce metadata:\n" + "\n".join(
                    f"- {c['file']}: {c['issue']}" for c in intraduisibles),
            }

        # First: structural validation
        files = aggregated.get("files", {})
        if phase == 6:
            from app.services import chargement_donnees
            chargement = chargement_donnees.defauts(
                aggregated.get("steps") or [], files,
                {o: self.context_registry.generated_fields.get(o, []) for o in self.context_registry.generated_objects})
            if chargement:
                return {
                    "verdict": "FAIL",
                    "validation_type": "structural",
                    "issues": chargement,
                    "feedback_for_developer": "The execution plan cannot run:\n" + "\n".join(
                        f"- {c['file']}: {c['issue']}" for c in chargement),
                }
        if phase != 6:  # la phase 6 porte des scripts et des CSV, pas des metadonnees
            from app.services import chemins_metadonnees
            chemins = chemins_metadonnees.defauts(files)
            if chemins:
                return {
                    "verdict": "FAIL",
                    "validation_type": "structural",
                    "issues": chemins,
                    "feedback_for_developer": "Salesforce does not recognise these files:\n" + "\n".join(
                        f"- {c['file']}: {c['issue']}" for c in chemins)
                    + f"\nValid folders and names: {chemins_metadonnees.AIDE}.",
                }
        if files:
            struct_result = structural_validation(files, phase)
            if not struct_result.get("valid"):
                return {
                    "verdict": "FAIL",
                    "validation_type": "structural",
                    "issues": struct_result.get("issues", []),
                    "feedback_for_developer": "Erreurs structurelles détectées. " + 
                        str(struct_result.get("issues", []))[:500]
                }
        if phase == 5:
            from app.services import coherence_droits
            manques = coherence_droits.defauts(aggregated.get("operations") or [], files)
            if manques:
                return {"verdict": "FAIL", "validation_type": "structural", "issues": manques,
                        "feedback_for_developer": "These components do not fit together:\n" + "\n".join(
                            f"- {c['file']}: {c['issue']}" for c in manques)}
        return None

    async def _elena_review(self, phase: int, aggregated: Dict) -> Dict:
        """Exécute la review Elena sur l'output agrégé."""
        try:
            from agents.roles.salesforce_qa_tester import review_phase_output
            refus = self._controles_gratuits(phase, aggregated)
            if refus:
                return refus

            # Then: LLM review
            context = {
                "data_model_context": self.context_registry.get_full_data_model(),
                "apex_context": self.context_registry.get_class_signatures(),
            }
            
            review_prep = await review_phase_output(
                phase, aggregated, context, str(self.execution_id)
            )
            
            if not review_prep.get("requires_llm_review"):
                return review_prep
            
            # Call Elena with the prepared prompt
            from agents.roles.salesforce_qa_tester import generate_test
            
            # Prepare input for generate_test
            code_files = dict(aggregated.get("files") or {})
            if aggregated.get("steps"):
                code_files["execution_plan.json"] = json.dumps(aggregated["steps"], indent=2, ensure_ascii=False)
            if aggregated.get("operations"):  # B9 : avec des fichiers aussi, Elena ne les voyait pas
                code_files.update({"plan.json": json.dumps(aggregated.get("operations"), indent=2, ensure_ascii=False)})
            
            result = generate_test(
                input_data={
                    "task": {"task_id": f"phase-{phase}-review", "name": f"Phase {phase} Review",
                             "review_scope": self._perimetre_de_revue(phase)},
                    "code_files": code_files,
                    "phase": phase,
                },
                execution_id=str(self.execution_id)
            )
            
            return self._avis_d_elena(result)

        except Exception as e:
            logger.exception("[PhasedBuild] Elena review failed — failing phase visibly")
            # No fail-open: if Elena crashes we cannot assert the build is correct.
            # Return FAIL so the orchestrator can retry or surface the problem to HITL.
            return {
                "verdict": "FAIL",
                "validation_type": "error",
                "issues": [{"severity": "critical", "description": f"Elena review crashed: {e}"}],
                "feedback_for_developer": (
                    "Elena QA review raised an exception and could not validate the phase. "
                    "Investigate the executor logs (agent crash / LLM outage) before retrying."
                ),
                "error": str(e),
            }
    
    # ═══════════════════════════════════════════════════════════════
    # HELPERS
    # ═══════════════════════════════════════════════════════════════
    
    def group_tasks_by_phase(self, tasks: List[Dict]) -> Dict[int, List[Dict]]:
        """Regroupe les tâches WBS par phase."""
        grouped = {1: [], 2: [], 3: [], 4: [], 5: [], 6: []}
        
        for task in tasks:
            # Defensive: dict.get(k, default) returns the default only when k is
            # absent. If the key exists with None, get() returns None and .lower()
            # crashes. The `or ""` pattern handles both cases.
            task_type = (task.get("task_type") or "").lower()
            assigned_agent = (task.get("assigned_agent") or "").lower()
            
            # Try to determine phase from task_type
            phase = aiguillage_build.phase_particuliere(task) or TASK_TYPE_TO_PHASE.get(task_type)
            
            if not phase:
                # Fallback: determine by agent
                if assigned_agent in ("raj", "admin"):
                    # Check if it's data model or automation
                    if any(kw in task_type for kw in ["object", "field", "record"]):
                        phase = 1
                    elif any(kw in task_type for kw in ["flow", "valid", "approval"]):
                        phase = 4
                    else:
                        phase = 5  # Default to security
                elif assigned_agent in ("diego", "apex"):
                    phase = 2
                elif assigned_agent in ("zara", "lwc"):
                    phase = 3
                elif assigned_agent in ("aisha", "data"):
                    phase = 6
                elif assigned_agent in ("jordan", "devops"):
                    # FIX-ROUTING-001 (02/08) : infrastructure, packaging, deploiement.
                    # Sans cette branche ces taches tombaient en phase 1 et Raj les
                    # modelisait en objets Salesforce (Depot_Git__c, Strategie_Branche__c...).
                    phase = 6
                elif assigned_agent in ("lucas", "trainer"):
                    # Documentation et supports de formation : jamais du modele de donnees.
                    phase = 6
                elif assigned_agent in ("elena", "qa", "qa_tester"):
                    # Tests et scenarios UAT : rattaches a la logique metier.
                    phase = 2
                else:
                    # FIX-ROUTING-001 : defaut = phase 6 (fin de chaine, documentaire)
                    # et NON phase 1. Un type de tache inconnu ne doit jamais devenir
                    # un objet de donnees par defaut.
                    logger.warning(
                        "[ROUTING] tache non classee (type=%r agent=%r) -> phase 6 par defaut",
                        task_type, assigned_agent,
                    )
                    phase = 6
            
            # Classify validation rules
            if "validation_rule" in task_type:
                phase = self.classify_validation_rule(task)
            
            grouped[phase].append(task)
            
            # Update task with phase
            task["build_phase"] = phase
        
        return grouped
    
    def classify_validation_rule(self, task: Dict) -> int:
        """
        Distingue simple_validation_rule (Phase 1) de complex (Phase 4).
        
        Simple = formule ne référence QUE des champs de l'objet
        Complex = VLOOKUP, référence cross-objet, ou dépendance Apex
        """
        formula = task.get("formula", "")
        dependencies = task.get("dependencies", [])
        
        # Check for cross-object indicators
        if "VLOOKUP" in formula.upper():
            return 4
        if "__r." in formula:  # Cross-object reference
            return 4
        if any("apex" in str(d).lower() for d in dependencies):
            return 4
        
        return 1  # Simple validation rule
    

    # FIX-TASKVIS-001 (02/08) : le BUILD v2 raisonne en 6 phases techniques alors
    # que task_executions est peuple depuis les groupes du WBS. Sans passerelle,
    # les taches restent PENDING pendant toute la phase et l'interface parait figee.
    PHASE_TASK_KEYWORDS = {
        1: ["modele de donnees", "donnees", "data model", "initialisation", "environnement", "depot"],
        2: ["apex", "trigger", "batch", "scheduler", "service"],
        3: ["interface", "lwc", "lightning", "reporting", "ui"],
        4: ["flow", "automatisation declarative", "process"],
        5: ["securite", "validation", "owd", "partage", "permission", "integration"],
        6: ["migration", "documentation", "deploiement", "test"],
    }

    def _sync_task_visibility(self, phase: int, status) -> None:
        """Reflete l'avancement des phases BUILD v2 sur task_executions (affichage)."""
        try:
            from sqlalchemy import text
            status_str = status.value if hasattr(status, "value") else str(status)
            if status_str in ("generating", "aggregating", "reviewing", "deploying"):
                target = "RUNNING"
            elif status_str == "completed":
                target = "COMPLETED"
            elif status_str == "failed":
                target = "FAILED"
            else:
                return
            if self._refs_par_phase:  # B9 : les taches reelles de la phase, pas des mots de leur groupe
                refs = self._refs_par_phase.get(phase) or []
                if refs:
                    from sqlalchemy import bindparam
                    self.db.execute(text("""
                        UPDATE task_executions SET status = CAST(:target AS taskstatus)
                        WHERE execution_id = :exec_id AND task_id IN :refs AND status <> 'SKIPPED'
                    """).bindparams(bindparam("refs", expanding=True)),
                        {"target": target, "exec_id": self.execution_id, "refs": refs})
                    self.db.commit()
                return
            kws = self.PHASE_TASK_KEYWORDS.get(phase, [])
            if not kws:
                return
            cond = " OR ".join([f"LOWER(COALESCE(phase_name,'')) LIKE :kw{i}" for i in range(len(kws))])
            params = {f"kw{i}": f"%{k}%" for i, k in enumerate(kws)}
            params["exec_id"] = self.execution_id
            params["target"] = target
            res = self.db.execute(text(f"""
                UPDATE task_executions SET status = CAST(:target AS taskstatus)
                WHERE execution_id = :exec_id AND ({cond})
                  AND status <> CAST(:target AS taskstatus)
                  AND status <> 'SKIPPED'  -- B8 : ecartee avec sa raison, jamais « terminee »
            """), params)
            self.db.commit()
            if res.rowcount:
                logger.info("[TASKVIS] phase %s -> %s : %d taches mises a jour", phase, target, res.rowcount)
        except Exception as e:
            logger.warning("[TASKVIS] synchro affichage echouee (non bloquant): %s", e)

    async def _update_phase_status(
        self,
        phase: int,
        phase_name: str,
        status: PhaseStatus,
        error: str = None
    ):
        """Met à jour le statut d'une phase en DB."""
        try:
            from sqlalchemy import text
            
            query = text("""
                INSERT INTO build_phase_executions 
                (execution_id, phase_number, phase_name, status, agent_id, started_at, last_error)
                VALUES (:exec_id, :phase, :name, :status, :agent, NOW(), :error)
                ON CONFLICT (execution_id, phase_number) 
                DO UPDATE SET status = :status, last_error = :error,
                    completed_at = CASE WHEN :status IN ('completed', 'failed') THEN NOW() ELSE NULL END
            """)
            
            agent = PHASE_CONFIGS.get(phase, {})
            agent_id = agent.agent if hasattr(agent, 'agent') else "unknown"

            self._sync_task_visibility(phase, status)
            
            self.db.execute(query, {
                "exec_id": self.execution_id,
                "phase": phase,
                "name": phase_name,
                "status": status.value,
                "agent": agent_id,
                "error": error
            })
            self.db.commit()
            
        except Exception as e:
            logger.warning(f"[PhasedBuild] Failed to update phase status: {e}")
    
    # ═══════════════════════════════════════════════════════════════
    # REPRISE D'UN BUILD (REPRISE-BUILD-001)
    # ═══════════════════════════════════════════════════════════════

    def _sauver_phase_deployee(self, phase: int, aggregated: Optional[Dict[str, Any]]) -> None:
        """Conserve ce qu'une phase a deploye, pour la reprendre sans la refaire."""
        if not aggregated:
            return
        try:
            import json as _json
            from sqlalchemy import text
            self.db.execute(text("""
                UPDATE build_phase_executions
                SET deploy_result = COALESCE(deploy_result, '{}'::jsonb) || jsonb_build_object('registre', CAST(:registre AS jsonb))
                WHERE execution_id = :exec_id AND phase_number = :phase
            """), {"registre": _json.dumps(aggregated, default=str), "exec_id": self.execution_id, "phase": phase})
            self.db.commit()
        except Exception as e:
            self.db.rollback()
            logger.warning(f"[PhasedBuild] Sauvegarde de la phase {phase} impossible (reprise indisponible) : {e}")

    def _sauver_lots_refuses(self, phase: int, lots: Optional[Dict]) -> None:
        """Lots d'une phase refusée, pour que la relance ne les repaie pas tous (BUILD 205 : 13 lots à chaque fois)."""
        if not lots:
            return
        try:
            from sqlalchemy import text
            self.db.execute(text("""
                UPDATE build_phase_executions
                SET deploy_result = COALESCE(deploy_result, '{}'::jsonb) || jsonb_build_object('lots_refuses', CAST(:lots AS jsonb))
                WHERE execution_id = :exec_id AND phase_number = :phase
            """), {"lots": json.dumps(lots, default=str), "exec_id": self.execution_id, "phase": phase})
            self.db.commit()
        except Exception as e:
            self.db.rollback()
            logger.warning(f"[PhasedBuild] Lots de la phase {phase} non gardes, la relance les refera : {e}")

    def _charger_lots_refuses(self, phase: int) -> Optional[Dict]:
        try:
            from sqlalchemy import text
            ligne = self.db.execute(text("""
                SELECT deploy_result->'lots_refuses' FROM build_phase_executions
                WHERE execution_id = :exec_id AND phase_number = :phase
            """), {"exec_id": self.execution_id, "phase": phase}).scalar()
            return ligne if isinstance(ligne, dict) else None
        except Exception as e:
            self.db.rollback()
            logger.warning(f"[PhasedBuild] Lots refuses de la phase {phase} illisibles, tout sera refait : {e}")
            return None

    def _charger_phases_deployees(self) -> Dict[int, Dict[str, Any]]:
        """Phases deja deployees de cette execution, avec leur registre."""
        try:
            from sqlalchemy import text
            lignes = self.db.execute(text("""
                SELECT phase_number, deploy_result->'registre'
                FROM build_phase_executions
                WHERE execution_id = :exec_id
                  AND deploy_result ? 'registre' -- ecrit apres un deploiement reussi, meme si un ajout a echoue depuis
            """), {"exec_id": self.execution_id}).fetchall()
            return {int(n): r for n, r in lignes if isinstance(r, dict)}
        except Exception as e:
            self.db.rollback()
            logger.warning(f"[PhasedBuild] Lecture des phases deployees impossible : {e}")
            return {}

    def _taches_toutes_terminees(self, tasks: List[Dict]) -> bool:
        refs = [t.get("task_id") or t.get("id") for t in tasks]
        refs = [r for r in refs if r]
        if not refs:
            return False
        try:
            from sqlalchemy import text, bindparam
            q = text("""
                SELECT count(*) FROM task_executions
                WHERE execution_id = :exec_id AND task_id IN :refs AND status IN ('COMPLETED', 'SKIPPED')
            """).bindparams(bindparam("refs", expanding=True))
            n = self.db.execute(q, {"exec_id": self.execution_id, "refs": refs}).scalar() or 0
            return n == len(set(refs))
        except Exception as e:
            self.db.rollback()
            logger.warning(f"[PhasedBuild] Verification des taches impossible : {e}")
            return False

    def _taches_restantes(self, tasks: List[Dict]) -> List[Dict]:
        """Tâches de la phase qui ne sont pas encore faites. En cas de doute, toutes."""
        refs = [self._ref(t) for t in tasks]
        try:
            from sqlalchemy import text, bindparam
            q = text("""
                SELECT task_id FROM task_executions
                WHERE execution_id = :exec_id AND task_id IN :refs AND status IN ('COMPLETED', 'SKIPPED')
            """).bindparams(bindparam("refs", expanding=True))
            faites = {l[0] for l in self.db.execute(q, {"exec_id": self.execution_id, "refs": refs}).fetchall()}
            return [t for t, r in zip(tasks, refs) if r not in faites]
        except Exception as e:
            self.db.rollback()
            logger.warning(f"[PhasedBuild] Taches restantes illisibles, phase refaite en entier : {e}")
            return tasks

    def _marquer_hors_perimetre(self, ecartees: List[Dict[str, str]]) -> None:
        """B8 : les taches ecartees par l'agent passent SKIPPED, avec la raison dans `last_error`."""
        if not ecartees:
            return
        try:
            from sqlalchemy import text
            for h in ecartees:
                self.db.execute(
                    text("UPDATE task_executions SET status = 'SKIPPED', last_error = :raison "
                         "WHERE execution_id = :exec_id AND task_id = :ref"),
                    {"exec_id": self.execution_id, "ref": h["task_id"],
                     "raison": f"Hors perimetre de l'agent : {h['raison']}"})
            self.db.commit()
        except Exception as e:
            self.db.rollback()
            logger.error(f"[PhasedBuild] Taches hors perimetre non marquees : {e}")

    async def _mark_tasks_completed(self, tasks: List[Dict]):
        """Marque les tâches comme complétées en DB."""
        try:
            from sqlalchemy import text
            
            # FIX-TASKID-001 (08/08/2026) : le WBS fournit un identifiant
            # textuel ("TASK-001") qui correspond a la colonne task_id, pas a
            # la cle primaire entiere `id`. La requete echouait avec "invalid
            # input syntax for type integer", puis toute la transaction etait
            # avortee — les taches restaient en RUNNING alors qu'elles etaient
            # terminees, et l'avancement affiche etait faux.
            for task in tasks:
                ref = task.get("id") or task.get("task_id")
                if not ref:
                    continue
                self.db.execute(
                    text(
                        # FIX-TASKENUM-001 (10/08) : l'enumeration taskstatus
                        # attend des valeurs en MAJUSCULES (PENDING, RUNNING,
                        # COMPLETED...). Ecrire 'completed' en minuscules
                        # provoquait "invalid input value for enum taskstatus"
                        # et avortait TOUTE la transaction — d'ou la phase
                        # figee en "deploying" sans qu'aucune erreur ne
                        # remonte. Meme symptome que FIX-TASKID-001, autre
                        # cause : celui-la portait sur l'identifiant.
                        "UPDATE task_executions SET status = 'COMPLETED' "
                        "WHERE execution_id = :exec_id AND task_id = :ref"
                    ),
                    {"exec_id": self.execution_id, "ref": str(ref)},
                )
            self.db.commit()
            
        except Exception as e:
            logger.warning(f"[PhasedBuild] Failed to mark tasks completed: {e}")


# ═══════════════════════════════════════════════════════════════
# FACTORY FUNCTION
# ═══════════════════════════════════════════════════════════════

async def create_phased_build_executor(
    project_id: int,
    execution_id: int,
    db
) -> PhasedBuildExecutor:
    """
    Crée et initialise un PhasedBuildExecutor.
    
    Args:
        project_id: ID du projet
        execution_id: ID de l'exécution
        db: Session SQLAlchemy
        
    Returns:
        PhasedBuildExecutor initialisé
    """
    executor = PhasedBuildExecutor(project_id, execution_id, db)
    await executor.initialize()
    return executor
