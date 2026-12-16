"""Correctifs Vauclerc — lot E : pause réelle de l'appel sur le consentement Opus.

Constat (lu, rapport de nuit, section E) : au plafond du montant Opus accepté, le routeur
basculait aussitôt sur Sonnet ; la carte du fil s'allumait, mais la réponse du client arrivait
après coup. `studio_consentement` le disait : « la mise en pause … non branchée ».

Décisions de Sam (08/12, 7 h 47) : attente de 15 min, relance par le FIL SEUL (pas d'e-mail),
15 min encore, puis Sonnet par défaut avec le motif « sans réponse du client ».

Option retenue, la plus légère qui reste visible (motivée au rapport) : c'est l'APPEL qui est en
pause, pas l'exécution (aucun nouvel état dans la machine à 24 états, aucune migration) :
- une carte dans le fil de Sophie (`alerte_execution`, `context_summary.type =
  pause_consentement_opus`, étapes `demande`, `relance`, `sans_reponse`) ;
- une marque sur l'exécution (`executions.degraded`, motif ``pause_consentement_opus``, état
  ``en_attente`` / ``relance`` / ``levee`` et son issue), rendue par la progression et par
  ``/api/studio/executions/{id}/consommation-opus`` (champ ``pause``), qui propose alors un
  supplément couvrant l'appel en attente.

Où la pause est permise : seulement dans un agent lancé par l'orchestrateur (jeton
d'annulation posé, thread d'agent). Hors agent (route HTTP, script), le comportement d'avant
reste — repli immédiat — et le journal le dit. Le chat ne passe jamais ici (G1).

Second temps du consentement (décision de Sam du 15/12/2026) : le premier appel Opus d'Emma ou de
Marcus d'un consentement en deux temps attend ici aussi (code ``second_temps`` de
``verifier_pour_appel``) ; la marque porte ``objet = 'second_temps'`` et la proposition (UC, parts,
réserve du juge, montant), le fil dit la proposition. Attente, relance et repli sont les mêmes.
Une pause sans réponse n'empêche une nouvelle pause que pour le même objet.

Ce qui interrompt la pause : la réponse du client (supplément ou bascule, lue dans
``opus_consent_complements``), le jeton annulé (délai, job annulé), une demande d'annulation
de l'exécution (``cancel_requested_at``), ou la fin des deux attentes. Une pause qui ne tient
pas dans ce qui reste du job ARQ n'est pas commencée : le repli est immédiat, et dit.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from app.services import annulation

logger = logging.getLogger(__name__)

MOTIF_PAUSE = "pause_consentement_opus"
#: Objet de la pause : le plafond accepté atteint (lot E), ou le second temps du consentement.
OBJET_PLAFOND = "plafond"
OBJET_SECOND_TEMPS = "second_temps"
ISSUE_SUPPLEMENT = "supplement"
ISSUE_BASCULE = "bascule"
ISSUE_SANS_REPONSE = "sans_reponse"
ISSUE_IMPOSSIBLE = "impossible"
ISSUE_ANNULEE = "annulee"

#: Décision de Sam du 08/12 : 15 min, relance, 15 min.
ATTENTE_DEFAUT_S = 900.0
RELANCE_DEFAUT_S = 900.0
SONDAGE_DEFAUT_S = 5.0
#: Temps laissé au reste du job après la pause (phases suivantes). Choix pris seul (rapport).
MARGE_JOB_DEFAUT_S = 900.0


@dataclass(frozen=True)
class Reglages:
    attente_s: float
    relance_s: float
    sondage_s: float
    marge_job_s: float

    @property
    def duree_max_s(self) -> float:
        return self.attente_s + self.relance_s + 2 * self.sondage_s


def _duree(nom: str, defaut: float, strictement_positive: bool = False) -> float:
    brut = (os.environ.get(nom) or "").strip()
    if not brut:
        return defaut
    try:
        v = float(brut)
    except ValueError:
        v = float("nan")
    if not (v > 0 if strictement_positive else v >= 0):   # nan échoue aussi
        raise ValueError(f"{nom} illisible : {brut!r} (attendu : un nombre de secondes "
                         f"{'> 0' if strictement_positive else '≥ 0'})")
    return v


def reglages() -> Reglages:
    """Lus à chaque pause (une valeur illisible est refusée, jamais devinée)."""
    return Reglages(
        attente_s=_duree("DH_OPUS_PAUSE_ATTENTE_S", ATTENTE_DEFAUT_S),
        relance_s=_duree("DH_OPUS_PAUSE_RELANCE_S", RELANCE_DEFAUT_S),
        sondage_s=_duree("DH_OPUS_PAUSE_SONDAGE_S", SONDAGE_DEFAUT_S, strictement_positive=True),
        marge_job_s=_duree("DH_OPUS_PAUSE_MARGE_JOB_S", MARGE_JOB_DEFAUT_S),
    )


def pause_possible() -> bool:
    """Vrai dans un agent de l'orchestrateur : jeton d'annulation posé, et hors du thread
    principal (celui de la boucle du serveur ou du worker, qu'une pause bloquerait)."""
    return (annulation.courant() is not None
            and threading.current_thread() is not threading.main_thread())


# Une seule pause à la fois par exécution, dans ce processus (le worker ARQ exécute toute
# l'exécution) : un autre appel Opus de la même exécution attend qu'elle se termine, puis
# revérifie. Évite de demander deux fois, et de servir Opus à un lot pendant qu'un autre attend.
_verrous: Dict[int, threading.Lock] = {}
_verrous_garde = threading.Lock()


def _verrou(execution_id: int) -> threading.Lock:
    with _verrous_garde:
        return _verrous.setdefault(int(execution_id), threading.Lock())


def attendre_pause_en_cours(execution_id: Optional[int]) -> None:
    """Si une pause est ouverte pour cette exécution, attendre qu'elle se termine."""
    if not execution_id or not pause_possible():
        return
    v = _verrou(execution_id)
    jeton = annulation.courant()
    while not v.acquire(timeout=0.5):
        annulation.verifier()
    v.release()
    if jeton is not None and jeton.annule:
        annulation.verifier()


# ── Marque et fil ──────────────────────────────────────────────────────────────

def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def derniere_pause(execution: Any, objet: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """La dernière pause de l'exécution (de cet objet si donné ; une marque d'avant le 15/12 n'a pas
    d'objet : c'est une pause au plafond)."""
    marques = [m for m in (execution.degraded or []) if isinstance(m, dict) and m.get("motif") == MOTIF_PAUSE
               and (objet is None or m.get("objet", OBJET_PLAFOND) == objet)]
    return marques[-1] if marques else None


def _ecrire_marque(db, execution_id: int, ident: str, **champs) -> None:
    from sqlalchemy.orm.attributes import flag_modified
    from app.models.execution import Execution
    execution = db.get(Execution, execution_id)
    db.refresh(execution, ["degraded"])
    marques = list(execution.degraded or [])
    for m in marques:
        if m.get("motif") == MOTIF_PAUSE and m.get("id") == ident:
            m.update(champs)
            break
    else:
        marques.append({"motif": MOTIF_PAUSE, "id": ident, **champs})
    execution.degraded = marques
    flag_modified(execution, "degraded")


def _ecrire_fil(db, execution, etape: str, texte: str, meta: Dict[str, Any]) -> None:
    from app.models.project_conversation import ProjectConversation
    from app.services.agents_registry import try_resolve_agent_id
    db.add(ProjectConversation(
        project_id=execution.project_id, execution_id=execution.id,
        agent_id=try_resolve_agent_id("sophie") or "sophie", role="alerte_execution", message=texte,
        context_summary=json.dumps({"type": MOTIF_PAUSE, "etape": etape, **meta}, ensure_ascii=False)))


def _minutes(s: float) -> str:
    return f"{s / 60:.0f} min" if s >= 60 else f"{s:.0f} s"


# ── La pause ───────────────────────────────────────────────────────────────────

def _nouvelles_decisions(db, consentement_id: int, apres_id: int):
    from app.models.consentement_opus_complement import ConsentementOpusComplement
    return (db.query(ConsentementOpusComplement)
            .filter(ConsentementOpusComplement.consentement_id == consentement_id,
                    ConsentementOpusComplement.id > apres_id)
            .order_by(ConsentementOpusComplement.id).all())


def _reponse_second_temps(db, consentement_id: int) -> Optional[str]:
    from app.models.consentement_opus_complement import OBJET_SECOND_TEMPS as LIGNE_SECOND_TEMPS
    from app.models.consentement_opus_complement import ConsentementOpusComplement
    ligne = (db.query(ConsentementOpusComplement)
             .filter(ConsentementOpusComplement.consentement_id == consentement_id,
                     ConsentementOpusComplement.objet == LIGNE_SECOND_TEMPS).first())
    return ligne.decision if ligne is not None else None


def _annulee(db, execution_id: int) -> Optional[str]:
    from app.models.execution import Execution
    jeton = annulation.courant()
    if jeton is not None and jeton.annule:
        return jeton.motif or "agent annulé"
    db.expire_all()
    e = db.get(Execution, execution_id)
    if e is not None and e.cancel_requested_at is not None:
        return f"annulation de l'exécution demandée le {e.cancel_requested_at.isoformat()}"
    return None


def _noms(agents) -> str:
    noms = [str(a)[:1].upper() + str(a)[1:] if str(a) in ("emma", "marcus", "sophie", "olivia") else str(a)
            for a in agents or []]
    return noms[0] if len(noms) == 1 else (", ".join(noms[:-1]) + " et " + noms[-1] if noms else "")


#: Prénom de l'agent dont l'appel attend le second temps (``agent_type`` → prénom affiché).
PRENOMS = {"research_analyst": "Emma", "emma": "Emma", "architect": "Marcus",
           "solution_architect": "Marcus", "marcus": "Marcus", "pm": "Sophie", "ba": "Olivia"}


def _nb(n: int) -> str:
    """Nombre avec séparateur de milliers (espace fine insécable, comme le frontend fr-FR)."""
    return f"{int(n):,}".replace(",", "\u202f")


def _de(nom: str) -> str:
    return f"d’{nom}" if nom[:1] in "AEIOUÉaeioué" else f"de {nom}"


def _textes_second_temps(p: Dict[str, Any], agent: Optional[str], r: Reglages) -> Dict[str, str]:
    """Textes du fil pour le second temps (``p`` : ``SecondTemps.as_dict()``)."""
    ids = list(p.get("agents") or [])
    agents = _noms(ids)
    reserve = int(p.get("credits_reserve_juge") or 0)
    qui = PRENOMS.get(str(agent), "l’agent")
    par_uc = round(p["credits_agents"] / p["uc"]) if p.get("uc") else 0
    parts = ", ".join(f"{_noms([a])} {_nb(v)}" for a, v in (p.get("parts_agents") or {}).items())
    detail = (f"{parts}, environ {par_uc} crédits par cas d’usage" if len(ids) > 1
              else f"environ {par_uc} crédits par cas d’usage")
    corps = (f"{agents} {'seraient servis' if len(ids) > 1 else 'serait servi'} par Opus pour "
             f"{_nb(p['credits_agents'])} crédits au plus ({detail})" if ids else "")
    juge = (f"{' ; ' if corps else ''}{_nb(reserve)} crédits sont réservés à la relecture du SDS par le juge "
            f"de qualité, qui juge toujours avec Opus" if reserve else "")
    concernes = [*ids, *(["le juge de qualité"] if reserve else [])]
    return {
        "demande": (
            f"Olivia a rédigé {p['uc']} cas d’usage. Voici la suite, que vous avez acceptée dans son principe "
            f"au lancement : {corps}{juge}. Total : {_nb(p['credits'])} crédits au plus, pour cette exécution. "
            f"L’appel {_de(qui)} attend votre réponse : Opus pour la suite, ou Sonnet"
            + (f" ({_nb(p.get('credits_repli', 0))} crédits au plus pour {agents})" if ids else "")
            + f". Sans réponse dans {_minutes(r.attente_s)}, je vous relance ici ; puis, "
            f"{_minutes(r.relance_s)} plus tard, la suite passe sur Sonnet."),
        "relance": (
            f"Relance : l’appel {_de(qui)} attend toujours votre réponse sur la suite "
            f"({_nb(p['credits'])} crédits sur Opus, ou Sonnet). Sans réponse dans {_minutes(r.relance_s)}, "
            f"la suite passe sur Sonnet."),
        "sans_reponse": (
            f"Sans réponse de votre part, {_noms(concernes) or 'la suite'} "
            f"{'passent' if len(concernes) > 1 else 'passe'} sur Sonnet. "
            f"Vous pouvez encore accepter la suite sur Opus dans le fil pour les appels suivants."),
    }


def textes_plafond(etat: Dict[str, Any], agent: Optional[str], estimation_appel: int, manque: int,
                   r: Reglages) -> Dict[str, str]:
    """Textes du fil pour une pause au plafond. Mission WBS reprise (16/12/2026) : l'agent est nommé
    par son prénom (:data:`PRENOMS`) ; sur l'exécution 200, le fil disait « l'appel suivant de ba ».
    Un ``agent_type`` sans prénom reste tel quel (rien n'est deviné) ; aucun agent : « l’agent »."""
    qui = PRENOMS.get(str(agent), str(agent)) if agent else "l’agent"
    return {
        "demande": (
            f"Le montant Opus accepté est atteint ({etat['consommes']} crédits consommés sur "
            f"{etat['plafond']}) ; l'appel suivant {_de(qui)} est estimé à "
            f"{estimation_appel} crédits. Il attend votre réponse : un supplément d'au moins "
            f"{manque} crédits, ou la suite sur Sonnet. Sans réponse dans "
            f"{_minutes(r.attente_s)}, je vous relance ici ; puis, {_minutes(r.relance_s)} plus "
            f"tard, la suite passe sur Sonnet."),
        "relance": (
            f"Relance : l'appel {_de(qui)} attend toujours votre réponse "
            f"(supplément d'au moins {manque} crédits, ou Sonnet). Sans réponse dans "
            f"{_minutes(r.relance_s)}, la suite passe sur Sonnet."),
        "sans_reponse": (
            f"Sans réponse de votre part, l'appel {_de(qui)} et la suite passent "
            f"sur Sonnet. Vous pouvez encore accepter un supplément dans le fil pour les "
            f"appels suivants."),
    }


def attendre_decision(execution_id: int, user_id: Optional[int], agent: Optional[str],
                      estimation_appel: int, modele: str,
                      proposition: Optional[Dict[str, Any]] = None) -> Tuple[str, str]:
    """Met l'appel en pause jusqu'à la réponse du client. Rend ``(issue, détail)`` :

    - ``supplement`` / ``bascule`` : le client a répondu dans le fil ;
    - ``sans_reponse`` : rien après l'attente, la relance et la seconde attente ;
    - ``impossible`` : pause non commencée (table des compléments absente, job trop proche de
      sa fin, ou pause précédente restée sans réponse), le détail dit pourquoi.

    ``proposition`` (second temps, ``SecondTemps.as_dict()``) : la pause propose le second temps
    du consentement au lieu d'un supplément ; sinon, pause au plafond (lot E).

    Lève :class:`annulation.AppelAnnuleError` si l'agent ou l'exécution est annulé pendant la
    pause. À n'appeler que si :func:`pause_possible`.
    """
    from app.database import SessionLocal
    from app.models.execution import Execution
    from app.services.studio_consentement import (
        MOTIF_SANS_TABLE, _consentement, lire_consommation, table_complements_presente)

    r = reglages()
    jeton = annulation.courant()
    with _verrou(execution_id):
        db = SessionLocal()
        try:
            if not table_complements_presente(db.get_bind()):
                return ISSUE_IMPOSSIBLE, f"pause impossible : {MOTIF_SANS_TABLE}"
            consentement = _consentement(db, execution_id)
            execution = db.get(Execution, execution_id)
            dernier = max([x.id for x in _nouvelles_decisions(db, consentement.id, 0)] + [0])
            objet = OBJET_SECOND_TEMPS if proposition is not None else OBJET_PLAFOND
            if proposition is not None:
                # Deux appels (lots d'Emma en parallèle) peuvent attendre le second temps : celui qui
                # obtient le verrou après une réponse ne repropose pas, il la reprend.
                deja = _reponse_second_temps(db, consentement.id)
                if deja is not None:
                    return (ISSUE_BASCULE if deja == "bascule_sonnet" else ISSUE_SUPPLEMENT,
                            f"second temps déjà répondu dans le fil : {deja}")
            precedente = derniere_pause(execution, objet)
            if precedente and precedente.get("issue") == ISSUE_SANS_REPONSE \
                    and dernier <= int(precedente.get("dernier_complement_id") or 0):
                return ISSUE_SANS_REPONSE, (
                    f"sans réponse du client à la demande du {precedente.get('depuis')} "
                    f"(relancée dans le fil) : pas de nouvelle pause")
            echeance = annulation.echeance_job()
            if echeance is None:
                logger.warning("[PAUSE-OPUS] execution=%s : échéance du job inconnue (exécution hors "
                               "ARQ) — la pause n'est bornée que par ses deux attentes", execution_id)
            else:
                reste = echeance - time.monotonic() - r.marge_job_s
                if reste < r.attente_s + r.relance_s:
                    return ISSUE_IMPOSSIBLE, (
                        f"pause impossible : le job s'arrête dans {max(0, echeance - time.monotonic()):.0f} s, "
                        f"moins que l'attente ({_minutes(r.attente_s)} + {_minutes(r.relance_s)}) "
                        f"et la marge ({_minutes(r.marge_job_s)})")

            etat = lire_consommation(db, execution_id)
            # 14/12/2026 : l'appel en pause n'est pas le juge (hors agent, pas de pause) : il tient
            # dans la part des autres appels, réserve du juge exclue (verifier_pour_appel).
            if proposition is not None:
                manque = int(proposition["credits"])
            else:
                manque = max(0, etat.get("consommes_autres", etat["consommes"]) + estimation_appel
                             - etat.get("plafond_autres", etat["plafond"]))
            ident = uuid.uuid4().hex[:12]
            debut = _maintenant()
            besoin = {"agent": agent, "modele": modele, "estimation_appel": estimation_appel,
                      "plafond": etat["plafond"], "consommes": etat["consommes"], "manque": manque,
                      "objet": objet}
            if proposition is not None:
                besoin["proposition"] = proposition
                textes = _textes_second_temps(proposition, agent, r)
            else:
                textes = textes_plafond(etat, agent, estimation_appel, manque, r)
            _ecrire_marque(db, execution_id, ident, etat="en_attente", depuis=debut.isoformat(),
                           echeance=(debut + timedelta(seconds=r.attente_s)).isoformat(),
                           relance_prevue=(debut + timedelta(seconds=r.attente_s)).isoformat(),
                           **besoin)
            _ecrire_fil(db, execution, "demande", textes["demande"], {"pause": ident, **besoin})
            db.commit()
            logger.warning("[PAUSE-OPUS] execution=%s agent=%s : appel en pause (manque %s crédits)",
                           execution_id, agent, manque)

            issue, detail = ISSUE_ANNULEE, ""
            if jeton is not None:
                jeton.debut_pause()
            try:
                for etape, duree in (("attente", r.attente_s), ("relance", r.relance_s)):
                    if etape == "relance":
                        _ecrire_marque(db, execution_id, ident, etat="relance",
                                       relance_le=_maintenant().isoformat(),
                                       echeance=(_maintenant() + timedelta(seconds=r.relance_s)).isoformat())
                        _ecrire_fil(db, execution, "relance", textes["relance"],
                                    {"pause": ident, "objet": objet})
                        db.commit()
                        logger.warning("[PAUSE-OPUS] execution=%s : relance dans le fil", execution_id)
                    fin = time.monotonic() + duree
                    while True:
                        motif_annulation = _annulee(db, execution_id)
                        if motif_annulation:
                            detail = motif_annulation
                            raise annulation.AppelAnnuleError(
                                f"appel LLM non émis : pause du consentement Opus interrompue ({detail})")
                        decisions = _nouvelles_decisions(db, consentement.id, dernier)
                        if decisions:
                            d = decisions[-1]
                            dernier = d.id
                            issue = ISSUE_BASCULE if d.decision == "bascule_sonnet" else ISSUE_SUPPLEMENT
                            detail = (f"réponse du client dans le fil : {d.decision}"
                                      + (f" ({d.credits_supplementaires} crédits)"
                                         if issue == ISSUE_SUPPLEMENT else ""))
                            return issue, detail
                        reste = fin - time.monotonic()
                        if reste <= 0:
                            break
                        if jeton is not None:
                            jeton.attendre(min(r.sondage_s, reste))
                        else:
                            time.sleep(min(r.sondage_s, reste))
                issue = ISSUE_SANS_REPONSE
                detail = (f"sans réponse du client après {_minutes(r.attente_s)} et une relance dans "
                          f"le fil, puis {_minutes(r.relance_s)}")
                _ecrire_fil(db, execution, "sans_reponse", textes["sans_reponse"],
                            {"pause": ident, "objet": objet})
                db.commit()
                return issue, detail
            finally:
                if jeton is not None:
                    jeton.fin_pause()
                try:
                    db.rollback()
                    _ecrire_marque(db, execution_id, ident, etat="levee", issue=issue, detail=detail,
                                   levee_le=_maintenant().isoformat(), dernier_complement_id=dernier)
                    db.commit()
                except Exception as e:  # la marque reste « en attente » : on le dit
                    db.rollback()
                    logger.error("[PAUSE-OPUS] execution=%s : fin de pause non écrite (%s)", execution_id, e)
                logger.warning("[PAUSE-OPUS] execution=%s : fin de pause — %s %s", execution_id, issue, detail)
        finally:
            db.close()
