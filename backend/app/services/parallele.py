"""Parallélisme à l'intérieur d'une phase du SDS — mécanisme commun (mission du 09/12/2026).

Décision de Sam (09/12, 15 h 34 → 15 h 38) : l'ordre ENTRE les phases ne bouge pas ; À L'INTÉRIEUR
d'une phase, ce qui n'est séquentiel que par implémentation tourne en parallèle, sous un plafond.
Même règles que la phase 4 (F5 / CAL-10, F1.1) :

- **plafond** par phase, lu dans l'environnement (`DH_CONCURRENCE_UC`, `DH_CONCURRENCE_WBS`,
  `DH_CONCURRENCE_SECTIONS`, défaut 4). **1 redonne exactement la série** : les tâches sont
  appelées l'une après l'autre, dans le fil et le contexte de l'appelant, sans tâche asyncio ni
  fil supplémentaire. Valeur invalide : `ValueError`, jamais de repli (règle 6) ;
- **amorce** (facultative, `amorce="debut"`) : la première tâche part seule ; les autres partent
  dès que sa réponse a **commencé** (`signaler_debut_reponse`, émis par le routeur), ou à sa fin
  si aucun signal n'arrive. Lancer N appels d'un coup avec la même partie commune marquée pour le
  cache la fait écrire N fois ; l'entrée de cache n'est lisible qu'une fois la première réponse
  commencée (doc Anthropic, prompt caching). Décision de Sam (09/12, 18 h 20) : **sans partie
  commune marquée, pas d'amorce** (défaut) ; avec, l'amorce n'attend que le début de la réponse ;
- **ordre** : les résultats sont rendus dans l'ordre d'entrée, quel que soit l'ordre d'achèvement ;
- **échec isolé et tracé** : l'exception d'une tâche est capturée, journalisée avec le nom de la
  tâche, et rendue dans son `Issue` ; les autres continuent ;
- **arrêt** : une exception d'un type de `arreter_sur` (par défaut une réponse tronquée, F1.1)
  empêche toute tâche **en attente** de démarrer — son travail serait payé puis jeté. Les tâches
  déjà parties finissent. L'appelant décide ensuite quoi relever (`premiere_erreur`) ;
- **consommateur dans l'ordre** (`en_ordre`, facultatif) : appelé pour chaque issue, dans l'ordre
  d'entrée, dès qu'elle et toutes les précédentes sont connues (sauvegarde immédiate en base, comme
  la boucle séquentielle, sans changer l'ordre des lignes). Toujours appelé dans le fil de
  l'appelant (boucle asyncio, ou fil qui a appelé `executer_fils`). S'il lève, tout s'arrête.

Deux exécuteurs, mêmes règles : `executer` (coroutines, boucle de l'orchestrateur) et
`executer_fils` (fonctions bloquantes, dans un agent qui tourne déjà dans un fil ; chaque tâche
reçoit une copie du contexte de l'appelant — crédits, registre de troncatures, jeton d'annulation).
"""
from __future__ import annotations

import asyncio
import contextvars
import dataclasses
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Awaitable, Callable, List, Optional, Sequence, Tuple, Type

logger = logging.getLogger(__name__)

#: Plafond par défaut de chaque phase (décision de la mission : 4, comme la phase 4).
PLAFOND_DEFAUT = 4

#: Variables de plafond, par boucle parallélisée.
VARIABLES_PLAFOND = {
    "uc": "DH_CONCURRENCE_UC",            # phase 2 — Olivia, lots de BR
    "wbs": "DH_CONCURRENCE_WBS",          # phase 3.5 — Marcus, lots de conception du WBS
    "sections": "DH_CONCURRENCE_SECTIONS",  # phase 5 — Emma, sous-lots de la section 3
}


def plafond(phase: str) -> int:
    """Plafond de concurrence de `phase` (clé de `VARIABLES_PLAFOND`), défaut 4.

    Raises:
        KeyError: phase inconnue (rien n'est deviné).
        ValueError: valeur non entière ou inférieure à 1.
    """
    variable = VARIABLES_PLAFOND[phase]
    brut = os.environ.get(variable, "").strip()
    if not brut:
        return PLAFOND_DEFAUT
    try:
        valeur = int(brut)
    except ValueError:
        raise ValueError(f"{variable}={brut!r} : entier attendu (1 = série)") from None
    if valeur < 1:
        raise ValueError(f"{variable}={brut!r} : au moins 1 (1 = série)")
    return valeur


def verifier_plafonds() -> dict:
    """Lit tous les plafonds ; une valeur invalide lève `ValueError` (appelé au démarrage du
    worker et en tête de `execute_workflow`, avant tout appel LLM)."""
    return {phase: plafond(phase) for phase in VARIABLES_PLAFOND}


#: Valeurs admises pour `amorce` (None : aucune amorce). Toute autre valeur est refusée (règle 6).
AMORCES = (None, "debut")

#: Suite du 09/12 au soir : rappel posé dans le contexte de la SEULE tâche d'amorce ; le routeur
#: l'appelle (par `signaler_debut_reponse`) quand la réponse a commencé, ou quand aucune partie
#: commune marquée n'atteint le fournisseur (rien à attendre). Appelable depuis n'importe quel fil.
_LIBERER_AMORCE: contextvars.ContextVar[Optional[Callable[[], None]]] = contextvars.ContextVar(
    "parallele_liberer_amorce", default=None)


def signaler_debut_reponse() -> None:
    """Appelé par le routeur : la réponse de l'appel en cours a commencé (premier jeton du flux),
    ou l'appel ne porte aucune partie commune marquée pour le cache. Hors d'une tâche d'amorce :
    sans effet. Idempotent."""
    liberer = _LIBERER_AMORCE.get()
    if liberer is not None:
        liberer()


def _verifier_amorce(amorce) -> None:
    if amorce is not None and not (isinstance(amorce, str) and amorce in AMORCES):
        raise ValueError(f"amorce={amorce!r} : valeurs admises {AMORCES} (None : aucune amorce)")


class TacheNonLancee(RuntimeError):
    """Tâche en attente qui n'a pas démarré parce qu'une autre a arrêté la phase."""


@dataclasses.dataclass
class Issue:
    """Issue d'une tâche. `lancee` est faux pour une tâche que l'arrêt a empêchée de partir."""
    indice: int
    nom: str
    valeur: Any = None
    erreur: Optional[BaseException] = None
    lancee: bool = True
    duree_s: float = 0.0

    @property
    def ok(self) -> bool:
        return self.erreur is None


def premiere_erreur(issues: Sequence[Issue]) -> Optional[BaseException]:
    """Première erreur **réelle** dans l'ordre d'entrée (une `TacheNonLancee` n'en est pas une :
    c'est la conséquence d'une autre)."""
    for i in issues:
        if i.erreur is not None and not isinstance(i.erreur, TacheNonLancee):
            return i.erreur
    return None


def _arret_par_defaut() -> Tuple[Type[BaseException], ...]:
    from app.services import troncature
    return (troncature.SortieTronqueeError,)


class _Etat:
    def __init__(self, nom: str, arreter_sur: Tuple[Type[BaseException], ...],
                 en_ordre: Optional[Callable[[Issue], None]] = None):
        self.nom = nom
        self.arreter_sur = arreter_sur
        self.en_ordre = en_ordre
        self.connues: dict = {}
        self.prochain = 0
        self.arret: Optional[str] = None
        self.en_cours = 0
        self.concurrence_max = 0
        self.amorce_s = 0.0
        self.amorce_par = ""
        self.verrou = threading.Lock()

    def entrer(self) -> None:
        with self.verrou:
            self.en_cours += 1
            self.concurrence_max = max(self.concurrence_max, self.en_cours)

    def sortir(self) -> None:
        with self.verrou:
            self.en_cours -= 1

    def noter(self, issue: Issue) -> None:
        e = issue.erreur
        if e is None or isinstance(e, TacheNonLancee):
            return
        logger.error(f"[Parallèle:{self.nom}] tâche {issue.indice + 1} ({issue.nom}) en échec "
                     f"après {issue.duree_s:.1f} s : {type(e).__name__}: {e}")
        if isinstance(e, self.arreter_sur) and self.arret is None:
            self.arret = f"{issue.nom} : {type(e).__name__}"
            logger.error(f"[Parallèle:{self.nom}] arrêt : aucune tâche en attente ne démarre ({self.arret})")

    def livrer(self, issue: Issue) -> None:
        """Range l'issue, puis passe au consommateur toutes celles dont le préfixe est complet."""
        self.connues[issue.indice] = issue
        while self.prochain in self.connues:
            if self.en_ordre is not None:
                self.en_ordre(self.connues[self.prochain])
            self.prochain += 1

    def non_lancee(self, indice: int, nom: str) -> Issue:
        logger.info(f"[Parallèle:{self.nom}] tâche {indice + 1} ({nom}) non lancée : phase arrêtée ({self.arret})")
        return Issue(indice, nom, erreur=TacheNonLancee(f"{nom} non lancée : phase arrêtée par {self.arret}"),
                     lancee=False)

    def bilan(self, n: int, plafond_: int, amorce: Optional[str], debut: float) -> None:
        logger.info(f"[Parallèle:{self.nom}] {n} tâches, plafond {plafond_}"
                    f"{f', amorce libérée après {self.amorce_s:.1f} s ({self.amorce_par})' if amorce else ''}"
                    f", concurrence max {self.concurrence_max}, "
                    f"{time.monotonic() - debut:.1f} s{' — ARRÊTÉE' if self.arret else ''}")


def _noms(n: int, noms: Optional[Sequence[str]]) -> List[str]:
    if noms is not None and len(noms) != n:
        raise ValueError(f"{len(noms)} noms pour {n} tâches")
    return list(noms) if noms is not None else [f"tâche {i + 1}" for i in range(n)]


def _verifier_plafond(valeur: int) -> None:
    if not isinstance(valeur, int) or isinstance(valeur, bool) or valeur < 1:
        raise ValueError(f"plafond {valeur!r} : entier ≥ 1 attendu")


async def executer(
    taches: Sequence[Callable[[], Awaitable[Any]]],
    plafond_: int,
    *,
    nom: str,
    noms: Optional[Sequence[str]] = None,
    amorce: Optional[str] = None,
    arreter_sur: Optional[Tuple[Type[BaseException], ...]] = None,
    en_ordre: Optional[Callable[[Issue], None]] = None,
) -> List[Issue]:
    """Exécute des fabriques de coroutines sous `plafond_` ; rend une `Issue` par tâche, dans
    l'ordre d'entrée. L'annulation de l'appelant (`CancelledError`) n'est pas un échec de
    tâche : elle annule les tâches en cours et remonte."""
    _verifier_plafond(plafond_)
    _verifier_amorce(amorce)
    etat = _Etat(nom, arreter_sur if arreter_sur is not None else _arret_par_defaut(), en_ordre)
    libelles = _noms(len(taches), noms)
    debut = time.monotonic()

    async def une(i: int) -> Issue:
        if etat.arret is not None:
            issue = etat.non_lancee(i, libelles[i])
            etat.livrer(issue)
            return issue
        etat.entrer()
        t0 = time.monotonic()
        try:
            valeur = await taches[i]()
            issue = Issue(i, libelles[i], valeur=valeur, duree_s=time.monotonic() - t0)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # isolé : tracé, rendu dans l'issue
            issue = Issue(i, libelles[i], erreur=e, duree_s=time.monotonic() - t0)
        finally:
            etat.sortir()
        etat.noter(issue)
        etat.livrer(issue)  # dans la boucle asyncio : pas de concurrence avec les autres livraisons
        return issue

    if plafond_ == 1:
        # Série stricte : rien n'est créé, l'appel est le même qu'une boucle `for`.
        issues = [await une(i) for i in range(len(taches))]
        etat.bilan(len(taches), plafond_, None, debut)
        return issues

    amorcer = amorce is not None and len(taches) > 1
    semaphore = asyncio.Semaphore(plafond_)

    async def bornee(i: int) -> Issue:
        async with semaphore:
            return await une(i)

    futurs: List[asyncio.Future] = []
    attente: Optional[asyncio.Future] = None
    try:
        if amorcer:
            boucle = asyncio.get_running_loop()
            libere = asyncio.Event()

            def liberer() -> None:  # appelable depuis un autre fil (complete_sync)
                boucle.call_soon_threadsafe(libere.set)

            async def premiere() -> Issue:
                _LIBERER_AMORCE.set(liberer)  # contexte propre à cette tâche asyncio
                return await bornee(0)

            futurs.append(asyncio.ensure_future(premiere()))
            attente = asyncio.ensure_future(libere.wait())
            await asyncio.wait({futurs[0], attente}, return_when=asyncio.FIRST_COMPLETED)
            attente.cancel()
            etat.amorce_s = time.monotonic() - debut
            etat.amorce_par = "début de réponse" if libere.is_set() else "fin de la tâche"
            logger.info(f"[Parallèle:{nom}] amorce libérée après {etat.amorce_s:.1f} s ({etat.amorce_par})")
        futurs += [asyncio.ensure_future(bornee(i)) for i in range(1 if amorcer else 0, len(taches))]
        issues = list(await asyncio.gather(*futurs))
    except BaseException:
        for f in futurs + ([attente] if attente is not None else []):
            f.cancel()
        raise
    etat.bilan(len(taches), plafond_, amorce if amorcer else None, debut)
    return issues


def executer_fils(
    taches: Sequence[Callable[[], Any]],
    plafond_: int,
    *,
    nom: str,
    noms: Optional[Sequence[str]] = None,
    amorce: Optional[str] = None,
    arreter_sur: Optional[Tuple[Type[BaseException], ...]] = None,
    en_ordre: Optional[Callable[[Issue], None]] = None,
) -> List[Issue]:
    """Même contrat que `executer`, pour des fonctions bloquantes : au plafond 1, appelées dans le
    fil de l'appelant ; au-delà, un `ThreadPoolExecutor` de `plafond_` fils, chaque tâche dans une
    copie du contexte de l'appelant (avec amorce : la première d'abord, les autres à son début de
    réponse ou à sa fin)."""
    _verifier_plafond(plafond_)
    _verifier_amorce(amorce)
    etat = _Etat(nom, arreter_sur if arreter_sur is not None else _arret_par_defaut(), en_ordre)
    libelles = _noms(len(taches), noms)
    debut = time.monotonic()

    def une(i: int) -> Issue:  # livrée par l'appelant (fil de l'appelant)
        if etat.arret is not None:
            return etat.non_lancee(i, libelles[i])
        etat.entrer()
        t0 = time.monotonic()
        try:
            issue = Issue(i, libelles[i], valeur=taches[i](), duree_s=time.monotonic() - t0)
        except Exception as e:  # isolé : tracé, rendu dans l'issue
            issue = Issue(i, libelles[i], erreur=e, duree_s=time.monotonic() - t0)
        finally:
            etat.sortir()
        etat.noter(issue)
        return issue

    if plafond_ == 1:
        issues = []
        for i in range(len(taches)):
            issues.append(une(i))
            etat.livrer(issues[-1])
        etat.bilan(len(taches), plafond_, None, debut)
        return issues

    amorcer = amorce is not None and len(taches) > 1
    with ThreadPoolExecutor(max_workers=plafond_, thread_name_prefix=f"parallele-{nom}") as pool:
        futurs = []
        try:
            if amorcer:
                libere = threading.Event()
                fini = threading.Event()

                def premiere() -> Issue:
                    _LIBERER_AMORCE.set(libere.set)  # dans la copie de contexte de cette tâche
                    try:
                        return une(0)
                    finally:
                        fini.set()

                futurs.append(pool.submit(contextvars.copy_context().run, premiere))
                while not (libere.wait(0.05) or fini.is_set()):
                    pass
                etat.amorce_s = time.monotonic() - debut
                etat.amorce_par = "début de réponse" if libere.is_set() else "fin de la tâche"
                logger.info(f"[Parallèle:{nom}] amorce libérée après {etat.amorce_s:.1f} s ({etat.amorce_par})")
            futurs += [pool.submit(contextvars.copy_context().run, une, i)
                       for i in range(1 if amorcer else 0, len(taches))]
            for f in as_completed(futurs):
                etat.livrer(f.result())
        except BaseException:
            etat.arret = etat.arret or "consommateur en échec"
            for f in futurs:
                f.cancel()
            raise
        issues = [f.result() for f in futurs]
    etat.bilan(len(taches), plafond_, amorce if amorcer else None, debut)
    return issues
