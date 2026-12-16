"""Revue de l'atelier : les gestes sur les décisions d'architecture (mission plateforme Fontanel, §4).

Défaut (exécution 200, 16/12/2026) : dans le studio, Valider / Annoter / Demander une reprise de
l'atelier (`frontend/src/studio/Atelier.tsx`) n'envoyaient qu'un message au chat de Marcus ; la
révision (`resume_architecture_task` → `retour_client`) ne lit que la décision de la porte
(`validation_history`). Sur la 200 : porte approuvée à 14:17:21 avec `annotations: null`, puis
« I validate AD-03 » … « AD-10 » envoyés au chat entre 14:17:42 et 14:19:56. Rien n'était
enregistré.

Ici : tant que l'exécution attend la porte d'architecture, chaque geste de l'atelier sur une
décision AD-xx est une `AnnotationStructuree` (type `architecture`) rangée dans
`executions.revue_atelier` (une entrée par décision, le dernier geste remplace le précédent).
`/resume` (approuver ou demander la révision) fusionne ces annotations dans la décision de la
porte (`validation_history`), où `retour_client` les relit, puis vide la revue : une seule liste.

Gestes → annotation :
- Valider             → statut `ok`, sans commentaire ;
- Annoter             → statut `ok`, avec commentaire (remarque relue par Marcus à la révision) ;
- Demander une reprise → statut `a_modifier`, commentaire obligatoire.

Hors porte (exécution qui n'attend pas l'architecture) : refus nommé, rien n'est rangé.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy.orm.attributes import flag_modified

from app.models.execution import Execution, ExecutionStatus
from app.services import version_en_vigueur
from app.services.retour_client import AnnotationStructuree, AnnotationsRefusees

#: Identifiant d'une décision d'architecture (`data_model.architecture_decisions[].id`).
MOTIF_DECISION = re.compile(r"^AD-\d{1,3}$")


class PorteFermee(ValueError):
    """L'exécution n'attend pas la porte d'architecture : un geste ne serait relu par personne."""


class DecisionInconnue(ValueError):
    """L'élément n'est pas une décision de la conception en vigueur."""


def porte_ouverte(execution: Execution) -> bool:
    return execution.status == ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION


def ids_decisions(db, execution_id: int) -> List[str]:
    """Identifiants des décisions d'architecture de la conception en vigueur."""
    livrable = version_en_vigueur.conception_en_vigueur(db, execution_id)
    if livrable is None:
        return []
    try:
        brut = json.loads(livrable.content or "") if isinstance(livrable.content, str) else livrable.content
    except (json.JSONDecodeError, TypeError):
        return []
    contenu = brut.get("content", brut) if isinstance(brut, dict) else {}
    modele = contenu.get("data_model") if isinstance(contenu, dict) else None
    decisions = (modele or {}).get("architecture_decisions") or []
    return [str(d.get("id")) for d in decisions if isinstance(d, dict) and d.get("id")]


def lire(execution: Execution) -> List[dict]:
    """Les annotations de la revue, dans l'ordre des identifiants."""
    revue = execution.revue_atelier or {}
    return [revue[k] for k in sorted(revue, key=_cle_tri)]


def _cle_tri(element_id: str):
    m = re.search(r"(\d+)$", element_id)
    return (int(m.group(1)) if m else 0, element_id)


def poser_geste(db, execution: Execution, element_id: str, statut: str,
                commentaire: Optional[str]) -> dict:
    """Range (ou remplace) l'annotation d'une décision. Lève `PorteFermee`, `DecisionInconnue`,
    ou `ValueError` (pydantic) si la forme est fausse (reprise sans commentaire, statut inconnu)."""
    if not porte_ouverte(execution):
        raise PorteFermee(
            f"l'exécution {execution.id} n'attend pas la validation de l'architecture "
            f"(statut {getattr(execution.status, 'value', execution.status)}) : ce geste ne serait relu par personne"
        )
    if not MOTIF_DECISION.match(element_id or "") or element_id not in ids_decisions(db, execution.id):
        raise DecisionInconnue(
            f"{element_id!r} n'est pas une décision d'architecture de la conception en vigueur"
        )
    annotation = AnnotationStructuree(
        element_id=element_id, type_livrable="architecture", statut=statut,
        commentaire=(commentaire or "").strip() or None,
    ).model_dump()
    revue = dict(execution.revue_atelier or {})
    revue[element_id] = {**annotation, "at": datetime.now(timezone.utc).isoformat()}
    execution.revue_atelier = revue
    flag_modified(execution, "revue_atelier")
    db.commit()
    return revue[element_id]


def retirer_geste(db, execution: Execution, element_id: str) -> None:
    if not porte_ouverte(execution):
        raise PorteFermee(f"l'exécution {execution.id} n'attend pas la validation de l'architecture")
    revue = dict(execution.revue_atelier or {})
    if revue.pop(element_id, None) is not None:
        execution.revue_atelier = revue or None
        flag_modified(execution, "revue_atelier")
        db.commit()


def fusionner(execution: Execution, annotations) -> Optional[list]:
    """Annotations de la décision de porte = celles de la salle + celles de l'atelier.

    Un même élément des deux côtés est refusé (deux états qui divergeraient). Un texte libre de
    la salle ne se mélange pas à des annotations structurées : refusé aussi, en le disant.
    """
    atelier = [{k: v for k, v in a.items() if k != "at"} for a in lire(execution)]
    if not atelier:
        return annotations
    if isinstance(annotations, str) and annotations.strip():
        raise AnnotationsRefusees(
            "un commentaire libre ne peut pas accompagner les gestes de l'atelier : "
            "écrivez-le comme commentaire sur l'architecture dans son ensemble"
        )
    salle = list(annotations or []) if not isinstance(annotations, str) else []
    ids_salle = {a.get("element_id") if isinstance(a, dict) else a.element_id for a in salle}
    doublons = sorted(ids_salle & {a["element_id"] for a in atelier})
    if doublons:
        raise AnnotationsRefusees(
            f"{', '.join(doublons)} annoté(s) à la fois dans l'atelier et dans la salle : gardez un seul geste"
        )
    return salle + atelier


def vider(db, execution: Execution) -> None:
    """La décision de la porte porte désormais ces états : la revue est consommée."""
    if execution.revue_atelier:
        execution.revue_atelier = None
        flag_modified(execution, "revue_atelier")
        db.commit()


def compter(annotations: List[dict]) -> Dict[str, int]:
    return {
        "valide": sum(1 for a in annotations if a["statut"] == "ok" and not a.get("commentaire")),
        "annote": sum(1 for a in annotations if a["statut"] == "ok" and a.get("commentaire")),
        "reprise": sum(1 for a in annotations if a["statut"] == "a_modifier"),
    }
