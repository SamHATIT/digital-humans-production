"""S17 (23/12/2026) — ce qu'une demande de changement approuvée doit relancer, et ce qui en sort.

Constat (lu, puis exécuté) : `execute_targeted_regeneration` envoyait à Olivia une clé que l'agent
refuse, à Marcus une conception à refaire sans aucun cas d'usage, aux experts un mode qu'ils n'ont pas.
Chaque échec était un simple avertissement : la demande passait « completed » avec une nouvelle version
de SDS où rien n'avait changé (CR 6 du projet 138, 07/12/2026).

Règles : un agent en échec fait échouer la demande et rien n'est enregistré ; Olivia ne reprend que les
exigences touchées, à partir de leurs cas actuels ; Marcus corrige par section, comme une révision ; un
agent du BUILD n'est pas lancé, c'est dit, et Marcus porte la demande dans la conception.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Tuple

#: Experts qui ont une section dans le SDS → mode de l'agent (partagé avec la phase 4).
MODES_EXPERTS = {"data": "spec", "trainer": "sds_strategy", "qa": "spec", "devops": "spec"}
#: Agents du BUILD : le SDS n'a pas de section d'eux ; ils liront la demande au BUILD.
AGENTS_BUILD = {"apex": "Diego", "lwc": "Zara", "admin": "Raj"}
ORDRE = ("ba", "architect", "data", "trainer", "qa", "devops")

#: Vocabulaire de l'analyse d'impact (Sophie) → section de la conception de Marcus.
SECTIONS = {
    "data_model": "data_model", "data": "data_model", "objects": "data_model",
    "automation": "automation_design", "automation_design": "automation_design", "flows": "automation_design",
    "flow": "automation_design", "process": "automation_design", "business_rule": "automation_design",
    "business_rules": "automation_design",
    "ui": "ui_components", "ui_ux": "ui_components", "ui_component": "ui_components", "ui_components": "ui_components",
    "security": "security_model", "security_model": "security_model",
    "integration": "integration_points", "integrations": "integration_points", "integration_points": "integration_points",
    "reporting": "reporting", "reports": "reporting",
}
SECTIONS_PAR_DEFAUT = ("data_model", "automation_design")


class RelanceEnEchec(RuntimeError):
    """Un agent n'a pas produit sa partie : la demande échoue, rien n'est enregistré."""


def repartir(agents: Iterable[str]) -> Tuple[List[str], List[str], List[str]]:
    """(à lancer, dans l'ordre du parcours ; agents du BUILD ; noms inconnus)."""
    demandes = [str(a).strip().lower() for a in agents or []]
    if any(a in AGENTS_BUILD for a in demandes):
        demandes.append("architect")  # ce que Diego, Zara et Raj construisent est écrit chez Marcus
    return ([a for a in ORDRE if a in demandes], [a for a in AGENTS_BUILD if a in demandes],
            sorted({a for a in demandes if a not in ORDRE and a not in AGENTS_BUILD}))


def exigences_visees(impact: Any, exigences: List[dict]) -> List[dict]:
    """Les exigences touchées d'après l'analyse (exigences et cas cités) ; toutes si elle n'en cite
    aucune qui existe."""
    impact = impact if isinstance(impact, dict) else {}
    cites = {str(b) for b in impact.get("affected_brs") or []}
    for uc in impact.get("affected_use_cases") or []:
        m = re.match(r"^UC-([A-Za-z0-9]+)-", str(uc))
        if m:
            cites.add(f"BR-{m.group(1)}")
    return [e for e in exigences if e.get("id") in cites] or list(exigences)


def sections_visees(impact: Any, categorie: str) -> List[str]:
    """Sections de la conception à corriger : celles de l'analyse, sinon celle de la catégorie."""
    impact = impact if isinstance(impact, dict) else {}
    trouvees = [SECTIONS.get(str(s).strip().lower()) for s in impact.get("affected_architecture_sections") or []]
    trouvees = list(dict.fromkeys(s for s in trouvees if s))
    if trouvees:
        return trouvees
    section = SECTIONS.get(str(categorie or "").lower())
    return [section] if section else list(SECTIONS_PAR_DEFAUT)


def texte_demande(cr: Any) -> str:
    return f"{cr.cr_number} ({cr.category}) — {cr.title}\n{cr.description}"


def bloc_olivia(demande: str, cas_actuels: List[dict]) -> str:
    """Ce qu'Olivia lit en plus des exigences : la demande et les cas à reprendre."""
    return (
        "## CHANGE REQUEST TO APPLY (approved by the client)\n" + demande + "\n\n"
        "## CURRENT USE CASES OF THESE BRs\n" + json.dumps(cas_actuels, ensure_ascii=False) + "\n\n"
        "Return the COMPLETE updated list of use cases of these BRs, not only the changed ones:\n"
        "- apply the change request; keep the `id` of every use case you keep or modify;\n"
        "- copy the use cases it does not affect, unchanged; reuse their object and field names;\n"
        "- add a use case only if the change needs one; leave one out only if the change removes it.\n"
        "Existing use cases may exceed the maximum per BR: do not remove any for that reason.")


def cas_revises(rendus: Any, brs: List[str], reserves: Iterable[str], existants: Iterable[str] = ()) -> List[dict]:
    """Les cas rendus par Olivia, contrôlés : chaque exigence en a au moins un, identifiants uniques.
    ``reserves`` : identifiants de cas retirés par le client, jamais réutilisés (ils seraient
    masqués). ``existants`` : identifiants déjà donnés, qu'un cas ajouté ne reprend pas."""
    if not isinstance(rendus, list) or not all(isinstance(u, dict) for u in rendus):
        raise RelanceEnEchec("Olivia : réponse illisible")
    par_br: Dict[str, List[dict]] = {b: [] for b in brs}
    for uc in rendus:
        br = uc.get("parent_br")
        if br not in par_br:
            m = re.match(r"^UC-([A-Za-z0-9]+)-", str(uc.get("id") or ""))
            br = f"BR-{m.group(1)}" if m else None
        if br not in par_br:
            raise RelanceEnEchec(f"Olivia : cas {uc.get('id')!r} rattaché à aucune exigence demandée")
        par_br[br].append(dict(uc, parent_br=br))
    vides = [b for b, ucs in par_br.items() if not ucs]
    if vides:
        raise RelanceEnEchec(f"Olivia : aucun cas rendu pour {', '.join(vides)}")
    pris, sortie = set(reserves), []
    connus = {u.get("id") for ucs in par_br.values() for u in ucs} | set(existants)
    for br, ucs in par_br.items():
        for uc in ucs:
            ident = uc.get("id")
            if not ident or ident in pris:
                n = 1
                while f"UC-{br[3:]}-{n:02d}" in pris | connus:
                    n += 1
                ident = f"UC-{br[3:]}-{n:02d}"
            pris.add(ident)
            sortie.append(dict(uc, id=ident))
    return sortie
