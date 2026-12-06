#!/usr/bin/env python3
"""G5 — Coût d'un SDS du Free : Olivia sur Bolt (ajusté) contre Olivia sur Sonnet (ajusté).

Provenance de la méthode : docs/missions/preuves-f3/etude/cout_par_sds.py (branche
f3/routeur-par-tache, commit b9b639df5c26490a232e6565ff5650c7a8042eb8) : jetons d'une exécution
réelle × prix publics, sans cache, Bolt = 0 $ API (coût d'exploitation du Spark non compté).

Ce qui est MESURÉ ici : les 14 appels olivia/generate_uc rejoués par G5 (usage.json pour Sonnet,
sorties/bolt_ajuste/*.meta.json pour Bolt).
Ce qui est LU : le routage du Free (backend/config/llm_routing.yaml, profiles.cloud.tier_overrides.free,
lu à l'exécution de ce script) ; les tarifs en crédits (migrations 014, 025, 027 : lus, pas vérifiés en base).
Ce qui est REPRIS SANS REMESURE : la ventilation par tâche de l'exécution 196 (F3,
preuves-f3/etude/etude_sortie.md, « Exécution 196 ») — la base n'est pas interrogée ici (interdit G5).

Usage : python cout_par_sds_free.py   (markdown sur stdout)
"""
import json
from pathlib import Path

import yaml

ICI = Path(__file__).resolve().parent
RACINE = ICI.parents[3]

# Exécution 196, F3 etude_sortie.md (non remesuré) : (agent/mode, appels, entrée, sortie, modèle du 05/12)
EXEC_196 = [
    ("marcus/design", 2, 71377, 116570, "opus"), ("marcus/patch", 4, 97299, 139256, "sonnet"),
    ("olivia/generate_uc", 14, 20462, 55195, "opus"), ("marcus/wbs", 1, 205181, 64000, "sonnet"),
    ("marcus/gap", 1, 167786, 43971, "sonnet"), ("emma/analyze", 1, 33062, 26111, "opus"),
    ("elena/spec", 1, 14073, 55302, "sonnet"), ("aisha/spec", 1, 14795, 36700, "sonnet"),
    ("emma/fix_instructions", 2, 5416, 32111, "sonnet"), ("sophie/extract_br", 1, 3146, 11479, "opus"),
    ("jordan/spec", 1, 14755, 16000, "sonnet"), ("lucas/sds_strategy", 1, 10758, 16000, "sonnet"),
    ("sophie/chat_openui", 7, 25779, 10298, "sonnet"), ("emma/write_sds", 1, 0, 0, "script"),
]
PRIX = {"opus": (4.0, 20.0), "sonnet": (2.0, 10.0), "bolt": (0.0, 0.0), "script": (0.0, 0.0)}
# crédits pour 1 000 jetons (entrée, sortie) — migrations 014 (Lightning, recopié pour Bolt par 027)
# et 016/025 (Sonnet 5 recopié pour Sonnet 5.5). Sonnet : allowed_tiers « pro,team ».
CREDITS = {"bolt": (0.2, 1.0), "sonnet": (1.0, 5.0)}
PLAFOND_FREE_JOUR = 50  # migration 015


def main():
    cfg = yaml.safe_load((RACINE / "backend" / "config" / "llm_routing.yaml").read_text())
    free = cfg["profiles"]["cloud"]["tier_overrides"]["free"]
    rpt = cfg.get("routage_par_tache") or {}
    u = json.loads((ICI / "usage.json").read_text())
    s_in = sum(a["usage"]["input_tokens"] for a in u["appels"])
    s_out = sum(a["usage"]["output_tokens"] for a in u["appels"])
    s_cout = u["depense_usd"]
    metas = [json.loads(p.read_text()) for p in sorted((ICI / "sorties" / "bolt_ajuste").glob("*.meta.json"))]
    b_in = sum(m["prompt_tokens"] for m in metas)
    b_out = sum(m["completion_tokens"] for m in metas)

    print("# Coût d'un SDS du Free — sortie brute de cout_par_sds_free.py\n")
    print(f"Routage du Free lu dans llm_routing.yaml (profil cloud) : {free}")
    print(f"routage_par_tache (prime sur le palier, tous paliers) : {list(rpt)}\n")
    print(f"Olivia, 14 appels, Bolt ajusté (mesuré) : entrée {b_in}, sortie {b_out} jetons (tokenizer Bolt), 0 $ API")
    print(f"Olivia, 14 appels, Sonnet ajusté (mesuré) : entrée {s_in}, sortie {s_out} jetons, {s_cout:.4f} $\n")

    print("## A. Périmètre Free tel que décrit par Sam (Sophie + Olivia ; Emma hors Free)\n")
    print("| tâche | Olivia sur Bolt ajusté | Olivia sur Sonnet ajusté | source |")
    print("|---|---|---|---|")
    print("| sophie/extract_br (Bolt, routage Free) | 0 $ | 0 $ | routage lu ; jetons non mesurés sur Bolt |")
    print(f"| olivia/generate_uc (14 appels) | 0 $ | {s_cout:.4f} $ | mesuré G5 |")
    print(f"| **total API** | **0 $** | **{s_cout:.4f} $** | |")
    cb = (b_in * CREDITS['bolt'][0] + b_out * CREDITS['bolt'][1]) / 1000
    cs = (s_in * CREDITS['sonnet'][0] + s_out * CREDITS['sonnet'][1]) / 1000
    print(f"| crédits débités pour Olivia (tarifs des migrations) | {cb:.1f} | {cs:.1f} | plafond Free : {PLAFOND_FREE_JOUR}/jour |\n")

    print("## B. Si le Free déroulait tout le SDS de l'exécution 196 (hypothèse : aujourd'hui uc_generation=False au Free)\n")
    print("Tous les agents suivent orchestrator_default / worker_default du Free (Bolt) ; seule Olivia change.\n")
    print("| tâche | 05/12 (Pro/Team, réf.) | Free, Olivia Bolt | Free, Olivia Sonnet |")
    print("|---|---|---|---|")
    t = [0.0, 0.0, 0.0]
    for tache, n, tin, tout, m in EXEC_196:
        ref = (tin * PRIX[m][0] + tout * PRIX[m][1]) / 1e6
        b = 0.0
        s = s_cout if tache == "olivia/generate_uc" else 0.0
        t = [t[0] + ref, t[1] + b, t[2] + s]
        lb = "script" if m == "script" else "bolt"
        print(f"| {tache} | {ref:.2f} $ ({m}) | {b:.2f} $ ({lb}) | {s:.2f} $ ({'sonnet, mesuré' if s else lb}) |")
    print(f"| **total** | **{t[0]:.2f} $** | **{t[1]:.2f} $** | **{t[2]:.2f} $** |")
    est = (20462 * PRIX['sonnet'][0] + 55195 * PRIX['sonnet'][1]) / 1e6
    print(f"\nPour mémoire, estimation F3 d'Olivia sur Sonnet (jetons d'Opus × prix Sonnet) : {est:.4f} $ ; mesuré G5 : {s_cout:.4f} $.")


if __name__ == "__main__":
    main()
