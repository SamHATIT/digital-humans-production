"""29/12/2026 — passe finale de cohérence du SDS, entre les experts et l'assemblage du document.

SDS de la 205 (contrôle qualité, 7,0/10) : la conception était bonne, mais des tests la contredisaient, des charges différaient et des
notes de travail restaient. Chaque agent voit les écarts des autres, aucun ne corrige leurs sections.

Un seul appel relit le document assemblé et rend des corrections précises : un extrait exact et son remplacement. Le code les applique
ou les refuse ; le modèle ne réécrit jamais une section. La conception et les cas d'usage, validés par le client, ne sont pas modifiés :
une contradiction qui les touche devient une question au client, avec l'hypothèse retenue (section 8.3).
"""
from __future__ import annotations

import copy
import json
import os
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

from app.services.mise_en_production import relier

#: livrable → (agent, type enregistré, clé dans `results["artifacts"]`)
CORRIGEABLES = {
    "ecarts": ("architect", "gap_analysis", "GAP"), "taches": ("architect", "wbs", "WBS"),
    "reprise": ("data", "data_specifications", "DATA_SPECS"), "formation": ("trainer", "trainer_specifications", "TRAINER_SPECS"),
    "tests": ("qa", "qa_specifications", "QA_SPECS"), "deploiement": ("devops", "devops_specifications", "DEVOPS_SPECS"),
}
VALIDES_PAR_LE_CLIENT = ("besoins", "cas_usage", "conception")
MAX_CORRECTIONS, MAX_QUESTIONS, MIN_EXTRAIT, MAX_TEXTE = 60, 15, 12, 2500
#: Longueur à partir de laquelle un extrait se passe de repère.
EXTRAIT_SUR = 60
#: Clés dont la valeur est un nom ou une référence : les changer casserait un lien entre agents.
_IDENTIFIANTS = {"id", "api_name", "developer_name", "task_type", "assigned_agent", "artifact_id", "dependencies", "gap_refs", "uc_refs",
                 "br_refs", "uc_ref", "uc_id", "test_id", "object", "field", "target_object", "target_field", "query"}
_REPERES = ("id", "api_name", "name", "uc_id", "test_id", "topic", "class_name")
_INTERNE = re.compile(r"\s*\(\s*(?:livrable|deliverable)s?\s+(?:n[o°]\s*)?\d+\s*\)", re.I)

_CONSIGNE = """You are the final editor of a Salesforce Solution Design Specification written by several specialists. Read the whole
document and make it consistent. Your output is applied by code, exactly as written.

WHAT IS AUTHORITATIVE, in this order: sections 1 to 3 (needs, requirements, use cases) and section 6 (solution design) were approved by the
client. Never correct them. Everything else must follow them:
- "ecarts" = section 7, "reprise" = section 9, "formation" = section 10, "tests" = section 11, "deploiement" = section 12, "taches" = section 13.

LOOK FOR, and correct in those sections only:
1. a test, a task or a plan that contradicts the approved design (status transition, permission, rule, order of activation);
2. two sections that disagree (order of deployment, what is active when tests run, names, numbers, dates);
3. working notes that a client must not read (internal references, remarks from one specialist to another, facts "to confirm with the
   architect" that the design already settles): replace them with the settled fact;
4. a stated gap or reservation that the design already answers.

COMPARE ONE BY ONE, because these were missed before: each hypothesis of section 2 with the rules of section 6 (for example, when is a late
or unreturned item available again?); each automation of section 6 with what is active when the tests of sections 11 and 12 run, including the
deployment to production.

WHEN YOU MUST NOT CORRECT: if the approved sections contradict each other, if a requirement is not covered by the design (for example an
e-mail is required and only a notification is designed), or if a business choice is missing, add a question to "a_confirmer" with the
hypothesis the document currently retains. Do not invent a decision, nor a workaround or a procedure that no section describes. Do not report style, length or taste.
A sentence that is only incomplete, shorter or less precise than another is NOT a contradiction: leave it. Never enrich a test.
Correct only when keeping both sentences would make a reader do the wrong thing.

OUTPUT: only this JSON object, no text around it.
{"corrections": [{"livrable": "tests", "repere": "TC-001-01", "ancien": "exact excerpt copied from the document", "nouveau": "replacement", "preuve": "exact excerpt of the sentence that settles it", "motif": "short reason"}],
 "dependances": [{"tache": "TASK-055", "ajouter": ["TASK-071"], "motif": "short reason"}],
 "a_confirmer": [{"sujet": "short title", "question": "question for the client", "hypothese": "what the document retains meanwhile"}]}
- "repere": identifier or name of the item that holds the excerpt (test case, task, gap, class); "" if it has none.
- "ancien": copied character for character from ONE cell or ONE sentence, long enough to be unique, never spanning two cells. "nouveau" replaces
  only that excerpt.
- When a test changes meaning, correct its title AND each of its preconditions and steps concerned (one correction per excerpt, same "repere"):
  a title that contradicts its own steps is worse than the original defect.
- "preuve": copied character for character from another place of the document (an approved section when there is one). Code checks that it
  exists; a correction without proof is refused.
- Never change an identifier, an API name or a query. At most %(max_c)d corrections and %(max_q)d questions, the most important first.
- An empty list is a good answer when there is nothing to correct.
Write "nouveau", "motif", "sujet", "question" and "hypothese" in %(langue)s.

DOCUMENT:
"""


def annexe_des_tests(tests: Any) -> str:
    """Le détail des tests : le document n'en montre que le titre, la passe doit pouvoir corriger leurs étapes."""
    lignes = []
    for t in (tests or {}).get("test_cases") or [] if isinstance(tests, dict) else []:
        if isinstance(t, dict):
            etapes = [f"{e.get('action')} -> {e.get('expected')}" for e in t.get("steps") or [] if isinstance(e, dict)]
            lignes.append(f"{t.get('id')} | {' ; '.join(map(str, t.get('preconditions') or []))} | {' | '.join(etapes)}")
    return ("\n\nANNEX - DETAIL OF THE TESTS (id | preconditions | step -> expected). Correctable as \"tests\"; never a proof.\n"
            + "\n".join(lignes)) if lignes else ""


def active() -> bool:
    return os.environ.get("DH_PASSE_COHERENCE", "on").lower() not in ("off", "0", "false", "non")


def prompt(texte_sds: str, langue: str) -> str:
    return _CONSIGNE % {"max_c": MAX_CORRECTIONS, "max_q": MAX_QUESTIONS,
                        "langue": "French" if (langue or "fr").startswith("fr") else "English"} + texte_sds


def demander(texte_sds: str, langue: str, execution_id: int) -> Dict[str, Any]:
    """L'appel, au modèle d'Emma pour cette exécution (journal et crédits communs)."""
    from app.services.llm_logger import log_llm_interaction
    from app.services.llm_service import exiger_reponse, generate_llm_response
    from app.services.sortie_json import lire_sortie_json
    demande = prompt(texte_sds, langue)
    r = generate_llm_response(prompt=demande, agent_type="research_analyst", max_tokens=32000, temperature=0.1, execution_id=execution_id)
    log_llm_interaction(agent_id="emma", prompt=demande, response=r.get("content") or "", execution_id=execution_id, agent_mode="coherence",
                        tokens_input=r.get("input_tokens"), tokens_output=(r.get("tokens_used") or 0) - (r.get("input_tokens") or 0),
                        model=r.get("model"), provider=r.get("provider"), success=bool(r.get("content")))
    exiger_reponse(r, "emma")
    return lire_sortie_json(r.get("content"), "emma")


# ── Application ─────────────────────────────────────────────────────────────────────────────────────

def _feuilles(o: Any, cle: str = "") -> Iterator[Tuple[Any, Any, str, str]]:
    """(contenant, index, clé, texte) de chaque chaîne."""
    for i, v in (o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ()):
        k = i if isinstance(o, dict) else cle
        if isinstance(v, str):
            yield o, i, k, v
        else:
            yield from _feuilles(v, k)


def _reperes(o: Any, repere: str) -> List[Any]:
    """Éléments qui portent ce repère."""
    trouves = []
    if isinstance(o, dict):
        if any(str(o.get(k) or "") == repere for k in _REPERES):
            return [o]
        trouves += [x for k, v in o.items() for x in ([{k: v}] if k == repere else _reperes(v, repere))]
    elif isinstance(o, list):
        trouves = [x for v in o for x in _reperes(v, repere)]
    return trouves


def _prouve(preuve: str, document: str) -> bool:
    """La phrase citée est dans le document, avec ou sans l'identifiant que le modèle met devant (« AD-11 : … »)."""
    nue = re.sub(r"^[A-Z]{2,5}(?:-\d+)+\s*[:—-]\s*", "", preuve)
    return len(nue) >= MIN_EXTRAIT and bool(_motif(nue).search(document))


def _motif(extrait: str) -> re.Pattern:
    """L'extrait vient du document rendu : espaces, apostrophes et guillemets peuvent différer."""
    s = re.escape(" ".join(extrait.split()).replace("’", "'"))
    return re.compile(s.replace("'", "['’]").replace(r"\ ", r"\s+"))


def _corriger(livrables: Dict[str, Any], c: Dict[str, Any], document: str) -> Optional[str]:
    """Applique une correction ; rend la raison du refus, ou None."""
    nom, ancien, nouveau, repere = (str(c.get(k) or "").strip() for k in ("livrable", "ancien", "nouveau", "repere"))
    if nom in VALIDES_PAR_LE_CLIENT:
        return "section deja validee par le client"
    if nom not in CORRIGEABLES or nom not in livrables:
        return f"livrable inconnu ou absent : {nom!r}"
    if not nouveau:
        return "remplacement vide"
    if " ".join(nouveau.split()) == " ".join(ancien.split()):
        return "remplacement identique"
    preuve = str(c.get("preuve") or "").strip()
    if not _prouve(preuve, document):
        return "preuve absente du document"
    if " ".join(preuve.split()) in " ".join(ancien.split()):
        return "la preuve est l'extrait lui-meme"
    if len(ancien) < MIN_EXTRAIT and not (repere and len(ancien) >= 5):
        return "extrait trop court pour etre sur"
    if max(len(ancien), len(nouveau)) > MAX_TEXTE:
        return "texte trop long pour une correction"
    portee = _reperes(livrables[nom], repere) if repere else [livrables[nom]]
    if not portee and len(ancien) >= EXTRAIT_SUR:  # assez long pour être retrouvé seul ; il doit rester unique
        portee = [livrables[nom]]
    if not portee:
        return f"repere introuvable : {repere!r}"
    motif = _motif(ancien)
    lieux = [f for x in portee for f in _feuilles(x) if motif.search(f[3])]
    libres = [f for f in lieux if f[2] not in _IDENTIFIANTS]
    if lieux and not libres:
        return "l'extrait est un identifiant"
    if not libres:
        return "extrait introuvable"
    if len(libres) > 1 or len(motif.findall(libres[0][3])) > 1:
        return "extrait present a plusieurs endroits"
    contenant, index, _, texte = libres[0]
    contenant[index] = motif.sub(lambda _m: nouveau, texte, count=1)
    return None


def _dependance(wbs: Any, d: Dict[str, Any]) -> Optional[str]:
    taches = [t for p in (wbs or {}).get("phases") or [] for t in p.get("tasks") or []]
    par_id = {t.get("id"): t for t in taches}
    ajouts = [str(x) for x in d.get("ajouter") or []]
    if d.get("tache") not in par_id or not ajouts or any(x not in par_id for x in ajouts):
        return "tache inconnue"
    refusees = [x for x in ajouts if not relier(taches, par_id[d["tache"]], x)]
    return f"boucle avec {', '.join(refusees)}" if refusees else None


def appliquer(livrables: Dict[str, Any], reponse: Dict[str, Any], document: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(livrables modifiés seulement, bilan). Les livrables reçus ne sont jamais modifiés."""
    neufs = copy.deepcopy(livrables)
    bilan: Dict[str, Any] = {"appliquees": [], "refusees": [], "a_confirmer": []}
    for c in [x for x in reponse.get("corrections") or [] if isinstance(x, dict)][:MAX_CORRECTIONS]:
        raison = _corriger(neufs, c, document)
        (bilan["refusees"] if raison else bilan["appliquees"]).append({**c, **({"raison": raison} if raison else {})})
    for d in [x for x in reponse.get("dependances") or [] if isinstance(x, dict)][:MAX_CORRECTIONS]:
        raison = _dependance(neufs.get("taches"), d)
        (bilan["refusees"] if raison else bilan["appliquees"]).append({**d, **({"raison": raison} if raison else {})})
    for q in reponse.get("a_confirmer") or []:
        if isinstance(q, dict) and str(q.get("question") or "").strip():
            q = {k: str(q.get(k) or "").strip() for k in ("sujet", "question", "hypothese")}
            if q not in bilan["a_confirmer"] and len(bilan["a_confirmer"]) < MAX_QUESTIONS:
                bilan["a_confirmer"].append(q)
    return {k: v for k, v in neufs.items() if v != livrables[k]}, bilan


def nettoyer(livrables: Dict[str, Any]) -> Dict[str, Any]:
    """Sans modèle : nos numéros de livrables, que le client ne peut pas comprendre. Rend les livrables modifiés."""
    neufs = copy.deepcopy(livrables)
    for v in neufs.values():
        for contenant, index, _, texte in list(_feuilles(v)):
            contenant[index] = _INTERNE.sub("", texte)
    return {k: v for k, v in neufs.items() if v != livrables[k]}


# ── Contenu d'un livrable d'expert ──────────────────────────────────────────────────────────────────

def lire(contenu: Any) -> Any:
    """Le contenu structuré ; celui d'Elena est un JSON dans `raw_markdown`. None s'il n'est pas lisible."""
    from app.services.sortie_json import SortieIllisibleError, lire_sortie_json
    if isinstance(contenu, dict) and set(contenu) == {"raw_markdown"}:
        try:
            return lire_sortie_json(contenu["raw_markdown"], "expert")
        except SortieIllisibleError:
            return None
    return contenu if isinstance(contenu, dict) and contenu else None


def ecrire(ancien: Any, neuf: Any) -> Any:
    if isinstance(ancien, dict) and set(ancien) == {"raw_markdown"}:
        return {"raw_markdown": "```json\n" + json.dumps(neuf, ensure_ascii=False, indent=1) + "\n```"}
    return neuf
