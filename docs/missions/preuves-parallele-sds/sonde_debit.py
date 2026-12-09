import json, time, sys, urllib.request, concurrent.futures as cf
URL="http://127.0.0.1:18085/v1/chat/completions"
def appel(i, n=400):
    corps={"model":"inkling2-mini","messages":[{"role":"user","content":f"Écris une liste numérotée de {60} idées de noms de champs Salesforce pour un objet Commande (variante {i}). Pas d'introduction."}],"max_tokens":n,"temperature":0.4,"chat_template_kwargs":{"enable_thinking":False}}
    t=time.time(); r=json.load(urllib.request.urlopen(urllib.request.Request(URL,json.dumps(corps).encode(),{"Content-Type":"application/json"}),timeout=900))
    return time.time()-t, r["usage"]["completion_tokens"]
for k in map(int, sys.argv[1:]):
    t=time.time()
    with cf.ThreadPoolExecutor(k) as p: res=list(p.map(appel, range(k)))
    d=time.time()-t; tok=sum(x[1] for x in res)
    print(f"{k} flux : {d:.1f} s mur, {tok} jetons, {tok/d:.1f} jetons/s agrégés, par flux {[round(x[1]/x[0],1) for x in res]}", flush=True)
