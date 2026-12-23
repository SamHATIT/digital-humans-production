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

Second temps (décision de Sam du 15/12/2026) : pour un consentement en deux temps, ``second_temps``
dit où en est la suite — ``attendu`` (Olivia n'a pas fini), ``propose`` (proposée dans le fil par la
pause du premier appel d'Emma ou de Marcus : montant, UC, parts, réserve du juge), ``accepte`` ou
``refuse``. Proposée et sans réponse, la carte la présente (``supplement_propose`` = son montant,
``texte_version`` = celle du second temps) ; la réponse est enregistrée comme ligne ``second_temps``.
"""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.models.consentement_opus import DECISION_ACCEPTE, ConsentementOpus
from app.models.consentement_opus_complement import (
    DECISION_BASCULE,
    DECISION_SUPPLEMENT,
    DECISIONS_COMPLEMENT,
    OBJET_SECOND_TEMPS,
    OBJET_SUPPLEMENT,
    ConsentementOpusComplement,
)
from app.services.consentement_opus_service import (
    AGENT_JUGE,
    TEXTE_VERSION_SECOND_TEMPS,
    lire_complements,
)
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
    """Crédits retenus contre le montant accepté : même compte que le routeur
    (``consentement_opus_service.debits_retenus`` — appels en vol à leur coût probable, mission
    WBS reprise du 16/12/2026), pour que carte, pause et décision disent le même chiffre."""
    from app.services.consentement_opus_service import debits_retenus
    debits = debits_retenus(db, execution_id, modele)
    if agent_type is not None:
        return int(debits.get(agent_type, 0))
    return int(sum(debits.values()))


def _pause_en_cours(db: Session, execution_id: int) -> Optional[dict]:
    """Lot E : la pause du consentement Opus en cours (marque de l'exécution), ou None."""
    from app.models.execution import Execution
    from app.services.pause_opus import derniere_pause
    e = db.get(Execution, execution_id)
    m = derniere_pause(e) if e is not None else None
    if not m or m.get("etat") not in ("en_attente", "relance"):
        return None
    return {k: m.get(k) for k in ("etat", "depuis", "echeance", "relance_le", "agent",
                                  "estimation_appel", "plafond", "consommes", "manque", "objet")}


def etat_second_temps(db: Session, c: ConsentementOpus) -> Optional[dict[str, Any]]:
    """Où en est le second temps d'un consentement en deux temps accepté (None sinon) :
    ``attendu``, ``propose`` (avec la proposition faite dans le fil), ``accepte`` ou ``refuse``."""
    from app.models.execution import Execution
    from app.services.pause_opus import OBJET_SECOND_TEMPS as PAUSE_SECOND_TEMPS, derniere_pause
    if not getattr(c, "deux_temps", False) or c.decision != DECISION_ACCEPTE:
        return None
    ligne = None
    if table_complements_presente(db.get_bind()):
        ligne = (db.query(ConsentementOpusComplement)
                 .filter(ConsentementOpusComplement.consentement_id == c.id,
                         ConsentementOpusComplement.objet == OBJET_SECOND_TEMPS).first())
    if ligne is not None:
        accepte = ligne.decision == DECISION_SUPPLEMENT
        return {"statut": "accepte" if accepte else "refuse", "uc": ligne.uc,
                "credits": ligne.credits_supplementaires, "credits_reserve_juge": ligne.credits_reserve_juge,
                "proposition": None, "texte_version": ligne.texte_version,
                "at": ligne.created_at.isoformat() if ligne.created_at else None}
    e = db.get(Execution, c.execution_id)
    m = derniere_pause(e, PAUSE_SECOND_TEMPS) if e is not None else None
    if m is None or not m.get("proposition"):
        return {"statut": "attendu", "proposition": None}
    return {"statut": "propose", "proposition": m["proposition"],
            "texte_version": TEXTE_VERSION_SECOND_TEMPS}


#: Mission porte des cas d'usage (20/12/2026, §0.5) : checkpoint à partir duquel un agent du SDS a
#: fini (il ne basculerait plus). Le juge relit le SDS écrit : fini à l'export.
FINI_A = {"sophie": "phase1_pm", "olivia": "phase2_ba", "emma": "phase2_5_emma", "marcus": "phase3_wbs",
          "juge": "phase6_export"}


def agents_bascule(db: Session, c: ConsentementOpus) -> list[str]:
    """Les agents qui passeraient sur Sonnet si le client choisit « la suite sur Sonnet » à la carte,
    dans l'ordre du parcours : ceux que le palier sert sur le modèle du consentement et qui n'ont pas
    fini, plus le juge de qualité s'il juge avec ce modèle (porte de qualité active).

    Constat du 20/12 (exécution 202) : la bascule choisie pendant Olivia a fait passer Olivia, Emma et
    Marcus sur Sonnet — et le second temps n'a pas été proposé — sans que la carte le dise. Un agent
    déjà sur Sonnet (second temps refusé) n'est pas nommé. Le routage illisible lève (pas de liste
    devinée)."""
    from app.models.execution import Execution
    from app.models.user import User
    from app.services import consentement_opus_service as cos
    from app.services import porte_qualite_sds
    from app.services.llm_router_service import get_llm_router
    from app.services.pm_orchestrator_service_v2 import ORDRE_CHECKPOINTS
    router = get_llm_router()
    user = db.get(User, c.user_id)
    r = cos._routage_opt_in(db, (user.subscription_tier if user else None) or "free", router)
    agents = [a for a in (r.agents if r and r.tarif.model_name == c.model_name else [])]
    juge = (porte_qualite_sds.active()
            and router._get_model_id(porte_qualite_sds.fournisseur_du_juge(router)) == c.model_name)
    if juge:
        agents.append("juge")
    etat = lire_complements(db, c.id)
    if getattr(c, "deux_temps", False) and etat.second_temps == DECISION_BASCULE:
        agents = [a for a in agents if a not in ("emma", "marcus", "juge")]
    e = db.get(Execution, c.execution_id)
    point = e.last_completed_phase if e is not None else None
    rang = ORDRE_CHECKPOINTS.index(point) if point in ORDRE_CHECKPOINTS else -1
    return [a for a in agents if ORDRE_CHECKPOINTS.index(FINI_A[a]) > rang]


def _premier_temps_fini(db: Session, c: ConsentementOpus) -> bool:
    """Sophie et Olivia ont fini (checkpoint d'Olivia atteint) : les appels Opus suivants de l'exécution
    relèvent du second temps."""
    from app.models.execution import Execution
    from app.services.pm_orchestrator_service_v2 import ORDRE_CHECKPOINTS
    e = db.get(Execution, c.execution_id)
    point = e.last_completed_phase if e is not None else None
    if point not in ORDRE_CHECKPOINTS:
        return False
    return ORDRE_CHECKPOINTS.index(point) >= ORDRE_CHECKPOINTS.index(FINI_A["olivia"])


def lire_consommation(db: Session, execution_id: int) -> dict[str, Any]:
    c = _consentement(db, execution_id)
    if c is None:
        return {"execution_id": execution_id, "consentement": None, "complements": [],
                "plafond": 0, "consommes": 0, "reste": 0, "credits_par_appel": 0,
                "ratio": None, "alerte": False, "bascule_sonnet": False,
                "supplement_propose": 0, "seuil": SEUIL_ALERTE, "pause": None,
                "second_temps": None, "texte_version": TEXTE_VERSION_CARTE}
    disponibles = table_complements_presente(db.get_bind())
    complements = (db.query(ConsentementOpusComplement)
                   .filter(ConsentementOpusComplement.consentement_id == c.id)
                   .order_by(ConsentementOpusComplement.id).all()) if disponibles else []
    accepte = c.decision == DECISION_ACCEPTE
    plafond = (int(c.credits_estimes) if accepte else 0) + sum(
        x.credits_supplementaires for x in complements if x.decision == DECISION_SUPPLEMENT)
    # Une ligne du second temps ne vaut pas bascule de la carte (verifier_pour_appel).
    bascule = lire_complements(db, c.id).bascule
    consommes = _consommes(db, execution_id, c.model_name)
    second = etat_second_temps(db, c)
    second_accepte = second is not None and second["statut"] == "accepte"
    # 14/12/2026 : réserve du juge de qualité comprise dans le montant accepté. Les autres appels
    # Opus tiennent dans `plafond − max(réserve, consommé par le juge)` (verifier_pour_appel) :
    # alerte, supplément et pause se calculent sur cette part, pas sur le total. 15/12 : en deux
    # temps, la réserve vient du second temps.
    reserve = (int(getattr(c, "credits_reserve_juge", 0) or 0)
               + (int(second["credits_reserve_juge"]) if second_accepte else 0)) if accepte else 0
    juge = _consommes(db, execution_id, c.model_name, agent_type=AGENT_JUGE)
    retenu_juge = max(reserve, juge)
    plafond_autres = max(0, plafond - retenu_juge)
    consommes_autres = consommes - juge
    presentes = int(c.credits_presentes) + (int(second["credits"]) if second_accepte else 0)
    par_appel = (presentes - reserve) // PARTS_PAR_APPEL
    ratio = (consommes_autres / plafond_autres) if plafond_autres else None
    # 23/12/2026 (exécution 203) : en deux temps, une fois Sophie et Olivia finies, les appels Opus suivants
    # attendent le second temps (proposé à la porte des cas d'usage) : l'alerte d'anticipation (80 % du
    # montant) n'a plus d'objet et faisait accepter un supplément inutile (400 à 1 178 / 1 403). Une vraie
    # pause au plafond et le second temps proposé allument toujours la carte (ci-dessous).
    attente_second_temps = (second is not None and second["statut"] in ("attendu", "propose")
                            and _premier_temps_fini(db, c))
    alerte = bool(accepte and not bascule and plafond_autres and not attente_second_temps and (
        consommes_autres + par_appel > plafond_autres or (ratio is not None and ratio >= SEUIL_ALERTE)))
    pause = _pause_en_cours(db, execution_id)
    supplement = par_appel * APPELS_SUPPLEMENT
    texte_version = TEXTE_VERSION_CARTE
    if pause is not None:
        alerte = True
        supplement = max(supplement, consommes_autres + int(pause.get("estimation_appel") or 0)
                         - plafond_autres)
    if second is not None and second["statut"] == "propose" and not bascule:
        # Le second temps, proposé dans le fil et sans réponse : la carte le présente (pendant la
        # pause, et après : le client peut encore l'accepter pour les appels suivants).
        alerte = True
        supplement = int(second["proposition"]["credits"])
        texte_version = TEXTE_VERSION_SECOND_TEMPS
    bascule_agents, bascule_indisponible = None, None
    if accepte and not bascule:
        try:
            bascule_agents = agents_bascule(db, c)
        except Exception as e:  # dit sur la carte, jamais deviné
            bascule_indisponible = str(e)
    return {
        "execution_id": execution_id,
        # Mission porte des cas d'usage (§0.5) : qui passerait sur Sonnet si le client bascule.
        "agents_bascule": bascule_agents,
        "agents_bascule_indisponible": bascule_indisponible,
        "consentement": {"decision": c.decision, "modele": c.model_name,
                         "famille": famille_modele(c.model_name),
                         "credits_acceptes": int(c.credits_estimes),
                         "credits_reserve_juge": reserve,
                         "credits_presentes": int(c.credits_presentes),
                         "texte_version": c.texte_version,
                         "at": c.created_at.isoformat() if c.created_at else None},
        "complements": None if not disponibles else [{"decision": x.decision, "objet": x.objet,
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
        "second_temps": second,
        "seuil": SEUIL_ALERTE,
        "texte_version": texte_version,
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
    objet, reserve, uc = OBJET_SUPPLEMENT, 0, None
    second = etat["second_temps"]
    if second is not None and second["statut"] == "propose":
        # 15/12/2026 : la réponse à la carte, quand le second temps est proposé, est la réponse au
        # second temps. Elle porte sur le montant proposé et le texte lu, rien d'autre.
        proposition = second["proposition"]
        if texte_version != TEXTE_VERSION_SECOND_TEMPS:
            raise ComplementRefuse(f"texte de la carte {texte_version!r} : le second temps se lit dans la "
                                   f"version {TEXTE_VERSION_SECOND_TEMPS!r}, rechargez la page")
        if decision == DECISION_SUPPLEMENT and credits_supplementaires != int(proposition["credits"]):
            raise ComplementRefuse(f"montant {credits_supplementaires} ≠ {proposition['credits']} proposés "
                                   "pour le second temps")
        objet, uc = OBJET_SECOND_TEMPS, int(proposition["uc"])
        reserve = int(proposition["credits_reserve_juge"]) if decision == DECISION_SUPPLEMENT else 0
    ligne = ConsentementOpusComplement(
        consentement_id=c.id, user_id=user_id, execution_id=execution_id,
        decision=decision, credits_supplementaires=credits_supplementaires,
        consommes_au_moment=etat["consommes"], plafond_avant=etat["plafond"],
        texte_version=texte_version, objet=objet, credits_reserve_juge=reserve, uc=uc)
    db.add(ligne)
    db.commit()
    db.refresh(ligne)
    return ligne
