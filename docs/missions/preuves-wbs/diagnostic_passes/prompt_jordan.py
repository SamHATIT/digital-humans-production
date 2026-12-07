import sys, json, gzip
sys.path.insert(0, '.')
from tests.test_f1_1a_wbs_decoupe import FIXTURE
from app.services import wbs_decoupe as wd, wbs_par_destinataire as wp
from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
d = json.load(gzip.open(FIXTURE)); L = {r["id"]: r for r in d["agent_deliverables"]}
def c(i):
    x = L[i]["content"]; x = json.loads(x) if isinstance(x, str) else x; return x.get("content", x)
conception, gap = c(1222), c(1224)
g2 = json.load(open('/root/workspace/wt-wbs-passes/docs/missions/preuves-g/g2_rejeu_wbs/wbs_resultat.json'))['content']
wbs_lots = {"phases": g2["phases"][:25]}
lots, transverse = wp.separer_transverse(wd.decouper(conception, gap["gaps"]))
plan = wp.plan_passes(conception, wbs_lots)
a = SolutionArchitectAgent()
k = int(sys.argv[1]) if len(sys.argv) > 1 else 1
deja = []
if len(sys.argv) > 2:
    s = open(sys.argv[2]).read(); s = s[:s.rfind("\n[")]
    ja = json.loads(s); deja = [dict(t, id=f"TASK-{200+i:03d}") for i, t in enumerate(t for p in ja["phases"] for t in p["tasks"])]
p = a._prompt_passe_wbs(transverse, "", conception, wp.bloc_commun(wbs_lots), wp.bloc_passe(k, len(plan), plan[k-1], deja))
open(f'/tmp/wbsp/diag/prompt_{k}.txt', 'w').write(p.replace("\n<<<DH_CACHE_BREAK>>>\n", "\n"))
print(len(p), plan[k-1]['destinataire'], [e[1][:60] for e in plan[k-1]['elements']])
