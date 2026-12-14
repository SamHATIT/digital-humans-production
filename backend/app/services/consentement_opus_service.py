"""Consentement Opus — GL-22 (vague 2 / file C).

Le site promet « Opus on opt-in, cost shown before each call ». Décision Sam
du 17/09 : « on ajoute le recueil ». Ce module porte les trois opérations du
dispositif ; le routeur LLM et la route de lancement s'appuient dessus.

1. :func:`estimer` — avant le lancement, le coût en crédits que Marcus
   coûterait s'il était servi par le modèle à opt-in, et ce qu'il coûterait
   avec le modèle de repli.
2. :func:`enregistrer_decision` — trace : utilisateur, exécution, date,
   décision, montant affiché, version du texte de l'écran.
3. :func:`verifier_pour_appel` — avant CHAQUE appel routé vers un modèle à
   opt-in : un consentement accepté existe-t-il pour cette exécution, et le
   cumul mesuré + l'estimation de cet appel tient-il dans le montant accepté ?

Choix « le plus prudent » (mission : la formule, le texte et la durée de
validité ne sont fixés nulle part — à confirmer par Sam) :

  - **portée** : une exécution. Un consentement ne vaut ni pour une autre
    exécution, ni pour le chat, ni dans la durée ;
  - **montant** : plafond. Le montant affiché est celui que l'utilisateur
    accepte ; dès que le cumul des crédits Opus de l'exécution plus
    l'estimation de l'appel suivant le dépasserait, l'appel suivant part sur
    le modèle de repli — annoncé, pas silencieux ;
  - **formule** : ``APPELS_MARCUS_MAX`` appels × l'estimation d'un appel
    (``max_tokens`` de Marcus en entrée ET en sortie, au tarif
    ``model_pricing``) — la même estimation que la réservation BILL-01,
    donc une borne haute, pas une moyenne.

Réserve du juge de qualité (décision de Sam du 14/12/2026, 14 h 19) : la part du juge (porte de
qualité, ``porte_qualite_sds``) est **réservée dans le montant Opus proposé** au client, pour qu'il
juge toujours avec Opus sans faire tomber les autres appels au plafond. :func:`estimer` l'ajoute
au montant ; :func:`verifier_pour_appel` la retire du plafond des autres appels Opus ; le juge
consomme sur elle (et sur ce que les autres ont laissé). Si elle ne suffit pas, le repli Sonnet
reste annoncé, comme pour tout appel.

Un repli est **annoncé** : marque ``degraded`` sur l'exécution (motif
``opus_repli_sonnet``, rendue par l'API de progression), avertissement au
journal, et ``avis_repli`` sur la réponse du routeur pour les appels hors
exécution.
"""
from __future__ import annotations

import logging
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.consentement_opus import (
    DECISION_ACCEPTE,
    DECISION_REFUSE,
    DECISIONS,
    ConsentementOpus,
)
from app.models.credit import (
    TRANSACTION_TYPE_CHARGE,
    TRANSACTION_TYPE_RESERVATION,
    CreditTransaction,
)

logger = logging.getLogger(__name__)

#: Version du texte de l'écran de consentement (frontend
#: ``OpusConsentDialog``). À changer avec le texte : la trace dit ce qui a été lu.
TEXTE_VERSION = "gl22-v2-20261214"   # v2 : le texte dit la réserve du juge (14/12/2026)

#: Appels Marcus d'un SDS, au plus : as_is 1 + design 2 (cœur puis
#: automatisation/UI) + gap 1 + wbs 1 + 2 révisions
#: (``MAX_ARCHITECTURE_REVISIONS`` de pm_orchestrator_service_v2). Lu dans le
#: code le 24/10, non mesuré sur une exécution réelle. Une révision « patch »
#: par section peut faire plus d'appels : ils passent alors sur le repli,
#: annoncé, plutôt que de dépasser le montant accepté.
APPELS_MARCUS_MAX = 7

#: Agent dont le routage décide du consentement à l'écran (Marcus).
AGENT_CONSENTEMENT = "architect"

#: Agent du juge de qualité (``porte_qualite_sds.AGENT_JOURNAL``), tel qu'enregistré dans
#: ``credit_transactions.agent_type``. Écrit ici pour ne pas importer la porte au chargement.
AGENT_JUGE = "juge_qualite"

MOTIF_REPLI = "opus_repli_sonnet"

#: Taille de SDS couverte par la réserve du juge, en caractères de texte évalué. Mesuré : la 199
#: (Arvelle, 14/12) a fait évaluer 971 k caractères (rapport des correctifs Arvelle, point 1) ; on
#: arrondit au million. Le routeur estime l'appel du juge à ``caractères / 2`` jetons d'entrée
#: (``credits_estimes_appel``) : la réserve est cette même estimation, pour ce nombre de caractères.
#: Un SDS plus long dépasse la réserve : le juge prend alors aussi ce que les autres appels ont
#: laissé, et s'il ne tient toujours pas, le repli Sonnet est annoncé.
CARACTERES_SDS_RESERVE_JUGE = 1_000_000


class ConsentementOpusConfigError(RuntimeError):
    """Un modèle à opt-in est routé sans modèle de repli déclaré
    (``repli_sans_consentement`` du profil, config/llm_routing.yaml). On ne
    devine pas un repli : l'appel est refusé."""


@dataclass
class EstimationOpus:
    requis: bool
    modele: Optional[str] = None
    modele_repli: Optional[str] = None
    credits_par_appel: int = 0
    credits_repli_par_appel: int = 0
    appels_max: int = APPELS_MARCUS_MAX
    credits_estimes: int = 0
    credits_repli_estimes: int = 0
    #: 14/12/2026 : part réservée au juge de qualité, comprise dans ``credits_estimes``
    #: (``credits_estimes = credits_marcus_estimes + credits_reserve_juge``).
    credits_marcus_estimes: int = 0
    credits_reserve_juge: int = 0
    texte_version: str = TEXTE_VERSION
    raison: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def credits_estimes_appel(pricing, max_tokens: int, caracteres_entree: int = 0) -> int:
    """Estimation d'UN appel, en crédits entiers (borne haute).

    Sortie : ``max_tokens``. Entrée : ``max_tokens`` comme la réservation
    BILL-01, relevé à ``caracteres_entree / 2`` si le prompt est plus long —
    un jeton fait rarement moins de deux caractères ; sans ce relèvement, un
    prompt de 100 000 jetons serait estimé à 32 000.
    """
    from app.services.credit_service import _credits_for_tokens

    entree = max(int(max_tokens), math.ceil(max(0, caracteres_entree) / 2))
    return _credits_for_tokens(pricing, entree, int(max_tokens))


def compte_plateforme() -> Optional[int]:
    """F4.2 — compte de la plateforme (appels qui ne concernent aucun client, ex. le validateur
    du savoir-faire). ``DH_COMPTE_PLATEFORME_ID`` absent : None ; valeur non entière : erreur."""
    import os
    v = (os.environ.get("DH_COMPTE_PLATEFORME_ID") or "").strip()
    if not v:
        return None
    if not v.isdigit():
        raise ConsentementOpusConfigError(f"DH_COMPTE_PLATEFORME_ID illisible : {v!r}")
    return int(v)


def fournisseur_repli(router, provider_str: str) -> Optional[str]:
    profil = (router.config.get("profiles") or {}).get(router.profile) or {}
    return (profil.get("repli_sans_consentement") or {}).get(provider_str)


def estimer(db: Session, subscription_tier: Optional[str], router=None) -> EstimationOpus:
    """Ce que Marcus coûterait pour une exécution de ce palier.

    ``requis`` est faux quand le modèle routé n'exige pas d'opt-in, ou n'a pas
    de tarif : dans ce dernier cas la réservation BILL-01 refusera l'appel,
    explicitement — on ne demande pas un consentement sur un prix inconnu.
    """
    from app.services.credit_service import CreditService, UnknownModelError
    from app.services.llm_router_service import LLMRequest, get_llm_router

    router = router or get_llm_router()
    fournisseur = router._select_provider(LLMRequest(
        prompt="", agent_type=AGENT_CONSENTEMENT,
        subscription_tier=(subscription_tier or "free")))
    modele = router._get_model_id(fournisseur)
    credits = CreditService(db)
    try:
        tarif = credits._resolve_pricing(modele)
    except UnknownModelError:
        return EstimationOpus(requis=False, modele=modele,
                              raison="modèle sans tarif : l'appel sera refusé à la réservation")
    if not tarif.requires_opt_in:
        return EstimationOpus(requis=False, modele=modele, raison="modèle sans opt-in")

    repli = fournisseur_repli(router, fournisseur)
    if not repli:
        raise ConsentementOpusConfigError(
            f"'{fournisseur}' exige un opt-in mais le profil '{router.profile}' ne "
            f"déclare aucun repli_sans_consentement pour lui (config/llm_routing.yaml)")
    modele_repli = router._get_model_id(repli)
    tarif_repli = credits._resolve_pricing(modele_repli)

    max_tokens = router.get_max_tokens_for_agent(AGENT_CONSENTEMENT)
    par_appel = credits_estimes_appel(tarif, max_tokens)
    par_appel_repli = credits_estimes_appel(tarif_repli, max_tokens)
    reserve = reserve_juge(router, tarif)
    return EstimationOpus(
        requis=True,
        modele=tarif.model_name,
        modele_repli=tarif_repli.model_name,
        credits_par_appel=par_appel,
        credits_repli_par_appel=par_appel_repli,
        credits_marcus_estimes=par_appel * APPELS_MARCUS_MAX,
        credits_reserve_juge=reserve,
        credits_estimes=par_appel * APPELS_MARCUS_MAX + reserve,
        credits_repli_estimes=par_appel_repli * APPELS_MARCUS_MAX,
    )


def reserve_juge(router, tarif) -> int:
    """Crédits réservés au juge de qualité dans le montant Opus (décision de Sam du 14/12).

    0 si la porte de qualité est coupée (``DH_PORTE_QUALITE=off``) ou si le juge n'est pas servi
    par le modèle à opt-in (il n'entre alors pas dans le consentement). Sinon : l'estimation que
    le routeur fera de l'appel du juge (``credits_estimes_appel``, même formule), pour un SDS de
    ``CARACTERES_SDS_RESERVE_JUGE`` caractères, grille comprise. Un modèle du juge inconnu lève
    (``porte_qualite_sds.fournisseur_du_juge``) : on ne propose pas un montant sans savoir qui juge.
    """
    from app.services import porte_qualite_sds
    if not porte_qualite_sds.active():
        return 0
    modele_juge = router._get_model_id(porte_qualite_sds.fournisseur_du_juge(router))
    if modele_juge != tarif.model_name:
        return 0
    return credits_estimes_appel(
        tarif, porte_qualite_sds.MAX_TOKENS,
        len(porte_qualite_sds.GRILLE) + CARACTERES_SDS_RESERVE_JUGE)


def annoncer_repli(db: Session, execution_id: int, detail: str) -> None:
    """Marque ``degraded`` sur l'exécution, une fois par détail distinct.
    N'effectue pas le commit : l'appelant le fait."""
    from sqlalchemy.orm.attributes import flag_modified
    from app.models.execution import Execution

    execution = db.get(Execution, execution_id)
    if execution is None:
        raise ValueError(f"exécution {execution_id} introuvable : repli non annonçable")
    marques = list(execution.degraded or [])
    if any(m.get("motif") == MOTIF_REPLI and m.get("detail") == detail for m in marques):
        return
    marques.append({"motif": MOTIF_REPLI, "detail": detail,
                    "at": datetime.now(timezone.utc).isoformat()})
    execution.degraded = marques
    flag_modified(execution, "degraded")


def enregistrer_decision(db: Session, user_id: int, execution_id: int,
                         estimation: EstimationOpus, decision: str) -> ConsentementOpus:
    """Trace la décision (sans commit). Un refus annonce aussitôt le repli."""
    if decision not in DECISIONS:
        raise ValueError(f"décision inconnue {decision!r} : attendu {DECISIONS}")
    ligne = ConsentementOpus(
        user_id=user_id,
        execution_id=execution_id,
        model_name=estimation.modele,
        decision=decision,
        credits_estimes=estimation.credits_estimes if decision == DECISION_ACCEPTE else 0,
        credits_reserve_juge=(estimation.credits_reserve_juge
                              if decision == DECISION_ACCEPTE else 0),
        # Reprise R5 : le montant présenté est tracé aussi pour un refus.
        credits_presentes=estimation.credits_estimes,
        texte_version=estimation.texte_version,
    )
    db.add(ligne)
    if decision == DECISION_REFUSE:
        annoncer_repli(db, execution_id, (
            f"Opus refusé par l'utilisateur au lancement : Marcus est servi par "
            f"{estimation.modele_repli}."))
    return ligne


def _complements(db: Session, consentement_id: int) -> Tuple[int, bool]:
    """(suppléments acceptés dans le fil, dernière décision = bascule sur Sonnet)."""
    from app.models.consentement_opus_complement import (
        DECISION_BASCULE, DECISION_SUPPLEMENT, ConsentementOpusComplement)
    from app.services.studio_consentement import table_complements_presente

    if not table_complements_presente(db.get_bind()):
        return 0, False
    lignes = (db.query(ConsentementOpusComplement)
              .filter(ConsentementOpusComplement.consentement_id == consentement_id)
              .order_by(ConsentementOpusComplement.id).all())
    supplement = sum(x.credits_supplementaires for x in lignes if x.decision == DECISION_SUPPLEMENT)
    return supplement, bool(lignes) and lignes[-1].decision == DECISION_BASCULE


def verifier_pour_appel(db: Session, user_id: Optional[int], execution_id: Optional[int],
                        model_name: str, estimation_appel: int,
                        agent_type: Optional[str] = None) -> Tuple[bool, str, str]:
    """(autorisé, code, motif). Autorisé seulement sur consentement accepté, de
    ce compte, pour cette exécution, et dans le montant accepté. Le code est
    stable (il sert à n'annoncer un même repli qu'une fois) ; le motif porte
    les chiffres.

    Réserve du juge (14/12/2026) : ``R`` = ``credits_reserve_juge`` du consentement, ``J`` = ce
    que le juge a déjà consommé. Les autres appels Opus tiennent dans ``plafond − max(R, J)`` (ils
    n'entament jamais la réserve) ; le juge tient dans ``plafond`` moins tout ce qui est consommé.
    Le total ne dépasse donc jamais le plafond."""
    if not execution_id:
        return False, "sans_execution", "aucune exécution : le consentement Opus se donne par exécution"
    ligne = (db.query(ConsentementOpus)
             .filter_by(execution_id=execution_id, model_name=model_name).first())
    if ligne is None:
        return False, "sans_consentement", "aucun consentement enregistré pour cette exécution"
    if ligne.user_id != user_id:
        return False, "autre_compte", "consentement donné par un autre compte"
    if ligne.decision != DECISION_ACCEPTE:
        return False, "refuse", "Opus refusé par l'utilisateur"
    # G0 : les décisions prises dans le fil (carte de consentement, UI-S S7) comptent
    # ici, au seul endroit où le routeur décide. Sans la table (migration 030s non
    # appliquée), l'écriture est déjà refusée en 503 : il n'y a aucun complément à lire.
    supplement, bascule = _complements(db, ligne.id)
    if bascule:
        return False, "bascule_client", "le client a choisi Sonnet dans le fil pour la suite"
    plafond = int(ligne.credits_estimes) + supplement
    reserve = int(getattr(ligne, "credits_reserve_juge", 0) or 0)
    debits = (db.query(CreditTransaction.agent_type,
                       func.coalesce(func.sum(CreditTransaction.credits_consumed), 0))
              .filter(CreditTransaction.execution_id == execution_id,
                      CreditTransaction.model_used == model_name,
                      CreditTransaction.transaction_type.in_(
                          (TRANSACTION_TYPE_CHARGE, TRANSACTION_TYPE_RESERVATION)))
              .group_by(CreditTransaction.agent_type).all())
    cumul = sum(int(v or 0) for _a, v in debits)
    juge = sum(int(v or 0) for a, v in debits if a == AGENT_JUGE)
    if agent_type == AGENT_JUGE:
        consomme, limite = cumul, plafond
        detail = f", réserve du juge {reserve} comprise" if reserve else ""
    else:
        consomme, limite = cumul - juge, plafond - max(reserve, juge)
        detail = f", hors {max(reserve, juge)} réservés au juge de qualité" if reserve else ""
    if consomme + estimation_appel > limite:
        return False, "plafond", (f"montant accepté atteint ({int(consomme)} crédits consommés + "
                       f"{estimation_appel} estimés > {limite} acceptés{detail}"
                       + (f", dont {supplement} acceptés dans le fil" if supplement else "") + ")")
    return True, "accepte", "consentement accepté"
