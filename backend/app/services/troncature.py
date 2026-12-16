"""Mission F1 (05/12/2026) — F1.1 : aucune réponse tronquée n'est transmise à l'étape suivante.

Constat de l'essai du 05/12 (exécution 196) : `STREAM-001` n'était qu'un avertissement
de journal. Le WBS coupé à 64 000 jetons (23 tâches sur 3 phases, agent Agentforce
absent), Lucas et Jordan coupés à 16 000 (sections formation et déploiement à « 0 »)
ont été passés tels quels à la suite du pipeline.

Mécanisme :
- le routeur (`LLMRouterService.complete`) appelle :func:`signaler` pour toute réponse
  arrêtée par la limite de sortie (`max_tokens` chez Anthropic, `length` chez OpenAI
  et vLLM) ;
- l'orchestrateur ouvre un :func:`registre` autour de chaque appel d'agent
  (`_run_agent`) ; à la sortie de l'agent, un registre non vide lève
  :class:`SortieTronqueeError` — l'exécution s'arrête avec un message clair et une
  alerte admin (issue « c » de la fiche), la sortie n'est jamais transmise ;
- les tâches dont la sortie peut dépasser la limite sont découpées à l'avance
  (issue « a » : le WBS par lots de sections de la conception, les lots de cas
  d'usage du SDS) ; aucune n'est « continuée » par raccord.

Hors registre (chat, outils), il n'y a pas d'étape suivante à protéger : la
troncature est journalisée en ERREUR, jamais en silence.

Le registre est une liste partagée portée par une variable de contexte :
`asyncio.to_thread` copie le contexte, le thread de l'agent ajoute donc dans la
même liste que celle que `_run_agent` relit.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, Iterator, List, Optional

logger = logging.getLogger(__name__)

#: Valeurs de `stop_reason` / `finish_reason` qui signifient « coupé par la limite de sortie ».
RAISONS_DE_TRONCATURE = frozenset({"max_tokens", "length", "model_context_window_exceeded"})

_registre: ContextVar[Optional[List[Dict[str, Any]]]] = ContextVar("registre_troncatures", default=None)


class SortieTronqueeError(RuntimeError):
    """Une réponse d'agent a atteint la limite de sortie : l'exécution s'arrête."""

    def __init__(self, message: str, troncatures: Optional[List[Dict[str, Any]]] = None):
        super().__init__(message)
        self.troncatures = list(troncatures or [])


def est_tronquee(stop_reason: Optional[str]) -> bool:
    return (stop_reason or "").strip().lower() in RAISONS_DE_TRONCATURE


@contextmanager
def registre() -> Iterator[List[Dict[str, Any]]]:
    """Ouvre un registre de troncatures pour la portée courante (un appel d'agent)."""
    liste: List[Dict[str, Any]] = []
    jeton = _registre.set(liste)
    try:
        yield liste
    finally:
        _registre.reset(jeton)


def signaler(info: Dict[str, Any]) -> bool:
    """Inscrit une troncature. Rend True si un registre l'a reçue.

    Toujours journalisée en ERREUR : une sortie coupée n'est jamais un simple avertissement.
    """
    logger.error(
        "[F1.1] Réponse tronquée à max_tokens=%s (agent=%s, modèle=%s, stop_reason=%s, "
        "execution=%s) — %s",
        info.get("max_tokens"), info.get("agent_type"), info.get("model"),
        info.get("stop_reason"), info.get("execution_id"),
        "transmission bloquée" if _registre.get() is not None else "hors pipeline",
    )
    liste = _registre.get()
    if liste is None:
        return False
    liste.append(dict(info))
    return True


def reinscrire(infos: List[Dict[str, Any]]) -> bool:
    """Réinscrit dans le registre courant des troncatures déjà journalisées (relevées dans un
    sous-registre). Mission plateforme Fontanel (§6) : un lot d'Elena coupé est relu dans un
    registre à lui ; seule une coupure non rattrapée remonte au registre de l'orchestrateur."""
    liste = _registre.get()
    if liste is None:
        return False
    liste.extend(dict(i) for i in infos)
    return True


def nombre_signalees() -> int:
    """Nombre de troncatures déjà inscrites dans le registre courant (0 hors registre).

    Sert aux agents qui enchaînent plusieurs appels (WBS par lots) : ils s'arrêtent
    au premier appel tronqué au lieu d'appeler les lots suivants pour rien.
    """
    liste = _registre.get()
    return len(liste) if liste else 0


def message_client(agent_id: str, mode: Optional[str], troncatures: List[Dict[str, Any]]) -> str:
    """Message d'arrêt lisible par le client (et repris dans l'alerte admin)."""
    t = troncatures[0]
    return (
        f"Étape interrompue : la réponse de l'agent {agent_id} (mode {mode or '—'}) a atteint "
        f"la limite de sortie du modèle ({t.get('max_tokens')} jetons, modèle "
        f"{t.get('model') or '?'}). Une réponse incomplète n'est jamais utilisée : rien n'a "
        f"été transmis à l'étape suivante et l'exécution est arrêtée. L'équipe a été alertée ; "
        f"l'étape pourra être relancée une fois la tâche découpée."
    )
