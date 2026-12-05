# Cartographie des appelants (règle 5) — mission F1, 05/12/2026

Établie avant de concevoir, sur `6760703`. La première passe vient d'un agent d'exploration qui n'a fait
que **lire** le code ; je n'ai repris ici que ce que j'ai **revérifié** moi-même (lecture ou exécution),
avec le moyen de vérification. Ce qui n'a pas été revérifié est marqué « lu par l'agent, non revérifié ».

## 1. Lectures de `agent_deliverables` par type (F1.3)

| Site | Lecture avant F1 | Revérifié par | Après F1 |
|---|---|---|---|
| `tools/lib/collect_sds.py::collect_solution_design` (SDS : rédaction d'Emma, aperçu `/sds-html`, versions) | `= 'architect_solution_design'`, `LIMIT 1` sans ordre → **conception d'avant révision** | test rouge `test_sds_196_reconstruit_sur_la_conception_revisee` (« (26) » absent) | `version_en_vigueur.choisir_conception_en_vigueur` |
| `collect_sds.py::collect_coverage` | `= 'research_analyst_coverage_report'`, `LIMIT 1` sans ordre (l'exécution 196 en a deux : 1218 et 1223) | lecture | règle « couverture en vigueur » (dernier) |
| WBS dans le SDS | **aucun collecteur** (12 sections) | test rouge `test_sds_196_contient_le_wbs` (23 tâches absentes) | `collect_wbs` + section 13 |
| `contexte_projet_chat.py::_conception` (chat de Marcus) | `== architect_solution_design` | test rouge (`Parametre_SLA__mdt` absent de la ligne des objets) | règle |
| `document_generator.py::get_deliverables_from_db` (.docx de secours) | type exact, dernière ligne itérée sans ordre | test rouge (9 objets au lieu de 11) | règle |
| `pm_orchestrator_service_v2.py::_load_existing_artifacts` (reprises phase 4/5, CR, `decide_sds_experts`) | sous-chaîne `"solution_design" in type`, **dernière ligne itérée**, `.all()` sans ordre → un `_patch_` pouvait devenir ARCHITECTURE | test rouge (rev2_patch pris au lieu de rev1) | règle (ARCHITECTURE, COVERAGE, WBS) |
| `prepare_build_phase` (BUILD) | `== "architect_wbs"`, `.first()` sans ordre | test de source rouge | `wbs_en_vigueur` |
| Passage en mémoire dans `execute_workflow` (gap 3.4, WBS 3.5, experts phase 4) | `results["artifacts"]["ARCHITECTURE"]`, remplacé à la révision → **déjà la révisée** | lecture (l. 1577, 1659, 1782, 1813, 3840) | inchangé |
| Emma `write_sds` | ignore `input_data`, appelle `build_sds(execution_id)` | lecture (`salesforce_research_analyst.py` ~l. 832) | corrigé via `collect_sds` |

Lu par l'agent, non revérifié : `deliverable_service.get_by_type` (`.first()` sans ordre, route
`/executions/{id}/types/{type}`) ; `sophie_chat_service` (résume toutes les révisions) ; portes qualité
sur des types hérités. Non modifiés (hors du chemin SDS → BUILD de la fiche) — à reprendre si besoin.

Défaut trouvé en passant, **non corrigé** (hors périmètre) : `execute_targeted_regeneration` appelle
`self._generate_word_sds`, qui n'existe pas (lu par l'agent, confirmé par `grep -n "_generate_word_sds"`).

## 2. Entrées coupées avant un prompt (F1.2) — mesures à la section F1.2 du rapport

| Site | Coupe | Le prompt le dit ? |
|---|---|---|
| `salesforce_qa_tester.py` (Elena spec) | `input_content[:25000]` (tout le contexte JSON) | non |
| `salesforce_devops.py` (Jordan spec) | `input_content[:25000]` | non |
| `salesforce_data_migration.py` (Aisha spec) | `input_content[:25000]` | non |
| `salesforce_trainer.py` (Lucas sds_strategy) | conception `[:8000]`, UC `[:5000]`, projet `[:2000]`, WBS `[:3000]` | non |
| `salesforce_research_analyst.py` (Emma validate → fix_instructions) | 15 UC non couvertes, flux 3×40 car. | non |
| `salesforce_solution_architect.py` fix_gaps | `solution_json[:50000]` | non |
| design technique | `dm_json[:30000]` | non |
| `pm_orchestrator_service_v2.py` phase 4 | `_get_use_cases(execution_id, 15)` | non |
| `hitl_routes.py` (chat avec livrable) | `deliverable.content[:8000]` | non |

## 3. `max_tokens` réellement envoyés (avant F1)

Marcus design/wbs/gap/fix_gaps/patch 64 000 ; Elena spec 64 000 ; Aisha spec 64 000 ; Jordan spec
**16 000** ; Lucas **16 000** ; Emma analyze/validate 32 000 ; rédacteur SDS 32 000 par lot de 50 UC.
Les plafonds de `llm_routing.yaml` (`max_tokens`) ne s'appliquent pas aux agents :
`get_max_tokens_for_agent` n'a qu'un appelant (`consentement_opus_service`). Lu, non modifié.
