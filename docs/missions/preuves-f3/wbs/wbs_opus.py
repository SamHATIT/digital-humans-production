#!/usr/bin/env python3
"""F3.3 (b) — WBS en UN appel sur Opus 5.5, prompt de production, conception révisée de l'exécution 196.

Reproduit l'appel de Marcus en mode « wbs » (salesforce_solution_architect.py) :
  - prompt rendu par le prompt_service du dépôt (marcus_architect.yaml, mode wbs),
    variables : gaps = contenu de l'analyse d'écarts 1224, architecture = conception
    révisée 1222 (json.dumps indent=2, comme le code), contraintes du projet 135 (vides
    -> valeur par défaut du code) ;
  - système : règles client de marcus_architect.yaml + la ligne du code
    « You are Marcus, a Salesforce CTA. Generate work_breakdown_structure. Output ONLY valid JSON. »
    (approximation de l'assemblage du routeur, signalée dans le rapport) ;
  - modèle claude-opus-5-5, flux (streaming), pas de température (refusée par le modèle),
    réflexion par défaut du modèle (adaptive, effort par défaut) comme le routeur ;
  - SEULE différence voulue : max_tokens = 128000 (« limite de sortie suffisante », fiche F3.3 b).

Usage : python wbs_opus.py compter | lancer
Sorties dans sorties/opus/ : prompt.txt, reponse_brute.txt, usage.json, wbs_opus.json (si JSON valide).
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import anthropic

ICI = Path(__file__).resolve().parent
DEPOT = ICI.parents[3]
sys.path.insert(0, str(DEPOT / "backend"))
from prompts.prompt_service import PromptService  # noqa: E402

A = Path("/root/workspace/essai-anthropic-20261205/apres-revision")
SORTIE = ICI / "sorties" / "opus"
MODELE = "claude-opus-5-5"
MAX_TOKENS = 128000
PRIX_IN, PRIX_OUT = 4.0, 20.0  # $/M jetons, Opus 5.5 (skill claude-api, cache 2026-11-03)


def construire():
    ps = PromptService()
    gaps = json.load(open(ICI / "entrees" / "gap_analysis_1224.json"))["content"]
    archi = json.load(open(A / "conception_revisee_1222.json"))["content"]
    contraintes = (ICI / "entrees" / "contraintes_projet_135.txt").read_text().strip()
    prompt = ps.render("marcus_architect", "wbs", {
        "gap_analysis": json.dumps(gaps, indent=2),
        "project_constraints": contraintes or "Standard Salesforce implementation timeline",
        "architecture_context": json.dumps(archi, indent=2),
    })
    regles_client = ps.get_system_prompt("marcus_architect")
    systeme = [
        {"type": "text", "text": regles_client},
        {"type": "text", "text": "You are Marcus, a Salesforce CTA. Generate work_breakdown_structure. Output ONLY valid JSON."},
    ]
    return prompt, systeme


def cle():
    for l in open("/root/workspace/wt-ui-adaptative/backend/.env"):
        if l.startswith("ANTHROPIC_API_KEY="):
            return l.split("=", 1)[1].strip().strip('"')
    raise SystemExit("clé introuvable")


def main(action):
    prompt, systeme = construire()
    client = anthropic.Anthropic(api_key=cle(), max_retries=0)
    SORTIE.mkdir(parents=True, exist_ok=True)
    (SORTIE / "prompt.txt").write_text(prompt)
    n = client.messages.count_tokens(model=MODELE, system=systeme,
                                     messages=[{"role": "user", "content": prompt}])
    print(f"jetons d'entrée comptés : {n.input_tokens} ; caractères du prompt : {len(prompt)}")
    if action != "lancer":
        return 0
    t0 = time.time()
    with client.messages.stream(model=MODELE, max_tokens=MAX_TOKENS, system=systeme,
                                messages=[{"role": "user", "content": prompt}]) as flux:
        dernier = t0
        nb = 0
        for morceau in flux.text_stream:
            nb += len(morceau)
            if time.time() - dernier > 60:
                print(f"  … {int(time.time() - t0)} s, {nb} caractères", flush=True)
                dernier = time.time()
        final = flux.get_final_message()
    duree = time.time() - t0
    texte = "".join(b.text for b in final.content if b.type == "text")
    (SORTIE / "reponse_brute.txt").write_text(texte)
    u = final.usage
    usage = {
        "modele": final.model, "stop_reason": final.stop_reason, "duree_s": round(duree, 1),
        "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
        "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
        "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0,
        "cout_usd": round((u.input_tokens * PRIX_IN + u.output_tokens * PRIX_OUT) / 1e6, 4),
        "caracteres_texte": len(texte), "message_id": final.id,
    }
    (SORTIE / "usage.json").write_text(json.dumps(usage, indent=1))
    print(json.dumps(usage, indent=1))
    try:
        brut = texte.strip()
        if brut.startswith("```"):
            brut = brut.split("\n", 1)[1].rsplit("```", 1)[0]
        wbs = json.loads(brut)
        (SORTIE / "wbs_opus.json").write_text(json.dumps(wbs, ensure_ascii=False, indent=1))
        print("JSON valide")
    except Exception as e:  # noqa: BLE001
        print(f"JSON INVALIDE : {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "compter"))
