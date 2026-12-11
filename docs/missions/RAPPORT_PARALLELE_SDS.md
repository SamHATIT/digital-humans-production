# Rapport — Parallélisme à l'intérieur des phases du SDS (09/12/2026)

Session Claude Code autonome, worktree `/root/workspace/wt-parallele-sds`, branche
`perf/parallele-sds-20261209` (partie de `27cdc78`, fiche de mission). Rien n'est poussé ni fusionné.
Convention : **exécuté** = commande lancée et sortie constatée ; **lu** = lecture de code, non exécutée.

État : **terminé** le 09/12/2026 à ~19 h 40 UTC (résumé ci-dessous ; détail dans les sections).

**Suite** : lots du WBS avec partie commune en cache (09/12 au soir, en fin de document) ; **correctifs du 11/12**
(section 3 d'Emma : contexte du projet et cache ; prix des lectures de cache) : dernière partie.

### Résumé
- **Parallélisé** (mécanisme commun `backend/app/services/parallele.py`, plafond par phase, défaut 4, 1 = série
  à l'identique, amorce, ordre conservé, arrêt sur troncature) : UC d'Olivia (phase 2), lots de conception du WBS
  (3.5), sous-lots de la section 3 d'Emma (5). **Restent en série** : passes par destinataire et compléments du WBS
  (dépendance réelle). Phase 4 et Elena : déjà parallèles, non migrées.
- **Preuves** : requêtes identiques à l'octet au plafond 1 et même ensemble au plafond 4, sorties identiques
  (référence capturée avant modification) ; tests de concurrence rouges avant, verts après, avec contrôle négatif ;
  suite complète : 3 échecs avant comme après (2 039 → 2 109 passés, +70 nouveaux tests), aucun nouveau attribuable.
- **Mesures** (198) : WBS Anthropic (Sonnet) **1 435 s contre 2 888 s**, 5,58 $ contre 5,98 $, qualité équivalente.
  Spark : WBS lots ×1,65, section 3 ×1,94, UC d'Olivia ×2,03 au plafond 4 ; plafond 8 : +10 % seulement.
- **Cache** : aucune des trois boucles ne porte de partie commune mise en cache (mesuré) ; politique inchangée.
  L'amorce n'y rapporte rien et coûte jusqu'à ~11 % (WBS Spark) : proposition à Sam en §7.
- **Recommandation** : 4 sur Anthropic et sur le Spark. **Ouvert** : contexte projet jamais injecté dans la section 3
  (défaut préexistant, §8.1).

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

### 5.2 Tableau des mesures (exécutées, 09/12/2026, 15 h 07 → 19 h 35 UTC)

Durée murale de la boucle mesurée (WBS Anthropic : WBS complet, lots **et** passes ; WBS Spark : lots de
conception seuls, passes neutralisées en mémoire — voir §6). Coût Spark : nul (forfait). Débit agrégé = jetons de
sortie / durée murale. Sortie brute de `python analyser.py mesure_*` :

| phase | fournisseur | plafond | durée murale (s) | appels | jetons entrée | jetons sortie | débit agrégé (j/s) | coût ($) | cache lu / écrit | qualité |
|---|---|---|---|---|---|---|---|---|---|---|
| wbs | anthropic | 4 | 1435.7 | 16 | 292554 | 479549 | 334.0 | 5.58 (contrôle 5.52) | 195715 / 39143 | 10 lots, 350 tâches, reprises 0, compléments 0, manquants {} |
| wbs | spark | 1 | 2869.2 | 10 | 220195 | 204829 | 71.4 | 0 (local) | préfixe vLLM : 219648 jetons trouvés sur 220195 demandés | 10 lots, 125 tâches, reprises 0, compléments 0, manquants {} |
| wbs | spark | 4 | 1735.7 | 10 | 220195 | 196951 | 113.5 | 0 (local) | préfixe vLLM : 1024 jetons trouvés sur 220195 demandés | 10 lots, 120 tâches, reprises 0, compléments 0, manquants {} |
| wbs | spark | 4 sans amorce | 1543.1 | 10 | 220195 | 193903 | 125.7 | 0 (local) | préfixe vLLM : 1152 jetons trouvés sur 220195 demandés | 10 lots, 121 tâches, reprises 0, compléments 0, manquants {} |
| sections | spark | 1 | 1740.7 | 5 | 99550 | 80727 | 46.4 | 0 (local) | préfixe vLLM : 768 jetons trouvés sur 99550 demandés | 5 lots, 264047 caractères, 95 UC distincts cités sur 95 |
| sections | spark | 4 | 898.5 | 5 | 99550 | 70356 | 78.3 | 0 (local) | préfixe vLLM : 99328 jetons trouvés sur 99550 demandés | 5 lots, 226285 caractères, 95 UC distincts cités sur 95 |
| sections | spark | 8 | 1024.6 | 5 | 99550 | 71779 | 70.1 | 0 (local) | préfixe vLLM : 768 jetons trouvés sur 99550 demandés | 5 lots, 235456 caractères, 95 UC distincts cités sur 95 |
| sections | spark | 4 sans amorce | 920.4 | 5 | 99550 | 74929 | 81.4 | 0 (local) | préfixe vLLM : 99328 jetons trouvés sur 99550 demandés | 5 lots, 237351 caractères, 95 UC distincts cités sur 95 |
| uc | spark | 1 | 2737.9 | 15 | 30014 | 99515 | 36.3 | 0 (local) | préfixe vLLM : 28928 jetons trouvés sur 30014 demandés | 15 lots, 79 UC, lots sans UC : aucun |
| uc | spark | 4 | 1349.9 | 15 | 30014 | 102144 | 75.7 | 0 (local) | préfixe vLLM : 1664 jetons trouvés sur 30014 demandés | 15 lots, 78 UC, lots sans UC : aucun |
| uc | spark | 8 | 1209.4 | 15 | 30014 | 101395 | 83.8 | 0 (local) | préfixe vLLM : 28928 jetons trouvés sur 30014 demandés | 15 lots, 81 UC, lots sans UC : aucun |

Références séquentielles Anthropic de 198 (lecture seule de `dh_ui_db`, `PGOPTIONS=-c default_transaction_read_only=on`) :

| boucle (198) | date | modèle | durée murale | appels | jetons entrée / sortie | coût |
|---|---|---|---|---|---|---|
| WBS complet (livrable 1252) | 07/12 15:59 → 16:47 | Sonnet 5.5 | **2 888 s** (lots 2 226 s, passes 661 s) | 17 (dont 1 reprise, lot 4) | lots 300 904 / 401 566 ; passes 22 881 / 113 120 | 5,98 $ (métadonnées) |
| UC d'Olivia | 07/12 13:56 → 14:25 | Opus 5.5 | **1 750 s** (15 appels en série, 1 749 s cumulés) | 15 | 31 250 / 119 704 | — (non recalculé) |
| Section 3 d'Emma | 07/12 17:28 → 17:45 | Opus 5.5 et Sonnet 5.5 | **1 031 s** (5 lots en série, 1 031 s cumulés) | 5 | 126 391 / 151 769 | — (non recalculé) |

### 5.3 Lecture

**Anthropic, WBS de 198 (Sonnet, plafond 4)** : WBS complet **1 435 s contre 2 888 s** (×2,0) ; lots de conception
**848 s contre 2 226 s** (×2,6 ; la référence comptait une reprise de 104 s, le rejeu aucune) ; passes inchangées
(585 s contre 661 s, en série dans les deux cas). Coût **5,58 $** contre 5,98 $ (écart dû à la reprise et à la
variabilité des sorties : 479 549 jetons de sortie contre 514 686). Cache : identique à la série —
0 lu / 0 écrit sur les 10 lots, 39 143 écrits une fois puis lus 5 fois sur les passes ; **l'amorce n'a rien
apporté au cache des lots** (aucune partie commune marquée, §2), elle a coûté la durée du lot 1 seul : **348 s
sur 848**. Qualité : mêmes 10 lots, contrôle de complétude et contrôle transverse vides, 0 complément,
350 tâches contre 356, 58 phases contre 59, même répartition par destinataire à quelques tâches près
(`comparaison_wbs_anthropic.txt`).

**Spark (Inkling 2 Mini)** :
- WBS, lots : 2 869 s → 1 736 s (×1,65) ; 125 / 120 tâches, 10 lots complets, 0 reprise. Amorce : 446 s.
- Section 3 : 1 741 s → 899 s (×1,94) ; 95 UC sur 95 cités aux deux plafonds. Amorce : 323 s.
- UC d'Olivia : 2 738 s → 1 350 s (×2,03) → 1 209 s au plafond 8 ; 79 / 78 / 81 UC, 15 lots sur 15. Amorce : 247 s.
- Débit agrégé mesuré : 36-71 jetons/s en série, 76-114 au plafond 4, 84 au plafond 8 (Olivia). Le Spark sature
  vite : du plafond 4 au plafond 8, Olivia ne gagne que 10 %.

**Biais et limites des mesures Spark (à lire avec le tableau)** :
- *Cache de préfixe vLLM chaud* : le second rejeu des mêmes prompts retrouve leurs préfixes en cache (section 3 au
  plafond 4 après le plafond 1 : 99 328 jetons sur 99 550 ; WBS au plafond 1 après le plafond 4 : 219 648 sur
  220 195 ; Olivia au plafond 8 après le plafond 1 : 28 928 sur 30 014). Le biais joue dans les deux sens (le
  WBS favorise le plafond 1, la section 3 le plafond 4) et ne porte que sur le remplissage (les durées sont
  dominées par la génération). Section 3 rejouée à froid au plafond 8, équivalent au plafond 4 avec 5 lots :
  1 025 s contre 899 s — ordre de grandeur de ce biais et de la variabilité d'un rejeu.
- *Un seul rejeu par point* (sauf la section 3 : deux points équivalents). Pas d'intervalle de confiance.
- *Sorties non identiques* d'un rejeu à l'autre (température 0,3-0,4) : 70-81 k jetons de sortie pour la même
  section 3. Les rapports de durée mélangent l'effet du parallélisme et cette variabilité.

### 5.4 L'amorce, chiffrée

Exécuté sur le Spark avec la variante de mesure `REJEU_SANS_AMORCE=1` (le code livré garde l'amorce) :

| boucle (Spark, plafond 4) | avec amorce | sans amorce | durée de l'appel d'amorce seul | préfixe vLLM retrouvé |
|---|---|---|---|---|
| WBS, 10 lots | 1 736 s | **1 543 s** (−11 %) | 446 s (lot 1) | ~1 000 jetons sur 220 195 dans les deux cas |
| Section 3, 5 lots | 899 s (cache chaud) ; 1 025 s (plafond 8 ≡ 4, froid) | 920 s | 323 s (lot 1) | sans objet : 768 jetons à froid |
| UC d'Olivia, 15 lots | 1 350 s | non mesuré | 247 s | 1 664 sur 30 014 |

Anthropic (WBS, plafond 4) : l'amorce a duré 348 s sur 848 s de lots ; la variante sans amorce n'a pas été rejouée
(un seul rejeu Anthropic autorisé). Sur Anthropic, aucun des lots n'a lu ni écrit de cache (`credit_transactions`).

Lecture : l'amorce ne rapporte rien sur ces trois boucles (pas de préfixe commun : quelques centaines de jetons de
système et de gabarit, 768 à 1 664 jetons retrouvés par vLLM). Ce qu'elle coûte dépend du nombre de lots rapporté au
plafond : avec 5 lots sous 4, un appel tourne seul de toute façon (en tête ou en queue) et l'écart est nul ; avec
10 lots, elle ajoute à peu près une vague (−11 % sans elle). Sous charge, le lot 1 prend 865 s au lieu de 446 s :
l'amorce coûte moins que sa propre durée. Elle deviendrait utile dès qu'une partie commune longue est marquée
(`MARQUEUR_CACHE`) — c'est le cas des passes du WBS (séquentielles) et ce serait celui de la section 3 si le
§8.1 était corrigé.

## 6. Ce qui est parallélisé, ce qui ne l'est pas

| Boucle | Statut | Pourquoi |
|---|---|---|
| Olivia, lots de BR (phase 2) | **parallèle** (`DH_CONCURRENCE_UC`) | aucune dépendance (§1.1) |
| Marcus, lots de conception du WBS (3.5) | **parallèle** (`DH_CONCURRENCE_WBS`) | ids locaux renumérotés après coup (§1.2) |
| Emma, sous-lots de la section 3 (5) | **parallèle** (`DH_CONCURRENCE_SECTIONS`) | aucune dépendance (§1.4) |
| Marcus, passes par destinataire (3.5) | série | dépendance réelle : chaque passe reçoit les tâches des précédentes |
| Marcus, compléments (lots et transverse) | série | lisent le WBS assemblé |
| Phase 4 (experts) et lots d'Elena | déjà parallèles, mécanismes propres, **non migrés** | gain nul, risque non nul (§3) |
| Ordre entre les phases, portes | inchangé | décision de Sam (§0 de la fiche) |

Changement de comportement au plafond > 1, à connaître : quand une tâche échoue de façon fatale (troncature,
lot illisible deux fois, lot de section en échec), les tâches **déjà parties** finissent et sont payées, puis
leur résultat est jeté (au plus « plafond − 1 » appels) ; en série, elles n'auraient pas été appelées. Les
tâches en attente, elles, ne partent pas (même règle que F1.1).

## 7. Recommandation de plafonds par défaut

**Anthropic : 4** pour les trois boucles. Mesuré sur le WBS (×2,6 sur les lots, coût inchangé, aucun 429, qualité
équivalente). Non mesuré sur Olivia et la section 3 (la fiche n'autorise qu'un rejeu Anthropic) : la même valeur,
par prudence ; Olivia (15 petits lots) pourrait monter plus haut, à mesurer avant.

**Spark (Inkling 2 Mini) : 4.** Gains mesurés ×1,65 (WBS) à ×2,0 (Olivia). Au plafond 8, Olivia ne gagne plus que
10 % (1 350 → 1 209 s) ; la section 3 n'a que 5 lots. Les prompts du WBS et de la section 3 font 15-45 k jetons, et
vLLM annonce une concurrence KV d'environ 3 requêtes au contexte plein : au-delà de 4, peu à gagner et le Spark est
partagé (atelier, palier Free). Un plafond par fournisseur n'existe pas aujourd'hui (le plafond est par phase) :
s'il faut des valeurs différentes, c'est l'environnement de l'instance qui les porte.

**L'amorce** : voir §5.4. Sur ces trois boucles, aucun préfixe commun n'est mis en cache (§2) ; l'amorce n'y
économise rien et coûte de 0 (5 lots sous 4) à ~11 % (WBS, 10 lots) de la durée de la boucle. Proposition à Sam (décision non prise ici, la règle du 09/12 est
appliquée telle quelle) : réserver l'amorce aux boucles dont les appels partagent une partie commune marquée
(`MARQUEUR_CACHE`, système long mis en cache). La section 3 en deviendrait une si le défaut du §8.1 était corrigé.

## 8. Ce qui reste ouvert

1. **Section 3 : le contexte projet n'atteint jamais le prompt** (défaut préexistant). Constaté (requête exécutée,
   lecture seule de `dh_ui_db`) : les 5 prompts `sds_uc_batch_*` de 198 commencent par « Generate Use Case
   Specifications for batch k/5 », sans `PROJECT CONTEXT` ni `<<<DH_CACHE_BREAK>>>`. Cause (lue) : l'orchestrateur passe
   `project_context={"name", "description", …}`, la fonction lit `project_context["project"]` et
   `["business_requirements"]` : `context_block` est vide, donc ni contexte ni `MARQUEUR_CACHE`. Le corriger change
   les requêtes et la politique de cache : non fait, décision de Sam.
2. **Trois mécanismes de parallélisme coexistent** (phase 4, Elena, `parallele.py`). Converger plus tard, si utile.
3. **Effet sur l'instance du studio après fusion** : le défaut 4 s'applique tout de suite, au Spark comme à l'API.
   `DH_CONCURRENCE_UC=1`, `DH_CONCURRENCE_WBS=1`, `DH_CONCURRENCE_SECTIONS=1` rendent la série à l'identique.
4. **Progression affichée d'Olivia** : au plafond > 1, plusieurs « Processing BR-… (batch k/n) » se succèdent au
   départ des lots, et le pourcentage suit les départs, pas les fins. Cosmétique, non traité.
5. **Mesures** : un rejeu par point, sorties non déterministes, cache vLLM chaud entre rejeux (§5.3).
6. **Base `dh_ui_parallele`** laissée en place (fiche §3). Les rejeux y ont ajouté **111** lignes `llm_interactions`
   et **111** `credit_transactions` sur l'exécution 198 (après le 09/12 15 h 00 UTC), **0** `agent_deliverables`,
   **0** `deliverable_items` (requête exécutée). La ligne `executions` 198 de la copie est identique à celle de
   `dh_ui_db` (statut, état, dernier checkpoint, empreintes de `degraded`, `logs`, `agent_execution_status`).
   `dh_ui_db` n'a été lue qu'en lecture seule (`default_transaction_read_only=on`).
7. **Fichiers locaux** : `config/llm_routing.yaml` n'a pas été modifié, même localement (la route du WBS vers le
   Spark a été remplacée en mémoire dans le script de rejeu). `backend/.env` inchangé.

## 9. Ce qui n'a pas été fait, et pourquoi

- **Rejeux Anthropic d'Olivia et de la section 3** : la fiche n'autorise qu'un rejeu Anthropic (le WBS).
- **WBS complet sur le Spark** : passes neutralisées en mémoire. Elles sont inchangées et en série aux deux
  plafonds ; les faire tourner aurait ajouté la même durée aux deux mesures, et leur plafond de sortie (40 000)
  comme celui des lots (128 000 en configuration, 64 000 forcé en mémoire) dépendent d'un routage par tâche
  écrit pour Sonnet (contexte d'Inkling : 131 072).
- **Plafond 8 sur le WBS et la section 3 au Spark** : 5 lots pour la section 3 (8 ≡ 4) ; WBS non fait par
  manque d'intérêt attendu (concurrence KV ~3 au contexte plein) et de temps.
- **Migration de la phase 4 et d'Elena** sur le mécanisme commun : non faite (§3).
- **Politique de cache** : inchangée (§2), comme demandé.
- **Fusion, publication** : rien poussé, rien fusionné (`ui/interface-adaptative` intacte).

---

# Suite du 09/12 au soir — lots du WBS avec partie commune en cache

Fiche : `docs/missions/MISSION_PARALLELE_SDS_SUITE_CACHE.md` (décisions de Sam du 09/12, 18 h 17 → 18 h 20).
Même branche, commits `ecae56d` → `fb23d93` et le commit de ce rapport (liste en §S9). Rien n'est poussé ni fusionné. Même convention : **exécuté** =
commande lancée et sortie constatée ; **lu** = lecture, non exécutée.

État : **terminé** le 09/12/2026 vers 22 h 05 UTC (suite complète en §S6).

### Résumé (suite)
- **Lots du WBS** : la partie commune (entête, contraintes, format et règles, consigne finale, index des
  composants) passe en tête, puis `MARQUEUR_CACHE`, puis la partie du lot. Même contenu à l'octet, ordre changé
  (prouvé par test). Mesuré sur 198 : partie commune de **5 577 jetons**, écrite une fois par le lot 1, lue par
  les 9 autres.
- **Amorce** : désormais facultative (`amorce="debut"`) et **jusqu'au début de la réponse** (premier bloc de
  contenu du flux Anthropic), signalé par le routeur. **WBS seul** ; Olivia et la section 3 partent sans amorce.
- **Mesure Anthropic (un rejeu, Sonnet, plafond 10)** : WBS complet **1 052 s** contre 1 435 s (plafond 4) et
  2 888 s (série) ; lots **431 s** contre 848 s et 2 226 s ; amorce libérée en **1,1 s** ; coût **5,36 $** ;
  qualité équivalente (contrôles vides, 0 complément).
- **Ce qui borne maintenant** : le lot 1 (80 000 jetons de sortie, 431 s, chemin critique des lots) et les
  **passes en série (619 s, 59 % du total)**, que Sam a décidé de ne pas toucher.
- **Cache** : gain réel mais petit (~0,08 $ par WBS) : l'essentiel du gain est la durée, pas le coût.
- **Suite complète** : avant 2 échecs (`test_f1_5_chat_ancre` ×2, connus), après les mêmes plus un test
  **intermittent déjà sur le code d'avant** (faux « par rang d'arrivée » laissé par la mission de l'après-midi) :
  corrigé (`fb23d93`).

## S1. Mesure d'abord : tailles de la partie commune (règle 4)

**Exécuté** : `docs/missions/preuves-parallele-sds/mesure_partie_commune.py` (lecture seule de `dh_ui_parallele`,
10 prompts `wbs_lot_<n>` du rejeu Anthropic du 09/12 15 h 14). Sortie (`mesure_partie_commune.txt`) :
```
blocs identiques à l'octet entre les 10 lots : ['entete', 'contraintes', 'format_regles', 'generer', 'index']
préfixe commun ACTUEL (ordre d'avant) : 364 caractères
partie commune après réordonnancement : 12322 caractères {'entete': 324, 'contraintes': 68, 'format_regles': 8062, 'generer': 72, 'index': 3796}
lot | caractères totaux | propre (car.) | jetons d'entrée facturés | car./jeton | commun en jetons (estimé) | propre en jetons (estimé)
wbs_lot_1 | 119700 | 107378 | 53934 | 2.22 | 5552 | 48382
wbs_lot_7 | 27916 | 15594 | 12575 | 2.22 | 5551 | 7024
(… 10 lots : partie propre 15 594 à 107 378 caractères)
```
Estimation avant modification : ~5 400-5 700 jetons. **Mesuré après** (rejeu, `credit_transactions`) : **5 577
jetons** écrits/lus. Minimum de mise en cache de Sonnet 5.5 : **512 jetons** (doc Anthropic « prompt caching »,
lue le 09/12 via la page en ligne : « 512 tokens for … Claude Sonnet 5.5 … ») : la partie commune le dépasse
largement ; la mission continue donc au-delà de la suppression de l'amorce.

À noter : la partie commune ne pèse que **2 % à 44 %** de l'entrée d'un lot (5 577 sur 12 575 à 53 934 jetons) ;
l'essentiel d'un lot est son contexte d'architecture et ses écarts, propres au lot.

## S2. Ce qui a changé

### S2.1 Prompt des lots (`agents/roles/salesforce_solution_architect.py`)
- `blocs_gabarit_wbs(...)` découpe le prompt `wbs` en blocs nommés aux titres du gabarit (`## GAP ANALYSIS`,
  `## ARCHITECTURE REFERENCE`, `## PROJECT CONSTRAINTS`, `## OUTPUT FORMAT`, `**Generate the WBS now`). Le
  découpage se fait **sur le gabarit** (variables remplacées par des sentinelles), jamais sur le prompt rendu :
  un titre cité dans un écart ou dans l'architecture ne peut pas le fausser. À chaque appel, les blocs remis bout
  à bout doivent redonner `get_wbs_prompt` **à l'octet**, sinon `ValueError` (aucun prompt approximatif envoyé).
- `_prompt_lot_wbs` : `entête + contraintes + format et règles + consigne finale + index` · `MARQUEUR_CACHE` ·
  `écarts + contexte d'architecture + consigne du lot`. Chaque partie garde l'ordre relatif d'avant. Le
  **complément** de lots passe par la même fonction : il relit la même partie commune.
- **Non modifiés** : `prompts/agents/marcus_architect.yaml` (le gabarit sert aussi aux passes et au WBS d'un
  seul tenant ; le dupliquer en un gabarit « lot » aurait créé deux sources à tenir alignées) ;
  `wbs_decoupe.bloc_lot` (ses consignes renvoient à « ARCHITECTURE REFERENCE above » : les déplacer avant le
  contexte aurait obligé à changer leur texte, ce que la fiche interdit ; elles font ~1 200 caractères) ; les
  passes par destinataire et les compléments (décision de Sam).
- Conséquence assumée : la consigne « **Generate the WBS now. Output ONLY valid JSON** » précède désormais les
  écarts et le contexte du lot (elle précédait déjà l'index et la consigne du lot). Effet sur la qualité : voir S5.

### S2.2 Amorce jusqu'au début de la réponse (`app/services/parallele.py`)
- `amorce=None` (défaut : aucune amorce) ou `"debut"`. Toute autre valeur (`True`, `False`, `"fin"`, …) :
  `ValueError` (règle 6).
- Avec `"debut"`, la première tâche part seule, avec un rappel posé dans **son seul contexte**
  (`_LIBERER_AMORCE`) ; les autres partent dès que `signaler_debut_reponse()` est appelé depuis cette tâche, ou
  **à sa fin à défaut** (filet : un fournisseur qui ne signale rien ne bloque pas la phase). La tâche d'amorce
  occupe une place du plafond jusqu'à sa fin. Les deux exécuteurs (`executer`, `executer_fils`) ont le même
  comportement ; le temps de libération est journalisé (`amorce libérée après x s (début de réponse | fin de la tâche)`).
- Branchement : **WBS** `amorce="debut"` ; **Olivia** et **section 3** : aucune (pas de partie commune marquée ;
  le défaut du §8.1 n'est pas corrigé, comme demandé).

### S2.3 Signal du routeur (`app/services/llm_router_service.py`)
Voie choisie : **le premier événement de contenu du flux de l'appel réel**, et non un appel de préchauffage.
- Anthropic, prompt avec `MARQUEUR_CACHE` : le flux est désormais lu **par événements** (et non plus par
  `text_stream`, qui n'en est qu'un filtre : le texte est filtré de la même façon, `content_block_delta` /
  `text_delta`) ; au premier `content_block_start` ou `content_block_delta` (premier bloc produit, texte ou
  réflexion), le routeur signale le début. Ce bloc n'existe qu'une fois le prompt entièrement lu, donc après
  l'écriture du cache (doc : « caches the prefix once the response starts » ; « a cache entry only becomes
  available after the first response starts »). `message_start` n'a pas été retenu : rien dans la doc ne dit
  qu'il suit le pré-remplissage.
- Aucune partie marquée n'atteint le fournisseur (marqueur absent, ou ôté hors Anthropic — le Spark est appelé
  **sans flux**, `_call_gpu_local`, donc sans début observable) : signal **avant l'appel**, il n'y a rien à
  attendre. Sur le Spark, l'amorce du WBS se réduit donc à rien (équivalent « sans amorce » du §5.4).
- Pourquoi pas le préchauffage `max_tokens: 0` (que la doc décrit) : il faudrait un second type d'appel dans le
  routeur (non flux, réponse vide, comptabilité de crédits et journal à part, `max_tokens: 0` incompatible avec
  `stream: true` que le routeur utilise toujours) et il paierait une écriture de cache que le lot 1 fait de toute
  façon. Le signal au premier bloc ne coûte aucun appel ni aucun jeton, et écrit le cache **avec la requête
  exacte** que les autres relisent (même système, même modèle). Le prix : la libération attend le
  pré-remplissage du lot 1 entier (54 000 jetons) — mesuré : **1,1 s**.

## S3. Preuves (tests rouges d'abord, environnement étanche)

**Référence capturée avant toute modification** (`01dcb87`, `git diff app/ agents/ prompts/` vide au moment de
l'écriture) : `tests/fixtures/wbs_lots_reference_prompts.json` (empreintes des 9 prompts de lots, du complément et
des 7 passes de la fixture 196, au plafond 1 ; empreinte de chaque bloc de lot).

**Rouges sur le code d'avant** (`suite_cache_tests_rouges.txt`, **exécuté**) : `28 failed, 77 passed`. Parmi les
rouges décisifs : `test_amorce_debut_libere_les_autres_au_signal_avant_la_fin_de_la_premiere[async|fils]`,
`test_routeur_*` (×3), `test_wbs_amorce_jusqu_au_debut_puis_tous_les_lots_d_un_coup`,
`test_partie_avant_le_marqueur_identique_a_l_octet_pour_tous_les_lots`, `test_marqueur_present_*`,
`test_olivia_plafond_4_concurrence_sans_amorce`, `test_section3_plafond_4_concurrence_sans_amorce_ordre`.
Honnêteté sur les verts d'avant : `test_amorce_debut_attend_le_signal` et le contrôle négatif « sans signal »
passaient déjà, parce que l'ancien code traitait `"debut"` comme l'amorce complète (les autres partaient après la
fin, donc après le signal) ; c'est le test « libérés **avant la fin** » qui discrimine.

**Après** (`b437b74`, **exécuté**) : les 28 sont verts ; fichiers concernés (parallèle, WBS, passes, référence) :
`176 passed`. Ce que vérifient les assertions (règle 2) :
- `test_wbs_lots_partie_commune.py` : marqueur présent **une fois** dans chaque lot et le complément ; partie
  avant le marqueur **identique à l'octet** pour les 9 lots et le complément, contenant contraintes, format, consigne
  finale et index, et **aucun** titre propre au lot ; partie après le marqueur commençant par `## GAP ANALYSIS` et
  portant `LOT i/` ; chaque prompt **remis dans l'ordre d'avant** a l'empreinte SHA-256 de la référence, et le
  multiensemble des blocs est identique ; passes identiques à l'octet ; **contrôle négatif** : une consigne
  retouchée d'un mot (« Max 10 » → « Max 12 tasks per phase ») change l'empreinte.
- `test_parallele_amorce_debut.py` : faux qui signale le début puis tarde 0,4 s : les 5 autres partent **entre le
  signal et la fin** de la première, concurrence 6 ; **contrôle négatif** : sans signal, ils attendent la fin ;
  aucune amorce par défaut ; valeurs inconnues refusées ; signal sans effet hors de la tâche d'amorce ; troncature
  de l'amorce : aucune autre ne part ; plafond respecté. Routeur : faux flux Anthropic
  (`message_start` → premier bloc → attente → fin) : signal **une fois**, après le premier bloc, **avant la fin du
  flux** ; sans marqueur : signal avant `message_start` ; hors Anthropic : signal avant l'appel, marqueur ôté.
- `test_parallele_sds_boucles.py` : WBS au plafond 9 = nombre de lots : tous les lots 2-9 partent entre le
  signal du lot 1 et sa fin, concurrence 9, passes en série ; contrôle négatif sans signal ; Olivia et section 3 :
  les premiers lots partent ensemble (pas d'amorce).

**Tests existants modifiés, et pourquoi** :
- `test_parallele_sds_requetes_reference.py` : la référence à l'octet du 09/12 après-midi échouait sur les
  requêtes du WBS (sorties identiques) — attendu, l'ordre des lots a changé. Chaque prompt de **lot** est désormais
  remis dans l'ordre d'avant (`ordre_avant`) avant empreinte ; prompt, système, plafond, température, tâche et
  passes restent comparés à l'octet à l'**ancienne** fixture (non réécrite). L'échec constaté avant l'adaptation
  sert de contrôle négatif.
- `test_parallele_mecanisme.py` : l'amorce est explicite (`amorce="debut"`) là où elle était le défaut ;
  `amorce=False` → défaut.
- `test_parallele_sds_boucles.py` : Olivia et section 3 « avec amorce » → « sans amorce » (la règle a changé,
  décision de Sam).
- Deux faux flux Anthropic (`test_ui_lot_b2_requetes_pipeline_reference.py`, `test_fusion_atelier_studio.py`)
  gagnent `__aiter__` (le routeur lit les événements) ; leurs assertions sont inchangées.

## S4. Mesure réelle : WBS complet de 198, Anthropic, nouveau schéma (un seul rejeu)

**Exécuté** le 09/12, 20 h 22 → 20 h 40 UTC : `python rejeu_198.py wbs 10 anthropic` (copie `dh_ui_parallele`,
Sonnet 5.5, plafond 10 = nombre de lots, aucun livrable ni checkpoint enregistré), garde-fou de dépense actif
(arrêt au-delà de 9 $ estimés ; dernière estimation 5,20 $). Sorties : `mesure_wbs_anthropic_p10.json.gz`,
`sortie_wbs_anthropic_p10.txt`, `garde_depense_wbs_anthropic_p10.log`, `comparaison_wbs_anthropic_p10.txt`.

Chronologie par appel (secondes depuis le départ, `llm_interactions`) :
```
mode        début  fin  durée  entrée(non cachée)  sortie   cache lu / écrit
wbs_lot_1       1  432    431       48357           80321     0 / 5577
wbs_lot_2       3  351    349       31269           63653  5577 / 0
wbs_lot_3..10   3  123-178  120-176  6998-23609   20959-31441  5577 / 0 (chacun)
wbs_lot_p1    433  478     45        1783            8081     0 / 37960
wbs_lot_p2-p6 478 1051   69-166   841-6469        11846-28488  37960 / 0 (chacun)
[Parallèle:wbs_lots] 10 tâches, plafond 10, amorce libérée après 1.1 s (début de réponse), concurrence max 10, 430.9 s
terminé en 1052 s ; succès=True ; 16 appels ; entrée 237871 ; sortie 466143
```

| | série (réf. 07/12, livrable 1252) | plafond 4, amorce complète (09/12 après-midi) | **plafond 10, partie commune en cache, amorce au début** |
|---|---|---|---|
| WBS complet | 2 888 s | 1 435 s | **1 052 s** |
| lots de conception | 2 226 s (1 reprise) | 848 s (dont amorce seule 348 s) | **431 s** (amorce 1,1 s) |
| passes (série, inchangées) | 661 s | 585 s | 619 s |
| coût (routeur) | 5,98 $ | 5,58 $ | **5,36 $** |
| jetons sortie | 514 686 | 479 549 | 466 143 |
| cache des lots lu / écrit | 0 / 0 | 0 / 0 | **50 193 / 5 577** |
| tâches / phases | 356 / 59 | 350 / 58 | 337 / 55 |
| reprises / compléments / manquants | 1 / 0 / vides | 0 / 0 / vides | 0 / 0 / vides |

Lecture :
- **Durée** : les lots passent de 848 s à 431 s (×2,0 par rapport au plafond 4, ×5,2 par rapport à la série) ;
  le WBS complet de 1 435 s à 1 052 s (−27 %). Le gain vient d'abord du **plafond égal au nombre de lots** (le
  lot 1, le plus long, part au même moment que les autres) et de l'amorce réduite à 1,1 s ; le cache n'y est
  presque pour rien en durée.
- **Chemin critique** : les lots durent ce que dure le **lot 1** (80 321 jetons de sortie, 431 s ; seul, au
  plafond 4, il avait pris 348 s : le débit par flux baisse sous charge). Ensuite viennent les **passes en série :
  619 s, 59 % du total**. Aucun 429, aucune erreur.
- **Cache** : 9 lectures de 5 577 jetons (lecture à 0,05 × le prix d'entrée pour Sonnet 5.5 selon la grille
  de la skill `claude-api`, 0,10 $ / M, voir S7.3) contre une écriture 1 h (2 ×) : économie nette ≈ 9 × 5 577 × 0,95 × 2 $/M − 5 577 × 1 × 2 $/M
  ≈ **0,08 $** par WBS. L'écart de coût total (5,36 $ contre 5,58 $) tient surtout à la variabilité des sorties
  (466 k contre 480 k jetons).
- **Qualité** (mêmes contrôles que `comparaison_wbs_anthropic.txt`, `comparer_wbs.py`) : 10 lots, contrôle de
  complétude et contrôle transverse vides, 0 reprise, 0 complément ; 337 tâches contre 350 et 356, 55 phases
  contre 58 et 59 ; même répartition par destinataire (Raj 117 / Elena 87 / Aisha 33 / Lucas 31 / Zara 26 /
  Diego 20 / Marcus 17 / Jordan 6). Tâches issues des **lots** seuls : 211 (réf.), 222 (plafond 4), **207**
  (nouveau schéma) : dans l'écart observé entre les deux rejeux précédents. Un seul rejeu : je ne peux pas
  exclure un effet faible de l'ordre des consignes ; rien ne le montre.

## S5. Recommandation

- **Studio (Anthropic)** : `DH_CONCURRENCE_WBS=12` (≥ nombre de lots : 9 lots sur 196, 10 sur 198 ; au-delà
  du nombre de lots, la valeur ne change rien). Mesuré à 10 sans 429. `DH_CONCURRENCE_UC` et
  `DH_CONCURRENCE_SECTIONS` : 4, inchangés (non mesurés sur Anthropic dans cette suite).
- **Spark (Inkling 2 Mini)** : `DH_CONCURRENCE_WBS=4` au plus, comme la mission précédente (concurrence KV ≈ 3
  au contexte plein ; plafond 8 : +10 % seulement sur Olivia). Sur le Spark, l'amorce du WBS est libérée tout de
  suite (pas de flux, marqueur ôté) : on retrouve le cas « sans amorce » mesuré à 1 543 s contre 1 736 s.
  Le cache de préfixe vLLM profitera peut-être des ~5 500 jetons communs désormais en tête : **non mesuré**
  (aucun rejeu Spark demandé).
- **Plafond par fournisseur** : **non créé**. Le plafond reste par phase ; les valeurs différentes du studio et
  du Spark se posent dans l'environnement de chaque instance (`DH_CONCURRENCE_WBS`). Le défaut du code reste 4
  (sûr pour le Spark) : sur le studio, il faut donc **poser** `DH_CONCURRENCE_WBS` pour obtenir la mesure
  ci-dessus. Si Sam veut un défaut qui dépende du fournisseur, c'est un changement à décider (le routeur connaît
  la route de `marcus/wbs`, le mécanisme non).
- **Pour aller plus loin** (propositions, rien de fait) : le lot 1 (80 k jetons de sortie) borne les lots — le
  scinder ramènerait les lots vers ~180 s ; les passes (619 s) bornent ensuite le WBS, mais leur dépendance est
  réelle et Sam a décidé de ne pas y toucher.

## S6. Suite complète avant / après (exécutée, une session pytest à la fois)

Avant : worktree détaché propre de `c615c38` (`/tmp/psds2/ref`) ; après : worktree de travail (`69cfd4a`, code de
`b437b74`). Sortie : `preuves-parallele-sds/suite_cache_avant_apres.txt`.
```
avant (c615c38) : 2 failed, 2110 passed, 57 skipped, 7 xfailed in 2223.97s
après (b437b74) : 3 failed, 2146 passed, 57 skipped, 7 xfailed in 1778.25s   (+37 tests nouveaux, dont 1 en échec)
échecs communs  : test_f1_5_chat_ancre.py::test_interrupteur_active_meme_ancrage[sophie|marcus] (connus)
après seulement : test_wbs_passes.py::test_lot_coupe_puis_reussi_une_reprise_comptee
```
Les deux tests sensibles aux délais notés en §4.5 (sonde RAG, pause Opus) ont passé cette fois, avant comme après.

Le troisième échec, relancé **seul, 10 fois** sur chaque version : `c615c38` 9 passés / 1 échec ; `b437b74`
8 / 2. Il est donc **intermittent depuis la mission de l'après-midi** (défaut 4 depuis `e59a8af`) et non causé
par cette suite : son faux coupe « le 2ᵉ appel », rang qui n'existe qu'en série ; au plafond 4, la reprise du lot
peut arriver après l'appel d'un autre lot (`prompts[2] != prompts[1]`). C'est la même classe de défaut que les
trois tests fixés au plafond 1 en §4.4, et je ne l'avais pas vu alors : il passait le plus souvent. Correctif
(`fb23d93`) : ce test et `test_une_seule_reprise_par_appel_toutes_causes` (même rang 2) sont fixés au plafond 1,
commentaire à l'appui ; les tests du même fichier qui coupent au rang `n_lots + k` visent des passes, qui
arrivent toujours après tous les lots : déterministes, inchangés. Après correctif : **10 / 10** (2 tests) et
`tests/test_wbs_passes.py` : `52 passed`. La suite complète n'a pas été relancée après ce correctif, qui ne
touche qu'un fichier de tests.

**Aucun échec nouveau attribuable au changement.**

## S7. Ce qui reste ouvert

1. **Les passes bornent le WBS** (619 s sur 1 052 s). Leur dépendance est réelle ; Sam a décidé de ne pas y
   toucher. Le lot 1 (80 k jetons de sortie, 431 s) borne les lots : le scinder est la prochaine marge (à décider).
2. **Plafond du studio** : le défaut du code reste 4 ; le gain mesuré suppose `DH_CONCURRENCE_WBS` ≥ nombre de
   lots dans l'environnement du studio (S5). Pas de plafond par fournisseur.
3. **Coût du cache lu dans le routeur** : `CACHE_LECTURE_X = 0.10` (`llm_router_service.py`) alors que la doc
   de la skill `claude-api` (grille mise en cache le 03/11/2026, page de tarifs **non relue** en ligne) donne une
   lecture à 0,10 $ / M pour Sonnet 5.5, soit **0,05 ×** son prix d'entrée (2 $ / M).
   Le routeur **surestime** donc les lectures de cache de Sonnet 5.5 (et d'Opus 5.5, 0,20 $ sur 4 $). Écart ici :
   ~0,02 $ sur le WBS. Lu, non corrigé (tarification hors périmètre ; à confirmer sur la grille avant d'y toucher).
4. **Qualité** : un seul rejeu ; 337 tâches contre 350 / 356 (tâches de lots 207 contre 222 / 211). Rien ne montre
   un effet de l'ordre des consignes, rien ne l'exclut non plus.
5. **Spark** : comportement du nouveau prompt et du cache de préfixe vLLM non mesurés (aucun rejeu demandé ;
   Sam doit y appliquer des mises à jour).
6. **Section 3** : le défaut du §8.1 (contexte projet jamais injecté, donc ni contexte ni marqueur) reste ouvert ;
   la section 3 part désormais sans amorce.
7. **Base `dh_ui_parallele`** : le rejeu y a ajouté **16** `llm_interactions` et **16** `credit_transactions` sur
   l'exécution 198 (après 20 h 22 UTC), **0** `agent_deliverables`, **0** `deliverable_items` (requête exécutée,
   lecture seule).

## S8. Ce qui n'a pas été fait, et pourquoi

- **Aucun rejeu Spark** : non demandé (fiche §1.6).
- **Aucun autre appel Anthropic** que le rejeu du WBS (ni préchauffage, ni comptage de jetons) : la taille de la
  partie commune a été estimée depuis les jetons facturés, puis mesurée exactement par le rejeu (5 577).
- **Gabarit YAML et `bloc_lot`** non modifiés (S2.1) ; **passes et compléments** non touchés (décision de Sam).
- **Préchauffage `max_tokens: 0`** : écarté au profit du signal de flux (S2.3).
- **Plafond par fournisseur** : non créé (fiche §1.4).
- **Rapport Telegram** de `CLAUDE.md` : non envoyé (aucune publication vers l'extérieur pendant une mission
  autonome sans accord ; rien ne le demandait dans la fiche).
- **Fusion, publication** : rien poussé, rien fusionné.

## S9. Commits de la suite

```
ecae56d  étape 1 : mesure de la partie commune des lots du WBS de 198
01dcb87  étape 2 : référence des prompts des lots (avant modification) et tests (rouges)
b437b74  lots du WBS avec partie commune en cache, amorce jusqu'au début de la réponse
69cfd4a  mesure Anthropic : WBS de 198, plafond 10, 1 052 s, 5,36 $
ca460b1  rapport (partiel)
fb23d93  tests WBS : deux faux « par rang d'arrivée » fixés au plafond 1
```

---

# Correctifs du 11/12 — avant le test de bout en bout du soir

Fiche : `docs/missions/MISSION_CORRECTIFS_AVANT_TEST_1112.md` (décisions de Sam du 11/12, 12 h 44). Même branche,
partie de `c35b5f3` ; commits en §C7. Rien n'est poussé ni fusionné ; l'environnement du studio n'est pas touché.
Même convention : **exécuté** = commande lancée et sortie constatée ; **lu** = lecture, non exécutée.

État : **terminé** le 11/12/2026 vers 12 h 58 UTC (avant le délai de 15 h 30 UTC).

### Résumé (correctifs)
- **A — section 3 d'Emma** : chaque lot reçoit désormais le contexte du projet (nom, description, produit,
  type, résumé des BR de l'exécution), puis `MARQUEUR_CACHE` ; la partie commune (système + contexte) est écrite
  en cache 1 h par le lot 1 et relue par les autres ; amorce « début » branchée. Sur 198 : ~1 200 à ~2 100 jetons
  communs (estimés), au-dessus du minimum de 512.
- **B — prix des lectures de cache** : 0,05 × l'entrée pour Opus 5.5 et Sonnet 5.5 (table par model_id), 0,1 ×
  pour Haiku 4.5 ; modèle absent : 0,1 × annoncé au journal. Crédits non modifiés.
- **Preuves** : 11 tests rouges sur le code d'avant (les 6 verts sont les contrôles négatifs), 17 verts après ;
  suite complète avant / après en §C5. Aucune référence à l'octet n'a eu à changer (§C2.4).

## C1. Mesure d'abord (règles 4 et 5)

**Appelants** (`grep`, exécuté) : `generate_uc_section_batched` n'a qu'un appelant applicatif,
`pm_orchestrator_service_v2.py` (phase 5) ; les autres sont des tests (`test_f1_1_troncature`,
`test_f1_6_comptage_jetons`, `test_parallele_sds_boucles`, `test_parallele_sds_requetes_reference`), qui
n'utilisent pas de contexte ou passent un contexte fixe. La fonction attend (docstring et code, lu)
`{"project": {name, description, salesforce_product, organization_type}, "business_requirements": [...]}` et
résume chaque BR par `category`, à défaut `requirement[:40]`. La structure a été introduite par `a09147f`
(09/02/2026, « H13.1 ») sans que l'appelant soit aligné.

**Trace réelle** (requête exécutée, `dh_ui_parallele`, `default_transaction_read_only=on`) :
```
SELECT count(*) FILTER (WHERE prompt LIKE '%PROJECT CONTEXT%') ctx,
       count(*) FILTER (WHERE prompt LIKE '%<<<DH_CACHE_BREAK>>>%') marq, count(*)
FROM llm_interactions WHERE execution_id=198 AND agent_mode LIKE 'sds_uc_batch%';
 ctx | marq | count
   0 |    0 |    25
```
Les 25 prompts (exécution du 07/12 et rejeux du 09/12) commencent par « Generate Use Case Specifications for batch
k/5 ». Projet 138 : description de 3 357 caractères, `Manufacturing Cloud`, `greenfield` ; 30 BR, tous avec une
catégorie.

## C2. Correctif A — contexte du projet de la section 3

### C2.1 Ce qui a changé
- `pm_orchestrator_service_v2.py` : `_contexte_projet_section3(project, execution_id)` rend la structure attendue.
  Champs projet : **les mêmes qu'avant** (nom, description, `salesforce_product`, `project_type`). BR : ceux de
  **cette exécution** (`business_requirements.execution_id`), dans l'ordre des id, avec `category` et
  `requirement`. Une catégorie vide n'est pas transmise (sinon la fonction joindrait un `None` et lèverait) : la
  fonction prend alors le début de l'exigence. Aucun BR en base : avertissement au journal, contexte sans résumé
  des BR. **Pas de repli** sur `agent_deliverables` (celui de `_get_business_requirements_for_sds`) : ce chemin
  rend `title`/`description`, pas `category`, et n'a pas servi sur 198.
- `sds_section_writer.py` : `prefixe_cache` est calculé une fois (il ne dépend pas du lot) et sert à l'amorce :
  `amorce="debut"` s'il existe une partie commune marquée (contexte non vide et plus d'un lot), sinon aucune
  amorce, comme avant. **Le texte du prompt n'est pas modifié.**

### C2.2 Ce qui change dans les requêtes
- Chaque lot de la section 3 (au-delà de 20 UC) commence par `PROJECT CONTEXT:` (≈ 3 700 caractères sur 198),
  puis le marqueur, puis le prompt d'avant **à l'octet** (prouvé par test). Le routeur (Anthropic, inchangé)
  envoie deux blocs de contenu, le premier avec `cache_control` 1 h. Hors Anthropic (Spark), le marqueur est
  remplacé par un saut de ligne et le contexte part en clair.
- Le résumé des BR est celui qu'écrit la fonction : les catégories des 15 premiers BR (« UI_UX, DATA_MODEL,
  INTEGRATION, … ») ; la fonction n'a pas été modifiée (fiche : « sans changer le reste du prompt »). Il est peu
  informatif ; le rendre plus riche est une décision à part.
- **Amorce** : les lots 2 à n attendent le premier bloc de la réponse du lot 1 (pré-remplissage de ~25 000 jetons
  sur 198). Non mesuré ici ; sur le WBS (54 000 jetons), 1,1 s.
- **Coût** (estimé, Opus 5.5 à 4 $ / M) : le contexte ajoute ~930 à 1 640 jetons par lot ; avec le cache, le
  lot 1 écrit système + contexte à 2 ×, les 4 autres les relisent à 0,05 × (avant : système seul, ~280-490 jetons,
  à 1 × dans chaque lot). Écart : 2,2 × (S + C) − 5 × S = **+0,005 à +0,009 $ par section 3** sur 198. Le but est la qualité (contexte), pas l'économie.
- Remarque (constat, requête exécutée) : le 07/12, les lots de la section 3 de 198 ont alterné Opus 5.5 (1, 2, 5)
  et Sonnet 5.5 (3, 4) : repli tracé `opus_repli_sonnet` (« claude-opus-5-5 non servi (plafond) »). Le cache est
  propre à chaque modèle : en cas de repli, un lot servi par un autre modèle que le lot 1 paie le contexte au
  plein tarif (≈ 0,002-0,003 $ par lot). Sans effet sur la justesse.

### C2.3 Partie commune et minimum de mise en cache (fiche §1.4)
**Exécuté** : `docs/missions/preuves-parallele-sds/mesure_partie_commune_section3.py` (code réel de l'orchestrateur
et de la fonction, données de 198 en lecture seule, faux LLM). Sortie (`mesure_partie_commune_section3.txt`) :
```
projet : Vauclerc Thermique — Réseau installateurs ; description 3357 car. ; 30 BR ; 95 UC en base ; 5 lots rendus
marqueur dans chaque lot : True
système : 1120 car. ; avant le marqueur : 3724 car. ; total en cache : 4844 car.
  à 2.27 car./jeton : ~2134 jetons (minimum de mise en cache : 512)
  à 4.0 car./jeton : ~1211 jetons (minimum de mise en cache : 512)
```
Jetons **estimés** (aucun appel de comptage : la fiche interdit tout appel Anthropic). 2,27-2,36 car./jeton est
le ratio mesuré sur les lots de 198 (JSON des UC) ; 4,0 est une borne prudente pour de la prose. Dans les deux
cas, la partie commune dépasse **512 jetons** (minimum d'Opus 5.5 et de Sonnet 5.5, fiche §1.4) : amorce
branchée. Pour un projet à description courte (système + contexte sous ~1 200 à 2 000 caractères, soit un contexte de
moins de ~100 à 900 caractères), la partie commune peut passer sous 512 : Anthropic ne met alors rien en cache (sans erreur, d'après la doc ; non vérifié ici) et l'amorce ne coûte que le pré-remplissage du lot 1.
Je n'ai pas ajouté d'estimation de taille au moment de l'appel (ce serait une devinette ; décision à prendre si
Sam le souhaite).

### C2.4 Références à l'octet
Aucune ne change, et aucune n'a été modifiée : `test_parallele_sds_requetes_reference.py` appelle la fonction
**directement** avec deux contextes fixes (`CONTEXTE_ORCHESTRATEUR`, l'ancienne structure à plat, et
`CONTEXTE_AVEC_PROJET`) ; la fonction ne change pas le texte du prompt et l'amorce ne change pas les requêtes
(comparées en multiensemble au plafond 4). Le cas `section3_contexte_orchestrateur` décrit désormais l'**ancien**
appel de l'orchestrateur : il reste comme non-régression de la fonction sur une structure qu'elle ne reconnaît
pas. Exécuté : `test_parallele_sds_requetes_reference.py`, `test_ui_lot_b2_requetes_pipeline_reference.py`,
`test_wbs_lots_partie_commune.py` verts (dans les 219 du §C4).

## C3. Correctif B — prix des lectures de cache

### C3.1 Où le coût du cache est calculé (grep exécuté, lecture)
| Endroit | Cache compté | Concerné | Fait |
|---|---|---|---|
| `llm_router_service._calculate_cost` (coût USD de chaque appel) | lecture 0,10 × pour tous ; écriture 1,25 × / 2 × | **oui** | corrigé |
| `executions.total_cost` (`BudgetService.record_cost`, seul écrivain, reçoit `cost_usd` du routeur via `llm_service`) | via le routeur | oui, par conséquence | corrigé par le routeur |
| budget du concierge (`sophie_concierge_service`, `response.cost_usd`), statistiques de session du routeur, `savoir_faire` | via le routeur | oui, par conséquence | corrigé par le routeur |
| `credit_service._credits_for_tokens` (débit des crédits) | `CREDITS_CACHE_LECTURE_X = 0,10`, `CREDITS_CACHE_ECRITURE_X = 1,25` | oui (même ratio que le coût fournisseur, décision de Sam du 15/11) | **non modifié** (§C3.3) |
| `BudgetService.estimate_cost` (sans mesure) | pas de cache | non | — |
| juge de qualité (`porte_qualite_sds`, `quality_gate_service`) | aucun coût | non | — |

### C3.2 Ce qui a changé
`LECTURE_CACHE_X_PAR_MODELE` (`llm_router_service.py`), table explicite par **model_id** :
`claude-opus-5-5` 0,05 ; `claude-sonnet-5-5` 0,05 ; `claude-haiku-4-5-20251001` 0,10 (le Haiku de la configuration
est Haiku 4.5, 1 $ / M : cas général de la grille). `_lecture_cache_x` résout l'alias du YAML en model_id (une forme
versionnée est prise telle quelle). Modèle absent : `LECTURE_CACHE_X_DEFAUT = 0,1` et **avertissement** qui nomme le
modèle. Clé = model_id plutôt qu'alias : si le model_id derrière `claude-sonnet` change, le nouveau modèle tombe
sur le défaut annoncé au lieu d'hériter en silence du multiplicateur de l'ancien. Écritures inchangées. Modèle
gratuit (local, GPU) : pas de recherche (aucun avertissement).

Effet (calculé) : sur le WBS de 198 (S4), 50 193 jetons lus sur Sonnet comptaient 0,0100 $ ; ils comptent 0,0050 $.
Sur un appel de chat ou de passe qui relit 37 960 jetons sur Sonnet : 0,0076 $ → 0,0038 $.

### C3.3 Non fait : crédits
`CREDITS_CACHE_LECTURE_X = 0,10` (et l'écriture à 1,25 × même pour un cache 1 h) dans `credit_service` : le client
continue de payer les lectures à 0,10 × le tarif crédits du modèle. La décision de Sam du 15/11 voulait « le même
ratio que le coût fournisseur » ; la fiche (§2.4) réserve le barème des crédits à une décision à venir (protocole du
08/12). Je n'y ai pas touché : l'écart coût / crédits sur les lectures d'Opus et Sonnet 5.5 est désormais visible
et documenté ici.

## C4. Preuves (tests rouges d'abord)

Tests écrits avant le correctif, exécutés sur le code d'avant dans un worktree détaché propre de `c35b5f3`
(`/tmp/psds3/ref`), puis sur le code corrigé. Sortie : `preuves-parallele-sds/correctifs_1112_rouges_verts.txt`.
```
avant (c35b5f3) : 11 failed, 6 passed
après           : 17 passed
fichiers voisins (parallèle, section 3, références à l'octet, routeur/cache, troncature, bill09) :
                  219 passed, 14 skipped (validateur OpenUI absent, sans rapport)
```
Ce que vérifient les assertions (règle 2) :
- `test_section3_contexte_projet.py` — exécute la **phase 5 réelle** (`_execute_from_phase4`, base de test, projet
  et BR en base, 45 UC → 3 lots), faux `generate_llm_response_async`, arrêt à l'appel `write_sds` qui suit :
  - aux plafonds 1 et 4 : chaque lot porte le marqueur **une fois**, la partie avant commence par
    `PROJECT CONTEXT:` et contient nom, description, produit, type et le résumé exact des 4 BR **dans l'ordre**
    (dont celui sans catégorie, résumé par le début de son exigence) ; partie commune identique pour les 3 lots ;
  - **contrôle négatif** : un BR d'une autre exécution du même projet n'apparaît pas ;
  - **contrôle négatif** : après le marqueur, le prompt est **à l'octet** celui que construisait le gabarit
    d'avant ; système, plafond (64 000) et agent inchangés ;
  - amorce : `parallele.executer` reçoit `amorce="debut"` ; comportement : lot 1 qui signale le début à 0,15 s
    puis finit à 0,40 s → les lots 2 et 3 partent **après le signal et avant la fin** du lot 1 (sur le code
    d'avant, ils partaient avec le lot 1, avant le signal : rouge constaté) ;
  - **contrôle négatif** : sans contexte, pas de marqueur et pas d'amorce (vert avant comme après).
- `test_cout_lecture_cache_par_modele.py` — routeur sur la **vraie** configuration :
  1 M de jetons lus = 0,10 $ (Sonnet 5.5, alias et forme versionnée), 0,20 $ (Opus 5.5) ; un appel complet
  du WBS de 198 au prix de la grille ; **contrôles négatifs** : Haiku 4.5 reste à 0,1 × (0,10 $), écritures
  1 h / 5 min / détaillées inchangées, modèle absent → 0,1 × **et** avertissement nommant le modèle, aucun
  avertissement sans lecture de cache ni pour un modèle local.
- Tests existants : **aucun modifié**. `test_cache_tokens_persistes::test_le_cout_compte_lecture_et_ecriture_du_cache`
  utilise un routeur sans configuration (`__new__`) et attend 0,10 × : il passe par le défaut annoncé (alias non
  résolu), ce qui est le comportement voulu pour un modèle inconnu.

## C5. Suite complète avant / après (exécutée, une session pytest à la fois)

Avant : worktree détaché propre de `c35b5f3` (`/tmp/psds3/ref`) ; après : worktree de travail (`fd15fcc`).
Lancées l'une après l'autre, sans `-x`. Sortie : `preuves-parallele-sds/correctifs_1112_suite_avant_apres.txt`.
```
avant (c35b5f3) : 2 failed, 2147 passed, 57 skipped, 7 xfailed in 2259.11s
après (fd15fcc) : 2 failed, 2164 passed, 57 skipped, 7 xfailed in 1633.62s   (+17 = les deux nouveaux fichiers)
échecs communs  : test_f1_5_chat_ancre.py::test_interrupteur_active_meme_ancrage[sophie|marcus] (connus)
```
Les tests sensibles aux délais (sonde RAG, pause Opus, faux « par rang d'arrivée ») ont passé avant comme après.
**Aucun échec nouveau.** Le commit du rapport et du CHANGELOG ne touche pas au code.

## C6. Ce qui reste ouvert / ce qui n'a pas été fait

Ouvert :
1. **Crédits** : lectures de cache facturées à 0,10 × (et écritures 1 h à 1,25 ×) dans `credit_service`, alors que
   le coût fournisseur est désormais à 0,05 × pour Opus et Sonnet 5.5 (et 2 × pour l'écriture 1 h). Décision de Sam.
2. **Taille de la partie commune** : estimée (1 200-2 100 jetons sur 198), non mesurée ; le test de ce soir le
   dira (`cache_creation_tokens` du lot 1, `cache_read_tokens` des autres dans `credit_transactions`). Un projet
   à description courte peut passer sous 512 jetons (pas de cache, sans erreur).
3. **Résumé des BR** du contexte : catégories seules (« AUTOMATION, AUTOMATION, … »), inchangé par décision de
   périmètre.
4. **Repli Opus → Sonnet** en cours de section 3 : les lots servis par l'autre modèle ne relisent pas le cache.

Non fait, et pourquoi :
- **Aucun appel Anthropic, aucun rejeu Spark** (fiche §3) : la taille de la partie commune est estimée, la
  libération de l'amorce sur la section 3 non mesurée.
- **Barème des crédits et `CREDITS_CACHE_LECTURE_X`** : non modifiés (fiche §2.4).
- **Repli sur `agent_deliverables`** pour les BR du contexte : non ajouté (§C2.1).
- **Fusion, publication, environnement du studio** : rien poussé, rien fusionné, `DH_CONCURRENCE_WBS` non posé.
- **Rapport Telegram** de `CLAUDE.md` : non envoyé (publication extérieure non demandée par la fiche).

## C7. Commits des correctifs

```
bd59310  étape 1 : tests rouges (section 3 d'Emma, prix des lectures de cache)
cb7cf6d  correctif A : contexte du projet de la section 3, marqueur, amorce « début » ; mesure de la partie commune
fd15fcc  correctif B : lectures de cache au prix de la grille, par modèle (message amendé avant tout envoi :
         « 9 passed » corrigé en « 10 passed »)
(ce commit) rapport « Correctifs du 11/12 », CHANGELOG, suite complète avant / après
```
