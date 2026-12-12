import json,sys,time,urllib.request
Q="Un client Salesforce veut suivre les garanties de chaudières installées par des installateurs partenaires. Propose un modèle de données (objets, relations clés) en 8 lignes maximum."
def go(lbl, extra):
    c={"model":"qwen4-35b-a3b","messages":[{"role":"user","content":Q}],"max_tokens":6000,"temperature":0.4,**extra}
    t=time.time(); r=json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:18085/v1/chat/completions",json.dumps(c).encode(),{"Content-Type":"application/json"}),timeout=900))
    m=r["choices"][0]["message"]; refl=m.get("reasoning_content") or m.get("reasoning") or ""
    print(f"{lbl:38s} {time.time()-t:6.1f} s  sortie {r['usage']['completion_tokens']:5d} j  réflexion {len(refl):6d} car  contenu {len(m.get('content') or ''):5d} car  fin {r['choices'][0]['finish_reason']}  clés msg {sorted(k for k,v in m.items() if v)}", flush=True)





go("haut niveau reasoning_effort=high", {"reasoning_effort":"high"})
go("défaut serveur (2e fois)", {})
