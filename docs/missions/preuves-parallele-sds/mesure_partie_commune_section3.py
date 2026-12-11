"""Correctifs du 11/12/2026 (A) — taille de la partie commune de la section 3 d'Emma sur 198.

Lecture seule de `dh_ui_parallele` (projet 138, BR de l'exécution 198). Construit le contexte
avec le CODE de l'orchestrateur (`_contexte_projet_section3`, base remplacée par un faux qui rend
les BR lus) et rend les prompts avec le CODE de `generate_uc_section_batched` (faux
`generate_llm_response_async` qui capture). Aucun appel LLM.

Jetons : estimés (aucun appel de comptage, interdit par la fiche) avec deux ratios mesurés sur 198 :
- 2,27-2,36 car./jeton : prompts `sds_uc_batch_*` de 198 (JSON des UC, `llm_interactions`) ;
- 3,0-4,0 car./jeton : borne haute prudente pour de la prose française/anglaise.
La partie mise en cache par Anthropic = système (bloc `system`) + texte avant le marqueur.
Usage : python mesure_partie_commune_section3.py   (depuis backend/, DH_ENV_FILE=.env.test)
"""
import asyncio
import json
import subprocess
import sys
from types import SimpleNamespace


def psql(sql: str) -> str:
    return subprocess.run(["sudo", "-u", "postgres", "psql", "-d", "dh_ui_parallele", "-tA",
                           "-c", "SET default_transaction_read_only=on;", "-c", sql],
                          check=True, capture_output=True, text=True).stdout.split("\n", 1)[1].strip()


projet = json.loads(psql("SELECT row_to_json(t) FROM (SELECT p.name, p.description, p.salesforce_product, "
                         "p.project_type FROM executions e JOIN projects p ON p.id=e.project_id "
                         "WHERE e.id=198) t;"))
brs = json.loads(psql("SELECT coalesce(json_agg(t ORDER BY t.id), '[]') FROM (SELECT id, category, requirement "
                      "FROM business_requirements WHERE execution_id=198) t;"))
n_uc = int(psql("SELECT count(*) FROM deliverable_items WHERE execution_id=198 AND item_type='use_case';") or 0)

sys.path.insert(0, ".")
from app.services import llm_service, sds_section_writer  # noqa: E402
from app.services.llm_router_service import MARQUEUR_CACHE  # noqa: E402
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2  # noqa: E402


class _Requete:
    def filter(self, *a):
        return self

    def order_by(self, *a):
        return self

    def all(self):
        return [SimpleNamespace(**b) for b in brs]


service = PMOrchestratorServiceV2.__new__(PMOrchestratorServiceV2)
service.db = SimpleNamespace(query=lambda *a: _Requete())
contexte = service._contexte_projet_section3(SimpleNamespace(**projet), 198)

prompts, systemes = [], []


async def faux(**kw):
    prompts.append(kw["prompt"])
    systemes.append(kw["system_prompt"])
    return {"success": True, "content": "x", "tokens_used": 0, "stop_reason": "end_turn"}


llm_service.generate_llm_response_async = faux
sds_section_writer.log_llm_interaction = None
ucs = [{"id": f"UC-{i}"} for i in range(max(n_uc, 41))]
asyncio.run(sds_section_writer.generate_uc_section_batched(ucs, project_name=projet["name"],
                                                           project_context=contexte))
commun = prompts[0].partition(MARQUEUR_CACHE)[0]
assert all(p.partition(MARQUEUR_CACHE)[0] == commun for p in prompts), "partie commune différente"
car = len(systemes[0]) + len(commun)
print(f"projet : {projet['name']} ; description {len(projet['description'] or '')} car. ; "
      f"{len(brs)} BR ; {n_uc} UC en base ; {len(prompts)} lots rendus")
print(f"marqueur dans chaque lot : {all(p.count(MARQUEUR_CACHE) == 1 for p in prompts)}")
print(f"système : {len(systemes[0])} car. ; avant le marqueur : {len(commun)} car. ; total en cache : {car} car.")
for ratio in (2.27, 2.36, 3.0, 4.0):
    print(f"  à {ratio} car./jeton : ~{round(car / ratio)} jetons (minimum de mise en cache : 512)")
print("--- partie avant le marqueur ---")
print(commun)
