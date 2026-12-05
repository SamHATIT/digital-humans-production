"""Mission UI-S — routes du studio en conversation (nouvelles, sans toucher aux
routes du chat de la mission F1).

- ``GET  /api/studio/executions/{id}/activite``                 (S2)
- ``GET  /api/studio/executions/{id}/consommation-opus``        (S7)
- ``POST /api/studio/executions/{id}/consentement-complementaire`` (S7)

Cloisonnement : ``verify_execution_access`` (404 sur l'exécution d'un autre
compte, comme le chat).
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.services.studio_activite import construire_activite
from app.services.studio_consentement import (
    ComplementRefuse,
    ComplementsIndisponibles,
    enregistrer_complement,
    lire_consommation,
)
from app.utils.dependencies import get_current_user
from app.utils.ownership import verify_execution_access

router = APIRouter(prefix="/api/studio/executions", tags=["studio-fil"])


@router.get("/{execution_id}/activite")
def activite(execution_id: int, db: Session = Depends(get_db),
             current_user: User = Depends(get_current_user)):
    execution = verify_execution_access(execution_id, current_user.id, db)
    return construire_activite(db, execution)


@router.get("/{execution_id}/consommation-opus")
def consommation_opus(execution_id: int, db: Session = Depends(get_db),
                      current_user: User = Depends(get_current_user)):
    verify_execution_access(execution_id, current_user.id, db)
    return lire_consommation(db, execution_id)


class ComplementDemande(BaseModel):
    decision: Literal["supplement_accepte", "bascule_sonnet"]
    credits_supplementaires: int = Field(ge=0)
    texte_version: str = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def _coherent(self):
        if self.decision == "supplement_accepte" and self.credits_supplementaires <= 0:
            raise ValueError("un supplément accepté porte un montant positif")
        if self.decision == "bascule_sonnet" and self.credits_supplementaires != 0:
            raise ValueError("une bascule sur Sonnet ne porte aucun montant")
        return self


@router.post("/{execution_id}/consentement-complementaire", status_code=201)
def consentement_complementaire(execution_id: int, corps: ComplementDemande,
                                db: Session = Depends(get_db),
                                current_user: User = Depends(get_current_user)):
    verify_execution_access(execution_id, current_user.id, db)
    try:
        ligne = enregistrer_complement(db, current_user.id, execution_id, corps.decision,
                                       corps.credits_supplementaires, corps.texte_version)
    except ComplementRefuse as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ComplementsIndisponibles as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"id": ligne.id, "decision": ligne.decision,
            "credits_supplementaires": ligne.credits_supplementaires,
            "consommes_au_moment": ligne.consommes_au_moment,
            "plafond_avant": ligne.plafond_avant, "texte_version": ligne.texte_version,
            "at": ligne.created_at.isoformat() if ligne.created_at else None}
