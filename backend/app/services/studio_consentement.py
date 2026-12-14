"""Mission UI-S, S7 — consommation Opus et consentement complémentaire.

Lecture : le montant accepté au lancement (``opus_consents``), augmenté des
suppléments acceptés dans le fil (``opus_consent_complements``), face à la
consommation mesurée en ``credit_transactions`` (charges et réservations du
modèle Opus, comme ``consentement_opus_service.verifier_pour_appel``).

Alerte : vraie quand le prochain appel Opus ne tiendrait plus dans le plafond
(consommés + crédits d'un appel > plafond) — c'est exactement le moment où le
routeur basculerait sur Sonnet — ou dès 80 % du plafond consommé. Fausse après
une bascule choisie par le client, ou sans consentement accepté.

Crédits d'un appel : ceux que l'écran de lancement a présentés (hors réserve du juge), divisés
par ``PARTS_PAR_APPEL`` (7 : le nombre d'appels de Marcus que l'écran annonçait jusqu'au 14/12).
Depuis le 14/12 (soir), le montant présenté est mesuré par agent et l'écran n'annonce plus de
nombre d'appels ; la carte garde cette heuristique (1/7 du montant hors juge) pour ne pas changer
son comportement hors de la mission — ouvert, rapport packs-estimation §3. Supplément proposé :
deux appels (``APPELS_SUPPLEMENT``) — une révision d'architecture en patch en
fait souvent plus d'un (exécution 196 : quatre patchs). Décision prise seule,
notée au rapport.

Correctifs Vauclerc, lot E (08/12) : la pause est branchée (`pause_opus`) — c'est l'appel
qui attend la réponse, pas l'exécution. Pendant la pause, ``pause`` décrit la demande en
cours (marque ``pause_consentement_opus`` de l'exécution) et le supplément proposé couvre au
moins l'appel en attente : ``max(2 × crédits par appel, consommés + estimation − plafond)``.
Avant, il valait toujours 2 × crédits par appel, sans lien avec l'appel suivant réel.
"""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import func, inspect
from sqlalchemy.orm import Session

from app.models.consentement_opus import DECISION_ACCEPTE, ConsentementOpus
from app.models.consentement_opus_complement import (
    DECISION_BASCULE,
    DECISION_SUPPLEMENT,
    DECISIONS_COMPLEMENT,
    ConsentementOpusComplement,
)
from app.models.credit import (
    TRANSACTION_TYPE_CHARGE,
    TRANSACTION_TYPE_RESERVATION,
    CreditTransaction,
)
from app.services.consentement_opus_service import AGENT_JUGE
from app.services.llm_router_service import famille_modele

SEUIL_ALERTE = 0.8
#: Heuristique de la carte (voir l'en-tête) : crédits d'un appel = montant présenté hors juge / 7.
PARTS_PAR_APPEL = 7
APPELS_SUPPLEMENT = 2
TEXTE_VERSION_CARTE = "uis-s7-v1-20261205"


class ComplementRefuse(ValueError):
    """Complément impossible (pas de consentement accepté pour ce compte)."""


class ComplementsIndisponibles(RuntimeError):
    """La table des compléments n'existe pas dans cette base : dit, pas tu."""


MOTIF_SANS_TABLE = ("table opus_consent_complements absente : migration 030s_studio_complement_opus "
                    "non appliquée sur cette base")


_cache_presence: dict = {}


def table_complements_presente(bind) -> bool:
    """Vrai si la table existe dans la base de ``bind``. Mis en cache par moteur
    (``table_complements_presente.cache_clear()`` pour les tests) : appliquer la
    migration demande un redémarrage, comme toute migration."""
    moteur = getattr(bind, "engine", bind)
    cle = id(moteur)
    if cle not in _cache_presence:
        _cache_presence[cle] = inspect(moteur).has_table(ConsentementOpusComplement.__tablename__)
    return _cache_presence[cle]


table_complements_presente.cache_clear = _cache_presence.clear  # type: ignore[attr-defined]


def _consentement(db: Session, execution_id: int) -> Optional[ConsentementOpus]:
    return (db.query(ConsentementOpus)
            .filter(ConsentementOpus.execution_id == execution_id)
            .order_by(ConsentementOpus.id).first())


def _consommes(db: Session, execution_id: int, modele: str, agent_type: Optional[str] = None) -> int:
    q = (db.query(func.coalesce(func.sum(CreditTransaction.credits_consumed), 0))
         .filter(CreditTransaction.execution_id == execution_id,
                 CreditTransaction.model_used == modele,
                 CreditTransaction.transaction_type.in_(
                     (TRANSACTION_TYPE_CHARGE, TRANSACTION_TYPE_RESERVATION))))
    if agent_type is not None:
        q = q.filter(CreditTransaction.agent_type == agent_type)
    return int(q.scalar() or 0)


def _pause_en_cours(db: Session, execution_id: int) -> Optional[dict]:
    """Lot E : la pause du consentement Opus en cours (marque de l'exécution), ou None."""
    from app.models.execution import Execution
    from app.services.pause_opus import derniere_pause
    e = db.get(Execution, execution_id)
    m = derniere_pause(e) if e is not None else None
    if not m or m.get("etat") not in ("en_attente", "relance"):
        return None
    return {k: m.get(k) for k in ("etat", "depuis", "echeance", "relance_le", "agent",
                                  "estimation_appel", "plafond", "consommes", "manque")}


def lire_consommation(db: Session, execution_id: int) -> dict[str, Any]:
    c = _consentement(db, execution_id)
    if c is None:
        return {"execution_id": execution_id, "consentement": None, "complements": [],
                "plafond": 0, "consommes": 0, "reste": 0, "credits_par_appel": 0,
                "ratio": None, "alerte": False, "bascule_sonnet": False,
                "supplement_propose": 0, "seuil": SEUIL_ALERTE, "pause": None,
                "texte_version": TEXTE_VERSION_CARTE}
    disponibles = table_complements_presente(db.get_bind())
    complements = (db.query(ConsentementOpusComplement)
                   .filter(ConsentementOpusComplement.consentement_id == c.id)
                   .order_by(ConsentementOpusComplement.id).all()) if disponibles else []
    accepte = c.decision == DECISION_ACCEPTE
    plafond = (int(c.credits_estimes) if accepte else 0) + sum(
        x.credits_supplementaires for x in complements if x.decision == DECISION_SUPPLEMENT)
    bascule = bool(complements) and complements[-1].decision == DECISION_BASCULE
    consommes = _consommes(db, execution_id, c.model_name)
    # 14/12/2026 : réserve du juge de qualité comprise dans le montant accepté. Les autres appels
    # Opus tiennent dans `plafond − max(réserve, consommé par le juge)` (verifier_pour_appel) :
    # alerte, supplément et pause se calculent sur cette part, pas sur le total.
    reserve = int(getattr(c, "credits_reserve_juge", 0) or 0) if accepte else 0
    juge = _consommes(db, execution_id, c.model_name, agent_type=AGENT_JUGE)
    retenu_juge = max(reserve, juge)
    plafond_autres = max(0, plafond - retenu_juge)
    consommes_autres = consommes - juge
    par_appel = (int(c.credits_presentes) - reserve) // PARTS_PAR_APPEL
    ratio = (consommes_autres / plafond_autres) if plafond_autres else None
    alerte = bool(accepte and not bascule and plafond_autres and (
        consommes_autres + par_appel > plafond_autres or (ratio is not None and ratio >= SEUIL_ALERTE)))
    pause = _pause_en_cours(db, execution_id)
    supplement = par_appel * APPELS_SUPPLEMENT
    if pause is not None:
        alerte = True
        supplement = max(supplement, consommes_autres + int(pause.get("estimation_appel") or 0)
                         - plafond_autres)
    return {
        "execution_id": execution_id,
        "consentement": {"decision": c.decision, "modele": c.model_name,
                         "famille": famille_modele(c.model_name),
                         "credits_acceptes": int(c.credits_estimes),
                         "credits_reserve_juge": reserve,
                         "credits_presentes": int(c.credits_presentes),
                         "texte_version": c.texte_version,
                         "at": c.created_at.isoformat() if c.created_at else None},
        "complements": None if not disponibles else [{"decision": x.decision,
                         "credits_supplementaires": x.credits_supplementaires,
                         "consommes_au_moment": x.consommes_au_moment,
                         "plafond_avant": x.plafond_avant,
                         "at": x.created_at.isoformat() if x.created_at else None}
                        for x in complements],
        "complements_indisponibles": None if disponibles else MOTIF_SANS_TABLE,
        "plafond": plafond,
        "consommes": consommes,
        "reste": max(plafond - consommes, 0),
        # 14/12/2026 : part réservée au juge de qualité (max de la réserve et de sa consommation)
        # et part des autres appels Opus, celle que le routeur leur applique.
        "reserve_juge": retenu_juge,
        "plafond_autres": plafond_autres,
        "consommes_autres": consommes_autres,
        "credits_par_appel": par_appel,
        "ratio": round(ratio, 4) if ratio is not None else None,
        "alerte": alerte,
        "bascule_sonnet": bascule,
        "supplement_propose": supplement,
        "pause": pause,
        "seuil": SEUIL_ALERTE,
        "texte_version": TEXTE_VERSION_CARTE,
    }


def enregistrer_complement(db: Session, user_id: int, execution_id: int, decision: str,
                           credits_supplementaires: int,
                           texte_version: str) -> ConsentementOpusComplement:
    """Trace la décision (avec commit). Valeur inconnue : refusée, pas devinée."""
    if decision not in DECISIONS_COMPLEMENT:
        raise ValueError(f"décision inconnue {decision!r} : attendu {DECISIONS_COMPLEMENT}")
    if decision == DECISION_SUPPLEMENT and credits_supplementaires <= 0:
        raise ValueError("un supplément accepté porte un montant positif")
    if decision == DECISION_BASCULE and credits_supplementaires != 0:
        raise ValueError("une bascule sur Sonnet ne porte aucun montant")
    if not table_complements_presente(db.get_bind()):
        raise ComplementsIndisponibles(MOTIF_SANS_TABLE)
    c = _consentement(db, execution_id)
    if c is None or c.decision != DECISION_ACCEPTE:
        raise ComplementRefuse("aucun consentement Opus accepté pour cette exécution")
    if c.user_id != user_id:
        raise ComplementRefuse("consentement donné par un autre compte")
    etat = lire_consommation(db, execution_id)
    ligne = ConsentementOpusComplement(
        consentement_id=c.id, user_id=user_id, execution_id=execution_id,
        decision=decision, credits_supplementaires=credits_supplementaires,
        consommes_au_moment=etat["consommes"], plafond_avant=etat["plafond"],
        texte_version=texte_version)
    db.add(ligne)
    db.commit()
    db.refresh(ligne)
    return ligne
