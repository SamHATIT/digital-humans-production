"""Contrôle F1 : sections d'un livrable d'expert à 0 / vides. Usage : python sections_expert.py expert_X.json"""
import json, re, sys
e = json.load(open(sys.argv[1]))
c = e.get("content"); c = json.loads(c) if isinstance(c, str) else c
md = c.get("raw_markdown") if isinstance(c, dict) and "raw_markdown" in c else json.dumps(c)
blocs = re.findall(r"```(?:json)?\s*(.*?)```", md, re.S) or [md]
doc = None
for b in sorted(blocs, key=len, reverse=True):
    try: doc = json.loads(b); break
    except Exception: pass
if doc is None:
    i, j = md.find("{"), md.rfind("}")
    try: doc = json.loads(md[i:j+1])
    except Exception as ex: print("JSON NON ANALYSABLE :", ex); sys.exit(2)
vides = []
def walk(o, p):
    if isinstance(o, dict):
        if not o: vides.append((p, "{}"))
        for k, v in o.items(): walk(v, f"{p}.{k}")
    elif isinstance(o, list):
        if not o: vides.append((p, "[]"))
        for n, v in enumerate(o): walk(v, f"{p}[{n}]")
    elif o in (0, "0", "") and not isinstance(o, bool):
        vides.append((p, repr(o)))
walk(doc, "$")
print("sections de premier niveau :", len(doc) if isinstance(doc, dict) else type(doc).__name__)
if isinstance(doc, dict):
    for k, v in doc.items():
        n = len(v) if isinstance(v, (list, dict, str)) else v
        print(f"  {k:40s} {type(v).__name__:6s} {n}")
print("valeurs vides ou à 0 :", len(vides))
for p, v in vides[:40]: print("  ", p, v)
