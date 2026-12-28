"""
Jordan Deploy Service - BUILD v2
Service centralisé de déploiement, utilisé par Jordan (Tech Lead).
"""
import asyncio
import logging
import subprocess
from contextlib import asynccontextmanager
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from enum import Enum

from app.utils.encryption import looks_like_plaintext_token

logger = logging.getLogger(__name__)


class DeployMethod(str, Enum):
    TOOLING_API = "tooling_api"
    SFDX_SOURCE = "sfdx_source"
    DATA_SCRIPTS = "data_scripts"
    SFDX_MANIFEST = "sfdx_manifest"


@dataclass
class PhaseDeployConfig:
    """Configuration de déploiement par phase."""
    phase: int
    phase_name: str
    agent: str
    deploy_method: DeployMethod
    requires_retrieve: bool = False


PHASE_CONFIGS = {
    1: PhaseDeployConfig(1, "data_model", "raj", DeployMethod.TOOLING_API, requires_retrieve=True),  # Via sf_admin_service (JSON→XML→SFDX)
    2: PhaseDeployConfig(2, "business_logic", "diego", DeployMethod.SFDX_SOURCE),
    3: PhaseDeployConfig(3, "ui_components", "zara", DeployMethod.SFDX_SOURCE),
    4: PhaseDeployConfig(4, "automation", "raj", DeployMethod.TOOLING_API, requires_retrieve=True),  # Mix avec SFDX pour flows
    5: PhaseDeployConfig(5, "security", "raj", DeployMethod.SFDX_SOURCE),  # Permission sets better via SFDX
    6: PhaseDeployConfig(6, "data_migration", "aisha", DeployMethod.DATA_SCRIPTS),
}


class JordanDeployService:
    """
    Service de déploiement centralisé pour BUILD v2.
    Jordan = Tech Lead qui orchestre merge PR → deploy → validate → tag.
    """
    
    def __init__(self, project_id: int, db, execution_id: Optional[int] = None):
        self.project_id = project_id
        self.db = db
        # Mission versions d'API (18/12/2026) : l'execution etait lue par
        # `getattr(self, "execution_id", None)` sans jamais etre posee — le BUILD d'un projet
        # connecte deployait donc dans la version du coffre, pas dans celle de son org.
        self.execution_id = execution_id
        self.git_service = None
        self.sfdx_service = None
        self.sf_admin_service = None
        self._projet = None
        self._identifiant_oauth = None  # B2 : (cle, secret) d'une org connectee par OAuth
        self._etapes_faites: set = set()  # B9 : etapes de chargement deja passees dans ce BUILD
    
    async def initialize(self):
        """Initialise les services nécessaires."""
        from sqlalchemy import text
        from app.services.git_service import GitService
        from app.services.sfdx_service import SFDXService
        from app.services.sf_admin_service import create_sf_admin_service
        
        # Récupérer les infos du projet
        project_result = self.db.execute(
            text("SELECT sf_username, git_repo_url, git_branch FROM projects WHERE id = :id"),
            {"id": self.project_id}
        ).fetchone()
        
        if not project_result:
            raise ValueError(f"Project {self.project_id} not found")
        
        sf_username = project_result.sf_username
        git_repo_url = project_result.git_repo_url
        git_branch = project_result.git_branch or "main"
        
        # Récupérer le token Git depuis project_credentials
        git_cred = self.db.execute(
            text("SELECT encrypted_value FROM project_credentials WHERE project_id = :id AND credential_type = 'GIT_TOKEN'"),
            {"id": self.project_id}
        ).fetchone()
        
        git_token = None
        if git_cred and git_cred.encrypted_value:
            # FIX-GITTOKEN-001 (10/08/2026) : le commentaire precedent affirmait
            # que le jeton etait stocke EN CLAIR. C'etait vrai pour le jeton de
            # janvier (projet 84, prefixe ghp_) mais plus depuis fevrier : les
            # jetons des projets 85 et 105 sont chiffres en Fernet (prefixe
            # Z0FBQUFB...). Passe tel quel a git, cela donnait :
            #   fatal: could not read Password for 'https://Z0FBQUFB...'
            #
            # cla:SEC-03 (LOT-E bis, 21/08/2026) : le repli qui acceptait le
            # clair est SUPPRIME. Le tolerer signifiait que la colonne
            # encrypted_value contenait durablement des jetons GitHub en clair
            # — toute fuite de la base (sauvegarde non chiffree, acces DBA) les
            # compromettait tous. Tant que ce repli vivait, toute migration
            # etait a refaire : rien n'empechait un nouvel enregistrement en
            # clair d'etre ecrit puis accepte.
            #
            # ORDRE D'EXPLOITATION : migrer AVANT de deployer.
            #   python scripts/rotate_encryption_key.py --encrypt-plaintext --apply
            # Un enregistrement encore en clair au moment du deploiement est
            # refuse ici, explicitement, plutot que d'etre utilise.
            brut = git_cred.encrypted_value
            if looks_like_plaintext_token(brut):
                logger.error(
                    "[Jordan] JETON GIT STOCKE EN CLAIR pour le projet %s — refuse. "
                    "Un jeton en clair dans project_credentials.encrypted_value est "
                    "un secret expose : il doit etre chiffre, pas utilise tel quel. "
                    "Migrer puis relancer : "
                    "python scripts/rotate_encryption_key.py --encrypt-plaintext --apply",
                    self.project_id,
                )
            else:
                try:
                    from app.utils.encryption import decrypt_credential
                    git_token = decrypt_credential(brut)
                    if git_token:
                        logger.info("[Jordan] Jeton git dechiffre")
                    else:
                        logger.error(
                            "[Jordan] DECHIFFREMENT DU JETON GIT ECHOUE — "
                            "verifier la cle de chiffrement (CREDENTIALS_ENCRYPTION_KEY)"
                        )
                except Exception as e:
                    logger.error(f"[Jordan] Dechiffrement impossible : {e}")
        
        # Créer GitService
        if git_repo_url:
            self.git_service = GitService(
                repo_url=git_repo_url,
                branch=git_branch,
                token=git_token,
                project_id=self.project_id
            )
            logger.info(f"[Jordan] GitService initialized for {git_repo_url}")

            # ── FIX-GIT-001 (10/08/2026) ────────────────────────────────────
            # Jordan appelait create_branch, commit_files, create_pr et
            # merge_pr — mais JAMAIS clone(). Il travaillait donc dans un
            # repertoire temporaire vide qui n'est pas un depot git, d'ou
            # "fatal: not a git repository" au premier deploiement reel du
            # 08/08. Personne ne l'avait vu parce qu'aucune execution n'etait
            # jamais allee jusque-la.
            #
            # clone() pose aussi self.repo_path, dont toutes les operations
            # suivantes dependent — c'etait la cause racine, pas seulement
            # l'absence du depot.
            #
            # NON BLOQUANT : si le clonage echoue, on continue sans git. Le
            # deploiement Salesforce fonctionne independamment, et perdre le
            # versionnement vaut mieux que perdre le deploiement.
            try:
                r = await self.git_service.clone(shallow=True)
                if r.get("success"):
                    logger.info(
                        f"[Jordan] Depot clone dans {self.git_service.repo_path}"
                    )
                else:
                    logger.error(
                        f"[Jordan] CLONAGE ECHOUE : {r.get('error', 'sans detail')} "
                        f"— les operations git seront ignorees, le deploiement continue"
                    )
                    self.git_service = None
            except Exception as e:
                logger.error(
                    f"[Jordan] CLONAGE IMPOSSIBLE ({e}) — les operations git "
                    f"seront ignorees, le deploiement continue"
                )
                self.git_service = None
        else:
            logger.warning(f"[Jordan] No git_repo_url for project {self.project_id}")
        
        # Créer SFDXService
        if sf_username:
            self.sfdx_service = SFDXService(
                target_org=sf_username,
                project_id=self.project_id,
                execution_id=self.execution_id,
            )
            logger.info(f"[Jordan] SFDXService initialized for {sf_username}")
        else:
            logger.warning(f"[Jordan] No sf_username for project {self.project_id}")
        
        # Créer SFAdminService
        self.sf_admin_service = await create_sf_admin_service(self.project_id, self.db, execution_id=self.execution_id)
        await self._preparer_oauth(sf_username)
        
        logger.info(f"[Jordan] Services initialized for project {self.project_id}")
    
    async def verifier_connexion(self) -> Dict[str, Any]:
        """B9 : l'org repond-elle ? Demande avant le premier appel paye d'un BUILD."""
        from app.services.etat_des_lieux_oauth import EtatDesLieuxOAuthRefuse

        if not self.sfdx_service:
            return {"connected": False, "error": "aucune org Salesforce connectee a ce projet"}
        try:
            async with self._acces():
                return await self.sfdx_service.check_connection()
        except EtatDesLieuxOAuthRefuse as e:
            return {"connected": False, "error": str(e)}

    async def lancer_tests(self, classes: List[str]) -> Dict[str, Any]:
        """B14 : ces classes de test, dans l'org, avec la couverture. Rend la reponse de `sf` telle quelle
        (`tests_apex.resultat` la lit) : un test rouge n'est pas une panne de commande."""
        try:
            async with self._acces():
                _, reponse = await self.sfdx_service._run_command(
                    ["apex", "run", "test", "--tests", ",".join(classes), "--code-coverage", "--wait", "25"], timeout=1600)
                return reponse
        except Exception as e:
            logger.exception("[Jordan] Tests Apex impossibles a lancer")
            return {"message": f"{type(e).__name__}: {e}"}

    async def flows_inactifs(self, noms: List[str]) -> List[str]:
        """B14 : parmi ces automatisations, celles qui ne sont pas actives (ou absentes) dans l'org."""
        liste = ", ".join(f"'{n}'" for n in noms if n.replace("_", "").isalnum())
        async with self._acces():
            lu = await self.sfdx_service.requete(
                f"SELECT ApiName, IsActive FROM FlowDefinitionView WHERE ApiName IN ({liste})")
        if not lu["success"]:
            raise RuntimeError(f"etat des automatisations illisible : {lu['error']}")
        actifs = {str(x.get("ApiName")) for x in lu["records"] if x.get("IsActive")}
        return [n for n in noms if n not in actifs]

    async def regler_l_org(self, taches: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        """Fuseau et destinataire des erreurs, avant toute automatisation (`reglages_org`)."""
        from app.models.project import Project
        from app.models.user import User
        from app.services import reglages_org
        projet = self.db.query(Project).filter(Project.id == self.project_id).first()
        compte = self.db.query(User).filter(User.id == projet.user_id).first()

        async def deployer(fichiers):
            r = await asyncio.to_thread(self.sf_admin_service.execute_plan, {"operations": [], "files": fichiers})
            return {"success": r.success, "error": " ; ".join(map(str, r.errors))}
        async with self._acces():
            return await reglages_org.regler(self.sfdx_service, deployer, reglages_org.fuseau_prevu(taches),
                                             projet.client_contact_email or (compte.email if compte else None),
                                             org_en_service=projet.project_type != "greenfield")

    async def peupler_groupes(self, noms: List[str]) -> List[Dict[str, str]]:
        from app.services import reglages_org
        async with self._acces():
            return await reglages_org.peupler_groupes(self.sfdx_service, noms)

    async def _preparer_oauth(self, sf_username: Optional[str]) -> None:
        """B2 (23/12/2026) : une org connectee par OAuth n'est pas dans le trousseau `sf` du serveur. Avant,
        Jordan n'avait aucun service de deploiement pour elle. Meme regle que l'etat des lieux : un
        utilisateur authentifie dans `sf` passe d'abord ; sinon l'application connectee du projet."""
        from app.models.project import Project
        from app.services import version_salesforce

        projet = self.db.query(Project).filter(Project.id == self.project_id).first()
        nature, identifiant = await asyncio.to_thread(version_salesforce.nature_de_l_identifiant, projet)
        if nature != "connected_app":
            return
        if sf_username and (await self.sfdx_service.check_connection()).get("connected"):
            return
        from app.services.sf_admin_service import SFAdminService
        from app.services.sfdx_service import SFDXService
        self._projet, self._identifiant_oauth = projet, identifiant
        cible = f"org-oauth-projet-{self.project_id}"  # remplacee par l'alias temporaire, voir `_acces`
        self.sfdx_service = SFDXService(target_org=cible, project_id=self.project_id, execution_id=self.execution_id)
        self.sf_admin_service = SFAdminService(target_org=cible, execution_id=self.execution_id)
        logger.info(f"[Jordan] Projet {self.project_id} : org connectee par OAuth, session temporaire par phase")

    @asynccontextmanager
    async def _acces(self):
        """Acces `sf` a l'org, le temps d'un deploiement. Org classique : rien a faire. Org OAuth : une
        session neuve dans un `HOME` temporaire, fermee dans tous les cas (`session_sf_oauth`). Une session
        par phase et non une pour tout le BUILD : le jeton expirerait pendant les heures de generation."""
        if self._identifiant_oauth is None:
            yield
            return
        from app.services.etat_des_lieux_oauth import session_sf_oauth

        async def lancer(args, timeout=60, env=None):
            return await asyncio.to_thread(subprocess.run, list(args), capture_output=True, text=True,
                                           timeout=timeout, env=env)

        services = (self.sfdx_service, self.sf_admin_service)
        avant = [(s.target_org, s.env) for s in services]
        async with session_sf_oauth(self._projet, f"build-{self.execution_id}", self._identifiant_oauth,
                                    lancer) as (alias, env):
            for s in services:
                s.target_org, s.env = alias, env
            try:
                yield
            finally:
                for s, (cible, ancien) in zip(services, avant):
                    s.target_org, s.env = cible, ancien

    async def close(self):
        """Ferme les connexions."""
        # sf_admin_service n'a plus de connexion persistante (utilise SFDX CLI)
        pass
    
    # ═══════════════════════════════════════════════════════════════
    # MAIN DEPLOYMENT FLOW
    # ═══════════════════════════════════════════════════════════════
    
    async def deploy_phase(
        self,
        phase: int,
        aggregated_output: Dict[str, Any],
        branch_name: str,
        pr_url: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Déploie une phase complète.
        
        Flow:
        1. Merge PR (si fournie)
        2. Deploy selon méthode de la phase
        3. Retrieve metadata (si Tooling API)
        4. Validate deployment
        5. Tag success
        
        Args:
            phase: Numéro de phase (1-6)
            aggregated_output: Output agrégé de la phase
            branch_name: Nom de la branche
            pr_url: URL de la PR à merger (optionnel)
            
        Returns:
            Résultat du déploiement
        """
        config = PHASE_CONFIGS.get(phase)
        if not config:
            logger.error(f"[Jordan] ECHEC : " + str(f"Unknown phase: {phase}"))
            return {"success": False, "error": f"Unknown phase: {phase}"}
        
        logger.info(f"[Jordan] Deploying phase {phase} ({config.phase_name}) via {config.deploy_method}")
        
        result = {
            "phase": phase,
            "phase_name": config.phase_name,
            "deploy_method": config.deploy_method.value,
            "success": False,
            "steps": [],
        }
        
        try:
            # Step 1: Merge PR if provided
            if pr_url:
                merge_result = await self.merge_pr_from_url(pr_url)
                result["steps"].append({"step": "merge_pr", "result": merge_result})
                if not merge_result.get("success"):
                    result["error"] = f"PR merge failed: {merge_result.get('error')}"
                    return result
                result["merge_sha"] = merge_result.get("sha")
            
            async with self._acces():
                return await self._deployer_phase(phase, config, aggregated_output, branch_name, result)

        except Exception as e:
            logger.exception(f"[Jordan] Phase {phase} deployment failed")
            result["error"] = str(e)
            if result.get("merge_sha"):  # acces a l'org refuse apres la fusion : rien n'est deploye
                await self.revert_merge(result["merge_sha"])
            return result

    async def _deployer_phase(self, phase: int, config: PhaseDeployConfig, aggregated_output: Dict[str, Any],
                              branch_name: str, result: Dict[str, Any]) -> Dict[str, Any]:
        """Etapes 2 a 4 de `deploy_phase`, l'org etant accessible."""
        try:
            # Step 2: Deploy based on method
            if config.deploy_method == DeployMethod.TOOLING_API:
                deploy_result = await self.deploy_admin_config(aggregated_output)
            elif config.deploy_method == DeployMethod.SFDX_SOURCE:
                deploy_result = await self.deploy_source_code(aggregated_output)
            elif config.deploy_method == DeployMethod.DATA_SCRIPTS:
                deploy_result = await self.execute_data_migration(aggregated_output)
            else:
                deploy_result = {"success": False, "error": f"Unknown deploy method: {config.deploy_method}"}
            
            result["steps"].append({"step": "deploy", "result": deploy_result})
            
            if not deploy_result.get("success"):
                result["error"] = f"Deploy failed: {deploy_result.get('error')}"
                result["composants_en_echec"] = deploy_result.get("composants_en_echec") or []
                # Rollback merge if we merged
                if result.get("merge_sha"):
                    await self.revert_merge(result["merge_sha"])
                    result["steps"].append({"step": "rollback", "result": "Merge reverted"})
                return result
            
            # Step 3: Retrieve metadata if needed (post-Tooling API)
            if config.requires_retrieve:
                retrieve_result = await self.retrieve_and_commit_metadata(aggregated_output, branch_name)
                result["steps"].append({"step": "retrieve", "result": retrieve_result})
            
            # Step 4: Tag success
            tag_name = f"deployed/phase-{phase}-{config.phase_name}"
            tag_result = await self.tag_phase(tag_name, f"Phase {phase} ({config.phase_name}) deployed successfully")
            result["steps"].append({"step": "tag", "result": tag_result})
            
            result["success"] = True
            result["deployed_components"] = deploy_result.get("deployed_components", [])
            
            logger.info(f"[Jordan] Phase {phase} deployed successfully")
            return result
            
        except Exception as e:
            logger.exception(f"[Jordan] Phase {phase} deployment failed")
            result["error"] = str(e)
            return result
    
    # ═══════════════════════════════════════════════════════════════
    # GIT OPERATIONS
    # ═══════════════════════════════════════════════════════════════
    
    async def create_phase_branch(self, phase: int, phase_name: str) -> Dict[str, Any]:
        """Crée une branche pour la phase."""
        branch_name = f"build/phase-{phase}-{phase_name}"
        
        if not self.git_service:
            # FIX-GIT-OPTIONNEL-001 (15/11/2026) : sans depot Git, le
            # versionnement est saute ; ce n'est pas un echec de deploiement.
            logger.info("[Jordan] Pas de depot Git pour ce projet : versionnement ignore")
            return {"success": False, "skipped": True, "error": "Git service not initialized"}
        
        result = await self.git_service.create_branch(branch_name)
        return {"success": True, "branch_name": branch_name, **result}
    
    async def create_phase_pr(
        self,
        branch_name: str,
        phase: int,
        phase_name: str,
        files_count: int
    ) -> Dict[str, Any]:
        """Crée une PR pour la phase."""
        title = f"[BUILD Phase {phase}] {phase_name.replace('_', ' ').title()}"
        body = f"""## Phase {phase}: {phase_name}

### Summary
- Files: {files_count}
- Agent: {PHASE_CONFIGS[phase].agent}
- Deploy method: {PHASE_CONFIGS[phase].deploy_method.value}

### Review checklist
- [ ] Code review completed
- [ ] Elena QA review passed
- [ ] Ready for deployment
"""
        
        if not self.git_service:
            # FIX-GIT-OPTIONNEL-001 (15/11/2026) : sans depot Git, le
            # versionnement est saute ; ce n'est pas un echec de deploiement.
            logger.info("[Jordan] Pas de depot Git pour ce projet : versionnement ignore")
            return {"success": False, "skipped": True, "error": "Git service not initialized"}
        
        result = await self.git_service.create_pr(branch_name, title, body)
        return result
    
    async def merge_pr_from_url(self, pr_url: str) -> Dict[str, Any]:
        """Merge une PR à partir de son URL."""
        # Extract PR number from URL
        import re
        match = re.search(r'/pull/(\d+)', pr_url)
        if not match:
            logger.error(f"[Jordan] ECHEC : " + str(f"Invalid PR URL: {pr_url}"))
            return {"success": False, "error": f"Invalid PR URL: {pr_url}"}
        
        pr_number = int(match.group(1))
        return await self.merge_pr(pr_number)
    
    async def merge_pr(self, pr_number: int) -> Dict[str, Any]:
        """Merge une PR."""
        if not self.git_service:
            # FIX-GIT-OPTIONNEL-001 (15/11/2026) : sans depot Git, le
            # versionnement est saute ; ce n'est pas un echec de deploiement.
            logger.info("[Jordan] Pas de depot Git pour ce projet : versionnement ignore")
            return {"success": False, "skipped": True, "error": "Git service not initialized"}
        
        result = await self.git_service.merge_pr(pr_number)
        return result
    
    async def revert_merge(self, merge_sha: str) -> Dict[str, Any]:
        """Revert un merge en cas d'échec de déploiement."""
        if not self.git_service:
            # FIX-GIT-OPTIONNEL-001 (15/11/2026) : sans depot Git, le
            # versionnement est saute ; ce n'est pas un echec de deploiement.
            logger.info("[Jordan] Pas de depot Git pour ce projet : versionnement ignore")
            return {"success": False, "skipped": True, "error": "Git service not initialized"}
        
        result = await self.git_service.revert_merge(merge_sha)
        logger.warning(f"[Jordan] Merge {merge_sha[:8]} reverted")
        return result
    
    async def tag_phase(self, tag_name: str, message: str) -> Dict[str, Any]:
        """Crée un tag Git."""
        if not self.git_service:
            # FIX-GIT-OPTIONNEL-001 (15/11/2026) : sans depot Git, le
            # versionnement est saute ; ce n'est pas un echec de deploiement.
            logger.info("[Jordan] Pas de depot Git pour ce projet : versionnement ignore")
            return {"success": False, "skipped": True, "error": "Git service not initialized"}
        
        result = await self.git_service.tag(tag_name, message)
        return result
    
    async def commit_files(self, files: Dict[str, str], message: str) -> Dict[str, Any]:
        """Commit des fichiers."""
        if not self.git_service:
            # FIX-GIT-OPTIONNEL-001 (15/11/2026) : sans depot Git, le
            # versionnement est saute ; ce n'est pas un echec de deploiement.
            logger.info("[Jordan] Pas de depot Git pour ce projet : versionnement ignore")
            return {"success": False, "skipped": True, "error": "Git service not initialized"}
        
        result = await self.git_service.commit_files(files, message)
        return result

    async def versionner_livrables(self, output_dir: str, phase: str = "") -> Dict[str, Any]:
        """Verse dans git l'arborescence SFDX conservee par SFAdminService.

        FIX-PERSIST-001 / suite (10/08/2026). Les metadonnees generees etaient
        detruites apres deploiement ; elles sont desormais conservees dans
        `output_dir`. Cette methode les lit et les commite, ce qui rend enfin
        le travail du dispositif REUTILISABLE : relisible, corrigeable,
        redeployable sur une autre org.

        Non bloquant : un echec de versionnement ne doit jamais faire echouer
        un deploiement Salesforce reussi.
        """
        import os

        if not self.git_service:
            return {"success": False, "error": "git non initialise"}
        if not output_dir or not os.path.isdir(output_dir):
            return {"success": False, "error": f"arborescence absente : {output_dir}"}

        fichiers: Dict[str, str] = {}
        for racine, _, noms in os.walk(output_dir):
            for n in noms:
                chemin = os.path.join(racine, n)
                # Chemin RELATIF a l'arborescence, pour reproduire la
                # structure SFDX dans le depot plutot que des chemins absolus.
                rel = os.path.relpath(chemin, output_dir)
                try:
                    with open(chemin, encoding="utf-8") as f:
                        fichiers[rel] = f.read()
                except Exception as e:
                    logger.warning(f"[Jordan] {rel} illisible, ignore ({e})")

        if not fichiers:
            return {"success": False, "error": "aucun fichier lisible"}

        msg = f"BUILD{' — ' + phase if phase else ''} : {len(fichiers)} fichier(s) de metadonnees"
        logger.info(f"[Jordan] Versionnement de {len(fichiers)} fichier(s) depuis {output_dir}")

        try:
            r = await self.commit_files(fichiers, msg)
            if r.get("success"):
                logger.info(f"[Jordan] Livrables versionnes : {r.get('commit_sha', '')[:8]}")
            else:
                logger.error(f"[Jordan] Versionnement echoue : {r.get('error')}")
            return r
        except Exception as e:
            logger.error(f"[Jordan] Versionnement impossible : {e}")
            return {"success": False, "error": str(e)[:200]}
    
    # ═══════════════════════════════════════════════════════════════
    # DEPLOYMENT METHODS
    # ═══════════════════════════════════════════════════════════════
    
    async def deploy_admin_config(self, aggregated_output: Dict[str, Any]) -> Dict[str, Any]:
        """
        Phase 1/4: Déploie via SFDX CLI (plans JSON de Raj → XML → deploy).
        """
        if not self.sf_admin_service:
            logger.error(f"[Jordan] ECHEC : " + str("SF Admin service not initialized"))
            return {"success": False, "error": "SF Admin service not initialized"}
        
        operations = aggregated_output.get("operations") or []
        files = aggregated_output.get("files") or {}
        if not operations and not files:
            # FIX-SILENCE-001 (08/08) : ce chemin sortait SANS RIEN JOURNALISER.
            # Resultat le 08/08 : la phase 1 restait en "deploying" sans qu'aucun
            # message n'apparaisse, et il a fallu une demi-heure pour comprendre
            # que le deploiement n'avait jamais ete tente. Un echec doit toujours
            # dire son nom.
            logger.error(
                f"[Jordan] AUCUNE OPERATION A DEPLOYER pour le projet "
                f"{self.project_id}. L'agregation des lots n'a produit aucune "
                f"operation exploitable. Cles recues : "
                f"{list(aggregated_output.keys()) if isinstance(aggregated_output, dict) else type(aggregated_output)}"
            )
            logger.error(f"[Jordan] ECHEC : " + str("No operations to deploy"))
            return {"success": False, "error": "No operations to deploy"}
        
        logger.info(f"[Jordan] Deploying {len(operations)} operations, {len(files)} files via SFDX CLI")
        
        # B9 : un seul deploiement par phase, tout ou rien. Les flows XML de la phase 4 n'y etaient pas.
        plan = {"operations": operations, "files": files}
        
        # execute_plan est synchrone, on l'appelle dans un thread
        import asyncio
        result = await asyncio.to_thread(self.sf_admin_service.execute_plan, plan)

        # FIX-PERSIST-002 (10/08/2026) — versionner ce qui vient d'etre
        # deploye. C'est le maillon qui rend le travail REUTILISABLE : sans
        # lui, les metadonnees vivent uniquement dans Salesforce, sans
        # historique ni possibilite de les rejouer ailleurs.
        #
        # Deliberement NON BLOQUANT : un echec de versionnement ne doit
        # jamais transformer un deploiement reussi en echec.
        sha = None
        chemin = getattr(result, "output_dir", None)
        if result.success and chemin and self.git_service:
            try:
                r = await self.versionner_livrables(chemin, phase="data_model")
                sha = r.get("commit_sha")
            except Exception as e:
                logger.error(f"[Jordan] Versionnement ignore : {e}")

        # Convertir DeployResult en dict
        return {
            "commit_sha": sha,
            "livrables_conserves": chemin,
            "success": result.success,
            "components_deployed": result.components_deployed,
            "components_failed": result.components_failed,
            "errors": result.errors,
            "error": "; ".join(str(e) for e in result.errors[:10]) or None,
            "composants_en_echec": result.component_failures,
            "operations_ignorees": list(self.sf_admin_service.operations_ignorees),
            "deployed_components": [c["name"] for c in result.created_components],
            "deploy_id": result.deploy_id
        }
    
    async def deploy_source_code(self, aggregated_output: Dict[str, Any]) -> Dict[str, Any]:
        """
        Phase 2/3/5: meme deploiement que les phases 1 et 4 (B9, 23/12/2026).

        Avant : fichiers ecrits dans un dossier sans `sfdx-project.json` ; Salesforce repondait « does not
        contain a valid Salesforce DX project » a chaque fois (execute). Les operations JSON de la phase 5
        etaient abandonnees, et ni la garde anti-production ni la validation a blanc ne s'appliquaient.
        """
        files = aggregated_output.get("files") or aggregated_output.get("xml_files") or {}
        return await self.deploy_admin_config({**aggregated_output, "files": files})

    async def execute_data_migration(self, aggregated_output: Dict[str, Any]) -> Dict[str, Any]:
        """
        Phase 6: Exécute les scripts de migration de données.
        """
        if not self.sfdx_service:
            logger.error(f"[Jordan] ECHEC : " + str("SFDX service not initialized"))
            return {"success": False, "error": "SFDX service not initialized"}
        
        steps = [{"type": "apex", "file": None, "nom": x.get("name", "unnamed"), "code": x.get("code", "")}
                 for x in aggregated_output.get("scripts") or [] if x.get("code")]
        steps += aggregated_output.get("steps") or []
        files = aggregated_output.get("files") or {}
        results = {"success": True, "scripts_executed": 0, "enregistrements": 0, "files_committed": 0, "details": []}

        if steps:
            await self._charger(steps, files, aggregated_output.get("data_model_operations") or [], results)
        else:
            results["details"].append({"step": "aucune etape de chargement"})

        if files:
            results["details"].append({"step": "commit_files", "result": await self.commit_files(
                files, "chore: add data migration files")})
            results["files_committed"] = len(files)
        results["deployed_components"] = [d["etape"] for d in results["details"] if d.get("success") and d.get("etape")]
        return results

    async def _charger(self, steps, files, operations, results) -> None:
        """Execute le plan d'Aisha, dans l'ordre, et s'arrete a la premiere etape refusee. Une etape reussie et
        inchangee n'est pas rejouee quand la phase est reprise apres correction."""
        import os
        import tempfile

        from app.services import chargement_donnees as cd
        from app.utils.path_guard import resoudre_sous_racine

        def arreter(etape, cause, fichier=None):
            results.update(success=False, error=f"{etape} : {cause}")
            if fichier:  # revient a Aisha, avec sa cause
                results["composants_en_echec"] = [{"file": fichier, "issue": cause}]

        droits, org = cd.ensemble_de_chargement(operations), {}
        attribue = False
        if droits["field_permissions"] or droits["object_permissions"]:
            org = await self.sfdx_service.check_connection()
            pose = await asyncio.to_thread(self.sf_admin_service.execute_plan, {"operations": [droits]})
            if not pose.success:
                return arreter("droits du chargement", "; ".join(map(str, pose.errors[:5])))
            attribue = True
        try:
            if attribue:
                r = await self.sfdx_service.attribuer_ensemble(cd.ENSEMBLE_CHARGEMENT)
                if not r["success"]:
                    return arreter("droits du chargement", r["error"])
            with tempfile.TemporaryDirectory() as racine:
                for e in steps:
                    fichier = e.get("file")
                    contenu = e.get("code") or files.get(fichier, "")
                    etape = e.get("nom") or f"{e['type']} {fichier or e.get('query')}"
                    marque = repr((sorted((k, str(v)) for k, v in e.items()), contenu))
                    if marque in self._etapes_faites and e["type"] != cd.CONTROLE:
                        results["details"].append({"etape": etape, "success": True, "deja_faite": True})
                        continue
                    if e["type"] == cd.APEX:
                        r = await self.sfdx_service.execute_anonymous(contenu)
                    elif e["type"] == cd.UPSERT:
                        chemin = str(resoudre_sous_racine(racine, fichier))
                        os.makedirs(os.path.dirname(chemin), exist_ok=True)
                        with open(chemin, "w", encoding="utf-8", newline="\n") as f:
                            f.write(contenu.strip() + "\n")
                        r = await self.sfdx_service.upsert_csv(e["object"], chemin, e["external_id"])
                        results["enregistrements"] += r.get("traitees") or 0
                    else:
                        r = await self.sfdx_service.requete(e["query"])
                        attendu = e.get("expected")
                        if r["success"] and attendu is not None and r["total"] != attendu:
                            r = {"success": False, "error": f"{r['total']} trouve(s), {attendu} attendu(s)"}
                    results["details"].append({"etape": etape, "script": etape, "success": r["success"],
                                               "error": r.get("error"), "output": r.get("output", "")})
                    if not r["success"]:
                        return arreter(etape, r.get("error") or "echec sans detail", fichier)
                    self._etapes_faites.add(marque)
                    results["scripts_executed"] += e["type"] == cd.APEX
        finally:
            if attribue and org.get("username"):
                r = await self.sfdx_service.retirer_ensemble(cd.ENSEMBLE_CHARGEMENT, org["username"])
                if not r["success"]:
                    logger.error(f"[Jordan] ensemble {cd.ENSEMBLE_CHARGEMENT} non retire : {r['error']}")
                    results["details"].append({"step": "droits a retirer a la main", "error": r["error"],
                                               "ensemble": cd.ENSEMBLE_CHARGEMENT})

    async def retrieve_and_commit_metadata(
        self,
        aggregated_output: Dict[str, Any],
        branch_name: str
    ) -> Dict[str, Any]:
        """
        Post-Tooling API: Récupère le metadata propre depuis la sandbox et commit.
        """
        if not self.sfdx_service:
            logger.error(f"[Jordan] ECHEC : " + str("SFDX service not initialized"))
            return {"success": False, "error": "SFDX service not initialized"}
        
        # Extract object names from operations
        objects_to_retrieve = set()
        for op in aggregated_output.get("operations", []):
            if op.get("type") == "create_object":
                objects_to_retrieve.add(op.get("api_name"))
            elif op.get("type") == "create_field":
                objects_to_retrieve.add(op.get("object"))
        
        if not objects_to_retrieve:
            return {"success": True, "message": "No objects to retrieve"}
        
        logger.info(f"[Jordan] Retrieving metadata for: {objects_to_retrieve}")
        
        # Retrieve each object
        retrieved_files = {}
        for obj in objects_to_retrieve:
            result = await self.sfdx_service.retrieve_metadata("CustomObject", obj)
            if result.get("success") and result.get("files"):
                retrieved_files.update(result["files"])
        
        if retrieved_files:
            # Commit retrieved metadata
            commit_result = await self.commit_files(
                retrieved_files,
                f"chore: retrieve metadata from sandbox ({len(retrieved_files)} files)"
            )
            return {"success": True, "files_retrieved": len(retrieved_files), "commit": commit_result}
        
        return {"success": True, "message": "No files retrieved"}
    
    # ═══════════════════════════════════════════════════════════════
    # FINAL PACKAGING
    # ═══════════════════════════════════════════════════════════════
    
    async def generate_final_package_xml(self, deployed_phases: List[int]) -> Dict[str, Any]:
        """
        Génère le package.xml final après toutes les phases.
        """
        logger.info(f"[Jordan] Generating final package.xml for phases: {deployed_phases}")
        
        # Collect all deployed components
        
        # This would normally query deployed components from DB
        # For now, return a template
        from app.services.version_salesforce import version_api

        package_xml = """<?xml version="1.0" encoding="UTF-8"?>
<Package xmlns="http://soap.sforce.com/2006/04/metadata">
    <types>
        <members>*</members>
        <name>CustomObject</name>
    </types>
    <types>
        <members>*</members>
        <name>CustomField</name>
    </types>
    <types>
        <members>*</members>
        <name>ApexClass</name>
    </types>
    <types>
        <members>*</members>
        <name>ApexTrigger</name>
    </types>
    <types>
        <members>*</members>
        <name>LightningComponentBundle</name>
    </types>
    <types>
        <members>*</members>
        <name>Flow</name>
    </types>
    <types>
        <members>*</members>
        <name>PermissionSet</name>
    </types>
    <version>{version}</version>
</Package>
""".format(version=version_api(execution_id=self.execution_id, project_id=self.project_id))
        
        # Commit package.xml
        files = {"manifest/package.xml": package_xml}
        commit_result = await self.commit_files(files, "chore: add final package.xml")
        
        # Create release tag
        tag_result = await self.tag_phase("release/v1.0.0", "BUILD complete - all phases deployed")
        
        return {
            "success": True,
            "package_xml": package_xml,
            "commit": commit_result,
            "tag": tag_result,
        }

    async def rollback_phase(self, merge_sha: str) -> Dict[str, Any]:
        """
        Rollback une phase en revertant le merge.
        
        Args:
            merge_sha: SHA du commit de merge à reverter
            
        Returns:
            Dict avec résultat du rollback
        """
        if not self.git_service:
            # FIX-GIT-OPTIONNEL-001 (15/11/2026) : sans depot Git, le
            # versionnement est saute ; ce n'est pas un echec de deploiement.
            logger.info("[Jordan] Pas de depot Git pour ce projet : versionnement ignore")
            return {"success": False, "skipped": True, "error": "Git service not initialized"}
        
        try:
            result = await self.git_service.revert_merge(merge_sha)
            if result.get("success"):
                logger.info(f"[Jordan] Rollback successful for merge {merge_sha[:8]}")
                return {"success": True, "reverted_sha": merge_sha}
            else:
                logger.error(f"[Jordan] Rollback failed: {result.get('error')}")
                return {"success": False, "error": result.get("error")}
        except Exception as e:
            logger.error(f"[Jordan] Rollback exception: {e}")
            return {"success": False, "error": str(e)}
