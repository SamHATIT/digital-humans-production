"""Correctifs Vauclerc — lot A : lecture du JSON rendu par un expert (Aisha, Jordan, Lucas).

Constat (exécution 198) : les livrables d'Aisha (1253) et de Jordan (1255) étaient rangés
`{"raw_markdown": "```json …```"}` ; Lucas analysait le sien mais rangeait un échec d'analyse en
silence (`{"raw_content", "parse_error": True}`) — la section 10 du SDS sortait alors vide.

Règle : une seule fonction lit la réponse ; elle rend l'objet JSON ou lève
:class:`SortieIllisibleError`, qui nomme l'agent et la cause. Aucune réparation qui perdrait du
contenu : un JSON coupé n'est pas « refermé » (la coupure est déjà arrêtée par `troncature`, et
un objet refermé à 80 % ferait un livrable incomplet présenté comme complet). Seules des
réparations sans perte sont tentées : caractères de contrôle dans les chaînes, virgules
finales, échappements invalides.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional

_VIRGULE_FINALE = re.compile(r",(\s*[}\]])")


class SortieIllisibleError(ValueError):
    """La réponse d'un agent n'est pas un objet JSON lisible."""

    def __init__(self, agent: str, cause: str):
        self.agent, self.cause = agent, cause
        super().__init__(f"Réponse de {agent} illisible (JSON) : {cause}")


def _bloc_json(texte: str) -> str:
    """Le texte de l'objet : du premier `{` au dernier `}` (balises et prose autour retirées).

    On ne découpe pas aux balises ``` : une valeur peut en contenir (exemple de commande dans
    une chaîne), ce qui coupait l'objet en deux avec `split('```')`.
    """
    debut, fin = texte.find("{"), texte.rfind("}")
    if debut == -1 or fin < debut:
        return ""
    return texte[debut:fin + 1]


def _essais(bloc: str):
    yield bloc
    sans_virgule = _VIRGULE_FINALE.sub(r"\1", bloc)
    yield sans_virgule
    from app.utils.json_cleaner import _sanitize_invalid_escapes
    yield _sanitize_invalid_escapes(sans_virgule)


def lire_sortie_json(contenu: Optional[str], agent: str) -> Dict[str, Any]:
    """L'objet JSON de la réponse de `agent`, ou :class:`SortieIllisibleError`."""
    texte = (contenu or "").strip()
    if not texte:
        raise SortieIllisibleError(agent, "réponse vide")
    bloc = _bloc_json(texte)
    if not bloc:
        raise SortieIllisibleError(agent, "aucun objet JSON dans la réponse")
    derniere = None
    for essai in _essais(bloc):
        try:
            obj = json.loads(essai, strict=False)
        except json.JSONDecodeError as e:
            derniere = e
            continue
        if not isinstance(obj, dict):
            raise SortieIllisibleError(agent, f"objet attendu, reçu {type(obj).__name__}")
        return obj
    raise SortieIllisibleError(
        agent, f"{derniere.msg} (ligne {derniere.lineno}, colonne {derniere.colno}) "
               f"sur {len(texte)} caractères")
