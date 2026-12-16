import json,sys
sys.path.insert(0,'.')
from app.services import wbs_decoupe as wd
from agents.roles.salesforce_solution_architect import _parse_json_content
R='/tmp/wbsrep/r200/'
d=json.load(open(R+'deliv_1276.txt'))['content']
inv=wd.inventaire(d)
print({k:len(v) for k,v in inv.items()})
print('apex:',inv['apex'])
for n in ['ErpStockClient','SyncStockErpQueueable','SyncStockErpService','JournalSynchroService']:
    print(n, n in inv['apex'])
parts=[]
for i,id_ in enumerate([2648,2651,2647,2650,2646,2645,2649],1):
    p=_parse_json_content(open(R+f'resp_{id_}.txt').read())
    print(id_, wd.cause_illisible(p), len(wd._texte_taches(p)) if isinstance(p,dict) else None)
    parts.append(p)
w=wd.assembler(parts)
print('manque lots:', wd.elements_manquants(w,inv))
for id_ in (2652,2653):
    p=_parse_json_content(open(R+f'resp_{id_}.txt').read())
    print(id_, wd.cause_illisible(p), wd.elements_manquants(wd.assembler(parts+[p]),inv) if isinstance(p,dict) else None)
