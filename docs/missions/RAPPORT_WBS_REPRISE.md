# Rapport — WBS sans trou, reprise « WBS seul », plafond Opus sur le consommé (16/12/2026)

Fiche : `docs/missions/MISSION_WBS_REPRISE.md`. Branche `correctifs/wbs-reprise-20261216` (worktree
`/root/workspace/wt-wbs-reprise`), partie de `67b0b6c`. Rien poussé, rien fusionné. Session autonome, sans
humain : les décisions prises seules sont signalées **[décision]**.

Bases : `dh_ui_db` lue en `default_transaction_read_only=on` seulement ; `dh_ui_correctifs` jamais écrite (aucune
migration nécessaire). Aucun appel Anthropic ni Stripe. Spark : deux lectures de `/v1/models` (18084 : `nemotron-bolt`,
18085 : `inkling2-mini`), aucune génération (voir « Non fait »). `npm ci --ignore-scripts` dans `frontend/` de ce
worktree (registre npm). Aucune unité redémarrée, rien touché hors de ce worktree, sauf trois worktrees détachés
jetables sous `/tmp/wbsrep/` (référence, preuves rouges, suite « après »), retirés en fin de session.

Commits :

| Commit | Objet |
|---|---|
| `eeb1e38` | §1 — une entrée de conception qui groupe plusieurs classes Apex n'est plus un élément introuvable |
| `aa5cd67` | §2 — reprise « WBS seul » (`phase3_5`) après une conception approuvée |
| `0a6e806` | §3 — plafond Opus : appels en vol à leur coût probable, plus à leur réservation |
| `c4376ac` | §4 — alerte et pause du plafond : l'agent nommé par son prénom |
| `751cf92` | §2 — test : l'approbation puis les écarts posent `phase3_4_gap` (ajouté après relecture) |
| (dernier) | rapport, CHANGELOG, preuve du point de reprise de la 200 |

---

## 1. WBS : pourquoi les quatre classes sont restées sans tâche

### Constat (exécuté, lecture seule de `llm_interactions` 2645 à 2653 et des livrables 1276, 1278)

Occurrences des quatre noms dans les prompts et les réponses enregistrés (requête `length(replace(...))`) :

| appel | mode | `ErpStockClient` prompt / réponse | `SyncStockErpQueueable` | `SyncStockErpService` | `JournalSynchroService` |
|---|---|---|---|---|---|
| 2648 | lot 1 | 1 / 0 | 1 / 0 | 1 / 0 | 1 / 0 |
| 2651 | lot 2 | 2 / **17** | 2 / **18** | 2 / **15** | 2 / **18** |
| 2647 | lot 3 (Apex) | 4 / **9** | 5 / **11** | 5 / **11** | 4 / **12** |
| 2652 | complément | 4 / **22** | 5 / **22** | 5 / **21** | 4 / **22** |
| 2653 | complément, reprise | 4 / **17** | 5 / **20** | 5 / **14** | 4 / **23** |

Les sorties nommaient chacune des quatre classes, plusieurs fois. Rejeu par script des mêmes réponses
(`docs/missions/preuves-wbs-reprise/analyse_exec200.py`) avec le code d'avant :

```
apex: [..., 'StockPieceController', 'ErpStockClient / SyncStockErpQueueable / SyncStockErpService / JournalSynchroService', 'AssignedResourceTrigger', ...]
ErpStockClient False   (idem pour les trois autres)
manque lots: {'apex': ['ErpStockClient / SyncStockErpQueueable / SyncStockErpService / JournalSynchroService']}
2652 None {'apex': ['ErpStockClient / ... / JournalSynchroService']}
2653 None {'apex': ['ErpStockClient / ... / JournalSynchroService']}
```

**Cause** : la conception 1276 décrit les quatre classes de la synchro ERP dans **une seule** entrée de
`automation_design.apex_classes`, `"name": "ErpStockClient / SyncStockErpQueueable / SyncStockErpService /
JournalSynchroService"`. `wbs_decoupe.inventaire` prenait ce libellé pour un élément, et `elements_manquants` le
cherchait tel quel, en mot entier. Réponses aux questions de la fiche :
- dans l'inventaire du lot Apex : oui, mais comme **un** élément au nom composé ;
- dans son prompt : oui (bloc ELEMENTS TO COVER : `` `ErpStockClient / … / JournalSynchroService` (Apex class/trigger) ``) ;
- la sortie les citait sous leur **propre** nom, chacun séparément (jamais le libellé composé) ;
- le complément les a reçues (même libellé composé) et les a nommées ; sa première réponse a été rejetée parce
  qu'elle contenait 2 tâches Jordan (cause écrite dans le prompt 2653), la seconde était lisible ; aucune des deux
  ne pouvait contenir le libellé composé. L'échec était donc certain dès l'inventaire.

Preuve que la fixture est l'entrée réelle : avec le code d'avant, les 7 prompts de lots et le prompt du complément
régénérés depuis 1276, 1278 et des contraintes vides (projet 140 : `compliance_requirements` et
`architecture_notes` nuls) sont **identiques à l'octet** aux prompts enregistrés
(`preuves-wbs-reprise/fixture_exec200.py`, sortie dans son en-tête).

### Correctif (`eeb1e38`)

`wbs_decoupe._scinder` : un nom fait **uniquement** de noms d'API séparés par `/ , ; + &` devient autant
d'éléments ; tout autre nom reste entier (« Classe de synchro / ERP » et `PilotageAgenceActions.getResumeDuJour`
restent entiers : rien n'est deviné). Appliqué à l'inventaire et à `_noms_portes` (le contexte du lot Apex garde
l'entrée de la conception qui décrit les quatre classes). Conséquence : 15 éléments Apex au lieu de 12, donc
2 lots Apex (plafond de 12 par lot), et Elena reçoit les quatre classes une par une pour ses `test_unit`. Pas de
repli : un élément absent après le complément fait toujours échouer la garde, sous son propre nom.

### Preuve (`backend/tests/test_wbs_reprise_1_exec200.py`, fixture `tests/fixtures/wbs_exec200.json.gz`)

- Avant : 7 rouges. Le rejeu de la boucle de Marcus (faux routeur rendant les réponses enregistrées) redonnait le
  message exact de la 200 : `WbsIncompletError: WBS incomplet après un appel de complément ; éléments de la
  conception sans tâche : apex : ErpStockClient / SyncStockErpQueueable / SyncStockErpService / JournalSynchroService`.
- Après : 7 verts. Les 7 réponses enregistrées des lots couvrent tout l'inventaire ; la boucle complète aboutit
  sans complément (passes transverses simulées : la 200 ne les a jamais atteintes), chaque classe a une tâche de
  développement et un `test_unit`.
- Contrôle négatif : `SyncStockErpQueueable` retiré des sorties (lots et complément) → arrêt nommé
  `apex : SyncStockErpQueueable`, le libellé composé n'apparaît plus.
- Tests WBS voisins (8 fichiers) : `102 passed`.

## 2. Point de reprise « WBS seul »

### Constat (lu et exécuté)

Exécution 200 : `FAILED`, `last_completed_phase = phase3_3_coverage_gate` → `CHECKPOINT_TO_RESUME_POINT` →
`phase3`, qui relance Marcus (conception, révision) et Emma (validation). Rien n'était posé entre la porte
d'architecture et `phase3_wbs`. Le test rouge l'a montré : la reprise automatique de cet état appelait
`architect/design` deux fois.

### Correctif (`aa5cd67`)

- Point de reprise SDS **`phase3_5`** : conception en vigueur, couverture d'Emma, écarts (GAP) et
  `validation_history` conservés ; seul le WBS de Marcus part (Sonnet, `routage_par_tache.marcus/wbs`), puis les
  phases 4 à 6. Le WBS et la suite sont un helper unique, `_wbs_puis_experts`, partagé avec
  `resume_from_architecture_validation` (même code qu'après une approbation).
- Checkpoint **`phase3_4_gap`** → `phase3_5`, posé après l'analyse d'écarts quand la porte a laissé passer la
  conception : approbation de Sam (`approve_architecture`), ou approbation automatique ≥ 95 % (chemin principal
  et revalidation après révision). Pas posé si la validation d'Emma a planté (le SDS continue alors « dégradé »,
  décision du 15/11, mais la porte n'a rien approuvé). **[décision]**
- **Dérivation de l'état réel** (`point_de_reprise_execution`, `reprise_wbs_possible`) pour une exécution d'avant
  ce checkpoint : checkpoint `phase3_3_coverage_gate*` ET dernière décision `after_architecture` = approuvée ET
  une analyse d'écarts enregistrée après la conception en vigueur et après l'approbation → `phase3_5` ; sinon la
  règle d'avant (`phase3`). Seule source pour `/retry`, `/resume` (exécution FAILED) et la reprise automatique.
  `execute_workflow` refuse `phase3_5` si l'état ne le justifie pas (« Reprise au WBS refusée : … », aucun agent).
  Un checkpoint inconnu reste refusé (409).
- Le consentement Opus n'est pas touché : aucune ligne `opus_consents` ni `opus_consent_complements` n'est créée,
  le second temps déjà accepté reste valable.

### Preuves

`backend/tests/test_wbs_reprise_2_point_wbs.py` (19 tests ; rouges avant, verts après ; les deux derniers ajoutés
en `751cf92`, rouges établis sur le code d'avant dans `/tmp/wbsrep/red`). Le faux `_run_agent`
compte `(agent, mode)` ; le WBS y est celui de Marcus pour de vrai, nourri par les réponses enregistrées de la 200,
et chaque appel LLM est compté par tâche :
- reprise au WBS → `[("architect", "wbs"), experts (data, trainer, qa, devops), ("research_analyst", "write_sds")]`,
  **15 appels LLM, tous de tâche `wbs`** (8 lots, 7 passes) ; aucun appel de Sophie, d'Olivia, d'Emma avant la
  phase 5, ni de Marcus hors WBS ; WBS enregistré, checkpoint ≥ `phase3_wbs`, conception en vigueur et approbation
  intactes ;
- contrôles négatifs : porte sans approbation, porte rejetée en dernier, écarts antérieurs à l'approbation →
  `phase3` ; `execute_workflow(resume_from="phase3_5")` sans approbation → refus, aucun agent appelé ;
- `/retry` et `/resume` enfilent `phase3_5` dans l'état de la 200, `phase3` sans approbation, 409 sur checkpoint
  inconnu ;
- `resume_from_architecture_validation(approve_architecture)` : appels `[architect/gap, architect/wbs]`, WBS en
  échec → checkpoint `phase3_4_gap` → point de reprise `phase3_5` ; contrôle négatif : gap en échec → le
  checkpoint reste `phase3_3_coverage_gate` ;
- consentement en deux temps : après la reprise, une seule ligne de consentement, une seule de complément, et
  `verifier_pour_appel(Emma)` → `(True, "accepte")`.
- Tests de reprise voisins (vague 3, vague 1 C, F5, Arvelle 4) + §1 : `102 passed`.

**Sur la vraie exécution 200** (code de la branche, `dh_ui_db` en session lecture seule,
`preuves-wbs-reprise/point_de_reprise_200.py`) :

```
lecture seule : on
statut failed | checkpoint phase3_3_coverage_gate
règle d'avant (point_de_reprise_exige) : phase3
approbation de la porte : 2026-12-16 14:17:21.475316+00:00
conception en vigueur : 1276
reprise_wbs_possible : (True, 'conception 1276 et ecarts 1278 conserves, porte approuvee le 2026-12-16T14:17:21.475316+00:00')
point_de_reprise_execution : phase3_5
```

## 3. Plafond Opus : hypothèse du §0 vérifiée, correctif

### Vérification (exécutée sur le grand livre de la 200 et lue dans le code)

`credit_service.reserve` écrit une ligne `reservation` à `_credits_for_tokens(max_tokens, max_tokens)` ;
`settle` la transforme en `charge` au coût mesuré (note « réservation : max_tokens=16000 ; réglée : N crédits
mesurés », `created_at` = heure de la réservation). `verifier_pour_appel` et `studio_consentement._consommes`
sommaient `charge` + `reservation`.

À 13:42:36 (marque `degraded` : `consommes 1234`, `plafond 1403`, `estimation_appel 192`) :
- réglées : 775 (pm 101) et 776 à 783 (ba 70+58+66+79+72+77+60+75 = 557), soit **658** ;
- en vol : 784, 785, 786 (créées 13:41:45, 13:42:23, 13:42:24 ; réponses enregistrées à 13:42:52, 13:43:07,
  13:43:19 dans `llm_interactions` 2604 à 2606), réservées à 192 chacune ;
- 658 + 3 × 192 = **1 234** : l'hypothèse est **vraie**. Ces trois appels ont coûté 88, 58 et 70 : la
  consommation réelle à cet instant était de 874. Écart avec le grand livre final : 1 234 − 874 = 360 de
  réservations en trop ; 1 044 − 874 = 170, les trois appels faits après la pause (787 à 789 : 65, 42, 63).
  Sans ces réservations, 874 + 192 = 1 066 < 1 403 : pas de pause. Le supplément de 400 crédits accepté par Sam
  n'était pas nécessaire (il n'a rien coûté en lui-même : c'est un plafond, pas un débit).

### Correctif (`0a6e806`) et choix **[décision]**

`consentement_opus_service.debits_retenus` : consommé **réglé** + chaque appel **en vol** compté au plus fort coût
mesuré d'un appel réglé du même agent, sur ce modèle, dans cette exécution (jamais plus que sa réservation ; sa
réservation tant qu'aucun appel de l'agent n'est réglé), + l'estimation de l'appel demandé (inchangée,
`credits_estimes_appel`). Utilisé par le routeur ET par la carte/la pause (`lire_consommation`) : un seul chiffre.

Pourquoi pas la règle de la fiche à la lettre (« leur estimation, pas leur réservation ») : l'estimation du routeur
pour un appel d'Olivia (`credits_estimes_appel`, entrée relevée à `max(max_tokens, caractères/2)`) vaut 192,
exactement la réservation. Prise à la lettre : 658 + 3 × 192 + 192 = 1 426 > 1 403, la pause de la 200 serait
restée. Pourquoi pas « ignorer les appels en vol » : avec 4 à 6 appels parallèles, le total pourrait dépasser
le montant accepté de plusieurs appels. Le plus fort coût mesuré de l'agent est la borne la plus prudente qui
reste fondée sur une mesure (79 pour Olivia à 13:42:36). Le dépassement possible est borné : un appel en vol
qui coûterait plus que le plus fort mesuré dépasse au plus de la différence. À confirmer par Sam.

### Preuves

`backend/tests/test_wbs_reprise_3_plafond_consomme.py`, état de 13:42:36 reconstitué (9 lignes réglées, 3
réservations à 192). Rouge établi sur le code d'avant (worktree détaché `/tmp/wbsrep/red` à `eeb1e38`, test
copié) : `montant accepté atteint (1234 crédits consommés + 192 estimés > 1403 acceptés)` et carte à 1 234 ;
après : 4 verts (décision `accepte`, carte à 658 + 3 × 79 = 895). Contrôles négatifs : consommation réglée réelle
de 1 225 + 192 → pause ; aucun appel d'Olivia réglé, 6 en vol → comptés à 192, pause. Tests de consentement, de
pause, de la réserve du juge et des deux temps : `127 passed`.

## 4. Libellés

`c4376ac` :
- `pause_opus.textes_plafond` (demande, relance, sans réponse) : « l'appel suivant d’Olivia » au lieu de « de ba »
  (`PRENOMS`) ; un `agent_type` sans prénom reste tel quel, aucun agent → « l’agent ». Test
  `test_wbs_reprise_4_libelle_pause.py` : rouge (fonction absente), puis 2 verts.
- `CarteConsentement.tsx` : le texte vient de `texteAlertePlafond` (`logique/consentement.ts`) ; pendant une pause,
  le prénom de `pause.agent` ; hors pause, aucun appel n'attend : « Le prochain appel Opus est estimé à … »
  **[décision]** (rien ne dit quel agent atteindra le plafond avant qu'il l'atteigne). Test
  `frontend/tests/alertePlafondAgent.test.ts` : rouge (export absent), puis 3 verts.
- Frontend, avec les `node_modules` de **ce** worktree (`npm ci --ignore-scripts`, dossier ignoré par git ; celui du
  studio n'est pas touché) : tests node `159 / 159`, `tsc -b --force` code 0, `vite build` code 0. Sans
  `node_modules`, `brReviewCounts.test.ts` échoue avant comme après (`ERR_MODULE_NOT_FOUND`) : 151/152 → 154/155.

## 5. Suite complète

Mesurée dans des worktrees détachés propres (jamais deux suites en même temps), base de test
`digital_humans_test_ui`, venv de production en lecture :

| | commit | résultat | durée |
|---|---|---|---|
| référence | `67b0b6c` (`/tmp/wbsrep/ref`) | `5 failed, 2334 passed, 57 skipped, 7 xfailed` | 36 min 24 s |
| après | `751cf92` (`/tmp/wbsrep/apres`) | `4 failed, 2369 passed, 57 skipped, 7 xfailed` | 33 min 06 s |

- Après : exactement les 4 échecs connus (`test_f1_5_chat_ancre` ×2, `test_vauclerc_b_extraits_experts` ×2).
- Référence : les mêmes 4, plus `test_vague2_b_ops01_sonde_rag.py::test_controle_un_appel_qui_tient_le_gil_bloque_la_boucle_meme_en_to_thread`,
  sonde à délai court : je lançais des tests ciblés dans le worktree de travail pendant la référence. Relancée
  seule sur la référence : `1 passed`. Échec de charge, pas un défaut du code de départ.
- +34 tests collectés (2 403 → 2 437) : les 32 nouveaux (`test_wbs_reprise_1` 7, `_2` 19, `_3` 4, `_4` 2) et deux
  paramétrages existants qui parcourent `SDS_RESUME_POINTS` (`test_vague3_correspondance…[phase3_5]`,
  `test_vague3_resume_points…[phase3_5]`), vérifié par `pytest --collect-only` dans les deux worktrees.
- Frontend : voir §4 (159/159, `tsc` 0, `vite build` 0).

---

## Procédure : reprendre l'exécution 200 du studio au WBS (après fusion)

Préalable (Sam) : fusionner `correctifs/wbs-reprise-20261216` dans `ui/interface-adaptative`, déployer le
backend et le worker ARQ du studio (redémarrage des unités : c'est le code du worker qui exécute la reprise), et
le frontend si l'on veut le libellé du §4. Aucune migration.

1. **Vérifier le point de reprise sans rien lancer** (lecture seule) :
   `cd backend && DATABASE_URL=<.env> DH_ENV_FILE=.env python3 ../docs/missions/preuves-wbs-reprise/point_de_reprise_200.py`
   → `point_de_reprise_execution : phase3_5`. Si `phase3` sort, ne pas lancer : la raison est écrite sur la ligne
   `reprise_wbs_possible`.
2. **Lancer** : `POST /api/pm-orchestrator/execute/200/retry`, authentifié comme le propriétaire (user 2), sans corps
   (le bouton « Rejouer l’acte » de `StudioExecutionPage.tsx` appelle cette route via `executions.retry`, lu). Réponse attendue : `202`,
   `"message": "Execution retrying from phase3_5. 0 failed tasks reset."`. `/execute/200/resume` donne le même
   point pour une exécution FAILED. Ne pas utiliser `retry-info` pour décider : son `resume_point` est calculé à
   part et dirait `phase2` (défaut antérieur, voir « Ouvert »).
3. **Ce qu'il faut voir** :
   - journal du worker : `[Reprise] execution 200 : reprise au WBS possible (conception 1276 et ecarts 1278
     conserves, porte approuvee le 2026-12-16T14:17:21…)`, puis `[Reprise WBS] Phases 2 à 3.4 sautées`, puis
     `[F1.1a] WBS en 8 lots de conception + passes par destinataire ; éléments à couvrir {'flow': 28, 'apex': 15,
     'modele_prompt': 0, 'lwc': 10, 'agentforce': 0}`, les `[WBS] Passe k/7`, `[Phase 3.5] ✅ WBS (reprise au WBS)` ;
   - fil / cartes : Olivia et Emma « completed » (Emma « Conservé (reprise au WBS) »), Marcus « Creating work
     breakdown… » ; **aucune** carte de consentement nouvelle, aucune pause Opus pendant le WBS (Sonnet) ;
   - `llm_interactions` de la 200 après 14:32 : uniquement `marcus/wbs_lot_*` (8 lots `wbs_lot_1..8`, passes
     `wbs_lot_p1..p7`, éventuellement `wbs_lot_complement` / `wbs_lot_ct`), puis les experts, puis Emma ; **aucun**
     `marcus/design`, `marcus/gap`, `emma/analyze` ou `fix_instructions` ;
   - `credit_transactions` : `architect` + `claude-opus-5-5` reste à **2 734**.
4. **Si le WBS échoue encore** : le message nomme ce qui manque (élément sous son propre nom, ou règle transverse).
   Le checkpoint reste `phase3_3_coverage_gate` et la dérivation reste vraie : un nouveau retry repart encore au
   WBS, sans Opus.

### Coût estimé (Sonnet ; fondé sur les grands livres, pas mesuré sur une reprise)

- WBS de la 200, mesuré (`credit_transactions` 825 à 833) : 7 lots **1 465** + 2 appels de complément **155** =
  **1 620**. À la reprise : 8 lots (le lot Apex coupé en deux, même matière) ≈ 1 500 à 1 600 ; aucun complément
  d'éléments attendu (les lots enregistrés couvrent déjà tout l'inventaire) ; 7 passes transverses, jamais jouées
  sur la 200 : la 199 a mesuré **617** pour ses 8 passes Sonnet. **WBS ≈ 2 100 à 2 300 crédits Sonnet**, jusqu'à
  ~2 500 si un complément transverse ou une reprise d'appel part.
- Ensuite (même reprise, phases 4 à 6), estimation d'après la 199 (76 UC ; la 200 en a 67) : experts Sonnet
  **8 777** sur la 199 (dont Elena par lots d'UC), soit ≈ 7 500 à 8 800 ; écriture du SDS par Emma ≈ 1 900 Opus
  et ≈ 300 Sonnet sur la 199 ; juge de qualité dans sa réserve (1 322 Opus). Côté Opus, la 200 a accepté
  1 403 + 400 + 7 953 = 9 756, en a réglé 4 700 (dont 0 pour le juge) : 9 756 − 1 322 − 4 700 = **3 734** restent
  pour Emma hors juge, au-dessus de l'estimation : pas de pause attendue.
- Évité par rapport à un retry en `phase3` : les appels Opus de Marcus (2 734 sur la 200 : conception, réponse à
  la question, écarts) et la validation d'Emma, plus le temps (de 13:52 à 14:23 sur la 200, attente de la porte comprise).

## Ce qu'il faudra regarder à la reprise

- Que le journal dise `reprise au WBS possible` avant tout appel, et que le premier appel LLM soit un `wbs_lot_`.
- Les **passes transverses** : premières sur cette conception. Le contrôle transverse exige 15 `test_unit` Apex
  (dont les quatre classes ERP), un déploiement par phase du BUILD, la reprise de données si la conception en
  décrit une, et la documentation.
- Le lot Apex coupé en deux (8 + 7 éléments) : chaque sous-lot reçoit l'entrée ERP entière en contexte.
- Les experts : la sélection est relue / calculée sans LLM (`expert_selection`), aucune question à Marcus n'y part.

## Constats infirmés ou nuancés

- « Le complément n'a pas reçu les classes » : faux, il les a reçues et nommées ; c'est le libellé composé qui ne
  pouvait pas être trouvé.
- « Le retry refait les 4 appels Opus de Marcus » : sur la 200, Marcus a fait 2 appels `design`, 1
  `answer_question` et 1 `gap` en Opus (2 734 crédits). Le test rouge montre que la reprise en `phase3` relance
  `design` (deux fois sur le montage de test). Ordre de grandeur de la fiche confirmé, décompte exact non mesuré
  sur une reprise réelle.
- « Sam a payé 400 crédits pour rien » : le supplément relève le plafond, il ne débite rien. Ce qui a été perdu,
  c'est la pause (13:42:36 → 13:45:21) et une décision demandée à tort.

## Ouvert

- `GET /execute/{id}/retry-info` calcule son `resume_point` à part (`phase2` si Sophie a fini) : faux pour toute
  reprise par checkpoint, défaut antérieur, non corrigé (hors fiche ; le frontend l'expose via `getRetryInfo`).
- Défaut antérieur vu dans un test rouge : en reprise `phase3`, quand la conception de Marcus échoue
  (« Solution Design failed »), la course continue jusqu'aux experts et à l'écriture du SDS sans conception. Non
  corrigé (hors fiche) ; à traiter comme repli silencieux (règle 6).
- Les autres consommateurs des noms de la conception (couverture typée d'Emma, BUILD) n'ont pas été vérifiés
  contre les noms composés : seul l'inventaire du WBS est corrigé.
- La règle du §3 (plus fort coût mesuré de l'agent) est une décision de session : à confirmer par Sam.
- Le posage de `phase3_4_gap` dans le **chemin principal** (approbation automatique ≥ 95 %, `execute_workflow`)
  est lu, pas exécuté par un test : seul le chemin `resume_from_architecture_validation` l'est. Les exécutions
  concernées (porte passée sans Sam) gardent sinon la règle d'avant (`phase3`), comme aujourd'hui.

## Non fait, et pourquoi

- **Rejeu réel sur le Spark** (Bolt / Inkling, permis par la fiche) : non fait. La cause du §1 est déterministe
  (inventaire) et prouvée sur les sorties réelles enregistrées ; un rejeu Bolt ne dirait rien de fiable du
  comportement de Sonnet à la reprise (`llm_routing.yaml` : « WBS sur Bolt en échec au lot 1 », Bolt écarté par Sam
  le 07-08/12). Les passes transverses de la 200 restent donc non jouées avant la reprise réelle.
- Reprise réelle de la 200 : interdite ici (aucune exécution SDS dans le studio).
- Aucune migration : aucun schéma ne change.
