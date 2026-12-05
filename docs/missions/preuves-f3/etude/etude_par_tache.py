#!/usr/bin/env python3
"""F3.1 — Étude par tâche (agent, mode) depuis llm_interactions, en LECTURE SEULE.

Usage :
    DATABASE_URL=postgresql://.../dh_ui_db  python etude_par_tache.py  > sortie.md

Lecture seule garantie côté serveur : la session est ouverte avec
default_transaction_read_only=on (toute écriture échouerait).

Correction de comptage (mesurée, voir RAPPORT_F3_ROUTEUR.md §1.2) :
les agents enregistrent dans llm_interactions.tokens_output le TOTAL
entrée + sortie (llm_router_service.py, clé "tokens_used" = tokens_in + tokens_out).
La sortie réelle vaut donc tokens_output - tokens_input, sauf pour les tours de
chat OpenUI (hitl_routes.py enregistre la sortie réelle). La correction est
vérifiée ligne à ligne contre credit_transactions (sortie réelle facturée)
quand la jointure existe.

Troncature :
  - « certaine » : une transaction de crédit jointe dit max_tokens=N et la
    sortie réelle vaut N ;
  - « probable » : pas de transaction jointe, et la sortie réelle tombe
    exactement sur un plafond rond utilisé dans le code (4096, 8000, 8192,
    16000, 32000, 64000, 128000). C'est une inférence, signalée comme telle.
"""
from __future__ import annotations

import os
import re
import statistics
import sys
from collections import defaultdict

import psycopg2

# Prix publics Anthropic en $ par million de jetons (entrée, sortie).
# Source : skill claude-api, table « Current Models » (cache du 2026-11-03),
# lue le 05/12/2026. Les modèles servis sur le Spark (nemotron-bolt, muse,
# gemma, qwen…) ont un coût marginal API nul ; ModelArk (dsv4*, glm53) n'est
# pas tarifé ici (prix non vérifié) -> None.
PRIX = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-opus-4-7": (5.0, 25.0),
    "claude-opus-4-6": (5.0, 25.0),
    "claude-opus-4-5-20251101": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-sonnet-4-5-20250929": (3.0, 15.0),
    "claude-sonnet-4-20250514": (3.0, 15.0),
    "claude-sonnet-4": (3.0, 15.0),
    "claude-sonnet": (3.0, 15.0),
    "claude-haiku-4-5-20251001": (1.0, 5.0),
}
LOCAL = {"nemotron-bolt", "muse-glimmer", "gemma", "qwen", "qwen38", "oss",
         "mistral:7b-instruct", "build_sds (no LLM)", "test-model"}
MODELARK = {"deepseek-v4-pro-ga-260813", "deepseek-v4-flash-ga-260731", "glm-5-3-flash-260828"}
PLAFONDS_RONDS = {4096, 8000, 8192, 16000, 32000, 64000, 128000}
MODES_SORTIE_REELLE = {"chat_openui", "chat_openui_corr"}

# Classement des tâches (F3.1). Jugement argumenté dans le rapport §1.4.
CLASSE = {
    ("sophie", "extract_br"): "longue sortie structurée",
    ("sophie", "chat_openui"): "conversation",
    ("marcus", "chat_openui"): "conversation",
    ("marcus", "chat_openui_corr"): "conversation",
    ("olivia", "generate_uc"): "répétitif cadré",
    ("emma", "analyze"): "longue sortie structurée",
    ("emma", "analyze_cluster"): "répétitif cadré",
    ("emma", "analyze_digest"): "longue sortie structurée",
    ("emma", "fix_instructions"): "vérification",
    ("emma", "validate"): "vérification",
    ("emma", "validate_batch"): "vérification",
    ("emma", "validate_report"): "vérification",
    ("emma", "write_sds"): "mécanique",
    ("emma", "write_sds_full"): "longue sortie structurée",
    ("marcus", "as_is"): "raisonnement d'architecte",
    ("marcus", "design"): "raisonnement d'architecte",
    ("marcus", "gap"): "raisonnement d'architecte",
    ("marcus", "fix_gaps"): "raisonnement d'architecte",
    ("marcus", "patch"): "longue sortie structurée",
    ("marcus", "wbs"): "longue sortie structurée",
    ("aisha", "spec"): "longue sortie structurée",
    ("elena", "spec"): "longue sortie structurée",
    ("jordan", "spec"): "longue sortie structurée",
    ("lucas", "sds_strategy"): "longue sortie structurée",
    ("elena", "test"): "répétitif cadré",
    ("diego", "build"): "répétitif cadré",
    ("zara", "build"): "répétitif cadré",
    ("raj", "build"): "vérification",
    ("raj", "build_v2_phase1"): "vérification",
}


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def fmt(v, nd=0):
    if v is None:
        return "—"
    if nd == 0:
        return f"{int(round(v)):,}".replace(",", " ")
    return f"{v:.{nd}f}"


def cout(model, tin, tout):
    if model in PRIX:
        pi, po = PRIX[model]
        return (tin * pi + tout * po) / 1e6
    return None


def main():
    url = os.environ["DATABASE_URL"]
    conn = psycopg2.connect(url, options="-c default_transaction_read_only=on")
    cur = conn.cursor()
    cur.execute("show default_transaction_read_only")
    assert cur.fetchone()[0] == "on", "la session n'est pas en lecture seule"

    cur.execute("""
        select id, execution_id, agent_id, coalesce(agent_mode,''), coalesce(model,''),
               coalesce(tokens_input,0), coalesce(tokens_output,0),
               execution_time_seconds, success, coalesce(error_message,''),
               length(coalesce(response,'')), created_at
        from llm_interactions order by id""")
    rows = cur.fetchall()

    # Transactions de crédit (sortie réelle facturée + max_tokens réservé)
    cur.execute("""
        select execution_id, tokens_input, tokens_output, note, model_used
        from credit_transactions where transaction_type='charge' and execution_id is not null""")
    tx = defaultdict(list)
    for ex, tin, tout, note, model in cur.fetchall():
        m = re.search(r"max_tokens=(\d+)", note or "")
        tx[(ex, tin)].append((tout, int(m.group(1)) if m else None, model))

    stats = defaultdict(lambda: defaultdict(list))
    verif = {"jointes": 0, "egales": 0, "ecarts": [], "ambigues": 0}
    for (rid, ex, ag, mode, model, tin, tout, dur, ok, err, lresp, created) in rows:
        if mode in MODES_SORTIE_REELLE:
            out_reel = tout
        else:
            out_reel = tout - tin
        tronq = None  # None inconnu, 'certaine', 'probable', False
        non_separable = (tin == 0 and mode not in MODES_SORTIE_REELLE
                         and model != "build_sds (no LLM)" and tout > 0)
        cands = tx.get((ex, tin)) if ex is not None and tin else None
        if cands and mode not in MODES_SORTIE_REELLE and model != "build_sds (no LLM)":
            exact = [c for c in cands if c[0] == out_reel]
            if exact:
                verif["jointes"] += 1
                verif["egales"] += 1
                tx_out, mt, _ = exact[0]
                tronq = "certaine" if (mt is not None and tx_out >= mt) else False
            elif len(cands) == 1:
                verif["jointes"] += 1
                tx_out, mt, _ = cands[0]
                verif["ecarts"].append((rid, ag, mode, tout, tin, tx_out))
                out_reel = tx_out  # la facture fait foi
                tronq = "certaine" if (mt is not None and tx_out >= mt) else False
            else:
                verif["ambigues"] += 1
                tronq = "probable" if out_reel in PLAFONDS_RONDS else False
        elif non_separable:
            tronq = None
        elif out_reel in PLAFONDS_RONDS:
            tronq = "probable"
        else:
            tronq = False
        if non_separable:
            stats[(ag, mode)]["nonsep"].append(1)
        key = (ag, mode)
        s = stats[key]
        s["n"].append(1)
        s["ok"].append(1 if ok else 0)
        if non_separable:
            continue_stats = False
        else:
            continue_stats = True
            s["tin"].append(tin)
            s["tout"].append(max(out_reel, 0))
        if dur is not None:
            s["dur"].append(dur)
        s["tronq_c"].append(1 if tronq == "certaine" else 0)
        s["tronq_p"].append(1 if tronq == "probable" else 0)
        s["models"].append(model)
        c = cout(model, tin, max(out_reel, 0)) if continue_stats else None
        if c is not None:
            s["cout"].append(c)
        if model in LOCAL:
            s["local"].append(1)
        elif model in MODELARK:
            s["ark"].append(1)

    print("# F3.1 — Étude par tâche, sortie brute du script\n")
    print(f"Lignes llm_interactions lues : {len(rows)} (ids {rows[0][0]}–{rows[-1][0]})  ")
    print(f"Vérification de la correction de comptage contre credit_transactions : "
          f"{verif['jointes']} lignes jointes, {verif['egales']} égales "
          f"(sortie_llm = tokens_output − tokens_input), {len(verif['ecarts'])} écarts.")
    for e in verif["ecarts"][:15]:
        print(f"  - écart id={e[0]} {e[1]}/{e[2]} tokens_output={e[3]} tokens_input={e[4]} facture_sortie={e[5]}")
    print()
    print("Valeurs brutes en jetons. « tronq. c » = certaine (facture), "
          "« tronq. p » = probable (sortie sur plafond rond, sans facture jointe). « non séparables » = lignes anciennes à tokens_input=0 où seul le total est connu : exclues des tailles et du coût. "
          "Coût = prix publics × jetons, sans cache (le cache mesuré sur credit_transactions est "
          "négligeable, voir rapport) ; « — » = modèle non tarifé (local ou ModelArk).\n")
    print("| agent/mode | classe | appels | échecs | entrée méd. | entrée p95 | entrée max | sortie méd. | sortie p95 | sortie max | durée méd. s | durée p95 s | tronq. c | tronq. p | non séparables | dont local | dont ModelArk | coût total $ | coût méd. $/appel |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for key in sorted(stats, key=lambda k: (-len(stats[k]["n"]), k)):
        s = stats[key]
        n = len(s["n"])
        med = (lambda v: statistics.median(v) if v else None)
        mx = (lambda v: max(v) if v else None)
        print("| {}/{} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            key[0], key[1], CLASSE.get(key, "non classé"), n, n - sum(s["ok"]),
            fmt(med(s["tin"])), fmt(pct(s["tin"], .95)), fmt(mx(s["tin"])),
            fmt(med(s["tout"])), fmt(pct(s["tout"], .95)), fmt(mx(s["tout"])),
            fmt(statistics.median(s["dur"]) if s["dur"] else None), fmt(pct(s["dur"], .95)),
            sum(s["tronq_c"]), sum(s["tronq_p"]), len(s["nonsep"]), len(s["local"]), len(s["ark"]),
            fmt(sum(s["cout"]), 2) if s["cout"] else "—",
            fmt(statistics.median(s["cout"]), 3) if s["cout"] else "—"))

    # Par classe
    print("\n## Agrégat par classe de tâche\n")
    print("| classe | tâches (agent/mode) | appels | sortie méd. | sortie p95 | coût total $ |")
    print("|---|---|---|---|---|---|")
    parc = defaultdict(lambda: {"keys": [], "n": 0, "tout": [], "cout": 0.0})
    for key, s in stats.items():
        c = CLASSE.get(key, "non classé")
        parc[c]["keys"].append(f"{key[0]}/{key[1]}")
        parc[c]["n"] += len(s["n"])
        parc[c]["tout"] += s["tout"]
        parc[c]["cout"] += sum(s["cout"])
    for c, d in sorted(parc.items(), key=lambda kv: -kv[1]["cout"]):
        print(f"| {c} | {', '.join(sorted(d['keys']))} | {d['n']} | {fmt(statistics.median(d['tout']) if d['tout'] else None)} | "
              f"{fmt(pct(d['tout'], .95))} | {fmt(d['cout'], 2)} |")

    # Coût par exécution SDS complète sur Anthropic, par tâche
    print("\n## Coût par tâche des SDS complets sur Anthropic (modèles 5.5 : Opus 5.5 / Sonnet 5.5)\n")
    cur.execute("""select e.id from executions e where e.status='COMPLETED' and exists
                   (select 1 from llm_interactions l where l.execution_id=e.id and l.model in ('claude-opus-5-5','claude-sonnet-5-5'))
                   order by e.id""")
    execs = [r[0] for r in cur.fetchall()]
    for ex in execs:
        lignes = [r for r in rows if r[1] == ex]
        tot = 0.0
        par = defaultdict(lambda: [0, 0, 0, 0.0, set()])
        for (rid, _ex, ag, mode, model, tin, tout, dur, ok, err, lresp, created) in lignes:
            out_reel = tout if mode in MODES_SORTIE_REELLE else tout - tin
            cands = tx.get((ex, tin))
            if cands and mode not in MODES_SORTIE_REELLE:
                out_reel = cands[0][0]
            c = cout(model, tin, max(out_reel, 0)) or 0.0
            p = par[(ag, mode)]
            p[0] += 1; p[1] += tin; p[2] += max(out_reel, 0); p[3] += c; p[4].add(model)
            tot += c
        print(f"### Exécution {ex} — total {tot:.2f} $ (prix publics, sans cache)\n")
        print("| agent/mode | appels | entrée | sortie | modèle(s) | coût $ | part |")
        print("|---|---|---|---|---|---|---|")
        for k, p in sorted(par.items(), key=lambda kv: -kv[1][3]):
            print(f"| {k[0]}/{k[1]} | {p[0]} | {fmt(p[1])} | {fmt(p[2])} | {', '.join(sorted(p[4]))} | "
                  f"{p[3]:.2f} | {100 * p[3] / tot if tot else 0:.0f} % |")
        print()


if __name__ == "__main__":
    sys.exit(main())
