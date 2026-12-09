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

## 3. Mécanisme commun (étape 2) — `backend/app/services/parallele.py`

Deux exécuteurs au même contrat : `executer` (coroutines, boucle de l'orchestrateur : Olivia, section 3)
et `executer_fils` (fonctions bloquantes : le WBS tourne déjà dans un fil, `asyncio.to_thread`).
- **Plafond par phase** : `plafond("uc"|"wbs"|"sections")` lit `DH_CONCURRENCE_UC`, `DH_CONCURRENCE_WBS`,
  `DH_CONCURRENCE_SECTIONS`, défaut 4. Valeur non entière ou < 1 : `ValueError` nommant la variable.
  `verifier_plafonds()` est appelée **au démarrage du worker** (`app/workers/worker.py`, `startup`) et **en tête
  de `execute_workflow`** (avant tout agent ; l'exécution passe en échec avec le message).
- **Plafond 1 = la série d'avant** : tâches appelées l'une après l'autre dans le fil et le contexte de
  l'appelant, sans tâche asyncio ni fil créés.
- **Amorce** : au-delà de 1, la tâche 1 tourne seule jusqu'au bout, puis les autres partent sous le plafond.
- **Ordre** : une `Issue` par tâche, dans l'ordre d'entrée. Un consommateur facultatif `en_ordre` reçoit chaque
  issue dans l'ordre d'entrée dès qu'elle et ses précédentes sont connues, toujours dans le fil de l'appelant :
  Olivia y garde sa **sauvegarde immédiate en base** (database-first) dans l'ordre des BR.
- **Échec isolé et tracé** : exception capturée, journalisée (`[Parallèle:<phase>] tâche k (nom) en échec après
  x s : …`), rendue dans l'issue ; les autres continuent.
- **Arrêt** : une exception de `arreter_sur` (défaut : `SortieTronqueeError`, F1.1) empêche toute tâche en
  attente de démarrer (`TacheNonLancee`) ; les tâches déjà parties finissent. Les trois boucles passent
  `arreter_sur=(Exception,)` : dans le code d'avant, toute exception y était fatale (WBS : `WbsIncompletError` ;
  section 3 : « SDS non finalisé » ; Olivia : seule la troncature remontait en exception — un lot en échec
  ordinaire rend `success: False` et reste, comme avant, un avertissement sans arrêt).
- Contexte : `executer_fils` exécute chaque tâche dans une copie du contexte de l'appelant (propriétaire des
  crédits, registre de troncatures F1.1, jeton d'annulation Vauclerc C) ; test : une coupure signalée dans un
  fil remonte au registre de l'appelant.

**Branchement** (commit `e59a8af`) :
- Olivia : `pm_orchestrator_service_v2.py`, phase 2 ; progression posée au départ de chaque lot (comme avant),
  sauvegarde par `en_ordre`, rien n'est enregistré après la première exception (comme en série).
- WBS : `salesforce_solution_architect.py`, lots de conception ; chaque lot a son cumul (`{"appels": []}`) et ses
  reprises, rejoués ensuite dans l'ordre des lots (`_cumuler`) : jetons, coût (somme flottante dans le même
  ordre), modèle et `reprises` identiques à la série. Passes par destinataire et compléments : inchangés.
- Section 3 : `sds_section_writer.py` ; le prompt est construit à l'identique (le corps de boucle est devenu une
  coroutine) ; concaténation et progression dans l'ordre ; rien n'est livré après le premier lot en échec.

**Phase 4 (experts) et lots d'Elena : non migrés.** Ils sont déjà parallèles, chacun avec son mécanisme testé
(`concurrence_experts`, `elena_decoupe.concurrence_lots`), et leurs règles diffèrent (les experts : échec non
fatal ; Elena : socle puis lots, premier échec fatal). Les migrer n'apporterait aucun gain mesurable et
changerait du code testé en production de studio : écarté (« si c'est sans risque ; sinon laisse-la »).

## 4. Tests (étape 4)

### 4.1 Référence à l'octet, capturée avant toute modification
`backend/tests/test_parallele_sds_requetes_reference.py`, référence `tests/fixtures/parallele_sds_reference_requetes.json`,
commit `65adaf6` (code applicatif identique à `27cdc78`). Exécute la **phase 2 réelle** (`execute_workflow`, reprise
`phase2`, 7 BR → 4 lots dont un d'un seul BR), le **WBS réel** de Marcus sur la fixture 196 (16 appels : 9 lots +
7 passes) et la **section 3 réelle** (45 UC → 3 lots, avec le contexte que passe l'orchestrateur et avec un
contexte `project`, qui active `MARQUEUR_CACHE`). Les faux répondent selon la requête seule et inversent l'ordre
d'achèvement. Empreinte SHA-256 de chaque requête (`_run_agent` d'Olivia ; `_call_llm` de Marcus : prompt,
système, plafond, température, tâche ; kwargs de `generate_llm_response_async`) et de la sortie (UC en base dans
l'ordre des id ; WBS assemblé et métadonnées ; section et progression).
```
# sur 6b098e7, git diff app/ agents/ vide
PARALLELE_ECRIRE_REFERENCE=1 pytest tests/test_parallele_sds_requetes_reference.py -> 2 skipped (référence écrite)
pytest tests/test_parallele_sds_requetes_reference.py -> 2 passed      (relancé : stable)
# après branchement (e59a8af)
pytest tests/test_parallele_sds_requetes_reference.py -> 2 passed
  [1] plafond 1 : listes de requêtes identiques, dans l'ordre ; sorties identiques
  [4] plafond 4 : mêmes multiensembles de requêtes ; sorties identiques
```

### 4.2 Mécanisme — `tests/test_parallele_mecanisme.py` (57 tests, 2 exécuteurs)
Plafond respecté **et atteint** (concurrence mesurée = 4), amorce terminée avant tout autre départ, ordre des
résultats = ordre d'entrée alors que les tâches finissent dans l'ordre inverse (vérifié dans le test), échec
isolé et journalisé, troncature qui empêche les tâches en attente de partir (y compris sur l'amorce),
`arreter_sur`, plafond 1 dans le fil de l'appelant, contexte copié, troncature remontée au registre de
l'appelant, plafonds invalides (`0`, `-1`, `deux`, `1.5`, ` 4x`) refusés pour chaque variable, consommateur
`en_ordre` (ordre, au fil de l'eau, fil de l'appelant), annulation de l'appelant.
Écrits **après** le module (pas de rouge propre à ce fichier) ; le **contrôle négatif** a été exécuté :
exécuteurs forcés au plafond 1 (modification locale, annulée) →
```
FAILED test_plafond_respecte_et_atteint[async|fils]
FAILED test_sans_amorce_les_premieres_partent_ensemble[async|fils]
FAILED test_ordre_des_resultats_egal_ordre_d_entree[async|fils]
14 failed, 35 passed   (les 8 autres échecs : test du refus du plafond invalide, neutralisé par la modification)
```

### 4.3 Boucles branchées — `tests/test_parallele_sds_boucles.py` (rouge d'abord)
Concurrence maximale mesurée dans les faux, amorce, ordre en base, troncature, plafond invalide refusé par
`execute_workflow` (aucun agent lancé) et par le démarrage du worker ; passes du WBS restées en série (mesuré).
```
# appelants non modifiés (10c9fe4)
FAILED test_olivia_plafond_4_concurrence_et_amorce          (concurrence maximale mesurée 1)
FAILED test_plafond_invalide_arrete_l_execution_avant_tout_agent
FAILED test_plafond_invalide_arrete_le_worker_au_demarrage
FAILED test_wbs_plafond_4_lots_paralleles_passes_en_serie
FAILED test_section3_plafond_4_concurrence_amorce_ordre
5 failed, 6 passed     (les 6 verts : séries et troncatures, déjà vraies en série)
# après branchement (e59a8af)
11 passed
```

### 4.4 Tests existants modifiés
`test_f1_1a_wbs_decoupe.py::test_wbs_s_arrete_au_premier_lot_tronque_deux_fois` et
`test_g2_wbs_lot_illisible.py::{test_lot_illisible_redemande_une_fois_avec_la_cause, test_second_echec_arret_nomme_sans_appeler_la_suite}`
échouaient au plafond 4 par défaut : leur faux décide de la réponse selon le **rang d'arrivée** de l'appel
(« le 2ᵉ appel est illisible »), rang qui n'est défini qu'en série. Ils sont fixés au plafond 1
(`monkeypatch.setenv("DH_CONCURRENCE_WBS", "1")`, commentaire à l'appui) : la logique qu'ils vérifient (reprise
d'un lot, arrêt au second échec) n'a pas changé ; l'arrêt en parallèle est couvert par
`test_wbs_lot_tronque_deux_fois_arrete_les_lots_en_attente`. Les autres tests du WBS (lots complets, oubli
complété, passes, `MARQUEUR_CACHE`) tournent au plafond 4 par défaut et passent.

### 4.5 Suite complète avant / après (exécutée, une session pytest à la fois)
Référence mesurée sur un worktree détaché propre de `27cdc78` (`/tmp/psds/ref`) — une première tentative dans le
worktree de travail a été arrêtée : elle aurait lu mes fichiers en cours de modification, et une seconde session
pytest concurrente provoquait des erreurs de création de base.
```
avant (27cdc78)  : 3 failed, 2039 passed, 57 skipped, 7 xfailed in 2292.48s
après (e59a8af+) : 3 failed, 2109 passed, 57 skipped, 7 xfailed in 2332.18s   (+70 = 57 + 11 + 2 nouveaux tests)
échecs communs   : test_f1_5_chat_ancre.py::test_interrupteur_active_meme_ancrage[marcus|sophie] (déjà connus)
avant seulement  : test_vague2_b_ops01_sonde_rag.py::test_controle_un_appel_qui_tient_le_gil_bloque_la_boucle_meme_en_to_thread
après seulement  : test_vauclerc_e_pause_opus.py::test_complete_sync_ne_coupe_pas_un_appel_en_pause
                   (AssertionError: TimeoutError() — attente de 0,3 s)
```
Ces deux derniers dépendent de délais de quelques dixièmes de seconde ; la suite « après » tournait pendant les
rejeux Spark. Relancés seuls, trois fois, sur chaque version : `18 passed` ×3 (fichier pause Opus) et `1 passed` ×3
(sonde RAG), avant comme après. Aucun ne passe par le code modifié (`complete_sync` du routeur, sonde RAG).
**Aucun échec nouveau attribuable au changement.**

## 5. Mesures réelles (étape 5)

Toutes sur la copie `dh_ui_parallele` (vérifié par le script : arrêt si la base n'est pas celle-là), exécution 198,
sans enregistrement de livrable ni de checkpoint. Script : `docs/missions/preuves-parallele-sds/rejeu_198.py` ;
tableau : `analyser.py` (filtre les appels par agent, car deux rejeux ont pu se chevaucher sur 198). Sorties
brutes : `mesure_<phase>_<fournisseur>_p<plafond>.json[.gz]`.

### 5.1 Débit du Spark (sonde, exécutée 09/12 ~15 h 00 UTC, Spark inoccupé)
Inkling 2 Mini, `http://127.0.0.1:18085` (vLLM, `enable_prefix_caching=True`, `kv_cache_max_concurrency` ≈ 3,03 au
contexte plein de 131 072). Requêtes courtes (400 jetons de sortie, réflexion coupée) :
```
1 flux : 9.9 s mur, 400 jetons, 40.6 jetons/s agrégés
4 flux : 17.0 s mur, 1600 jetons, 94.3 jetons/s agrégés, par flux [25.1, 23.6, 34.7, 25.4]
8 flux : 19.0 s mur, 3200 jetons, 168.4 jetons/s agrégés, par flux [24.6, 24.1, 22.8, 22.5, 23.7, 22.2, 25.7, 21.1]
```
Les chiffres de la fiche (6,9 jetons/s sur un flux, 154 à 20 flux, août) ne s'appliquent pas au modèle servi
aujourd'hui (mesure de référence refaite, règle 4).
