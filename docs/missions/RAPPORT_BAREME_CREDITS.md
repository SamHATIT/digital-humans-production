# Rapport — Barème des crédits aligné sur le coût réel, réserve du juge, packs de recharge (14/12/2026)

Session Claude Code autonome, worktree `/root/workspace/wt-bareme`, branche `credits/bareme-aligne-20261214`
(base `419a738`, fiche de mission). Skill dh-discipline-de-preuve appliquée. **Rien n'est poussé ni fusionné.**
Aucun appel Anthropic, aucun appel au Spark, aucune écriture Salesforce, aucune action Stripe, aucune exécution
SDS/BUILD, aucune unité redémarrée. Périmètre de la mission parallèle (Elena, WBS) non touché : `git diff --stat
419a738` ne contient ni `elena_decoupe.py`, ni `wbs_decoupe.py`, ni prompt d'Elena ou du WBS.

Bases : `dh_ui_correctifs` lue en lecture seule (`PGOPTIONS=-c default_transaction_read_only=on`) pour les mesures,
puis **écrite une seule fois** par `alembic upgrade head` (migrations 032-034, §1.2). `dh_ui_db` lue (lecture
seule) pour un seul contrôle (`last_reset_at` de l'admin). Tests sur la base de test hermétique
(`TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`).

Observation (suites complètes, code de test existant, non modifié par moi) : un test du routeur interroge
`/v1/models` des fournisseurs locaux déclarés ; `127.0.0.1:18084` a répondu (`servis : ['nemotron-bolt']`). Lecture
de la liste des modèles seulement, aucune génération ; ce n'est pas un appel décidé par cette mission.

Convention : **exécuté** = commande lancée et sortie constatée ; **lu** = lu dans le code ou les données, non exécuté.

---

## 0. Suite complète : référence mesurée et suite après

Commande (exécutée, sans `-x`, dans des copies détachées propres) :
`TEST_DATABASE_URL=… DH_ENV_FILE=.env.test python -m pytest tests/ -q -p no:cacheprovider`.

| Mesure | Code | Résultat |
|---|---|---|
| Référence (règle 4) | `419a738`, `/tmp/bareme/ref` | **5 failed, 2198 passed**, 57 skipped, 7 xfailed (46 min 51 s) |
| Après | `de2c16c`, `/tmp/bareme/apres` | **5 failed, 2232 passed**, 57 skipped, 7 xfailed (57 min 49 s) |
| Après correction du seul nouvel échec | `929673b` | test concerné vert, contrôle négatif rouge (ci-dessous) ; suite complète **non relancée** |

- Référence : les 4 échecs connus (`test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage[sophie|marcus]`,
  `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57|95]`) et
  `test_parallele_amorce_debut::test_sans_amorce_par_defaut_tous_partent_ensemble[fils]` (temporisation de 20 ms,
  déjà classé instable par la mission précédente ; vert dans la suite « après »).
- Après : les 4 échecs connus, identiques, et **un nouvel échec dû à ce lot** :
  `test_fusion_atelier_studio::test_une_seule_tete_alembic` figeait le nom de la tête (`031_…`) ; les migrations
  032-034 la déplacent. Corrigé en `929673b` (une seule tête, 031 dans la lignée) ; contrôle négatif exécuté : une
  migration parasite partant de 031 le fait échouer.
- Totaux réconciliés : 2 198 + 34 tests ajoutés (collectés) + 1 (l'instable, vert) − 1 (la tête Alembic) = 2 232.
- **Concurrence (constat)** : l'autre session (Elena/WBS) a lancé sa référence (`/tmp/ewa/ref`, vers 14 h 04)
  pendant la fin de la mienne et pendant mes tests rouges, sur le même gabarit de base de test. Mes résultats de
  référence sont identiques à la mesure finale de la mission précédente (même liste d'échecs) ; aucun « E »
  parasite. J'ai ensuite attendu la fin de ses deux suites avant de lancer la mienne (« après » seule).
- Test frontend (`node --experimental-strip-types --test tests/opusConsent.test.ts`) : 2 échecs sur la base,
  10/10 après.

---

## 1. Fait, avec preuve

### 1.1 Inventaire (point 1, avant toute modification — lu, `grep` exécuté)

Commande : `grep -rlnE "model_pricing|ModelPricing|credits_per|per_1k|_PRICING|TARIF" app agents config` puis lecture
de chaque fichier ; `grep -rn "_credits_for_tokens\|_resolve_pricing\|credits_estimes_appel\|reset_monthly\|\.charge("`
pour les appelants.

| Endroit | Ce qu'il fait | Source du tarif |
|---|---|---|
| `credit_service._resolve_pricing` | tarif d'un modèle, correspondance exacte, inactif = refusé (`UnknownModelError`) | **`model_pricing`** (seul lecteur de la table) |
| `credit_service._credits_for_tokens` | crédits d'un appel (arrondi supérieur, min 1) | `model_pricing` pour entrée/sortie ; **constantes propres** pour le cache : `CREDITS_CACHE_ECRITURE_X = 1,25`, `CREDITS_CACHE_LECTURE_X = 0,10` (avant ; supprimées) |
| `CreditService.reserve` / `preflight` | estimation `max_tokens` en entrée ET en sortie, retenue sous verrou | `model_pricing` |
| `CreditService.settle` | règlement au coût mesuré (jetons réels, cache) | `model_pricing` + constantes du cache (avant) |
| `CreditService.charge` | débit direct — **aucun appelant** dans `app/` ni `agents/` | `model_pricing` |
| Routeur `_credit_reserve` / `_credit_settle` / `_credit_release` | les trois crochets de débit de **tout** appel LLM | via `CreditService` |
| Routeur `_appliquer_consentement_opus` | `requires_opt_in`, estimation de l'appel (`credits_estimes_appel`, caractères / 2), `verifier_pour_appel` | `model_pricing` |
| `consentement_opus_service.estimer` (GL-22, route `/execute/opus-estimate`) | montant proposé = 7 appels × estimation d'un appel Marcus | `model_pricing` |
| `studio_consentement.lire_consommation`, `pause_opus` | carte de consommation Opus, supplément, pause au plafond | relit `credit_transactions` (pas de tarif) |
| `questions_agents.credits_de_la_reponse` | crédits d'une réponse de Marcus aux questions | `model_pricing` (sans le cache) |
| Routeur `_calculate_cost` | **coût interne en USD** (pas des crédits) | YAML `pricing` (4/20, 2/10) + constantes `ECRITURE_CACHE_X`, `LECTURE_CACHE_X_PAR_MODELE` |
| `budget_service` (`MODEL_PRICING`, garde de 30/60 $) | coût USD par exécution | YAML `pricing` ; `_FALLBACK_PRICING` en dur (15/75, 3/15) si le YAML est illisible |
| `pm_orchestrator_service_v2._calculate_cost` | estimation USD, repli par sous-chaîne « opus »/« haiku » à 5/25 et 1/5 | constantes propres — **aucun appelant** (code mort, lu) |
| `app/utils/cost_calculator.py` | prix OpenAI 2024 | constantes propres — **aucun appelant** (code mort, lu) |
| Affichage du compteur (`frontend/.../compteurCredits.ts`, `CreditCounter.tsx`, `Pricing.tsx`) | lit `/api/billing/balance` et `/api/subscription/tiers` | **aucune constante de tarif** (lu) |
| Écran de consentement (`frontend/src/lib/opusConsent.ts`) | affiche l'estimation du serveur | aucune constante de tarif |
| Concierge (`concierge_routes.py`) | `sans_compte=True` : non débité (lu) | — |
| Paliers (`tier_config`, `tier_config_service`, `/api/subscription/tiers`) | 300/jour, 15 000/mois, 100 000/mois | table `tier_config` (inchangée, conforme au §0) |

Conclusion : un seul lecteur de `model_pricing` (`_resolve_pricing`), utilisé par réservation, règlement, consentement
et réponses de Marcus. Deux constantes propres au débit (le cache), supprimées par ce lot. Les constantes en dur de
`budget_service` (repli), de l'orchestrateur et de `cost_calculator` sont du coût USD ou du code mort : non touchées
(ouvert, §3).

### 1.2 Barème (point 2) — migration `032_bareme_aligne`

- **Défaut (exécuté, `select * from model_pricing` sur `dh_ui_correctifs`)** : Opus 5.5 à 5 / 25, Sonnet 5.5 à 1 / 5 ;
  20 lignes actives dont 3 Haiku, Opus 4.7/5, Sonnet 4.6/5, nemotron-lightning, gpt-oss-120b, qwen38, deepseek-v4-*,
  glm-5-3-flash.
- **Correctif** : 3 colonnes de tarif du cache par modèle (`credits_per_1k_cache_read`, `_cache_write_5m`,
  `_cache_write_1h` ; NULL = pas de cache, débit refusé si des jetons de cache arrivent) ; valeurs du §0 sur
  `claude-sonnet-5-5` (1 / 5 / 0,05 / 1,25 / 2) et `claude-opus-5-5` (2 / 10 / 0,1 / 2,5 / 4) ; 0,2 / 1 sur les modèles
  locaux du Spark déclarés dans `llm_routing.yaml` (`nemotron-bolt`, `inkling2-mini`, `muse-glimmer`) ; **toutes les
  autres lignes désactivées** (`is_active=false`, colonne `desactive_par = '032_bareme_aligne'` pour un retour arrière
  ciblé), aucune supprimée. Paliers et opt-in inchangés.
- **Décisions prises seul (à confirmer par Sam)** :
  - `deepseek-v4-pro/flash` et `glm-5-3-flash` sont servis par ModelArk (BytePlus, payant, relais nginx sur 18110 —
    commentaire du YAML), pas par le Spark : ils ne relèvent pas de l'exception « modèles locaux », et aucun tarif
    public n'est relevé dans le dépôt pour les aligner sur la règle. **Désactivés.** Les profils de calibration
    `calib_ark_*` qui les utilisent seront refusés explicitement à la réservation.
  - `gpt-oss-120b`, `qwen38` (« sur disque, non démarrés », YAML) et `nemotron-lightning` (remplacé par Bolt) :
    anciens modèles, désactivés. `muse-glimmer` (déclaré, Spark, llama.cpp) reste actif au tarif local.
- **Effet d'une ligne inactive sur l'historique (lu, puis exécuté)** : seul `_resolve_pricing` lit la table et il refuse
  une ligne inactive. L'historique n'est jamais recalculé : `get_usage` et le compteur relisent
  `credit_transactions.credits_consumed` stocké. Réservations en cours dans `dh_ui_correctifs` (exécuté) : 2, sur
  `nemotron-bolt` et `claude-sonnet-5-5`, tous deux actifs — leur règlement n'est pas touché. Charges historiques sur
  des modèles désormais inactifs (exécuté) : deepseek/glm 4 lignes de modèles, `claude-sonnet-5` 4,
  `nemotron-lightning` 4, `claude-haiku-5-5` 17 (sans ligne `model_pricing` du tout) — conservées telles quelles.
- **Refus explicite** : `test_un_modele_desactive_est_refuse_explicitement` (Haiku, Sonnet 5, `anthropic/claude-opus-5`,
  `claude-haiku-5-5` → `UnknownModelError` « absent de model_pricing ») ; contrôle négatif : Sonnet 5.5 se résout.

- **Appliquée à `dh_ui_correctifs` (exécuté, 14/12 vers 14 h 38 UTC)** après une sauvegarde
  `pg_dump -t model_pricing -t credit_transactions -t opus_consents` (`/tmp/bareme/sauvegarde_avant_032.dump`, hors
  dépôt) : `alembic upgrade head` → `031_fusion_atelier_studio -> 032 -> 033 -> 034`. Relu ensuite :
  `claude-opus-5-5` 2 / 10 / 0,1 / 2,5 / 4, `claude-sonnet-5-5` 1 / 5 / 0,05 / 1,25 / 2, `inkling2-mini`,
  `muse-glimmer`, `nemotron-bolt` 0,2 / 1 sans cache, actifs ; les 15 autres lignes `is_active = f`,
  `desactive_par = 032_bareme_aligne` ; colonnes `cache_creation_5m_tokens`, `cache_creation_1h_tokens`,
  `agent_type`, `credits_reserve_juge` présentes. `dh_ui_db` et les autres bases : non touchées.

### 1.3 Cache et réflexion dans le débit (point 3) — migration `033_cache_1h_agent`

- **Défaut (lu, base `419a738`)** : `_credits_for_tokens` débitait lecture × 0,10 et écriture × 1,25 du prix d'entrée,
  pour tout modèle et toute durée ; le correctif B du 11/12 n'avait touché que le **coût interne** du routeur.
  Constat du protocole du 08/12 **confirmé** : le débit comptait encore les lectures au double (0,10 au lieu de 0,05)
  sur Opus et Sonnet 5.5, et une écriture 1 h au prix d'une écriture 5 min. `credit_transactions` n'avait qu'une
  colonne d'écriture.
- **Correctif** : chaque sorte de jeton prend son tarif `model_pricing` ; l'écriture exige la répartition 5 min / 1 h
  (sinon `CacheTarifError`, pas de repli) ; le routeur la détermine toujours (détail
  `usage.cache_creation.ephemeral_1h_input_tokens` d'Anthropic, ou la durée de vie de l'appel à défaut — comme le
  coût le faisait déjà) et la transmet via `LLMResponse.cache_creation_1h_input_tokens` ; le grand livre enregistre
  `cache_creation_5m_tokens` et `cache_creation_1h_tokens` (somme = `cache_creation_tokens`) et `agent_type`.
- **Réflexion** : `usage.output_tokens` d'Anthropic inclut la réflexion (documentation Anthropic, **lu**, non
  re-vérifié en ligne) ; le routeur débite `output_tokens` en sortie. Test bout en bout avec un bloc `thinking` :
  2 000 jetons de sortie → 10 crédits Sonnet (exécuté, §1.9). Aucun changement de code nécessaire pour la réflexion.

### 1.4 Test de garde (point 4)

`tests/test_bareme_1_tarifs.py` : les tarifs publics (Sonnet 5.5 2 $ / 10 $, Opus 5.5 4 $ / 20 $, lecture × 0,05,
écriture × 1,25 / × 2) sont écrits dans le test avec leur source (page de tarifs d'Anthropic telle que relevée dans
`llm_routing.yaml` les 03/12 et 06/12 — **non relue en ligne** : aucun appel externe). Le test applique la migration
032 sur l'état de `model_pricing` relevé le 14/12, puis échoue si une ligne active s'écarte de « tarif / 0,002 $ »,
si un modèle actif n'est ni tarifé publiquement ni dans l'exception locale, ou si le **débit** (`_credits_for_tokens`)
d'un million de jetons de chaque sorte s'en écarte. Il vérifie aussi que le coût interne du routeur (YAML et
multiplicateurs) suit les mêmes tarifs. Contrôle négatif : Opus remis à 5 / 25 et un modèle inconnu actif sont signalés.

### 1.5 Rapprochement `llm_interactions` ↔ `credit_transactions` (point 5)

Script `docs/missions/preuves-bareme/rapprochement.py` (exécuté, lecture seule), sortie brute
`rapprochement_sortie.txt` :

```
== 182 : appels=22 charges=22 rapprochés=22 {'sortie=total': 22} ; appels sans charge dans l'exécution=0 ; charges orphelines=0
== 185 : appels=102 charges=102 rapprochés=102 {'sortie=total': 81, 'entrée 0, sortie=total': 21} ; appels sans charge dans l'exécution=0 ; charges orphelines=0
== 196 : appels=37 charges=30 rapprochés=30 {'sortie=total': 30} ; appels sans charge dans l'exécution=7 ; charges orphelines=0
   sans charge : 2341 sophie chat_openui claude-sonnet-5-5 54 1201 16:10:47 -> charges hors exécution candidates : [(507, None, 54, 1201, 14)]
   … (7 tours de chat_openui, chacun avec exactement une charge candidate, execution_id NULL)
== 198 : appels=112 charges=112 rapprochés=112 {'exact': 112} ; appels sans charge dans l'exécution=0 ; charges orphelines=0
== 199 : appels=91 charges=91 rapprochés=91 {'exact': 91} ; appels sans charge dans l'exécution=0 ; charges orphelines=0
```

- **Chaque appel a une charge, une seule**, sur les cinq exécutions ; aucun doublon, aucune charge orpheline.
- **Écart de la 185 expliqué : artefact de mesure, pas de débit manquant.** Jusqu'au 05/12, `llm_interactions.tokens_output`
  contenait le **total** (entrée + sortie), et les appels du BUILD avaient `tokens_input = 0` (exemple, 2156 :
  2 909 / 13 433 dans le journal, 2 909 / 10 524 dans le grand livre ; 13 433 − 10 524 = 2 909). Recalculer les crédits
  depuis `llm_interactions` comptait donc l'entrée une seconde fois, au prix de la sortie (× 5). Recalcul naïf
  (exécuté) : 8 273 crédits Sonnet pour 5 213 au grand livre ; je n'ai pas reproduit exactement les 6 660 du protocole
  du 08/12 (méthode non retrouvée). Défaut de code déjà corrigé par `7949931` (05/12, « F1.6 : tokens_output exact ») :
  198 et 199 se rapprochent à l'identique. **Aucun correctif à faire ici.**
- **Observation (non corrigée)** : sur la 196, les 7 tours de `chat_openui` sont journalisés avec l'`execution_id` mais
  débités sans (`credit_transactions.execution_id` NULL). Ils sont débités ; ils n'entrent simplement pas dans le
  total de l'exécution. Ouvert, §3.

### 1.6 Remise mensuelle des soldes (point 6)

- **Constat (exécuté)** : `admin@samhatit.com` (user 2, Team) — `last_reset_at` 26/04/2026 14:48, 66 691 crédits
  consommés, dans `dh_ui_correctifs` et `dh_ui_db` ; aucune ligne `reset` dans son journal (466 charges, 1 réservation,
  1 libération) ; aucune ligne `stripe_subscriptions` pour lui (la seule est celle du compte smoke, user 19).
- **Cause (lu)** : `reset_monthly` n'a que deux appelants, dans le webhook Stripe (`_provisionner_allocation_initiale`,
  `_handle_invoice_paid` sur `subscription_cycle`). `WorkerSettings.cron_jobs` ne contient que deux purges et la
  vérification des battements. La remise n'est donc **absente** pour tout compte sans abonnement Stripe payant — pas
  en échec, pas mal planifiée : elle n'existe pas. `get_balance` annonce pourtant `next_reset_at` au 1er du mois suivant.
- **Correctif** : `CreditService.remettre_soldes_echus(maintenant)` remet chaque solde dont la dernière remise précède
  le 1er du mois courant (UTC), sauf les comptes dont un abonnement Stripe `active`/`trialing`/`past_due`/`unpaid`
  porte la recharge (sinon double recharge d'un abonné, ou recharge offerte à un impayé) ; la condition est revérifiée
  sous le verrou du solde (`reset_monthly(..., si_anterieure_a=)`), donc une seule remise par mois même en concurrence.
  Tâche ARQ `remise_mensuelle_soldes_task`, chaque jour à 00:11 UTC (rattrape un 1er manqué), erreurs journalisées.
- **Non fait volontairement** : aucune remise n'a été appliquée aux comptes réels (ce serait une écriture de données
  hors migration) ; elle aura lieu au premier passage de la tâche après déploiement — pour l'admin, dès le premier
  passage (dernière remise en avril).

### 1.7 Recalcul hors ligne (point 7)

Script `docs/missions/preuves-bareme/recalcul.py` (exécuté, lecture seule), sortie `recalcul_sds.json`. Chaque charge
est classée SDS / chat / BUILD par l'appel rapproché (§1.5). **Contrôle du script** : l'ancien barème recalculé égale le
montant stocké sur chaque charge (`ecart_stocke_ancien` = 0 sur les cinq exécutions). Écritures du cache : répartition
5 min / 1 h inconnue avant la migration 033 → calcul « tout à 5 min » (durée du pipeline), borne « tout à 1 h » entre
parenthèses quand elle diffère.

| Exécution (partie) | Crédits stockés = ancien barème | Nouveau barème | dont Opus ancien → nouveau | Coût au tarif public | Nouveau / coût |
|---|---|---|---|---|---|
| 182 SDS | 5 797 | **2 833** | 4 942 → 1 978 | 5,64 $ | 502 |
| 185 SDS | 8 974 | **3 980** | 8 335 → 3 341 | 7,93 $ | 502 |
| 185 BUILD (Sonnet) | 4 574 | 4 574 | — | 9,07 $ | 504 |
| 196 SDS | 8 438 | **4 911** | 5 884 → 2 357 | 9,79 $ | 501 |
| 198 SDS | 24 257 (+ 736 Haiku 5.5, non recalculable : aucun tarif) | **17 340** (17 368) | 11 525 → 4 618 | 34,41 $ | 504 |
| 199 SDS | 27 915 | **18 200** (18 231) | 16 180 → 6 479 | 36,33 $ | **501** |
| 199 chat | 90 | 90 (96) | — | 0,17 $ | — |

- **La 199 tombe à 18 200 crédits pour 36,33 $ de coût Anthropic recalculé, soit 501 crédits par dollar** (la règle
  donne 500 ; l'écart vient de l'arrondi supérieur par appel). Sonnet ne bouge presque pas (lectures du cache moitié
  moins chères : 11 735 → 11 721) ; Opus est divisé par 2,5.
- Le juge de la 199 (appel direct, avant les correctifs Arvelle) n'est pas dans le grand livre : 458 618 / 11 396 jetons
  → 2 578 crédits à l'ancien barème, **1 032** au nouveau (calculé).
- `executions.total_cost` de la 199 vaut 34,46 $ (coût interne au moment de l'exécution) contre 36,33 $ recalculés au
  tarif public : écart non expliqué ici (ouvert, §3).

### 1.8 Réserve du juge dans le montant Opus (point 8) — migration `034_reserve_juge_opus`

- **Correctif** :
  - `estimer()` ajoute au montant proposé la **réserve du juge** : l'estimation que le routeur fera de l'appel du juge
    (`credits_estimes_appel`, même formule), pour un SDS de `CARACTERES_SDS_RESERVE_JUGE` = 1 000 000 caractères
    (la 199 en a fait évaluer 971 k), grille comprise. 0 si la porte est coupée ou si le juge n'est pas servi par le
    modèle à opt-in. `credits_estimes = credits_marcus_estimes + credits_reserve_juge`. Au nouveau barème :
    calcul exécuté sur les tarifs de `dh_ui_correctifs` après migration, même fonction que le serveur :
    Opus 384 crédits par appel de Marcus, × 7 = 2 688 ; réserve du juge **1 322** ; **montant proposé 4 010
    crédits** (avant : 6 720 = 7 × 960, sans le juge). Repli Sonnet : 1 344 (inchangé). L'appel du juge sur un SDS
    de la taille de la 199 serait estimé à 1 293 crédits : la réserve le couvre. (`estimer()` lui-même n'a pas pu
    être appelé sur la base réelle : sans clé Anthropic, le routeur refuse de s'initialiser — `routage_par_tache
    ['marcus/wbs']` ; il l'est dans les tests.)
  - `opus_consents.credits_reserve_juge` trace la réserve acceptée (0 pour un refus et pour les consentements d'avant,
    qui gardent leur comportement).
  - `verifier_pour_appel(..., agent_type)` : les autres appels Opus tiennent dans `plafond − max(réserve, consommé par
    le juge)` ; le juge tient dans `plafond − tout le consommé`. Le total ne dépasse jamais le plafond. Le juge est
    reconnu par `credit_transactions.agent_type = 'juge_qualite'` (colonne de la migration 033, posée par le routeur).
  - Carte de consommation du studio et pause Opus : alerte, supplément proposé et « manque » se calculent sur la part
    des autres appels (`plafond_autres`, `consommes_autres`, `reserve_juge` ajoutés à la réponse).
  - Écran de consentement : le texte dit « dont N crédits réservés à la relecture du SDS par le juge de qualité, qui
    juge toujours avec Opus » ; version du texte `gl22-v1-20261024` → `gl22-v2-20261214` (serveur et frontend).
- **Cas de la 199** (à l'ancien barème, celui de la 199 : le mécanisme n'en dépend pas) : plafond 18 489 + réserve,
  16 180 consommés par les autres, SDS de 971 k caractères → le juge est servi par Opus, sans avis de repli ni marque
  `degraded`. Contrôles négatifs : un appel de Marcus estimé à 2 500 est refusé (plafond) bien qu'il tienne dans le
  total, et le juge passe avec la même estimation ; réserve de 100 crédits → repli Sonnet annoncé (avis, marque
  `opus_repli_sonnet`) ; consentement sans réserve → comportement d'avant.

### 1.10 Packs de recharge (point 9) — inventaire (lu, `grep` exécuté)

- **Stripe** : `stripe_service.create_checkout_session` crée uniquement des sessions `mode="subscription"`
  (prix `STRIPE_PRICE_ID_PRO` / `STRIPE_PRICE_ID_TEAM`) et `mode="setup"` (carte du Free). Clé publiable `pk_test_…`
  dans `backend/.env` : mode test.
- **Routes** (`/api/billing`) : `balance`, `usage`, `checkout` (abonnement), `portal`, `cancel`, `webhook`. Aucune
  route d'achat ponctuel.
- **Webhook** : abonnements (`customer.subscription.*`), `invoice.payment_succeeded` (recharge au renouvellement
  seulement, `subscription_cycle`), `invoice.payment_failed`. Rien sur `checkout.session.completed` en mode
  `payment`. Déduplication par la clé primaire de `stripe_events` (déjà en place, réutilisable).
- **Tables** : `credit_balances.overage_credits` existe et compte dans `available`, mais **aucun code ne l'écrit**
  (`grep overage_credits` : lecture dans `get_balance` et initialisation à 0 seulement). Pas de table d'achats.
- **Conclusion : le mécanisme n'existe pas.** Ce qu'il faudrait construire (non construit) :
  1. catalogue en configuration (`packs_credits` : 1 500 / 10 €, 5 000 / 30 €, 20 000 / 110 €, HT, paliers pro et
     team) et un prix Stripe ponctuel par pack, créé en mode test d'abord ;
  2. route `POST /api/billing/packs/{pack}/checkout` : refus pour le Free (403) et pour un compte sans abonnement
     actif ; session `mode="payment"`, `metadata` = compte + pack, `client_reference_id` ;
  3. webhook `checkout.session.completed` (et `checkout.session.async_payment_succeeded`) : vérifier le prix et le
     montant payé contre le catalogue, **idempotence** par `stripe_events` + contrainte unique sur l'identifiant de
     la session dans une table `achats_credits` (compte, pack, crédits, montant, session, date) ;
  4. écriture du crédit sous le verrou du solde : `overage_credits += crédits` + ligne de journal
     (`transaction_type = 'topup'`, crédits négatifs ou colonne dédiée) ; `verify_ledger` à adapter ;
  5. règle de vie : la remise mensuelle (§1.6) remet `used_credits` à 0 et ne touche pas `overage_credits` — mais
     l'ordre de consommation (inclus d'abord, puis pack) et la durée de validité d'un pack ne sont fixés nulle part :
     **à décider par Sam** (et à écrire dans les CGV : validité, non-remboursement, TVA, facture) ;
  6. remboursement / litige Stripe (`charge.refunded`, `charge.dispute.created`) : retrait des crédits non consommés.

### 1.9 Tests rouges puis verts

Les 4 fichiers `tests/test_bareme_*.py` copiés seuls dans la copie de base `419a738` (sortie brute :
`preuves-bareme/tests_rouges_base_419a738.txt`), puis lancés sur la branche :

| Fichier | Base `419a738` | Branche |
|---|---|---|
| `test_bareme_1_tarifs.py` (points 2, 4) | 7 échecs, 1 vert (la garde du coût interne USD du routeur : déjà aligné le 11/12, attendu) | 8 verts |
| `test_bareme_2_cache_reflexion.py` (point 3) | erreur de collecte (`CacheTarifError` absent) | 8 verts |
| `test_bareme_3_remise_mensuelle.py` (point 6) | 9 échecs | 9 verts |
| `test_bareme_4_reserve_juge.py` (point 8) | 9 échecs | 9 verts |
| `test_cache_tokens_persistes.py` (attendus mis à jour) | — | 5 verts |

Honnêteté sur le rouge : sur la base, les contrôles négatifs échouent aussi, mais **pour une raison de
construction** (colonne, fonction ou argument absents), pas parce que le comportement négatif était faux ; ils ne
prouvent donc la discrimination que sur la branche, où chaque contrôle négatif passe alors que le cas positif voisin
change de résultat.

---

## 2. Ce qui ne s'est pas confirmé

- « Exécution 185 : soit des appels non débités, soit des doublons » (protocole du 08/12) : **ni l'un ni l'autre**. 102
  appels, 102 charges, rapprochées une à une ; l'écart venait de `llm_interactions.tokens_output` (total au lieu de la
  sortie) avant `7949931`.
- « La remise ne semble pas passer » : elle ne passe pas parce qu'**elle n'existe pas** hors du webhook Stripe — ce
  n'est ni un échec ni un défaut de planification.

## 3. Ouvert

- **Estimation de Marcus sous-dimensionnée** (lu, calculé) : le montant proposé suppose 7 appels de Marcus, alors que
  sur la 199 Opus a servi 25 appels (Sophie, Olivia, Emma, Marcus) pour 16 180 crédits contre 6 720 proposés (5
  suppléments acceptés dans le fil). Au nouveau barème : 6 479 consommés contre 2 688 proposés pour Marcus. Le
  consentement couvre en pratique tous les agents servis par Opus. À trancher par Sam (formule mesurée, ou consentement
  par agent).
- Comptes Stripe : `get_balance` annonce `next_reset_at` au 1er du mois, alors que leur recharge suit la date de
  facturation Stripe. Non touché.
- Réservation en cours au moment d'une remise : son règlement corrige `used_credits` de la différence (estimation →
  mesuré) après la remise ; l'écart reste borné par l'estimation, non traité.
- Tours de chat débités sans `execution_id` (196) ; `executions.total_cost` de la 199 (34,46 $) contre 36,33 $ recalculés.
- Constantes de coût USD hors `model_pricing` : `budget_service._FALLBACK_PRICING` (15/75, 3/15, utilisé si le YAML est
  illisible), `pm_orchestrator._calculate_cost` et `utils/cost_calculator.py` (sans appelant). Hors du débit des crédits.
- Tarifs publics non relus en ligne par cette mission ; le test de garde porte la source relevée dans le dépôt.

## 4. Non fait, et pourquoi

- **Packs de recharge (point 9) : non construits**, conformément à la fiche, car **aucun mécanisme d'achat de
  crédits n'existe** (inventaire, §1.10). Aucun produit ni prix créé dans Stripe, même en mode test.
- Remise des soldes réels (admin compris) : non appliquée à la main ; la tâche planifiée le fera (§1.6).
- Constantes de coût USD hors du débit (`budget_service._FALLBACK_PRICING`, code mort de l'orchestrateur et de
  `cost_calculator`) : non touchées, hors périmètre du débit des crédits.
- Estimation de Marcus (7 appels) : non modifiée, décision de Sam (§3).
- Aucune exécution SDS ou BUILD pour mesurer le nouveau barème en conditions réelles : interdit par la fiche ; le
  recalcul hors ligne (§1.7) en tient lieu.

## 5. Ce qui change pour un client

**Crédits d'un SDS, avant → après** (recalcul hors ligne exécuté, §1.7, mêmes jetons) :

| SDS | Avant | Après | Variation |
|---|---|---|---|
| 182 (Opus + Sonnet) | 5 797 | 2 833 | − 51 % |
| 185 (SDS seul) | 8 974 | 3 980 | − 56 % |
| 196 | 8 438 | 4 911 | − 42 % |
| 198 (grand SDS, Elena par lots) | 24 257 (+ 736 Haiku) | 17 340 | − 29 % |
| 199 (Arvelle) | 27 915 | 18 200 | − 35 % |
| BUILD de la 185 (Sonnet seul) | 4 574 | 4 574 | 0 |

La baisse vient d'Opus (divisé par 2,5) ; Sonnet ne change presque pas (lectures du cache moitié moins chères) ;
un appel Sonnet seul ne bouge pas. Les modèles locaux du Free ne changent pas.

**Ce que couvrent les paliers (inchangés : Free 300 / jour en local, Pro 15 000 / mois, Team 100 000 / mois)** :
- 1 crédit = 0,002 $ de coût Anthropic : Pro = 30 $ de coût par mois, Team = 200 $.
- Pro : 3 à 5 SDS de la taille de 182-196 par mois (2 800 à 4 900 crédits), mais **pas un SDS de la taille de la
  199** (18 200) ; Team : environ 5 SDS de la taille de la 199, ou une vingtaine de petits. Réserve : ces SDS ont
  tourné avec le routage du compte admin (Team : Sophie, Olivia et Emma aussi sur Opus) ; un Pro a Sonnet par
  défaut hors Marcus, donc un SDS Pro coûte moins — non mesuré ici.
- Free : 300 crédits par jour au tarif local (0,2 / 1) = environ 1,5 million de jetons d'entrée ou 300 000 de sortie
  par jour — inchangé.
- Consentement Opus : le montant proposé passe de 6 720 à 4 010 crédits, dont 1 322 réservés au juge, qui juge
  désormais toujours avec Opus dans ce montant.
- Packs (prix du §0, non construits) : 1 500 crédits à 10 € (0,0067 € par crédit),
  5 000 à 30 € (0,006 €), 20 000 à 110 € (0,0055 €) ; à comparer au Pro, 79 € pour 15 000 (0,0053 €) — le pack
  coûte plus cher au crédit que l'abonnement, ce qui ne pousse pas à quitter l'abonnement.
