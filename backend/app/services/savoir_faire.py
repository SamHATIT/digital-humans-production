"""Mission F4 §2 (05/12/2026) — savoir-faire validé : une leçon n'entre que prouvée.

Inspiré de l'apprentissage par compétences d'Hermes (Nous Research, licence MIT), avec un
verrou que Sam a demandé : une leçon ne s'admet pas sur la foi d'un modèle.

Chaîne, dans l'ordre (chaque étape peut refuser, et dit pourquoi) :

1. **Origine** (`verifier_origine`) : une leçon candidate ne naît que d'un fait vérifié par
   script. Types vérifiables dans cette version :
   - ``correction_client`` : commentaire « à modifier » du client à une porte de validation
     (``executions.validation_history``), suivi d'une approbation de la même porte ;
   - ``constat_client`` : l'erreur relevée par le client est retrouvée TELLE QUELLE dans le
     livrable cité (exécution et id) ; la correction est la parole du client, dite comme telle.
   ``rejet_qa_corrige`` et ``correction_testee`` sont connus mais pas encore vérifiables par
   script : refusés, pas devinés. Tout autre type : refusé.
2. **Généralité** (`controler_generalite`) : aucun nom propre au client — noms d'API
   personnalisés (``__c``, ``__mdt``…), identifiants tirés des livrables du projet d'origine,
   exigences ``BR-``/``UC-``, adresses, liens, nom du projet. En plus du jugement du modèle.
3. **Validateur** (`valider`) : réglage ``DH_SAVOIR_FAIRE_VALIDATEUR`` — ``modele`` (défaut,
   décision de Sam : pas lui), ``humain``, ``les_deux_si_fort_impact``. Le modèle (Opus, appel
   plateforme) joue l'architecte Salesforce relecteur, sur trois critères fixes : vraie (citation
   de la documentation officielle tirée du coffre), générale, sans contradiction avec les leçons
   admises. **La décision est prise par script** (`decider`) : citation retrouvée dans la fiche
   fournie, aucune violation de généralité, aucune contradiction déclarée.
4. **Non-régression** (`evaluer_non_regression`) : rejeu sur des livrables passés, la section
   concernée régénérée par Marcus avec et sans la leçon ; une leçon qui perd des éléments,
   laisse le motif interdit, ou fait baisser la couverture programmatique (F2) est refusée.
5. **Admission** (`admettre`) : compétence au standard agentskills.io
   (``<dépôt>/<nom>/SKILL.md``, en-tête ``name``/``description``/``metadata`` de chaînes), dossier
   complet dans ``references/dossier.json``, version précédente gardée dans ``versions/``,
   événement au journal ``journal.jsonl``. Retrait (`retirer`) : la leçon reste lisible, n'est
   plus chargée.
6. **Usage** (`lecons_pour`, `bloc_prompt`) : l'orchestrateur charge les leçons admises de
   l'agent, du mode et de la tâche, et inscrit ``savoir_faire`` dans les métadonnées du livrable
   (`ou_a_servi` les retrouve).

Le dépôt est ``backend/savoir_faire/`` (versionné avec le code) ; ``DH_SAVOIR_FAIRE_DIR`` le
déplace (tests).
"""
from __future__ import annotations

import copy
import json
import logging
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import yaml

logger = logging.getLogger(__name__)

ORIGINES_VERIFIABLES = ("correction_client", "constat_client")
ORIGINES_NON_VERIFIABLES = ("rejet_qa_corrige", "correction_testee")
REGLAGES_VALIDATEUR = ("modele", "humain", "les_deux_si_fort_impact")
VARIABLE_VALIDATEUR = "DH_SAVOIR_FAIRE_VALIDATEUR"
VARIABLE_MODELE = "DH_SAVOIR_FAIRE_MODELE"
MODELE_DEFAUT = "anthropic/claude-opus"
CITATION_MIN = 20
FICHE_MAX = 8000
NOM_VALIDE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


@dataclass
class Candidat:
    nom: str
    titre: str
    regle: str
    pourquoi: str
    agents: List[str]
    modes: List[str]
    mots_cles: List[str]
    origine: Dict[str, Any]
    impact: str = "normal"                      # normal | fort
    controle: Optional[Dict[str, Any]] = None   # chemin, motif_interdit, motif_attendu


@dataclass
class Lecon:
    nom: str
    version: str
    statut: str
    titre: str
    regle: str
    agents: List[str]
    modes: List[str]
    mots_cles: List[str]
    citation: str = ""
    fiche: str = ""
    chemin: Optional[Path] = None


# ── Dépôt ───────────────────────────────────────────────────────────────

def depot() -> Path:
    v = os.environ.get("DH_SAVOIR_FAIRE_DIR")
    return Path(v) if v else Path(__file__).resolve().parents[2] / "savoir_faire"


def _horodatage() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _journal(evenement: str, nom: str, **detail) -> None:
    racine = depot()
    racine.mkdir(parents=True, exist_ok=True)
    with open(racine / "journal.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"date": _horodatage(), "evenement": evenement, "nom": nom, **detail},
                           ensure_ascii=False) + "\n")


# ── 1. Origine ──────────────────────────────────────────────────────────

def verifier_origine(db, c: Candidat) -> Tuple[bool, str]:
    from app.models.agent_deliverable import AgentDeliverable
    from app.models.execution import Execution
    o = c.origine or {}
    t = o.get("type")
    if t in ORIGINES_NON_VERIFIABLES:
        return False, (f"origine « {t} » connue mais pas encore vérifiable par script dans cette version : "
                       "refusée plutôt que devinée")
    if t not in ORIGINES_VERIFIABLES:
        return False, f"type d'origine inconnu : {t!r}"
    execution = db.query(Execution).filter(Execution.id == o.get("execution_id")).first()
    if execution is None:
        return False, f"exécution {o.get('execution_id')} introuvable"

    if t == "constat_client":
        avant, correction = o.get("avant") or "", o.get("correction") or ""
        if len(avant.strip()) < 8 or not correction.strip():
            return False, "constat sans erreur citée (8 caractères au moins) ou sans correction"
        livrable = db.query(AgentDeliverable).filter(AgentDeliverable.id == o.get("livrable_id"),
                                                     AgentDeliverable.execution_id == execution.id).first()
        if livrable is None:
            return False, f"livrable {o.get('livrable_id')} introuvable dans l'exécution {execution.id}"
        if avant not in (livrable.content or ""):
            return False, f"erreur « {avant} » introuvable telle quelle dans le livrable {livrable.id}"
        return True, (f"erreur retrouvée telle quelle dans le livrable {livrable.id} ({livrable.deliverable_type}) "
                      f"de l'exécution {execution.id} ; correction déclarée par {o.get('auteur') or 'le client'} : "
                      f"« {correction} »")

    # correction_client : commentaire « à modifier » puis approbation de la même porte
    extrait = (o.get("extrait") or "").strip()
    if len(extrait) < 12:
        return False, "extrait du commentaire client trop court (12 caractères au moins)"
    historique = execution.validation_history or []
    for i, d in enumerate(historique):
        for a in d.get("annotations") or []:
            if isinstance(a, dict) and a.get("statut") == "a_modifier" and extrait in (a.get("commentaire") or ""):
                suite = [x for x in historique[i + 1:] if x.get("gate") == d.get("gate") and x.get("approved")]
                if not suite:
                    return False, (f"commentaire trouvé à la porte {d.get('gate')} ({d.get('decided_at')}) "
                                   "mais aucune révision approuvée ensuite")
                return True, (f"correction du client à la porte {d.get('gate')} ({d.get('decided_at')}), "
                              f"révision approuvée le {suite[0].get('decided_at')}")
    return False, "extrait introuvable dans les commentaires « à modifier » de l'exécution"


# ── 2. Généralité (script) ──────────────────────────────────────────────

MOTIFS_CLIENT = [
    (re.compile(r"\b[A-Za-z][A-Za-z0-9_]*__(?:c|mdt|e|kav|x|b|r|share|history)\b"), "nom d'API personnalisé"),
    (re.compile(r"\b(?:BR|UC|GAP|AD)-\d{2,}(?:-\d+)?\b"), "référence d'exigence du projet"),
    (re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"), "adresse électronique"),
    (re.compile(r"https?://\S+"), "lien"),
]


def _valeurs(o, sortie: List[str]) -> None:
    """Valeurs textuelles d'un JSON (les clés, vocabulaire du format, sont exclues)."""
    if isinstance(o, dict):
        for v in o.values():
            _valeurs(v, sortie)
    elif isinstance(o, list):
        for v in o:
            _valeurs(v, sortie)
    elif isinstance(o, str):
        sortie.append(o)


def identifiants_du_projet(db, execution_id: int) -> set:
    """Identifiants à soulignés cités dans les livrables de l'exécution d'origine (valeurs seules)."""
    from app.models.agent_deliverable import AgentDeliverable
    ids = set()
    for (contenu,) in db.query(AgentDeliverable.content).filter(AgentDeliverable.execution_id == execution_id):
        try:
            o = json.loads(contenu)
        except (TypeError, ValueError):
            o = contenu
        textes: List[str] = []
        _valeurs(o, textes)
        for t in textes:
            ids.update(m for m in re.findall(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b", t)
                       if re.search(r"[A-Z]", m))   # snake_case minuscule = vocabulaire du format
    return ids


def controler_generalite(db, c: Candidat) -> List[str]:
    from app.models.execution import Execution
    from app.models.project import Project
    texte = "\n".join([c.titre, c.regle, c.pourquoi, " ".join(c.mots_cles or [])])
    violations = []
    for motif, libelle in MOTIFS_CLIENT:
        for m in sorted(set(motif.findall(texte))):
            violations.append(f"{libelle} : {m}")
    execution_id = (c.origine or {}).get("execution_id")
    if execution_id:
        projet = (db.query(Project).join(Execution, Execution.project_id == Project.id)
                  .filter(Execution.id == execution_id).first())
        if projet and projet.name and projet.name.lower() in texte.lower():
            violations.append(f"nom du projet : {projet.name}")
        propres = identifiants_du_projet(db, execution_id)
        mots = set(re.findall(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b", texte))
        for m in sorted(mots & propres):
            if not any(m in v for v in violations):
                violations.append(f"identifiant du projet d'origine : {m}")
    return violations


# ── 3. Validateur ───────────────────────────────────────────────────────

def reglage_validateur() -> str:
    v = (os.environ.get(VARIABLE_VALIDATEUR) or "modele").strip()
    if v not in REGLAGES_VALIDATEUR:
        raise ValueError(f"{VARIABLE_VALIDATEUR}={v!r} inconnu ; valeurs : {', '.join(REGLAGES_VALIDATEUR)}")
    return v


def validateurs_requis(reglage: str, impact: str) -> List[str]:
    if reglage == "modele":
        return ["modele"]
    if reglage == "humain":
        return ["humain"]
    return ["modele", "humain"] if impact == "fort" else ["modele"]


def _fiche_chemin(fiche: str) -> Optional[Path]:
    from app.services.coffre_service import chemin_coffre
    racine = chemin_coffre().resolve()
    nom = fiche if fiche.endswith(".md") else f"{fiche}.md"
    chemin = (racine / nom).resolve()
    if racine not in chemin.parents or not chemin.is_file():
        return None
    return chemin


def _normaliser(t: str) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


def verifier_citation_coffre(fiche: str, citation: str, fiches_fournies: Iterable[str]) -> Tuple[bool, str]:
    """La citation doit figurer (espaces normalisés, rien d'autre) dans une fiche fournie au modèle."""
    fournies = {f if f.endswith(".md") else f"{f}.md" for f in fiches_fournies}
    nom = fiche if (fiche or "").endswith(".md") else f"{fiche}.md"
    if nom not in fournies:
        return False, f"fiche « {fiche} » non fournie au validateur"
    if len(_normaliser(citation)) < CITATION_MIN:
        return False, f"citation trop courte (moins de {CITATION_MIN} caractères)"
    chemin = _fiche_chemin(nom)
    if chemin is None:
        return False, f"fiche « {fiche} » introuvable dans le coffre"
    if _normaliser(citation) not in _normaliser(chemin.read_text(encoding="utf-8", errors="ignore")):
        return False, f"citation introuvable telle quelle dans {nom}"
    return True, "citation retrouvée"


def extraits_coffre(c: Candidat, k: int = 6) -> List[Dict[str, str]]:
    """Fiches du coffre les plus proches de la leçon (BM25), texte borné à FICHE_MAX."""
    from app.services import coffre_service
    requete = " ".join([c.titre, c.regle, " ".join(c.mots_cles or [])])
    sortie = []
    for r in coffre_service.obtenir_index().rechercher(requete, k):
        chemin = _fiche_chemin(r.nom)
        if chemin is None:
            continue
        texte = chemin.read_text(encoding="utf-8", errors="ignore")
        sortie.append({"fiche": f"{r.nom}.md", "titre": r.titre,
                       "texte": texte[:FICHE_MAX] + ("\n[… fiche coupée]" if len(texte) > FICHE_MAX else "")})
    return sortie


def prompt_validateur(c: Candidat, extraits: List[Dict[str, str]], admises: List[Lecon]) -> Tuple[str, str]:
    systeme = ("Tu es un architecte Salesforce certifié (CTA) qui relit les leçons proposées pour la base de "
               "savoir-faire d'une équipe d'agents. Tu es exigeant et tu ne valides rien sans preuve. "
               "Réponds UNIQUEMENT en JSON valide.")
    fiches = "\n\n".join(f"### FICHE {e['fiche']} — {e['titre']}\n{e['texte']}" for e in extraits) or "(aucune)"
    lecons = "\n".join(f"- {l.nom} v{l.version} : {l.regle}" for l in admises) or "(aucune)"
    prompt = f"""# Leçon candidate : {c.titre}

## Règle proposée
{c.regle}

## Pourquoi (selon le proposant)
{c.pourquoi}

## Critères FIXES — juge chacun séparément
1. **vraie** : la règle est-elle exacte pour Salesforce ? Tu DOIS citer un passage de la documentation
   officielle ci-dessous qui la fonde : `fiche` = nom exact de la fiche, `citation` = passage COPIÉ TEL QUEL
   (20 caractères au moins). Une citation reformulée sera refusée par un script. Sans passage qui la fonde :
   verdict false.
2. **generale** : la règle vaut-elle pour tout client, sans aucune donnée d'un client (nom d'objet ou de
   champ personnalisé, nom d'entreprise, exigence numérotée…) ?
3. **contradiction** : contredit-elle une leçon déjà admise (liste ci-dessous) ? verdict true si oui, et
   nomme la leçon.

## Leçons déjà admises
{lecons}

## Documentation officielle (coffre Salesforce)
{fiches}

## Format
{{"vraie": {{"verdict": true|false, "fiche": "<nom.md>", "citation": "<passage exact>", "motif": "<une phrase>"}},
 "generale": {{"verdict": true|false, "motif": "<une phrase>"}},
 "contradiction": {{"verdict": true|false, "lecon": "<nom ou null>", "motif": "<une phrase>"}},
 "decision": "admettre|refuser", "motif": "<une phrase>"}}
"""
    return systeme, prompt


def decider(verdict: Any, violations_script: List[str], fiches_fournies: Iterable[str]) -> Dict[str, Any]:
    """Décision par script. Le modèle donne des éléments ; il ne décide pas."""
    motifs = []
    if not isinstance(verdict, dict) or not all(isinstance(verdict.get(k), dict)
                                                for k in ("vraie", "generale", "contradiction")):
        return {"admissible": False, "motifs": ["réponse du validateur illisible (critères absents)"],
                "citation_verifiee": False}
    v = verdict["vraie"]
    ok_cit, motif_cit = verifier_citation_coffre(str(v.get("fiche") or ""), str(v.get("citation") or ""),
                                                 fiches_fournies)
    if v.get("verdict") is not True:
        motifs.append(f"vraie : non selon le validateur ({v.get('motif') or 'sans motif'})")
    elif not ok_cit:
        motifs.append(f"vraie : {motif_cit}")
    if verdict["generale"].get("verdict") is not True:
        motifs.append(f"générale : non selon le validateur ({verdict['generale'].get('motif') or 'sans motif'})")
    if violations_script:
        motifs.append("générale : données du client trouvées par script — " + "; ".join(violations_script))
    if verdict["contradiction"].get("verdict") is not False:
        motifs.append(f"contradiction avec une leçon admise : {verdict['contradiction'].get('lecon')} "
                      f"({verdict['contradiction'].get('motif') or 'sans motif'})")
    return {"admissible": not motifs, "motifs": motifs, "citation_verifiee": ok_cit,
            "decision_du_modele": verdict.get("decision")}


def appeler_validateur(systeme: str, prompt: str, max_tokens: int = 3000) -> Dict[str, Any]:
    """Appel plateforme (aucun client concerné) sur le modèle du réglage, journalisé.

    Le compte débité est ``DH_COMPTE_PLATEFORME_ID`` ; un modèle servi autre que celui demandé
    (repli) est une erreur : on ne valide pas sur un autre validateur sans le dire."""
    from app.services.consentement_opus_service import compte_plateforme
    from app.services.llm_router_service import LLMRequest, get_llm_router
    compte = compte_plateforme()
    if compte is None:
        raise RuntimeError("validateur modèle non configuré : DH_COMPTE_PLATEFORME_ID absent")
    fournisseur = os.environ.get(VARIABLE_MODELE) or MODELE_DEFAUT
    routeur = get_llm_router()
    rep = routeur.complete_sync(LLMRequest(
        prompt=prompt, system_prompt=systeme, agent_type="validateur_savoir_faire", max_tokens=max_tokens,
        temperature=0.0, user_id=compte, force_provider=fournisseur, appel_plateforme="validation savoir-faire"))
    attendu = routeur._get_model_id(fournisseur)
    try:
        from app.services.llm_logger import log_llm_interaction
        log_llm_interaction(agent_id="validateur_savoir_faire", prompt=prompt, response=rep.content or "",
                            execution_id=None, task_id=None, agent_mode="validation", rag_context=None,
                            previous_feedback=None, parsed_files=None, tokens_input=rep.tokens_in,
                            tokens_output=rep.tokens_out, model=rep.model_id, provider=rep.provider,
                            execution_time_seconds=(rep.latency_ms or 0) / 1000, success=rep.success,
                            error_message=rep.error)
    except Exception as e:  # la trace manque : on le dit
        logger.error("[F4.2] journal llm_interactions du validateur impossible : %s", e)
    if not rep.success:
        raise RuntimeError(f"validateur en échec : {rep.error}")
    if rep.model_id != attendu:
        raise RuntimeError(f"validateur servi par {rep.model_id} au lieu de {attendu} : validation refusée")
    return {"contenu": rep.content, "modele": rep.model_id, "jetons_entree": rep.tokens_in,
            "jetons_sortie": rep.tokens_out, "cout_usd": rep.cost_usd}


def valider(db, c: Candidat, appel=None, k: int = 6) -> Dict[str, Any]:
    """Origine, généralité, puis validateur(s) du réglage. Rend le dossier de validation."""
    dossier: Dict[str, Any] = {"candidat": asdict(c), "date": _horodatage()}
    ok, detail = verifier_origine(db, c)
    dossier["origine"] = {"verifiee": ok, "detail": detail}
    if not ok:
        dossier.update(statut="refusee", motifs=[f"origine : {detail}"])
        return dossier
    violations = controler_generalite(db, c)
    dossier["generalite_script"] = violations
    if violations:   # inutile de payer le modèle : le script suffit à refuser
        dossier.update(statut="refusee", motifs=["générale : données du client trouvées par script — "
                                                 + "; ".join(violations)])
        return dossier
    requis = validateurs_requis(reglage_validateur(), c.impact)
    dossier["validateurs_requis"] = requis
    if "modele" in requis:
        extraits = extraits_coffre(c, k)
        admises = [l for l in lire_lecons() if l.statut == "admise" and l.nom != c.nom]
        systeme, prompt = prompt_validateur(c, extraits, admises)
        appel = appel or appeler_validateur
        sortie = appel(systeme, prompt)
        verdict = _lire_json(sortie.get("contenu") or "")
        decision = decider(verdict, violations, [e["fiche"] for e in extraits])
        dossier["modele"] = {"fiches_fournies": [e["fiche"] for e in extraits], "verdict": verdict,
                             "decision": decision, **{k2: v for k2, v in sortie.items() if k2 != "contenu"}}
        if not decision["admissible"]:
            dossier.update(statut="refusee", motifs=decision["motifs"])
            return dossier
    if "humain" in requis:
        dossier.update(statut="en_attente_humain", motifs=["un expert humain doit valider (réglage)"])
        return dossier
    dossier.update(statut="validee", motifs=[])
    return dossier


def _lire_json(texte: str) -> Any:
    texte = (texte or "").strip()
    texte = re.sub(r"^```(?:json)?\s*|\s*```$", "", texte)
    try:
        return json.loads(texte)
    except ValueError:
        m = re.search(r"\{.*\}", texte, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                return None
        return None


# ── 4. Non-régression ───────────────────────────────────────────────────

def _lire_chemin(o: Any, chemin: str) -> Any:
    for p in chemin.split("."):
        o = o.get(p) if isinstance(o, dict) else None
    return o


def _poser_chemin(o: Dict, chemin: str, valeur: Any) -> Dict:
    o = copy.deepcopy(o)
    parties = chemin.split(".")
    cur = o
    for p in parties[:-1]:
        cur = cur.setdefault(p, {})
    cur[parties[-1]] = valeur
    return o


def _noms(section: Any) -> List[str]:
    noms = []
    elements = section if isinstance(section, list) else [x for v in (section or {}).values()
                                                         if isinstance(v, list) for x in v]
    for e in elements:
        if isinstance(e, dict):
            n = next((e.get(k) for k in ("rule_name", "api_name", "developer_name", "name", "label") if e.get(k)), None)
            if n:
                noms.append(str(n))
    return noms


def evaluer_non_regression(c: Candidat, conception: Dict, sans: Any, avec: Any,
                           use_cases: Optional[List] = None, exigences: Optional[List] = None,
                           chemin: Optional[str] = None) -> Dict[str, Any]:
    """Décision par script sur UN livrable passé : section régénérée sans la leçon (témoin du
    bruit du rejeu) et avec. « degrade » si la leçon perd un élément de la section d'origine,
    laisse le motif interdit, n'amène pas le motif attendu, ou fait baisser la couverture."""
    from app.services import couverture_typee
    chemin = chemin or (c.controle or {}).get("chemin")
    if not chemin:
        return {"decision": "degrade", "motifs": ["aucune section de rejeu déclarée (controle.chemin)"]}
    origine = _lire_chemin(conception, chemin)
    motifs = []
    perdus = sorted(set(_noms(origine)) - set(_noms(avec)))
    if perdus:
        motifs.append(f"éléments perdus avec la leçon : {', '.join(perdus)}")
    texte_avec = json.dumps(avec, ensure_ascii=False)
    interdit = (c.controle or {}).get("motif_interdit")
    attendu = (c.controle or {}).get("motif_attendu")
    if interdit and re.search(interdit, texte_avec):
        motifs.append(f"motif interdit encore présent : /{interdit}/")
    interdit_origine = bool(interdit and re.search(interdit, json.dumps(origine, ensure_ascii=False)))
    if attendu and interdit_origine and not re.search(attendu, texte_avec):
        motifs.append(f"motif attendu absent là où l'erreur figurait : /{attendu}/")
    ucs = use_cases if use_cases is not None else []
    r_sans = couverture_typee.calculer(_poser_chemin(conception, chemin, sans), ucs, exigences or [], [])
    r_avec = couverture_typee.calculer(_poser_chemin(conception, chemin, avec), ucs, exigences or [], [])
    s_sans, s_avec = r_sans.get("overall_score", 0), r_avec.get("overall_score", 0)
    if s_avec < s_sans:
        motifs.append(f"couverture en baisse : {s_sans} % sans la leçon → {s_avec} % avec")
    e_sans, e_avec = len(r_sans.get("erreurs_conception") or []), len(r_avec.get("erreurs_conception") or [])
    if e_avec > e_sans:
        motifs.append(f"erreurs de conception en hausse : {e_sans} → {e_avec}")
    noms_origine = set(_noms(origine))
    ajouts_avec = sorted(set(_noms(avec)) - noms_origine)
    ajouts_sans = sorted(set(_noms(sans)) - noms_origine)
    perdus_sans = sorted(noms_origine - set(_noms(sans)))
    temoin_instable = bool(ajouts_sans or perdus_sans)
    if ajouts_avec and not temoin_instable:
        motifs.append(f"éléments ajoutés avec la leçon sans demande : {', '.join(ajouts_avec)}")
    if motifs:
        decision = "degrade"
    elif temoin_instable:
        # Le rejeu sans leçon change déjà la section : on ne sait pas attribuer un écart à la leçon.
        decision = "non_concluant"
        motifs.append("rejeu témoin instable (sans la leçon, la section change déjà : "
                      f"ajouts {ajouts_sans or 'aucun'}, pertes {perdus_sans or 'aucune'})"
                      + (f" ; ajouts avec la leçon : {', '.join(ajouts_avec)}" if ajouts_avec else ""))
    else:
        corrige = interdit_origine and not (interdit and re.search(interdit, texte_avec))
        decision = "ameliore" if (corrige or s_avec > s_sans) else "neutre"
    return {"decision": decision, "motifs": motifs, "score_sans": s_sans, "score_avec": s_avec,
            "ajouts_avec": ajouts_avec, "ajouts_sans": ajouts_sans, "perdus_sans": perdus_sans,
            "elements_origine": len(_noms(origine)), "elements_sans": len(_noms(sans)),
            "elements_avec": len(_noms(avec))}


def rejouer_section(conception: Dict, chemin: str, bloc_lecon: Optional[str], execution_id: int,
                    project_id: int) -> Any:
    """Rejeu réel : Marcus (mode patch) régénère la section, avec le bloc de leçon au point
    d'injection de production (retour_client), ou sans (témoin)."""
    from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
    cle = chemin.split(".")[-1]
    tache = {"mode": "patch", "execution_id": execution_id, "project_id": project_id,
             "input_content": json.dumps({"section_key": cle, "current_section": _lire_chemin(conception, chemin),
                                          "fix_instructions": []}, ensure_ascii=False)}
    if bloc_lecon:
        tache["retour_client"] = bloc_lecon
    sortie = SolutionArchitectAgent().run(tache)
    if not sortie.get("success"):
        raise RuntimeError(sortie.get("error") or "rejeu en échec")
    contenu = sortie.get("content")
    if isinstance(contenu, dict) and cle in contenu and len(contenu) <= 2:
        contenu = contenu[cle]
    return contenu, sortie.get("metadata") or {}


# ── 5. Admission, versions, retrait ─────────────────────────────────────

def _verifier_nom(nom: str) -> None:
    if not isinstance(nom, str) or len(nom) > 64 or not NOM_VALIDE.fullmatch(nom):
        raise ValueError(f"nom de compétence invalide (agentskills.io : minuscules, chiffres, tirets) : {nom!r}")


def _description(c: Candidat) -> str:
    d = f"{c.titre}. À charger pour : {', '.join(c.agents)} ({', '.join(c.modes) or 'tous modes'})"
    if c.mots_cles:
        d += f" quand la tâche touche {', '.join(c.mots_cles)}"
    return (d + ".")[:1024]


def _lire_entete(chemin: Path) -> Tuple[Dict, str]:
    texte = chemin.read_text(encoding="utf-8")
    _, entete, corps = texte.split("---", 2)
    return yaml.safe_load(entete) or {}, corps


def _ecrire_skill(chemin: Path, entete: Dict, corps: str) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text("---\n" + yaml.safe_dump(entete, allow_unicode=True, sort_keys=False, width=100)
                      + "---\n" + corps.lstrip("\n"), encoding="utf-8")


def admettre(c: Candidat, validation: Dict[str, Any], non_regression: Dict[str, Any]) -> Path:
    """Écrit la compétence (nouvelle version si elle existe), garde la précédente, journalise."""
    _verifier_nom(c.nom)
    if non_regression.get("decision") not in ("ameliore", "neutre"):
        raise ValueError(f"non-régression « {non_regression.get('decision')} » : admission refusée")
    dossier_lecon = depot() / c.nom
    skill = dossier_lecon / "SKILL.md"
    version = 1
    if skill.exists():
        ancienne, _ = _lire_entete(skill)
        version = int((ancienne.get("metadata") or {}).get("version") or 0) + 1
        (dossier_lecon / "versions").mkdir(parents=True, exist_ok=True)
        (dossier_lecon / "versions" / f"v{version - 1}.md").write_text(skill.read_text(encoding="utf-8"),
                                                                       encoding="utf-8")
    o = c.origine or {}
    entete = {
        "name": c.nom,
        "description": _description(c),
        "license": "propriétaire Samhatit Consulting",
        "metadata": {
            "version": str(version),
            "statut": "admise",
            "agents": ",".join(c.agents),
            "modes": ",".join(c.modes),
            "mots_cles": ",".join(c.mots_cles),
            "impact": c.impact,
            "origine": f"{o.get('type')} · exécution {o.get('execution_id')}"
                       + (f" · livrable {o.get('livrable_id')}" if o.get("livrable_id") else ""),
            "validateur": str(validation.get("validateur")),
            "modele_validateur": str(validation.get("modele") or ""),
            "source_officielle": str(validation.get("fiche") or ""),
            "non_regression": f"{non_regression.get('decision')} sur {non_regression.get('livrables')}",
            "admise_le": _horodatage(),
        },
    }
    corps = f"""# {c.titre}

## Règle
{c.regle}

## Pourquoi
{c.pourquoi}

## Source officielle (coffre Salesforce, `{validation.get('fiche')}`)
> {validation.get('citation')}

## Origine
{o.get('type')} — exécution {o.get('execution_id')}{f", livrable {o.get('livrable_id')}" if o.get('livrable_id') else ''}.
Le dossier complet (validation, non-régression) est dans `references/dossier.json`.
"""
    _ecrire_skill(skill, entete, corps)
    (dossier_lecon / "references").mkdir(parents=True, exist_ok=True)
    (dossier_lecon / "references" / "dossier.json").write_text(json.dumps(
        {"version": version, "candidat": asdict(c), "origine": o, "validation": validation,
         "non_regression": non_regression}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    _journal("admission", c.nom, version=version)
    logger.info("[F4.2] leçon %s admise (version %s)", c.nom, version)
    return skill


def retirer(nom: str, motif: str) -> Path:
    _verifier_nom(nom)
    skill = depot() / nom / "SKILL.md"
    if not skill.exists():
        raise FileNotFoundError(f"leçon {nom} introuvable")
    entete, corps = _lire_entete(skill)
    version = int(entete["metadata"]["version"])
    (skill.parent / "versions").mkdir(parents=True, exist_ok=True)
    (skill.parent / "versions" / f"v{version}.md").write_text(skill.read_text(encoding="utf-8"), encoding="utf-8")
    entete["metadata"].update(version=str(version + 1), statut="retiree", retiree_le=_horodatage(),
                              motif_retrait=motif)
    _ecrire_skill(skill, entete, corps)
    _journal("retrait", nom, version=version + 1, motif=motif)
    return skill


# ── 6. Usage ────────────────────────────────────────────────────────────

def lire_lecons() -> List[Lecon]:
    racine = depot()
    if not racine.is_dir():
        return []
    lecons = []
    for skill in sorted(racine.glob("*/SKILL.md")):
        try:
            entete, corps = _lire_entete(skill)
            m = entete.get("metadata") or {}
            regle = re.search(r"## Règle\n(.*?)\n## ", corps, re.S)
            cit = re.search(r"\n> (.*)\n", corps)
            lecons.append(Lecon(
                nom=entete["name"], version=str(m.get("version")), statut=m.get("statut", ""),
                titre=corps.strip().splitlines()[0].lstrip("# ").strip(),
                regle=regle.group(1).strip() if regle else "",
                agents=[a for a in str(m.get("agents") or "").split(",") if a],
                modes=[a for a in str(m.get("modes") or "").split(",") if a],
                mots_cles=[a for a in str(m.get("mots_cles") or "").split(",") if a],
                citation=cit.group(1).strip() if cit else "", fiche=str(m.get("source_officielle") or ""),
                chemin=skill))
        except Exception as e:  # une compétence illisible n'est pas chargée, et on le dit
            logger.error("[F4.2] compétence illisible %s : %s", skill, e)
    return lecons


def lecons_pour(agent_id: str, mode: Optional[str], texte_tache: str) -> List[Lecon]:
    from app.services.agents_registry import try_resolve_agent_id
    canon = try_resolve_agent_id(agent_id) or agent_id
    texte = (texte_tache or "").lower()
    choisies = []
    for l in lire_lecons():
        if l.statut != "admise":
            continue
        if canon not in {try_resolve_agent_id(a) or a for a in l.agents}:
            continue
        if l.modes and mode not in l.modes:
            continue
        if l.mots_cles and not any(k.lower() in texte for k in l.mots_cles):
            continue
        choisies.append(l)
    return choisies


def bloc_prompt(lecons: List[Lecon]) -> Optional[str]:
    if not lecons:
        return None
    lignes = ["## Savoir-faire validé (leçons admises, à appliquer)"]
    for l in lecons:
        lignes.append(f"- [{l.nom} v{l.version}] {l.regle}")
        if l.citation:
            lignes.append(f"  Source officielle ({l.fiche}) : « {l.citation} »")
    return "\n".join(lignes)


def ou_a_servi(db, nom: str) -> List[Dict[str, Any]]:
    """Livrables dont les métadonnées disent que la leçon a été chargée."""
    from app.models.agent_deliverable import AgentDeliverable
    sortie = []
    for d in db.query(AgentDeliverable).filter(AgentDeliverable.content_metadata.isnot(None)).all():
        for s in (d.content_metadata or {}).get("savoir_faire") or []:
            if isinstance(s, dict) and s.get("nom") == nom:
                sortie.append({"livrable_id": d.id, "execution_id": d.execution_id,
                               "type": d.deliverable_type, "version": s.get("version")})
    return sortie


def bloc_candidat(c: Candidat, fiche: str = "", citation: str = "") -> str:
    """Bloc d'une leçon CANDIDATE, pour le rejeu de non-régression (même forme qu'une admise)."""
    return bloc_prompt([Lecon(nom=c.nom, version="candidate", statut="candidate", titre=c.titre, regle=c.regle,
                              agents=c.agents, modes=c.modes, mots_cles=c.mots_cles, citation=citation,
                              fiche=fiche)])
