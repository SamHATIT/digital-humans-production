"""Mission WBS reprise (16/12/2026) — construction de tests/fixtures/wbs_exec200.json.gz et preuve que
la fixture est l entrée réelle du WBS de l exécution 200 : avec le code d avant (67b0b6c), les 7 prompts de
lots et le prompt du complément régénérés sont identiques à l octet aux prompts de llm_interactions.

Extraction (lecture seule) :
  export PGOPTIONS="-c default_transaction_read_only=on"
  for id in 2645..2653: psql -d dh_ui_db -At -c "select response|prompt from llm_interactions where id=$id"
  for id in 1276 1278: psql -d dh_ui_db -At -c "select content from agent_deliverables where id=$id"
Sortie constatée le 16/12/2026 (code 67b0b6c) :
  lots 7 [(1, True, 72318, 72318), (2, True, 66490, 66490), (3, True, 29313, 29313), (4, True, 49604, 49604),
          (5, True, 47446, 47446), (6, True, 30791, 30791), (7, True, 50981, 50981)]
  complement egal True
"""
import json,gzip,sys,hashlib
sys.path.insert(0,'.')
from app.services import wbs_decoupe as wd, wbs_par_destinataire as wp
from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
R='/tmp/wbsrep/r200/'
arch=json.load(open(R+'deliv_1276.txt'))['content']
gap=json.load(open(R+'deliv_1278.txt'))['content']
ids={'2645':'lot_6','2646':'lot_5','2647':'lot_3','2648':'lot_1','2649':'lot_7','2650':'lot_4','2651':'lot_2','2652':'complement','2653':'complement_r'}
rep={v:open(R+f'resp_{k}.txt').read().rstrip('\n') for k,v in ids.items()}
pr={v:open(R+f'prompt_{k}.txt').read().rstrip('\n') for k,v in ids.items()}
gaps=gap.get('gaps',[])
lots,tr=wp.separer_transverse(wd.decouper(arch,gaps))
a=SolutionArchitectAgent()
eq=[]
for i,lot in enumerate(lots,1):
    p=a._prompt_lot_wbs(lot,"",arch,wd.bloc_lot(i,len(lots),lot))
    eq.append((i,p==pr[f'lot_{i}'],len(p),len(pr[f'lot_{i}'])))
print('lots',len(lots),eq)
inv=wd.inventaire(arch)
lc=wd.lot_complement(arch,gaps,{'apex':[inv['apex'][9]]})
p=a._prompt_lot_wbs(lc,"",arch,wd.bloc_complement(lc))
print('complement egal', p==pr['complement'])
out={"source":"dh_ui_db, exécution 200 (projet 140, Cycles Fontanel), extrait le 16/12/2026 en lecture seule",
     "architecture":arch,"gaps":gap,"constraints":"",
     "reponses":rep,
     "llm_interactions":{v:int(k) for k,v in ids.items()},
     "empreintes_prompts":{v:hashlib.sha256(pr[v].encode()).hexdigest()[:16] for v in pr}}
with gzip.open('tests/fixtures/wbs_exec200.json.gz','wt',encoding='utf-8') as f: json.dump(out,f,ensure_ascii=False)
