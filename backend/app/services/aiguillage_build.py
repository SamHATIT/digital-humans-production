"""B9 (23/12/2026) — ce que le BUILD construit, ce qu'il fait lui-même, ce qui revient à une personne.

L'exécuteur envoyait toute tâche à l'agent de sa phase. Sur le WBS de la 204 : 25 tâches de documentation,
9 recettes et 6 déploiements chez Aisha, comme de la reprise de données ; les campagnes de test chez Diego.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional, Tuple

from app.services.mise_en_production import est_mise_en_production

CONSTRUCTION, SERVICE, HUMAINE = "construction", "service", "humaine"
RAISON_AGENT = ("L'agent Agentforce n'est pas encore construit par le BUILD : publiez-le depuis Agentforce Studio "
                "à partir de la conception.")

_DOC = {"doc_technical", "doc_user", "doc_training"}
_SERVICE = {"setup_environment", "setup_repository", "devops_setup",
            "deploy_prepare", "deploy_validate", "deploy_execute"}
_DOCUMENTALISTES = {"lucas", "trainer", "marcus", "architect"}
_AISHA = {"aisha", "data"}
#: Un test à écrire : une classe nommée (OrderTriggersTest), un fichier .cls, « classe/méthodes de test », Jest.
_TEST_A_ECRIRE = re.compile(r"\b[A-Z]\w*Tests?\b|\.cls\b|(?i:classes? de test|m[ée]thodes? de test|test (?:class|method)|\bjest\b)")
#: Construction d'un agent (Agent Script). `sf agent validate/publish authoring-bundle` manque au CLI installe
#: (2.113.6, constate le 23/12/2026) : ces taches faisaient echouer la phase Apex. Voir B4 du WBS.
_AGENT_NOM = re.compile(r"AiAuthoringBundle|AiEvaluationDefinition|\b(?:subagents?|sous-agents?)\b", re.I)
_AGENT_SPEC = re.compile(r'"subagent"\s*:|\bsf agent (?:publish|activate|validate)\b|aiAuthoringBundles/|aiEvaluationDefinitions/')
_JEST = re.compile(r"\bjest\b", re.I)


def _type(t: Dict[str, Any]) -> str:
    return str(t.get("task_type") or "").lower()


def _agent(t: Dict[str, Any]) -> str:
    return str(t.get("assigned_agent") or "").lower()


def _json(valeur: Any) -> str:
    return json.dumps(valeur or "", ensure_ascii=False)


def _livrables(t: Dict[str, Any]) -> str:
    return _json(t.get("deliverables"))


def nature(t: Dict[str, Any]) -> Tuple[str, str]:
    """(nature, raison). La raison est celle qui s'affiche pour une tâche non construite."""
    type_, agent = _type(t), _agent(t)
    if type_ in _DOC or agent in _DOCUMENTALISTES:
        return HUMAINE, "Documentation, formation ou revue : rien à construire dans l'org."
    if type_ == "test_uat":
        return HUMAINE, "Recette à mener par une personne, une fois la solution déployée."
    if est_mise_en_production(t):
        return HUMAINE, "Mise en production à faire avec vous, après la recette : le BUILD livre dans l'org connectée."
    if type_ in _SERVICE and agent not in _AISHA:
        return SERVICE, "Le BUILD contrôle l'org et déploie lui-même, une fois par phase."
    if type_ in ("dev_apex", "test_integration", "test_unit") and (
            _AGENT_NOM.search(str(t.get("name") or ""))
            or _AGENT_SPEC.search(f"{t.get('description') or ''} {_json(t.get('implementation_spec'))}")):
        return HUMAINE, RAISON_AGENT
    if type_ in ("test_unit", "test_integration") and agent not in _AISHA:
        # Sans livrable connu, un test unitaire s'écrit ; une campagne d'intégration s'exécute.
        a_ecrire = bool(_TEST_A_ECRIRE.search(f"{t.get('name') or ''} {_livrables(t)}"))
        if not a_ecrire and not (type_ == "test_unit" and not t.get("deliverables")):
            return HUMAINE, "Campagne de test à exécuter après le déploiement : aucune classe de test à écrire."
    return CONSTRUCTION, ""


def phase_particuliere(t: Dict[str, Any]) -> Optional[int]:
    """Phase d'une tâche que son seul type enverrait à un agent qui ne sait pas la faire."""
    if _agent(t) in _AISHA:
        # Reprise de données, quel que soit le type : ses CSV (`dev_data_model`) partaient chez Raj et ses
        # scripts anonymes (`dev_apex`) chez Diego, qui les aurait déployés comme des classes.
        return 6
    if _type(t) in ("test_unit", "test_integration"):
        if _JEST.search(f"{t.get('name') or ''} {_livrables(t)}"):
            return 3  # test d'un composant LWC
    return None


def phase_deployee_par(t: Dict[str, Any]) -> Optional[int]:
    """Numéro de phase d'une tâche de déploiement de Jordan (« Deploy BUILD phase 2 — … »)."""
    m = re.search(r"phase\s*(\d)", str(t.get("name") or ""), re.I)
    return int(m.group(1)) if m and _type(t).startswith("deploy_") else None
