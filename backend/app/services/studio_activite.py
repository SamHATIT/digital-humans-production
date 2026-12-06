"""Mission UI-S, S2 — lignes d'activité réelles d'une exécution.

Le studio montre ce que fait un agent « comme quand Claude réfléchit ». Règle :
rien d'inventé. On ne rend que ce qui est enregistré :

- ``llm_interactions`` : un appel LLM journalisé par l'agent (mode, modèle,
  jetons, durée, réussite). Du prompt, seul son **titre** sort (première ligne
  de titre Markdown, 120 caractères au plus) : le reste du prompt et la réponse
  ne quittent pas le serveur ;
- ``agent_deliverables`` : la sortie d'un livrable (type, heure) ;
- ``executions.state_history`` : les transitions de la machine d'état ;
- ``executions.agent_execution_status`` : le message de progression de l'agent
  en cours.

Non observable aujourd'hui, donc déclaré tel quel : les recherches RAG
(``rag_service._log_rag_debug`` n'écrit qu'un fichier de débogage, rien en
base). Les agents ne sont pas devinés : un identifiant inconnu reste sans agent
studio, sa valeur brute est rendue.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.agent_deliverable import AgentDeliverable
from app.models.execution import Execution
from app.models.llm_interaction import LLMInteraction
from app.services.llm_router_service import famille_modele

#: Prénom (``llm_interactions.agent_id``) → identifiant studio (frontend
#: ``lib/agents.ts``). Les deux familles de noms existent en base.
AGENT_STUDIO = {
    "sophie": "pm", "pm": "pm",
    "olivia": "ba", "ba": "ba",
    "emma": "research_analyst", "research_analyst": "research_analyst",
    "marcus": "architect", "architect": "architect",
    "diego": "apex", "apex": "apex",
    "zara": "lwc", "lwc": "lwc",
    "raj": "admin", "admin": "admin",
    "elena": "qa", "qa": "qa",
    "jordan": "devops", "devops": "devops",
    "aisha": "data", "data": "data",
    "lucas": "trainer", "trainer": "trainer",
}

#: Préfixe de ``deliverable_type`` → agent studio (``f"{agent}_{type}"``,
#: pm_orchestrator_service_v2). Le plus long d'abord.
PREFIXES_LIVRABLE = sorted(
    ["pm", "ba", "research_analyst", "architect", "apex", "lwc", "admin",
     "qa", "devops", "data", "trainer"], key=len, reverse=True)

ETATS_EN_COURS = {"running", "in_progress", "waiting_for_input", "started"}

NON_OBSERVABLE = [
    "Recherches RAG : non journalisées en base (seulement un fichier de débogage "
    "si AGENT_TEST_LOG_FILE est posé) — non affichées.",
    "Contenu des prompts et des réponses : non rendu ; seul le titre du prompt l'est.",
]

LONGUEUR_TITRE = 120


def agent_studio(brut: Optional[str]) -> Optional[str]:
    return AGENT_STUDIO.get((brut or "").strip().lower())


def agent_de_livrable(deliverable_type: str) -> Optional[str]:
    t = (deliverable_type or "").lower()
    for p in PREFIXES_LIVRABLE:
        if t.startswith(p + "_"):
            return p
    return None


def titre_du_prompt(prompt: Optional[str]) -> Optional[str]:
    """Première ligne de titre Markdown (``#``…) du prompt, sinon ``None``."""
    for ligne in (prompt or "").splitlines():
        s = ligne.strip()
        if not s:
            continue
        if s.startswith("#"):
            titre = s.lstrip("#").strip()
            return titre[:LONGUEUR_TITRE] or None
        return None
    return None


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() if d else None


def _cle(ev: dict) -> str:
    return ev.get("fin") or ev.get("at") or ""


def construire_activite(db: Session, execution: Execution) -> dict[str, Any]:
    evenements: list[dict[str, Any]] = []

    appels = (db.query(LLMInteraction)
              .filter(LLMInteraction.execution_id == execution.id)
              .order_by(LLMInteraction.created_at, LLMInteraction.id).all())
    for a in appels:
        duree = float(a.execution_time_seconds) if a.execution_time_seconds is not None else None
        fin = a.created_at
        debut = fin - timedelta(seconds=duree) if (fin and duree is not None) else None
        evenements.append({
            "type": "appel",
            "id": a.id,
            "agent": agent_studio(a.agent_id),
            "agent_brut": a.agent_id,
            "mode": a.agent_mode,
            "objet": titre_du_prompt(a.prompt),
            "modele": a.model,
            "famille": famille_modele(a.model),  # G6 : ce que le client lit (jamais la version)
            "jetons_entree": a.tokens_input,
            "jetons_sortie": a.tokens_output,
            "duree_s": duree,
            "debut": _iso(debut),
            "fin": _iso(fin),
            "succes": bool(a.success) if a.success is not None else None,
            "erreur": a.error_message,
        })

    livrables = (db.query(AgentDeliverable.id, AgentDeliverable.deliverable_type,
                          AgentDeliverable.created_at)
                 .filter(AgentDeliverable.execution_id == execution.id)
                 .order_by(AgentDeliverable.created_at, AgentDeliverable.id).all())
    for lid, ltype, at in livrables:
        evenements.append({"type": "livrable", "agent": agent_de_livrable(ltype),
                           "livrable": ltype, "at": _iso(at), "id": lid})

    for t in execution.state_history or []:
        if not isinstance(t, dict):
            continue
        evenements.append({"type": "etat", "de": t.get("from"), "vers": t.get("to"),
                           "at": t.get("at")})

    evenements.sort(key=_cle)

    en_cours = []
    for agent_id, st in (execution.agent_execution_status or {}).items():
        if not isinstance(st, dict):
            continue
        if str(st.get("state", "")).lower() in ETATS_EN_COURS:
            en_cours.append({
                "agent": agent_studio(agent_id),
                "message": st.get("message"),
                "progression": st.get("progress"),
                "depuis": st.get("started_at"),
            })

    return {
        "execution_id": execution.id,
        "evenements": evenements,
        "en_cours": en_cours,
        "sources": ["llm_interactions", "agent_deliverables",
                    "executions.state_history", "executions.agent_execution_status"],
        "non_observable": NON_OBSERVABLE,
    }
