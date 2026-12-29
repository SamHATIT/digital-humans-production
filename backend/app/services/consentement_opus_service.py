"""Consentement Opus — GL-22 (vague 2 / file C).

Le site promet « Opus on opt-in, cost shown before each call ». Décision Sam
du 17/09 : « on ajoute le recueil ». Ce module porte les trois opérations du
dispositif ; le routeur LLM et la route de lancement s'appuient dessus.

1. :func:`estimer` — avant le lancement, le coût en crédits des agents du SDS
   servis par le modèle à opt-in (selon le routage effectif), et ce qu'ils
   coûteraient avec le modèle de repli.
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
  - **deux temps** (décision de Sam du 15/12/2026, 8 h 19) : au lancement, le client consent
    pour Sophie et Olivia (part fixe mesurée, :data:`JETONS_PREMIER_TEMPS`) et accepte le principe
    de la suite ; après Olivia, quand le nombre d'UC est connu, le reste lui est proposé dans le
    fil (:func:`proposer_second_temps`) : crédits par UC × UC pour Emma et Marcus
    (:data:`JETONS_PAR_UC`), plus la réserve du juge. Aucun appel Opus d'Emma, de Marcus ni du
    juge ne part avant ce second accord (:func:`verifier_pour_appel`, code ``second_temps``) ;
    l'appel attend la réponse comme au plafond (``pause_opus``). Un consentement d'avant
    (``deux_temps`` faux) se poursuit comme avant. Ordre du parcours inchangé.
    Avant (14/12, soir) : un montant forfaitaire au lancement, les jetons des quatre agents
    sur la 199 — de −31 % (198) à +284 % (182) de la demande mesurée.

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
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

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
#: v2 : le texte dit la réserve du juge (14/12/2026) ; v3 : montant mesuré, agents nommés (14/12, soir) ;
#: v4 : consentement en deux temps (15/12/2026).
TEXTE_VERSION = "gl22-v4-20261215"
#: Version du texte de la carte du second temps (frontend ``CarteConsentement``), tracée avec la
#: réponse (``opus_consent_complements.texte_version`` de la ligne ``second_temps``).
TEXTE_VERSION_SECOND_TEMPS = "gl22-v4-t2-20261215"


@dataclass(frozen=True)
class Jetons:
    entree: int
    sortie: int
    lus: int = 0
    ecrits: int = 0
    #: Appels mesurés : chacun est arrondi au crédit supérieur par le débit
    #: (``_credits_for_tokens``) ; la part compte un crédit par appel pour ne pas passer sous la
    #: demande mesurée, qui est la somme de ces arrondis.
    appels: int = 0
    #: 23/12/2026 : écritures du cache à 1 h (tarif propre) ; ``ecrits`` reste l'écriture à 5 min.
    #: Avant, toutes les écritures comptaient à 5 min (sous-estimation pour le WBS et Elena).
    ecrits_1h: int = 0

    def a_l_echelle(self, n: int, sur: int) -> "Jetons":
        """Ces jetons × ``n / sur``, arrondis à l'entier supérieur (``sur`` > 0)."""
        def f(x: int) -> int:
            return -(-x * n // sur)
        return Jetons(f(self.entree), f(self.sortie), f(self.lus), f(self.ecrits), f(self.appels),
                      ecrits_1h=f(self.ecrits_1h))


#: Agents du SDS susceptibles d'être servis par Opus : identifiant canonique → ``agent_type``
#: qu'ils passent au routeur (lu dans agents/roles). Ordre = ordre du parcours.
AGENTS_SDS = {"sophie": "pm", "olivia": "ba", "emma": "research_analyst", "marcus": "architect"}

#: Mesure : docs/missions/preuves-packs/mesure_opus.py, rejouée le 15/12/2026 sur dh_ui_correctifs
#: (lecture seule, sortie identique à celle du 14/12 : docs/missions/preuves-consentement/
#: mesure_opus_20261215.json), exécutions 182, 185, 196, 198, 199. « Demande » : appels servis par
#: Opus ET repliés sur Sonnet au plafond (même agent, même tâche), hors chat et hors WBS ; écritures
#: du cache comptées à 5 min. Calcul des constantes : preuves-consentement/constantes_deux_temps.py.
EXECUTIONS_MESUREES = (182, 185, 196, 198, 199)

#: Premier temps — part fixe de Sophie et d'Olivia : la plus forte demande mesurée de chacun (198
#: pour les deux : 127 et 1 269 crédits au barème 032), pour ne jamais être sous la demande.
JETONS_PREMIER_TEMPS = {
    "sophie": Jetons(entree=3_019, sortie=12_053, appels=1),
    "olivia": Jetons(entree=31_250, sortie=119_704, appels=15),
}

#: Second temps — par agent, les jetons de l'exécution au plus fort ratio coût / UC, et son
#: nombre d'UC : la part pour ``n`` UC est ``jetons × n / UC`` (arrondi supérieur). Par agent (et non
#: sur la somme) : le Pro ne sert que Marcus.
#:
#: Décision de Sam du 21/12/2026 (11 h 14) : plus haut ratio mesuré sur les exécutions **200 et 201**,
#: les deux SDS complets du parcours actuel (porte des cas d'usage, WBS sur Sonnet, Elena par lots).
#: Grand livre ``credit_transactions`` de ``dh_ui_db`` (lecture seule, 21/12), appels ``charge`` sur
#: claude-opus-5-5 : Emma — 200 : 922 crédits pour 67 UC (13,8 / UC), **201 : 1 091 pour 65 (16,8)** ;
#: Marcus — **200 : 2 734 pour 67 (40,8)**, 201 : 2 479 pour 65 (38,1). Sans lecture ni écriture du
#: cache sur ces appels. Ensemble ≈ 57,6 crédits par UC au barème 032.
#: Avant (15/12) : exécutions 198 et 196 (≈ 98,9 par UC), +105 % à +150 % sur Emma et +58 % à +69 %
#: sur Marcus par rapport à la 200 et à la 201 (rapport de la porte des cas d'usage, 20/12).
#: À recaler sur chaque nouvelle exécution servie par Opus (la 202, passée sur Sonnet, ne compte pas).
#:
#: 23/12/2026 (décision de Sam, 12 h 24) : recalées sur les exécutions servies par **Opus 5.6** — la
#: seule à ce jour est la **203** (Pipeline Tuner, 76 UC) : Emma 639 crédits (8,4 / UC), Marcus 2 514
#: (33,1 / UC), contre 13,8–16,8 et 38,1–40,8 sur Opus 5.5 (200, 201). Le plus haut ratio des
#: exécutions 5.6 est donc celui de la 203 ; une exécution plus coûteuse demandera une rallonge.
#: Avant : 200 et 201 (Opus 5.5) — +100 % pour Emma et +24 % pour Marcus sur la 203.
#:
#: S8 (23/12/2026, le soir) : la **204** (Vin en ligne, 60 UC) dépasse la 203 par UC — Emma 677 crédits
#: (11,3 / UC) et Marcus 2 377 (39,6 / UC) : une révision de la conception, donc 3 appels d'Emma et 8 de
#: Marcus. Le plus haut ratio devient le sien. La relance au WBS du même jour (lignes 1067 et suivantes)
#: n'y entre pas : elle ne passe ni par Emma ni par la conception.
EXECUTIONS_MESUREES_SECOND_TEMPS = (203, 204)
JETONS_PAR_UC = {
    "emma": (Jetons(entree=159_947, sortie=35_525, appels=3), 60),       # 204, lignes 1027 à 1036
    "marcus": (Jetons(entree=304_375, sortie=176_558, appels=8), 60),    # 204, lignes 1028 à 1037
}

#: Passe de cohérence (29/12/2026), un appel d'Emma par SDS, à part des mesures ci-dessus qui la précèdent. Mesurée une fois,
#: sur la 205 (23 UC) : 134 032 / 20 753 jetons, 476 crédits. Son entrée est le SDS entier plus le détail des tests ; la
#: taille du SDS suit une droite, pas un prorata (juge : 112 382 jetons pour 23 UC, 194 810 pour 60, 245 797 pour 76).
#: Sortie bornée par le nombre de corrections. À recaler au prochain SDS complet.
COHERENCE_ENTREE_FIXE, COHERENCE_ENTREE_PAR_UC, COHERENCE_SORTIE = 68_000, 2_900, 21_000

AGENTS_PREMIER_TEMPS = ("sophie", "olivia")
AGENTS_SECOND_TEMPS = ("emma", "marcus")

#: Tâches exclues des parts mesurées parce qu'un routage par tâche les envoie ailleurs. Si ce
#: routage les renvoyait sur le modèle à opt-in, les parts les sous-compteraient : refus.
TACHES_HORS_MESURE = (("architect", "wbs"),)

#: Agent du juge de qualité (``porte_qualite_sds.AGENT_JOURNAL``), tel qu'enregistré dans
#: ``credit_transactions.agent_type``. Écrit ici pour ne pas importer la porte au chargement.
AGENT_JUGE = "juge_qualite"

#: ``agent_type`` des appels couverts par le second temps : Emma, Marcus (et ses alias de routage),
#: le juge. Aucun ne part sur le modèle à opt-in avant le second accord.
TYPES_SECOND_TEMPS = frozenset({"research_analyst", "emma", "architect", "solution_architect",
                                "marcus", AGENT_JUGE})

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
    """Premier temps du consentement (lancement). ``credits_estimes`` = parts de Sophie et
    d'Olivia servies par le modèle à opt-in (0 si le palier ne les y sert pas : le client accepte
    alors seulement le principe) ; la suite est annoncée par UC et proposée après Olivia."""
    requis: bool
    modele: Optional[str] = None
    modele_repli: Optional[str] = None
    deux_temps: bool = True
    #: Agents du SDS servis par le modèle à opt-in selon le routage effectif, dans l'ordre du parcours.
    agents_opus: List[str] = field(default_factory=list)
    #: Premier temps : Sophie et Olivia parmi ``agents_opus``, et la part de chacun (crédits).
    agents_premier_temps: List[str] = field(default_factory=list)
    parts_agents: Dict[str, int] = field(default_factory=dict)
    credits_agents_estimes: int = 0
    #: Réserve du juge comprise dans ``credits_estimes`` : 0 au premier temps (elle vient au second).
    credits_reserve_juge: int = 0
    credits_estimes: int = 0
    #: Le premier temps sur le modèle de repli (mêmes jetons).
    credits_repli_estimes: int = 0
    #: Second temps, annoncé : Emma et Marcus parmi ``agents_opus``, crédits par UC (arrondi, pour
    #: l'affichage ; le montant proposé est calculé sur le nombre d'UC) et réserve du juge prévue.
    agents_second_temps: List[str] = field(default_factory=list)
    credits_par_uc: int = 0
    credits_repli_par_uc: int = 0
    reserve_juge_second_temps: int = 0
    executions_mesurees: List[int] = field(default_factory=lambda: list(EXECUTIONS_MESUREES))
    texte_version: str = TEXTE_VERSION
    raison: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class SecondTemps:
    """Second temps, proposé dans le fil après Olivia : Emma et Marcus (crédits par UC × UC) et la
    réserve du juge. ``credits`` est le montant présenté ; il comprend ``credits_reserve_juge``."""
    modele: str
    modele_repli: str
    uc: int
    agents: List[str]
    parts_agents: Dict[str, int]
    credits_agents: int
    credits_reserve_juge: int
    credits: int
    credits_repli: int
    texte_version: str = TEXTE_VERSION_SECOND_TEMPS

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


def _modele_de(router, agent_type: str, palier: str, tache: Optional[str] = None) -> Tuple[str, str]:
    from app.services.llm_router_service import LLMRequest
    fournisseur = router._select_provider(LLMRequest(
        prompt="", agent_type=agent_type, subscription_tier=palier, tache=tache))
    return fournisseur, router._get_model_id(fournisseur)


def _credits_mesures(tarif, jetons: Jetons) -> int:
    from app.services.credit_service import _credits_for_tokens
    if not (jetons.entree or jetons.sortie or jetons.lus or jetons.ecrits or jetons.ecrits_1h):
        return 0
    return _credits_for_tokens(tarif, jetons.entree, jetons.sortie, cache_read=jetons.lus,
                               cache_creation=jetons.ecrits + jetons.ecrits_1h,
                               cache_creation_1h=jetons.ecrits_1h) + jetons.appels


def part_second_temps(tarif, agent: str, uc: int) -> int:
    """Part d'Emma ou de Marcus pour ``uc`` cas d'usage (jetons de référence à l'échelle)."""
    jetons, uc_reference = JETONS_PAR_UC[agent]
    part = _credits_mesures(tarif, jetons.a_l_echelle(max(0, int(uc)), uc_reference))
    return part + (part_coherence(tarif, uc) if agent == "emma" else 0)


def part_coherence(tarif, uc: int) -> int:
    from app.services import passe_coherence
    n = max(0, int(uc))
    if not n or not passe_coherence.active():
        return 0
    return _credits_mesures(tarif, Jetons(entree=COHERENCE_ENTREE_FIXE + COHERENCE_ENTREE_PAR_UC * n,
                                          sortie=COHERENCE_SORTIE, appels=1))


def _par_uc(tarif, agents: List[str]) -> int:
    """Crédits par UC, pour l'affichage (moyenne sur 1 000 UC, arrondie)."""
    return round(sum(part_second_temps(tarif, a, 1000) for a in agents) / 1000)


@dataclass
class _Routage:
    fournisseur: str
    tarif: object
    tarif_repli: object
    agents: List[str]


def _routage_opt_in(db: Session, palier: str, router) -> Optional[_Routage]:
    """Agents du SDS servis par le modèle à opt-in pour ce palier (routage effectif), ce modèle et
    son repli ; None si aucun. Deux modèles à opt-in différents, une tâche hors mesure (WBS) routée
    vers le modèle à opt-in, ou un repli non déclaré : erreur de configuration, pas de montant
    deviné. Un modèle sans tarif est écarté : la réservation BILL-01 refusera l'appel."""
    from app.services.credit_service import CreditService, UnknownModelError

    credits = CreditService(db)
    servis: Dict[str, Tuple[str, object]] = {}
    for agent, agent_type in AGENTS_SDS.items():
        fournisseur, modele = _modele_de(router, agent_type, palier)
        try:
            tarif = credits._resolve_pricing(modele)
        except UnknownModelError:
            continue
        if tarif.requires_opt_in:
            servis[agent] = (fournisseur, tarif)
    if not servis:
        return None

    fournisseurs = {f for f, _t in servis.values()}
    if len(fournisseurs) > 1:
        raise ConsentementOpusConfigError(
            f"plusieurs modèles à opt-in routés pour le palier '{palier}' ({sorted(fournisseurs)}) : "
            "un consentement porte sur un seul modèle")
    fournisseur = fournisseurs.pop()
    tarif = next(t for _f, t in servis.values())
    for agent_type, tache in TACHES_HORS_MESURE:
        _f, modele_tache = _modele_de(router, agent_type, palier, tache)
        if modele_tache == tarif.model_name:
            raise ConsentementOpusConfigError(
                f"la tâche {agent_type}/{tache} (WBS) est routée vers {modele_tache}, à opt-in : les parts "
                "mesurées l'excluent (WBS sur Sonnet par routage_par_tache) ; aucune mesure du WBS sur "
                "ce modèle, montant non estimable")

    repli = fournisseur_repli(router, fournisseur)
    if not repli:
        raise ConsentementOpusConfigError(
            f"'{fournisseur}' exige un opt-in mais le profil '{router.profile}' ne "
            f"déclare aucun repli_sans_consentement pour lui (config/llm_routing.yaml)")
    tarif_repli = credits._resolve_pricing(router._get_model_id(repli))
    return _Routage(fournisseur, tarif, tarif_repli, list(servis))


def estimer(db: Session, subscription_tier: Optional[str], router=None) -> EstimationOpus:
    """Premier temps : ce que Sophie et Olivia coûteraient sur le modèle à opt-in pour une
    exécution de ce palier (parts fixes mesurées, :data:`JETONS_PREMIER_TEMPS`), et l'annonce du
    second temps (crédits par UC d'Emma et de Marcus, réserve du juge prévue).

    ``requis`` est faux quand aucun agent du SDS n'est routé vers un modèle à opt-in. Pro (Marcus
    seul sur Opus) : premier temps à 0, le client accepte le principe de la suite.
    """
    from app.services.llm_router_service import get_llm_router

    router = router or get_llm_router()
    r = _routage_opt_in(db, subscription_tier or "free", router)
    if r is None:
        return EstimationOpus(requis=False, raison="aucun agent du SDS servi par un modèle à opt-in")
    premier = [a for a in r.agents if a in AGENTS_PREMIER_TEMPS]
    second = [a for a in r.agents if a in AGENTS_SECOND_TEMPS]
    parts = {a: _credits_mesures(r.tarif, JETONS_PREMIER_TEMPS[a]) for a in premier}
    total = sum(parts.values())
    return EstimationOpus(
        requis=True,
        modele=r.tarif.model_name,
        modele_repli=r.tarif_repli.model_name,
        agents_opus=r.agents,
        agents_premier_temps=premier,
        parts_agents=parts,
        credits_agents_estimes=total,
        credits_estimes=total,
        credits_repli_estimes=sum(_credits_mesures(r.tarif_repli, JETONS_PREMIER_TEMPS[a]) for a in premier),
        agents_second_temps=second,
        credits_par_uc=_par_uc(r.tarif, second),
        credits_repli_par_uc=_par_uc(r.tarif_repli, second),
        reserve_juge_second_temps=reserve_juge(router, r.tarif),
    )


def compter_uc(db: Session, execution_id: int) -> int:
    """Cas d'usage rédigés par Olivia pour l'exécution (``deliverable_items`` de type
    ``use_case``, ceux que la mesure compte), retenus à la revue des cas d'usage."""
    from app.models.deliverable_item import DeliverableItem
    from app.services.revue_cas_usage import ids_exclus
    # Mission porte des cas d'usage (20/12/2026) : le second temps se calcule sur la liste finale —
    # un UC retiré (ou fondu dans un cas fusionné) à la revue n'est plus compté.
    q = (db.query(func.count(DeliverableItem.id))
         .filter(DeliverableItem.execution_id == execution_id,
                 DeliverableItem.agent_id == "ba",
                 DeliverableItem.item_type == "use_case"))
    exclus = ids_exclus(db, execution_id)
    if exclus:
        q = q.filter(DeliverableItem.item_id.notin_(sorted(exclus)))
    return int(q.scalar() or 0)


def proposer_second_temps(db: Session, consentement: ConsentementOpus, router=None) -> SecondTemps:
    """Second temps : Emma et Marcus servis par le modèle du consentement (routage du palier du
    compte, maintenant), crédits par UC × UC rédigés, plus la réserve du juge. Le routage qui
    servirait Emma ou Marcus par un autre modèle à opt-in que celui du consentement est refusé."""
    from app.models.user import User
    from app.services.llm_router_service import get_llm_router

    router = router or get_llm_router()
    user = db.get(User, consentement.user_id)
    r = _routage_opt_in(db, (user.subscription_tier if user else None) or "free", router)
    if r is not None and r.tarif.model_name != consentement.model_name:
        raise ConsentementOpusConfigError(
            f"second temps : le palier sert maintenant {r.tarif.model_name}, le consentement porte "
            f"sur {consentement.model_name}")
    agents = [a for a in (r.agents if r else []) if a in AGENTS_SECOND_TEMPS]
    tarif = r.tarif if r else _tarif_de(db, consentement.model_name)
    tarif_repli = r.tarif_repli if r else tarif
    uc = compter_uc(db, consentement.execution_id)
    parts = {a: part_second_temps(tarif, a, uc) for a in agents}
    reserve = reserve_juge(router, tarif)
    return SecondTemps(
        modele=consentement.model_name, modele_repli=tarif_repli.model_name, uc=uc, agents=agents,
        parts_agents=parts, credits_agents=sum(parts.values()), credits_reserve_juge=reserve,
        credits=sum(parts.values()) + reserve,
        credits_repli=sum(part_second_temps(tarif_repli, a, uc) for a in agents))


def _tarif_de(db: Session, modele: str):
    from app.services.credit_service import CreditService
    return CreditService(db)._resolve_pricing(modele)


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
        deux_temps=bool(estimation.deux_temps),
    )
    db.add(ligne)
    if decision == DECISION_REFUSE:
        annoncer_repli(db, execution_id, (
            f"Opus refusé par l'utilisateur au lancement : {_noms(estimation.agents_opus) or 'les agents'} "
            f"{'sont servis' if len(estimation.agents_opus) > 1 else 'est servi'} par "
            f"{estimation.modele_repli}."))
    return ligne


def _noms(agents: List[str]) -> str:
    noms = [a.capitalize() for a in agents]
    return noms[0] if len(noms) == 1 else (", ".join(noms[:-1]) + " et " + noms[-1] if noms else "")


@dataclass
class EtatComplements:
    """Les décisions prises dans le fil pour un consentement."""
    #: Suppléments acceptés (montant du second temps compris).
    supplement: int = 0
    #: Dernière décision de la carte (hors second temps) = passer sur Sonnet.
    bascule: bool = False
    #: Réponse au second temps : None (pas encore), ``supplement_accepte`` ou ``bascule_sonnet``.
    second_temps: Optional[str] = None
    #: Réserve du juge acceptée au second temps.
    reserve_second_temps: int = 0
    #: Montant accepté au second temps (réserve comprise), 0 sinon.
    credits_second_temps: int = 0


def lire_complements(db: Session, consentement_id: int) -> EtatComplements:
    from app.models.consentement_opus_complement import (
        DECISION_BASCULE, DECISION_SUPPLEMENT, OBJET_SECOND_TEMPS, ConsentementOpusComplement)
    from app.services.studio_consentement import table_complements_presente

    etat = EtatComplements()
    if not table_complements_presente(db.get_bind()):
        return etat
    lignes = (db.query(ConsentementOpusComplement)
              .filter(ConsentementOpusComplement.consentement_id == consentement_id)
              .order_by(ConsentementOpusComplement.id).all())
    etat.supplement = sum(x.credits_supplementaires for x in lignes if x.decision == DECISION_SUPPLEMENT)
    carte = [x for x in lignes if x.objet != OBJET_SECOND_TEMPS]
    etat.bascule = bool(carte) and carte[-1].decision == DECISION_BASCULE
    second = next((x for x in lignes if x.objet == OBJET_SECOND_TEMPS), None)
    if second is not None:
        etat.second_temps = second.decision
        if second.decision == DECISION_SUPPLEMENT:
            etat.reserve_second_temps = int(second.credits_reserve_juge or 0)
            etat.credits_second_temps = int(second.credits_supplementaires)
    return etat


def debits_retenus(db: Session, execution_id: int, model_name: str) -> Dict[Optional[str], int]:
    """Crédits retenus contre le montant accepté, par ``agent_type`` (mission WBS reprise, 16/12/2026).

    = consommé RÉGLÉ (lignes ``charge``) + chaque appel EN VOL (ligne ``reservation``) compté au plus
    fort coût mesuré d'un appel réglé du même agent sur ce modèle dans cette exécution, sans dépasser
    sa réservation ; à sa réservation tant qu'aucun appel de l'agent n'est réglé (rien pour estimer).

    Avant : les réservations comptaient à ``max_tokens`` en entrée et en sortie. Exécution 200,
    13:42:36 : 658 crédits réglés + 3 appels d'Olivia en vol à 192 = 1 234 sur 1 403, pause et
    supplément demandé, alors que ces trois appels ont coûté 88, 58 et 70 (1 044 pour tout le premier
    temps). Ignorer les appels en vol laisserait le total dépasser le montant accepté d'autant
    d'appels parallèles : ils restent comptés, à leur coût probable."""
    lignes = (db.query(CreditTransaction.agent_type, CreditTransaction.transaction_type,
                       CreditTransaction.credits_consumed)
              .filter(CreditTransaction.execution_id == execution_id,
                      CreditTransaction.model_used == model_name,
                      CreditTransaction.transaction_type.in_(
                          (TRANSACTION_TYPE_CHARGE, TRANSACTION_TYPE_RESERVATION)))
              .all())
    regles: Dict[Optional[str], int] = {}
    plus_fort: Dict[Optional[str], int] = {}
    en_vol: Dict[Optional[str], List[int]] = {}
    for agent, type_, credits in lignes:
        c = int(credits or 0)
        if type_ == TRANSACTION_TYPE_CHARGE:
            regles[agent] = regles.get(agent, 0) + c
            plus_fort[agent] = max(plus_fort.get(agent, 0), c)
        else:
            en_vol.setdefault(agent, []).append(c)
    retenus = dict(regles)
    for agent, reservations in en_vol.items():
        mesure = plus_fort.get(agent)
        retenus[agent] = retenus.get(agent, 0) + sum(
            r if mesure is None else min(r, mesure) for r in reservations)
    return retenus


def estimation_probable(db: Session, execution_id: Optional[int], model_name: str,
                        agent_type: Optional[str], borne: int) -> int:
    """Coût probable du prochain appel d'un agent, pour le plafond (décision de Sam du 21/12/2026,
    11 h 19, option A) : le plus fort coût d'un appel déjà RÉGLÉ de cet agent sur ce modèle dans
    cette exécution, sans dépasser ``borne`` (l'estimation haute de l'appel, ``credits_estimes_appel``) ;
    ``borne`` tant qu'aucun appel de l'agent n'est réglé (rien pour estimer).

    Même règle que pour les appels en vol (:func:`debits_retenus`, 16/12). Avant : chaque nouvel appel
    comptait à sa borne haute (``max_tokens`` en sortie) ; avec un montant au ratio mesuré, le dernier
    appel de Marcus aurait demandé une rallonge sans dépassement réel. Si l'appel coûte plus que
    prévu et que le total dépasse le montant accepté, l'excédent n'est pas facturé
    (:func:`credits_hors_montant`)."""
    if not execution_id or not agent_type:
        return int(borne)
    plus_fort = (db.query(func.max(CreditTransaction.credits_consumed))
                 .filter(CreditTransaction.execution_id == execution_id,
                         CreditTransaction.model_used == model_name,
                         CreditTransaction.agent_type == agent_type,
                         CreditTransaction.transaction_type == TRANSACTION_TYPE_CHARGE)
                 .scalar())
    return int(borne) if plus_fort is None else min(int(borne), int(plus_fort))


def credits_hors_montant(db: Session, tx: CreditTransaction, mesure: int, model_name: str) -> int:
    """Crédits d'un appel au-delà du montant accepté, que le client ne paie pas (décision de Sam du
    21/12/2026, 11 h 19) : « au plus » reste vrai, Digital·Humans absorbe l'écart entre le coût réel
    du dernier appel et son coût probable (:func:`estimation_probable`).

    = max(0, réglé de l'exécution sur ce modèle (hors cet appel) + ``mesure`` − montant accepté, suppléments
    du fil compris). 0 sans exécution, sans consentement accepté pour ce modèle, ou dans le montant.
    Appelé par ``CreditService.settle`` sous le verrou du solde du compte : les règlements d'une
    même exécution passent un par un, le total réglé ne dépasse jamais le montant accepté."""
    if not tx.execution_id:
        return 0
    ligne = (db.query(ConsentementOpus)
             .filter_by(execution_id=tx.execution_id, model_name=model_name).first())
    if ligne is None or ligne.decision != DECISION_ACCEPTE:
        return 0
    plafond = int(ligne.credits_estimes) + lire_complements(db, ligne.id).supplement
    regle = (db.query(func.coalesce(func.sum(CreditTransaction.credits_consumed), 0))
             .filter(CreditTransaction.execution_id == tx.execution_id,
                     CreditTransaction.model_used == model_name,
                     CreditTransaction.transaction_type == TRANSACTION_TYPE_CHARGE,
                     CreditTransaction.id != tx.id)
             .scalar())
    return max(0, min(int(mesure), int(regle) + int(mesure) - plafond))


def verifier_pour_appel(db: Session, user_id: Optional[int], execution_id: Optional[int],
                        model_name: str, estimation_appel: int,
                        agent_type: Optional[str] = None) -> Tuple[bool, str, str]:
    """(autorisé, code, motif). Autorisé seulement sur consentement accepté, de
    ce compte, pour cette exécution, et dans le montant accepté. Le code est
    stable (il sert à n'annoncer un même repli qu'une fois) ; le motif porte
    les chiffres.

    Réserve du juge (14/12/2026) : ``R`` = réserve acceptée (au lancement pour un consentement
    d'avant, au second temps sinon), ``J`` = ce que le juge a déjà consommé. Les autres appels
    Opus tiennent dans ``plafond − max(R, J)`` (ils n'entament jamais la réserve) ; le juge tient
    dans ``plafond`` moins tout ce qui est consommé. Le total ne dépasse donc jamais le plafond.

    Deux temps (15/12/2026) : tant que le second temps n'est pas accepté, Emma, Marcus et le juge
    (:data:`TYPES_SECOND_TEMPS`) ne sont pas servis — code ``second_temps`` (le routeur met
    l'appel en pause et propose le second temps dans le fil), ou ``second_temps_refuse``."""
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
    etat = lire_complements(db, ligne.id)
    if etat.bascule:
        return False, "bascule_client", "le client a choisi Sonnet dans le fil pour la suite"
    if getattr(ligne, "deux_temps", False) and agent_type in TYPES_SECOND_TEMPS:
        if etat.second_temps is None:
            return False, "second_temps", ("second temps du consentement non donné : Emma, Marcus et "
                                           "le juge attendent l'accord du client, proposé après Olivia")
        if etat.second_temps != DECISION_ACCEPTE_SECOND_TEMPS:
            return False, "second_temps_refuse", ("second temps refusé par le client : Emma, Marcus et "
                                                  "le juge passent sur Sonnet")
    plafond = int(ligne.credits_estimes) + etat.supplement
    reserve = int(getattr(ligne, "credits_reserve_juge", 0) or 0) + etat.reserve_second_temps
    # Mission WBS reprise (16/12/2026) : appels en vol comptés à leur coût probable, pas à leur
    # réservation au max_tokens (debits_retenus).
    debits = debits_retenus(db, execution_id, model_name)
    cumul = sum(debits.values())
    juge = debits.get(AGENT_JUGE, 0)
    if agent_type == AGENT_JUGE:
        consomme, limite = cumul, plafond
        detail = f", réserve du juge {reserve} comprise" if reserve else ""
    else:
        consomme, limite = cumul - juge, plafond - max(reserve, juge)
        detail = f", hors {max(reserve, juge)} réservés au juge de qualité" if reserve else ""
    if consomme + estimation_appel > limite:
        return False, "plafond", (f"montant accepté atteint ({int(consomme)} crédits consommés + "
                       f"{estimation_appel} estimés > {limite} acceptés{detail}"
                       + (f", dont {etat.supplement} acceptés dans le fil" if etat.supplement else "") + ")")
    return True, "accepte", "consentement accepté"


#: Décision qui accepte le second temps (``opus_consent_complements.decision``).
DECISION_ACCEPTE_SECOND_TEMPS = "supplement_accepte"
