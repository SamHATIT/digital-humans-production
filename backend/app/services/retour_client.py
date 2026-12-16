"""
Retour du client sur un livrable — validation element par element, relue par
l'agent qui relance (UI adaptative, lot A / A3, 02/12/2026).

Avant ce module, les annotations d'un rejet etaient ecrites dans
`execution.validation_history` et personne ne les relisait
(`validation_gate_routes._tracer_annotations_non_relues`). Ici :

- `AnnotationStructuree` : le contrat d'une annotation (`element_id`,
  `type_livrable`, `statut`, `commentaire`). Le texte libre de l'interface
  historique reste accepte.
- `verifier_annotations` : refuse ce que personne ne relira (regle 6) — un type
  de livrable sans agent relance sur ce chemin, une section d'architecture
  inconnue, une approbation qui porte des elements « a modifier ».
- `retour_client_pour` : lit la **derniere** decision de l'historique et rend le
  bloc a ajouter au prompt de l'agent relance, ou `None`.
- `ajouter_retour_client` : le seul point ou les agents ajoutent ce bloc.
- `sections_a_reviser` : les sections d'architecture commentees sont revisees
  par Marcus meme si Emma n'y voit pas d'ecart.

Ce qui reste hors d'atteinte, et pourquoi :

- **SDS (`after_sds_generation`)** : la phase 5 rend le document depuis la base
  (`build_sds`, aucun appel LLM). Un commentaire de section n'a aucun prompt
  ou aller : il est refuse en structure, et le texte libre est trace comme non
  relu.
- **BUILD (`after_build_code`)** : la relance remet les taches en attente ; les
  agents BUILD ne lisent pas l'historique. Meme traitement.
- **Use cases d'Olivia** : aucun chemin de reprise ne relance Olivia une fois
  les UC produits (la porte d'architecture relance Marcus). Le type est
  reconnu mais refuse sur toutes les portes, en le disant.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Iterable, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

logger = logging.getLogger(__name__)

ENTETE = "RETOUR DU CLIENT"

TypeLivrable = Literal[
    "business_requirement", "use_case", "architecture", "expert_spec", "sds_section"
]
Statut = Literal["ok", "a_modifier"]

#: Sections de la conception de Marcus que le mode `patch` sait reviser
#: (cles de premier niveau de `architect_solution_design.content`).
SECTIONS_ARCHITECTURE = (
    "data_model",
    "automation_design",
    "security_model",
    "integration_points",
    "ui_components",
    "reporting",
    "queues",
    "technical_considerations",
    "risks",
    "uc_traceability",
)
#: `element_id` d'un commentaire qui porte sur toute l'architecture.
ARCHITECTURE_GLOBALE = "architecture"

EXPERTS = ("qa", "devops", "data", "trainer")

#: Pour chaque porte : les types d'annotation qu'un agent relira, les agents
#: qui relisent le texte libre, et si la relecture exige un rejet.
#: `after_br_extraction` est particuliere : valider les BR relance Olivia, et
#: ses commentaires guident la generation des UC — il n'y a pas de « rejet ».
PORTES: Dict[str, Dict[str, Any]] = {
    "after_br_extraction": {
        "types": {"business_requirement"},
        "texte_libre": ("ba",),
        "sur_rejet_seulement": False,
    },
    "after_architecture": {
        "types": {"architecture"},
        "texte_libre": ("architect",),
        "sur_rejet_seulement": True,
    },
    "after_expert_specs": {
        "types": {"expert_spec"},
        "texte_libre": EXPERTS,
        "sur_rejet_seulement": True,
    },
    "after_sds_generation": {"types": set(), "texte_libre": (), "sur_rejet_seulement": True},
    "after_build_code": {"types": set(), "texte_libre": (), "sur_rejet_seulement": True},
}

#: (agent, mode) des appels qui sont une relance apres retour client. Les autres
#: appels du meme agent (Marcus en `wbs`, Emma en `validate`...) ne recoivent rien.
RELANCES = {
    ("ba", None),
    ("ba", "generate_uc"),
    ("architect", "patch"),
    ("architect", "fix_gaps"),
    ("qa", "spec"),
    ("devops", "spec"),
    ("data", "spec"),
    ("trainer", "sds_strategy"),
}

RAISONS_REFUS_TYPE = {
    "sds_section": (
        "le SDS est rendu depuis la base sans appel LLM (phase 5, build_sds) : "
        "aucun agent ne relirait ce commentaire"
    ),
    "use_case": (
        "aucun chemin de reprise ne relance Olivia une fois les use cases produits : "
        "commentez la BR correspondante a la validation des BR"
    ),
}


class AnnotationStructuree(BaseModel):
    """Une annotation sur un element de livrable."""

    model_config = ConfigDict(extra="forbid")

    element_id: str = Field(min_length=1, max_length=200)
    type_livrable: TypeLivrable
    statut: Statut
    commentaire: Optional[str] = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def _a_modifier_exige_un_commentaire(self):
        if self.statut == "a_modifier" and not (self.commentaire or "").strip():
            raise ValueError(
                f"{self.element_id} : un element « a modifier » doit porter un commentaire"
            )
        return self


Annotations = Union[str, List[AnnotationStructuree], None]


class AnnotationsRefusees(ValueError):
    """Annotations qu'aucun agent ne relirait sur ce chemin."""


# --------------------------------------------------------------------------
# Verification a la soumission
# --------------------------------------------------------------------------

def _en_dicts(annotations) -> Union[str, List[dict], None]:
    if annotations is None:
        return None
    if isinstance(annotations, str):
        return annotations.strip() or None
    sortie = []
    for a in annotations:
        if isinstance(a, AnnotationStructuree):
            sortie.append(a.model_dump())
        else:
            sortie.append(AnnotationStructuree(**a).model_dump())
    return sortie or None


#: Mission plateforme Fontanel (§4) : une décision d'architecture (« AD-06 ») vit dans
#: `data_model.architecture_decisions` ; c'est le patch de `data_model` qui la révise.
_DECISION_ARCHITECTURE = re.compile(r"^AD-\d{1,3}$")


def _section(element_id: str) -> str:
    tete = element_id.split(":", 1)[0].strip()
    return "data_model" if _DECISION_ARCHITECTURE.match(tete) else tete


def agent_cible(annotation: dict) -> Optional[str]:
    """L'agent qui relit une annotation structuree."""
    t = annotation.get("type_livrable")
    if t == "business_requirement":
        return "ba"
    if t == "architecture":
        return "architect"
    if t == "expert_spec":
        tete = _section(annotation.get("element_id", ""))
        return tete if tete in EXPERTS else None
    return None


def verifier_annotations(gate: str, approved: bool, annotations) -> Union[str, List[dict], None]:
    """Normalise et verifie des annotations pour une porte. Leve
    `AnnotationsRefusees` pour tout ce qui ne serait relu par personne."""
    if gate not in PORTES:
        raise AnnotationsRefusees(f"porte inconnue : {gate!r}")
    normalisees = _en_dicts(annotations)
    if normalisees is None or isinstance(normalisees, str):
        return normalisees

    porte = PORTES[gate]
    for a in normalisees:
        t = a["type_livrable"]
        if t not in porte["types"]:
            raison = RAISONS_REFUS_TYPE.get(t, "aucun agent ne le relit sur ce chemin")
            raise AnnotationsRefusees(
                f"annotation {a['element_id']!r} de type {t!r} refusee a la porte {gate!r} : {raison}"
            )
        if t == "architecture":
            section = _section(a["element_id"])
            if section != ARCHITECTURE_GLOBALE and section not in SECTIONS_ARCHITECTURE:
                raise AnnotationsRefusees(
                    f"section d'architecture inconnue : {section!r} "
                    f"(attendu : {ARCHITECTURE_GLOBALE!r} ou l'une de {', '.join(SECTIONS_ARCHITECTURE)})"
                )
        if t == "expert_spec" and agent_cible(a) is None:
            raise AnnotationsRefusees(
                f"specification d'expert inconnue : {a['element_id']!r} (attendu : {', '.join(EXPERTS)})"
            )
        if approved and porte["sur_rejet_seulement"] and a["statut"] == "a_modifier":
            raise AnnotationsRefusees(
                f"{a['element_id']!r} est « a modifier » mais la porte {gate!r} est approuvee : "
                f"l'approbation ne relance aucun agent, ce commentaire ne serait pas relu"
            )
    return normalisees


def annotations_relues(gate: str, approved: bool, annotations) -> bool:
    """Vrai si au moins un agent relira ces annotations a la relance."""
    porte = PORTES.get(gate)
    if not porte or not annotations:
        return False
    if approved and porte["sur_rejet_seulement"]:
        return False
    if isinstance(annotations, str):
        return bool(porte["texte_libre"])
    return any(a.get("statut") == "a_modifier" for a in annotations)


# --------------------------------------------------------------------------
# Relecture a la relance
# --------------------------------------------------------------------------

def _ids_br(input_data: Optional[dict]) -> set:
    if not isinstance(input_data, dict):
        return set()
    brs = []
    if isinstance(input_data.get("business_requirement"), dict):
        brs.append(input_data["business_requirement"])
    brs.extend(b for b in input_data.get("business_requirements") or [] if isinstance(b, dict))
    return {str(b.get("id") or b.get("br_id")) for b in brs if b.get("id") or b.get("br_id")}


def _garder(annotation: dict, agent_id: str, mode: Optional[str], input_data: Optional[dict]) -> bool:
    if agent_cible(annotation) != agent_id:
        return False
    if agent_id == "ba":
        ids = _ids_br(input_data)
        return not ids or annotation["element_id"] in ids
    if agent_id == "architect" and mode == "patch":
        section = _section(annotation["element_id"])
        cible = (input_data or {}).get("section_key")
        return section == ARCHITECTURE_GLOBALE or section == cible
    return True


def _derniere_decision(historique: Optional[Iterable[dict]]) -> Optional[dict]:
    historique = list(historique or [])
    return historique[-1] if historique else None


def retour_client_pour(
    historique: Optional[Iterable[dict]],
    agent_id: str,
    mode: Optional[str],
    input_data: Optional[dict] = None,
) -> Optional[str]:
    """Le bloc de retour client a ajouter au prompt de cet appel, ou `None`.

    Seule la derniere decision compte : une approbation posterieure a un rejet
    signifie que le rejet a ete traite.
    """
    if (agent_id, mode) not in RELANCES:
        return None
    decision = _derniere_decision(historique)
    if not decision:
        return None
    gate = decision.get("gate")
    porte = PORTES.get(gate)
    if not porte:
        return None
    if porte["sur_rejet_seulement"] and decision.get("approved"):
        return None
    annotations = decision.get("annotations")
    if not annotations:
        return None

    a_modifier: List[dict] = []
    valides: List[dict] = []
    texte_libre: Optional[str] = None
    if isinstance(annotations, str):
        if agent_id in porte["texte_libre"]:
            texte_libre = annotations.strip()
    else:
        for a in annotations:
            if not isinstance(a, dict) or not _garder(a, agent_id, mode, input_data):
                continue
            (a_modifier if a.get("statut") == "a_modifier" else valides).append(a)

    # Mission plateforme Fontanel (§4) : une remarque sur un element valide suffit a etre relue.
    if not a_modifier and not texte_libre and not any((a.get("commentaire") or "").strip() for a in valides):
        return None

    libelle = decision.get("gate_label") or gate
    lignes = [
        f"## {ENTETE} — A PRENDRE EN COMPTE",
        f"Le client a relu le livrable precedent (validation « {libelle} »). "
        "Ses demandes ci-dessous priment sur tes choix precedents : traite chacune "
        "explicitement dans ta reponse, sans changer le format de sortie attendu.",
    ]
    if a_modifier:
        lignes.append("")
        lignes.append("### Elements a modifier")
        for a in a_modifier:
            lignes.append(f"- [{a['element_id']}] {a['commentaire'].strip()}")
    if texte_libre:
        lignes.append("")
        lignes.append("### Commentaire general")
        lignes.append(texte_libre)
    if valides:
        lignes.append("")
        lignes.append(
            "### Elements valides tels quels (ne pas les modifier sans necessite) : "
            + ", ".join(a["element_id"] for a in valides)
        )
        # Mission plateforme Fontanel (§4) : une remarque sur un element valide (geste
        # « Annoter » de l'atelier) etait perdue ; elle est relue, sans demander de changement.
        remarques = [a for a in valides if (a.get("commentaire") or "").strip()]
        if remarques:
            lignes.append("Remarques du client sur ces elements (a prendre en compte, sans les refaire) :")
            for a in remarques:
                lignes.append(f"- [{a['element_id']}] {a['commentaire'].strip()}")
    return "\n".join(lignes)


def ajouter_retour_client(prompt: str, retour: Optional[str]) -> str:
    """Ajoute le bloc de retour client a la fin d'un prompt. Sans retour, le
    prompt est rendu tel quel (controle negatif des tests)."""
    if not retour:
        return prompt
    return f"{prompt}\n\n{retour}\n"


def sections_a_reviser(
    gaps_par_section: Dict[str, list], historique: Optional[Iterable[dict]]
) -> Dict[str, list]:
    """Ajoute aux sections a patcher celles que le client a commentees.

    Le mode patch de la revision HITL ne revise que les sections ou Emma voit
    un ecart. Sans cet ajout, un commentaire sur une section jugee couverte
    n'entrerait dans aucun appel de Marcus.
    """
    fusion = {k: list(v) for k, v in gaps_par_section.items()}
    decision = _derniere_decision(historique)
    if not decision or decision.get("gate") != "after_architecture" or decision.get("approved"):
        return fusion
    annotations = decision.get("annotations")
    if not isinstance(annotations, list):
        return fusion
    for a in annotations:
        if not isinstance(a, dict) or a.get("statut") != "a_modifier":
            continue
        if a.get("type_livrable") != "architecture":
            continue
        section = _section(a.get("element_id", ""))
        if section in SECTIONS_ARCHITECTURE:
            fusion.setdefault(section, [])
    return fusion
