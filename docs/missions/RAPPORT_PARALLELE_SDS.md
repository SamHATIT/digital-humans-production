# Rapport — Parallélisme à l'intérieur des phases du SDS (09/12/2026)

Session Claude Code autonome, worktree `/root/workspace/wt-parallele-sds`, branche
`perf/parallele-sds-20261209` (partie de `27cdc78`, fiche de mission). Rien n'est poussé ni fusionné.
Convention : **exécuté** = commande lancée et sortie constatée ; **lu** = lecture de code, non exécutée.

État : *en cours — mis à jour à chaque étape.*

## 1. Dépendances réelles entre tours de boucle (étape 1, règle 5)

Constats faits par **lecture** du code de `27cdc78` (lignes de ce commit), complétés par des
requêtes **exécutées** sur la copie `dh_ui_parallele` (exécution 198).

### 1.1 Phase 2 — Olivia, UC par lots de 2 BR
`app/services/pm_orchestrator_service_v2.py:1045-1097` (boucle `for i in range(0, len(business_requirements), BATCH_SIZE)`).
- Entrée d'un tour : `batch_brs` seulement (`input_data = {"business_requirements": batch_brs}` ou
  `{"business_requirement": ...}`, l. 1054-1057). Aucun résultat d'un tour précédent n'y entre.
- Numérotation : l'agent numérote les UC d'après l'id du BR (`UC-{br_id[3:]}-01`,
  `agents/roles/salesforce_business_analyst.py:133,235`) ; le repli de l'orchestrateur
  (`_save_use_cases_from_result`, l. 3169) utilise `saved_count`, **local à l'appel**. Pas de compteur partagé.
- Agent (`salesforce_business_analyst.py`) : RAG sur le texte du BR (l. 431-442), un appel LLM,
  parsing. Aucune lecture en base des UC déjà produits.
- Effets de bord dans la boucle : `_update_progress` (message « batch k/n ») et
  `_save_use_cases_from_result` (insertion dans `deliverable_items`, ordre des id en base).
  → **Pas de dépendance réelle.** Parallélisable à condition que les **sauvegardes restent en série,
  dans l'ordre d'entrée**, après les appels (l'ordre des lignes `deliverable_items` est lu ensuite par
  `_get_use_cases`, `order_by(DeliverableItem.id)`).

### 1.2 Phase 3.5 — WBS de Marcus
`agents/roles/salesforce_solution_architect.py` — deux boucles distinctes dans `_executer_wbs_par_lots` :
- **Lots de conception** (l. 872-879, `for i, lot in enumerate(lots, 1)`) : le prompt d'un lot ne dépend
  que de `lot`, `constraints`, `conception` et `bloc_lot(i, len(lots), lot)`. Les ids de tâches sont
  **locaux au lot** (`L{numero}-001`, `wbs_decoupe.py:253`) et renumérotés après coup, de façon
  déterministe, par `wbs_decoupe.assembler` (l. 328-373) dans l'ordre des parties. État partagé :
  `cumul` (sommes de jetons/coût, dernier modèle) et `reprises` (liste) — agrégats, pas des entrées
  d'un tour suivant. → **Pas de dépendance réelle.** Parallélisable si `cumul`/`reprises` sont
  reconstitués dans l'ordre d'entrée (sinon somme flottante et ordre de liste varient).
- **Passes par destinataire** (l. 906-922) : chaque passe reçoit `deja = taches(wbs)[len(taches(wbs_lots)):]`,
  c'est-à-dire **les tâches produites par les passes précédentes**, et peut citer leurs ids globaux
  (`assembler(..., globales_depuis=...)`). → **Dépendance réelle (contexte cumulé).** Reste séquentiel.
- Appels de complément (l. 884-892, 926-935) : dépendent du WBS assemblé. Restent séquentiels.

### 1.3 Phase 4 — Elena, lots de UC
`agents/roles/salesforce_qa_tester.py:820-851` : **déjà parallèle** (correctifs Vauclerc, lot C) — un
`ThreadPoolExecutor(max_workers=elena_decoupe.concurrence_lots())` (`DH_ELENA_LOTS_CONCURRENCE`,
défaut 3), après le socle (appel seul, l. 809), ordre conservé, premier échec = arrêt des lots en attente.
Les lots ne lisent pas le résultat d'un autre (ids renommés à l'assemblage, `ed.assembler`, `ids_renommes`).
Note : dans `llm_interactions` de 198, les `spec_lot_1..10` sont espacés de 4-5 min (17:20 → 18:01) :
198 a tourné avant ou sans ce parallélisme (non vérifié plus avant).

### 1.4 Phase 5 — Emma, sous-lots de la section 3 (H13)
`app/services/sds_section_writer.py:118-225` (`for batch_idx in range(0, total_ucs, UC_BATCH_SIZE)`).
- Le prompt d'un lot contient le lot de UC, son numéro et une consigne d'en-tête (lot 1 seul). Il ne
  contient **aucun texte d'un lot précédent** (« Maintain consistent formatting and numbering with
  previous batches » est une consigne, pas du contexte). Concaténation finale dans l'ordre (l. 227).
- Un lot en échec lève (l. 217) ; un lot tronqué lève `SortieTronqueeError` (l. 192).
  → **Pas de dépendance réelle.** Parallélisable, concaténation dans l'ordre d'entrée.
- Le reste de la phase 5 (`write_sds`) n'appelle plus de LLM (`build_sds`, `salesforce_research_analyst.py:591-650`) :
  il n'y a pas d'autres « sections » LLM à paralléliser en phase 5.

### 1.5 Synthèse
| Boucle | Dépendance réelle | Décision |
|---|---|---|
| Olivia, lots de BR (phase 2) | non | parallèle ; sauvegardes en série dans l'ordre d'entrée |
| Marcus, lots de conception du WBS (3.5) | non (ids locaux, renumérotation déterministe après coup) | parallèle ; `cumul`/`reprises` reconstitués dans l'ordre |
| Marcus, passes par destinataire (3.5) | **oui** (tâches des passes précédentes dans le prompt) | **reste séquentiel** |
| Marcus, compléments (3.5) | oui (WBS assemblé) | reste séquentiel |
| Elena, lots de UC (4) | non | déjà parallèle (mécanisme à fils propre) — voir §2 |
| Emma, sous-lots section 3 (5) | non | parallèle ; concaténation dans l'ordre |

## 2. Cache (étape 3)

**Mesuré** (requête exécutée sur `dh_ui_parallele`, `credit_transactions` de l'exécution 198) :
les seules lignes avec `cache_read_tokens`/`cache_creation_tokens` non nuls sont des tours de chat
(`max_tokens=4000`) et les **passes** du WBS (`max_tokens=40000`, préfixe de 37 765 jetons écrit une fois,
puis relu par les 5 passes suivantes ; idem 31 894 sur Haiku). Aucun cache sur les appels Opus
(Olivia `generate_uc`, Emma `sds_uc_batch_*`) ni sur les lots de conception du WBS.

**Lu** (code) : pourquoi.
- Cache du système (`_call_anthropic`, `llm_router_service.py:1240`) : seulement si `cache_system` et
  `len(system_prompt) >= 4096`. Système d'Emma section 3 (`get_section_system_prompt`) : ~1 000 caractères ;
  système du WBS : une ligne ; → jamais éligible.
- Cache du prompt (`MARQUEUR_CACHE`, l. 1308) : présent dans les **passes** du WBS (séquentielles, hors
  parallélisation) et dans les lots d'Emma **seulement si `context_block` est non vide**. Or l'orchestrateur
  passe `project_context={"name":…, "description":…}` (`pm_orchestrator_service_v2.py`, appel de
  `generate_uc_section_batched`) alors que la fonction lit `project_context.get("project", {})` et
  `get("business_requirements")` : `context_block` est toujours vide, donc **pas de marqueur, pas de
  contexte projet dans le prompt**. Défaut préexistant, noté en §8, **non corrigé** (le corriger change
  les requêtes et la politique de cache : hors périmètre, décision de Sam à venir).
- Lots de conception du WBS : pas de marqueur ; le préfixe commun se limite au début du gabarit
  (`prompts/agents/marcus_architect.yaml:388-396`), les écarts du lot arrivent ensuite.

**Conclusion** : aucune des boucles parallélisées ne porte de `cache_control` sur une partie commune.
La politique de cache **n'est pas modifiée**. L'amorce (décision de Sam) est néanmoins implémentée dans le
mécanisme commun : sur Anthropic elle ne change rien au cache de ces trois boucles aujourd'hui (elle coûte
un appel de latence) ; sur vLLM, le cache de préfixe automatique peut en profiter (mesuré en §5).
