"""Contexte commun des experts (phase 4) reconstitué hors ligne, comme `_execute_from_phase4` le bâtit.

Source : exécution 196 réelle (tests/fixtures/f1_exec196.json.gz, extraction en lecture seule de
dh_ui_db) ; WBS au format actuel « par destinataire » du rejeu de 196 sur Bolt
(docs/missions/preuves-wbs/rejeu_196_bolt/wbs_resultat.json, 345 tâches). L'exécution 198 n'a pas
pu être relue (accès à dh_ui_db refusé à la session de nuit) : 196 en est la doublure.

`agrandir(ctx, n_uc)` duplique les UC (identifiants suffixés) pour approcher la taille de 198
(95 UC) : sert aux contrôles de non-coupure, pas aux chiffres de coût."""
import copy, gzip, json
from pathlib import Path
RACINE = Path(__file__).resolve().parents[3]

def contexte_196():
    d = json.load(gzip.open(RACINE / "backend/tests/fixtures/f1_exec196.json.gz"))
    R = {r["id"]: r for r in d["agent_deliverables"]}
    def get(i):
        c = R[i]["content"]; c = json.loads(c) if isinstance(c, str) else c
        return c.get("content", c)
    ucs = [i["content_parsed"] for i in sorted(d["deliverable_items"], key=lambda i: i["id"])
           if i.get("item_type") == "use_case" and i.get("parse_success")]
    p = d["projects"][0]
    wbs = json.load(open(RACINE / "docs/missions/preuves-wbs/rejeu_196_bolt/wbs_resultat.json"))["content"]
    return {
        "project": {"name": p["name"], "description": p.get("description") or "",
                    "requirements": p.get("business_requirements") or p.get("requirements_text") or "",
                    "product": p.get("salesforce_product"), "compliance": p.get("compliance_requirements") or ""},
        "architecture": get(1222),
        "use_cases": ucs,
        "gaps": get(1224)["gaps"],
        "wbs": wbs,
        "uc_digest": get(1215),
        "gap_analysis": {k: v for k, v in get(1224).items() if k != "gaps"},
    }

def agrandir(ctx, n_uc):
    ctx = copy.deepcopy(ctx); base = list(ctx["use_cases"]); i = 0
    while len(ctx["use_cases"]) < n_uc:
        u = copy.deepcopy(base[i % len(base)]); u["id"] = f"{u.get('id')}-X{i // len(base) + 1}"
        ctx["use_cases"].append(u); i += 1
    return ctx

def contexte_198():
    """Exécution 198 réelle (Vauclerc, 95 UC, 86 écarts, 356 tâches) : contexte commun extrait en
    lecture seule de dh_ui_db par Claude le 08/12 (sans secret), même forme que `contexte_196()`."""
    return json.load(gzip.open(RACINE / "backend/tests/fixtures/vauclerc_ctx198.json.gz"))

FOCUS = {"data": "data_migration", "trainer": "training_adoption",
         "qa": "quality_assurance", "devops": "deployment_cicd"}
