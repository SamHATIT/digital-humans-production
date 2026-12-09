import gzip, json, sys, collections
def charger(p):
    d = json.load(gzip.open(p) if p.endswith('.gz') else open(p))
    if "sortie" in d: return d["sortie"]["content"], d["sortie"]["metadata"]
    d = json.loads(d) if isinstance(d, str) else d
    return d.get("content", d), d.get("metadata", {})
for p in sys.argv[1:]:
    c, m = charger(p)
    taches = [t for ph in c["phases"] for t in ph["tasks"]]
    agents = collections.Counter(t.get("assigned_agent") for t in taches)
    types = collections.Counter(t.get("task_type") for t in taches)
    print(p.split("/")[-1], "| phases", len(c["phases"]), "| tâches", len(taches),
          "| appels", m.get("appels"), "| reprises", len(m.get("reprises") or []), "| compléments", m.get("complements"),
          "| manquants", (m.get("controle_completude") or {}).get("manquants"), (m.get("controle_transverse") or {}).get("manquants"),
          "| coût", round(m.get("cost_usd") or 0, 2), "| durée", m.get("execution_time_seconds"))
    print("   agents", dict(sorted(agents.items(), key=lambda x: -x[1])))
    print("   lots", [(l["lot"], l["elements"]) for l in m.get("lots", [])], "passes", [(p_["destinataire"], p_["taches"]) for p_ in m.get("passes", [])])
