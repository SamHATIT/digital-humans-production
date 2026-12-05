#!/usr/bin/env python3
"""F3.4 — Témoin : la variante « citation » d'emma/fix_instructions sur Sonnet 5.5 (même prompt à l'octet
que Bolt : sorties/emma/2368_citation.prompt.txt), pour séparer l'effet du modèle de celui du dispositif.

Paramètres du code d'Emma : max_tokens 32000, système identique ; flux ; pas de température (refusée
par Sonnet 5.5, supports_temperature: false dans llm_routing.yaml).
Usage : python temoin_sonnet_citation.py compter | lancer
"""
import json
import sys
import time
from pathlib import Path

import anthropic

ICI = Path(__file__).resolve().parent
D = ICI / "sorties" / "emma"
SYS = ("You are Emma, a Research Analyst. Generate actionable fix instructions "
       "for each gap. Output ONLY valid JSON.")
MODELE, PI, PO = "claude-sonnet-5-5", 2.0, 10.0


def cle():
    for l in open("/root/workspace/wt-ui-adaptative/backend/.env"):
        if l.startswith("ANTHROPIC_API_KEY="):
            return l.split("=", 1)[1].strip().strip('"')


def main(action):
    prompt = (D / "2368_citation.prompt.txt").read_text()
    c = anthropic.Anthropic(api_key=cle(), max_retries=0)
    n = c.messages.count_tokens(model=MODELE, system=SYS, messages=[{"role": "user", "content": prompt}])
    print(f"jetons d'entrée : {n.input_tokens} ; coût plafond : {(n.input_tokens * PI + 32000 * PO) / 1e6:.3f} $")
    if action != "lancer":
        return
    t0 = time.time()
    with c.messages.stream(model=MODELE, max_tokens=32000, system=SYS,
                           messages=[{"role": "user", "content": prompt}]) as f:
        final = f.get_final_message()
    texte = "".join(b.text for b in final.content if b.type == "text")
    (D / "2368_citation.sonnet.txt").write_text(texte)
    u = final.usage
    meta = {"modele": final.model, "finish_reason": final.stop_reason, "prompt_tokens": u.input_tokens,
            "completion_tokens": u.output_tokens, "duree_s": round(time.time() - t0, 1),
            "cout_usd": round((u.input_tokens * PI + u.output_tokens * PO) / 1e6, 4), "message_id": final.id}
    (D / "2368_citation.sonnet.meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "compter")
