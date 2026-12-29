"""Correctifs Vauclerc — lot D : la fiche projet en vigueur, relue au démarrage de chaque agent.

Constat (exécution 198) : le projet 138 a été corrigé en « Manufacturing Cloud » pendant
l'exécution, et le SDS final affichait « Produit Salesforce : Service Cloud ». La valeur venait
du texte `business_requirements` écrit à la création par l'assistant ; rien ne garantissait que
les agents lisent la colonne à jour.

Décision de Sam (07/12, 19 h 09) : « on peut faire des change request à n'importe quelle étape,
donc il faut que chaque agent le lise en démarrant ou que le contenu soit mis à jour dans le
cache si on utilise le cache ».

Choix : RELIRE à chaque appel d'agent plutôt qu'invalider un cache. Il n'y a pas de cache de la
fiche à invalider côté orchestrateur. Le seul « cache » est la session SQLAlchemy, dont l'objet
`Project` peut être périmé. Et une lecture de colonnes coûte une requête par appel d'agent,
négligeable devant un appel LLM. La lecture passe par un SELECT de colonnes, pas par l'objet en
session : elle voit la dernière valeur validée, quel que soit l'état de la session.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

ENTETE = "PROJECT SHEET IN FORCE"
CHAMPS = ("name", "salesforce_product", "project_type", "language", "expected_users",
          "expected_data_volume", "compliance_requirements", "sf_connected")


def type_de_projet(organization_type: Optional[str]) -> str:
    """29/12/2026 : le point de départ choisi au cadrage n'arrivait pas jusqu'aux agents ; `project_type` restait à sa
    valeur par défaut, « greenfield », même pour une org existante."""
    texte = str(organization_type or "").lower()
    return "existing" if "existing" in texte or "migration" in texte else "greenfield"


def lire(db, project_id: int) -> Dict[str, Any]:
    """Valeurs actuelles de la fiche (SELECT de colonnes, hors cache de session).

    Raises:
        LookupError: projet introuvable (rien n'est deviné).
    """
    from sqlalchemy import select
    from app.models.project import Project
    colonnes = [getattr(Project, c) for c in CHAMPS]
    ligne = db.execute(select(*colonnes).where(Project.id == project_id)).first()
    if ligne is None:
        raise LookupError(f"projet {project_id} introuvable : fiche non lue")
    return dict(zip(CHAMPS, ligne))


def est_greenfield(fiche: Dict[str, Any]) -> bool:
    return str(fiche.get("project_type") or "").strip().lower() == "greenfield"


def bloc_prompt(fiche: Dict[str, Any]) -> str:
    """Bloc pour le prompt d'un agent : la fiche fait foi sur le brief initial."""
    lignes = [f"## {ENTETE}",
              "(Read from the database at the start of this call. If the launch brief or an earlier "
              "input says otherwise, THIS sheet prevails: it may have been changed by a change request.)"]
    if fiche.get("name"):
        lignes.append(f"- Project: {fiche['name']}")
    if fiche.get("salesforce_product"):
        lignes.append(f"- Salesforce product: {fiche['salesforce_product']}")
    if est_greenfield(fiche) and fiche.get("sf_connected"):
        lignes.append("- Project type: a Salesforce org of the client is connected. What it already contains is read in the "
                      "current state analysis and must be preserved. Do not assume that it is empty.")
    elif est_greenfield(fiche):
        lignes.append("- Project type: greenfield — there is NO existing Salesforce org. Do not describe "
                      "a current org of the client (edition, licences, existing objects) as if it existed; "
                      "any standard baseline is a reference for a new org, not the client's org.")
    elif fiche.get("project_type"):
        lignes.append(f"- Project type: {fiche['project_type']} (existing Salesforce org)")
    for cle, libelle in (("language", "Language of the client deliverables"),
                         ("expected_users", "Expected users"),
                         ("expected_data_volume", "Expected data volume"),
                         ("compliance_requirements", "Compliance requirements")):
        if fiche.get(cle):
            lignes.append(f"- {libelle}: {fiche[cle]}")
    return "\n".join(lignes)
