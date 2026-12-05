"""Mission F1 (05/12/2026) — F1.3 : une seule règle pour « la version en vigueur » d'un livrable.

Constat de l'essai du 05/12 (exécution 196) : après la révision demandée par Sam
(livrable 1222, `architect_solution_design_revised`), le SDS a repris la conception
d'avant (1217 : « 9 objets », « 23 relations ») parce que `collect_sds` lisait
`deliverable_type = 'architect_solution_design'` exactement. Le chat de Marcus et
l'export .docx de secours faisaient la même lecture ; `_load_existing_artifacts`
prenait « la dernière ligne itérée » sans ordre.

Types écrits par l'orchestrateur (`_save_deliverable` préfixe l'agent) :
- conception complète : `architect_solution_design` (premier tour),
  `architect_solution_design_rev{N}` (boucle automatique),
  `architect_solution_design_revised` (reprise après validation humaine),
  `architect_solution_design_cr` (demande de changement) ;
- correctifs PARTIELS, jamais « la conception » : `…_rev{N}_patch_{section}`,
  `…_revised_patch_{section}` ;
- couverture : `research_analyst_coverage_report` (une ligne par validation),
  `research_analyst_coverage_report_rev{N}` ;
- WBS : `architect_wbs` (une ligne par génération).

Règle : la version en vigueur est la ligne COMPLÈTE la plus récente (plus grand id —
les ids croissent avec l'écriture). Les fonctions `choisir_*` sont pures (liste de
couples (id, type)) pour être partagées par l'ORM et par `tools/lib/collect_sds.py`
(psycopg2).
"""
from __future__ import annotations

import re
from typing import Iterable, Optional, Tuple

MOTIF_CONCEPTION = re.compile(r"^architect_solution_design(_revised|_rev\d+|_cr)?$")
MOTIF_COUVERTURE = re.compile(r"^research_analyst_coverage_report(_rev\d+)?$")
MOTIF_WBS = re.compile(r"^architect_wbs$")

#: Préfixe SQL (LIKE) qui ramène toutes les lignes candidates à une conception.
PREFIXE_CONCEPTION = "architect_solution_design%"
PREFIXE_COUVERTURE = "research_analyst_coverage_report%"
PREFIXE_WBS = "architect_wbs%"


def _choisir(lignes: Iterable[Tuple[int, str]], motif: re.Pattern) -> Optional[int]:
    ids = [int(i) for i, t in lignes if t and motif.match(t)]
    return max(ids) if ids else None


def choisir_conception_en_vigueur(lignes: Iterable[Tuple[int, str]]) -> Optional[int]:
    """Id de la conception en vigueur parmi des couples (id, deliverable_type), ou None."""
    return _choisir(lignes, MOTIF_CONCEPTION)


def choisir_couverture_en_vigueur(lignes: Iterable[Tuple[int, str]]) -> Optional[int]:
    return _choisir(lignes, MOTIF_COUVERTURE)


def choisir_wbs_en_vigueur(lignes: Iterable[Tuple[int, str]]) -> Optional[int]:
    return _choisir(lignes, MOTIF_WBS)


# ── Accès ORM ──────────────────────────────────────────────────────────────

def _livrable(db, execution_id: int, prefixe: str, choisir):
    from app.models.agent_deliverable import AgentDeliverable
    lignes = (
        db.query(AgentDeliverable.id, AgentDeliverable.deliverable_type)
        .filter(AgentDeliverable.execution_id == execution_id,
                AgentDeliverable.deliverable_type.like(prefixe))
        .all()
    )
    ident = choisir(lignes)
    if ident is None:
        return None
    return db.query(AgentDeliverable).filter(AgentDeliverable.id == ident).first()


def conception_en_vigueur(db, execution_id: int):
    """`AgentDeliverable` de la conception en vigueur (la révisée si elle existe), ou None."""
    return _livrable(db, execution_id, PREFIXE_CONCEPTION, choisir_conception_en_vigueur)


def couverture_en_vigueur(db, execution_id: int):
    return _livrable(db, execution_id, PREFIXE_COUVERTURE, choisir_couverture_en_vigueur)


def wbs_en_vigueur(db, execution_id: int):
    return _livrable(db, execution_id, PREFIXE_WBS, choisir_wbs_en_vigueur)
