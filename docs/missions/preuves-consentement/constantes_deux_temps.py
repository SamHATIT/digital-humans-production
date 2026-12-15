"""Constantes du consentement Opus en deux temps, et erreur sur les exécutions mesurées.
Calcul pur sur mesure_opus_20261215.json (sortie de preuves-packs/mesure_opus.py, lecture seule
de dh_ui_correctifs, 15/12/2026). Barème 032 (Opus 2 / 10 / 0,1 / 2,5 crédits pour 1 000 jetons).

Premier temps (Sophie, Olivia) : part fixe = la plus forte demande mesurée de l'agent (jetons de
l'exécution qui la porte). Second temps (Emma, Marcus) : jetons par UC = ceux de l'exécution au
plus fort ratio crédits/UC de l'agent, rapportés au nombre d'UC (``⌈jetons × UC / UC de référence⌉``).
Par agent, pour que chaque routage (Pro : Marcus seul) reste au-dessus de la demande mesurée.
Arrondi : chaque appel est arrondi au crédit supérieur (``_credits_for_tokens``) ; la demande mesurée est
la somme de ces arrondis. La part compte donc un crédit par appel mesuré (au prorata des UC au second
temps) : sans lui, la part sur les jetons cumulés passe de 2 à 9 crédits sous la demande (196, 198)."""
import json, math, sys
from decimal import Decimal as D, ROUND_CEILING

def cr(i, o, l, e):
    x = (D(i) * 2 + D(o) * 10 + D(l) * D("0.1") + D(e) * D("2.5")) / 1000
    return 0 if x <= 0 else max(1, int(x.to_integral_value(rounding=ROUND_CEILING)))

m = json.load(open(sys.argv[1]))
uc = {ex: v["contexte"]["uc"] for ex, v in m.items()}
dem = {ex: {a: x for a, x in v["demande_par_agent"].items()} for ex, v in m.items()}
J = lambda x: (x["entree"], x["sortie"], x["lus"], x["ecrits"], x["appels"])
def crj(i, o, l, e, appels):
    return cr(i, o, l, e) + appels

print("Demande par agent (crédits Opus) et par UC :")
for ex in m:
    print(f"  {ex} UC={uc[ex]:3d} " + "  ".join(
        f"{a}={dem[ex][a]['credits']:5d} ({dem[ex][a]['credits'] / uc[ex]:.1f}/UC)" for a in ("sophie", "olivia", "emma", "marcus")))

fixe = {}
for a in ("sophie", "olivia"):
    ex = max(m, key=lambda e: dem[e][a]["credits"])
    fixe[a] = (ex, J(dem[ex][a]))
par_uc = {}
for a in ("emma", "marcus"):
    ex = max(m, key=lambda e: dem[e][a]["credits"] / uc[e])
    par_uc[a] = (ex, uc[ex], J(dem[ex][a]))
print("\nPremier temps, jetons retenus :", {a: v for a, v in fixe.items()})
print("Second temps, jetons de référence (exécution, UC, (entrée, sortie, lus, écrits, appels)) :", par_uc)
P1 = {a: crj(*t) for a, (_e, t) in fixe.items()}
print("Parts fixes (crédits) :", P1)

def second(agents, n):
    return {a: crj(*(-(-t * n // par_uc[a][1]) for t in par_uc[a][2])) for a in agents}

print("Crédits par UC (Team, Emma + Marcus) ≈", round(sum(second(["emma", "marcus"], 1000).values()) / 1000, 1),
      "; Emma ≈", round(second(["emma"], 1000)["emma"] / 1000, 1), "; Marcus ≈", round(second(["marcus"], 1000)["marcus"] / 1000, 1))
print("\n| Exé. | UC | Routage | 1er temps | 2nd temps (hors juge) | Total | Demande | Écart | Ancienne formule (v3) | Écart v3 |")
V3 = {"team": 7062, "pro": 3521}
for ex in m:
    for nom, a1, a2 in (("team", ["sophie", "olivia"], ["emma", "marcus"]), ("pro", [], ["marcus"])):
        t1 = sum(P1[a] for a in a1); s2 = second(a2, uc[ex]); t2 = sum(s2.values())
        d = sum(dem[ex][a]["credits"] for a in a1 + a2)
        sous = {a: (P1.get(a) or s2.get(a)) - dem[ex][a]["credits"] for a in a1 + a2}
        print(f"| {ex} | {uc[ex]} | {nom} | {t1} | {t2} | {t1 + t2} | {d} | {t1 + t2 - d:+d} ({(t1 + t2 - d) / d:+.0%}) "
              f"| {V3[nom]} | {V3[nom] - d:+d} ({(V3[nom] - d) / d:+.0%}) |  écart par agent {sous}")
