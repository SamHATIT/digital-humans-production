"""Lot C — durée prévue de la spec d'Elena sur 198 (95 UC → 10 lots), en série et en parallèle.

Simulation accélérée : le vrai QATesterAgent tourne avec un faux `_call_llm` qui dort
socle = 283 s / ECHELLE et lot = 265 s / ECHELLE (durées mesurées sur 198 par Claude : socle ≈ 283 s,
lots 230-300 s). La durée mesurée × ECHELLE est la durée prévue. Aucun appel LLM.
usage (depuis backend/) : python ../docs/missions/preuves-correctifs-vauclerc/c_duree_elena_198.py"""
import json, os, sys, time
sys.path.insert(0, ".")
ECHELLE = 100
from app.services import elena_decoupe as ed
from agents.roles.salesforce_qa_tester import QATesterAgent
from app.services.llm_router_service import get_llm_router
get_llm_router().get_max_tokens_for_agent = lambda *a, **k: 1000

def faux(prompt, *a, **k):
    if ed.MARQUEUR_UCS not in prompt:
        time.sleep(283 / ECHELLE)
        return json.dumps({s: {} for s in ed.SECTIONS_SOCLE}), 1, 1, "f", "f"
    time.sleep(265 / ECHELLE)
    bloc = prompt.split(ed.MARQUEUR_UCS, 1)[1].split(ed.MARQUEUR_FIN, 1)[0]
    ids = [l.split("`")[1] for l in bloc.splitlines() if l.startswith("- `")]
    return json.dumps({"traceability_matrix": [{"uc_id": i} for i in ids],
                       "test_cases": [{"id": f"TC-{i}", "uc_ref": i} for i in ids]}), 1, 1, "f", "f"

ucs = [{"id": f"UC-{i:03d}-01", "title": "x", "acceptance_criteria": ["a"]} for i in range(1, 96)]
ctx = {"project": {}, "architecture": {"data_model": {}}, "use_cases": ucs, "gaps": [], "wbs": {}, "focus": "quality_assurance"}
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2 as S
for conc in ("1", "3"):
    os.environ["DH_ELENA_LOTS_CONCURRENCE"] = conc
    a = QATesterAgent(); a._call_llm = faux; a._get_rag_context = lambda *x, **y: ""; a._log_interaction = lambda *x, **y: None
    t = time.monotonic()
    r = a.run({"mode": "spec", "input_content": json.dumps(ctx), "execution_id": 0, "project_id": 0})
    d = (time.monotonic() - t) * ECHELLE
    print(f"lots à la fois = {conc} : {r['metadata']['appels']} appels, durée prévue ≈ {d:,.0f} s "
          f"({d / 60:.0f} min) ; enveloppe calculée = {S._delai_enveloppe('qa', 'spec', ctx)} s ; "
          f"ancienne enveloppe = 1200 s")
