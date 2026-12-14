"""Mission Elena / WBS Agentforce (14/12/2026) — extraction hors ligne du contexte de la 199.

Lecture seule de `dh_ui_correctifs` (PGOPTIONS default_transaction_read_only=on) :
- projet 139 (champs que l'orchestrateur met dans `common_context["project"]`) ;
- UC d'Olivia (`deliverable_items`, agent ba, use_case, parse_success, ordre des id), avec le
  complément `parent_br` de `_get_use_cases` (correctifs Arvelle, point 7) ;
- conception révisée 1262 (`architect_solution_design`).
Écrit `backend/tests/fixtures/arvelle_ctx199.json.gz`. Usage : python3 extraire_199.py
"""
import gzip, json, os, re, subprocess, sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[3]
SORTIE = RACINE / "backend" / "tests" / "fixtures" / "arvelle_ctx199.json.gz"


def psql(sql: str) -> str:
    env = dict(os.environ, PGOPTIONS="-c default_transaction_read_only=on")
    return subprocess.run(["sudo", "-E", "-u", "postgres", "psql", "-d", "dh_ui_correctifs", "-Atc", sql],
                          check=True, capture_output=True, text=True, env=env).stdout


def br_coherent(item_id, parent_ref):   # copie de PMOrchestratorServiceV2.br_coherent
    m = re.match(r"^UC-(\d+)-", str(item_id or ""))
    return parent_ref if m and parent_ref == f"BR-{m.group(1)}" else None


def main():
    assert psql("show default_transaction_read_only").strip() == "on"
    projet = json.loads(psql(
        "select json_build_object('name', name, 'description', coalesce(description, ''), "
        "'requirements', coalesce(nullif(business_requirements, ''), requirements_text, ''), "
        "'product', salesforce_product, 'compliance', coalesce(compliance_requirements, '')) "
        "from projects where id = (select project_id from executions where id = 199)"))
    ucs = []
    for ligne in psql("select json_build_object('id', item_id, 'parent', parent_ref, 'c', content_parsed) "
                      "from deliverable_items where execution_id = 199 and agent_id = 'ba' and "
                      "item_type = 'use_case' and parse_success order by id").splitlines():
        r = json.loads(ligne)
        uc = r["c"]
        if isinstance(uc, dict) and not uc.get("parent_br"):
            br = br_coherent(uc.get("id") or r["id"], r["parent"])
            if br:
                uc = dict(uc, parent_br=br)
        ucs.append(uc)
    archi = json.loads(psql("select content from agent_deliverables where id = 1262"))["content"]
    ctx = {"project": projet, "architecture": archi, "use_cases": ucs}
    with gzip.open(SORTIE, "wt", encoding="utf-8") as f:
        json.dump(ctx, f, ensure_ascii=False)
    print(f"{SORTIE.name} : {len(ucs)} UC, conception {len(json.dumps(archi, ensure_ascii=False))} car., "
          f"{SORTIE.stat().st_size} octets")


if __name__ == "__main__":
    sys.exit(main())
