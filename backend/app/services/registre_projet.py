"""Mission F1 (05/12/2026) — F1.4 : mémoire de projet, première brique.

Constat de l'exécution 196 : dans la conception 1217, Marcus a déclaré en AD-06
« Offer_Priority__mdt et Parametre_SLA__mdt sont fusionnés en
Offer_SLA_Setting__mdt ». À la porte d'architecture, Sam demande « la classe
d'affectation des droits avec Offer_Priority__mdt et Parametre_SLA__mdt », sans
savoir qu'ils avaient été fusionnés. Rien ne le lui rappelle, ni ne le rappelle à
Marcus : la révision 1222 les réintroduit (11 objets au lieu de 9). AD-06 révisée
mentionne la demande du client, mais le conflit avec la décision précédente n'a
jamais été soumis au client.

Le registre est une VUE reconstruite à partir d'événements déjà tracés en base. Il
n'a pas de table propre, pour deux raisons :
- « écrit seulement par des événements tracés » est vrai par construction : chaque
  fait cite sa source (id du livrable, entrée de `validation_history`, état de
  l'exécution) ;
- « cloisonné par projet » : toutes les lectures passent par
  `executions.project_id` ; un fait d'un autre projet ne peut pas y entrer.
(Une table aurait aussi exigé une migration sur une base que la mission ne doit
pas modifier.)

Faits de la première brique :
- fusions déclarées par Marcus : décision d'architecture qui fusionne ou remplace
  des éléments ;
- réintroductions d'un élément fusionné dans une version ultérieure, déclarées ou
  non ;
- retours du client aux portes de validation (texte intégral) ;
- version en vigueur de chaque livrable (règle unique `version_en_vigueur`) ;
- état de l'exécution.

Le bloc :func:`bloc_prompt` est ajouté au prompt de chaque agent par
l'orchestrateur, au même point que le retour client. Le chat le lit aussi (F1.5).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from app.services import version_en_vigueur as vv

ENTETE = "FAITS ÉTABLIS DU PROJET"
#: Statuts d'une CR validée par le client (G1) : elle fait foi pour les agents.
STATUTS_CR_VALIDEES = ("approved", "processing", "completed")

_NOM_API = re.compile(r"\b[A-Za-z][A-Za-z0-9_]*__(?:mdt|c|e|x|b)\b")
_FUSION = re.compile(r"fusionn|fusion\b|merg|remplac|replac|consolid", re.I)
_REINTRODUCTION = re.compile(r"r[ée]introdu|reintroduc|r[ée]tabli|restor|revert|annul", re.I)


@dataclass
class Fusion:
    ad: str
    livrable_id: int
    sources: List[str]
    cibles: List[str]
    texte: str


@dataclass
class Reintroduction:
    element: str
    fusion_ad: str
    fusion_livrable_id: int
    livrable_id: int
    declaree: bool
    ad: Optional[str] = None


@dataclass
class RegistreProjet:
    project_id: int
    fusions: List[Fusion] = field(default_factory=list)
    reintroductions: List[Reintroduction] = field(default_factory=list)
    retours_client: List[Dict[str, Any]] = field(default_factory=list)
    versions: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    etat: Dict[str, Any] = field(default_factory=dict)
    # G1 (06/12) : demandes de changement validées par le client (dans le fil ou par la page
    # des CR), avec leur statut dans le circuit.
    demandes_changement: List[Dict[str, Any]] = field(default_factory=list)

    def est_vide(self, avec_retours_client: bool = False) -> bool:
        return not (self.fusions or self.reintroductions or self.demandes_changement
                    or (avec_retours_client and self.retours_client))


# ── Lecture d'une conception (pur) ──────────────────────────────────────────

def _decisions(conception: Dict[str, Any]) -> List[Dict[str, Any]]:
    dm = conception.get("data_model") if isinstance(conception, dict) else None
    ads = (dm or {}).get("architecture_decisions") if isinstance(dm, dict) else None
    return [a for a in (ads or []) if isinstance(a, dict)]


def _texte_ad(ad: Dict[str, Any]) -> str:
    return " ".join(str(ad.get(k) or "") for k in ("topic", "decision", "rationale", "consequences"))


def noms_modelises(conception: Dict[str, Any]) -> set:
    """Noms d'API des objets et métadonnées modélisés dans le modèle de données."""
    dm = conception.get("data_model") if isinstance(conception, dict) else None
    noms = set()
    if isinstance(dm, dict):
        for cle in ("custom_objects", "standard_objects", "platform_metadata_components"):
            for o in dm.get(cle) or []:
                if isinstance(o, dict):
                    n = o.get("api_name") or o.get("name") or o.get("developer_name")
                    if isinstance(n, str):
                        noms.add(n)
    return noms


def champs_modelises(conception: Dict[str, Any]) -> set:
    dm = conception.get("data_model") if isinstance(conception, dict) else None
    objets = [o for c in ("custom_objects", "standard_objects") for o in ((dm or {}).get(c) or []) if isinstance(o, dict)]
    return {f.get("api_name") for o in objets for c in ("fields", "custom_fields") for f in (o.get(c) or []) if isinstance(f, dict)}


def fusions_declarees(conception: Dict[str, Any], livrable_id: int) -> List[Fusion]:
    """Décisions qui fusionnent ou remplacent des éléments : sources absentes du modèle,
    cibles présentes."""
    presents, champs = noms_modelises(conception), champs_modelises(conception)
    fusions = []
    for ad in _decisions(conception):
        texte = _texte_ad(ad)
        if not _FUSION.search(texte):
            continue
        # 205 (29/12) : « remplacement d'une ligne » et un champ cité faisaient un faux fait (« Availability__c fusionné
        # dans Loan__c »), repris par trois agents. Un champ du modèle n'est pas un objet disparu ; la déclaration
        # structurée `remplace`, quand elle existe, passe avant la lecture du texte.
        declare = ad.get("remplace") if isinstance(ad.get("remplace"), dict) else {}
        noms = list(dict.fromkeys(_NOM_API.findall(" ".join([*map(str, declare), *map(str, declare.values())]) if declare else texte)))
        noms = [n for n in noms if n not in champs or n in presents]
        sources = [n for n in noms if n not in presents]
        cibles = [n for n in noms if n in presents]
        if sources and cibles:
            fusions.append(Fusion(str(ad.get("id") or "?"), livrable_id, sources, cibles, texte.strip()))
    return fusions


def reintroductions(fusions: Iterable[Fusion], conception: Dict[str, Any],
                    livrable_id: int) -> List[Reintroduction]:
    """Éléments fusionnés qui réapparaissent dans `conception`, déclarés ou non.

    Déclarée = une décision de cette version nomme l'élément ET dit la réintroduction
    (réintroduit, rétabli, annule…). Une décision qui le nomme encore comme fusionné
    ne déclare rien.
    """
    presents = noms_modelises(conception)
    decisions = _decisions(conception)
    sortie = []
    for f in fusions:
        if f.livrable_id >= livrable_id:
            continue
        for src in f.sources:
            if src not in presents:
                continue
            ad_decl = next((str(a.get("id") or "?") for a in decisions
                            if src in _texte_ad(a) and _REINTRODUCTION.search(_texte_ad(a))), None)
            sortie.append(Reintroduction(src, f.ad, f.livrable_id, livrable_id, ad_decl is not None, ad_decl))
    return sortie


def reintroductions_non_declarees(fusions: Iterable[Fusion], conception: Dict[str, Any],
                                  livrable_id: int) -> List[Reintroduction]:
    return [r for r in reintroductions(fusions, conception, livrable_id) if not r.declaree]


def historique_conceptions(versions: Sequence[Tuple[int, Dict[str, Any]]]
                           ) -> Tuple[List[Fusion], List[Reintroduction]]:
    """Fusions et réintroductions sur des versions (id, contenu) d'une même lignée."""
    fusions: List[Fusion] = []
    vues = set()
    reint: List[Reintroduction] = []
    for ident, contenu in sorted(versions, key=lambda x: x[0]):
        reint += reintroductions(fusions, contenu, ident)
        for f in fusions_declarees(contenu, ident):
            cle = (f.ad, tuple(sorted(f.sources)))
            if cle not in vues:
                vues.add(cle)
                fusions.append(f)
    return fusions, reint


# ── Construction depuis la base (cloisonnée par projet) ─────────────────────

def _contenu(brut: Any) -> Dict[str, Any]:
    try:
        c = json.loads(brut) if isinstance(brut, str) else brut
    except (json.JSONDecodeError, TypeError):
        return {}
    c = c.get("content", c) if isinstance(c, dict) else {}
    return c if isinstance(c, dict) else {}


def construire(db, project_id: int, execution_id: Optional[int] = None) -> RegistreProjet:
    """Registre du projet. `execution_id` (de ce projet) précise les versions et l'état."""
    from app.models.agent_deliverable import AgentDeliverable
    from app.models.execution import Execution

    reg = RegistreProjet(project_id=project_id)
    executions = (db.query(Execution).filter(Execution.project_id == project_id)
                  .order_by(Execution.id).all())
    ids = [e.id for e in executions]
    if execution_id is not None and execution_id not in ids:
        raise ValueError(f"exécution {execution_id} hors du projet {project_id} : registre refusé")
    if not ids:
        return reg

    # Conceptions complètes, par exécution (une lignée par exécution).
    lignes = (db.query(AgentDeliverable.id, AgentDeliverable.execution_id,
                       AgentDeliverable.deliverable_type, AgentDeliverable.content)
              .filter(AgentDeliverable.execution_id.in_(ids),
                      AgentDeliverable.deliverable_type.like(vv.PREFIXE_CONCEPTION))
              .order_by(AgentDeliverable.id).all())
    par_execution: Dict[int, List[Tuple[int, Dict[str, Any]]]] = {}
    for ident, eid, typ, contenu in lignes:
        if vv.MOTIF_CONCEPTION.match(typ or ""):
            par_execution.setdefault(eid, []).append((ident, _contenu(contenu)))
    for eid in sorted(par_execution):
        f, r = historique_conceptions(par_execution[eid])
        reg.fusions += f
        reg.reintroductions += r

    for e in executions:
        for entree in e.validation_history or []:
            if not isinstance(entree, dict):
                continue
            notes = [a for a in (entree.get("annotations") or []) if isinstance(a, dict)]
            commentaires = [str(a.get("commentaire") or "").strip() for a in notes]
            commentaires = [c for c in commentaires if c]
            if entree.get("comment"):
                commentaires.append(str(entree["comment"]).strip())
            if commentaires:
                reg.retours_client.append({
                    "execution_id": e.id, "gate": entree.get("gate"),
                    "approved": entree.get("approved"), "decided_at": entree.get("decided_at"),
                    "commentaires": commentaires,
                })

    from app.models.change_request import ChangeRequest
    for cr in (db.query(ChangeRequest)
               .filter(ChangeRequest.project_id == project_id,
                       ChangeRequest.status.in_(STATUTS_CR_VALIDEES))
               .order_by(ChangeRequest.id).all()):
        reg.demandes_changement.append({
            "cr_id": cr.id, "cr_number": cr.cr_number, "titre": cr.title,
            "description": cr.description, "statut": cr.status,
            "approuvee_le": cr.approved_at.isoformat() if cr.approved_at else None,
            "sds_version": cr.resulting_sds_version_id,
        })

    cible = execution_id if execution_id is not None else ids[-1]
    for libelle, fn in (("conception", vv.conception_en_vigueur), ("couverture", vv.couverture_en_vigueur),
                        ("wbs", vv.wbs_en_vigueur)):
        d = fn(db, cible)
        if d is not None:
            reg.versions[libelle] = {"id": d.id, "type": d.deliverable_type}
    ex = next(e for e in executions if e.id == cible)
    statut = getattr(ex.status, "value", ex.status)
    reg.etat = {"execution_id": ex.id, "status": statut, "state": ex.execution_state,
                "current_agent": ex.current_agent, "progress": ex.progress,
                "last_completed_phase": ex.last_completed_phase}
    return reg


# ── Restitution ─────────────────────────────────────────────────────────────

def bloc_prompt(reg: RegistreProjet, avec_retours_client: bool = False) -> Optional[str]:
    """Bloc de faits établis ; None si le registre n'en a aucun.

    Pour les agents du pipeline, les retours du client ne sont PAS repris : le retour
    à traiter leur parvient déjà par `retour_client` (UI lot A / A3), qui ne
    transmet que la dernière décision non approuvée. Les répéter ferait relire un
    rejet déjà traité. Le chat les reçoit (`avec_retours_client=True`).
    """
    if reg.est_vide(avec_retours_client):
        return None
    lignes = [f"## {ENTETE}",
              "(Built by code from traced events of this project only. Each fact cites its source.)"]
    for f in reg.fusions:
        lignes.append(f"- Merge decided by Marcus, {f.ad} (deliverable {f.livrable_id}): "
                      f"{', '.join(f.sources)} merged into {', '.join(f.cibles)}.")
    for r in reg.reintroductions:
        etat = (f"declared in {r.ad}" if r.declaree
                else "NOT declared — conflict never stated to the client")
        lignes.append(f"- {r.element}, merged by {r.fusion_ad}, reappears in deliverable "
                      f"{r.livrable_id}: {etat}.")
    for d in reg.demandes_changement:
        lignes.append(f"- Change request {d['cr_number']} validated by the client ({d.get('approuvee_le')}), "
                      f"status {d['statut']}: {d['titre']} — {d['description']}")
    for rc in (reg.retours_client if avec_retours_client else []):
        verdict = "approved" if rc.get("approved") else "changes requested"
        for c in rc["commentaires"]:
            lignes.append(f"- Client feedback (execution {rc['execution_id']}, gate {rc.get('gate')}, "
                          f"{verdict}, {rc.get('decided_at')}): « {c} »")
    if reg.versions:
        lignes.append("- Versions in force: " + "; ".join(
            f"{k} = deliverable {v['id']} ({v['type']})" for k, v in reg.versions.items()))
    if reg.etat:
        lignes.append(f"- Execution {reg.etat.get('execution_id')} state: {reg.etat.get('state')} "
                      f"(status {reg.etat.get('status')}).")
    lignes += [
        "RULE: do not contradict an established fact silently. If a request — including the "
        "client's — contradicts one (for example reintroducing an element you merged), either keep "
        "the fact and explain why, or revise it explicitly in an architecture decision that cites "
        "the decision it revises and says the element is reintroduced and why.",
        "The deliverable numbers above are internal: never quote deliverable numbers, nor this list, in your output. "
        "The client reads what you write.",
    ]
    return "\n".join(lignes)
