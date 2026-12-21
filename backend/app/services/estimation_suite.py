"""Coût estimé de « la suite » d'une exécution, d'après le nombre de cas d'usage retenus.

Mission porte des cas d'usage (20/12/2026, décision de Sam §0.2) : en tête de la revue des UC,
« N cas d'usage → environ X crédits pour la suite (Emma, Marcus, Elena, juge) », recalculé à chaque
cas retiré ou fusionné. Aucun chiffre inventé : chaque part vient d'une mesure.

Formule, pour ``N`` cas d'usage retenus :

    X(N) = Emma(N) + Marcus(N) + Juge + WBS(N) + Elena(N) + Autres experts(N)

- **Emma(N), Marcus(N)** : la MOYENNE mesurée sur les exécutions 200 et 201 (décision de Sam du
  21/12/2026, 11 h 09 : « afficher la moyenne mesurée ») — jetons des deux exécutions cumulés, divisés
  par leurs 132 UC (:data:`JETONS_MOYENS_PAR_UC`), au tarif du modèle qui les servira : Opus si le
  client l'a accepté (ou s'il doit encore répondre : variante « Opus » de la porte), le repli sinon.
  Le montant du second temps (``proposer_second_temps``) reste au PLUS HAUT ratio des deux : c'est un
  plafond, un peu au-dessus de l'en-tête (≈ 5 % pour Emma et Marcus à 65 UC).
- **Juge** : la moyenne de ses deux appels mesurés (:data:`JETONS_JUGE_MOYEN`) ; ne dépend pas de N.
  0 si la porte de qualité est coupée. La réserve du juge dans le consentement reste l'estimation
  haute de son appel (il n'en fait qu'un, compté à sa borne haute faute de mesure).
- **WBS(N), Elena(N), Autres experts(N)** : jetons mesurés sur le grand livre de l'exécution 201
  (65 UC, ``credit_transactions``, ``dh_ui_db`` en lecture seule le 20/12/2026 :
  docs/missions/preuves-porte-uc/mesure_suite_par_uc.py et son résultat
  ``mesure_suite_par_uc_20261220.json``), mis à l'échelle ``× N / 65`` (arrondi supérieur, comme
  le consentement), au tarif du modèle que le routage sert à chacun (Sonnet aujourd'hui). La 201
  donne le plus fort ratio des trois parts parmi les passes complètes mesurées (200, dernière passe :
  WBS 31,4, Elena 59,0, autres 14,5 crédits par UC ; 201 : 32,4, 59,3 et 15,3).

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

#: Mesure du 20/12/2026, exécution 201 (65 UC) : jetons de la composante, et le nombre d'UC.
UC_REFERENCE = 65
EXECUTION_REFERENCE = 201
EXECUTIONS_MESUREES = (200, 201)
JETONS_SUITE_PAR_UC: Dict[str, Jetons] = {
    # Marcus, tâche « wbs » (routage_par_tache) : 7 lots + 7 passes.
    "wbs": Jetons(entree=140_189, sortie=376_471, lus=199_410, ecrits=33_235, appels=14),
    # Elena (qa_tester) : un appel d'ensemble + 11 lots de cas de test.
    "elena": Jetons(entree=451_404, sortie=677_040, lus=47_040, ecrits=4_704, appels=12),
    # Aisha (data_migration), Jordan (devops), Lucas (trainer) : un appel chacun.
    "autres_experts": Jetons(entree=237_118, sortie=151_025, appels=3),
}
#: En-tête — moyenne mesurée d'Emma et de Marcus (décision de Sam du 21/12/2026) : jetons des appels
#: ``charge`` sur claude-opus-5-5 des exécutions 200 (67 UC) et 201 (65 UC) cumulés, sur 132 UC.
#: Emma : 145 327 + 152 410 en entrée, 63 002 + 78 474 en sortie, 2 + 2 appels ; Marcus : 361 534 +
#: 281 058, 200 934 + 191 478, 4 + 4 appels. Aucun jeton de cache sur ces appels.
UC_MOYENNE = 67 + 65
JETONS_MOYENS_PAR_UC: Dict[str, Jetons] = {
    "emma": Jetons(entree=297_737, sortie=141_476, appels=4),
    "marcus": Jetons(entree=642_592, sortie=392_412, appels=8),
}
#: Juge de qualité : ses deux appels (200 : 323 875 / 10 269 ; 201 : 329 630 / 15 444), à diviser par 2.
JETONS_JUGE_MOYEN = Jetons(entree=653_505, sortie=25_713, appels=2)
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
    return _credits_mesures(_tarif(db, modele), JETONS_JUGE_MOYEN.a_l_echelle(1, 2)), modele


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
