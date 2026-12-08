"""Correctifs Vauclerc — lot C : annulation effective d'un agent qui tourne dans un thread.

Constat (exécution 198) : Elena dépasse son délai (1 200 s), l'orchestrateur abandonne
l'attente, l'exécution se termine (17:47 UTC)… et les lots 4 à 9 continuent d'appeler Sonnet
jusqu'à 17:57 (≈ 0,6 $ par lot pour rien). Cause, vérifiée par
`tests/test_vauclerc_c_experts.py` : `asyncio.wait_for(asyncio.to_thread(agent.run))` annule
l'ATTENTE, pas le thread ; rien n'arrête un agent synchrone en cours.

Mécanisme : un jeton par appel d'agent, posé dans une ContextVar avant `to_thread` (le contexte
est copié dans le thread, comme le propriétaire des crédits et le registre des troncatures).
L'orchestrateur l'annule au délai, à l'annulation du job, et à la sortie de l'appel ; la
barrière du routeur (`LLMRouterService.complete`) le vérifie avant d'émettre un appel. Un appel
déjà parti n'est pas interrompu (il se termine) ; AUCUN autre ne part.

Correctifs Vauclerc, lot E (suite du 08/12) : un appel peut se mettre en PAUSE en attendant la
réponse du client au consentement Opus (`pause_opus`). Le jeton compte le temps passé en pause,
et l'enveloppe de l'agent (:func:`attendre_agent`) recule d'autant : avant, `asyncio.wait_for`
aurait coupé un agent en pause au bout de son délai. L'échéance du job ARQ est posée ici aussi
(:func:`poser_echeance_job`), pour que la pause ne dépasse jamais la borne du job.
"""
from __future__ import annotations

import asyncio
import threading
import time
from contextvars import ContextVar, Token
from typing import Any, Optional


class AppelAnnuleError(RuntimeError):
    """Appel LLM refusé : l'agent qui l'émet a été annulé (délai, fin d'exécution)."""


class Jeton:
    """Drapeau d'annulation partagé entre l'orchestrateur et le thread de l'agent."""

    def __init__(self) -> None:
        self._evt = threading.Event()
        self.motif: Optional[str] = None
        self._verrou = threading.Lock()
        self._pause_cumulee = 0.0
        self._pause_depuis: Optional[float] = None
        self._pauses = 0

    # Lot E : temps passé en pause (consentement Opus), soustrait de l'enveloppe de l'agent.
    def debut_pause(self) -> None:
        with self._verrou:
            if self._pauses == 0:
                self._pause_depuis = time.monotonic()
            self._pauses += 1

    def fin_pause(self) -> None:
        with self._verrou:
            if self._pauses == 0:
                raise RuntimeError("fin_pause sans debut_pause")
            self._pauses -= 1
            if self._pauses == 0:
                self._pause_cumulee += time.monotonic() - self._pause_depuis
                self._pause_depuis = None

    @property
    def en_pause_s(self) -> float:
        """Durée totale de pause, y compris la pause en cours."""
        with self._verrou:
            en_cours = time.monotonic() - self._pause_depuis if self._pause_depuis is not None else 0.0
            return self._pause_cumulee + en_cours

    def attendre(self, secondes: float) -> bool:
        """Dort au plus `secondes` ; rend tôt (vrai) si le jeton est annulé entre-temps."""
        return self._evt.wait(secondes)

    def annuler(self, motif: str) -> None:
        if not self._evt.is_set():
            self.motif = motif
            self._evt.set()

    @property
    def annule(self) -> bool:
        return self._evt.is_set()


_courant: ContextVar[Optional[Jeton]] = ContextVar("dh_annulation_agent", default=None)


def poser(jeton: Jeton) -> Token:
    return _courant.set(jeton)


def retirer(marque: Token) -> None:
    _courant.reset(marque)


def courant() -> Optional[Jeton]:
    return _courant.get()


#: Échéance du job ARQ en cours (horloge monotone), posée par la tâche ARQ ; copiée dans les
#: threads des agents avec le reste du contexte. None : pas de job connu (exécution hors ARQ).
_echeance_job: ContextVar[Optional[float]] = ContextVar("dh_echeance_job", default=None)


def poser_echeance_job(echeance_monotone: float) -> Token:
    return _echeance_job.set(echeance_monotone)


def echeance_job() -> Optional[float]:
    return _echeance_job.get()


async def attendre_agent(tache: "asyncio.Future", delai_s: float, jeton: Jeton) -> Any:
    """Comme ``asyncio.wait_for(tache, delai_s)``, mais l'échéance recule du temps que l'agent a
    passé en pause (:attr:`Jeton.en_pause_s`). Au délai : la tâche est annulée et
    ``asyncio.TimeoutError`` levée, comme ``wait_for``. Annulation de l'attente : la tâche est
    annulée aussi, et l'annulation propagée."""
    debut = time.monotonic()
    try:
        while True:
            reste = debut + delai_s + jeton.en_pause_s - time.monotonic()
            if reste <= 0:
                tache.cancel()
                raise asyncio.TimeoutError()
            fini, _ = await asyncio.wait({tache}, timeout=reste)
            if fini:
                return tache.result()
    except asyncio.CancelledError:
        tache.cancel()
        raise


def verifier() -> None:
    """Lève :class:`AppelAnnuleError` si l'agent courant est annulé (appelé par le routeur)."""
    jeton = _courant.get()
    if jeton is not None and jeton.annule:
        raise AppelAnnuleError(f"appel LLM non émis : agent annulé ({jeton.motif})")
