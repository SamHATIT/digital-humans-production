#!/usr/bin/env python3
"""F3.2 — Coût d'un SDS selon une table de routage par tâche, sur les jetons réels de l'exécution 196.

Les jetons d'entrée et de sortie de chaque appel de l'exécution 196 (sortie réelle facturée,
credit_transactions) sont repris tels quels ; seul le prix change selon le modèle proposé.
Hypothèse explicite : un autre modèle produirait le même nombre de jetons (fausse en détail :
Bolt et Sonnet ne sortent pas les mêmes longueurs ; c'est un ordre de grandeur, pas une mesure).
Bolt (Spark) : coût API nul ; le coût d'exploitation du Spark n'est pas compté.

Usage : DATABASE_URL=... python cout_par_sds.py
"""
import os
import re
from collections import defaultdict

import psycopg2

PRIX = {"opus": (4.0, 20.0), "sonnet": (2.0, 10.0), "bolt": (0.0, 0.0), "script": (0.0, 0.0)}

AUJOURDHUI = None  # = modèle réellement utilisé le 05/12

# Proposition (rapport §2). Clé (agent, mode) -> modèle.
PROPOSITION = {
    ("sophie", "extract_br"): "opus",
    ("olivia", "generate_uc"): "bolt",
    ("emma", "analyze"): "sonnet",
    ("marcus", "design"): "opus",
    ("marcus", "patch"): "sonnet",
    ("marcus", "gap"): "sonnet",
    ("marcus", "wbs"): "bolt",
    ("emma", "fix_instructions"): "bolt",
    ("aisha", "spec"): "sonnet",
    ("elena", "spec"): "sonnet",
    ("jordan", "spec"): "sonnet",
    ("lucas", "sds_strategy"): "sonnet",
    ("sophie", "chat_openui"): "sonnet",
    ("emma", "write_sds"): "script",
}
# Variante prudente : Bolt seulement là où un essai l'a validé.
PRUDENTE = dict(PROPOSITION)
PRUDENTE.update({("olivia", "generate_uc"): "sonnet", ("marcus", "wbs"): "opus",
                 ("emma", "fix_instructions"): "sonnet"})


def famille(model):
    if "opus" in model:
        return "opus"
    if "sonnet" in model:
        return "sonnet"
    return "script"


def main():
    c = psycopg2.connect(os.environ["DATABASE_URL"], options="-c default_transaction_read_only=on")
    cur = c.cursor()
    cur.execute("""select agent_id, agent_mode, model, coalesce(tokens_input,0), coalesce(tokens_output,0)
                   from llm_interactions where execution_id=196 order by id""")
    rows = cur.fetchall()
    cur.execute("""select tokens_input, tokens_output from credit_transactions
                   where execution_id=196 and transaction_type='charge'""")
    factures = cur.fetchall()
    lignes = []
    for ag, mode, model, tin, tout in rows:
        out = tout if mode.startswith("chat_openui") else tout - tin
        f = [x for x in factures if x[0] == tin and x[1] == out]
        lignes.append((ag, mode, famille(model), tin, out, bool(f)))
    tables = {"aujourd'hui (05/12)": None, "proposition": PROPOSITION, "variante prudente": PRUDENTE}
    tot = {}
    par = defaultdict(dict)
    for nom, table in tables.items():
        s = 0.0
        for ag, mode, fam, tin, out, _ in lignes:
            m = fam if table is None else table.get((ag, mode), fam)
            pi, po = PRIX[m]
            cst = (tin * pi + out * po) / 1e6
            s += cst
            par[(ag, mode)][nom] = par[(ag, mode)].get(nom, 0.0) + cst
            par[(ag, mode)][nom + "_m"] = m
        tot[nom] = s
    print("# Coût d'un SDS (jetons réels de l'exécution 196, prix publics, sans cache)\n")
    print(f"Appels : {len(lignes)} ; sorties confirmées par la facture : {sum(1 for l in lignes if l[5])}\n")
    print("| tâche | " + " | ".join(tables) + " |")
    print("|---|" + "---|" * len(tables))
    for k in sorted(par, key=lambda k: -par[k]["aujourd'hui (05/12)"]):
        print(f"| {k[0]}/{k[1]} | " + " | ".join(f"{par[k][n]:.2f} $ ({par[k][n + '_m']})" for n in tables) + " |")
    print("| **total** | " + " | ".join(f"**{tot[n]:.2f} $**" for n in tables) + " |")


if __name__ == "__main__":
    main()
