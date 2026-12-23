"""Change Request Service for impact analysis and targeted re-generation using Claude."""
import json
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.execution import Execution
from app.models.change_request import ChangeRequest, CRCategory, CRPriority
from app.models.business_requirement import BusinessRequirement
from app.models.agent_deliverable import AgentDeliverable
from app.services.credit_service import CreditError
from app.services.llm_service import generate_llm_response
from app.services.agents_registry import (
    get_agents_for_cr_category as _registry_cr_agents,
    get_cost_estimate as _registry_cost_estimate,
    list_agents as _registry_list_agents,
)

logger = logging.getLogger(__name__)

#: Agents que `execute_targeted_regeneration` sait relancer (lu dans pm_orchestrator_service_v2).
AGENTS_REGENERABLES = ("ba", "architect", "apex", "lwc", "admin", "qa", "devops", "data", "trainer")


# Cost estimates per agent (USD) and CR category → impacted agents are now
# centralised in agents_registry.yaml. The legacy dicts are rebuilt here for
# any caller that still imports them by name.
def _build_legacy_agent_costs():
    costs = {}
    for agent in _registry_list_agents():
        agent_type = agent.get("agent_type")
        cost = float(agent.get("cost_estimate_usd") or 0.0)
        if agent_type:
            costs[agent_type] = cost
        for alias in agent.get("aliases", []) or []:
            costs.setdefault(alias, cost)
    return costs


def _build_legacy_category_map():
    return {
        cat: _registry_cr_agents(cat)
        for cat in ("business_rule", "data_model", "process", "ui_ux",
                    "integration", "security", "other")
    }


AGENT_COSTS = _build_legacy_agent_costs()
CATEGORY_AGENT_MAP = _build_legacy_category_map()


class ChangeRequestService:
    """Service for handling Change Request analysis and targeted re-generation."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def analyze_impact(self, cr_id: int, *, user_id: int) -> Dict[str, Any]:
        """
        Analyze the impact of a change request using Claude.
        Returns structured impact analysis with affected items and cost estimate.

        `user_id` — proprietaire des credits, obligatoire (decision D10 du
        03/09). Les deux routes qui appellent cette methode
        (`change_requests.py` et `hitl_routes.py`) ont deja verifie que
        l'utilisateur authentifie possede le projet de la CR.
        """
        logger.info("[CR Service] ========== IMPACT ANALYSIS START ==========")
        logger.info(f"[CR Service] Analyzing CR ID: {cr_id}")
        
        # Load CR
        cr = self.db.query(ChangeRequest).filter(ChangeRequest.id == cr_id).first()
        if not cr:
            logger.error(f"[CR Service] CR {cr_id} not found")
            return {"success": False, "error": "CR not found"}
        
        logger.info(f"[CR Service] CR: {cr.cr_number} - {cr.title}")
        logger.info(f"[CR Service] Category: {cr.category}, Priority: {cr.priority}")
        
        # Load project context
        project = self.db.query(Project).filter(Project.id == cr.project_id).first()
        if not project:
            logger.error(f"[CR Service] Project {cr.project_id} not found")
            return {"success": False, "error": "Project not found"}
        
        logger.info(f"[CR Service] Project: {project.name}")
        
        # Load related BR if specified
        related_br_text = ""
        if cr.related_br_id:
            # SEC-05 : un `related_br_id` pose avant la validation des routes
            # (ou par une autre voie) pouvait designer le BR d'un autre projet.
            # L'existence d'une FK ne garantit pas la coherence de tenant.
            br = self.db.query(BusinessRequirement).filter(
                BusinessRequirement.id == cr.related_br_id,
                BusinessRequirement.project_id == cr.project_id,
            ).first()
            if br:
                related_br_text = f"{br.br_id}: {br.requirement}"
                logger.info(f"[CR Service] Related BR: {br.br_id}")
        
        # Load all BRs for context
        brs = self.db.query(BusinessRequirement).filter(
            BusinessRequirement.project_id == cr.project_id
        ).all()
        logger.info(f"[CR Service] Total BRs in project: {len(brs)}")
        
        # Load deliverables for context
        execution = self.db.query(Execution).filter(
            Execution.project_id == cr.project_id
        ).order_by(Execution.created_at.desc()).first()
        
        deliverables_context = ""
        if execution:
            deliverables = self.db.query(AgentDeliverable).filter(
                AgentDeliverable.execution_id == execution.id
            ).all()
            logger.info(f"[CR Service] Found {len(deliverables)} deliverables from execution {execution.id}")
            
            for d in deliverables:
                deliverables_context += f"- {d.deliverable_type}\n"
        
        # Build analysis prompt
        prompt = self._build_impact_analysis_prompt(cr, project, brs, related_br_text, deliverables_context)
        logger.info(f"[CR Service] Analysis prompt length: {len(prompt)} chars")
        
        system_prompt = """Tu es Sophie, Project Manager experte en implémentation Salesforce.
Tu dois analyser l'impact d'une demande de modification (Change Request) sur un projet existant.

Tu dois retourner UNIQUEMENT un JSON valide avec cette structure exacte:
{
    "summary": "Résumé de l'impact en 2-3 phrases",
    "affected_brs": ["BR-001", "BR-002"],
    "affected_use_cases": ["UC-001-01", "UC-002-01"],
    "affected_architecture_sections": ["data_model", "security", "integrations"],
    "agents_to_rerun": ["ba", "architect", "apex"],
    "risk_level": "low|medium|high",
    "estimated_effort": "Estimation de l'effort en jours-homme",
    "recommendations": ["Recommandation 1", "Recommandation 2"],
    "dependencies": "Description des dépendances entre éléments impactés"
}

Sois précis et factuel. Base ton analyse sur les éléments fournis."""
        
        try:
            logger.info("[CR Service] Calling Claude for impact analysis...")
            
            response = generate_llm_response(
                prompt=prompt,
                agent_type="sophie",  # ORCHESTRATOR tier
                system_prompt=system_prompt,
                max_tokens=2000,
                temperature=0.3,  # Low temperature for structured output
                user_id=user_id,  # B1-bis : l'analyse d'impact est facturee (D10)
            )
            
            response_text = response["content"]
            tokens_used = response.get("tokens_used", 0)
            
            logger.info(f"[CR Service] Claude response: {len(response_text)} chars, {tokens_used} tokens")
            
            # Parse JSON from response
            impact_data = self._parse_impact_json(response_text)
            
            if not impact_data:
                logger.warning("[CR Service] Could not parse JSON, using category-based fallback")
                impact_data = self._fallback_impact_analysis(cr)
            
            logger.info("[CR Service] Impact analysis result:")
            logger.info(f"[CR Service]   - Risk level: {impact_data.get('risk_level')}")
            logger.info(f"[CR Service]   - Agents to rerun: {impact_data.get('agents_to_rerun')}")
            logger.info(f"[CR Service]   - Affected BRs: {impact_data.get('affected_brs')}")
            
            # Calculate cost estimate
            agents_to_rerun = impact_data.get("agents_to_rerun", [])
            estimated_cost = sum(_registry_cost_estimate(a) or 0.5 for a in agents_to_rerun) + 0.50  # +SDS regeneration
            
            logger.info(f"[CR Service] Estimated cost: ${estimated_cost:.2f}")
            
            # Update CR in database
            cr.status = "analyzed"
            cr.analyzed_at = datetime.now(timezone.utc)
            cr.impact_analysis = impact_data
            cr.estimated_cost = Decimal(str(round(estimated_cost, 2)))
            cr.agents_to_rerun = agents_to_rerun
            self.db.commit()
            
            logger.info(f"[CR Service] CR {cr.cr_number} updated with analysis")
            logger.info("[CR Service] ========== IMPACT ANALYSIS COMPLETE ==========")
            
            return {
                "success": True,
                "cr_number": cr.cr_number,
                "impact_analysis": impact_data,
                "estimated_cost": float(estimated_cost),
                "agents_to_rerun": agents_to_rerun,
                "tokens_used": tokens_used
            }
            
        except CreditError as e:
            # BILL-11 : un refus de credits n'est pas une panne technique, et
            # surtout pas une analyse reussie. L'`except Exception` ci-dessous
            # l'attrapait, ecrivait un fallback, passait la CR en « analyzed »
            # et rendait `success: True` — le client payait un abonnement pour
            # lire une estimation par categorie en croyant a une analyse, sans
            # jamais apprendre que son solde etait epuise.
            #
            # La CR reste dans son etat : rien n'a ete analyse.
            logger.warning(f"[CR Service] Impact analysis refused (credits): {e}")
            return {
                "success": False,
                "code": "insufficient_credits",
                "cr_number": cr.cr_number,
                "error": str(e),
            }

        except Exception as e:
            logger.error(f"[CR Service] Impact analysis failed: {str(e)}")
            import traceback
            traceback.print_exc()
            
            # Use fallback
            impact_data = self._fallback_impact_analysis(cr)
            agents_to_rerun = impact_data.get("agents_to_rerun", [])
            estimated_cost = sum(_registry_cost_estimate(a) or 0.5 for a in agents_to_rerun) + 0.50
            
            cr.status = "analyzed"
            cr.analyzed_at = datetime.now(timezone.utc)
            cr.impact_analysis = impact_data
            cr.estimated_cost = Decimal(str(round(estimated_cost, 2)))
            cr.agents_to_rerun = agents_to_rerun
            self.db.commit()
            
            return {
                "success": True,
                "cr_number": cr.cr_number,
                "impact_analysis": impact_data,
                "estimated_cost": float(estimated_cost),
                "agents_to_rerun": agents_to_rerun,
                "fallback_used": True
            }
    
    def _build_impact_analysis_prompt(
        self,
        cr: ChangeRequest,
        project: Project,
        brs: List[BusinessRequirement],
        related_br_text: str,
        deliverables_context: str
    ) -> str:
        """Build the prompt for impact analysis."""
        
        brs_text = "\n".join([
            f"- {br.br_id}: [{br.category}] {br.requirement[:100]}..."
            for br in brs[:20]
        ])
        
        prompt = f"""Analyse l'impact de cette Change Request sur le projet Salesforce.

## Projet
- Nom: {project.name}
- Produit: {project.salesforce_product}
- Type: {project.organization_type}

## Change Request
- Numéro: {cr.cr_number}
- Catégorie: {cr.category}
- Priorité: {cr.priority}
- Titre: {cr.title}
- Description: {cr.description}
- BR concerné: {related_br_text or "Non spécifié"}

## Business Requirements existants
{brs_text}

## Livrables actuels
{deliverables_context}

## Ta tâche
Analyse les impacts de cette modification et retourne un JSON structuré avec:
1. Les BRs potentiellement affectés (ceux qui ont des dépendances avec la modification)
2. Les Use Cases qui devront être mis à jour
3. Les sections d'architecture impactées (data_model, security, flows, integrations, reports, etc.)
4. Les agents qui devront re-générer leur partie
5. Le niveau de risque
6. Les recommandations

Retourne UNIQUEMENT le JSON, sans texte avant ou après."""
        
        return prompt
    
    def _parse_impact_json(self, response_text: str) -> Optional[Dict]:
        """Parse JSON from Claude's response."""
        try:
            # Try to find JSON in response
            text = response_text.strip()
            
            # Remove markdown code blocks if present
            if "```json" in text:
                text = text.split("```json")[1].split("```")[0]
            elif "```" in text:
                text = text.split("```")[1].split("```")[0]
            
            return json.loads(text.strip())
            
        except Exception as e:
            logger.warning(f"[CR Service] JSON parse error: {e}")
            return None
    
    def _fallback_impact_analysis(self, cr: ChangeRequest) -> Dict:
        """Fallback impact analysis based on category."""
        agents = _registry_cr_agents(cr.category) or ["ba", "architect"]
        
        risk_level = "medium"
        if cr.priority in ["high", "critical"]:
            risk_level = "high"
        elif cr.priority == "low":
            risk_level = "low"
        
        return {
            "summary": f"Modification de type {cr.category} nécessitant une mise à jour des éléments concernés.",
            "affected_brs": [],
            "affected_use_cases": [],
            "affected_architecture_sections": [cr.category],
            "agents_to_rerun": agents,
            "risk_level": risk_level,
            "estimated_effort": "1-2 jours",
            "recommendations": [
                "Valider les impacts avec l'équipe technique",
                "Effectuer des tests de non-régression après modification"
            ],
            "dependencies": "Analyse automatique basée sur la catégorie"
        }
    
    async def process_change_request(self, cr_id: int) -> Dict[str, Any]:
        """
        Process an approved CR by triggering targeted re-generation.
        """
        logger.info("[CR Service] ========== PROCESSING CR START ==========")
        logger.info(f"[CR Service] Processing CR ID: {cr_id}")
        
        # Load CR
        cr = self.db.query(ChangeRequest).filter(ChangeRequest.id == cr_id).first()
        if not cr:
            logger.error(f"[CR Service] CR {cr_id} not found")
            return {"success": False, "error": "CR not found"}
        
        if cr.status != "approved":
            logger.error(f"[CR Service] CR {cr_id} not in approved status: {cr.status}")
            return {"success": False, "error": "CR must be approved before processing"}
        
        logger.info(f"[CR Service] CR: {cr.cr_number} - {cr.title}")
        logger.info(f"[CR Service] Agents to rerun: {cr.agents_to_rerun}")
        
        # Update status to processing
        cr.status = "processing"
        self.db.commit()
        
        try:
            # Get project and latest execution
            self.db.query(Project).filter(Project.id == cr.project_id).first()
            execution = self.db.query(Execution).filter(
                Execution.project_id == cr.project_id
            ).order_by(Execution.created_at.desc()).first()
            
            if not execution:
                logger.error(f"[CR Service] No execution found for project {cr.project_id}")
                return {"success": False, "error": "No execution found"}
            
            logger.info(f"[CR Service] Using execution {execution.id} as base")
            
            # Import orchestrator service
            from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
            
            # Create orchestrator and run targeted re-generation
            orchestrator = PMOrchestratorServiceV2(self.db)
            
            result = await orchestrator.execute_targeted_regeneration(
                execution_id=execution.id,
                project_id=cr.project_id,
                agents_to_run=cr.agents_to_rerun or [],
                change_request=cr
            )
            
            if result.get("success"):
                # Update CR
                cr.status = "completed"
                cr.completed_at = datetime.now(timezone.utc)
                cr.resulting_sds_version_id = result.get("new_sds_version")
                from app.services.relance_demande import AGENTS_BUILD
                notes = [f"Re-génération terminée. Nouveau SDS v{result.get('new_sds_version')}.",
                         "Le plan de travail (WBS) et la couverture ne sont pas refaits."]
                if result.get("agents_au_build"):
                    notes.append("Au BUILD : " + ", ".join(AGENTS_BUILD[a] for a in result["agents_au_build"]) + ".")
                cr.resolution_notes = " ".join(notes)
                
                logger.info(f"[CR Service] CR {cr.cr_number} completed successfully")
                logger.info(f"[CR Service] New SDS version: {result.get('new_sds_version')}")
            else:
                cr.status = "analyzed"  # Revert to analyzed so it can be retried
                cr.resolution_notes = f"Échec: {result.get('error')}"
                logger.error(f"[CR Service] CR processing failed: {result.get('error')}")
            
            self.db.commit()
            
            logger.info("[CR Service] ========== PROCESSING CR COMPLETE ==========")
            
            return result
            
        except Exception as e:
            logger.error(f"[CR Service] Processing failed: {str(e)}")
            import traceback
            traceback.print_exc()
            
            cr.status = "analyzed"
            cr.resolution_notes = f"Erreur: {str(e)}"
            self.db.commit()
            
            return {"success": False, "error": str(e)}

    def proposer_depuis_chat(
        self,
        message: str,
        execution_id: int,
        *,
        user_id: int,
        deliverable_id: Optional[int] = None,
        agent_id: str = "sophie",
        subscription_tier: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Mission G / G1 — PROPOSITION de demande de changement tirée d'un message de chat.

        Remplace ``create_from_chat``, qui créait une CR « draft » à chaque message classé
        comme demande, sans que le client l'ait vue ni validée (et dont l'appel n'était ni
        rattaché à l'exécution ni tracé). Ici, rien n'est écrit dans ``change_requests`` :
        la proposition (ce qui change, impact, coût estimé) est rendue à l'appelant, qui la
        montre dans le fil ; la CR n'est créée qu'à la validation du client
        (:func:`creer_depuis_proposition`).

        Un seul appel (classification ET impact), tâche « chat_cr », rattaché à l'exécution,
        tracé dans llm_interactions. Réponse illisible : None, journalisé en ERREUR et rendu
        à l'appelant par ``self.derniere_erreur`` (jamais en silence).
        """
        import time
        from app.services import llm_logger

        self.derniere_erreur = None
        execution = self.db.query(Execution).filter(Execution.id == execution_id).first()
        if not execution:
            raise ValueError(f"exécution {execution_id} introuvable")
        project_id = execution.project_id

        deliverable_context = ""
        if deliverable_id:
            # SEC-05 : sans le filtre d'exécution, le livrable d'un autre client entrerait ici.
            deliverable = self.db.query(AgentDeliverable).filter(
                AgentDeliverable.id == deliverable_id,
                AgentDeliverable.execution_id == execution_id,
            ).first()
            if deliverable:
                content_preview = (deliverable.content or "")[:500]
                deliverable_context = f"Livrable concerné ({deliverable.deliverable_type}): {content_preview}"
        brs = self.db.query(BusinessRequirement).filter(
            BusinessRequirement.project_id == project_id).all()
        brs_text = "\n".join(f"- {br.br_id}: [{br.category}] {(br.requirement or '')[:100]}"
                              for br in brs[:20]) or "(aucun BR enregistré)"

        prompt = f"""Le client a écrit dans le chat du projet :
"{message}"

{deliverable_context}

Exigences métier du projet (extrait) :
{brs_text}

Dis d'abord si ce message DEMANDE une modification de ce qui a été spécifié (un ajout, une
suppression, un changement de règle, de donnée, d'écran, d'intégration). Une question, un
commentaire ou un accord n'en est pas une.

Retourne UNIQUEMENT un JSON valide :
- si ce n'est pas une demande : {{"is_change_request": false}}
- sinon :
{{
    "is_change_request": true,
    "category": "business_rule|data_model|process|ui_ux|integration|security|other",
    "title": "Titre court de la modification (langue du client)",
    "description": "Ce qui change, précisément (langue du client)",
    "priority": "low|medium|high|critical",
    "summary": "Impact en 2-3 phrases",
    "affected_brs": ["BR-001"],
    "affected_use_cases": ["UC-001-01"],
    "affected_architecture_sections": ["data_model"],
    "agents_to_rerun": ["ba", "architect"],
    "risk_level": "low|medium|high",
    "estimated_effort": "Estimation de l'effort"
}}"""
        system_prompt = ("Tu es Sophie, PM Salesforce. Tu repères les demandes de modification dans "
                         "le chat et tu en estimes l'impact. Retourne UNIQUEMENT du JSON valide.")
        debut = time.time()
        response = generate_llm_response(
            prompt=prompt,
            agent_type="sophie",
            system_prompt=system_prompt,
            max_tokens=2000,
            temperature=0.2,
            user_id=user_id,            # B1-bis : facturé au propriétaire (D10)
            execution_id=execution_id,  # G1 : rattaché et facturé à l'exécution
            tache="chat_cr",            # G1 : hors consentement Opus, comme le chat
            **({"subscription_tier": subscription_tier} if subscription_tier else {}),
        )
        llm_logger.log_llm_interaction(
            agent_id=agent_id, agent_mode="chat_cr", execution_id=execution_id,
            prompt=f"{system_prompt}\n\n{prompt}", response=response.get("content"),
            tokens_input=response.get("input_tokens"), tokens_output=response.get("output_tokens"),
            model=response.get("model"), provider=response.get("provider"),
            execution_time_seconds=round(time.time() - debut, 2),
            success=bool(response.get("success", True)), error_message=response.get("error"),
        )
        if response.get("success", True) is False:
            self.derniere_erreur = f"détection indisponible : {response.get('error') or 'appel en échec'}"
            logger.error(f"[G1] {self.derniere_erreur} (exécution {execution_id})")
            return None
        parsed = self._parse_impact_json(response.get("content") or "")
        if not isinstance(parsed, dict):
            self.derniere_erreur = "détection illisible : la réponse n'est pas un JSON exploitable"
            logger.error(f"[G1] {self.derniere_erreur} (exécution {execution_id})")
            return None
        if not parsed.get("is_change_request"):
            return None

        # Seuls ces agents sont relancés par `execute_targeted_regeneration` ; un autre nom serait
        # ignoré là-bas sans le dire. Il est écarté ici, et la carte le montre.
        proposes = [str(a).lower() for a in (parsed.get("agents_to_rerun") or [])]
        agents = [a for a in proposes if a in AGENTS_REGENERABLES]
        ignores = [a for a in proposes if a not in AGENTS_REGENERABLES]
        cout = sum(_registry_cost_estimate(a) or 0.5 for a in agents) + 0.50  # même formule qu'analyze_impact
        return {
            "demande_client": message,
            "titre": str(parsed.get("title") or message[:100])[:200],
            "description": str(parsed.get("description") or message),
            "categorie": parsed.get("category") if parsed.get("category") in {c.value for c in CRCategory} else "other",
            "priorite": parsed.get("priority") if parsed.get("priority") in {c.value for c in CRPriority} else "medium",
            "impact": {k: parsed.get(k) for k in (
                "summary", "affected_brs", "affected_use_cases", "affected_architecture_sections",
                "risk_level", "estimated_effort")},
            "agents_a_relancer": agents,
            "agents_ignores": ignores,
            "cout_estime_usd": round(cout, 2),
            # Décision 1 de Sam : justifier l'augmentation du coût en jetons. Coût MESURÉ de
            # cette analyse (déjà dépensé), distinct de l'estimation de la régénération.
            "cout_analyse": {"tokens_entree": response.get("input_tokens") or 0,
                             "tokens_sortie": response.get("output_tokens") or 0,
                             "cout_usd": response.get("cost_usd"),
                             "modele": response.get("model")},
        }

    def creer_depuis_proposition(self, proposition: Dict[str, Any], execution_id: int,
                                 user_id: int) -> ChangeRequest:
        """G1 — CR créée à la VALIDATION du client dans le fil. L'impact a été présenté et
        accepté dans la carte : la CR naît « approved » et entre dans le circuit existant
        (``process_change_request``). Avec commit."""
        execution = self.db.query(Execution).filter(Execution.id == execution_id).first()
        if not execution:
            raise ValueError(f"exécution {execution_id} introuvable")
        from sqlalchemy import func as sa_func
        count = self.db.query(sa_func.count(ChangeRequest.id)).filter(
            ChangeRequest.project_id == execution.project_id).scalar()
        maintenant = datetime.now(timezone.utc)
        impact = dict(proposition.get("impact") or {})
        impact["agents_to_rerun"] = proposition.get("agents_a_relancer") or []
        cr = ChangeRequest(
            project_id=execution.project_id,
            execution_id=execution_id,
            cr_number=f"CR-{str(count + 1).zfill(3)}",
            category=proposition.get("categorie") or "other",
            title=proposition["titre"],
            description=proposition["description"],
            priority=proposition.get("priorite") or "medium",
            impact_analysis=impact,
            estimated_cost=Decimal(str(proposition.get("cout_estime_usd") or 0)),
            agents_to_rerun=proposition.get("agents_a_relancer") or [],
            status="approved",
            submitted_at=maintenant,
            analyzed_at=maintenant,
            approved_at=maintenant,
            resolution_notes="Validée par le client dans le fil du studio.",
            created_by=user_id,
        )
        self.db.add(cr)
        self.db.commit()
        self.db.refresh(cr)
        logger.info(f"[G1] {cr.cr_number} créée à la validation du client (exécution {execution_id})")
        return cr

    async def execute_cr(self, cr_id: int) -> Dict[str, Any]:
        """
        Execute an approved CR: launch concerned agents and create a new SDSVersion.

        Delegates to process_change_request which handles the full lifecycle.
        Returns dict with success status and new SDS version info.
        """
        logger.info(f"[CR Service] execute_cr called for CR {cr_id}")
        return await self.process_change_request(cr_id)
