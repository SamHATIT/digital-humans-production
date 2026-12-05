#!/usr/bin/env python3
"""F3.2 — Coût d'un SDS selon une table de routage par tâche, sur les jetons réels de l'exécution 196.

Les jetons d'entrée et de sortie de chaque appel de l'exécution 196 (sortie réelle facturée,
credit_transactions) sont repris tels quels ; seul le prix change selon le modèle proposé.
Hypothèse explicite : un autre modèle produirait le même nombre de jetons (fausse en détail :
Bolt et Sonnet ne sortent pas les mêmes longueurs ; c'est un ordre de grandeur, pas une mesure).
Bolt (Spark) : coût API nul ; le coût d'exploitation du Spark n'est pas compté.

Usage : DATABASE_URL=... python cout_par_sds.py
"""
import json
import os
import re
from pathlib import Path
from collections import defaultdict

import psycopg2

PRIX = {"opus": (4.0, 20.0), "sonnet": (2.0, 10.0), "bolt": (0.0, 0.0), "script": (0.0, 0.0)}

AUJOURDHUI = None  # = modèle réellement utilisé le 05/12

# Table proposée (rapport §3), révisée après les essais F3.3 / F3.4. Clé (agent, mode) -> modèle.
# Seules différences avec l'exécution 196 : Olivia Opus -> Sonnet (NON essayé, à valider),
# fix_instructions en variante « citation » (essayée sur Sonnet : jetons remplacés, voir SUBSTITUTIONS),
# WBS découpé (jetons remplacés, voir wbs_decoupe()). Bolt écarté d'Olivia et d'Emma (essais négatifs).
PROPOSEE = {
    ("olivia", "generate_uc"): "sonnet",
    ("emma", "fix_instructions"): "sonnet",
}

ICI = Path(__file__).resolve().parent
TEMOIN = ICI.parent / "essais" / "sorties" / "emma" / "2368_citation.sonnet.meta.json"
JOURNAL_BOLT = ICI.parent / "wbs" / "sorties" / "bolt" / "journal_appels.json"
# Rapport des tokenizers mesuré sur le même texte (2368_citation) : Anthropic 130 734 / Bolt 86 969.
RATIO_TOKENIZER = 130734 / 86969


def substitution_fix():
    """fix_instructions en variante citation : jetons du témoin Sonnet (2368) appliqués à chaque appel."""
    m = json.loads(TEMOIN.read_text())
    return m["prompt_tokens"], m["completion_tokens"]


def wbs_decoupe():
    """Jetons d'un WBS découpé : somme des appels réellement faits par l'essai Bolt (relances et
    sorties tronquées comprises), convertis au tokenizer Anthropic par RATIO_TOKENIZER (estimation)."""
    if not JOURNAL_BOLT.exists():
        return None
    j = [e for e in json.loads(JOURNAL_BOLT.read_text()) if "prompt_tokens" in e]
    tin = sum(e["prompt_tokens"] for e in j) * RATIO_TOKENIZER
    tout = sum(e["completion_tokens"] for e in j) * RATIO_TOKENIZER
    return int(tin), int(tout), len(j)


def famille(model):
    if "opus" in model:
        return "opus"
    if "sonnet" in model:
        return "sonnet"
    return "script"


def wbs_borne_basse():
    """Borne basse d'un WBS découpé sur un modèle qui ne déborde pas : une passe par lot (prompts
    t0 des 24 lots + transverse, entrée Bolt × RATIO_TOKENIZER) et une sortie égale au WBS
    finalement gardé, converti en jetons au rapport mesuré sur la réponse Opus
    (206 471 caractères pour 128 000 jetons). Estimation, pas une mesure."""
    brut = JOURNAL_BOLT.parent / "brut"
    if not brut.exists():
        return None
    metas = [json.loads(f.read_text()) for f in brut.glob("*_t0.meta.json")
             if re.fullmatch(r"(lot\d+_[a-z]+|transverse)_t0\.meta\.json", f.name)]
    tin = sum(m["prompt_tokens"] for m in metas) * RATIO_TOKENIZER
    car = len((JOURNAL_BOLT.parent / "wbs_bolt.json").read_text())
    return int(tin), int(car * 128000 / 206471), len(metas)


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
    fix = substitution_fix()
    wbs = wbs_decoupe()
    basse = wbs_borne_basse()
    tables = {"aujourd'hui (05/12)": (None, None),
              "proposée, WBS Sonnet découpé": (PROPOSEE, "sonnet"),
              "proposée, WBS Opus découpé": (PROPOSEE, "opus"),
              "proposée, WBS Sonnet découpé (borne basse)": (PROPOSEE, "sonnet_bas"),
              "proposée, WBS Opus découpé (borne basse)": (PROPOSEE, "opus_bas"),
              "proposée, WBS Bolt découpé": (PROPOSEE, "bolt")}
    tot = {}
    par = defaultdict(dict)
    for nom, (table, modele_wbs) in tables.items():
        s = 0.0
        for ag, mode, fam, tin, out, _ in lignes:
            m = fam if table is None else table.get((ag, mode), fam)
            if table is not None and (ag, mode) == ("emma", "fix_instructions"):
                tin, out = fix
            if table is not None and (ag, mode) == ("marcus", "wbs"):
                if wbs is None:
                    continue
                m, tin, out = modele_wbs, wbs[0], wbs[1]
                if m.endswith("_bas"):
                    m, tin, out = m[:-4], basse[0], basse[1]
                if m == "bolt":
                    tin, out = 0, 0
            pi, po = PRIX[m]
            cst = (tin * pi + out * po) / 1e6
            s += cst
            par[(ag, mode)][nom] = par[(ag, mode)].get(nom, 0.0) + cst
            par[(ag, mode)][nom + "_m"] = m
        tot[nom] = s
    print(f"fix_instructions variante citation : {fix[0]} / {fix[1]} jetons par appel (témoin Sonnet 2368)")
    print(f"WBS découpé, comportement observé de Bolt : {wbs} (entrée, sortie au tokenizer Anthropic estimé, appels)")
    print(f"WBS découpé, borne basse : {basse} (entrée, sortie estimées, appels)\n")
    print("# Coût d'un SDS (jetons réels de l'exécution 196, prix publics, sans cache)\n")
    print(f"Appels : {len(lignes)} ; sorties confirmées par la facture : {sum(1 for l in lignes if l[5])}\n")
    print("| tâche | " + " | ".join(tables) + " |")
    print("|---|" + "---|" * len(tables))
    for k in sorted(par, key=lambda k: -par[k]["aujourd'hui (05/12)"]):
        print(f"| {k[0]}/{k[1]} | " + " | ".join((f"{par[k][n]:.2f} $ ({par[k][n + '_m']})" if n in par[k] else "— (essai non terminé)") for n in tables) + " |")
    print("| **total** | " + " | ".join(f"**{tot[n]:.2f} $**" for n in tables) + " |")


if __name__ == "__main__":
    main()
