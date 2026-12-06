#!/usr/bin/env python3
"""G5 — olivia/generate_uc, variante « ajustée », rejouée sur Bolt et sur Sonnet 5.5.

Provenance : dérivé de docs/missions/preuves-f3/essais/essai_bolt.py (branche f3/routeur-par-tache,
commit b9b639df5c26490a232e6565ff5650c7a8042eb8), fonction olivia() et appeler().

Variante ajustée = prompt système réel d'Olivia (backend/agents/roles/salesforce_business_analyst.py,
SYSTEM_PROMPT) + deux sauts de ligne + consigne_ajustee.txt. Prompt utilisateur : les 14 prompts
stockés de l'exécution 196 (05/12), à l'identique (entrees/interactions_196_olivia.json).

bolt   : http://127.0.0.1:18084/v1/chat/completions, nemotron-bolt, enable_thinking=false,
         max_tokens 8000, température 0.4 (valeurs du code d'Olivia), 4 appels en parallèle.
sonnet : API Messages, claude-sonnet-5-5, comme le routeur de production (llm_router_service.py,
         _call_anthropic) : flux, max_tokens 8000, PAS de temperature (supports_temperature: false
         dans llm_routing.yaml), pas de paramètre thinking (adaptatif par défaut, effort par défaut).
         Clé ANTHROPIC_API_KEY lue dans backend/.env, jamais affichée ni écrite.
         PLAFOND DUR 0,80 $ : un appel n'est lancé que si dépensé + réservé + pire cas de l'appel
         <= plafond (pire cas = entrée majorée à len(texte)/2 jetons × 2 $/M + 8000 × 10 $/M).
         Prix : 2 $ / 10 $ par million (entrée / sortie), table « Current Models » du guide claude-api
         (cache du 2026-11-03), identique à F3.

Usage : python essai_g5.py bolt|sonnet
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import sys
import threading
import time
from pathlib import Path

import httpx

ICI = Path(__file__).resolve().parent
RACINE = ICI.parents[3]
URL_BOLT = "http://127.0.0.1:18084/v1/chat/completions"
MODELE_SONNET = "claude-sonnet-5-5"
PRIX_SONNET = (2.0, 10.0)
PLAFOND = 0.80
MAX_TOKENS = 8000

SYS_OLIVIA = ("You are Olivia, a Senior Salesforce Business Analyst. "
              "Generate detailed Use Cases from the Business Requirement. "
              "Output ONLY valid JSON.")
SYSTEME = SYS_OLIVIA + "\n\n" + (ICI / "consigne_ajustee.txt").read_text().strip()


def appels():
    return json.load(open(ICI / "entrees" / "interactions_196_olivia.json"))["appels"]


def bolt():
    out = ICI / "sorties" / "bolt_ajuste"
    out.mkdir(parents=True, exist_ok=True)

    def un(x):
        charge = {"model": "nemotron-bolt", "max_tokens": MAX_TOKENS, "temperature": 0.4,
                  "messages": [{"role": "system", "content": SYSTEME}, {"role": "user", "content": x["prompt"]}],
                  "chat_template_kwargs": {"enable_thinking": False}}
        t0 = time.time()
        r = httpx.post(URL_BOLT, json=charge, timeout=1800)
        r.raise_for_status()
        d = r.json()
        ch = d["choices"][0]
        (out / f"{x['id']}.txt").write_text(ch["message"].get("content") or "")
        meta = {"id_origine": x["id"], "finish_reason": ch.get("finish_reason"),
                "prompt_tokens": d["usage"]["prompt_tokens"], "completion_tokens": d["usage"]["completion_tokens"],
                "duree_s": round(time.time() - t0, 1), "cout_usd": 0.0}
        (out / f"{x['id']}.meta.json").write_text(json.dumps(meta, indent=1))
        print(f"  {x['id']} : {meta}", flush=True)
        return meta

    with cf.ThreadPoolExecutor(4) as ex:
        metas = list(ex.map(un, appels()))
    (out / "resume.json").write_text(json.dumps(metas, indent=1))


def lire_cle():
    for ligne in (RACINE / "backend" / ".env").read_text().splitlines():
        if ligne.startswith("ANTHROPIC_API_KEY="):
            return ligne.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("ANTHROPIC_API_KEY absente de backend/.env")


def sonnet():
    import anthropic

    client = anthropic.Anthropic(api_key=lire_cle(), max_retries=0)
    out = ICI / "sorties" / "sonnet_ajuste"
    out.mkdir(parents=True, exist_ok=True)
    verrou = threading.Lock()
    etat = {"depense": 0.0, "reserve": 0.0}
    usages, refus = [], []

    def pire_cas(x):
        return (len(SYSTEME) + len(x["prompt"])) / 2 * PRIX_SONNET[0] / 1e6 + MAX_TOKENS * PRIX_SONNET[1] / 1e6

    def un(x):
        pc = pire_cas(x)
        with verrou:
            if etat["depense"] + etat["reserve"] + pc > PLAFOND:
                refus.append({"id": x["id"], "motif": f"plafond : dépensé {etat['depense']:.4f} + réservé "
                              f"{etat['reserve']:.4f} + pire cas {pc:.4f} > {PLAFOND}"})
                print(f"  {x['id']} : NON LANCÉ (plafond)", flush=True)
                return None
            etat["reserve"] += pc
        t0 = time.time()
        try:
            with client.messages.stream(model=MODELE_SONNET, max_tokens=MAX_TOKENS, system=SYSTEME,
                                        messages=[{"role": "user", "content": x["prompt"]}]) as flux:
                final = flux.get_final_message()
        finally:
            with verrou:
                etat["reserve"] -= pc
        u = final.usage
        cache_w = getattr(u, "cache_creation_input_tokens", 0) or 0
        cache_r = getattr(u, "cache_read_input_tokens", 0) or 0
        cout = ((u.input_tokens + cache_w * 1.25 + cache_r * 0.1) * PRIX_SONNET[0] + u.output_tokens * PRIX_SONNET[1]) / 1e6
        with verrou:
            etat["depense"] += cout
        texte = "".join(b.text for b in final.content if getattr(b, "type", None) == "text")
        (out / f"{x['id']}.txt").write_text(texte)
        meta = {"id_origine": x["id"], "message_id": final.id, "model": final.model, "stop_reason": final.stop_reason,
                "usage": u.model_dump(), "cout_usd": round(cout, 6), "duree_s": round(time.time() - t0, 1),
                "blocs": [b.type for b in final.content]}
        (out / f"{x['id']}.meta.json").write_text(json.dumps(meta, indent=1))
        usages.append(meta)
        print(f"  {x['id']} : {meta['stop_reason']} in={u.input_tokens} out={u.output_tokens} "
              f"{cout:.4f} $ (cumul {etat['depense']:.4f} $)", flush=True)
        return meta

    with cf.ThreadPoolExecutor(3) as ex:
        list(ex.map(un, appels()))
    usages.sort(key=lambda m: m["id_origine"])
    bilan = {"modele": MODELE_SONNET, "prix_usd_par_million": {"entree": PRIX_SONNET[0], "sortie": PRIX_SONNET[1]},
             "plafond_usd": PLAFOND, "depense_usd": round(etat["depense"], 6), "appels_faits": len(usages),
             "non_lances": refus, "appels": usages}
    (ICI / "usage.json").write_text(json.dumps(bilan, indent=1))
    print(f"DÉPENSE TOTALE : {etat['depense']:.4f} $ sur {len(usages)} appels ; non lancés : {len(refus)}")


if __name__ == "__main__":
    {"bolt": bolt, "sonnet": sonnet}[sys.argv[1]]()
