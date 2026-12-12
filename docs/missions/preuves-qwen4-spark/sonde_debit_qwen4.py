"""Sonde de débit, comme preuves-parallele-sds/sonde_debit.py (09/12, Inkling) : même prompt, 400 jetons de sortie,
température 0,4, k flux simultanés. Cible : qwen4-35b-a3b sur 18085. Mode (1er argument) :
  off     : réflexion coupée par chat_template_kwargs {"reasoning_effort": "off"} (équivalent enable_thinking=False)
  defaut  : aucun réglage envoyé (niveau par défaut du serveur, celui que voit le routeur)
  <niveau>: chat_template_kwargs {"reasoning_effort": <niveau>}
Usage : python sonde_debit_qwen4.py <mode> 1 4 8
Affiche aussi, par appel, les jetons de réflexion (caractères de reasoning) et le finish_reason."""
import json, time, sys, urllib.request, concurrent.futures as cf
URL = "http://127.0.0.1:18085/v1/chat/completions"
MODE = sys.argv[1]
def appel(i, n=400):
    corps = {"model": "qwen4-35b-a3b", "messages": [{"role": "user", "content": f"Écris une liste numérotée de {60} idées de noms de champs Salesforce pour un objet Commande (variante {i}). Pas d'introduction."}], "max_tokens": n, "temperature": 0.4}
    if MODE != "defaut":
        corps["chat_template_kwargs"] = {"reasoning_effort": MODE}
    t = time.time(); r = json.load(urllib.request.urlopen(urllib.request.Request(URL, json.dumps(corps).encode(), {"Content-Type": "application/json"}), timeout=900))
    m = r["choices"][0]["message"]; refl = m.get("reasoning_content") or m.get("reasoning") or ""
    return time.time() - t, r["usage"]["completion_tokens"], len(refl), len(m.get("content") or ""), r["choices"][0]["finish_reason"], (r["usage"].get("completion_tokens_details") or {})
for k in map(int, sys.argv[2:]):
    t = time.time()
    with cf.ThreadPoolExecutor(k) as p: res = list(p.map(appel, range(k)))
    d = time.time() - t; tok = sum(x[1] for x in res)
    print(f"[{MODE}] {k} flux : {d:.1f} s mur, {tok} jetons, {tok/d:.1f} jetons/s agrégés, par flux {[round(x[1]/x[0],1) for x in res]}"
          f" ; réflexion (car.) {[x[2] for x in res]} ; contenu (car.) {[x[3] for x in res]} ; fin {[x[4] for x in res]} ; détails {res[0][5]}", flush=True)
