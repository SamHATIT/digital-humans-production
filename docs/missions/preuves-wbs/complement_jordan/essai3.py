"""Complément Jordan : WBS de l'essai 3 reconstruit depuis ses réponses brutes ; mode `prompt` écrit le
prompt réel de la passe Jordan (code actuel), mode `controle <jordan.txt>` réassemble l'essai 3 avec
la nouvelle sortie Jordan à la place de p1 et applique les contrôles."""
import sys, json, gzip, collections
sys.path.insert(0, '.')
from pathlib import Path
from tests.test_f1_1a_wbs_decoupe import FIXTURE
from app.services import wbs_decoupe as wd, wbs_par_destinataire as wp
from agents.roles.salesforce_solution_architect import SolutionArchitectAgent, _parse_json_content
R = Path('/root/workspace/wt-wbs-passes/docs/missions/preuves-wbs/rejeu_196_bolt/reponses')
d = json.load(gzip.open(FIXTURE)); L = {r["id"]: r for r in d["agent_deliverables"]}
def c(i):
    x = L[i]["content"]; x = json.loads(x) if isinstance(x, str) else x; return x.get("content", x)
conception, gap = c(1222), c(1224)
def lire(nom):
    f = next(R.glob(f"*_wbs_lot_{nom}.txt")); return _parse_json_content(f.read_text())
LOTS = ["1_r", "2", "3_r", "4", "5", "6", "7", "8", "9"]
parties_lots = [lire(n) for n in LOTS]
wbs_lots = wd.assembler(parties_lots)
lots, transverse = wp.separer_transverse(wd.decouper(conception, gap["gaps"]))
plan = wp.plan_passes(conception, wbs_lots)
if sys.argv[1] == "prompt":
    a = SolutionArchitectAgent()
    p = a._prompt_passe_wbs(transverse, "", conception, wp.bloc_commun(wbs_lots), wp.bloc_passe(1, len(plan), plan[0], []))
    Path(sys.argv[2]).write_text(p.replace("\n<<<DH_CACHE_BREAK>>>\n", "\n"))
    print("tâches des lots", len(wp.taches(wbs_lots)), "plafond Jordan", wp.plafond_jordan(wbs_lots),
          "phases BUILD", [e[1].split(' ')[0] for e in plan[0]["elements"]], "prompt", len(p))
else:
    brut = Path(sys.argv[2]).read_text(); brut = brut[:brut.rfind("\n[")]
    jordan = _parse_json_content(brut)
    tj = wp.taches(jordan)
    print("passe Jordan :", len(tj), "tâches ; cause_hors_passe :", wp.cause_hors_passe(jordan, "Jordan", wp.plafond_jordan(wbs_lots)))
    for t in tj:
        print(f"  {t.get('id')} | {t.get('task_type')} | phase={t.get('target_build_phase')} | deps={len(t.get('dependencies') or [])} | {t.get('name')}")
    autres = [lire(n) for n in ("p2", "p3", "p4", "p5_r", "p6", "p7")]
    wbs = wd.assembler(parties_lots + [jordan] + autres, globales_depuis=len(parties_lots))
    ts = wp.taches(wbs)
    print("WBS essai 3, passe Jordan remplacée :", len(ts), "tâches ;", dict(collections.Counter(t.get('assigned_agent') for t in ts).most_common()))
    print("  5 catégories :", wd.elements_manquants(wbs, wd.inventaire(conception)))
    print("  transverse (tel quel, tâches Jordan des lots comprises) :", wp.controle_transverse(wbs, conception))
    jl = [t for t in wp.taches(wbs_lots) if str(t.get('assigned_agent')).lower() == 'jordan']
    print("  tâches Jordan venues des lots de l'essai 3 :", [(t['id'], t.get('task_type'), t['name'][:50]) for t in jl])
    sans = {"phases": [dict(p, tasks=[t for t in p["tasks"] if t not in jl]) for p in wbs["phases"]]}
    print("  transverse (sans ces", len(jl), "tâches, que la règle des lots refuse désormais) :", wp.controle_transverse(sans, conception))
