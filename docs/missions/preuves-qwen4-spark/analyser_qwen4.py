"""Tableau comparatif Qwen4 / Inkling (mission Qwen4, 12/12/2026), à partir des fichiers mesure_*.json[.gz].

Reprend les colonnes de preuves-parallele-sds/analyser.py (durée, appels, jetons, débit, cache de préfixe, qualité)
et ajoute :
  - jetons de réflexion (Qwen4 seulement : usage.completion_tokens_details.reasoning_tokens capturé par
    rejeu_198_qwen4.py ; Inkling : non mesuré, le script du 09/12 ne gardait pas la réponse brute) ;
  - réponses coupées par la longueur (finish_reason == "length" ; Qwen4 : réponse brute ; Inkling : non mesuré
    directement — la section 3 et le WBS s'arrêtent sur troncature, ce qui se voit dans « succès ») ;
  - JSON valide du premier coup (UC et WBS) : réponse stockée dans llm_interactions (copie dh_ui_parallele, LECTURE
    SEULE), par agent, modèle et fenêtre [début, début + durée + 5 s] du rejeu. « strict » = json.loads de la réponse
    telle quelle ; « clôture » = après retrait d'une clôture ```json ... ``` seule ; « nettoyeur » = accepté par
    app.utils.json_cleaner.clean_llm_json_response (ce qu'utilisent les agents) ; « illisible » = rien de tout ça ;
  - section 3 : UC ayant leur propre titre sous leur identifiant (définition dans qualite()), et titres sous un
    identifiant inventé (« UC-041 »), en plus des UC cités.
Usage (depuis backend/ du worktree détaché, pour le nettoyeur et .env) :
  python analyser_qwen4.py mesure_*.json*
"""
import gzip
import json
import os
import re
import sys
from datetime import datetime, timedelta

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

sys.path.insert(0, os.getcwd())
from app.utils.json_cleaner import clean_llm_json_response  # noqa: E402

load_dotenv(".env")
URL = os.environ["DATABASE_URL"]
assert URL.rsplit("/", 1)[1] == "dh_ui_parallele", URL
moteur = create_engine(URL, connect_args={"options": "-c default_transaction_read_only=on"})

AGENT = {"wbs": "marcus", "sections": "emma", "uc": "olivia"}


def charger(p):
    return json.load(gzip.open(p) if p.endswith(".gz") else open(p))


def modele(d):
    return d.get("modele") or "inkling2-mini"


def reponses(d):
    debut = datetime.fromisoformat(str(d["debut_utc"]))
    fin = debut + timedelta(seconds=d["duree_murale_s"] + 5)
    with moteur.connect() as c:
        return [r[0] or "" for r in c.execute(text(
            "select response from llm_interactions where execution_id=198 and agent_id=:a and model=:m "
            "and created_at >= :d and created_at <= :f order by id"),
            {"a": AGENT[d["phase"]], "m": modele(d), "d": debut, "f": fin})]


def lisibilite(rep):
    n = {"strict": 0, "clôture": 0, "nettoyeur": 0, "illisible": 0}
    for r in rep:
        s = r.strip()
        try:
            json.loads(s)
            n["strict"] += 1
            continue
        except ValueError:
            pass
        m = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", s, re.S)
        if m:
            try:
                json.loads(m.group(1))
                n["clôture"] += 1
                continue
            except ValueError:
                pass
        obj, _ = clean_llm_json_response(r)
        n["nettoyeur" if obj is not None else "illisible"] += 1
    return n


def qualite(d):
    s = d["sortie"]
    if not s.get("success") and d["phase"] != "uc":
        return f"ÉCHEC : {str(s.get('error'))[:160]}"
    if d["phase"] == "wbs":
        c, m = s["content"], s["metadata"]
        n = sum(len(p["tasks"]) for p in c["phases"])
        return (f"{len(m.get('lots', []))} lots, {n} tâches, {len(c['phases'])} phases, reprises "
                f"{len(m.get('reprises') or [])}, compléments {m.get('complements')}, "
                f"manquants {m['controle_completude']['manquants']}")
    if d["phase"] == "sections":
        txt = s["content"]
        ids = set(re.findall(r"UC-\d{3}-\d{2}", txt))
        # Ligne de titre = commence par « # », « ** » ou un nombre, et porte « UC-<chiffre> » dans ses 25 premiers
        # caractères. Formes constatées : « ## UC-001-01 — », « **UC-001-01 — » (Inkling) ; « ### 71. UC-024-02 — »,
        # « 21. UC-008-01 — », « 81 — UC-027-01 : », « ### UC-041 — », « #### UC-41 — », « ## UC-061 (UC-021-03) — »,
        # « ## UC-21 · UC-008-01 — » (Qwen4).
        # UC titré = son identifiant d'origine figure sur une ligne de titre ; titre inventé = ligne de titre dont
        # le seul identifiant est d'une autre forme (« UC-041 », « UC-41 »). Un renvoi en cours de phrase ne compte pas.
        lignes_titre = [lg for lg in txt.splitlines()
                        if re.match(r"(?:#|\*\*|\d)", lg) and re.search(r"UC-\d", lg[:25])]
        titres = {u for lg in lignes_titre for u in re.findall(r"UC-\d{3}-\d{2}", lg[:60])}
        inventes = [lg for lg in lignes_titre if not re.search(r"UC-\d{3}-\d{2}", lg[:60])
                    and re.search(r"UC-\d+(?!-\d)", lg[:25])]
        return (f"{s['batch_count']} lots, {len(txt)} caractères, {len(ids)} UC cités / {len(titres)} UC titrés sous "
                f"leur identifiant sur {s['n_ucs']} / {len(inventes)} titres sous un identifiant inventé seul")
    lots = s["lots"]
    n_uc = sum(len(lot["use_cases"] or []) for lot in lots)
    ko = [lot["brs"] for lot in lots if not lot["ok"] or lot["use_cases"] is None]
    vides = [lot["brs"] for lot in lots if lot["ok"] and lot["use_cases"] == []]
    nature = sorted({(lot["erreur"] or "").split("(")[0] for lot in lots if not lot["ok"]})
    return (f"{'ÉCHEC ' + str(nature) + ' — ' if not s.get('success') else ''}{len(lots)} lots, "
            f"{sum(1 for lot in lots if lot['ok'])} complets, {n_uc} UC, lots en échec : {ko or 'aucun'}, "
            f"lots à 0 UC : {vides or 'aucun'}")


print("| phase | modèle | réflexion | plafond | durée murale (s) | appels | jetons entrée | jetons sortie | dont réflexion "
      "| débit agrégé (j/s) | coupées (length) | JSON strict / clôture / nettoyeur / illisible | préfixe vLLM | qualité |")
print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
for p in sys.argv[1:]:
    d = charger(p)
    agent = AGENT[d["phase"]]
    li = [x for x in d["llm_interactions"] if x["agent_id"] == agent]
    tin = sum(x["tokens_input"] or 0 for x in li)
    tout = sum(x["tokens_output"] or 0 for x in li)
    bruts = d.get("appels_bruts")
    if bruts is not None:
        refl = sum(((b.get("usage") or {}).get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
                   for b in bruts)
        refl = f"{refl} ({100 * refl / tout:.0f} %)" if tout else "0"
        coupees = f"{sum(1 for b in bruts if b.get('finish_reason') == 'length')} / {len(bruts)}"
        niveau = d.get("niveau_reflexion")
    else:
        refl, coupees, niveau = "non mesuré", "non mesuré", "medium"
    js = "sans objet (markdown)"
    if d["phase"] in ("uc", "wbs"):
        n = lisibilite(reponses(d))
        js = f"{n['strict']} / {n['clôture']} / {n['nettoyeur']} / {n['illisible']}"
    v = d.get("vllm_delta") or {}
    cache = (f"{int(v['vllm:prefix_cache_hits_total'])} / {int(v['vllm:prefix_cache_queries_total'])}" if v else "")
    plafond = f"{d['plafond']}{' sans amorce' if d.get('sans_amorce') else ''}"
    print(f"| {d['phase']} | {modele(d)} | {niveau} | {plafond} | {d['duree_murale_s']} | {len(li)} | {tin} | {tout} "
          f"| {refl} | {tout / d['duree_murale_s']:.1f} | {coupees} | {js} | {cache} | {qualite(d)} |")
