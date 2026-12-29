"""Coût estimé de « la suite » d'une exécution, d'après le nombre de cas d'usage retenus.

Mission porte des cas d'usage (20/12/2026, décision de Sam §0.2) : en tête de la revue des UC,
« N cas d'usage → environ X crédits pour la suite (Emma, Marcus, Elena, juge) », recalculé à chaque
cas retiré ou fusionné. Aucun chiffre inventé : chaque part vient d'une mesure.

Formule, pour ``N`` cas d'usage retenus :

    X(N) = Emma(N) + Marcus(N) + Juge + WBS(N) + Elena(N) + Autres experts(N)

- **Emma(N), Marcus(N)** : la MOYENNE mesurée (décision de Sam du 21/12/2026, 11 h 09) sur les
  exécutions servies par Opus 5.6 — la 203 seule le 23/12 (décision de Sam, 12 h 24) — jetons cumulés
  divisés par les UC cumulés (:data:`JETONS_MOYENS_PAR_UC`), au tarif du modèle qui les servira : Opus si
  le client l'a accepté (ou s'il doit encore répondre : variante « Opus » de la porte), le repli sinon.
  Le montant du second temps (``proposer_second_temps``) est au PLUS HAUT ratio : avec une seule
  exécution mesurée, les deux coïncident.
- **Juge** : la moyenne de ses appels mesurés (:data:`JETONS_JUGE_MOYEN`) ; ne dépend pas de N.
  0 si la porte de qualité est coupée. La réserve du juge dans le consentement reste l'estimation
  haute de son appel (il n'en fait qu'un, compté à sa borne haute faute de mesure).
- **WBS(N), Elena(N), Autres experts(N)** : jetons mesurés sur le grand livre de l'exécution 203
  (76 UC, Sonnet 5.6, ``credit_transactions``, ``dh_ui_db`` en lecture seule le 23/12/2026), mis à
  l'échelle ``× N / 76`` (arrondi supérieur, comme le consentement), au tarif du modèle que le routage
  sert à chacun (Sonnet aujourd'hui), écritures du cache à 1 h comptées à leur tarif. 203 : WBS 18,2,
  Elena 28,5, autres 8,1 crédits par UC (Sonnet 5.5, 200 et 201 : 31–32, 59 et 15).

Les « autres experts » (Aisha, Jordan, Lucas : un appel chacun) sont comptés par UC comme la mesure
les donne ; leur entrée grossit avec la liste des UC compactée, mais deux exécutions de 65 et 67 UC
ne permettent pas de séparer une part fixe : c'est dit au rapport (erreur de la formule).

Erreur mesurée. Avant (20/12/2026, Emma, Marcus et juge au montant maximal du consentement) : +32,1 %
sur la 200, +29,6 % sur la 201. Depuis le 21/12 (moyenne) : à moins de 5 % de la suite réelle sur
l'une et l'autre (tests/test_consentement_ratio_mesure.py, au barème de ``dh_ui_db``). Deux exécutions
seulement : à recaler sur chaque nouvelle exécution servie par Opus.

Un modèle sans tarif : :class:`EstimationImpossible` (règle 6 : pas de montant deviné).
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.services.consentement_opus_service import Jetons, _credits_mesures

logger = logging.getLogger(__name__)

#: Mesure du 23/12/2026, exécution 203 (76 UC, Sonnet 5.6) : jetons de la composante, et le nombre d'UC.
#: Avant : 201 (65 UC, Sonnet 5.5).
#: S8 (23/12/2026, le soir) : 203 et 204 cumulées, 136 UC. De la 204, seule la première passe compte
#: (lignes 1011 à 1066) : la relance au WBS du même jour a refait WBS, Elena, experts et juge.
UC_REFERENCE = 76 + 60
EXECUTION_REFERENCE = 204
EXECUTIONS_MESUREES = (203, 204)
JETONS_SUITE_PAR_UC: Dict[str, Jetons] = {
    # Marcus, tâche « wbs » (routage_par_tache) : 16 appels (lignes 977 à 992), écritures du cache à 1 h.
    "wbs": Jetons(entree=136_361 + 102_822, sortie=233_031 + 172_554, lus=226_688 + 156_660,
                  ecrits_1h=32_384 + 26_110, appels=16 + 14),
    # Elena (qa_tester) : 14 appels (993, 997 à 1009).
    "elena": Jetons(entree=480_492 + 271_648, sortie=334_218 + 253_115, lus=6_392 + 11_065,
                    ecrits_1h=3_995 + 11_065, appels=14 + 11),
    # Aisha (data_migration, 995), Jordan (devops, 994), Lucas (trainer, 996) : un appel chacun.
    "autres_experts": Jetons(entree=230_590 + 175_544, sortie=77_008 + 60_806, appels=3 + 3),
}
#: En-tête — moyenne mesurée d'Emma et de Marcus sur les exécutions Opus 5.6 : la 203 seule (76 UC).
#: Emma : 138 885 / 36 021, 2 appels ; Marcus : 354 713 / 180 303, 5 appels. Aucun jeton de cache.
#: Avant (21/12) : 200 et 201 sur Opus 5.5, 132 UC cumulés.
UC_MOYENNE = 76 + 60
JETONS_MOYENS_PAR_UC: Dict[str, Jetons] = {
    "emma": Jetons(entree=138_885 + 159_947, sortie=36_021 + 35_525, appels=2 + 3),
    "marcus": Jetons(entree=354_713 + 304_375, sortie=180_303 + 176_558, appels=5 + 8),
}
#: Juge de qualité : ses appels mesurés et leur nombre (203 : 245 797 / 8 810, ligne 1010).
JETONS_JUGE_MOYEN = Jetons(entree=245_797 + 194_810, sortie=8_810 + 7_212, appels=2)
JUGE_APPELS_MESURES = 2
#: ``agent_type`` (et tâche) que le routeur reçoit pour chaque composante mesurée.
ROUTAGE_COMPOSANTE = {
    "wbs": ("architect", "wbs"),
    "elena": ("qa_tester", None),
    "autres_experts": ("devops", None),
}
#: Agents du second temps : identifiant → ``agent_type`` passé au routeur.
AGENTS_SECOND_TEMPS = {"emma": "research_analyst", "marcus": "architect"}

#: Choix de modèle de la suite (Emma, Marcus, juge).
CHOIX_OPUS = "opus"
CHOIX_REPLI = "repli"
CHOIX_A_DECIDER = "a_decider"


class EstimationImpossible(RuntimeError):
    """Un modèle de la suite n'a pas de tarif, ou le routage n'est pas lisible : pas de montant deviné."""


@dataclass
class EstimationSuite:
    uc: int
    credits: int
    parts: Dict[str, int]
    modeles: Dict[str, str]
    #: Crédits par UC hors juge (part fixe), arrondis : pour la phrase d'en-tête.
    credits_par_uc: int
    #: ``opus`` si Emma, Marcus et le juge sont comptés sur le modèle à opt-in, ``repli`` sinon.
    variante: str
    execution_reference: int = EXECUTION_REFERENCE
    executions_mesurees: List[int] = field(default_factory=lambda: list(EXECUTIONS_MESUREES))

    def as_dict(self) -> dict:
        return asdict(self)


def _tarif(db: Session, modele: str):
    from app.services.credit_service import CreditService, UnknownModelError
    try:
        return CreditService(db)._resolve_pricing(modele)
    except UnknownModelError as e:
        raise EstimationImpossible(f"modèle {modele!r} sans tarif : {e}") from e


def _modele(router, agent_type: str, palier: str, tache: Optional[str] = None) -> str:
    from app.services.consentement_opus_service import _modele_de
    _f, modele = _modele_de(router, agent_type, palier, tache)
    return modele


def _modele_servi(db: Session, router, modele: str, choix: str) -> str:
    """Le modèle qui servira réellement l'appel : un modèle à opt-in n'est servi que si le choix
    est ``opus`` ; sinon son repli déclaré (``repli_sans_consentement``)."""
    from app.services.consentement_opus_service import fournisseur_repli
    tarif = _tarif(db, modele)
    if not tarif.requires_opt_in or choix == CHOIX_OPUS:
        return modele
    fournisseur = next((f for f, m in _fournisseurs(router).items() if m == modele), None)
    repli = fournisseur_repli(router, fournisseur) if fournisseur else None
    if not repli:
        raise EstimationImpossible(f"{modele} exige un opt-in et aucun repli n'est déclaré pour lui")
    return router._get_model_id(repli)


def _fournisseurs(router) -> Dict[str, str]:
    sortie = {}
    for fournisseur, conf in ((router.config.get("providers") or {}).items()):
        for alias in ((conf or {}).get("models") or {}):
            cle = f"{fournisseur}/{alias}"
            sortie[cle] = router._get_model_id(cle)
    return sortie


def choix_suite(db: Session, execution) -> str:
    """Ce que le client a décidé pour Emma, Marcus et le juge sur le modèle à opt-in.

    ``opus`` : consentement accepté, sans bascule de la carte, second temps accepté (ou consentement
    d'avant les deux temps) ; ``repli`` : aucun consentement accepté, bascule choisie à la carte, ou
    second temps refusé ; ``a_decider`` : consentement en deux temps dont le second temps attend
    (il se décide à la porte des cas d'usage)."""
    from app.models.consentement_opus import DECISION_ACCEPTE, ConsentementOpus
    from app.services.consentement_opus_service import DECISION_ACCEPTE_SECOND_TEMPS, lire_complements
    ligne = (db.query(ConsentementOpus).filter(ConsentementOpus.execution_id == execution.id)
             .order_by(ConsentementOpus.id).first())
    if ligne is None or ligne.decision != DECISION_ACCEPTE:
        return CHOIX_REPLI
    etat = lire_complements(db, ligne.id)
    if etat.bascule:
        return CHOIX_REPLI
    if not getattr(ligne, "deux_temps", False):
        return CHOIX_OPUS
    if etat.second_temps is None:
        return CHOIX_A_DECIDER
    return CHOIX_OPUS if etat.second_temps == DECISION_ACCEPTE_SECOND_TEMPS else CHOIX_REPLI


def _juge(db: Session, router, choix: str) -> tuple:
    from app.services import porte_qualite_sds
    if not porte_qualite_sds.active():
        return 0, ""
    modele = router._get_model_id(porte_qualite_sds.fournisseur_du_juge(router))
    modele = _modele_servi(db, router, modele, choix)
    return _credits_mesures(_tarif(db, modele), JETONS_JUGE_MOYEN.a_l_echelle(1, JUGE_APPELS_MESURES)), modele


def estimer(db: Session, palier: Optional[str], uc: int, opus: bool, router=None) -> EstimationSuite:
    """X(N) pour ``uc`` cas d'usage, Emma/Marcus/juge sur le modèle à opt-in si ``opus`` (et si le
    routage du palier les y envoie), sur leur repli sinon."""
    from app.services.llm_router_service import get_llm_router
    router = router or get_llm_router()
    palier = palier or "free"
    n = max(0, int(uc))
    choix = CHOIX_OPUS if opus else CHOIX_REPLI
    parts: Dict[str, int] = {}
    modeles: Dict[str, str] = {}
    for agent, agent_type in AGENTS_SECOND_TEMPS.items():
        modele = _modele_servi(db, router, _modele(router, agent_type, palier), choix)
        parts[agent] = _credits_mesures(_tarif(db, modele),
                                        JETONS_MOYENS_PAR_UC[agent].a_l_echelle(n, UC_MOYENNE))
        modeles[agent] = modele
    parts["juge"], modeles["juge"] = _juge(db, router, choix)
    from app.services.consentement_opus_service import part_coherence
    parts["coherence"], modeles["coherence"] = part_coherence(_tarif(db, modeles["emma"]), n), modeles["emma"]
    for composante, jetons in JETONS_SUITE_PAR_UC.items():
        agent_type, tache = ROUTAGE_COMPOSANTE[composante]
        modele = _modele_servi(db, router, _modele(router, agent_type, palier, tache), CHOIX_REPLI)
        parts[composante] = _credits_mesures(_tarif(db, modele), jetons.a_l_echelle(n, UC_REFERENCE))
        modeles[composante] = modele
    total = sum(parts.values())
    return EstimationSuite(
        uc=n, credits=total, parts=parts, modeles=modeles,
        credits_par_uc=round((total - parts["juge"]) / n) if n else 0,
        variante=CHOIX_OPUS if opus else CHOIX_REPLI)


def estimer_pour_execution(db: Session, execution, uc: int, router=None) -> Dict[str, Optional[dict]]:
    """Les estimations à montrer pour cette exécution : ``retenue`` (celle du choix en vigueur ;
    ``a_decider`` → la variante Opus, celle qui sera proposée) et, quand le second temps est à
    décider, ``repli`` (la suite sur Sonnet). ``choix`` dit lequel."""
    from app.models.user import User
    user = db.get(User, execution.user_id)
    palier = (user.subscription_tier if user else None) or "free"
    choix = choix_suite(db, execution)
    retenue = estimer(db, palier, uc, opus=(choix != CHOIX_REPLI), router=router)
    repli = estimer(db, palier, uc, opus=False, router=router) if choix == CHOIX_A_DECIDER else None
    return {"choix": choix, "retenue": retenue.as_dict(), "repli": repli.as_dict() if repli else None}


#: S7 — Olivia : jetons mesurés du premier temps (``JETONS_PREMIER_TEMPS``, exécution 198), rapportés
#: à ses 95 cas (``deliverable_items`` de ``dh_ui_db``, lecture seule, 23/12/2026).
UC_OLIVIA_MESURES = 95


def estimer_par_choix(db: Session, execution, nb_exigences: int, router=None) -> Dict[str, object]:
    """S7 — ce que coûte la suite du SDS selon le nombre de cas par exigence (1, 2 ou 3) : Olivia, puis
    Emma, Marcus, Elena, les autres experts et le juge. Le nombre de cas est le MAXIMUM demandé à
    Olivia (exigences × choix) ; le coût est donc un ordre de grandeur haut, dit comme tel à l'écran."""
    from app.models.user import User
    from app.services.consentement_opus_service import JETONS_PREMIER_TEMPS
    from app.services.llm_router_service import get_llm_router
    from app.services.noms_cas_usage import CAS_PAR_EXIGENCE_CHOIX, CAS_PAR_EXIGENCE_DEFAUT
    router = router or get_llm_router()
    user = db.get(User, execution.user_id)
    palier = (user.subscription_tier if user else None) or "free"
    choix = choix_suite(db, execution)
    opus = choix != CHOIX_REPLI
    modele = _modele_servi(db, router, _modele(router, "ba", palier), CHOIX_OPUS if opus else CHOIX_REPLI)
    tarif = _tarif(db, modele)
    options = []
    for n in CAS_PAR_EXIGENCE_CHOIX:
        cas = nb_exigences * n
        suite = estimer(db, palier, cas, opus=opus, router=router)
        olivia = _credits_mesures(tarif, JETONS_PREMIER_TEMPS["olivia"].a_l_echelle(cas, UC_OLIVIA_MESURES))
        options.append({"cas_par_exigence": n, "uc_max": cas, "credits": suite.credits + olivia,
                        "credits_olivia": olivia, "credits_suite": suite.credits})
    return {"exigences": nb_exigences, "defaut": CAS_PAR_EXIGENCE_DEFAUT, "variante": CHOIX_OPUS if opus else CHOIX_REPLI,
            "options": options}
