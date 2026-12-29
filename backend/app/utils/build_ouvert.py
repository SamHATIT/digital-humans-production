"""29/12/2026 — l'interrupteur du BUILD (décision de Sam : le SDS ouvre en premier, le BUILD en phase deux).

`DH_BUILD_ENABLED=false` ferme le BUILD de toute la plateforme : routes, traitement de fond, achat du palier Team, interface. Absent :
rien ne change (le profil de `llm_routing.yaml` décide). Valeur illisible : fermé, et dit. Il n'existait aucun réglage : en profil
`cloud`, un compte Team pouvait lancer un BUILD.
"""
import logging
import os

from fastapi import HTTPException

logger = logging.getLogger(__name__)
VARIABLE = "DH_BUILD_ENABLED"
MESSAGE = "La construction (BUILD) n'est pas encore ouverte. Votre SDS est complet et reste disponible."


def build_ouvert() -> bool:
    brut = os.environ.get(VARIABLE)
    if brut is None:
        return True
    v = brut.strip().lower()
    if v not in ("true", "1", "false", "0"):
        logger.error("%s=%r illisible (true ou false attendu) : BUILD fermé", VARIABLE, brut)
    return v in ("true", "1")


def exiger_build_ouvert() -> None:
    if not build_ouvert():
        raise HTTPException(status_code=403, detail={"error": "build_disabled", "code": "build_disabled", "message": MESSAGE})
