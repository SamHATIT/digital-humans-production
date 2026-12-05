import gzip,json,sys
sys.path.insert(0,'.')
from app.services import entree_bornee as eb
d=json.load(gzip.open('tests/fixtures/f1_exec196.json.gz'))
R={r['id']:r for r in d['agent_deliverables']}
def get(i):
    c=R[i]['content']; c=json.loads(c) if isinstance(c,str) else c; return c.get('content',c)
ucs=[i['content_parsed'] for i in sorted(d['deliverable_items'],key=lambda i:i['id']) if i.get('item_type')=='use_case' and i.get('parse_success')]
p=d['projects'][0]
ctx={"project":{"name":p['name'],"description":p.get('description') or "","requirements":p.get('business_requirements') or "","product":"","compliance":""},
 "architecture":get(1222),"use_cases":ucs,"gaps":get(1224)['gaps'],"wbs":get(1225)}
J=lambda o: len(json.dumps(o,ensure_ascii=False,separators=(',',':')))
print("contexte complet (indent=2, comme avant) :", len(json.dumps(dict(ctx,use_cases=ucs[:15]),indent=2,ensure_ascii=False)), "car. ; transmis avant : 25000")
for f in eb.SECTIONS_EXPERT:
    parts,notes=eb.parties_expert(ctx,f)
    print(f, {k:J(v) for k,v in parts.items()}, 'total',J({"_input_notes":notes,**parts}))
