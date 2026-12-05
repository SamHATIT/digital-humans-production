"""Mission F4 §1 (05/12/2026) — questions entre agents, par l'orchestrateur.

Constat du 05/12 (exécution 196, rapport de couverture 1223) : Emma déclarait manquants des
éléments que la conception de Marcus définit. Elle n'avait aucun moyen de lui demander « où
est-ce ? » : elle tranchait seule, et ses faux écarts partaient en révision.

Un agent pose désormais sa question à un autre agent par un **médiateur** que l'orchestrateur
pose autour de chaque tâche (`PMOrchestratorServiceV2._run_agent`), comme l'exécution courante
et le propriétaire des crédits. Il n'existe pas d'autre chemin : sans médiateur (agent appelé
hors orchestrateur), aucune question ne part, et l'agent le dit.

Règles, toutes vérifiées avant l'appel et dites quand elles refusent (jamais en silence) :

- cibles autorisées : ``CIBLES_AUTORISEES`` (Marcus seulement pour l'instant) ; pas à soi-même ;
- au plus ``MAX_TOURS_PAR_TACHE`` allers-retours par tâche ;
- budget en crédits par tâche (``BUDGET_CREDITS_PAR_TACHE``), mesuré sur les jetons réels de
  chaque réponse au tarif de ``model_pricing`` ; un modèle sans tarif rend les crédits non
  mesurables, et les questions suivantes sont refusées ;
- délai (``DELAI_SECONDES``) : au-delà, la question est refusée (la réponse tardive est perdue) ;
- réponse tronquée à la limite de sortie : non transmise (F1.1), la question est refusée ; la
  troncature reste dans un registre propre à la réponse et n'arrête pas la tâche du demandeur ;
- jamais d'échange entre projets : le médiateur est lié à une exécution, et l'exécution doit
  appartenir au projet déclaré ; sinon, rien n'est appelé ni écrit.

Chaque question, réponse ou refus est écrit dans ``project_conversations`` (rattaché au projet
et à l'exécution), dans le fil du demandeur ET dans celui du répondant : le client le voit par
la route d'historique du chat d'exécution. Pas de table nouvelle : la base de test de la
mission ne reçoit pas de migration.

La réponse elle-même ne prouve rien : l'agent qui demande la vérifie par script (pour Emma,
la règle F2.5 — citation retrouvée telle quelle dans la conception et nommant l'élément).
"""
from __future__ import annotations

import concurrent.futures
import contextvars
import json
import logging
import time
from contextvars import ContextVar, Token
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

#: Nombre maximal d'allers-retours (question + réponse) par tâche d'agent.
MAX_TOURS_PAR_TACHE = 2
#: Budget en crédits par tâche. Une réponse de Marcus sur une conception complète coûte
#: ≈ 110 crédits sur Sonnet (90 000 jetons d'entrée, 4 000 de sortie) et ≈ 550 sur Opus.
BUDGET_CREDITS_PAR_TACHE = 600
#: Délai maximal d'une réponse, en secondes.
DELAI_SECONDES = 600
#: Qui peut être interrogé, et par quel nom canonique de fil.
CIBLES_AUTORISEES = {"architect": "marcus"}

NOMS = {"emma": "Emma", "marcus": "Marcus", "olivia": "Olivia", "sophie": "Sophie", "elena": "Elena",
        "aisha": "Aisha", "lucas": "Lucas", "jordan": "Jordan", "diego": "Diego", "zara": "Zara", "raj": "Raj"}

_mediateur: ContextVar[Optional["Mediateur"]] = ContextVar("dh_mediateur_questions", default=None)


def poser_mediateur(mediateur) -> Token:
    return _mediateur.set(mediateur)


def retirer_mediateur(jeton: Token) -> None:
    try:
        _mediateur.reset(jeton)
    except ValueError:  # jeton posé dans un autre contexte : la valeur y est déjà retombée
        pass


def mediateur_courant() -> Optional["Mediateur"]:
    return _mediateur.get()


def _canonique(agent_id: str) -> str:
    from app.services.agents_registry import try_resolve_agent_id
    return try_resolve_agent_id(agent_id) or str(agent_id)


def credits_de_la_reponse(db, meta: Dict[str, Any]) -> Optional[int]:
    """Crédits de la réponse au tarif de ``model_pricing`` (jetons réels), ou None si le
    modèle n'a pas de tarif : on ne devine pas un prix."""
    from app.services.credit_service import CreditService, UnknownModelError, _credits_for_tokens
    modele = (meta or {}).get("model")
    if not modele:
        return None
    entree = int((meta or {}).get("input_tokens") or 0)
    sortie = max(0, int((meta or {}).get("tokens_used") or 0) - entree)
    try:
        tarif = CreditService(db)._resolve_pricing(modele)
    except UnknownModelError:
        return None
    return _credits_for_tokens(tarif, entree, sortie)


def repondre_par_agent(cible: str, question: str, ecarts: Optional[List[Dict]], conception: Optional[Dict],
                       execution_id: int, project_id: int) -> Dict[str, Any]:
    """Réponse réelle : l'agent cible, en mode ``answer_question``. Lève si l'agent échoue."""
    if cible != "architect":
        raise ValueError(f"aucun mode de réponse pour {cible}")
    from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
    sortie = SolutionArchitectAgent().run({
        "mode": "answer_question", "execution_id": execution_id, "project_id": project_id,
        "input_content": json.dumps({"demandeur": "Emma", "question": question, "ecarts": ecarts or [],
                                     "conception": conception or {}}, ensure_ascii=False)})
    if not sortie.get("success"):
        raise RuntimeError(sortie.get("error") or "réponse de l'agent en échec")
    return sortie


class Mediateur:
    """Médiateur des questions d'UNE tâche d'agent (posé par l'orchestrateur)."""

    def __init__(self, execution_id: int, project_id: int, demandeur: str, mode: Optional[str] = None, *,
                 max_tours: int = None, budget_credits: int = None, delai_s: float = None,
                 repondre: Optional[Callable] = None, session_factory: Optional[Callable] = None):
        self.execution_id = execution_id
        self.project_id = project_id
        self.demandeur = demandeur
        self.mode = mode
        self.max_tours = MAX_TOURS_PAR_TACHE if max_tours is None else max_tours
        self.budget_credits = BUDGET_CREDITS_PAR_TACHE if budget_credits is None else budget_credits
        self.delai_s = DELAI_SECONDES if delai_s is None else delai_s
        self._repondre = repondre or repondre_par_agent
        self._session_factory = session_factory
        self.tours = 0
        self.credits_utilises = 0
        self.credits_mesurables = True
        self.echanges: List[Dict[str, Any]] = []

    # ── Session ─────────────────────────────────────────────────────────
    def _session(self):
        if self._session_factory:
            return self._session_factory()
        from app.database import SessionLocal
        return SessionLocal()

    # ── API ─────────────────────────────────────────────────────────────
    def demander(self, cible: str, question: str, ecarts: Optional[List[Dict]] = None,
                 conception: Optional[Dict] = None) -> Dict[str, Any]:
        de = _canonique(self.demandeur)
        db = self._session()
        try:
            from app.models.execution import Execution
            execution = db.query(Execution).filter(Execution.id == self.execution_id).first()
            if execution is None or execution.project_id != self.project_id:
                # Rien n'est écrit : écrire dans le fil reviendrait à toucher un autre projet.
                motif = (f"échange entre projets refusé : l'exécution {self.execution_id} n'appartient pas "
                         f"au projet {self.project_id}")
                logger.error("[F4.1] %s (demandeur %s, cible %s)", motif, de, cible)
                return self._noter({"statut": "refusee", "motif": motif, "tour": self.tours, "de": de, "a": cible})

            a = CIBLES_AUTORISEES.get(cible)
            motif = None
            if a is None:
                motif = f"cible « {cible} » non autorisée (autorisées : {', '.join(CIBLES_AUTORISEES)})"
            elif a == de:
                motif = "un agent ne se pose pas de question à lui-même"
            elif not (question or "").strip():
                motif = "question vide"
            elif self.tours >= self.max_tours:
                motif = f"nombre maximal d'allers-retours atteint ({self.max_tours} par tâche)"
            elif not self.credits_mesurables:
                motif = "crédits non mesurables (modèle sans tarif à la réponse précédente) : plus de question"
            elif self.credits_utilises >= self.budget_credits:
                motif = (f"budget de crédits atteint ({self.credits_utilises} utilisés sur "
                         f"{self.budget_credits} par tâche)")
            if motif:
                logger.warning("[F4.1] question refusée (%s → %s) : %s", de, cible, motif)
                res = {"statut": "refusee", "motif": motif, "tour": self.tours, "de": de, "a": a or cible}
                self._ecrire(db, de, a, question, res)
                return self._noter(res)

            self.tours += 1
            debut = time.time()
            contexte = contextvars.copy_context()   # exécution courante + propriétaire des crédits
            pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            futur = pool.submit(contexte.run, self._repondre_sous_registre, cible, question, ecarts, conception)
            try:
                sortie, troncatures = futur.result(timeout=self.delai_s)
            except concurrent.futures.TimeoutError:
                res = {"statut": "refusee", "motif": f"délai dépassé ({self.delai_s} s) : réponse non attendue",
                       "tour": self.tours, "de": de, "a": a}
                logger.error("[F4.1] %s → %s : %s", de, a, res["motif"])
                self._ecrire(db, de, a, question, res)
                return self._noter(res)
            except Exception as e:
                res = {"statut": "refusee", "motif": f"réponse en échec : {type(e).__name__}: {e}",
                       "tour": self.tours, "de": de, "a": a}
                logger.error("[F4.1] %s → %s : %s", de, a, res["motif"])
                self._ecrire(db, de, a, question, res)
                return self._noter(res)
            finally:
                pool.shutdown(wait=False)

            meta = (sortie or {}).get("metadata") or {}
            if troncatures:
                # F1.1 : une sortie tronquée n'est jamais transmise. Ici, elle n'arrête pas non plus la
                # tâche du demandeur : son registre ne la voit pas (registre propre à la réponse).
                res = {"statut": "refusee", "tour": self.tours, "de": de, "a": a,
                       "motif": (f"réponse tronquée à la limite de sortie ({troncatures[0].get('max_tokens')} "
                                 "jetons) : non transmise"), "modele": meta.get("model")}
                logger.error("[F4.1] %s → %s : %s", de, a, res["motif"])
                self._compter_credits(db, meta)
                self._ecrire(db, de, a, question, res)
                return self._noter(res)
            credits = self._compter_credits(db, meta)
            res = {"statut": "repondu", "reponse": (sortie or {}).get("content"), "tour": self.tours,
                   "de": de, "a": a, "credits": credits, "modele": meta.get("model"),
                   "duree_s": round(time.time() - debut, 1)}
            self._ecrire(db, de, a, question, res)
            return self._noter(res)
        finally:
            db.close()

    def _repondre_sous_registre(self, cible, question, ecarts, conception):
        from app.services import troncature
        with troncature.registre() as troncatures:
            sortie = self._repondre(cible, question, ecarts, conception, self.execution_id, self.project_id)
        return sortie, list(troncatures)

    def _compter_credits(self, db, meta) -> Optional[int]:
        credits = credits_de_la_reponse(db, meta)
        if credits is None:
            self.credits_mesurables = False
            logger.error("[F4.1] crédits non mesurables pour la réponse (modèle %s)", meta.get("model"))
        else:
            self.credits_utilises += credits
        return credits

    # ── Trace ───────────────────────────────────────────────────────────
    def _noter(self, res: Dict[str, Any]) -> Dict[str, Any]:
        self.echanges.append({k: v for k, v in res.items() if k != "reponse"})
        return res

    def _ecrire(self, db, de: str, a: Optional[str], question: str, res: Dict[str, Any]) -> None:
        """Question et réponse (ou refus) dans le fil du demandeur et du répondant."""
        from app.models.project_conversation import ProjectConversation
        nom_de, nom_a = NOMS.get(de, de), NOMS.get(a or "", a or "?")
        entete = f"Question de {nom_de} à {nom_a} (par l'orchestrateur, tour {res['tour']}/{self.max_tours})"
        texte_q = f"{entete} : {question.strip()}"
        if res["statut"] == "repondu":
            role, texte_r = "reponse_agent", f"Réponse de {nom_a} à {nom_de} : {_resume_reponse(res.get('reponse'))}"
        else:
            role, texte_r = "refus_question", f"Question non transmise à {nom_a} : {res['motif']}"
        meta = {"type": "question_agent", "de": de, "a": a, "tour": res["tour"], "statut": res["statut"],
                "mode": self.mode, "credits": res.get("credits"), "modele": res.get("modele")}
        fils = [de] + ([a] if a and a != de else [])
        for fil in fils:
            db.add(ProjectConversation(project_id=self.project_id, execution_id=self.execution_id, agent_id=fil,
                                       role="question_agent", message=texte_q,
                                       context_summary=json.dumps(meta, ensure_ascii=False)))
            db.add(ProjectConversation(project_id=self.project_id, execution_id=self.execution_id, agent_id=fil,
                                       role=role, message=texte_r,
                                       context_summary=json.dumps(meta, ensure_ascii=False)))
        try:
            db.commit()
        except Exception as e:  # l'échange a eu lieu : on le dit, on ne le cache pas
            db.rollback()
            logger.error("[F4.1] échange %s → %s non enregistré dans le fil : %s", de, a, e)


def _resume_reponse(contenu: Any) -> str:
    """Texte lisible pour le fil : la réponse libre, puis chaque écart et sa citation."""
    if not isinstance(contenu, dict):
        return str(contenu)[:4000] if contenu else "(réponse vide)"
    lignes = []
    if contenu.get("reponse"):
        lignes.append(str(contenu["reponse"]))
    for it in contenu.get("ecarts") or []:
        if isinstance(it, dict):
            cit = f" — « {it.get('citation')} »" if it.get("citation") else ""
            lignes.append(f"{it.get('id')} : {it.get('statut')}{cit}")
    return "\n".join(lignes)[:8000] or "(réponse vide)"
