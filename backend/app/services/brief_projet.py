"""Le brief du client d'un projet : une seule source, nommée (mission plateforme Fontanel, §2).

Défaut constaté (exécution 200, projet 140) : `projects.description` s'arrête à « On veut passer
sur Salesforce pour : » (317 caractères). Ce n'est pas une coupe : l'assistant de création
(`frontend/src/lib/wizardPayload.ts`, `buildProjectPayload`) écrit dans `description` le seul
champ « description » du formulaire, et compose dans `business_requirements` le brief complet
(description + « ## Contexte » + « ## Objectifs métier » + « ## Contraintes »). La liste numérotée
était saisie dans le champ « Objectifs métier ». Les lecteurs qui prenaient `description` pour le
brief (contexte des sections du SDS, écriture d'Emma, experts, résumé de reprise, chat de Sophie)
ne voyaient donc que l'introduction.

Règle : le brief est `business_requirements` ; à défaut `requirements_text` ; à défaut une
`description` substantielle, avec un avertissement journalisé (BR-FOOTGUN-FIX, inchangé).
`description` reste la courte description du projet, jamais le brief quand le brief existe.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

# BR-FOOTGUN-FIX : en dessous de ce seuil, `description` n'est pas considérée comme un brief.
BR_BRIEF_MIN_CHARS = 120


@dataclass(frozen=True)
class Brief:
    texte: str
    #: Colonne d'où vient le texte (`business_requirements`, `requirements_text`, `description`)
    #: ou "" si aucun brief exploitable.
    source: str


def resoudre_brief(
    business_requirements: Optional[str],
    requirements_text: Optional[str],
    description: Optional[str],
    project_id=None,
    execution_id=None,
) -> Brief:
    """Le brief à partir des trois colonnes, dans l'ordre de la règle ci-dessus."""
    br = (business_requirements or "").strip()
    if br:
        return Brief(br, "business_requirements")
    rt = (requirements_text or "").strip()
    if rt:
        logger.info("[BR-FOOTGUN] business_requirements vide — repli sur requirements_text")
        return Brief(rt, "requirements_text")
    desc = (description or "").strip()
    if len(desc) >= BR_BRIEF_MIN_CHARS:
        logger.warning(
            "[BR-FOOTGUN] brief absent de business_requirements/requirements_text mais "
            "description contient %d caractères (projet=%s, exec=%s). Repli sur description "
            "pour éviter 0 BR — PLACER LE BRIEF DANS business_requirements.",
            len(desc), project_id, execution_id,
        )
        return Brief(desc, "description")
    logger.warning(
        "[BR-FOOTGUN] aucun brief exploitable (business_requirements/requirements_text/"
        "description vides ou trop courts) — l'extraction des BR retournera probablement 0 "
        "(projet=%s, exec=%s).",
        project_id, execution_id,
    )
    return Brief("", "")


def brief_du_projet(project, execution_id=None) -> Brief:
    """Le brief complet d'un objet `Project` (ou tout objet portant les trois colonnes)."""
    return resoudre_brief(
        getattr(project, "business_requirements", None),
        getattr(project, "requirements_text", None),
        getattr(project, "description", None),
        project_id=getattr(project, "id", None),
        execution_id=execution_id,
    )


def bloc_brief(project, plafond: Optional[int] = None, troncatures: Optional[list] = None) -> str:
    """Bloc de prompt « Brief du client » ; une coupe éventuelle est annoncée, jamais muette."""
    brief = brief_du_projet(project)
    if not brief.texte:
        return "Brief du client : aucun brief enregistré pour ce projet."
    valeur = brief.texte
    entete = f"Brief du client ({brief.source}, {len(valeur)} caractères) :\n"
    if plafond is None or len(valeur) <= plafond:
        return entete + valeur
    reste = len(valeur) - plafond
    if troncatures is not None:
        troncatures.append(f"brief : {reste} caractères sur {len(valeur)} non montrés")
    return (entete + valeur[:plafond]
            + f"\n[… brief tronqué : {reste} caractères sur {len(valeur)} non montrés]")
