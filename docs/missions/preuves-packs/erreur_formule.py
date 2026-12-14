"""Erreur de la formule mesurée (consentement_opus_service.JETONS_MESURES, barème 032) sur chaque
exécution mesurée (mesure_opus.json). Calcul pur, aucune base. Réserve du juge à part (inchangée)."""
import json, math, sys
from decimal import Decimal as D, ROUND_CEILING
J = {"sophie": (2134, 10552, 0, 0), "olivia": (32704, 100988, 0, 0),
     "emma": (291561, 176542, 833, 2499), "marcus": (469397, 258129, 0, 0)}
def cr(i, o, l, e):
    x = (D(i) * 2 + D(o) * 10 + D(l) * D("0.1") + D(e) * D("2.5")) / 1000
    return int(x.to_integral_value(rounding=ROUND_CEILING))
P = {a: cr(*t) for a, t in J.items()}
m = json.load(open(sys.argv[1]))
print("parts (crédits Opus, barème 032) :", P, "total", sum(P.values()))
print("| Exé. | UC | Routage | Formule | Opus servi | Demande (servi + replié) | Écart formule − demande |")
for ex, v in m.items():
    d = {a: x["credits"] for a, x in v["demande_par_agent"].items()}
    for nom, agents in (("Team (4 agents)", ["sophie", "olivia", "emma", "marcus"]), ("Pro (Marcus)", ["marcus"])):
        f = sum(P[a] for a in agents); dem = sum(d.get(a, 0) for a in agents)
        servi = sum(x["credits"] for a, x in v["par_agent"].items() if a in agents)
        print(f"| {ex} | {v['contexte']['uc']} | {nom} | {f} | {servi} | {dem} | {f - dem:+d} ({(f - dem) / dem:+.0%}) |")
