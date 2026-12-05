# Rapport F3 — Routeur par tâche : étude chiffrée et premiers essais

Mission : `docs/missions/F3_ROUTEUR_PAR_TACHE_ETUDE.md`. Branche `f3/routeur-par-tache`, répertoire
`/root/workspace/wt-routeur`. Session autonome du 05/12/2026 (soir), sans humain pour répondre : les
décisions prises seules sont listées au §8. Skill appliquée : `dh-discipline-de-preuve`.
Aucune modification du routage en production, de `llm_routing.yaml`, de `dh_ui_db`, de
`digital_humans_db`, du Spark, ni des unités `dh-ui-*` / `digital-humans-*`. Rien n'est poussé.

Convention : **mesuré** = commande exécutée, sortie dans `docs/missions/preuves-f3/` ; **lu** = code ou
document lu, non exécuté ; **supposé** = inférence, dite comme telle.

---

## 0. En une page

1. **Le WBS en un seul appel ne tient pas, même sur Opus 5.5 à son plafond.** Opus 5.5, prompt de production, conception
   révisée de l'exécution 196 : coupé au plafond absolu de sortie du modèle, **128 000 jetons**
   (`stop_reason = max_tokens`, 950 s, 3,38 $). Le découpage n'est pas une option d'économie, c'est une
   condition pour que le WBS existe (mesuré).
2. **Bolt ne remplace pas Opus/Sonnet sur les deux tâches « plausibles » essayées** (mesuré) :
   - `olivia/generate_uc` : 0/47 titres en français (Opus 57/57), 47 UC contre 57, des procédures de
     paramétrage au lieu de cas d'usage métier (lecture humaine), 1 JSON invalide sur 14 ;
   - `emma/fix_instructions` avec citation obligatoire et conception complète : 27/27 écarts déclarés
     « absent », dont **25 contredits par la citation que Bolt fournit lui-même**, 8 citations sur 27
     introuvables. Le même prompt sur Sonnet 5.5 (témoin, 0,40 $) : 0 recréation, 29/29 citations
     retrouvées à l'identique. **Le dispositif « conception complète + citation vérifiée par script »
     fonctionne ; il corrige le constat n° 6 sur Sonnet, pas sur Bolt.**
3. **Le WBS découpé sur Bolt est complet mais fragile** (mesuré, §2.5) : 172/172 composants, 0 cycle,
   0 dépendance inconnue, 0 attribution non conforme. Il a fallu trois essais, 69 appels et 13 929 s de
   calcul. En route : 13 sorties coupées à 32 000 jetons, 20 JSON invalides, 91 doublons. Bolt ne reste
   pas dans son lot, et le résultat tient au harnais du script autant qu'au modèle.
4. **Coût d'un SDS** (jetons réels de l'exécution 196 × prix publics) : **9,95 $ aujourd'hui, pour un WBS
   inutilisable** (coupé à 44 % des composants). Avec la table proposée (§3) : 8,77 $ si le WBS découpé
   tourne sur Bolt, **12,9 à 21,8 $ s'il tourne sur Sonnet 5.5** (estimation ; borne basse : une passe
   par lot ; borne haute : le volume que Bolt a réellement consommé). **Un WBS complet coûte plus cher
   que le WBS coupé d'aujourd'hui, sauf sur Bolt.**
5. Trois défauts de comptage et de prix trouvés en route (§1.2) : `tokens_output` contient entrée +
   sortie ; la table de prix du routeur date de Sonnet/Opus 4.x (surestime le coût interne de 50 % sur
   Sonnet 5.5) ; `prompt` est tronqué à 100 000 caractères dans `llm_interactions`.

Dépense Anthropic de la mission : **3,783 $** (Opus WBS 3,382 $ + témoin Sonnet 0,401 $), sous le
plafond de 5 $ (mesuré : `usage.json` et `2368_citation.sonnet.meta.json`).

---

## 1. F3.1 — Étude par tâche

### 1.1 Source et reproductibilité

- Script : `preuves-f3/etude/etude_par_tache.py`, sortie brute `preuves-f3/etude/etude_sortie.md`.
  Session ouverte en `default_transaction_read_only=on`, vérifiée par le script (assertion).
- Base : `dh_ui_db`, 2 365 lignes de `llm_interactions` (ids 1 à 2 375, 09/12/2025 → 05/12/2026).
- **Pas d'extraction de la production nécessaire** (mesuré, `preuves-f3/etude/comparaison_prod_test.txt`) :
  jusqu'à l'id 2 300, `digital_humans_db` et `dh_ui_db` ont le même nombre de lignes (2 290), les
  mêmes sommes de jetons (9 680 223 / 38 568 311) et la même empreinte md5 des (id, agent, mode).
  `dh_ui_db` contient donc la production plus les 75 appels du banc de test, dont l'exécution 196.

### 1.2 Trois défauts de mesure, trouvés et contournés (pas corrigés : hors périmètre)

1. **`tokens_output` = entrée + sortie** (mesuré). `llm_router_service.py:1651` renvoie
   `tokens_used = tokens_in + tokens_out` ; chaque agent l'enregistre comme `tokens_output` (lu :
   `salesforce_solution_architect.py:915` et les autres rôles). Vérification : sur les 442 appels qui ont
   une transaction de crédit jointe (`credit_transactions`, sortie réellement facturée),
   `tokens_output − tokens_input` est égal à la sortie facturée **442 fois sur 442**. C'est l'explication
   du constat n° 11 (WBS : 269 181 = 205 181 d'entrée + 64 000 de sortie) : un défaut d'étiquette, pas
   des tentatives répétées. Exception : les tours de chat OpenUI (`hitl_routes.py:267`) enregistrent la
   vraie sortie. Les lignes anciennes à `tokens_input = 0` ne séparent pas entrée et sortie : elles
   sont exclues des tailles et du coût (colonne « non séparables »).
2. **Table de prix périmée** (mesuré par le calcul). Le `cost_usd` journalisé du WBS du 05/12 vaut
   1,575543 $ = 205 181 × 3 $ + 64 000 × 15 $ par million : tarif Sonnet 4.x de `llm_routing.yaml`
   (`pricing`, « vérifié 2026-04-18 »). Prix publics actuels (skill `claude-api`, cache du 03/11/2026) :
   Sonnet 5.5 2 $ / 10 $, Opus 5.5 4 $ / 20 $. Le coût interne est surestimé de 50 % sur Sonnet 5.5 et de
   25 % sur Opus 5.5. Les crédits facturés au client dépendent de `model_pricing`, que je n'ai pas
   vérifié (lu seulement le nom de la table).
3. **Prompts tronqués dans le journal** (lu : `llm_logger.py:52`, `prompt[:100000]`). Les prompts du
   gap et du WBS du 05/12 sont stockés coupés à 100 000 caractères (mesuré : `length(prompt) = 100000`
   pour 2369 et 2370). Le prompt exact d'un appel long n'est donc pas rejouable depuis la base ; pour
   F3.3 je l'ai reconstruit avec le `prompt_service` du dépôt (205 489 jetons comptés par l'API contre
   205 181 facturés le 05/12 : écart de 0,15 %).

Autre constat utile au routage : **le cache Anthropic n'a rien lu sur l'exécution 196** (mesuré :
`cache_read_tokens = 0` et `cache_creation_tokens = 0` sur ses 30 transactions ; sur toute la table,
31 875 jetons lus en cache pour 531 transactions). Les appels du pipeline ont des préfixes différents :
le cache ne compte pas dans le coût d'un SDS aujourd'hui.

### 1.3 Tableau par (agent, mode) — extrait

Tableau complet (30 lignes, toutes colonnes) : `preuves-f3/etude/etude_sortie.md`. Jetons bruts ;
sortie réelle ; « tronq. » = certaine (sortie facturée = `max_tokens` réservé) + probable (sortie
exactement sur un plafond rond, sans facture jointe).

| agent/mode | classe | appels | entrée méd. / max | sortie méd. / p95 / max | durée méd. s | tronq. | coût total $ |
|---|---|---|---|---|---|---|---|
| olivia/generate_uc | répétitif cadré | 1 031 | 608 / 2 351 | 3 860 / 12 154 / 20 247 | 42 | 0+1 | 32,49 |
| marcus/design | raisonnement d'architecte | 109 | 13 733 / 41 459 | 22 338 / 84 364 / 106 825 | 244 | 1+0 | 39,18 |
| marcus/gap | raisonnement d'architecte | 43 | 46 062 / 167 786 | 23 952 / 51 274 / 70 792 | 205 | 0 | 15,22 |
| marcus/wbs | longue sortie structurée | 35 | 61 899 / 205 181 | 48 408 / 90 636 / 174 568 | 414 | 4+3 | 27,09 |
| marcus/patch | longue sortie structurée | 48 | 10 400 / 44 250 | 10 554 / 49 607 / 61 104 | 129 | 0+2 | 4,62 |
| emma/analyze | longue sortie structurée | 56 | 20 101 / 37 088 | 15 129 / 55 942 / 64 082 | 220 | 0+2 | 12,92 |
| emma/fix_instructions | vérification | 47 | 2 455 / 4 347 | 9 236 / 44 099 / 81 558 | 124 | 0 | 5,95 |
| sophie/extract_br | longue sortie structurée | 64 | 1 512 / 3 368 | 5 770 / 15 255 / 19 405 | 71 | 0+1 | 5,39 |
| aisha/spec | longue sortie structurée | 39 | 9 410 / 35 255 | 16 290 / 43 807 / 45 728 | 158 | 0+3 | 5,54 |
| elena/spec | longue sortie structurée | 39 | 9 172 / 76 600 | 28 229 / 55 110 / 55 335 | 238 | 0+4 | 8,37 |
| jordan/spec | longue sortie structurée | 38 | 9 558 / 35 557 | 11 398 / 22 994 / 31 788 | 151 | 3+3 | 2,94 |
| lucas/sds_strategy | longue sortie structurée | 38 | 6 987 / 29 475 | 13 723 / 42 804 / 49 416 | 143 | 2+1 | 3,39 |
| sophie, marcus/chat_openui | conversation | 25 | ≈ 3 800 / 6 445 | ≈ 700 / 2 220 / 4 000 | 14–19 | 0 | 0,15 |
| emma/write_sds | mécanique (sans modèle depuis août) | 34 | — | — | 1 | — | 5,15 (ancien) |
| diego, zara/build ; elena/test ; raj/build* | répétitif cadré / vérification (BUILD) | 610 | — | — | — | 12 (diego) | données surtout anciennes, non séparables |

Taux d'échec : nul partout côté SDS ; côté BUILD, `raj/build_v2_phase1` 118/324 et `elena/test` 57/125
(échecs du BUILD de l'été, pas des modèles).

### 1.4 Classement des tâches (jugement, argumenté)

- **Raisonnement d'architecte** — `marcus/design`, `marcus/gap`, `marcus/as_is`, `marcus/fix_gaps` :
  décisions d'architecture, arbitrages, peu de répétition. C'est 56 % du coût historique de la classe
  « Marcus » et la vitrine du SDS.
- **Longue sortie structurée** — `marcus/wbs`, `marcus/patch`, `emma/analyze`, `sophie/extract_br`,
  les quatre experts (`aisha`, `elena`, `jordan`, `lucas`) : JSON long, découpable par section.
  C'est là que se trouvent **toutes les troncatures certaines** (WBS 64 000, Jordan et Lucas 16 000 sur
  l'exécution 196).
- **Répétitif cadré** — `olivia/generate_uc` (14 appels par SDS, entrée < 2 400 jetons), BUILD.
- **Vérification** — `emma/fix_instructions`, `emma/validate*`, Raj.
- **Conversation** — chats OpenUI.
- **Mécanique** — `emma/write_sds` (assemblage par script depuis août : « build_sds (no LLM) »).

---

## 2. F3.3 et F3.4 — Essais

### 2.1 Cadre commun

- Entrées réelles de l'exécution 196, en lecture seule : conception révisée 1222 (sauvegarde
  `essai-anthropic-20261205/apres-revision/`), analyse d'écarts 1224, contraintes du projet 135 (vides),
  prompts et réponses d'Olivia et d'Emma (`preuves-f3/*/entrees/`).
- Bolt appelé comme le routeur (lu : `llm_router_service.py:1010`) : `/v1/chat/completions`,
  `chat_template_kwargs.enable_thinking = false`.
- Anthropic appelé avec le SDK, en flux, paramètres du code (pas de température, réflexion par défaut).

- Toutes les métriques des essais sont calculées par script (`evaluer.py`, `comparer_wbs.py`,
  `inventaire.py`) ; les jugements qualitatifs ajoutés à la main sont signalés comme tels.

### 2.2 F3.4 — `olivia/generate_uc` sur Bolt (14 appels de l'exécution 196, prompts à l'identique)

Script `preuves-f3/essais/essai_bolt.py olivia`, sorties `essais/sorties/olivia/`, évaluation
`essais/sorties/olivia/evaluation.md` (mesuré). Référence : les 14 réponses d'Opus 5.5 du 05/12.

| | Opus 5.5 (05/12) | Bolt |
|---|---|---|
| JSON valides | 14/14 | 13/14 (2347 : `Invalid \escape`) |
| UC produits | 57 | 47 |
| titres d'UC en français | 57/57 | **0/47** |
| critères d'acceptation par UC (moy.) | 3,65 (liste Given/When/Then) | 2,06, et sous forme d'objet, pas de liste : 0 UC conforme au format G/W/T |
| objets Salesforce cités, recouvrement avec Opus (Jaccard moyen par BR) | — | 0,25 |
| durée (somme / médiane) | 1 070 s / 72 s | 489 s / 31 s |
| coût API | 1,19 $ | 0 $ |

Lecture humaine de trois réponses (jugement, pas une métrique) : Bolt écrit des procédures de
paramétrage (« Configurer le champ… ») là où Opus écrit des cas d'usage d'un acteur métier. Le prompt
d'Olivia ne fixe pas la langue : prompt système du code en anglais (lu :
`salesforce_business_analyst.py:272`, c'est lui qui part au routeur, pas le `system_prompt` de
`olivia_ba.yaml` qui contient « écrire dans la langue du client »), et aucune consigne de langue dans le
prompt utilisateur stocké (mesuré : 0 occurrence de « langue », « français », « French »). Opus suit la
langue des BR, Bolt non. Le rejeu a utilisé ce même prompt système. **Une consigne de langue explicite pourrait corriger les titres ; je ne l'ai pas
essayée** (§6). Elle ne corrigerait ni le nombre d'UC, ni le format des critères, ni le cadrage.

**Conséquence directe pour la production** (lu : `llm_routing.yaml`, `tier_overrides.free`) : le tier
Free route **déjà** Sophie et Olivia sur ce modèle (« Nemotron 3.5 Lightning », remplacé par Bolt le
22/11), avec la décision de Sam du 03/09 : « on fera des tests et on verra le vrai rendu ; si ce n'est
pas au niveau on passera sur Sonnet ». Cet essai est le premier test chiffré de ce rendu sur Olivia : il
n'est pas au niveau.

### 2.3 F3.4 — `emma/fix_instructions` sur Bolt, avec la variante « citation obligatoire »

Script `essais/essai_bolt.py emma` et `essais/temoin_sonnet_citation.py`, évaluation
`essais/sorties/emma/evaluation.md` (mesuré). Trois variantes sur les appels 2363 et 2368 du 05/12 :

- **identique** : le prompt du 05/12 à l'octet ;
- **citation** (2368) : le même prompt, plus la conception révisée complète (JSON compact) et la règle
  « pour chaque écart, donne `statut` ∈ {present, incomplet, absent} et une `citation` copiée mot pour
  mot de la conception ; si le composant est défini, ne le recrée pas ». La citation est vérifiée par
  script (recherche à l'identique après normalisation des espaces) : c'est elle qui rend la réponse
  contrôlable.

| appel | sortie | écarts | recréations d'un composant déjà défini | faux « sans définition » | statuts / citations |
|---|---|---|---|---|---|
| 2363 | Sonnet 5.5 (05/12) | 33 | 10 | 0 | — |
| 2363 | Bolt identique | 33 | 12 | 0 | — |
| 2368 | Sonnet 5.5 (05/12) | 29 | 24 | 4 | — |
| 2368 | Bolt identique | 29 | 22 | 0 | — |
| 2368 | **Bolt citation** | 27 | 25 | 0 | 27 « absent » ; **25 contredits par sa propre citation** ; citations retrouvées 19/27 |
| 2368 | **Sonnet 5.5 citation** (témoin) | 29 | **0** | 0 | 26 present, 2 incomplet, 1 absent ; citations retrouvées **29/29** ; 0 statut incohérent (6 écarts sans nom visé identifiable par le script) |

Lecture :

- Sur le prompt actuel, Bolt et Sonnet se valent (et se trompent pareil) : le défaut du constat n° 6
  vient de l'**entrée** — `_build_fix_instructions_input` ne passe que des listes de noms, sans les
  définitions (lu) — pas du modèle.
- Quand on donne la conception et qu'on exige une citation, **Sonnet ne recrée plus rien** et ses
  deux « incomplet » désignent de vrais manques de la conception révisée : les flux lisent
  `Parametre_SLA__mdt.Create_Task_On_Warning__c` et `SLA_Breach__c.Resolved__c`, et écrivent
  `Warning_Threshold_Percent__c`, alors que le modèle de données ne définit aucun champ des deux premiers
  noms et définit `Warning_Threshold_Pct__c` (mesuré : `essais/verifier_champs_1222.py`,
  sortie `essais/sorties/emma/verification_champs_1222.txt` ; seul `Warning_Threshold_Pct__c` est défini). Le seul « absent » (`BotVersion`) est
  exact (0 occurrence dans la conception). Ce sont trois défauts de la conception révisée, à transmettre.
- **Bolt cite la définition et déclare quand même le composant absent** (25 fois sur 27), et fabrique
  8 citations sur 27 (enveloppe `"metadata_type": …` inventée). Il recrée les trois flux de jalon SLA
  du constat n° 6 en citant leur définition.
- La métrique « recréations » compte aussi des objets standard (`Contract`, `Order`…) que la
  conception mentionne : elle est bruitée sur ces lignes-là ; elle ne l'est pas sur les trois flux, qui
  sont le cœur du constat.

Coût du témoin : 130 734 jetons d'entrée, 13 973 de sortie, 75,5 s, **0,401 $** (Sonnet 5.5). À
comparer aux 0,33 $ des deux appels `fix_instructions` du 05/12 : le dispositif multiplie l'entrée par 48 (2 751 → 130 734 jetons sur 2368, à cause de la conception complète) mais reste sous 0,50 $ par appel. Bolt : 86 969 jetons d'entrée (son
tokenizer compte 33 % de jetons de moins sur le même texte), 15 196 de sortie, 381 s.

### 2.4 F3.3 (b) — WBS en un appel sur Opus 5.5

Script `preuves-f3/wbs/wbs_opus.py`, sorties `wbs/sorties/opus/` (mesuré).

- Prompt de production rendu par `PromptService` du dépôt (`marcus_architect.yaml`, mode `wbs`) avec
  l'analyse d'écarts 1224, la **conception révisée** 1222 et les contraintes du projet 135 ; système
  reconstitué (règles client du YAML + phrase du code, voir §8 décision 4).
- `claude-opus-5-5`, `max_tokens = 128 000` (plafond de sortie du modèle, documenté dans la skill
  `claude-api`), flux, sans température.
- **Résultat : 205 489 jetons d'entrée, 128 000 de sortie, `stop_reason = max_tokens`, 950 s,
  3,382 $.** JSON invalide (coupé). 206 471 caractères.
- Récupération de la plus longue tête valide (`recuperer_tronque.py`, résultat marqué
  `_statut: tronqué_récupéré`, jamais présenté comme un WBS valide) : 5 phases, 44 tâches ; ni
  jalons, ni allocation, ni chemin critique, ni risques (ils viennent après dans le format demandé).

Ce que ça prouve : **sur cette conception, la sortie complète du WBS au format actuel dépasse
128 000 jetons**. Ce n'est pas un défaut de `max_tokens` dans le code (64 000 aujourd'hui) qu'on
corrigerait en le relevant : aucun modèle Anthropic actuel ne sort plus de 128 000 jetons par appel.
Le format est verbeux (une `implementation_spec` complète par tâche) et la tâche est trop grosse pour
un appel. Le découpage est obligatoire, quel que soit le modèle.

Ce que ça ne prouve pas : la qualité d'un WBS Opus *découpé* (non essayé, §6 : budget).

### 2.5 F3.3 (a) — WBS découpé par section sur Bolt

Script `preuves-f3/wbs/wbs_bolt.py` (principe en tête du fichier), filtre `filtrer_hors_lot.py`,
sorties `wbs/sorties/bolt/` : réponses brutes de chaque appel (`brut/`), journaux des trois essais,
`journal_appels.json`, `journal_dependances.txt`, `wbs_bolt.json` (assemblé), `wbs_bolt_filtre.json`
(hors lot retiré) et son journal. Tout mesuré.

**Protocole** : 172 composants en 24 lots par catégorie, dans l'ordre données → sécurité →
automatisations → Agentforce → interface. Chaque lot reçoit le texte intégral de la conception de ses
composants, les écarts qui les citent, la liste de tous les noms du projet et le bloc de règles de
production du WBS (agents, types, attribution, critères), recopié de `marcus_architect.yaml`. Contrôle
de complétude par script après chaque réponse, avec relance des seuls manquants (2 relances au
plus). Une réponse coupée n'est jamais acceptée : le lot est coupé en deux. Puis un lot transverse
(tests, déploiement, données, documentation), contrôlé lui aussi : chaque classe et chaque
déclencheur Apex doit avoir son test. Enfin, assemblage, numérotation et dépendances par script.

**Déroulé — trois essais, dont deux arrêts** :

1. Essai 1 arrêté par moi au premier lot : deux objets JSON à la suite. J'ai ajouté la fusion et le
   dédoublonnage.
2. Essai 2 arrêté **par le protocole** (exception voulue, pas de repli). Un lot réduit au seul
   composant `Knowledge__kav` (le type d'article Knowledge) sort encore 32 000 jetons : **73 tâches
   pour un composant**, qui débordent sur les flux, les profils, les applications et les rapports.
3. Essai 3 avec une règle **ajoutée et annoncée** : quand un lot d'un seul composant est coupé, on garde
   les tâches complètes écrites avant la coupure (événement journalisé). Il a d'abord buté sur un défaut
   de mon script de récupération (accolade fermante orpheline), corrigé et commité, puis il est allé
   au bout en reprenant les réponses déjà obtenues (même prompt à l'octet).

**Coût réel de l'essai sur Bolt** (somme des essais 1 à 3, appels réellement faits) : 69 appels,
**13 929 s d'appel cumulées** (≈ 3 h 52 de calcul Bolt, 3 appels en parallèle sur un Bolt partagé
avec l'autre session), environ **1 h 32 de temps réel** de 18 h 32 à 20 h 04, arrêts compris.
535 761 jetons d'entrée et 779 150 de sortie (tokenizer de Bolt). 0 $ d'API.

**Fiabilité de Bolt sur cette tâche** (mesuré, `journal_appels.json` et journaux console) :

- **13 sorties coupées à 32 000 jetons**, dont 4 lots d'un seul composant ;
- **20 JSON invalides** relancés ;
- 6 réponses faites de deux objets JSON à la suite ;
- **91 tâches en double** retirées par le dédoublonnage du script ;
- les mêmes lots débordent d'un essai à l'autre. La cause visible est que Bolt ne reste pas dans son
  lot : il reçoit la liste de tous les noms (pour les dépendances) et construit aussi des composants
  d'autres lots, parfois en étiquetant lui-même la tâche « (doublon) ».

**Résultat assemblé** (`wbs_bolt.json`, mesuré par `comparer_wbs.py`) :

- 240 tâches, 6 phases ; **172/172 composants couverts**, toutes catégories et tous types à 100 % ;
- le contrôle des tests Apex passe du premier coup : 15 classes et déclencheurs, chacun avec sa tâche
  de test ;
- **0 dépendance inconnue, 0 auto-dépendance, 0 cycle** (31 cycles rompus et 51 arêtes vers une
  catégorie postérieure écartées par l'assemblage, journalisés) ;
- 0 attribution non conforme à la table, 0 type inconnu du BUILD ;
- **184 violations de l'ordre du BUILD** sur 820 dépendances (22 %). Une tâche dépend d'une autre que le
  BUILD exécute dans une phase **postérieure** : par exemple un flux (phase 4) qui dépend d'un jeu
  d'autorisations (phase 5). 42 de ces violations pointent vers la sécurité. C'est structurel :
  l'ordre demandé par la mission (sécurité en 2ᵉ) n'est pas celui de `phased_build_executor` (sécurité
  en 5ᵉ, après les flux et l'interface ; lu : `TASK_TYPE_TO_PHASE`). Les dépendances sont posées par mon
  script (composants cités ou nommés dans le texte de la tâche), pas par Bolt : ce chiffre mesure surtout
  ce conflit d'ordre, pas le modèle.

**Filtre hors lot** (décision 9) : 8 tâches retirées, complétude inchangée (172/172). Deux défauts de
**mon** filtre, vus sur ses propres mesures avant de conclure et corrigés : le report des
dépendances vers les tâches restantes créait 4 cycles (des tâches sœurs dépendaient l'une de l'autre)
et des arêtes vers une catégorie postérieure. Version finale : 0 cycle ; elle reste plus bruitée que le
WBS assemblé (266 violations d'ordre, car une dépendance vers une tâche retirée qui portait 6 files
devient 6 dépendances). **Le WBS de référence pour la comparaison est donc `wbs_bolt.json`**, le
filtré n'étant qu'un contrôle.

**Contenu des tâches** (métriques par script, puis lecture de quelques tâches par moi) :

- `implementation_spec` jamais vide, mais médiane de 600 caractères contre 2 317 pour Opus ;
- `DONE WHEN` / `VERIFIED BY` présents sur 232/240 ;
- noms en français 204/240 ;
- 55 composants portés par au moins deux tâches de construction (19 après le filtre) : risque de double
  déploiement au BUILD ;
- les tâches de construction reprennent fidèlement la conception, qu'elles reçoivent en entier. Par
  exemple `ResponseProposalAction` : entrées, refus, garde-fou, troncature, empreinte SHA-256, comme dans
  la conception ;
- les tâches de test du lot transverse sont génériques. 59 tests, dont des « tests » de processus de
  droits, de jalons, d'actions rapides ou de prompts avec un objectif de couverture de 80 % qui n'a pas de
  sens pour ces métadonnées ; 5 tâches transverses n'ont aucune dépendance.

### 2.6 F3.3 — comparaison (sortie brute : `preuves-f3/wbs/comparaison.md`)

| critère | Bolt découpé | Opus 5.5, un appel à 128 k (tête récupérée) | Sonnet 5.5, un appel à 64 k (05/12) |
|---|---|---|---|
| WBS complet et valide | oui, après 3 essais | **non** : coupé, JSON invalide | **non** : coupé |
| composants couverts / 172 | **172 (100 %)** | 171 (99 %) dans 44 tâches | 76 (44 %) |
| Flow / Apex / prompts / LWC / rapports | 21/21, 12/12, 3/3, 3/3, 13/13 | 21/21, 12/12, 3/3, 3/3, 13/13 | 6/21, 3/12, 0/3, 0/3, 0/13 |
| dépendances inconnues / cycles | 0 / 0 | 0 / 0 | 0 / 0 |
| violations de l'ordre du BUILD | 184 / 820 (22 %) | 25 / 124 (20 %) | 6 / 47 (13 %) |
| références implicites satisfaites | 258/329 (78 %) | 157/179 (88 %) | 51/62 (82 %) |
| attribution non conforme | 0 | 5 (Aisha sur `dev_data_model`, Marcus sur doc) | 1 |
| spécification médiane par tâche | 600 car. | 2 317 car. | 1 756 car. |
| jalons, chemin critique, risques | non produits (hors protocole des lots) | absents (coupés) | absents (coupés) |
| durée | 13 929 s d'appel, ≈ 1 h 32 réelles | 950 s | 372 s (appel 2370) |
| coût API | 0 $ | 3,38 $ | 1,05 $ (05/12) |

Ce que la comparaison établit :

- **Seul le découpage a produit un WBS complet.** Sur la couverture, Bolt découpé fait aussi bien
  que la tête d'Opus, qui couvre 171 composants en 44 tâches mais n'a jamais fini.
- **Opus écrit des tâches plus riches et regroupe davantage** (3,9 composants par tâche contre 1,8
  pour Bolt, sur ses 170 tâches de construction). Ses dépendances, posées par le modèle, satisfont un peu plus de références (88 %
  contre 78 %).
- **Bolt, découpé, est utilisable mais pas fiable sans le harnais du script.** Il a fallu 13 coupures,
  20 relances JSON, 91 doublons retirés et une règle de récupération ajoutée en cours d'essai. Le
  résultat dépend de ce harnais autant que du modèle.

Ce qu'elle n'établit pas : la qualité d'un WBS découpé sur **Sonnet ou Opus**. C'est la comparaison
qui manque pour choisir le modèle du WBS (§6) ; je ne l'ai pas faite faute de budget (estimation au §3).

---

## 3. F3.2 — Table de routage proposée

**Proposition seulement** : rien n'est appliqué, `llm_routing.yaml` n'est pas modifié. Colonne
« preuve » : *essayé* = mesuré dans cette mission ; *aujourd'hui* = ce que fait l'exécution 196 ;
*à essayer* = non mesuré.

| tâche | classe | modèle | repli annoncé (jamais silencieux) | limite de sortie, découpage | cache | preuve |
|---|---|---|---|---|---|---|
| `sophie/extract_br` | longue sortie structurée | Opus 5.5 | Sonnet 5.5 (`repli_sans_consentement` existant) | 32 000 (max historique 19 405) | non : un appel | aujourd'hui |
| `olivia/generate_uc` | répétitif cadré | **Sonnet 5.5** | Opus 5.5 | 8 000 → **16 000** (max historique 20 247, 1 troncature probable) | non : système de 136 caractères, sous le seuil de 4 096 du routeur (lu : `llm_router_service.py:1073`) | **à essayer** sur Sonnet ; **Bolt écarté** (essayé) |
| `emma/analyze` | longue sortie structurée | Opus 5.5 | Sonnet 5.5 | 64 000 (max 64 082 : 2 troncatures probables) → découpage par lot d'UC à prévoir | — | aujourd'hui |
| `marcus/design` | raisonnement d'architecte | Opus 5.5 | aucun : échec franc (vitrine, décision du 29/04) | 64 000 → **128 000 en flux** (appel 533 à 62 439, max historique 106 825) ; découpage par section si la conception grossit | — | aujourd'hui (limite : lu et mesuré) |
| `marcus/gap` | raisonnement d'architecte | Sonnet 5.5 | Opus 5.5 | 64 000 (max 70 792) | entrée de 168 k : cache utile seulement si la conception est relue juste après (patch, WBS) | aujourd'hui |
| `marcus/patch` | longue sortie structurée | Sonnet 5.5 | Opus 5.5 | 64 000 | idem | aujourd'hui |
| `marcus/wbs` | longue sortie structurée | **découpage obligatoire** par lots (script : complétude, dépendances, ordre, relances). Modèle : **Sonnet 5.5 à essayer** ; Bolt possible avec le harnais | pas de repli de modèle : un lot coupé est redécoupé ; un lot qui échoue arrête le WBS, nommément | **32 000 par lot**, jamais un appel unique (essayé : 128 000 ne suffit pas) | **oui** : les règles (≈ 3 k jetons) et la liste des noms sont identiques sur les 25 lots | découpage essayé sur Bolt ; un appel essayé sur Opus (échec) |
| `emma/fix_instructions` | vérification | **Sonnet 5.5 + variante citation** (conception complète, `statut` + `citation` vérifiée par script) | Opus 5.5 | 32 000 | **oui** : la conception complète est la même pour les deux appels d'une exécution | **essayé** (témoin Sonnet : 0 recréation, 29/29 citations) ; **Bolt écarté** |
| `aisha`, `elena/spec` | longue sortie structurée | Sonnet 5.5 | Opus 5.5 | 64 000 (Elena : max 55 335) | — | aujourd'hui |
| `jordan/spec`, `lucas/sds_strategy` | longue sortie structurée | Sonnet 5.5 | Opus 5.5 | **16 000 → 32 000** (troncature **certaine** sur l'exécution 196 : 16 000/16 000 facturés) | — | troncature mesurée ; correction à faire |
| `sophie`, `marcus/chat_openui` | conversation | Sonnet 5.5 | — | 4 000 (`openui_chat.py:52`) | historique de conversation : cache naturel | aujourd'hui ; Haiku à essayer |
| `emma/write_sds` | mécanique | script (sans modèle) | — | — | — | aujourd'hui |
| BUILD (`diego`, `zara`, `raj`, `elena/test`) | répétitif cadré / vérification | hors des essais | — | — | — | non étudié ici : le BUILD n'a jamais tourné de bout en bout |

**Confidentialité — « contenus qui ne quittent pas le Spark »** (jugement, argumenté) :

- Le seul modèle qui reste sur le Spark est Bolt. Les profils de calibration passent par ModelArk
  (BytePlus, Singapour ; lu : `llm_routing.yaml`, `base_url_dsv4pro`) : c'est un nuage tiers comme
  Anthropic, pas du local.
- **Aucune tâche du SDS ne se range proprement du côté « non confidentiel »** :
  - `extract_br`, `generate_uc` et les chats reçoivent le texte du client ;
  - toutes les autres reçoivent ce qui en est dérivé (BR, UC, conception), avec des noms et des
    règles métier du client.
  
  Un drapeau de confidentialité n'a donc pas de sens par tâche. Il en a **par projet** : le profil
  « on-premise » existe déjà dans le YAML (« AUCUN fallback cloud »).
- Pour un projet marqué confidentiel, les essais disent ce qu'on y perd : Olivia et Emma ne sont pas
  au niveau sur Bolt, et le WBS découpé passe mais avec un harnais lourd. **À annoncer au client** avant
  de le promettre.

**Coût d'un SDS selon la table** (`preuves-f3/etude/cout_par_sds.py`, sortie
`cout_par_sds_sortie.md` ; jetons réels de l'exécution 196, prix publics, sans cache) :

| variante | total | dont WBS | ce qui change par rapport à aujourd'hui |
|---|---|---|---|
| aujourd'hui (05/12) | **9,95 $** | 1,05 $ (coupé, 44 % des composants) | — |
| proposée, WBS Bolt découpé | **8,77 $** | 0 $ | Olivia → Sonnet (−0,60 $), fix_instructions citation (+0,47 $), WBS → Bolt (−1,05 $) |
| proposée, WBS Sonnet découpé, borne basse | **12,88 $** | 4,11 $ | idem, WBS sur Sonnet, une passe par lot |
| proposée, WBS Sonnet découpé, au volume de Bolt | 21,77 $ | 12,99 $ | idem, avec les relances et débordements observés sur Bolt |
| proposée, WBS Opus découpé, borne basse | 16,99 $ | 8,22 $ | — |

Hypothèses (toutes des estimations, pas des mesures) :

- un autre modèle produit le même nombre de jetons que celui de l'exécution 196 ;
- Olivia sur Sonnet = jetons d'Opus × prix Sonnet ;
- WBS découpé : jetons de Bolt × 1,503 (rapport des tokenizers, mesuré sur un texte de 130 k
  jetons) ; la borne basse prend les 25 premiers appels et une sortie égale à la taille du WBS gardé.

Le cache des règles et de la liste des noms du WBS n'est pas compté, et le relèvement des limites de
Jordan et Lucas ne l'est pas non plus.

---

## 4. Ce qui est fait et prouvé

| affirmation | preuve (exécutée) |
|---|---|
| `tokens_output` des agents = entrée + sortie | 442/442 égalités avec `credit_transactions` (`etude_sortie.md`, en-tête) |
| `dh_ui_db` = production jusqu'à l'id 2 300 | `comparaison_prod_test.txt` (comptes, sommes, md5) |
| table F3.1 par (agent, mode), 30 lignes, classes, troncatures, coûts | `etude_par_tache.py` → `etude_sortie.md` |
| troncatures certaines de l'exécution 196 : WBS 64 000, Jordan 16 000, Lucas 16 000 | factures = réservation (`etude_sortie.md`) |
| coût de l'exécution 196 : 9,95 $ au prix public | `cout_par_sds_sortie.md` |
| WBS en un appel impossible, même sur Opus 5.5 à 128 000 | `wbs/sorties/opus/usage.json` (`stop_reason: max_tokens`) |
| WBS découpé sur Bolt : 172/172, 0 cycle, 0 dépendance inconnue | `comparaison.md`, contrôle de complétude exécuté après chaque lot (`journal_appels.json`, événements `controle`) |
| Bolt sur Olivia : en dessous d'Opus (langue, nombre d'UC, format des critères) | `essais/sorties/olivia/evaluation.md` |
| Bolt sur Emma citation : 25 contradictions sur 27 ; Sonnet citation : 0 recréation, 29/29 | `essais/sorties/emma/evaluation.md` |
| trois défauts de la conception révisée 1222 (deux champs lus par les flux et jamais définis, un nom de champ divergent) | `essais/verifier_champs_1222.py` → `verification_champs_1222.txt` |
| dépense Anthropic 3,783 $ ≤ 5 $ | `usage.json` + `2368_citation.sonnet.meta.json` |

## 5. Ce qui n'est pas confirmé

- **Olivia sur Sonnet 5.5** : proposé sur la foi du rapport qualité/prix général, non rejoué
  (≈ 0,60 $ pour les 14 appels).
- **Le WBS découpé sur Sonnet ou Opus** : seul Bolt a été essayé. Je ne sais pas si Sonnet resterait
  dans ses lots, ni ce qu'il coûterait réellement (fourchette 4,1 à 13 $ estimée).
- **La qualité « métier » du WBS Bolt** : mes métriques sont structurelles (couverture, dépendances,
  attribution). Personne n'a relu les 240 tâches comme un chef de projet. Ma lecture d'une dizaine
  d'entre elles est un échantillon.
- **Que le BUILD accepte ce WBS** : le BUILD n'a pas de type de tâche ni d'agent pour Agentforce (lu :
  `TASK_TYPE_TO_PHASE` ; aucun traitement de `GenAiPromptTemplate`, `GenAiPlugin`… dans les services).
  Les 33 tâches Agentforce de Bolt sont rangées en `dev_apex`, `dev_flow` ou `setup_permissions`.
- **Les prix** : ceux de la skill `claude-api` (cache du 03/11/2026), non revérifiés en ligne.
- **Les crédits facturés au client** (`model_pricing`) : non lus ; seul le coût Anthropic est chiffré.

## 6. Ouvert, ou non fait et pourquoi

| non fait | pourquoi | ce qu'il faudrait |
|---|---|---|
| WBS découpé sur Sonnet / Opus | budget : 1,22 $ restants après les deux appels Anthropic, quand la borne basse estimée du WBS Sonnet découpé est de 4,1 $ | rejouer `wbs_bolt.py` avec un client Anthropic (même harnais), budget ≈ 5–13 $ |
| Olivia sur Sonnet | budget et priorité (le témoin Emma était plus informatif) | 14 appels, ≈ 0,60 $, `evaluer.py` tel quel |
| Olivia sur Bolt avec consigne de langue | non prioritaire : ne corrigerait que les titres | une ligne au prompt système, 14 appels gratuits |
| jalons, chemin critique, risques du WBS découpé | hors du protocole par lots ; c'est une passe de synthèse à part | un appel de synthèse sur la liste des tâches (petit) |
| ordre de la mission contre ordre du BUILD | constaté, pas tranché : c'est une décision d'architecture | choisir un seul ordre (mission ou `phased_build_executor`) et l'écrire aux deux endroits |
| défauts trouvés en route, non corrigés (hors périmètre, aucune modification du code de production) | la fiche demande une étude | voir la liste ci-dessous |

Défauts trouvés en route (lus ou mesurés, à traiter ailleurs) :

1. `tokens_output` = entrée + sortie dans `llm_interactions` (mesuré).
2. Table `pricing` de `llm_routing.yaml` aux tarifs 4.x : coût interne surestimé de 50 % sur Sonnet 5.5,
   de 25 % sur Opus 5.5 (mesuré par le calcul).
3. `prompt[:100000]` dans `llm_logger.py` : les appels longs ne sont pas rejouables depuis la base (lu,
   puis mesuré sur 2369 et 2370).
4. Limite de sortie de 16 000 pour Jordan (`salesforce_admin.py:263`) et Lucas
   (`salesforce_trainer.py:274`) : troncature certaine sur l'exécution 196 (mesuré).
5. **Replis silencieux latents vers `gpt-4o-mini`** dans cinq rôles (`salesforce_admin.py:273`,
   `salesforce_developer_apex.py`, `salesforce_developer_lwc.py`, `salesforce_qa_tester.py`,
   `salesforce_data_migration.py`) si l'import du routeur échoue (lu, non exécuté).
6. L'entrée d'`emma/fix_instructions` ne contient que des noms, pas les définitions : cause du constat
   n° 6 (lu ; confirmé par le témoin Sonnet).
7. Le tier Free route Sophie et Olivia sur Bolt (lu) ; l'essai Olivia dit que le rendu n'est pas au
   niveau (mesuré).
8. Trois défauts de la conception révisée 1222 (§2.3, mesuré).

---

## 7. Recommandation pour Sam

Par ordre de rapport bénéfice/risque :

1. **Découper le WBS, quel que soit le modèle.** C'est la seule conclusion sans réserve : un appel unique
   ne tient pas, même sur Opus à 128 000 jetons. Le WBS d'aujourd'hui est coupé à 44 % des composants
   et sert de base au BUILD. Le harnais de `wbs_bolt.py` (lots par catégorie, complétude contrôlée
   par script, dépendances et ordre posés par script, relances, arrêt nommé) est réutilisable tel quel
   avec un autre client de modèle.
2. **Avant de choisir le modèle du WBS, rejouer ce harnais sur Sonnet 5.5** (≈ 4 à 13 $, une fois). Si
   Sonnet reste dans ses lots, le coût réel sera proche de la borne basse et le WBS plus riche que celui
   de Bolt. S'il ne vaut pas mieux que Bolt, Bolt découpé est un choix défendable : il est complet,
   gratuit, mais lent (≈ 1 h 30) et dépendant du harnais.
3. **Passer `emma/fix_instructions` à la variante citation sur Sonnet.** C'est essayé, ça corrige le
   constat n° 6 et ça rend la réponse vérifiable par script, pour +0,47 $ par SDS. À coupler avec un
   contrôle par script des citations : c'est lui qui transforme une affirmation du modèle en fait
   vérifié.
4. **Ne pas mettre Bolt sur Olivia ni sur Emma.** Et revoir le tier Free, qui y met déjà Olivia : pour
   Olivia, ta condition du 03/09 (« si ce n'est pas au niveau on passera sur Sonnet ») est remplie par
   l'essai. Sophie sur Bolt n'a pas été essayée. Ce
   qui reste à décider, c'est le coût du Free, pas la qualité.
5. **Relever les limites qui tronquent aujourd'hui** : Jordan et Lucas de 16 000 à 32 000 (troncature
   certaine), `marcus/design` à 128 000 en flux (62 439 sur 64 000 le 05/12).
6. **Corriger les trois défauts de mesure** avant de piloter un routeur sur les coûts : étiquette
   `tokens_output`, table de prix 4.x, prompts coupés à 100 000 caractères. Sans eux, le prochain
   rapport de coût repartira de chiffres faux.
7. **Trancher l'ordre de construction** (mission : sécurité en 2ᵉ ; BUILD : sécurité en 5ᵉ) et donner au
   BUILD un traitement des métadonnées Agentforce. Sinon, un WBS complet bute sur le BUILD.

Olivia sur Sonnet est la seule proposition de la table qui ne repose sur aucun essai : 0,60 $ pour la
vérifier avant de l'appliquer.

---

## 8. Décisions prises seul (pas d'humain pour répondre)

1. **Inventaire minimal au lieu de F2** : F2 n'était pas livré (à 20 h 09, seule la fiche
   `CHAINE_F2_COUVERTURE.md` existe, dans les deux arbres ; aucun rapport ni inventaire F2). `wbs/inventaire.py` construit un
   inventaire à partir des sections de la conception révisée 1222 : 172 composants (données 19, sécurité
   42, automatisations 56, Agentforce 17, interface 38), dédoublonnés par (type, nom). Contrôle de
   l'inventaire : rejoué sur le WBS du 05/12, il retrouve 76/172 et les chiffres du constat n° 10
   (Flow 6/21, ApexClass 3/12, prompts 0/3, LWC 0/3). Bruit connu : un rôle à nom de libellé
   (« Rôles commerciaux existants »).
2. **`platform_metadata_components` exclu de l'inventaire** : il porte des noms d'avant la révision
   (ex. `DH_Support_EmailToCase` contre `DH_Support_Email_To_Case` dans la section révisée) ; l'inclure
   aurait compté deux fois des composants et exigé des noms qui n'existent plus.
3. **Conception révisée (1222) comme entrée des deux WBS**, pas la conception initiale : c'est celle
   que le WBS du 05/12 a reçue, et la fiche demande la conception révisée.
4. **Prompt système du WBS reconstitué** : le système exact n'est pas journalisé. J'ai pris les règles
   client du YAML suivies de la phrase du code (`salesforce_solution_architect.py`). Le prompt
   utilisateur, lui, est rendu par le `PromptService` du dépôt ; nombre de jetons à 0,15 % du 05/12.
5. **`max_tokens = 128 000` pour l'essai Opus** : plafond du modèle ; en dessous, la question « un appel
   suffit-il ? » n'aurait pas eu de réponse.
6. **Témoin Sonnet sur la variante citation (0,40 $)** : non demandé par la fiche, mais sans lui l'échec
   de Bolt ne disait pas si le dispositif ou le modèle était en cause.
7. **Pas de WBS découpé sur Sonnet ni sur Opus** : budget. Il restait 1,22 $ après les deux appels
   Anthropic, quand les bornes basses estimées au §3 sont de 4,11 $ (Sonnet) et 8,22 $ (Opus). Je n'ai pas
   lancé un essai qui aurait dépassé le plafond de la fiche en cours de route.
8. **Essai Bolt arrêté puis relancé une fois** : le premier lot a rendu deux objets JSON à la suite ;
   j'ai arrêté l'essai, ajouté la fusion des objets, le dédoublonnage et la reprise des réponses déjà
   reçues (prompt identique à l'octet), puis relancé. Journal du premier essai conservé
   (`journal_console_essai1_arrete.txt`).
9. **Tâches « hors lot » filtrées après assemblage** : Bolt produit des tâches pour des composants
   d'autres lots (il reçoit la liste de tous les noms du projet pour les dépendances). Une tâche qui a au
   moins un composant de l'inventaire et aucun de la catégorie de sa phase est retirée et journalisée
   (8 tâches) ; une tâche sans composant inventorié est gardée (8 aussi), faute de pouvoir la juger.
10. **Règle ajoutée dans l'essai 3** : récupération des tâches complètes d'un lot d'un seul composant
    coupé à 32 000 jetons. Sans elle, le protocole de la fiche (aucune réponse coupée acceptée) s'arrêtait
    sur `Knowledge__kav` ; c'est un écart au protocole, journalisé (4 occurrences), pas un repli caché.
11. **Le WBS assemblé, pas le filtré, sert de référence** : après correction de deux défauts de mon
    filtre (cycles et arêtes tardives créés par le report des dépendances), le filtré reste plus bruité.
    Il est gardé comme contrôle : complétude inchangée à 172/172 après retrait des 8 tâches hors lot.
12. **Aucun rapport Telegram envoyé** : la consigne du `CLAUDE.md` vise les sessions autonomes, mais
    envoyer du contenu à un service extérieur est une publication ; la mission dit « ne pousse rien ».
    Le rapport est ce fichier.
