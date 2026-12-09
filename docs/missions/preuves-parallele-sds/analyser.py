"""Tableau des mesures (mission parallélisme SDS, 09/12/2026) à partir des fichiers mesure_*.json[.gz].

Pour chaque fichier : appels de l'agent de la phase seulement (les rejeux peuvent se chevaucher sur
l'exécution 198 ; on filtre par agent et par modèle), durée murale, jetons, débit agrégé, coût
(Anthropic : tarif de llm_routing.yaml, cache compris), cache de préfixe vLLM, qualité.
Usage : python analyser.py mesure_*.json*
"""
import gzip
import json
import re
import sys

AGENT = {"wbs": "marcus", "sections": "emma", "uc": "olivia"}
PRIX = {"claude-sonnet-5-5": (2.0, 10.0)}  # $/M, llm_routing.yaml (pricing anthropic/claude-sonnet)


def charger(p):
    return json.load(gzip.open(p) if p.endswith(".gz") else open(p))


def qualite(d):
    s = d["sortie"]
    if not s.get("success"):
        return f"ÉCHEC : {str(s.get('error'))[:160]}"
    if d["phase"] == "wbs":
        c, m = s["content"], s["metadata"]
        n = sum(len(p["tasks"]) for p in c["phases"])
        return (f"{len(m.get('lots', []))} lots, {n} tâches, reprises {len(m.get('reprises') or [])}, "
                f"compléments {m.get('complements')}, manquants {m['controle_completude']['manquants']}")
    if d["phase"] == "sections":
        txt = s["content"]
        ids = set(re.findall(r"UC-\d{3}-\d{2}", txt))
        return f"{s['batch_count']} lots, {len(txt)} caractères, {len(ids)} UC distincts cités sur {s['n_ucs']}"
    lots = s["lots"]
    n_uc = sum(len(l["use_cases"] or []) for l in lots)
    ko = [l["brs"] for l in lots if not l["ok"] or l["use_cases"] is None]
    return f"{len(lots)} lots, {n_uc} UC, lots sans UC : {ko or 'aucun'}"


print("| phase | fournisseur | plafond | durée murale (s) | appels | jetons entrée | jetons sortie | débit agrégé (j/s) "
      "| coût ($) | cache lu / écrit | qualité |")
print("|---|---|---|---|---|---|---|---|---|---|---|")
for p in sys.argv[1:]:
    d = charger(p)
    agent = AGENT[d["phase"]]
    li = [x for x in d["llm_interactions"] if x["agent_id"] == agent]
    tin = sum(x["tokens_input"] or 0 for x in li)
    tout = sum(x["tokens_output"] or 0 for x in li)
    cout, cache = "0 (local)", ""
    if d["fournisseur"] == "anthropic":
        ct = [x for x in d["credit_transactions"] if (x["model_used"] or "") in PRIX]
        pin, pout = PRIX["claude-sonnet-5-5"]
        # Même formule que LLMRouterService._calculate_cost (écriture x1,25 à 5 min, lecture x0,10).
        c = sum(((x["tokens_input"] or 0) + 1.25 * (x["cache_creation_tokens"] or 0)
                 + 0.10 * (x["cache_read_tokens"] or 0)) * pin / 1e6 + (x["tokens_output"] or 0) * pout / 1e6 for x in ct)
        # Le coût calculé par le routeur (métadonnées du WBS) fait foi : il distingue l'écriture 1 h
        # (x2, MARQUEUR_CACHE des passes) de l'écriture 5 min ; la formule ci-dessus n'est qu'un contrôle.
        cout = f"{(d['sortie'].get('metadata') or {}).get('cost_usd', c):.2f} (contrôle {c:.2f})"
        cache = f"{sum(x['cache_read_tokens'] or 0 for x in ct)} / {sum(x['cache_creation_tokens'] or 0 for x in ct)}"
    else:
        v = d.get("vllm_delta") or {}
        if v:
            cache = (f"préfixe vLLM : {int(v['vllm:prefix_cache_hits_total'])} jetons trouvés sur "
                     f"{int(v['vllm:prefix_cache_queries_total'])} demandés")
    plafond = f"{d['plafond']}{' sans amorce' if d.get('sans_amorce') else ''}"
    print(f"| {d['phase']} | {d['fournisseur']} | {plafond} | {d['duree_murale_s']} | {len(li)} | {tin} | {tout} "
          f"| {tout / d['duree_murale_s']:.1f} | {cout} | {cache} | {qualite(d)} |")
