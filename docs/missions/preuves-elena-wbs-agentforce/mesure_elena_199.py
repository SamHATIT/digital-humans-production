"""Prompts des lots d'Elena sur la 199, reconstruits hors ligne (aucun appel de modèle).

Usage : DH_ENV_FILE=.env.test python mesure_elena_199.py <dossier backend> <sortie.json> [n° de lot à écrire]
Le dossier backend désigne le code mesuré (copie de référence ou arbre de travail) ; le contexte
vient de la fixture `arvelle_ctx199.json.gz` de l'arbre de travail.
"""
import gzip, json, re, sys
from pathlib import Path

backend, sortie = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
sys.path.insert(0, str(backend))
import os; os.chdir(backend)
FIXTURE = Path(__file__).resolve().parents[3] / "backend" / "tests" / "fixtures" / "arvelle_ctx199.json.gz"
ctx = dict(json.load(gzip.open(FIXTURE, "rt", encoding="utf-8")), focus="quality_assurance")

from app.services import elena_decoupe as ed
from agents.roles.salesforce_qa_tester import QATesterAgent

prompts = []
def faux(prompt, max_tokens=0, temperature=0, execution_id=0):
    prompts.append(prompt)
    ids = re.findall(r"`([^`]+)`", prompt.split(ed.MARQUEUR_UCS, 1)[1].split(ed.MARQUEUR_FIN, 1)[0]) \
        if ed.MARQUEUR_UCS in prompt else []
    corps = ({"traceability_matrix": [{"uc_id": u, "test_case_ids": [f"T-{u}"]} for u in ids],
              "test_cases": [{"id": f"T-{u}", "uc_ref": u} for u in ids]} if ids else
             {k: [1] for k in ed.SECTIONS_SOCLE})
    return "```json\n" + json.dumps(corps) + "\n```", 1, 1, "faux", "faux"

agent = QATesterAgent()
agent._call_llm, agent._log_interaction, agent._get_rag_context = faux, (lambda **k: None), (lambda *a, **k: "")
res = agent.run({"mode": "spec", "input_content": json.dumps(ctx, ensure_ascii=False), "execution_id": 199,
                 "project_id": 139})
assert res["success"], res.get("error")
lots = sorted((p for p in prompts if ed.MARQUEUR_UCS in p), key=lambda p: int(re.search(r"BATCH (\d+)/", p).group(1)))
MARQ = "\n<<<DH_CACHE_BREAK>>>\n"
out = {"socle": len(prompts[0]), "lots": []}
for i, p in enumerate(lots, 1):
    commun = p.split(MARQ, 1)[0] if MARQ in p else ""
    m = re.search(r'"design_details":(\{.*?\}),"index"', p)
    details = json.loads(m.group(1)) if m else {}
    out["lots"].append({"lot": i, "ucs": re.findall(r"`(UC-[^`]+)`", p.split(ed.MARQUEUR_UCS, 1)[1]),
                        "caracteres": len(p), "commun": len(commun),
                        "details": {k: [e.get("api_name") or e.get("name") for e in v] for k, v in details.items()},
                        "details_caracteres": len(json.dumps(details, ensure_ascii=False, separators=(",", ":"))) if m else 0})
if len(sys.argv) > 3:
    n = int(sys.argv[3])
    sortie.with_name(f"{sortie.stem}_lot{n}.txt").write_text(lots[n - 1])
sortie.write_text(json.dumps(out, ensure_ascii=False, indent=1))
print(f"socle {out['socle']} ; lots : " + " ".join(str(l["caracteres"]) for l in out["lots"]))
