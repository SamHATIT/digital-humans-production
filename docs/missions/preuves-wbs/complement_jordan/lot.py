import sys, json, gzip
sys.path.insert(0, '.')
from pathlib import Path
from tests.test_f1_1a_wbs_decoupe import FIXTURE
from app.services import wbs_decoupe as wd, wbs_par_destinataire as wp
from agents.roles.salesforce_solution_architect import SolutionArchitectAgent, _parse_json_content
d = json.load(gzip.open(FIXTURE)); L = {r["id"]: r for r in d["agent_deliverables"]}
def c(i):
    x = L[i]["content"]; x = json.loads(x) if isinstance(x, str) else x; return x.get("content", x)
conception, gap = c(1222), c(1224)
lots, _ = wp.separer_transverse(wd.decouper(conception, gap["gaps"]))
k = int(sys.argv[2])
if sys.argv[1] == "prompt":
    p = SolutionArchitectAgent()._prompt_lot_wbs(lots[k-1], "", conception, wd.bloc_lot(k, len(lots), lots[k-1]))
    Path(sys.argv[3]).write_text(p); print(k, lots[k-1]["titre"], len(p))
else:
    brut = Path(sys.argv[3]).read_text(); brut = brut[:brut.rfind("\n[")]
    part = _parse_json_content(brut)
    print(f"lot {k} : cause illisible = {wd.cause_illisible(part)} ; tâches = {len(wp.taches(part)) if isinstance(part, dict) else '?'} ; "
          f"cause Jordan = {wp.cause_jordan_dans_lot(part)}")
