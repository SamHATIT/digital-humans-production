"""Mission F2.1 (05/12/2026) — référentiel officiel des noms Salesforce.

Lit `app/data/referentiel_sf.json`, construit depuis le coffre par
`tools/construire_referentiel_sf.py` (lecture seule du coffre, nom exact tiré du titre de chaque
fiche). Complété, quand le projet a une org, par la liste des objets de l'org (personnalisés et
de paquets), lue en lecture seule pendant l'analyse de l'existant.

Règles :
- recherche insensible à la casse, réponse avec la casse officielle ;
- objets associés (`AccountHistory`, `CaseShare`…) : familles décrites par les fiches
  « StandardObjectName History / Share / Feed / ChangeEvent / OwnerSharingRule » ;
- un nom à suffixe personnalisé (`__c`, `__mdt`, `__e`, `__kav`…) n'est pas dans le coffre par
  nature : il est « personnalisé », à confronter à la conception ou à l'org, jamais deviné ;
- un nom absent de tout cela est INCONNU : `officiel()` rend None. C'est à l'appelant de le
  signaler comme erreur (règle 6 : pas de repli silencieux).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, Optional

FICHIER = Path(__file__).resolve().parent.parent / "data" / "referentiel_sf.json"

SUFFIXE_PERSONNALISE = re.compile(
    r"__(c|mdt|e|kav|x|b|share|history|feed|changeevent|r|ka|dlm|dmo|chn)$", re.IGNORECASE)


class ReferentielIntrouvable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _brut() -> dict:
    if not FICHIER.exists():
        raise ReferentielIntrouvable(
            f"{FICHIER} absent : lancer `python tools/construire_referentiel_sf.py` (coffre requis)")
    return json.loads(FICHIER.read_text(encoding="utf-8"))


class Referentiel:
    def __init__(self, brut: dict, objets_org: Iterable[str] = ()):
        self.version: Dict = brut["version_coffre"]
        self.comptes: Dict = brut["comptes"]
        self._objets = {k.lower(): k for k in brut["objets_standard"]}
        self._types = {k.lower(): k for k in brut["types_metadonnees"]}
        self._familles = sorted(brut["familles_associees"], key=len, reverse=True)
        self._org = {}
        for n in objets_org or ():
            if isinstance(n, str) and n.strip():
                self._org.setdefault(n.strip().lower(), n.strip())

    # ── recherche ────────────────────────────────────────────────────────
    def _famille(self, cle: str) -> Optional[str]:
        for suffixe in self._familles:
            s = suffixe.lower()
            if cle.endswith(s) and len(cle) > len(s):
                base = self._objets.get(cle[: -len(s)])
                if base:
                    return base + suffixe
        return None

    def est_objet(self, nom: str) -> bool:
        cle = (nom or "").strip().lower()
        return cle in self._objets or self._famille(cle) is not None

    def est_type(self, nom: str) -> bool:
        return (nom or "").strip().lower() in self._types

    def officiel(self, nom: str) -> Optional[str]:
        """Nom officiel (casse du coffre ou de l'org), ou None s'il est inconnu."""
        cle = (nom or "").strip().lower()
        if not cle:
            return None
        return (self._objets.get(cle) or self._types.get(cle) or self._famille(cle)
                or self._org.get(cle))

    def type_officiel(self, nom: str) -> Optional[str]:
        """Nom officiel d'un TYPE de métadonnée (None si ce n'en est pas un)."""
        return self._types.get((nom or "").strip().lower())

    def nature(self, nom: str) -> Optional[str]:
        n = (nom or "").strip()
        cle = n.lower()
        if not cle:
            return None
        if cle in self._objets or self._famille(cle):
            return "objet_standard"
        if cle in self._types:
            return "type_metadonnee"
        if cle in self._org:
            return "org"
        if SUFFIXE_PERSONNALISE.search(n):
            return "personnalise"
        return None


def charger(objets_org: Iterable[str] = ()) -> Referentiel:
    return Referentiel(_brut(), objets_org)
