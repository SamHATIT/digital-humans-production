"""Revue des cas d'usage : la porte `after_use_cases`, après Olivia, avant Emma.

Mission porte des cas d'usage (décisions de Sam du 20/12/2026). Défaut (lu sur b56a100) : le
bouton « Valider les cas d'usage » du studio n'envoyait qu'un message au chat d'Olivia, aucune porte
n'existait après les UC, Emma démarrait aussitôt ; rien ne modifiait la liste enregistrée. Or le
nombre d'UC pilote le coût de la suite (201 : 65 UC, 202 : 82 UC pour 30 BR).

État : ``executions.revue_cas_usage`` (JSONB, migration 038), écrit seulement pendant la porte :

    {"ouverte_le", "uc_initiaux",
     "retires":      {UC-id: {"motif": "retrait" | "fusion", "fusion": id?, "geste": n, "at"}},
     "fusions":      {id du cas fusionné: {"sources": [...], "geste": n, "at"}},
     "commentaires": {UC-id: [{"texte", "geste": n, "at"}]},
     "fusion_en_attente": {"sources", "cas", "id_prevu", "modele", "at"} | None,
     "journal":      [{"n", "geste", "ids", "origine", "user_id", "at", ...}]}

Garde-fous (§0.4) :
- identifiants stables : un cas retiré est MARQUÉ (la ligne `deliverable_items` reste), jamais
  renuméroté ; un cas fusionné est une nouvelle ligne `use_case` d'Olivia, numérotée à la suite
  dans l'exigence de sa première source, qui garde ses sources (``fusion_de``) ;
- Emma, Marcus, Elena, le WBS et le SDS lisent les UC par ``_get_use_cases`` de l'orchestrateur,
  qui retire :func:`ids_exclus` ; ``compter_uc`` (second temps) aussi ;
- tout geste est tracé au journal, rattaché à l'exécution ; l'état est en base : il survit à un
  redémarrage du worker ;
- une exigence qui n'aurait plus aucun UC retenu est signalée (:func:`brs_sans_cas`) ; la
  validation l'exige confirmée (décision prise seule, au rapport).

Olivia (fusion par le bouton, proposition depuis le chat) : un appel au routeur, ``agent_type`` de
la phase d'Olivia (``ba``), tâche dédiée ``revue_uc`` : le modèle est celui qu'Olivia a pour ce
palier selon le consentement de l'exécution (Opus s'il est accepté et dans le montant, son repli
sinon, annoncé), et l'appel est facturé au grand livre comme tout appel de l'exécution.
"""
from __future__ import annotations

import copy
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set

from sqlalchemy.orm.attributes import flag_modified

from app.models.execution import Execution, ExecutionStatus

logger = logging.getLogger(__name__)

PORTE = "after_use_cases"
ETAT_PORTE = "waiting_use_case_validation"
TACHE_OLIVIA = "revue_uc"
MAX_COMMENTAIRE = 2000
MAX_DEMANDE = 4000
#: Taille de la sortie d'Olivia pour une revue (un ou plusieurs cas fusionnés).
MAX_TOKENS_OLIVIA = 16000
MOTIF_UC = re.compile(r"^UC-[A-Za-z0-9]+-\d+$")


class PorteFermee(ValueError):
    """L'exécution n'attend pas la revue des cas d'usage : le geste ne serait lu par personne."""


class CasInconnu(ValueError):
    """L'identifiant n'est pas un cas d'usage retenu de cette exécution."""


class GesteRefuse(ValueError):
    """Forme du geste refusée (texte vide, fusion d'un seul cas, fusion déjà en attente…)."""


class OliviaIndisponible(RuntimeError):
    """L'appel à Olivia a échoué ou sa réponse est illisible : rien n'est appliqué."""


# ── Lecture ────────────────────────────────────────────────────────────────────

def _maintenant() -> str:
    return datetime.now(timezone.utc).isoformat()


def porte_ouverte(execution: Execution) -> bool:
    return execution.status == ExecutionStatus.WAITING_USE_CASE_VALIDATION


def porte_approuvee(execution: Execution) -> bool:
    decisions = [h for h in (execution.validation_history or [])
                 if isinstance(h, dict) and h.get("gate") == PORTE]
    return bool(decisions) and decisions[-1].get("approved") is True


def attente_due(execution: Execution) -> bool:
    """La porte a été ouverte pour cette exécution et n'a pas été franchie : Emma ne part pas.
    Faux pour une exécution d'avant la porte (aucune revue ouverte) : elle continue comme avant."""
    return execution.revue_cas_usage is not None and not porte_approuvee(execution)


def ids_exclus_de(revue: Optional[dict]) -> Set[str]:
    return set(((revue or {}).get("retires") or {}).keys())


def ids_exclus(db, execution_id: int) -> Set[str]:
    """Cas retirés (ou fondus dans un cas fusionné) : aucun lecteur ne les voit."""
    revue = db.query(Execution.revue_cas_usage).filter(Execution.id == execution_id).scalar()
    return ids_exclus_de(revue)


def _items(db, execution_id: int):
    from app.models.deliverable_item import DeliverableItem
    return (db.query(DeliverableItem)
            .filter(DeliverableItem.execution_id == execution_id, DeliverableItem.agent_id == "ba",
                    DeliverableItem.item_type == "use_case")
            .order_by(DeliverableItem.id).all())


def _br_de(item) -> Optional[str]:
    c = item.content_parsed if isinstance(item.content_parsed, dict) else {}
    return c.get("parent_br") or item.parent_ref


def _brs_de(item) -> List[str]:
    c = item.content_parsed if isinstance(item.content_parsed, dict) else {}
    brs = list(c.get("parent_brs") or [])
    br = _br_de(item)
    return brs or ([br] if br else [])


def cas(db, execution: Execution) -> List[dict]:
    """Tous les UC d'Olivia de l'exécution, avec leur statut dans la revue (retenu, retiré, fondu)."""
    revue = execution.revue_cas_usage or {}
    retires = revue.get("retires") or {}
    fusions = revue.get("fusions") or {}
    comms = revue.get("commentaires") or {}
    sortie = []
    for it in _items(db, execution.id):
        c = it.content_parsed if isinstance(it.content_parsed, dict) else {}
        r = retires.get(it.item_id)
        statut = "retenu" if r is None else ("fondu" if r.get("motif") == "fusion" else "retire")
        sortie.append({
            "id": it.item_id, "br": _br_de(it), "brs": _brs_de(it), "titre": c.get("title") or it.item_id,
            "acteur": c.get("actor"), "parse_success": bool(it.parse_success), "statut": statut,
            "fusion": (r or {}).get("fusion"), "fusion_de": (fusions.get(it.item_id) or {}).get("sources")
            or c.get("fusion_de"), "commentaires": comms.get(it.item_id) or []})
    return sortie


def retenus(db, execution: Execution) -> List[dict]:
    return [c for c in cas(db, execution) if c["statut"] == "retenu"]


def brs_sans_cas(db, execution: Execution) -> List[dict]:
    """Exigences de l'exécution sans aucun UC retenu (signalées avant la validation)."""
    from app.models.business_requirement import BRStatus, BusinessRequirement
    brs = (db.query(BusinessRequirement)
           .filter(BusinessRequirement.execution_id == execution.id,
                   BusinessRequirement.status != BRStatus.DELETED)
           .order_by(BusinessRequirement.order_index).all())
    couvertes = {b for c in retenus(db, execution) for b in c["brs"]}
    return [{"id": b.br_id, "titre": b.requirement} for b in brs if b.br_id not in couvertes]


# ── Écriture ───────────────────────────────────────────────────────────────────

def _exiger_porte(execution: Execution) -> None:
    if not porte_ouverte(execution):
        raise PorteFermee(
            f"l'exécution {execution.id} n'attend pas la revue des cas d'usage "
            f"(statut {getattr(execution.status, 'value', execution.status)}) : ce geste ne serait lu par personne")


def ouvrir(db, execution: Execution, uc_initiaux: int) -> dict:
    """Ouvre la revue (une fois) : la porte est posée pour cette exécution. Sans commit."""
    if execution.revue_cas_usage is None:
        execution.revue_cas_usage = {
            "ouverte_le": _maintenant(), "uc_initiaux": int(uc_initiaux), "retires": {}, "fusions": {},
            "commentaires": {}, "fusion_en_attente": None,
            "journal": [{"n": 1, "geste": "ouverture", "ids": [], "origine": "orchestrateur",
                         "user_id": None, "at": _maintenant(), "uc": int(uc_initiaux)}]}
        flag_modified(execution, "revue_cas_usage")
    return execution.revue_cas_usage


def _revue(execution: Execution) -> dict:
    revue = copy.deepcopy(execution.revue_cas_usage) if execution.revue_cas_usage else None
    if revue is None:
        raise PorteFermee(f"la revue des cas d'usage n'a jamais été ouverte pour l'exécution {execution.id}")
    return revue


def _tracer(revue: dict, geste: str, ids: Iterable[str], origine: str, user_id: Optional[int], **extra) -> int:
    n = len(revue.setdefault("journal", [])) + 1
    revue["journal"].append({"n": n, "geste": geste, "ids": list(ids), "origine": origine,
                             "user_id": user_id, "at": _maintenant(), **extra})
    return n


def _ecrire(db, execution: Execution, revue: dict) -> dict:
    execution.revue_cas_usage = revue
    flag_modified(execution, "revue_cas_usage")
    db.commit()
    return revue


def _verifier_retenus(db, execution: Execution, ids: Iterable[str]) -> List[str]:
    connus = {c["id"]: c for c in cas(db, execution)}
    sortie = []
    for i in ids:
        i = str(i).strip()
        if i not in connus:
            raise CasInconnu(f"{i!r} n'est pas un cas d'usage d'Olivia pour cette exécution")
        if connus[i]["statut"] != "retenu":
            raise CasInconnu(f"{i} n'est plus retenu ({connus[i]['statut']})")
        if i not in sortie:
            sortie.append(i)
    return sortie


def retirer(db, execution: Execution, ids: List[str], user_id: Optional[int], origine: str = "bouton") -> dict:
    """Retire des cas (sans IA, immédiat, gratuit). Le cas reste en base, marqué."""
    _exiger_porte(execution)
    ids = _verifier_retenus(db, execution, ids)
    if not ids:
        raise GesteRefuse("aucun cas à retirer")
    revue = _revue(execution)
    n = _tracer(revue, "retrait", ids, origine, user_id)
    for i in ids:
        revue["retires"][i] = {"motif": "retrait", "geste": n, "at": _maintenant()}
    return _ecrire(db, execution, revue)


def retablir(db, execution: Execution, uc_id: str, user_id: Optional[int]) -> dict:
    """Rétablit un cas retiré (pas un cas fondu dans une fusion : la fusion l'a remplacé)."""
    _exiger_porte(execution)
    revue = _revue(execution)
    r = (revue.get("retires") or {}).get(uc_id)
    if r is None:
        raise CasInconnu(f"{uc_id!r} n'est pas un cas retiré")
    if r.get("motif") != "retrait":
        raise GesteRefuse(f"{uc_id} est fondu dans {r.get('fusion')} : il ne se rétablit pas seul")
    del revue["retires"][uc_id]
    _tracer(revue, "retablissement", [uc_id], "bouton", user_id)
    return _ecrire(db, execution, revue)


def commenter(db, execution: Execution, uc_id: str, texte: str, user_id: Optional[int]) -> dict:
    """Remarque structurée sur un cas, relue par Olivia quand elle reprend ce cas (fusion)."""
    _exiger_porte(execution)
    texte = (texte or "").strip()
    if not texte:
        raise GesteRefuse("écrivez votre commentaire avant de l'enregistrer")
    if len(texte) > MAX_COMMENTAIRE:
        raise GesteRefuse(f"commentaire de {len(texte)} caractères : {MAX_COMMENTAIRE} au plus")
    _verifier_retenus(db, execution, [uc_id])
    revue = _revue(execution)
    n = _tracer(revue, "commentaire", [uc_id], "bouton", user_id, texte=texte)
    revue.setdefault("commentaires", {}).setdefault(uc_id, []).append({"texte": texte, "geste": n, "at": _maintenant()})
    return _ecrire(db, execution, revue)


def _id_suivant(db, execution: Execution, br: Optional[str], reserves: Set[str]) -> str:
    """Identifiant d'un cas fusionné : à la suite des cas de l'exigence de sa première source
    (UC-001-07 après UC-001-06), jamais un identifiant existant."""
    existants = {it.item_id for it in _items(db, execution.id)} | reserves
    m = re.match(r"^BR-(\w+)$", br or "")
    prefixe = f"UC-{m.group(1)}-" if m else "UC-FUS-"
    nums = [int(x[len(prefixe):]) for x in existants if x.startswith(prefixe) and x[len(prefixe):].isdigit()]
    k = max(nums + [0]) + 1
    while f"{prefixe}{k:02d}" in existants:
        k += 1
    return f"{prefixe}{k:02d}"


def _appliquer_fusion(db, execution: Execution, revue: dict, sources: List[str], cas_redige: dict,
                      geste: int, modele: Optional[str], reserves: Set[str]) -> str:
    """Écrit le cas fusionné (ligne `deliverable_items` d'Olivia) et marque ses sources. Sans commit."""
    from app.models.deliverable_item import DeliverableItem
    par_id = {c["id"]: c for c in cas(db, execution)}
    br = par_id[sources[0]]["br"]
    brs = sorted({b for s in sources for b in par_id[s]["brs"]})
    nouvel_id = _id_suivant(db, execution, br, reserves)
    reserves.add(nouvel_id)
    contenu = dict(cas_redige, id=nouvel_id, parent_br=br, parent_brs=brs, fusion_de=list(sources))
    db.add(DeliverableItem(
        execution_id=execution.id, agent_id="ba", parent_ref=br, item_id=nouvel_id, item_type="use_case",
        content_parsed=contenu, content_raw=json.dumps(contenu, ensure_ascii=False), parse_success=True,
        model_used=modele))
    for s in sources:
        revue["retires"][s] = {"motif": "fusion", "fusion": nouvel_id, "geste": geste, "at": _maintenant()}
    revue.setdefault("fusions", {})[nouvel_id] = {"sources": list(sources), "geste": geste, "at": _maintenant()}
    return nouvel_id


# ── Olivia ─────────────────────────────────────────────────────────────────────

SYSTEME_OLIVIA = (
    "Tu es Olivia, Business Analyst Salesforce. Le client revoit tes cas d'usage avant la suite du "
    "projet : chaque cas retenu coûte (synthèse, conception, tests). Tu réponds UNIQUEMENT par un objet "
    "JSON valide, dans la langue des cas d'usage.")


def _resume_cas(c: dict, contenu: dict, comms: List[dict]) -> dict:
    sortie = {"id": c["id"], "parent_br": c["br"], "title": c["titre"], "actor": c.get("acteur")}
    for k in ("trigger", "main_flow", "alt_flows", "acceptance_criteria", "sf_objects"):
        if contenu.get(k):
            sortie[k] = contenu[k]
    if comms:
        sortie["commentaires_du_client"] = [x["texte"] for x in comms]
    return sortie


def _contexte(db, execution: Execution, ids: Optional[List[str]] = None) -> List[dict]:
    contenus = {it.item_id: (it.content_parsed if isinstance(it.content_parsed, dict) else {})
                for it in _items(db, execution.id)}
    sortie = []
    for c in retenus(db, execution):
        if ids is None or c["id"] in ids:
            sortie.append(_resume_cas(c, contenus.get(c["id"], {}), c["commentaires"]))
    return sortie


FORME_CAS = ('{"title": "...", "actor": "...", "trigger": "...", "main_flow": ["..."], "alt_flows": ["..."], '
             '"acceptance_criteria": ["GIVEN ... WHEN ... THEN ..."], "sf_objects": ["..."]}')


def _appeler_olivia(execution: Execution, prompt: str) -> dict:
    """Un appel au routeur pour Olivia (tâche ``revue_uc``) ; rend l'objet JSON et le modèle."""
    from app.services.llm_service import generate_llm_response
    from app.services.sortie_json import SortieIllisibleError, lire_sortie_json
    reponse = generate_llm_response(
        prompt=prompt, agent_type="ba", system_prompt=SYSTEME_OLIVIA, max_tokens=MAX_TOKENS_OLIVIA,
        temperature=0.2, user_id=execution.user_id, execution_id=execution.id,
        project_id=execution.project_id, tache=TACHE_OLIVIA)
    if reponse.get("success", True) is False:
        raise OliviaIndisponible(f"appel à Olivia en échec : {reponse.get('error') or 'sans motif'}")
    try:
        objet = lire_sortie_json(reponse.get("content"), "Olivia")
    except SortieIllisibleError as e:
        raise OliviaIndisponible(str(e)) from e
    return {"objet": objet, "modele": reponse.get("model"), "avis_repli": reponse.get("avis_repli"),
            "tokens_entree": reponse.get("input_tokens") or 0, "tokens_sortie": reponse.get("output_tokens") or 0}


def _cas_valide(cas_redige: Any) -> dict:
    if not isinstance(cas_redige, dict) or not str(cas_redige.get("title") or "").strip():
        raise OliviaIndisponible("le cas fusionné rendu par Olivia n'a pas de titre")
    return {k: v for k, v in cas_redige.items() if k not in ("id", "parent_br", "parent_brs", "fusion_de")}


def proposer_fusion(db, execution: Execution, ids: List[str], user_id: Optional[int],
                    consigne: Optional[str] = None) -> dict:
    """« Fusionner avec… » : Olivia rédige le cas fusionné, montré avant application."""
    _exiger_porte(execution)
    ids = _verifier_retenus(db, execution, ids)
    if len(ids) < 2:
        raise GesteRefuse("une fusion porte sur deux cas ou plus")
    if (execution.revue_cas_usage or {}).get("fusion_en_attente"):
        raise GesteRefuse("une fusion attend déjà votre réponse : acceptez-la ou refusez-la d'abord")
    consigne = (consigne or "").strip()[:MAX_DEMANDE]
    prompt = (
        "Le client demande de FUSIONNER ces cas d'usage en un seul, qui couvre tout ce qu'ils couvrent "
        "(flux, variantes, critères d'acceptation), sans perte et sans doublon. Les commentaires du "
        "client sur ces cas s'appliquent.\n"
        + (f"Consigne du client : {consigne}\n" if consigne else "")
        + f"\nCas à fusionner :\n{json.dumps(_contexte(db, execution, ids), ensure_ascii=False, indent=1)}\n\n"
        f"Réponds par : {{\"cas\": {FORME_CAS}, \"explication\": \"une phrase\"}}")
    r = _appeler_olivia(execution, prompt)
    cas_redige = _cas_valide(r["objet"].get("cas"))
    db.refresh(execution)
    _exiger_porte(execution)
    revue = _revue(execution)
    par_id = {c["id"]: c for c in cas(db, execution)}
    attente = {"sources": ids, "cas": cas_redige, "explication": str(r["objet"].get("explication") or ""),
               "id_prevu": _id_suivant(db, execution, par_id[ids[0]]["br"], set()),
               "modele": r["modele"], "avis_repli": r["avis_repli"], "at": _maintenant()}
    revue["fusion_en_attente"] = attente
    _tracer(revue, "fusion_proposee", ids, "bouton", user_id, modele=r["modele"],
            tokens_entree=r["tokens_entree"], tokens_sortie=r["tokens_sortie"])
    _ecrire(db, execution, revue)
    return attente


def decider_fusion(db, execution: Execution, accepter: bool, user_id: Optional[int]) -> dict:
    """Accepter : le cas fusionné entre, ses sources sont marquées. Refuser : rien ne change."""
    _exiger_porte(execution)
    revue = _revue(execution)
    attente = revue.get("fusion_en_attente")
    if not attente:
        raise GesteRefuse("aucune fusion n'attend de réponse")
    revue["fusion_en_attente"] = None
    if not accepter:
        _tracer(revue, "fusion_refusee", attente["sources"], "bouton", user_id)
        return _ecrire(db, execution, revue)
    _verifier_retenus(db, execution, attente["sources"])
    n = _tracer(revue, "fusion_acceptee", attente["sources"], "bouton", user_id)
    nouvel = _appliquer_fusion(db, execution, revue, attente["sources"], attente["cas"], n,
                               attente.get("modele"), set())
    revue["journal"][-1]["resultat"] = nouvel
    return _ecrire(db, execution, revue)


# ── Propositions du chat ───────────────────────────────────────────────────────

def _uc_valide(x: Any) -> Optional[str]:
    x = str(x or "").strip()
    return x if MOTIF_UC.match(x) else None


def proposer_depuis_chat(db, execution: Execution, message: str, router=None) -> Optional[dict]:
    """Une demande large dans le chat d'Olivia (« regroupe tous les cas de facturation ») : Olivia
    répond par une proposition structurée (retraits, fusions rédigées, gain en crédits), que le client
    accepte ou refuse d'un clic. None : le message ne demande aucun changement de la liste.

    Rien n'est appliqué ici. Une opération qui nomme un cas inconnu ou déjà retiré est écartée et
    la proposition le dit (``ecartees``) : rien n'est deviné."""
    _exiger_porte(execution)
    message = (message or "").strip()[:MAX_DEMANDE]
    prompt = (
        "Le client t'écrit pendant la revue de tes cas d'usage. S'il te demande de RETIRER ou de "
        "FUSIONNER des cas (même largement : « regroupe tous les cas de facturation »), propose les "
        "opérations ; sinon, ne propose rien.\n"
        f"\nMessage du client : {message}\n"
        f"\nCas d'usage retenus :\n{json.dumps(_contexte(db, execution), ensure_ascii=False)}\n\n"
        "Réponds par : {\"operations\": false} si le message ne demande aucun changement de la liste ; "
        "sinon {\"operations\": true, \"explication\": \"une ou deux phrases\", "
        "\"retraits\": [{\"id\": \"UC-...\", \"motif\": \"...\"}], "
        f"\"fusions\": [{{\"sources\": [\"UC-...\", \"UC-...\"], \"cas\": {FORME_CAS}}}]}}")
    r = _appeler_olivia(execution, prompt)
    o = r["objet"]
    if not o.get("operations"):
        return None
    db.refresh(execution)
    _exiger_porte(execution)
    connus = {c["id"]: c for c in cas(db, execution)}
    utilises: Set[str] = set()
    ecartees: List[str] = []
    retraits, fusions = [], []
    for x in o.get("retraits") or []:
        i = _uc_valide((x or {}).get("id") if isinstance(x, dict) else x)
        if not i or i not in connus or connus[i]["statut"] != "retenu" or i in utilises:
            ecartees.append(f"retrait de {(x or {}).get('id') if isinstance(x, dict) else x} : cas inconnu ou déjà retiré")
            continue
        utilises.add(i)
        retraits.append({"id": i, "titre": connus[i]["titre"], "motif": str((x or {}).get("motif") or "")})
    for f in o.get("fusions") or []:
        sources = [_uc_valide(s) for s in ((f or {}).get("sources") or [])]
        if (not sources or None in sources or len(set(sources)) < 2
                or any(s not in connus or connus[s]["statut"] != "retenu" or s in utilises for s in sources)):
            ecartees.append(f"fusion de {', '.join(map(str, (f or {}).get('sources') or []))} : "
                            "cas inconnus, déjà retirés ou déjà pris par une autre opération")
            continue
        try:
            cas_redige = _cas_valide((f or {}).get("cas"))
        except OliviaIndisponible as e:
            ecartees.append(f"fusion de {', '.join(sources)} : {e}")
            continue
        utilises.update(sources)
        fusions.append({"sources": sources, "titres": [connus[s]["titre"] for s in sources], "cas": cas_redige})
    if not retraits and not fusions:
        if not ecartees:
            return None
    n_avant = sum(1 for c in connus.values() if c["statut"] == "retenu")
    n_apres = n_avant - len(retraits) - sum(len(f["sources"]) - 1 for f in fusions)
    from app.services import estimation_suite as es
    try:
        avant = es.estimer_pour_execution(db, execution, n_avant, router=router)["retenue"]["credits"]
        apres = es.estimer_pour_execution(db, execution, n_apres, router=router)["retenue"]["credits"]
        gain = {"uc_avant": n_avant, "uc_apres": n_apres, "credits_avant": avant, "credits_apres": apres,
                "credits_economises": avant - apres}
    except es.EstimationImpossible as e:
        gain = {"uc_avant": n_avant, "uc_apres": n_apres, "indisponible": str(e)}
    return {"type": "revue_cas_usage", "demande_client": message,
            "explication": str(o.get("explication") or ""), "retraits": retraits, "fusions": fusions,
            "ecartees": ecartees, "gain": gain, "modele": r["modele"], "avis_repli": r["avis_repli"],
            "cout_analyse": {"tokens_entree": r["tokens_entree"], "tokens_sortie": r["tokens_sortie"],
                             "modele": r["modele"]}}


def appliquer_proposition(db, execution: Execution, proposition: dict, message_id: int,
                          user_id: Optional[int]) -> dict:
    """Le client accepte la proposition d'Olivia : retraits et fusions, en une fois. Si la liste a
    changé depuis (un cas proposé n'est plus retenu), rien n'est appliqué (CasInconnu)."""
    _exiger_porte(execution)
    retraits = [x["id"] for x in proposition.get("retraits") or []]
    fusions = proposition.get("fusions") or []
    tous = retraits + [s for f in fusions for s in f["sources"]]
    if not tous:
        raise GesteRefuse("la proposition ne porte aucune opération")
    _verifier_retenus(db, execution, tous)
    revue = _revue(execution)
    n = _tracer(revue, "proposition_acceptee", tous, "chat", user_id, message_id=message_id)
    for i in retraits:
        revue["retires"][i] = {"motif": "retrait", "geste": n, "at": _maintenant()}
    reserves: Set[str] = set()
    resultats = [_appliquer_fusion(db, execution, revue, f["sources"], f["cas"], n, proposition.get("modele"), reserves)
                 for f in fusions]
    revue["journal"][-1]["resultat"] = resultats
    return _ecrire(db, execution, revue)


def tracer_refus_proposition(db, execution: Execution, proposition: dict, message_id: int,
                             user_id: Optional[int]) -> dict:
    """Refus : la liste ne change pas ; le refus est tracé au journal."""
    revue = _revue(execution)
    ids = [x["id"] for x in proposition.get("retraits") or []] + [
        s for f in proposition.get("fusions") or [] for s in f["sources"]]
    _tracer(revue, "proposition_refusee", ids, "chat", user_id, message_id=message_id)
    return _ecrire(db, execution, revue)


# ── Second temps du consentement, intégré à la porte (décision de Sam §0.1) ───

#: Version du texte du second temps tel que la porte le présente (frontend `PorteCasUsage`),
#: tracée avec la réponse (`opus_consent_complements.texte_version`).
#: v6 (21/12/2026) : montant au plus haut ratio mesuré (200, 201), note de l'en-tête à la moyenne, part
#: Opus jamais facturée au-delà du montant accepté.
TEXTE_VERSION_SECOND_TEMPS_PORTE = "gl22-v6-porte-uc-20261221"
NOMS_AGENTS = {"sophie": "Sophie", "olivia": "Olivia", "emma": "Emma", "marcus": "Marcus",
               "juge": "le juge de qualité"}


def noms(agents: List[str]) -> str:
    n = [NOMS_AGENTS.get(a, a) for a in agents]
    return n[0] if len(n) == 1 else (", ".join(n[:-1]) + " et " + n[-1] if n else "")


def _consentement(db, execution_id: int):
    from app.models.consentement_opus import ConsentementOpus
    return (db.query(ConsentementOpus).filter(ConsentementOpus.execution_id == execution_id)
            .order_by(ConsentementOpus.id).first())


def second_temps_a_la_porte(db, execution: Execution, router=None) -> Optional[dict]:
    """La proposition du second temps à faire à la porte (montant calculé sur les UC RETENUS), ou
    None s'il n'y a rien à décider : pas de consentement accepté, consentement d'avant les deux
    temps, bascule déjà choisie à la carte, second temps déjà répondu, ou rien d'Opus en jeu."""
    from app.models.consentement_opus import DECISION_ACCEPTE
    from app.services import consentement_opus_service as cos
    ligne = _consentement(db, execution.id)
    if ligne is None or ligne.decision != DECISION_ACCEPTE or not getattr(ligne, "deux_temps", False):
        return None
    etat = cos.lire_complements(db, ligne.id)
    if etat.bascule or etat.second_temps is not None:
        return None
    p = cos.proposer_second_temps(db, ligne, router=router).as_dict()
    if int(p.get("credits") or 0) <= 0:
        return None
    p["texte_version"] = TEXTE_VERSION_SECOND_TEMPS_PORTE
    p["agents_concernes"] = list(p.get("agents") or []) + (["juge"] if p.get("credits_reserve_juge") else [])
    return p


class SecondTempsRefuse(ValueError):
    """Réponse au second temps refusée (montant ou texte qui n'est plus celui présenté)."""


def repondre_second_temps(db, execution: Execution, user_id: int, reponse: dict, router=None) -> Optional[dict]:
    """Enregistre la réponse au second temps donnée à la porte (sans commit) ; None s'il n'y avait
    rien à décider. ``reponse`` = {"decision": supplement_accepte | bascule_sonnet, "credits",
    "texte_version"}. Refus nommé : Emma, Marcus et le juge passent sur Sonnet, annoncé."""
    from app.models.consentement_opus_complement import (
        DECISION_BASCULE, DECISION_SUPPLEMENT, OBJET_SECOND_TEMPS, ConsentementOpusComplement)
    from app.services import consentement_opus_service as cos
    from app.services.studio_consentement import lire_consommation
    p = second_temps_a_la_porte(db, execution, router=router)
    if p is None:
        return None
    decision = (reponse or {}).get("decision")
    if decision not in (DECISION_SUPPLEMENT, DECISION_BASCULE):
        raise SecondTempsRefuse(f"décision du second temps inconnue {decision!r}")
    if reponse.get("texte_version") != TEXTE_VERSION_SECOND_TEMPS_PORTE:
        raise SecondTempsRefuse(f"texte du second temps {reponse.get('texte_version')!r} : la version en "
                                f"vigueur est {TEXTE_VERSION_SECOND_TEMPS_PORTE!r}, rechargez la page")
    credits = int(reponse.get("credits") or 0) if decision == DECISION_SUPPLEMENT else 0
    if decision == DECISION_SUPPLEMENT and credits != int(p["credits"]):
        raise SecondTempsRefuse(f"montant {credits} ≠ {p['credits']} proposés pour {p['uc']} cas d'usage "
                                "retenus : la liste a changé, relisez le montant")
    ligne = _consentement(db, execution.id)
    if ligne.user_id != user_id:
        raise SecondTempsRefuse("consentement donné par un autre compte")
    etat = lire_consommation(db, execution.id)
    db.add(ConsentementOpusComplement(
        consentement_id=ligne.id, user_id=user_id, execution_id=execution.id, decision=decision,
        credits_supplementaires=credits, consommes_au_moment=etat["consommes"], plafond_avant=etat["plafond"],
        texte_version=TEXTE_VERSION_SECOND_TEMPS_PORTE, objet=OBJET_SECOND_TEMPS,
        credits_reserve_juge=int(p["credits_reserve_juge"]) if decision == DECISION_SUPPLEMENT else 0,
        uc=int(p["uc"])))
    if decision == DECISION_BASCULE:
        concernes = p["agents_concernes"]
        cos.annoncer_repli(db, execution.id, (
            f"Second temps refusé à la revue des cas d'usage : {noms(concernes)} "
            f"{'passent' if len(concernes) > 1 else 'passe'} sur {p['modele_repli']}."))
    return {"decision": decision, "credits": credits, "uc": p["uc"], "agents_concernes": p["agents_concernes"]}
