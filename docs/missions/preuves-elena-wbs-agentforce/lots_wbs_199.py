"""Lots du WBS sur la conception 1262 (199), hors ligne : wbs_decoupe pur, aucun appel.

Usage : python lots_wbs_199.py <dossier backend> <sortie.json>
Écrit : lots (groupe, titre, éléments, sections du contexte), inventaire, et l'empreinte des lots
de la même conception SANS `agentforce_agents` ni `prompt_templates` (contrôle négatif).
"""
import copy, gzip, hashlib, json, sys
from pathlib import Path

backend, sortie = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
sys.path.insert(0, str(backend))
from app.services import wbs_decoupe as wd  # noqa: E402

FIXTURE = Path(__file__).resolve().parents[3] / "backend" / "tests" / "fixtures" / "arvelle_ctx199.json.gz"
conception = json.load(gzip.open(FIXTURE, "rt", encoding="utf-8"))["architecture"]


def resume(lots):
    return [{"groupe": l["groupe"], "titre": l["titre"], "elements": [f"{c}:{n}" for c, n in l["elements"]],
             "contexte": {k: (sorted(v) if isinstance(v, dict) else None) for k, v in l["contexte"].items()}}
            for l in lots]


def empreinte(lots):
    return hashlib.sha256(json.dumps(lots, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]


sans = copy.deepcopy(conception)
for cle in ("agentforce_agents", "prompt_templates"):
    sans["automation_design"].pop(cle)
lots = wd.decouper(conception, [])
out = {"lots": resume(lots), "inventaire": wd.inventaire(conception),
       "empreinte_sans_agentforce": empreinte(wd.decouper(sans, [])),
       "inventaire_sans_agentforce": wd.inventaire(sans)}
sortie.write_text(json.dumps(out, ensure_ascii=False, indent=1))
print(" ".join(l["groupe"] for l in lots))
print({c: len(v) for c, v in out["inventaire"].items()}, "empreinte sans Agentforce", out["empreinte_sans_agentforce"])
