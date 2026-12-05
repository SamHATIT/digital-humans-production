#!/usr/bin/env python3
"""F3.4 — Deux tâches rejouées sur Bolt avec les entrées réelles de l'exécution 196.

olivia : les 14 appels olivia/generate_uc (Opus 5.5 le 05/12), prompt et système identiques au
         code (salesforce_business_analyst.py : max_tokens 8000, température 0.4).
emma   : emma/fix_instructions, appel 2368 (Sonnet 5.5, après révision, conception 1222) en deux
         variantes :
           - « identique »  : le prompt exact du 05/12 (vue réduite : listes de noms) ;
           - « citation »   : le même prompt + la conception révisée COMPLÈTE + l'obligation, pour
             chaque écart, de citer mot pour mot le passage de la conception qui le prouve
             (ou de dire « absent » avec le nom cherché) ; citations vérifiées par script (evaluer.py).
         Et l'appel 2363 (avant révision, conception 1217) en variante « identique ».

Appel Bolt identique au routeur : /v1/chat/completions, enable_thinking=false.
Usage : python essai_bolt.py olivia|emma
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import sys
import time
from pathlib import Path

import httpx

ICI = Path(__file__).resolve().parent
A = Path("/root/workspace/essai-anthropic-20261205/apres-revision")
URL = "http://127.0.0.1:18084/v1/chat/completions"
SORTIE = ICI / "sorties"

SYS_OLIVIA = ("You are Olivia, a Senior Salesforce Business Analyst. "
              "Generate detailed Use Cases from the Business Requirement. "
              "Output ONLY valid JSON.")
SYS_EMMA = ("You are Emma, a Research Analyst. Generate actionable fix instructions "
            "for each gap. Output ONLY valid JSON.")

AJOUT_CITATION = """

## CONCEPTION COMPLÈTE EN VIGUEUR (révisée) — elle fait foi
Le texte ci-dessous est la conception intégrale de Marcus, sans coupe. Avant de déclarer un
élément manquant, CHERCHE-LE dans ce texte (nom d'API, type de métadonnée, libellé).

{conception}

## CITATION OBLIGATOIRE (règle prioritaire sur les précédentes)
Pour CHAQUE élément listé comme manquant plus haut, produis une entrée dans "gaps" avec deux
champs supplémentaires :
- "statut" : "absent" (rien dans la conception), "present" (déjà défini : ne pas le recréer) ou
  "incomplet" (défini mais il manque quelque chose de précis) ;
- "citation" : un extrait COPIÉ MOT POUR MOT de la conception ci-dessus (au moins 20 caractères)
  qui prouve le statut — la définition trouvée pour "present"/"incomplet", ou pour "absent"
  l'endroit de la conception où l'élément devrait figurer. Un script vérifie que chaque
  citation existe à l'identique dans la conception ; une citation inventée invalide l'écart.
Pour "present", fix_instruction vaut null. N'écris jamais qu'un élément est « sans définition »
si sa définition figure dans la conception.
"""


def appeler(messages, max_tokens, temperature):
    charge = {"model": "nemotron-bolt", "messages": messages, "max_tokens": max_tokens,
              "temperature": temperature, "chat_template_kwargs": {"enable_thinking": False}}
    t0 = time.time()
    r = httpx.post(URL, json=charge, timeout=1800)
    r.raise_for_status()
    d = r.json()
    ch = d["choices"][0]
    return {"texte": ch["message"].get("content") or "", "finish_reason": ch.get("finish_reason"),
            "prompt_tokens": d["usage"]["prompt_tokens"], "completion_tokens": d["usage"]["completion_tokens"],
            "duree_s": round(time.time() - t0, 1)}


def olivia():
    d = json.load(open(ICI / "entrees" / "interactions_196_uc_fix.json"))
    appels = [x for x in d if x["mode"] == "generate_uc"]
    out = SORTIE / "olivia"
    out.mkdir(parents=True, exist_ok=True)

    def un(x):
        # max(8000, 2000) : plancher du routeur ; 8000 = valeur du code d'Olivia
        rep = appeler([{"role": "system", "content": SYS_OLIVIA}, {"role": "user", "content": x["prompt"]}], 8000, 0.4)
        (out / f"{x['id']}.bolt.txt").write_text(rep["texte"])
        meta = {k: v for k, v in rep.items() if k != "texte"} | {"id_origine": x["id"]}
        (out / f"{x['id']}.bolt.meta.json").write_text(json.dumps(meta, indent=1))
        (out / f"{x['id']}.opus.txt").write_text(x["response"])
        print(f"  {x['id']} : {meta}", flush=True)
        return meta

    with cf.ThreadPoolExecutor(3) as ex:
        metas = list(ex.map(un, appels))
    (out / "resume.json").write_text(json.dumps(metas, indent=1))


def emma():
    d = {x["id"]: x for x in json.load(open(ICI / "entrees" / "interactions_196_uc_fix.json"))}
    out = SORTIE / "emma"
    out.mkdir(parents=True, exist_ok=True)
    conception = json.dumps(json.load(open(A / "conception_revisee_1222.json"))["content"], ensure_ascii=False)
    variantes = [
        ("2368_identique", d[2368]["prompt"]),
        ("2368_citation", d[2368]["prompt"] + AJOUT_CITATION.format(conception=conception)),
        ("2363_identique", d[2363]["prompt"]),
    ]
    for nom, prompt in variantes:
        # 32000 : valeur du code d'Emma ; plafonnée par le contexte de Bolt pour la variante citation
        rep = appeler([{"role": "system", "content": SYS_EMMA}, {"role": "user", "content": prompt}], 32000, 0.3)
        (out / f"{nom}.prompt.txt").write_text(prompt)
        (out / f"{nom}.bolt.txt").write_text(rep["texte"])
        meta = {k: v for k, v in rep.items() if k != "texte"}
        (out / f"{nom}.bolt.meta.json").write_text(json.dumps(meta, indent=1))
        print(f"  {nom} : {meta}", flush=True)
    for i in (2363, 2368):
        (out / f"{i}.sonnet.txt").write_text(d[i]["response"])


if __name__ == "__main__":
    {"olivia": olivia, "emma": emma}[sys.argv[1]]()
