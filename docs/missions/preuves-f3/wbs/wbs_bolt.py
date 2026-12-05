#!/usr/bin/env python3
"""F3.3 (a) — WBS découpé par lots de composants sur Bolt, assemblage, dépendances et complétude par script.

Principe :
  1. L'inventaire (inventaire_196.json, construit par script depuis la conception révisée)
     est découpé par catégorie, dans l'ordre données -> sécurité -> automatisations ->
     Agentforce -> interface, en lots d'au plus LOT_MAX composants et LOT_CAR caractères
     de conception.
  2. Pour chaque lot, Bolt reçoit : les entrées de la conception de ces composants (texte
     intégral, aucune coupe), les écarts (analyse 1224) qui les citent, la liste des noms
     de TOUT l'inventaire (pour citer ses dépendances), et les règles de production du WBS
     (agents, types de tâches, attribution, critères, implementation_spec) recopiées
     telles quelles de marcus_architect.yaml.
  3. Contrôle de complétude par script : chaque composant du lot doit figurer dans
     `components` d'une tâche ET son nom d'API dans le texte de cette tâche. Sinon le lot
     est relancé pour les seuls composants manquants (au plus RELANCES fois).
     Une réponse coupée par la limite (finish_reason = length) n'est JAMAIS acceptée :
     le lot est coupé en deux et refait.
     ESSAI 3 (après l'arrêt de l'essai 2 sur lot03_donnees_d2, un seul composant, Knowledge__kav,
     encore coupé à 32 000) : quand un lot d'UN composant est coupé, les tâches complètes écrites
     avant la coupure sont récupérées (recuperer_tronque.py) ; événement journalisé
     « tronque_un_composant_recupere ». Les moitiés d'un lot découpé ont désormais des étiquettes
     distinctes (_d1a, _d1b…) ; la reprise cherche une réponse au prompt identique et de même tentative.
  4. Un lot transverse produit ensuite les tâches de tests, déploiement, données et
     documentation, à partir de la liste des tâches assemblées ; contrôle : chaque classe
     et chaque déclencheur Apex a une tâche de test qui le nomme.
  5. Assemblage par script : phases dans l'ordre des catégories, numérotation TASK-xxx,
     dépendances = tâches qui portent les composants cités dans depends_on_components
     ou nommés dans le texte de la tâche (catégorie antérieure ou même catégorie),
     arêtes vers une catégorie postérieure écartées et journalisées, cycles rompus et
     journalisés.

Appel identique au routeur de production pour Bolt (llm_router_service.py) :
POST /v1/chat/completions, chat_template_kwargs.enable_thinking = false.

Usage : python wbs_bolt.py   (sorties dans sorties/bolt/)
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import re
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from recuperer_tronque import recuperer  # noqa: E402
import yaml

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
from inventaire import ORDRE, couvert, texte_tache  # noqa: E402

DEPOT = ICI.parents[3]
A = Path("/root/workspace/essai-anthropic-20261205/apres-revision")
SORTIE = ICI / "sorties" / "bolt"
URL = "http://127.0.0.1:18084/v1/chat/completions"
MODELE = "nemotron-bolt"
CONTEXTE = 131072
LOT_MAX = 8
LOT_CAR = 60000
RELANCES = 2
PARALLELE = 3
TIMEOUT = 1800

NOMS_CAT = {"donnees": "Données — modèle de données", "securite": "Sécurité et accès",
            "automatisations": "Automatisations — flows, Apex, SLA",
            "agentforce": "Agentforce — prompts, actions, agent",
            "interface": "Interface — applications, pages, LWC, rapports",
            "transverse": "Tests, déploiement, données et documentation"}

JOURNAL: list[dict] = []


def regles_production() -> str:
    """Bloc de règles recopié tel quel du prompt de production (de AVAILABLE AGENTS à GENERAL RULES exclu)."""
    y = yaml.safe_load(open(DEPOT / "backend/prompts/agents/marcus_architect.yaml"))
    p = y["modes"]["wbs"]["prompt"]
    a = p.index("## AVAILABLE AGENTS")
    b = p.index("## GENERAL RULES")
    return p[a:b].strip()


def trouver_entree(conception: dict, comp: dict):
    """Retrouve l'entrée intégrale de la conception d'où vient le composant."""
    sec = comp["section"].split(".")
    noeud = conception
    for s in sec:
        if s == "validation_rules" and isinstance(noeud, list):
            break
        noeud = noeud.get(s, {}) if isinstance(noeud, dict) else {}
    nom = comp["api_name"].lower()
    cles = ("api_name", "name", "developer_name", "rule_name", "role")
    if comp["section"] == "data_model.standard_objects.validation_rules":
        for o in conception["data_model"]["standard_objects"]:
            for vr in o.get("validation_rules") or []:
                if any(str(vr.get(k, "")).lower() == nom for k in cles):
                    return {"object": o.get("api_name"), **vr}
    if comp["section"] == "automation_design.entitlement_configuration":
        for p in conception["automation_design"]["entitlement_configuration"].get("entitlement_processes", []):
            if p.get("name", "").lower() == nom:
                return p
    if isinstance(noeud, dict) and any(str(noeud.get(k, "")).lower() == nom for k in cles):
        return noeud
    if isinstance(noeud, list):
        for x in noeud:
            if isinstance(x, dict) and any(str(x.get(k, "")).lower() == nom for k in cles):
                return x
            if isinstance(x, str) and x.lower() == nom:
                return x
    raise KeyError(f"entrée introuvable pour {comp}")


def lots(inventaire, conception):
    res = []
    for cat in ORDRE:
        courant, taille = [], 0
        for comp in [c for c in inventaire if c["categorie"] == cat]:
            e = json.dumps(trouver_entree(conception, comp), ensure_ascii=False)
            if courant and (len(courant) >= LOT_MAX or taille + len(e) > LOT_CAR):
                res.append((cat, courant))
                courant, taille = [], 0
            courant.append(comp)
            taille += len(e)
        if courant:
            res.append((cat, courant))
    return res


def ecarts_pour(gaps, comps):
    noms = [c["api_name"].lower() for c in comps]
    res = []
    for g in gaps:
        t = json.dumps(g, ensure_ascii=False).lower()
        if any(couvert(n, t) for n in noms):
            res.append(g)
    return res


def appeler(prompt: str, etiquette: str, max_tokens: int) -> dict:
    nom = re.sub(r"[^A-Za-z0-9_.-]", "_", etiquette)
    fp, fr, fm = (SORTIE / "brut" / f"{nom}.prompt.txt", SORTIE / "brut" / f"{nom}.reponse.txt",
                  SORTIE / "brut" / f"{nom}.meta.json")
    if not (fp.exists() and fp.read_text() == prompt):
        # Reprise par contenu (essai 3) : les deux moitiés d'un lot découpé portaient la même étiquette
        # dans l'essai 2 ; on cherche une réponse enregistrée au prompt identique et de même tentative.
        tent = nom.rsplit("_t", 1)[-1]
        for autre in sorted((SORTIE / "brut").glob(f"*_t{tent}.prompt.txt")):
            if autre.read_text() == prompt:
                base = str(autre)[:-len(".prompt.txt")]
                fp, fr, fm = autre, Path(base + ".reponse.txt"), Path(base + ".meta.json")
                break
    if fp.exists() and fr.exists() and fm.exists() and fp.read_text() == prompt:
        # Reprise : même étiquette, prompt identique à l'octet -> la réponse déjà obtenue est réutilisée
        # (et comptée une seule fois dans les durées : marquée « reprise »).
        entree = json.load(open(fm)) | {"reprise": True}
        JOURNAL.append(entree)
        print(f"  [{etiquette}] reprise de la réponse enregistrée", flush=True)
        return {"texte": fr.read_text(), **entree}
    charge = {"model": MODELE, "messages": [{"role": "user", "content": prompt}],
              "max_tokens": max_tokens, "temperature": 0.2,
              "chat_template_kwargs": {"enable_thinking": False}}
    t0 = time.time()
    r = httpx.post(URL, json=charge, timeout=TIMEOUT)
    duree = time.time() - t0
    r.raise_for_status()
    d = r.json()
    ch = d["choices"][0]
    entree = {"etiquette": etiquette, "duree_s": round(duree, 1), "finish_reason": ch.get("finish_reason"),
              "prompt_tokens": d["usage"]["prompt_tokens"], "completion_tokens": d["usage"]["completion_tokens"],
              "max_tokens": max_tokens}
    JOURNAL.append(entree)
    (SORTIE / "brut" / f"{nom}.prompt.txt").write_text(prompt)
    (SORTIE / "brut" / f"{nom}.reponse.txt").write_text(ch["message"].get("content") or "")
    (SORTIE / "brut" / f"{nom}.meta.json").write_text(json.dumps(entree, indent=1))
    print(f"  [{etiquette}] {entree['duree_s']} s, entrée {entree['prompt_tokens']}, "
          f"sortie {entree['completion_tokens']}, fin={entree['finish_reason']}", flush=True)
    return {"texte": ch["message"].get("content") or "", **entree}


def extraire_json(texte: str):
    """Lit un objet JSON, ou plusieurs objets {"tasks": [...]} écrits à la suite (mesuré le 05/12 sur
    le lot 1 : Bolt a réécrit un second objet après le premier). Les tâches sont fusionnées ; le nombre
    d'objets est rendu pour être journalisé, jamais ignoré en silence."""
    t = texte.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1].rsplit("```", 1)[0]
    dec = json.JSONDecoder()
    i, objets = t.find("{"), []
    while 0 <= i < len(t):
        obj, fin = dec.raw_decode(t, i)
        objets.append(obj)
        j = t.find("{", fin)
        if j < 0 or t[fin:j].strip():
            if j >= 0 and t[fin:j].strip():
                raise ValueError(f"texte entre objets JSON : {t[fin:j][:60]!r}")
            break
        i = j
    if not objets:
        raise ValueError("aucun objet JSON")
    if len(objets) == 1:
        return objets[0]
    return {"tasks": [x for o in objets for x in o.get("tasks", [])], "_objets_json": len(objets)}


def dedoublonner(taches, etiquette):
    """Retire une tâche dont tous les composants sont déjà portés par une tâche précédente du lot (journalisé)."""
    vus, gardees = set(), []
    for t in taches:
        cs = {str(c).lower() for c in t.get("components", [])}
        if cs and cs <= vus:
            JOURNAL.append({"etiquette": etiquette, "evenement": "tache_doublon_retiree", "nom": t.get("name"),
                            "components": sorted(cs)})
            continue
        vus |= cs
        gardees.append(t)
    return gardees


def estimer_jetons(texte: str) -> int:
    return int(len(texte) / 3.2) + 200  # estimation prudente ; la vraie valeur est journalisée


PROMPT_LOT = """Tu es Marcus, architecte technique Salesforce certifié (CTA). Tu produis UNE PARTIE d'un
Work Breakdown Structure (WBS) : les tâches de construction du lot de composants ci-dessous, et
seulement celles-là. D'autres lots couvrent les autres composants ; un script assemblera le tout.

## LOT : {categorie}
Composants à couvrir (TOUS, sans exception) :
{liste_lot}

## CONCEPTION DE CES COMPOSANTS (texte intégral de la conception révisée, fait foi)
{conception_lot}

## ÉCARTS (analyse d'écarts) QUI CITENT CES COMPOSANTS
{ecarts_lot}

## NOMS D'API DE TOUT LE PROJET (pour citer tes dépendances, rien d'autre)
{noms_projet}

{regles}

## RÈGLES PROPRES À CE LOT (strictes)
1. Chaque composant du lot figure dans le champ "components" d'UNE tâche exactement, et son nom
   d'API exact apparaît dans le nom ou l'implementation_spec de cette tâche.
2. Une tâche couvre 1 à 4 composants de même nature (même task_type). Pas de tâche sans composant du lot.
3. "depends_on_components" : noms d'API (pris dans la liste du projet) qui doivent exister AVANT
   cette tâche. Pas d'identifiant de tâche : le script les résout.
4. N'invente aucun nom : reprends ceux de la conception.
5. Ne produis PAS de tâche de test, de déploiement, de migration de données ni de documentation :
   un lot dédié s'en charge.
6. Langue : français pour les textes ; noms d'API inchangés.

## FORMAT DE SORTIE (JSON STRICT, rien d'autre, pas de balises markdown)
{{"tasks": [{{"local_id": "L1", "name": "verbe d'action + composant", "task_type": "<type de la table>",
  "assigned_agent": "<agent de la table>", "components": ["<nom d'API du lot>"],
  "depends_on_components": ["<nom d'API du projet>"], "gap_refs": ["GAP-..."], "uc_refs": ["UC-..."],
  "effort_days": 1.5, "priority": "P1", "implementation_spec": {{}}, "deliverables": ["..."],
  "validation_criteria": ["DONE WHEN: ...", "VERIFIED BY: ..."], "test_approach": "..."}}]}}
"""

PROMPT_TRANSVERSE = """Tu es Marcus, architecte technique Salesforce certifié (CTA). Les tâches de construction du
WBS sont déjà écrites (liste ci-dessous). Produis les tâches TRANSVERSES qui manquent :
- tests (Elena) : une tâche test_unit par classe Apex et par déclencheur Apex listés plus bas
  (une tâche peut regrouper une classe et son déclencheur), qui NOMME chaque classe/déclencheur
  couvert ; des tâches test_integration pour les parcours de flows et pour l'agent Agentforce ;
- déploiement (Jordan) : préparation du pipeline, déploiement par vagues, validation post-déploiement ;
- données (Aisha) : chargement des enregistrements de métadonnées personnalisées et données de démarrage ;
- documentation (Lucas) : documentation technique, guide utilisateur, support de formation.

## TÂCHES DÉJÀ ÉCRITES (id, type, agent, composants)
{taches}

## CLASSES ET DÉCLENCHEURS APEX (chacun doit être nommé par une tâche de test)
{apex}

{regles}

## RÈGLES PROPRES À CE LOT
1. "depends_on_tasks" : identifiants TASK-xxx pris dans la liste ci-dessus.
2. Les tests dépendent des tâches qui construisent ce qu'ils testent ; le déploiement final dépend des tests.
3. Langue : français ; noms d'API inchangés.

## FORMAT DE SORTIE (JSON STRICT, rien d'autre)
{{"tasks": [{{"local_id": "X1", "name": "...", "task_type": "<type de la table>", "assigned_agent": "<agent>",
  "components": ["<noms d'API testés ou concernés>"], "depends_on_tasks": ["TASK-..."], "uc_refs": [],
  "effort_days": 1, "priority": "P1", "implementation_spec": {{}}, "deliverables": ["..."],
  "validation_criteria": ["DONE WHEN: ...", "VERIFIED BY: ..."], "test_approach": "..."}}]}}
"""


def traiter_lot(idx, cat, comps, conception, gaps, noms_projet, regles, profondeur=0, chemin=""):
    """Produit les tâches d'un lot ; relance les manquants ; coupe en deux si la sortie est tronquée."""
    etiquette = f"lot{idx:02d}_{cat}" + (f"_d{profondeur}{chemin}" if profondeur else "")
    restants = list(comps)
    taches = []
    for tentative in range(RELANCES + 1):
        conception_lot = "\n".join(
            f"### {c['api_name']} ({c['type']})\n" + json.dumps(trouver_entree(conception, c), ensure_ascii=False, indent=1)
            for c in restants)
        prompt = PROMPT_LOT.format(
            categorie=NOMS_CAT[cat], liste_lot="\n".join(f"- {c['api_name']} ({c['type']})" for c in restants),
            conception_lot=conception_lot,
            ecarts_lot=json.dumps(ecarts_pour(gaps, restants), ensure_ascii=False, indent=1),
            noms_projet=noms_projet, regles=regles)
        dispo = CONTEXTE - estimer_jetons(prompt) - 1000
        max_tokens = max(4000, min(32000, dispo))
        rep = appeler(prompt, f"{etiquette}_t{tentative}", max_tokens)
        recupere = None
        if rep["finish_reason"] == "length":
            if len(restants) == 1:
                # Essai 3 : règle annoncée (l'essai 2 s'est arrêté ici). On garde les tâches complètes
                # écrites avant la coupure ; journalisé et compté ; si rien n'est récupérable, arrêt.
                recupere, pos, total = recuperer(rep["texte"])
                JOURNAL.append({"etiquette": f"{etiquette}_t{tentative}", "evenement": "tronque_un_composant_recupere",
                                "caracteres_gardes": pos, "caracteres_total": total})
                print(f"  [{etiquette}] un seul composant, sortie tronquée -> tâches complètes récupérées "
                      f"({pos}/{total} caractères)", flush=True)
            else:
                moitie = len(restants) // 2
                print(f"  [{etiquette}] sortie tronquée -> découpage en deux lots", flush=True)
                return (taches
                        + traiter_lot(idx, cat, restants[:moitie], conception, gaps, noms_projet, regles,
                                      profondeur + 1, chemin + "a")
                        + traiter_lot(idx, cat, restants[moitie:], conception, gaps, noms_projet, regles,
                                      profondeur + 1, chemin + "b"))
        try:
            objet = recupere if recupere is not None else extraire_json(rep["texte"])
            nouvelles = objet.get("tasks", [])
            if objet.get("_objets_json"):
                JOURNAL.append({"etiquette": f"{etiquette}_t{tentative}", "evenement": "objets_json_multiples",
                                "nombre": objet["_objets_json"]})
                print(f"  [{etiquette}] {objet['_objets_json']} objets JSON à la suite -> fusion + dédoublonnage", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"  [{etiquette}] JSON invalide ({e}) -> relance", flush=True)
            JOURNAL.append({"etiquette": f"{etiquette}_t{tentative}", "evenement": "json_invalide", "erreur": str(e)})
            continue
        for t in nouvelles:
            t["_lot"] = etiquette
            t["_categorie"] = cat
        taches = dedoublonner(taches + nouvelles, etiquette)
        manquants = []
        for c in restants:
            ok = any(c["api_name"].lower() in [str(x).lower() for x in t.get("components", [])]
                     and couvert(c["api_name"], texte_tache(t)) for t in taches)
            if not ok:
                manquants.append(c)
        JOURNAL.append({"etiquette": f"{etiquette}_t{tentative}", "evenement": "controle",
                        "composants": len(restants), "manquants": [c["api_name"] for c in manquants]})
        if not manquants:
            return taches
        print(f"  [{etiquette}] manquants après tentative {tentative} : {[c['api_name'] for c in manquants]}", flush=True)
        restants = manquants
    JOURNAL.append({"etiquette": etiquette, "evenement": "incomplet_apres_relances",
                    "manquants": [c["api_name"] for c in restants]})
    return taches


def assembler(taches_lots, taches_transverses_brutes, inventaire, journal_dep):
    """Numérotation, phases et dépendances par script."""
    rang_cat = {c: i for i, c in enumerate(ORDRE + ["transverse"])}
    taches_lots.sort(key=lambda t: (rang_cat[t["_categorie"]], t["_lot"]))
    for i, t in enumerate(taches_lots, 1):
        t["id"] = f"TASK-{i:03d}"
    porteur = {}  # nom d'API -> id de la tâche qui le construit
    for t in taches_lots:
        for n in t.get("components", []):
            porteur.setdefault(str(n).lower(), t["id"])
    cat_de = {t["id"]: t["_categorie"] for t in taches_lots}
    noms = [c["api_name"] for c in inventaire]
    for t in taches_lots:
        deps = set()
        cites = {str(n).lower() for n in t.get("depends_on_components", [])}
        tx = texte_tache({k: v for k, v in t.items() if k not in ("components", "depends_on_components")})
        cites |= {n.lower() for n in noms if couvert(n, tx)}
        for n in cites:
            u = porteur.get(n)
            if not u or u == t["id"]:
                continue
            if rang_cat[cat_de[u]] > rang_cat[t["_categorie"]]:
                journal_dep.append(f"{t['id']} ({t['_categorie']}) -> {u} ({cat_de[u]}) écartée : catégorie postérieure ({n})")
                continue
            deps.add(u)
        t["dependencies"] = sorted(deps)
    # rompre les cycles intra-catégorie (on garde l'arête vers la tâche de numéro inférieur)
    par_id = {t["id"]: t for t in taches_lots}
    for t in taches_lots:
        for u in list(t["dependencies"]):
            if t["id"] in par_id[u]["dependencies"] and u > t["id"]:
                t["dependencies"].remove(u)
                journal_dep.append(f"cycle {t['id']} <-> {u} : arête {t['id']} -> {u} retirée")
    # cycles plus longs : tri topologique
    restant = {t["id"]: set(t["dependencies"]) for t in taches_lots}
    ordre = []
    while restant:
        libres = sorted(k for k, v in restant.items() if not v & restant.keys())
        if not libres:
            k = min(restant)
            journal_dep.append(f"cycle long : dépendances de {k} vers {sorted(restant[k] & restant.keys())} retirées")
            par_id[k]["dependencies"] = [d for d in par_id[k]["dependencies"] if d not in restant]
            restant[k] = set()
            continue
        for k in libres:
            ordre.append(k)
            del restant[k]
    # transverses
    n0 = len(taches_lots)
    ids_valides = set(par_id)
    for j, t in enumerate(taches_transverses_brutes, 1):
        t["id"] = f"TASK-{n0 + j:03d}"
        t["_categorie"] = "transverse"
    locaux = {t.get("local_id"): t["id"] for t in taches_transverses_brutes}
    for t in taches_transverses_brutes:
        deps = []
        for d in t.get("depends_on_tasks", []):
            d = locaux.get(d, d)
            if d in ids_valides or d in locaux.values():
                deps.append(d)
            else:
                journal_dep.append(f"{t['id']} : dépendance inconnue {d} écartée")
        t["dependencies"] = sorted(set(deps) - {t["id"]})
    phases = []
    for k, cat in enumerate(ORDRE + ["transverse"], 1):
        ts = [t for t in taches_lots + taches_transverses_brutes if t["_categorie"] == cat]
        propres = []
        for t in ts:
            propres.append({k2: v for k2, v in t.items() if not k2.startswith("_")
                            and k2 not in ("local_id", "depends_on_components", "depends_on_tasks")})
        phases.append({"id": f"PHASE-{k:02d}", "name": NOMS_CAT[cat], "tasks": propres})
    return {"artifact_id": "WBS-001", "title": "Work Breakdown Structure (Bolt, découpé par lots)", "phases": phases}


def main():
    (SORTIE / "brut").mkdir(parents=True, exist_ok=True)
    conception = json.load(open(A / "conception_revisee_1222.json"))["content"]
    gaps = json.load(open(ICI / "entrees" / "gap_analysis_1224.json"))["content"]["gaps"]
    inventaire = json.load(open(ICI / "inventaire_196.json"))
    regles = regles_production()
    noms_projet = ", ".join(c["api_name"] for c in inventaire)
    les_lots = lots(inventaire, conception)
    print(f"{len(les_lots)} lots : " + ", ".join(f"{c}:{len(l)}" for c, l in les_lots), flush=True)
    t0 = time.time()
    resultats = {}
    with cf.ThreadPoolExecutor(PARALLELE) as ex:
        futurs = {ex.submit(traiter_lot, i, cat, comps, conception, gaps, noms_projet, regles): i
                  for i, (cat, comps) in enumerate(les_lots, 1)}
        for f in cf.as_completed(futurs):
            resultats[futurs[f]] = f.result()
    taches_lots = [t for i in sorted(resultats) for t in resultats[i]]
    # numérotation provisoire pour le lot transverse
    rang_cat = {c: i for i, c in enumerate(ORDRE)}
    taches_lots.sort(key=lambda t: (rang_cat[t["_categorie"]], t["_lot"]))
    for i, t in enumerate(taches_lots, 1):
        t["id"] = f"TASK-{i:03d}"
    liste = "\n".join(f"- {t['id']} | {t.get('task_type')} | {t.get('assigned_agent')} | "
                      + ", ".join(map(str, t.get("components", []))) for t in taches_lots)
    apex = [c for c in inventaire if c["type"] in ("ApexClass", "ApexTrigger")]
    transverses = []
    restants = apex
    for tentative in range(RELANCES + 1):
        prompt = PROMPT_TRANSVERSE.format(taches=liste, apex="\n".join(f"- {c['api_name']} ({c['type']})" for c in restants),
                                          regles=regles)
        rep = appeler(prompt, f"transverse_t{tentative}", max(4000, min(32000, CONTEXTE - estimer_jetons(prompt) - 1000)))
        if rep["finish_reason"] == "length":
            raise RuntimeError("lot transverse tronqué — arrêt (pas de repli)")
        try:
            nouvelles = extraire_json(rep["texte"]).get("tasks", [])
        except Exception as e:  # noqa: BLE001
            JOURNAL.append({"etiquette": f"transverse_t{tentative}", "evenement": "json_invalide", "erreur": str(e)})
            continue
        # contrôle : chaque classe/déclencheur nommé par une tâche de test (Elena)
        transverses += nouvelles
        transverses = dedoublonner(transverses, "transverse")
        tests = [t for t in transverses if (t.get("assigned_agent") or "").lower() == "elena"]
        manquants = [c for c in apex if not any(couvert(c["api_name"], texte_tache(t)) for t in tests)]
        JOURNAL.append({"etiquette": f"transverse_t{tentative}", "evenement": "controle_tests_apex",
                        "manquants": [c["api_name"] for c in manquants]})
        if not manquants:
            break
        restants = manquants
        liste_plus = "\n".join(f"- (déjà prévu) {t.get('name')}" for t in transverses)
        liste = liste + "\n" + liste_plus
    journal_dep: list[str] = []
    wbs = assembler(taches_lots, transverses, inventaire, journal_dep)
    duree = time.time() - t0
    (SORTIE / "wbs_bolt.json").write_text(json.dumps(wbs, ensure_ascii=False, indent=1))
    (SORTIE / "journal_appels.json").write_text(json.dumps(JOURNAL, ensure_ascii=False, indent=1))
    (SORTIE / "journal_dependances.txt").write_text("\n".join(journal_dep) + "\n")
    appels = [j for j in JOURNAL if "duree_s" in j]
    resume = {"duree_murale_s": round(duree, 1), "appels": len(appels),
              "somme_durees_appels_s": round(sum(j["duree_s"] for j in appels), 1),
              "jetons_entree": sum(j["prompt_tokens"] for j in appels),
              "jetons_sortie": sum(j["completion_tokens"] for j in appels),
              "tronques": sum(1 for j in appels if j["finish_reason"] == "length"),
              "taches": sum(len(p["tasks"]) for p in wbs["phases"]),
              "aretes_ecartees_ou_cycles": len(journal_dep), "cout_api_usd": 0.0}
    (SORTIE / "resume.json").write_text(json.dumps(resume, indent=1))
    print(json.dumps(resume, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
