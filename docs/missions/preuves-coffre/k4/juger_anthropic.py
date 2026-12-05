"""K4 — même jugement à l'aveugle par Sonnet et Opus. PRÉPARÉ, NON LANCÉ (mission coffre, 04/12/2026).

À lancer par Sam le 05/12 s'il le souhaite :

    cd /root/workspace/wt-ui-adaptative/backend
    /root/workspace/digital-humans-production/backend/venv/bin/python \
        ../docs/missions/preuves-coffre/k4/juger_anthropic.py --lancer

Sans `--lancer`, le script ne fait qu'estimer le nombre d'appels et le coût (aucun appel réseau).
Mêmes paires et même ordre A/B que le jugement Inkling (`comparer_k4.paires()`, graine 20261204),
même consigne (`JUGE`, reprise du 02/12). Modèles : ceux du 02/12. Prix par million de jetons
(entrée, sortie) : ceux du script du 02/12 — à revérifier avant lancement.
Sortie : jugement_anthropic_k4.json (reprise possible), puis résumé à l'écran.
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ICI = Path(__file__).parent
sys.path.insert(0, str(ICI))
from comparer_k4 import lire_verdict, paires, traduire  # noqa: E402

MODELES = {"sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}
PRIX = {"sonnet": (3, 15), "opus": (5, 25)}
SORTIE = ICI / "jugement_anthropic_k4.json"


def juger(cle_api, nom, prompt):
    r = httpx.post("https://api.anthropic.com/v1/messages", headers={
        "x-api-key": cle_api, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": MODELES[nom], "max_tokens": 1200, "messages": [{"role": "user", "content": prompt}]},
        timeout=300)
    r.raise_for_status()
    d = r.json()
    texte = "".join(b.get("text", "") for b in d["content"])
    u = d.get("usage", {})
    cout = (u.get("input_tokens", 0) * PRIX[nom][0] + u.get("output_tokens", 0) * PRIX[nom][1]) / 1e6
    return lire_verdict(texte), cout


def main():
    ps = paires()
    jetons_in = sum(len(p["prompt"]) for p in ps) / 4
    print(f"{len(ps)} paires x {len(MODELES)} juges = {len(ps) * len(MODELES)} appels ; "
          f"~{jetons_in:,.0f} jetons d'entrée par juge (estimation 4 car./jeton)")
    for nom, (pe, ps_) in PRIX.items():
        print(f"  {nom} : ~{(jetons_in * pe + len(ps) * 400 * ps_) / 1e6:.2f} $ estimés")
    if "--lancer" not in sys.argv:
        print("Aucun appel : ajouter --lancer pour juger.")
        return
    from dotenv import dotenv_values
    cle_api = os.environ.get("ANTHROPIC_API_KEY") or dotenv_values(
        "/root/workspace/wt-ui-adaptative/backend/.env").get("ANTHROPIC_API_KEY")
    if not cle_api:
        raise SystemExit("ANTHROPIC_API_KEY absente : arrêt (pas de repli).")
    res = json.loads(SORTIE.read_text()) if SORTIE.exists() else {}

    def faire(p):
        ligne = res.get(p["cle"], {})
        for nom in MODELES:
            if "prefere" in ligne.get(nom, {}):
                continue
            try:
                v, cout = juger(cle_api, nom, p["prompt"])
                ligne[nom] = dict(traduire(v, p["A"]), cout=cout)
            except Exception as e:  # noqa: BLE001
                ligne[nom] = {"erreur": f"{type(e).__name__}: {e}"}
            time.sleep(0.5)
        return p["cle"], ligne

    with ThreadPoolExecutor(4) as ex:
        for cle, ligne in ex.map(faire, ps):
            res[cle] = ligne
            SORTIE.write_text(json.dumps(res, ensure_ascii=False, indent=1))
            print(cle, {n: ligne.get(n, {}).get("prefere") for n in MODELES}, flush=True)
    for nom in MODELES:
        ok = [x[nom] for x in res.values() if "prefere" in x.get(nom, {})]
        c = {k: sum(1 for x in ok if x["prefere"] == k) for k in ("coffre", "rag", "egalite")}
        print(nom, c, f"coût {sum(x.get('cout', 0) for x in ok):.2f} $")


if __name__ == "__main__":
    main()
