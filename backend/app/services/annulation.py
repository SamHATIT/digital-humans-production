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
"""
from __future__ import annotations

import threading
from contextvars import ContextVar, Token
from typing import Optional


class AppelAnnuleError(RuntimeError):
    """Appel LLM refusé : l'agent qui l'émet a été annulé (délai, fin d'exécution)."""


class Jeton:
    """Drapeau d'annulation partagé entre l'orchestrateur et le thread de l'agent."""

    def __init__(self) -> None:
        self._evt = threading.Event()
        self.motif: Optional[str] = None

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


def verifier() -> None:
    """Lève :class:`AppelAnnuleError` si l'agent courant est annulé (appelé par le routeur)."""
    jeton = _courant.get()
    if jeton is not None and jeton.annule:
        raise AppelAnnuleError(f"appel LLM non émis : agent annulé ({jeton.motif})")
