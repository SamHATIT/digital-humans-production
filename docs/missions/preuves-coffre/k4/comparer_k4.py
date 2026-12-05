"""K4 — Comparaison RAG / coffre par agent, sans Anthropic (mission coffre, 04/12/2026).

Phases (chacune reprend là où la précédente s'est arrêtée : fichiers *.json à côté) :

1. recuperation  — séquentielle (l'interrupteur est une variable d'environnement
   du processus) :
   - vue « realiste » : le vrai `_get_rag_context` de l'agent, appelé dans les
     modes rag, coffre et mixte, puis tronqué comme l'agent le tronque dans son
     prompt (1 200 à 2 000 caractères ; Marcus : rien) ;
   - vue « potentiel » : protocole du 02/12, requête = la question, 5 extraits
     (query_rag avec reranking pour le RAG, 5 fiches pour le coffre).
   Latence, taille, couverture, sources, erreurs RAG notées.
2. generation    — Bolt (nemotron-bolt) répond avec chaque contexte. Vue realiste :
   consigne « utilise le contexte s'il aide » (comme les agents) ; vue potentiel :
   « uniquement le contexte » (protocole du 02/12).
3. jugement      — Inkling (inkling2-mini) à l'aveugle, ordre A/B tiré au hasard
   (graine fixe), À TITRE INDICATIF. Le même jugement par Sonnet et Opus est
   préparé dans `juger_anthropic.py`, non lancé.
4. rapport       — rapport_k4.md.

Usage : cd backend && DH_CHROMA_PATH=... DH_COFFRE_PATH=... python comparer_k4.py <phase>
"""
import collections
import json
import os
import random
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ICI = Path(__file__).parent
BACKEND = Path("/root/workspace/wt-ui-adaptative/backend")
sys.path.insert(0, str(BACKEND))

BOLT = ("http://127.0.0.1:18084/v1/chat/completions", "nemotron-bolt")
INKLING = ("http://127.0.0.1:18085/v1/chat/completions", "inkling2-mini")

# Agent -> (module, classe, agent_type du registre, troncature dans le prompt, rôle)
AGENTS = {
    "diego": ("salesforce_developer_apex", "ApexDeveloperAgent", "apex_developer", 1500, "Apex developer"),
    "raj": ("salesforce_admin", "AdminAgent", "admin", 1500, "Salesforce administrator"),
    "zara": ("salesforce_developer_lwc", "LWCDeveloperAgent", "lwc_developer", 1500, "Lightning Web Components developer"),
    "elena": ("salesforce_qa_tester", "QATesterAgent", "qa_tester", 2000, "Salesforce QA engineer"),
    "jordan": ("salesforce_devops", "DevOpsAgent", "devops", 2000, "Salesforce DevOps engineer"),
    "aisha": ("salesforce_data_migration", "DataMigrationAgent", "data_migration", 2000, "Salesforce data migration specialist"),
    "lucas": ("salesforce_trainer", "TrainerAgent", "trainer", 1500, "Salesforce trainer"),
    "olivia": ("salesforce_business_analyst", "BusinessAnalystAgent", "business_analyst", 1200, "Salesforce business analyst"),
    "marcus": ("salesforce_solution_architect", "SolutionArchitectAgent", "solution_architect", None, "Salesforce solution architect"),
}
MODES = ("rag", "coffre", "mixte")

REPONSE_REALISTE = """You are a {role} on a Salesforce delivery team. Accomplish the TASK below: give precise,
actionable guidance (exact Salesforce feature, metadata and API names, limits, pitfalls). Use the CONTEXT where it
helps; it may be incomplete or off-topic. At most 300 words.

TASK: {q}

CONTEXT:
{c}
"""
REPONSE_POTENTIEL = """You are a Salesforce Certified Technical Architect. Answer the QUESTION using ONLY the CONTEXT.
Be precise: exact API names, limits and numbers. If the context does not contain the answer, say what is missing.
Answer in at most 300 words.

QUESTION: {q}

CONTEXT:
{c}
"""
JUGE = """You are an expert Salesforce CTA grading two answers to the same question. You do not know how they
were produced. Use your own Salesforce knowledge to check facts.
Grade each answer 0-10 on: correctness (no wrong facts), completeness, precision (exact API names, numbers).
Then state which is better overall.
Answer ONLY with JSON:
{{"A": {{"correctness": n, "completeness": n, "precision": n, "errors": ["..."]}},
  "B": {{"correctness": n, "completeness": n, "precision": n, "errors": ["..."]}},
  "better": "A" | "B" | "tie", "reason": "one sentence"}}

QUESTION: {q}

ANSWER A:
{a}

ANSWER B:
{b}
"""


def charger(nom, defaut):
    p = ICI / nom
    return json.loads(p.read_text()) if p.exists() else defaut


def ecrire(nom, obj):
    (ICI / nom).write_text(json.dumps(obj, ensure_ascii=False, indent=1))


# ─────────────────────────── 1. récupération ───────────────────────────

def recuperation():
    assert os.environ.get("DH_COFFRE_PATH"), "DH_COFFRE_PATH requis"
    os.environ.pop("DH_SOURCE_CONNAISSANCE", None)
    import importlib

    from app.services import coffre_service, rag_service

    erreurs_rag = []
    # Aucun effet de bord pendant la mesure : pas d'alerte admin, pas d'écriture en base.
    rag_service.signaler_rag_indisponible = lambda cle, err: erreurs_rag.append(f"{cle}: {type(err).__name__}: {err}")

    t = time.perf_counter()
    idx = coffre_service.IndexCoffre.construire(Path(os.environ["DH_COFFRE_PATH"]))
    coffre_service._index = idx
    stats_index = idx.stats()
    stats_index["construction_mesuree_s"] = round(time.perf_counter() - t, 2)

    questions = json.load(open(ICI / "questions_k4.json"))["questions"]
    res = charger("recuperation_k4.json", {"index": stats_index, "questions": {}})
    res["index"] = stats_index
    cache_realiste = {}
    t0 = time.perf_counter()
    rag_service.query_rag("warm up", n_results=3, agent_type="default")  # charge nomic + reranker une fois
    res["chauffe_rag_s"] = round(time.perf_counter() - t0, 1)

    for q in questions:
        if q["id"] in res["questions"]:
            continue
        mod, cls, agent_type, tronc, _ = AGENTS[q["agent"]]
        classe = getattr(importlib.import_module(f"agents.roles.{mod}"), cls)
        agent = classe.__new__(classe)
        if q["agent"] == "olivia":
            args = (q["situation"]["br"],)
        elif q["agent"] == "marcus":
            args = (q["situation"]["input_data"],)
        else:
            args = ()
        ligne = {"realiste": {}, "potentiel": {}}
        if "realiste" in q["vues"]:
            for mode in MODES:
                cle = (q["agent"], mode, json.dumps(args, sort_keys=True, ensure_ascii=False))
                if cle not in cache_realiste:
                    if mode == "rag":
                        os.environ.pop("DH_SOURCE_CONNAISSANCE", None)
                    else:
                        os.environ["DH_SOURCE_CONNAISSANCE"] = mode
                    n_err = len(erreurs_rag)
                    debut = time.perf_counter()
                    ctx = agent._get_rag_context(*args, project_id=0)
                    cache_realiste[cle] = {"latence_ms": round((time.perf_counter() - debut) * 1000, 1),
                                           "contexte": ctx, "erreurs_rag": erreurs_rag[n_err:]}
                    os.environ.pop("DH_SOURCE_CONNAISSANCE", None)
                r = dict(cache_realiste[cle])
                r["vu_par_agent"] = r["contexte"][:tronc] if tronc else r["contexte"]
                r["taille"] = len(r["contexte"])
                r["taille_vue"] = len(r["vu_par_agent"])
                r["sources"] = re.findall(r"--- Source: (\S+)", r["contexte"])
                r["sources_vues"] = re.findall(r"--- Source: (\S+)", r["vu_par_agent"])
                r["non_couvert"] = "ne couvre pas" in r["contexte"]
                ligne["realiste"][mode] = r
        requete = q.get("requete_potentiel", q["question"])
        for mode in MODES:
            if mode == "rag":
                os.environ.pop("DH_SOURCE_CONNAISSANCE", None)
            else:
                os.environ["DH_SOURCE_CONNAISSANCE"] = mode
            n_err = len(erreurs_rag)
            debut = time.perf_counter()
            r = rag_service.query_rag(requete, n_results=5, agent_type=agent_type, use_reranking=True, n_candidates=30)
            lat = round((time.perf_counter() - debut) * 1000, 1)
            os.environ.pop("DH_SOURCE_CONNAISSANCE", None)
            if mode == "rag":
                sources = [f"rag:{s}" for s in r["sources"]]
            else:
                sources = [e["source"] for e in r["extraits"]]
            ctx = "\n\n---\n\n".join(r["documents"])[:40000]
            ligne["potentiel"][mode] = {"latence_ms": lat, "contexte": ctx, "taille": len(ctx), "n": r["count"],
                                        "sources": sources, "couverture": r.get("couverture"),
                                        "erreurs_rag": erreurs_rag[n_err:]}
        res["questions"][q["id"]] = ligne
        ecrire("recuperation_k4.json", res)
        p = ligne["potentiel"]
        print(q["id"], {m: (p[m]["n"], p[m]["latence_ms"]) for m in MODES},
              (p["coffre"]["couverture"] or {}).get("meilleure"), flush=True)


# ─────────────────────────── 2. génération ───────────────────────────

def appeler(url_modele, prompt, max_tokens, raisonner=False, temperature=0.2):
    url, modele = url_modele
    corps = {"model": modele, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
             "temperature": temperature}
    if not raisonner:
        corps["chat_template_kwargs"] = {"enable_thinking": False}
    for essai in range(3):
        try:
            debut = time.perf_counter()
            r = httpx.post(url, json=corps, timeout=900)
            r.raise_for_status()
            d = r.json()
            m = d["choices"][0]["message"]
            return {"texte": (m.get("content") or "").strip(), "raisonnement": len(m.get("reasoning_content") or m.get("reasoning") or ""),
                    "usage": d.get("usage", {}), "secondes": round(time.perf_counter() - debut, 1),
                    "fin": d["choices"][0].get("finish_reason")}
        except Exception as e:  # noqa: BLE001
            derniere = f"{type(e).__name__}: {e}"
            time.sleep(5)
    return {"erreur": derniere}


def generation():
    questions = {q["id"]: q for q in json.load(open(ICI / "questions_k4.json"))["questions"]}
    rec = json.load(open(ICI / "recuperation_k4.json"))["questions"]
    gen = charger("generation_k4.json", {})
    taches = []
    for qid, ligne in rec.items():
        q = questions[qid]
        role = AGENTS[q["agent"]][4]
        for vue in ("realiste", "potentiel"):
            for src in ("rag", "coffre"):
                if src not in ligne[vue]:
                    continue
                cle = f"{qid}|{vue}|{src}"
                if cle in gen and "texte" in gen[cle]:
                    continue
                if vue == "realiste":
                    ctx = ligne[vue][src]["vu_par_agent"] or "(none)"
                    prompt = REPONSE_REALISTE.format(role=role, q=q["question"], c=ctx)
                else:
                    ctx = ligne[vue][src]["contexte"] or "(none)"
                    prompt = REPONSE_POTENTIEL.format(q=q["question"], c=ctx)
                taches.append((cle, prompt))
    print(len(taches), "générations à faire", flush=True)

    def faire(t):
        cle, prompt = t
        r = appeler(BOLT, prompt, 1200)
        r["jetons_prompt"] = r.get("usage", {}).get("prompt_tokens")
        return cle, r

    with ThreadPoolExecutor(4) as ex:
        for i, (cle, r) in enumerate(ex.map(faire, taches), 1):
            gen[cle] = r
            if i % 10 == 0 or i == len(taches):
                ecrire("generation_k4.json", gen)
                print(i, cle, r.get("secondes"), r.get("erreur", ""), flush=True)
    ecrire("generation_k4.json", gen)


# ─────────────────────────── 3. jugement (Inkling, indicatif) ───────────────────────────

def paires():
    """Les paires à juger, avec l'ordre A/B tiré au hasard (graine fixe, partagé avec juger_anthropic.py)."""
    questions = {q["id"]: q for q in json.load(open(ICI / "questions_k4.json"))["questions"]}
    gen = json.load(open(ICI / "generation_k4.json"))
    rnd = random.Random(20261204)
    sortie = []
    for qid in questions:
        for vue in ("realiste", "potentiel"):
            a_rag, a_cof = gen.get(f"{qid}|{vue}|rag"), gen.get(f"{qid}|{vue}|coffre")
            if not a_rag or not a_cof:
                continue
            a_est_coffre = rnd.random() < 0.5
            if "texte" not in a_rag or "texte" not in a_cof:
                continue
            a, b = (a_cof["texte"], a_rag["texte"]) if a_est_coffre else (a_rag["texte"], a_cof["texte"])
            sortie.append({"cle": f"{qid}|{vue}", "A": "coffre" if a_est_coffre else "rag",
                           "prompt": JUGE.format(q=questions[qid]["question"], a=a, b=b)})
    return sortie


def lire_verdict(texte):
    m = re.search(r"\{.*\}", texte or "", re.S)
    if not m:
        raise ValueError("pas de JSON")
    return json.loads(m.group(0))


def traduire(verdict, a_source):
    src = {"A": a_source, "B": "rag" if a_source == "coffre" else "coffre"}

    def note(x):
        return round((x["correctness"] + x["completeness"] + x["precision"]) / 3, 2)
    par_src = {src["A"]: verdict["A"], src["B"]: verdict["B"]}
    return {"coffre": note(par_src["coffre"]), "rag": note(par_src["rag"]),
            "prefere": src.get(verdict.get("better"), "egalite"), "raison": verdict.get("reason"),
            "erreurs_coffre": par_src["coffre"].get("errors", []), "erreurs_rag": par_src["rag"].get("errors", [])}


def jugement():
    jug = charger("jugement_inkling_k4.json", {})
    a_faire = [p for p in paires() if p["cle"] not in jug or "prefere" not in jug[p["cle"]]]
    print(len(a_faire), "jugements à faire", flush=True)

    def faire(p):
        # Inkling rend parfois un contenu vide (raisonnement seul) : constaté sur 9 paires sur 32 au premier
        # passage, la même paire relancée seule aboutit. Jusqu'à 3 essais, chacun noté.
        essais = []
        # 2e passage : 4 paires sur 70 restaient « length » à 12 000 jetons après 3 essais. 3e passage à 24 000 :
        # rien de réglé (Inkling boucle dans son raisonnement : 24 fins « length » pour 30 verdicts en 45 min,
        # ~10 min par boucle). 4e passage : retour à 12 000, dernier essai à température 0,6 pour casser la
        # boucle. Chaque verdict garde ses essais ratés et la température qui a abouti.
        for temperature in (0.2, 0.2, 0.6):
            r = appeler(INKLING, p["prompt"], 12000, raisonner=True, temperature=temperature)
            if "erreur" in r:
                essais.append(r["erreur"])
                continue
            try:
                v = traduire(lire_verdict(r["texte"]), p["A"])
            except Exception as e:  # noqa: BLE001
                essais.append(f"verdict illisible ({e}), fin={r.get('fin')}, jetons={r.get('usage', {}).get('completion_tokens')}")
                continue
            v.update({"A": p["A"], "secondes": r["secondes"], "usage": r["usage"], "raisonnement_car": r["raisonnement"],
                      "essais_rates": essais, "temperature": temperature})
            return p["cle"], v
        return p["cle"], {"erreur": " | ".join(essais)}

    with ThreadPoolExecutor(4) as ex:
        for i, (cle, v) in enumerate(ex.map(faire, a_faire), 1):
            jug[cle] = v
            if i % 5 == 0 or i == len(a_faire):
                ecrire("jugement_inkling_k4.json", jug)
            print(i, cle, v.get("prefere"), v.get("erreur", ""), flush=True)
    ecrire("jugement_inkling_k4.json", jug)


# ─────────────────────────── 4. rapport ───────────────────────────

def med(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 1) if xs else None


def rapport():
    questions = json.load(open(ICI / "questions_k4.json"))["questions"]
    rec = json.load(open(ICI / "recuperation_k4.json"))
    jug = charger("jugement_inkling_k4.json", {})
    L = ["# K4 — Comparaison RAG / coffre par agent (sans Anthropic)", "",
         "Générateur Bolt (`nemotron-bolt`), juge **Inkling (`inkling2-mini`) à l'aveugle, à titre indicatif** "
         "(un petit modèle local juge un domaine expert ; Sonnet et Opus : `juger_anthropic.py`, prêt, non lancé).", "",
         f"Index du coffre : `{json.dumps(rec['index'], ensure_ascii=False)}` ; chauffe du RAG (nomic + reranker) : "
         f"{rec.get('chauffe_rag_s')} s.", ""]
    par_agent = collections.defaultdict(list)
    for q in questions:
        par_agent[q["agent"]].append(q)
    for vue in ("realiste", "potentiel"):
        L += [f"## Vue « {vue} »", "",
              "| Agent | Questions | Coffre préféré | RAG préféré | Égalité | Erreurs juge | Note moy. coffre / RAG | "
              "Couverture coffre (couvertes / total) | Taille médiane coffre / RAG (car.) | Latence médiane coffre / mixte / RAG (ms) |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for agent, qs in par_agent.items():
            js = [jug.get(f"{q['id']}|{vue}") for q in qs if vue in q["vues"]]
            js = [j for j in js if j]
            ok = [j for j in js if "prefere" in j]
            c = collections.Counter(j["prefere"] for j in ok)
            lignes = [rec["questions"][q["id"]][vue] for q in qs if vue in q["vues"] and q["id"] in rec["questions"]]
            if not lignes:
                continue
            if vue == "realiste":
                couv = sum(1 for x in lignes if not x["coffre"]["non_couvert"] and x["coffre"]["sources_vues"])
                t_c = med([x["coffre"]["taille_vue"] for x in lignes]); t_r = med([x["rag"]["taille_vue"] for x in lignes])
            else:
                couv = sum(1 for x in lignes if (x["coffre"]["couverture"] or {}).get("couvert"))
                t_c = med([x["coffre"]["taille"] for x in lignes]); t_r = med([x["rag"]["taille"] for x in lignes])
            lat = [med([x[m]["latence_ms"] for x in lignes]) for m in ("coffre", "mixte", "rag")]
            moy_c = round(sum(j["coffre"] for j in ok) / len(ok), 2) if ok else "—"
            moy_r = round(sum(j["rag"] for j in ok) / len(ok), 2) if ok else "—"
            L.append(f"| {agent} | {len(lignes)} | {c['coffre']} | {c['rag']} | {c['egalite']} | {len(js) - len(ok)} | "
                     f"{moy_c} / {moy_r} | {couv} / {len(lignes)} | {t_c} / {t_r} | {lat[0]} / {lat[1]} / {lat[2]} |")
        L.append("")
    L += ["## Détail par question", "", "| Question | Vue | Préféré (Inkling) | Note coffre / RAG | Couverture coffre | Sources coffre vues | Sources RAG vues |",
          "|---|---|---|---|---|---|---|"]
    for q in questions:
        for vue in q["vues"]:
            x = rec["questions"].get(q["id"], {}).get(vue)
            if not x:
                continue
            j = jug.get(f"{q['id']}|{vue}", {})
            if vue == "realiste":
                sc, sr = x["coffre"]["sources_vues"], x["rag"]["sources_vues"]
                cv = "non couvert" if x["coffre"]["non_couvert"] else "couvert"
            else:
                sc, sr = x["coffre"]["sources"], x["rag"]["sources"]
                cv = (x["coffre"]["couverture"] or {}).get("meilleure")
            L.append(f"| {q['id']} | {vue} | {j.get('prefere', 'erreur du juge' if 'erreur' in j else '—')} | {j.get('coffre', '—')} / {j.get('rag', '—')} | "
                     f"{cv} | {', '.join(s.replace('coffre:', '') for s in sc[:3])} | {', '.join(sr[:3])} |")
    (ICI / "rapport_k4.md").write_text("\n".join(L) + "\n")
    print("\n".join(L[:40]))


if __name__ == "__main__":
    {"recuperation": recuperation, "generation": generation, "jugement": jugement, "rapport": rapport}[sys.argv[1]]()
