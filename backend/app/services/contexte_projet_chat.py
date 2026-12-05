"""Contexte du projet donné à Sophie et Marcus dans le chat d'exécution (lot B2 UI adaptative, F1).

Constat du lot B (RAPPORT_UI_LOT_B.md §5, point 3) : le chat d'exécution ne donnait à
l'agent les données du projet que si un ``deliverable_id`` était passé ; les questions
de cadrage de Sophie redemandaient ce que le brief disait déjà.

Ce module construit un contexte BORNÉ :

- Sophie : le brief du projet et les BR extraites (identifiant, priorité, titre) ;
- Marcus : les BR et le résumé de sa conception (objets, décisions, risques), quand
  ils existent — le dire quand ils n'existent pas.

Chaque partie a un plafond en caractères ; le tout est mesuré (caractères, jetons
estimés). Une troncature est DITE dans le texte remis au modèle et au journal, jamais
silencieuse. Cloisonnement : le projet est celui que la route a déjà vérifié comme
appartenant à l'utilisateur ; BR et livrables sont filtrés sur ce projet ET cette
exécution.

Appelé seulement interrupteur ``DH_OPENUI_CHAT`` activé (``hitl_routes._tour_agent``) :
interrupteur coupé, le chat reste celui de la référence du lot B.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

PLAFOND_BRIEF = 4000
PLAFOND_BR = 4000
PLAFOND_CONCEPTION = 3000
PLAFOND_TOTAL = PLAFOND_BRIEF + PLAFOND_BR + PLAFOND_CONCEPTION
LONGUEUR_TITRE_BR = 110
LONGUEUR_DECISION = 240
#: Estimation, pas un comptage : ~4 caractères par jeton (ordre de grandeur pour le
#: français et l'anglais ; le comptage réel se fera sur Anthropic le 04/12).
CARACTERES_PAR_JETON = 4

LIVRABLE_CONCEPTION = "architect_solution_design"


@dataclass
class ContexteProjet:
    texte: str
    caracteres: int = 0
    jetons_estimes: int = 0
    troncatures: list[str] = field(default_factory=list)


def _couper(texte: str, longueur: int) -> str:
    texte = " ".join((texte or "").split())
    return texte if len(texte) <= longueur else texte[: longueur - 1].rstrip() + "…"


def _brief(project, troncatures: list[str]) -> str:
    # Même ordre de priorité que l'extraction des BR (resolve_brief_text) :
    # business_requirements, puis requirements_text, puis description.
    for champ in ("business_requirements", "requirements_text", "description"):
        valeur = (getattr(project, champ, None) or "").strip()
        if valeur:
            break
    else:
        return "Brief du client : aucun brief enregistré pour ce projet."
    entete = f"Brief du client ({champ}, {len(valeur)} caractères) :\n"
    if len(valeur) <= PLAFOND_BRIEF:
        return entete + valeur
    reste = len(valeur) - PLAFOND_BRIEF
    troncatures.append(f"brief : {reste} caractères sur {len(valeur)} non montrés")
    return (entete + valeur[:PLAFOND_BRIEF]
            + f"\n[… brief tronqué : {reste} caractères sur {len(valeur)} non montrés]")


def _exigences(db: Session, project_id: int, execution_id: int, troncatures: list[str]) -> str:
    from app.models.business_requirement import BRStatus, BusinessRequirement

    brs = (
        db.query(BusinessRequirement)
        .filter(
            BusinessRequirement.project_id == project_id,
            BusinessRequirement.execution_id == execution_id,
            BusinessRequirement.status != BRStatus.DELETED,
        )
        .order_by(BusinessRequirement.order_index, BusinessRequirement.id)
        .all()
    )
    if not brs:
        return "Exigences (BR) : aucune exigence extraite pour cette exécution."
    lignes, taille = [], 0
    for br in brs:
        priorite = getattr(br.priority, "value", br.priority) or "?"
        ligne = f"- {br.br_id} | {str(priorite).upper()} | {_couper(br.requirement, LONGUEUR_TITRE_BR)}"
        if taille + len(ligne) + 1 > PLAFOND_BR:
            break
        lignes.append(ligne)
        taille += len(ligne) + 1
    entete = f"Exigences extraites ({len(brs)}) — identifiant | priorité | titre :\n"
    texte = entete + "\n".join(lignes)
    if len(lignes) < len(brs):
        manque = len(brs) - len(lignes)
        troncatures.append(f"BR : {manque} exigences sur {len(brs)} non montrées")
        texte += (f"\n[… {manque} exigences sur {len(brs)} non montrées "
                  f"(plafond de {PLAFOND_BR} caractères)]")
    return texte


def _objets(liste: Any) -> str:
    noms = []
    for o in liste or []:
        if isinstance(o, dict) and o.get("api_name"):
            noms.append(f"{o['api_name']} ({o['label']})" if o.get("label") else o["api_name"])
    return ", ".join(noms) or "aucun"


def _conception(db: Session, execution_id: int, troncatures: list[str]) -> str:
    # F1.3 (05/12/2026) : la conception EN VIGUEUR (la révisée si elle existe) — avant,
    # `== architect_solution_design` : Marcus discutait de sa conception d'avant révision.
    from app.services.version_en_vigueur import conception_en_vigueur

    livrable = conception_en_vigueur(db, execution_id)
    if not livrable:
        return "Conception de Marcus : aucune conception enregistrée pour cette exécution."
    try:
        brut = json.loads(livrable.content or "")
        contenu = brut.get("content", brut) if isinstance(brut, dict) else None
    except (json.JSONDecodeError, TypeError):
        contenu = None
    if not isinstance(contenu, dict):
        # Le livrable existe mais n'est pas lisible en JSON : on le dit, on ne devine pas.
        return ("Conception de Marcus : livrable présent mais illisible "
                "(pas au format JSON attendu) — résumé non disponible.")

    modele = contenu.get("data_model") or {}
    parties = [f"Conception de Marcus (en vigueur : {livrable.deliverable_type}, livrable {livrable.id}) :"]
    if contenu.get("title"):
        parties.append(f"Titre : {_couper(contenu['title'], 200)}")
    parties.append(f"Objets standard : {_objets(modele.get('standard_objects'))}")
    parties.append(f"Objets personnalisés : {_objets(modele.get('custom_objects'))}")
    decisions = [d for d in (contenu.get("design_principles") or []) if isinstance(d, str)]
    if decisions:
        parties.append("Décisions de conception :")
        parties += [f"- {_couper(d, LONGUEUR_DECISION)}" for d in decisions]
    risques = [r.get("risk") for r in (contenu.get("risks") or []) if isinstance(r, dict) and r.get("risk")]
    if risques:
        parties.append("Risques :")
        parties += [f"- {_couper(r, LONGUEUR_DECISION)}" for r in risques]

    texte = "\n".join(parties)
    if len(texte) > PLAFOND_CONCEPTION:
        reste = len(texte) - PLAFOND_CONCEPTION
        troncatures.append(f"conception : {reste} caractères sur {len(texte)} non montrés")
        texte = (texte[:PLAFOND_CONCEPTION]
                 + f"\n[… résumé de conception tronqué : {reste} caractères sur {len(texte)} non montrés]")
    return texte


def construire(db: Session, project, execution_id: int, agent_id: str) -> ContexteProjet:
    """Contexte borné et mesuré pour ``agent_id`` (sophie ou marcus)."""
    troncatures: list[str] = []
    if agent_id == "sophie":
        parties = [_brief(project, troncatures), _exigences(db, project.id, execution_id, troncatures)]
    elif agent_id == "marcus":
        parties = [_exigences(db, project.id, execution_id, troncatures),
                   _conception(db, execution_id, troncatures)]
    else:
        raise ValueError(f"contexte du projet non défini pour l'agent {agent_id!r}")
    texte = "\n\n".join(parties)
    caracteres = len(texte)
    contexte = ContexteProjet(
        texte=texte,
        caracteres=caracteres,
        jetons_estimes=-(-caracteres // CARACTERES_PAR_JETON),
        troncatures=troncatures,
    )
    logger.info(
        "[Contexte chat] exécution %s, %s : %d caractères, ~%d jetons estimés ; %s",
        execution_id, agent_id, contexte.caracteres, contexte.jetons_estimes,
        ("tronqué — " + " ; ".join(troncatures)) if troncatures else "non tronqué",
    )
    return contexte

