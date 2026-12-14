"""Mission G / G3 (06/12/2026) — spécification QA d'Elena découpée, contrôlée, assemblée.

Décision 5 de Sam : « à découper, et à fiabiliser ». Mesure sur 196 : l'entrée F1.2 fait
~310 000 caractères (architecture 161 K, 57 UC / 208 critères 112 K) et la sortie Sonnet du
05/12 ~55 000 jetons : un appel unique ne tient pas dans les 131 072 jetons de Bolt, et il a
dépassé le délai au rejeu F1.

Découpage (choix argumenté au rapport) : par lots de CAS D'USAGE, parce que la masse de la
sortie est la matrice de traçabilité et les cas de test, qui se rattachent chacun à un UC ;
un lot se contrôle donc par script (chaque UC du lot a ≥ 1 cas de test et une ligne de
matrice). Les sections transverses (stratégie, données de test, automatisation, risques) sont
produites par un appel « socle » qui reçoit l'architecture et les écarts, sans le détail des
UC. Le schéma de sortie reste celui du prompt `elena_qa/spec` (même livrable pour le SDS).
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.services import entree_bornee as eb

UCS_PAR_LOT = 6
FOCUS = "quality_assurance"
MARQUEUR_UCS = "### USE CASES OF THIS CALL"
MARQUEUR_FIN = "### END OF USE CASES"
MARQUEUR_COMPLEMENT = "### COMPLEMENT CALL"
SECTIONS_SOCLE = ("test_strategy", "test_data_strategy", "automation_plan", "risk_assessment")
SECTIONS_LOT = ("traceability_matrix", "test_cases")
#: Mission Elena / WBS Agentforce (14/12/2026) : rubrique des comportements d'UC absents de la conception.
#: Demandée à chaque lot, non exigée par `cause_illisible` (un lot qui l'omet n'est pas redemandé : il
#: est compté dans `lots_sans_rubrique_hors_conception`, voir le rapport de mission).
SECTION_HORS_CONCEPTION = "behaviours_not_in_design"
#: Sections d'`automation_design` dont un lot reçoit le DÉTAIL des éléments que la traçabilité de ses UC
#: cite (mot entier). Le reste de la conception reste un index de noms.
DETAIL_CITE = ("flows", "apex_classes", "apex_triggers", "prompt_templates", "agentforce_agents")
#: Sections de l'architecture transmises en entier au socle ; les autres en squelette (noms).
ARCHI_SOCLE_ENTIERES = ("data_model", "security_model", "integration_points", "technical_considerations",
                        "risks", "queues", "reporting")
_COMPACT = {"ensure_ascii": False, "separators": (",", ":")}


#: Correctifs Vauclerc, lot C — lots en parallèle, sous un plafond (`DH_ELENA_LOTS_CONCURRENCE`).
#: Choix : sur 198, 1 socle (283 s) + 10 lots EN SÉRIE de 230-300 s ≈ 49 min, au-delà de
#: l'enveloppe de l'agent (20 min) et proche de celle du job SDS (2 h, tout le pipeline compris).
#: À 3 lots à la fois : 283 + 4 vagues × ~300 s ≈ 25 min, même coût (mêmes appels). 3 plutôt que
#: plus : les quatre experts tournent déjà en parallèle (DH_EXPERTS_CONCURRENCE) ; 1 redonne la série.
CONCURRENCE_LOTS_DEFAUT = 3
#: Borne d'un appel (socle, lot, complément) pour le délai de l'enveloppe : 2 × la plus longue
#: durée mesurée sur 198 (≈ 300 s), parce qu'un appel lent ne doit pas faire perdre la spec.
DUREE_APPEL_S = 600


def concurrence_lots() -> int:
    """Nombre de lots d'Elena appelés en même temps (`DH_ELENA_LOTS_CONCURRENCE`, défaut 3).

    Raises:
        ValueError: valeur non entière ou inférieure à 1 (règle 6 : rien n'est deviné).
    """
    import os
    brut = os.environ.get("DH_ELENA_LOTS_CONCURRENCE", "").strip()
    if not brut:
        return CONCURRENCE_LOTS_DEFAUT
    try:
        valeur = int(brut)
    except ValueError:
        raise ValueError(f"DH_ELENA_LOTS_CONCURRENCE={brut!r} : entier attendu") from None
    if valeur < 1:
        raise ValueError(f"DH_ELENA_LOTS_CONCURRENCE={brut!r} : au moins 1")
    return valeur


def delai_spec(contexte: Any) -> int:
    """Délai (s) de l'enveloppe de la spec découpée : socle + vagues de lots + complément,
    chacun borné par :data:`DUREE_APPEL_S`. 0 si le contexte n'est pas découpable."""
    if not est_contexte_decoupable(contexte):
        return 0
    n_lots = len(decouper_ucs(contexte["use_cases"]))
    vagues = -(-n_lots // concurrence_lots())
    return (1 + vagues + 1) * DUREE_APPEL_S


class ElenaIncompleteError(RuntimeError):
    """Spécification QA non assemblable : lot illisible deux fois, ou UC sans cas de test
    après l'appel de complément."""


def est_contexte_decoupable(contexte: Any) -> bool:
    return (isinstance(contexte, dict) and isinstance(contexte.get("architecture"), dict)
            and isinstance(contexte.get("use_cases"), list) and bool(contexte["use_cases"]))


def decouper_ucs(ucs: Sequence[Dict[str, Any]], taille: int = UCS_PAR_LOT) -> List[List[Dict[str, Any]]]:
    return [list(ucs[i:i + taille]) for i in range(0, len(ucs), taille)]


def _id(uc: Dict[str, Any]) -> str:
    return str(uc.get("id") or uc.get("uc_id") or "")


def entree_socle(contexte: Dict[str, Any]) -> str:
    parties, notes = eb.parties_expert(contexte, FOCUS)
    archi = contexte.get("architecture") or {}
    architecture = {k: (v if k in ARCHI_SOCLE_ENTIERES or k in ("artifact_id", "title") else eb.resume_structurel(v))
                    for k, v in archi.items()}
    ucs = [{"id": _id(u), "title": u.get("title"), "parent_br": u.get("parent_br")} for u in contexte["use_cases"]]
    notes = [n for n in notes if not n.startswith(("architecture:", "use_cases:"))] + [
        f"architecture: sections {', '.join(ARCHI_SOCLE_ENTIERES)} in full; others as a structural "
        "summary (element names only).",
        f"use_cases: the {len(ucs)} use cases by id and title only — their test cases are written by "
        "other calls."]
    return json.dumps({"_input_notes": notes, "project": parties["project"], "architecture": architecture,
                       "use_cases": ucs, "wbs": parties["wbs"], "gaps": parties["gaps"]}, **_COMPACT)


_CHAMP_GARDE = ("api_name", "name", "type", "values", "required", "reference_to", "formula")


def _objet_compact(o: Any) -> Any:
    """Objet du modèle de données sans prose : noms API, libellé, champs (nom, type, valeurs)."""
    if not isinstance(o, dict):
        return o
    r = {k: o[k] for k in ("api_name", "name", "label", "type", "sharing_model") if k in o}
    champs = o.get("fields") or o.get("new_fields") or o.get("custom_fields")
    if isinstance(champs, list):
        r["fields"] = [{k: c[k] for k in _CHAMP_GARDE if k in c} if isinstance(c, dict) else c for c in champs]
    return r


def modele_compact(dm: Any) -> Any:
    """Le modèle de données pour un lot : tous les objets et champs, valeurs de listes et relations,
    sans descriptions ni décisions (le socle les a). Mesuré sur 196 : 92 556 → voir le test."""
    if not isinstance(dm, dict):
        return dm
    r: Dict[str, Any] = {}
    for k, v in dm.items():
        if k in ("architecture_decisions", "erd_mermaid"):
            continue
        if isinstance(v, list) and k != "relationships":
            r[k] = [_objet_compact(o) for o in v]
        else:
            r[k] = v
    return r


# ── Mission Elena / WBS Agentforce (14/12/2026) : Elena teste la conception ────────────────
# Diagnostic sur la 199 : un lot recevait les UC d'Olivia complets, mais de la conception seulement le
# modèle de données allégé, la traçabilité du lot et un index de noms. Il lui manquait les tables de
# renommage des décisions AD-xx et le détail des automatisations que ses UC citent : Elena testait ce
# que disaient les UC (statut « Reportée », Origin « Agentforce »…) au lieu de ce que la conception
# avait retenu.

def _nom_element(o: Any) -> Optional[str]:
    if isinstance(o, dict):
        for cle in ("api_name", "developer_name", "name"):
            v = o.get(cle)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return None


def _cite(nom: str, texte: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(nom)}(?![A-Za-z0-9_])", texte) is not None


_TETE_IDENT = re.compile(r"^([A-Za-z][A-Za-z0-9_.]*)")


def _noms_agent(agent: Dict[str, Any]) -> List[str]:
    """Un agent Agentforce est cité par son nom, celui d'un de ses sujets ou d'une de ses actions."""
    noms = [n for n in [_nom_element(agent)] if n]
    for sujet in agent.get("topics") or [] if isinstance(agent.get("topics"), list) else []:
        n = _nom_element(sujet)
        if n:
            noms.append(n)
        actions = sujet.get("actions") if isinstance(sujet, dict) else None
        for a in actions if isinstance(actions, list) else []:
            tete = _TETE_IDENT.match(a.strip()) if isinstance(a, str) else None
            if tete:
                noms.append(tete.group(1))
    return noms


def tables_renommage(architecture: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Tables `remplace` des décisions d'architecture (id, sujet, table), dans l'ordre ; [] sans table."""
    dm = architecture.get("data_model") if isinstance(architecture, dict) else None
    decisions = dm.get("architecture_decisions") if isinstance(dm, dict) else None
    if not isinstance(decisions, list):
        return []
    return [{"id": d.get("id"), "topic": d.get("topic"), "remplace": d["remplace"]} for d in decisions
            if isinstance(d, dict) and isinstance(d.get("remplace"), dict) and d["remplace"]]


def bloc_commun_lots(contexte: Dict[str, Any]) -> str:
    """Partie commune à tous les lots (identique à l'octet) : les tables de renommage. '' sans table."""
    tables = tables_renommage(contexte.get("architecture") or {})
    if not tables:
        return ""
    return ("### DESIGN DECISIONS — RENAMING TABLES (same for every batch)\n"
            "The architecture consolidated the use cases. In each table `remplace`, a name written in the use "
            "cases (left) was replaced in the design by the element on the right (object, field, value, flow, "
            "class...). Test the element on the right, under its design name.\n"
            + json.dumps(tables, **_COMPACT) + "\n")


def details_cites(architecture: Dict[str, Any], texte_trace: str) -> Dict[str, List[Any]]:
    """Éléments d'`automation_design` (sections :data:`DETAIL_CITE`) que la traçabilité cite, en entier."""
    ad = architecture.get("automation_design") if isinstance(architecture, dict) else None
    if not isinstance(ad, dict):
        return {}
    r: Dict[str, List[Any]] = {}
    for section in DETAIL_CITE:
        elements = ad.get(section)
        if not isinstance(elements, list):
            continue
        retenus = [e for e in elements if isinstance(e, dict) and any(
            _cite(n, texte_trace) for n in (_noms_agent(e) if section == "agentforce_agents"
                                            else [_nom_element(e)] if _nom_element(e) else []))]
        if retenus:
            r[section] = retenus
    return r


def entree_lot(contexte: Dict[str, Any], lot: Sequence[Dict[str, Any]]) -> str:
    parties, _ = eb.parties_expert(dict(contexte, use_cases=list(lot)), FOCUS)
    archi = contexte.get("architecture") or {}
    ids = {_id(u) for u in lot}
    trace = archi.get("uc_traceability")
    if isinstance(trace, dict):
        trace = {k: v for k, v in trace.items() if k in ids}
    elif isinstance(trace, list):
        trace = [t for t in trace if isinstance(t, dict) and str(t.get("uc_id") or t.get("id")) in ids]
    architecture = {"data_model": modele_compact(archi.get("data_model")), "uc_traceability": trace,
                    "design_details": details_cites(archi, json.dumps(trace, ensure_ascii=False)),
                    "index": {k: eb.resume_structurel(v) for k, v in archi.items()
                              if k not in ("data_model", "uc_traceability", "artifact_id", "title")}}
    notes = [f"use_cases: {len(lot)} use cases of this call, fields {', '.join(eb.CHAMPS_UC[FOCUS])}.",
             "architecture: data_model with every object, field api name, type and picklist values (descriptions "
             "removed), uc_traceability of these use cases, design_details = the full design of the flows, "
             "Apex classes and triggers, prompt templates and Agentforce agents that this traceability cites, "
             "other sections as an index of element names (use these REAL names).", eb.NOTE_DEMANDE]
    return json.dumps({"_input_notes": notes, "project": parties["project"], "architecture": architecture,
                       "use_cases": parties["use_cases"]}, **_COMPACT)


def requirements_lot(contexte: Dict[str, Any], lot: Sequence[Dict[str, Any]]) -> str:
    """Entrée d'un lot (ou du complément) pour le gabarit `elena_qa/spec` : partie commune
    (:func:`bloc_commun_lots`), `MARQUEUR_CACHE`, puis l'entrée propre au lot. Sans table de
    renommage, l'entrée seule (pas de marqueur)."""
    commun = bloc_commun_lots(contexte)
    if not commun:
        return entree_lot(contexte, lot)
    from app.services.llm_router_service import MARQUEUR_CACHE
    return commun + MARQUEUR_CACHE + entree_lot(contexte, lot)


def bloc_socle() -> str:
    return ("\n\n## THIS CALL — TRANSVERSE SECTIONS ONLY (rule overriding the output format above)\n"
            "Produce ONE JSON object with exactly these keys: " + ", ".join(f"`{s}`" for s in SECTIONS_SOCLE)
            + ". Do NOT write `traceability_matrix` nor `test_cases`: other calls write them, one batch "
            "of use cases each. Convert every gap into a risk_assessment entry.")


def bloc_lot(i: int, n: int, lot: Sequence[Dict[str, Any]], complement: bool = False) -> str:
    entete = (f"\n\n{MARQUEUR_COMPLEMENT}\nThe assembled specification has NO test case for the use "
              "cases below. Write them now." if complement else
              f"\n\n## THIS CALL — BATCH {i}/{n} OF USE CASES (rule overriding the output format above)")
    lignes = [entete,
              "Produce ONE JSON object with exactly these keys: `traceability_matrix`, `test_cases`, "
              f"`{SECTION_HORS_CONCEPTION}`, for the use cases listed below ONLY (every acceptance criterion "
              "that the design implements → at least one test case, plus at least one negative test case per "
              "use case). Every test case has `uc_ref`. No other key.",
              "Test what the DESIGN retained, not the wording of the use case when they differ: the design "
              "(renaming tables, data_model, design_details) is the reference. A use case name replaced by a "
              "renaming table is tested under its design name.",
              f"A behaviour of a use case that the design does not implement (no object, field, value, flow, "
              f"Apex class, agent or action of the design carries it): do NOT write a test case for it; list it "
              f"in `{SECTION_HORS_CONCEPTION}` as {{\"uc_id\", \"behaviour\", \"acceptance_criteria_ref\", "
              "\"reason\"} (empty list if none). Every use case still gets at least one test case and one "
              "traceability_matrix row for what the design retained of it.",
              MARQUEUR_UCS]
    lignes += [f"- `{_id(u)}` {u.get('title') or ''}" for u in lot]
    lignes.append(MARQUEUR_FIN)
    return "\n".join(lignes)


def lire_json(content: str) -> Any:
    """Objet JSON d'une réponse (bloc ```json``` ou texte brut) ; dict avec `parse_error` sinon."""
    from app.utils.json_cleaner import clean_llm_json_response
    parsed, erreur = clean_llm_json_response(content or "")
    if parsed is not None:
        return parsed
    return {"raw": content, "parse_error": erreur or "JSON non analysable"}


def cause_illisible(partie: Any, cles: Sequence[str]) -> Optional[str]:
    if not isinstance(partie, dict):
        return f"la réponse n'est pas un objet JSON ({type(partie).__name__})"
    if "parse_error" in partie:
        return f"JSON non analysable : {partie['parse_error']}"
    absentes = [c for c in cles if c not in partie]
    if absentes:
        return f"clés absentes : {', '.join(absentes)}"
    return None


def ucs_sans_cas(ucs: Sequence[Dict[str, Any]], cas: Sequence[Dict[str, Any]],
                 matrice: Sequence[Dict[str, Any]]) -> List[str]:
    couverts = {str(t.get("uc_ref")) for t in cas if isinstance(t, dict)}
    traces = {str(m.get("uc_id")) for m in matrice if isinstance(m, dict)}
    return [_id(u) for u in ucs if _id(u) not in couverts or _id(u) not in traces]


def assembler(socle: Dict[str, Any], lots: Sequence[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[str]]:
    """Spécification complète au schéma `elena_qa/spec`, et les identifiants de cas renommés
    (doublons entre lots, suffixés plutôt que perdus)."""
    matrice: List[Dict[str, Any]] = []
    cas: List[Dict[str, Any]] = []
    hors_conception: List[Any] = []
    vus, renommes = set(), []
    for partie in lots:
        if isinstance(partie.get(SECTION_HORS_CONCEPTION), list):
            hors_conception += partie[SECTION_HORS_CONCEPTION]
        correspondance = {}
        for t in partie.get("test_cases") or []:
            if not isinstance(t, dict):
                continue
            t = dict(t)
            ident = str(t.get("id") or f"TC-{len(cas) + 1:03d}")
            if ident in vus:
                nouveau = f"{ident}-{len(cas) + 1}"
                correspondance[ident] = nouveau
                renommes.append(f"{ident} → {nouveau}")
                ident = nouveau
            vus.add(ident)
            t["id"] = ident
            cas.append(t)
        for m in partie.get("traceability_matrix") or []:
            if isinstance(m, dict):
                m = dict(m)
                m["test_case_ids"] = [correspondance.get(str(x), x) for x in m.get("test_case_ids") or []]
                matrice.append(m)
    doc = {"artifact_id": "QA-001", "title": "Quality Assurance Specifications",
           "test_strategy": socle.get("test_strategy"), "traceability_matrix": matrice, "test_cases": cas,
           "test_data_strategy": socle.get("test_data_strategy"),
           "automation_plan": socle.get("automation_plan"), "risk_assessment": socle.get("risk_assessment"),
           SECTION_HORS_CONCEPTION: hors_conception}
    return doc, renommes


def lots_sans_rubrique(parties: Sequence[Dict[str, Any]]) -> List[Any]:
    """Parties (numéro de lot, ou « complement » en dernier) dont la réponse n'a pas la liste
    :data:`SECTION_HORS_CONCEPTION` : déclaré dans les métadonnées, jamais deviné vide."""
    return [i for i, p in parties if not isinstance(p.get(SECTION_HORS_CONCEPTION), list)]
