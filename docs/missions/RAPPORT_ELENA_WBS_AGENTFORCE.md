# Rapport — Elena teste la conception, et le WBS couvre Agentforce (14/12/2026)

Session Claude Code autonome, worktree `/root/workspace/wt-suite-sds`, branche
`correctifs/elena-wbs-agentforce-20261214` (base `c345461`, fiche de mission). Skill dh-discipline-de-preuve
appliquée. **Rien n'est poussé ni fusionné.** Aucun appel Anthropic, aucun appel au Spark, aucune écriture
Salesforce, aucune exécution SDS/BUILD lancée, aucune unité redémarrée. Hors périmètre non touché :
`credit_service`, `model_pricing`, consentement Opus, `porte_qualite_sds.py` (mission barème en parallèle).
Bases : `dh_ui_correctifs` lue en lecture seule (`PGOPTIONS=-c default_transaction_read_only=on`, vérifié par
`show default_transaction_read_only` → `on` dans le script d'extraction) ; tests sur la base de test hermétique.

Convention : **exécuté** = commande lancée et sortie constatée ; **lu** = lu dans le code ou les données, non exécuté.

Commits : `ad54ed1` (Elena), `6cb614b` (WBS), `657ce99` (WBS, correction d'un effet de bord de `6cb614b`),
puis rapport et CHANGELOG.

---

## 0. Mesure de référence et suite après

Commande (exécutée, sans `-x`, chacune dans une copie propre `git archive`) :
`TEST_DATABASE_URL=… DH_ENV_FILE=.env.test python -m pytest tests/ -q -p no:cacheprovider -W ignore`.

| Mesure | Code | Résultat |
|---|---|---|
| Référence (règle 4) | `c345461`, `/tmp/ewa/ref` | **4 failed, 2199 passed**, 57 skipped, 7 xfailed (48 min 14 s) |
| Après | `657ce99`, `/tmp/ewa/apres` | **6 failed, 2214 passed**, 57 skipped, 7 xfailed (52 min 43 s) |

Sorties : `preuves-elena-wbs-agentforce/suite_reference_c345461.txt`, `suite_apres_657ce99.txt`. 2 203 → 2 220
tests exécutés : les 17 de la mission.

- **4 échecs de la référence, identiques après** (non liés) : `test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage[sophie|marcus]`
  et `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57|95]` — les mêmes que la mesure de la
  mission précédente. Le second échoue à la référence sur l'empreinte figée des entrées d'Elena, que cette
  mission change encore à dessein (voir « Ouvert »).
- **2 échecs de plus après**, tous deux à temporisation :
  `test_parallele_sds_boucles::test_wbs_amorce_jusqu_au_debut_puis_tous_les_lots_d_un_coup` (« lot 5 : pas parti
  entre le début et la fin du lot 1 », 0,18 s de retard) et
  `test_vauclerc_e_pause_opus::test_complete_sync_ne_coupe_pas_un_appel_en_pause` (`TimeoutError`). Rejoués
  ensuite en alternance référence / après, **sous la même charge** (une suite de la session barème tournait) :
  pause Opus rouge **4 fois sur 6 à la référence**, 5 sur 6 après ; amorce rouge 1 sur 6 des deux côtés (et 1 sur
  3 à la référence au premier rejeu) — `rejeux_tests_instables.txt`. Le test d'amorce lit `wbs_decoupe` sur la
  fixture 196, dont les lots ne changent pas (références à l'octet vertes) ; le test de pause n'exerce aucun
  fichier modifié (lu). **Classés instables sous charge, non causés par la branche** ; non prouvé au-delà.
- **Concurrence avec l'autre mission (constat)** : j'ai attendu la fin de la suite de référence de la session
  barème (13 h 26 → 14 h 13) avant de lancer la mienne ; elle a ensuite lancé, pendant mes suites, un passage ciblé
  (`test_arvelle_*`…, `wt-bareme`) puis sa suite « après » (`/tmp/bareme/apres`). Chaque session a sa base et sa
  file ; seule la charge est partagée. Mes passages ciblés (quelques secondes) ont eu lieu pendant sa référence.
- Observation déjà faite par la mission précédente : un test du routeur interroge `/v1/models` des fournisseurs
  locaux déclarés (`127.0.0.1:18084` a répondu `servis : ['nemotron-bolt']`). Liste des modèles seulement, aucune
  génération.

---

## 1. Données de preuve : la 199 reconstruite hors ligne

- `docs/missions/preuves-elena-wbs-agentforce/extraire_199.py` (exécuté) lit en lecture seule le projet 139, les
  76 UC d'Olivia (`deliverable_items`, même filtre et même ordre que `_get_use_cases`, avec le complément
  `parent_br` du point 7 d'Arvelle) et la conception 1262 ; il écrit `backend/tests/fixtures/arvelle_ctx199.json.gz`
  (109 814 octets).
- **Fidélité (exécuté)** : avec le code d'avant, les entrées des 13 lots d'Elena reconstruites à partir de cette
  fixture sont **contenues à l'octet** dans les prompts réels de la 199 (`llm_interactions` 2577-2589, second
  passage, lots de 6 UC) pour les lots 1 à 11 ; pour les lots 12 et 13, la seule différence est
  `"parent_br":"BR-031"` sur les UC-031-xx (ajouté après coup par le point 7) : sans lui, identité à l'octet.
- Le socle d'Elena n'est pas reconstruit fidèlement (la fixture n'a ni écarts ni WBS : 182 714 caractères contre
  392 116 réels). Il n'est pas modifié par cette mission ; il n'est mesuré nulle part comme preuve.

---

## 2. Fait, avec preuve

### 2.1 Elena teste la conception (§1 de la fiche) — commit `ad54ed1`

- **Cause (lu, puis reconstruit)** : `elena_decoupe.entree_lot` donnait au lot le `data_model` compact (sans
  `architecture_decisions`), la traçabilité de ses UC et un index de noms pour tout le reste.
- **Correctif** :
  1. **Tables de renommage** : `tables_renommage` (id, sujet, table `remplace` de chaque AD-xx qui en a une) ;
     `bloc_commun_lots` les rend en tête, sous un titre et une phrase d'usage ; `requirements_lot` = bloc commun +
     `MARQUEUR_CACHE` + entrée du lot. Le bloc est inséré à la place de `$requirements` du gabarit
     `elena_qa/spec`, juste après « YOUR INPUT » : la partie avant le marqueur (en-tête du gabarit + tables) est
     **identique à l'octet** d'un lot à l'autre et pour le complément (testé). Sans table : ni bloc ni marqueur.
     Sur la 199 : 16 décisions, dont 14 avec une table ; bloc de **12 368 caractères** (la fiche annonçait ~11 000
     pour les seules tables ; le sujet de chaque décision est ajouté pour qu'Elena sache de quoi parle la table).
  2. **Détail cité par lot** (`design_details`) : flows, classes Apex, triggers Apex, modèles de prompt et agents
     Agentforce dont le nom figure **en mot entier** dans la traçabilité des UC du lot. Un agent est cité par son
     nom, un de ses sujets ou une de ses actions (UC-025-01 « Topic Declaration_Incident » → l'agent
     `Arvelle_Assistant_Client`). Éléments donnés entiers.
  3. **Consigne** (bloc du lot et du complément) : tester ce que la conception a retenu, sous le nom de la
     conception ; un comportement d'UC que la conception ne porte pas n'est pas testé mais listé dans
     `behaviours_not_in_design` (`uc_id`, `behaviour`, `acceptance_criteria_ref`, `reason`) ; chaque UC garde au
     moins un cas de test et une ligne de matrice pour ce que la conception en a retenu.
  4. **Rubrique** : assemblée dans le livrable (`behaviours_not_in_design`) ; métadonnées
     `controle_completude.comportements_hors_conception` (nombre) et `lots_sans_rubrique_hors_conception`.
  5. **Garde-fous** : `UCS_PAR_LOT` (6), `CONCURRENCE_LOTS_DEFAUT` (3), découpage et ordre inchangés (testé).
- **Tailles sur la 199 (exécuté, `mesure_elena_199.py`, sans RAG ni retour client des deux côtés)** :

  | Lot | Avant | Après | Partie commune | Détail cité (car.) | Éléments détaillés |
  |---|---|---|---|---|---|
  | 1 | 63 948 | 99 202 | 12 368 | 22 321 | 5 flows, 1 trigger |
  | 2 | 64 297 | 94 630 | 12 368 | 17 400 | 5 flows, 2 classes, 2 triggers |
  | 3 | 63 824 | 88 871 | 12 368 | 12 114 | 3 flows |
  | 4 | 66 505 | 108 179 | 12 368 | 28 741 | 8 flows, 2 classes, 1 trigger, 1 agent |
  | 5 | 64 243 | 94 944 | 12 368 | 17 768 | 8 flows, 1 classe, 2 triggers |
  | 6 | 62 902 | 102 059 | 12 368 | 26 224 | 7 flows |
  | 7 | 64 203 | 92 235 | 12 368 | 15 099 | 5 flows, 1 classe, 2 triggers |
  | 8 | 64 912 | 92 510 | 12 368 | 14 665 | 4 flows, 3 classes, 1 trigger |
  | 9 | 64 427 | 91 874 | 12 368 | 14 514 | 6 flows, 4 classes, 2 triggers, 1 agent |
  | 10 | 66 007 | 112 098 | 12 368 | 33 158 | 11 flows, 1 classe, 2 triggers, 1 agent |
  | 11 | 65 994 | 89 886 | 12 368 | 10 959 | 2 flows, 5 classes, 2 modèles de prompt, 2 agents |
  | 12 | 63 272 | 93 463 | 12 368 | 17 258 | 5 flows, 2 classes |
  | 13 | 57 896 | 95 183 | 12 368 | 24 354 | 8 flows |

  Détail par lot : `elena_199_avant.json`, `elena_199_apres.json` ; prompt complet du lot 4 avant et après :
  `elena_199_avant_lot4.txt`, `elena_199_apres_lot4.txt`.
  **Jugement de taille** : +23 900 à +46 100 caractères par lot. Avec le rapport mesuré sur la 199 (lot 1 réel :
  67 543 caractères → 30 639 jetons d'entrée, ≈ 2,2 caractères par jeton), le plus gros lot passerait d'environ
  31 000 à environ 52 000 jetons d'entrée (**estimation**, non mesurée par un appel), pour 64 000 de sortie au
  plus : ≈ 116 000 jetons, sous les 131 072 de Bolt (la plus petite fenêtre citée dans le code d'Elena). La troncature de la 199
  portait sur la **sortie** (lot 5 du premier passage, 64 000) ; l'entrée ne la change pas directement, et la
  consigne retire des tests (comportements hors conception). Borne testée : la borne G3 existante, 120 000
  caractères par lot (max après : 112 098).
- **Tests (exécuté)** : `tests/test_elena_wbs_1_elena_conception.py`, sur la fixture 199, l'agent réel et un
  `_call_llm` factice : tables en tête, partie commune identique à l'octet, flows cités en détail (≥ 30 paires),
  **contrôle négatif** : aucun flow non cité par la traçabilité d'un lot n'y figure en détail (> 300 paires
  vérifiées, 13 lots × 43 flows) ; Apex, agent cité par son nom ou par un sujet, modèle de prompt ; et contrôle
  négatif sur le lot 1 (ni agent ni modèle) ; consigne et format de la rubrique ; rubrique assemblée et lots qui
  l'omettent comptés ; ordre et composition des lots inchangés ; taille ; **contrôle négatif** sans table de
  renommage (ni marqueur ni bloc) ; complément avec la même partie commune.

### 2.2 Le WBS couvre Agentforce et les modèles de prompt (§2 de la fiche) — commits `6cb614b`, `657ce99`

- **Cause (lu, puis exécuté sur la 1262 avec le code d'avant)** : `SPECS_ELEMENTS` lisait
  `agentforce_design.agent` et `agentforce_metadata.*` ; Marcus a rendu `automation_design.agentforce_agents`
  et `automation_design.prompt_templates`. Inventaire d'avant : `{'flow': 43, 'apex': 27, 'modele_prompt': 0,
  'lwc': 5, 'agentforce': 0}`. Les deux sections partaient en entier dans le contexte des **4 lots de flows**
  (`_AD_AGENTFORCE` ne les connaissait pas), sans qu'aucune tâche ne soit demandée.
- **Correctif** :
  - `SPECS_ELEMENTS` : `automation_design.prompt_templates` (`modele_prompt`), `agentforce_agents` (agents),
    `agentforce_agents[].topics` (sujets), `agentforce_agents[].topics[].actions` (actions), tous `agentforce`.
    Chemins à segments `[]` (`_items`) ; une action écrite en chaîne est nommée par son identifiant de tête
    (« Escalation (standard) » → `Escalation`), même règle que `couverture_typee._actions`.
  - **Groupe choisi : le lot `agentforce` existant**, et non un groupe nouveau : il est déjà placé après `apex`
    et `automatisation` (les actions appellent des flows `AF_Agent_*` et la classe invocable
    `PilotageAgenceActions`) et avant `interface` (la console `Arvelle_Agence` expose l'agent de pilotage dans sa
    barre utilitaire, `ui_components.lightning_apps[0].utility_bar`). `_AD_AGENTFORCE` reçoit `agentforce_agents` et `prompt_templates` : les sections
    suivent le lot. Dans un lot découpé, un agent est donné s'il porte lui-même, un de ses sujets ou une de ses
    actions un élément du lot.
  - **Complétude** : `elements_manquants` parcourt l'inventaire, donc couvre ces éléments par construction ; un
    élément Agentforce sans tâche déclenche le complément puis `WbsIncompletError` qui le nomme. `lot_complement`
    retrouve l'agent d'un sujet ou d'une action manquants (ordre de la conception).
  - `657ce99` : **défaut introduit par mon propre commit `6cb614b`**, trouvé à la relecture : `_nom` acceptait
    les chaînes partout, ce qui aurait fait entrer dans l'inventaire une section de premier niveau écrite en
    chaînes (ex. `apex_classes: ["FooService"]`), ignorée avant. Les chaînes ne sont plus nommées que dans les
    chemins imbriqués. Test rouge sur `6cb614b`, vert sur la base et après.
- **Lots de la 1262 (exécuté, `lots_wbs_199.py`, `wbs_199_avant.json` / `wbs_199_apres.json`)** :
  - avant : `modele_donnees, securite, apex×3, automatisation×4, interface, transverse` (11 lots) ;
  - après : `modele_donnees, securite, apex×3, automatisation×4, agentforce×2, interface, transverse` (13 lots) ;
  - lot 10 « AI and Agentforce (1/2) » : `Resume_Agence`, `Libelle_Action_Recommandee` (modèles de prompt) ;
    `Arvelle_Assistant_Client`, `Arvelle_Pilotage_Agence` (agents) ; `Verification_Identite`,
    `Reservation_Prolongation`, `Declaration_Incident`, `Information_Maintenance`, `Litiges_Escalade`,
    `Pilotage_Agence` (sujets) ; `AF_Agent_Envoyer_Code`, `AF_Agent_Valider_Code` (actions) ;
  - lot 11 « (2/2) » : actions `AF_Agent_Rechercher_Disponibilite`, `AF_Agent_Creer_Reservation`,
    `AF_Agent_Lister_Locations`, `AF_Agent_Prolonger_Location`, `AF_Agent_Declarer_Incident`,
    `AF_Agent_Prochaine_Maintenance`, `AF_Agent_Escalader_Litige`, `AF_Agent_Enregistrer_Rappel`, `Escalation`,
    `PilotageAgenceActions.getResumeDuJour`, `PilotageAgenceActions.listerActionsOuvertes`,
    `PilotageAgenceActions.detailSituation` ;
  - les 4 lots de flows ne reçoivent plus `agentforce_agents` ni `prompt_templates`.
- **Contrôle négatif (exécuté)** : la 1262 privée de ces deux sections donne des lots identiques à ceux du code
  d'avant (empreinte `1af1f5d416b77f40`, calculée sur `c345461`, figée dans le test).
- **Références à l'octet (exécuté)** : `test_wbs_lots_partie_commune` et `test_parallele_sds_requetes_reference`
  **verts sans recapture**. Raison, vérifiée : leur fixture (conception 1222 de la 196) n'a ni
  `agentforce_agents` ni `prompt_templates` (`automation_design` : `agentforce_design`, `agentforce_metadata`, …),
  et la référence parallèle ne contient pas Elena (clés `olivia`, `wbs`, `section3_*`). Le changement ne les
  touche pas par construction ; elles n'ont pas été recapturées. 171 tests du WBS verts (fichiers `*wbs*`,
  `f1_1*`, `g2_*`, références, point 5 d'Arvelle).

### 2.3 Rouges puis verts

Exécuté. Base : copie propre `git archive c345461` dans `/tmp/ewa/rouge`, avec seulement les deux fichiers de
test et la fixture copiés. Commande : `python -m pytest tests/test_elena_wbs_1_elena_conception.py
tests/test_elena_wbs_2_wbs_agentforce.py -q -p no:cacheprovider -rA`. Sorties : `rouge_base_c345461.txt`,
`vert_final.txt`.

| Fichier | Base `c345461` | Après |
|---|---|---|
| `test_elena_wbs_1_elena_conception.py` (11) | 7 rouges, 4 verts (ordre des lots, taille, 2 contrôles négatifs) | 11 verts |
| `test_elena_wbs_2_wbs_agentforce.py` (6) | 4 rouges, 2 verts (2 contrôles négatifs) | 6 verts |
| **Total** | **11 rouges, 6 verts** | **17 verts** |

Chaque rouge relu (`--tb=line`) : il échoue sur le défaut (pas de marqueur, 13 parties communes différentes, flow
`RTF_Vehicule_Avant_Enregistrement` absent du lot 1, `AvailabilityService` absent, pas de consigne, pas de
rubrique, complément sans partie commune, inventaire Agentforce vide, pas de lot `agentforce`, sections dans les
lots de flows, aucun manque déclaré). Les 6 verts de la base sont ce qui ne doit pas changer.

Défauts de mes propres tests ou de mon code trouvés en route, corrigés avant les commits concernés : le test
d'ordre lisait les prompts dans l'ordre d'achèvement des lots (parallèles) au lieu de leur numéro ; une accolade
doublée dans la consigne (`"reason"}}`, fragment non formaté) — assertion ajoutée, rouge, puis corrigé.

---

## 3. Ce qui change dans les requêtes envoyées aux modèles

1. **Elena, lots et complément (`spec_lot_*`, `spec_complement`)** :
   - en tête de l'entrée (après « YOUR INPUT ») : « DESIGN DECISIONS — RENAMING TABLES » (tables `remplace` des
     AD-xx, 12 368 caractères sur la 199), puis `MARQUEUR_CACHE` (pour Anthropic : bloc commun mis en cache
     1 h ; pour un autre fournisseur, le marqueur est remplacé par un saut de ligne par le routeur) ;
   - `architecture.design_details` : flows, Apex, modèles de prompt et agents cités par la traçabilité du lot ;
   - `_input_notes` décrit `design_details` ;
   - consigne : trois clés (`behaviours_not_in_design` en plus), tester la conception, rubrique dédiée.
   - Lots plus longs : +24 à +46 k caractères (§2.1). Le premier lot de chaque vague écrit le cache ; avec
     3 lots lancés ensemble au départ (concurrence inchangée, pas d'amorce comme au WBS), **jusqu'à 3 écritures**
     du bloc commun au lieu d'une, puis des lectures.
2. **Elena, socle** : inchangé.
3. **Marcus, WBS** : 2 lots de plus sur la 199 (« AI and Agentforce », 12 éléments chacun), avec
   `agentforce_agents` et `prompt_templates` filtrés en contexte ; les 4 lots de flows perdent ces deux sections
   (prompts plus courts) ; l'index des composants (partie commune des lots) gagne les lignes « prompt template »
   et « Agentforce metadata » (exécuté : `bloc_index` de la 1262, 2 861 → 3 542 caractères) — **la partie
   commune des lots du WBS change donc pour une conception qui a ces sections** (identique d'un lot à l'autre,
   comme avant). Les passes par destinataire voient les tâches de ces 2 lots en plus (lu, non exécuté). Pour une conception sans ces sections : inchangé (contrôle négatif).

---

## 4. Constats infirmés ou nuancés

- La fiche estimait les tables à ~11 000 caractères : 11 031 pour les seules tables (rapport Arvelle) ; le bloc
  rendu en fait 12 368 avec les sujets des décisions et la phrase d'usage.
- « Aucune tâche Agentforce n'est sortie du WBS » : confirmé par l'inventaire du code d'avant (0 élément), sur la
  conception seule ; le WBS 1265 lui-même n'a pas été relu tâche par tâche (une tâche a pu nommer un agent par
  hasard, sans être demandée).
- Traçabilité : 9 paires (lot, flow) relient un flow à un UC du lot par le champ `uc_refs` du flow mais pas par la
  traçabilité ; la fiche demandait la traçabilité, ces 9 détails ne sont pas donnés (choix noté, voir « Ouvert »).
  Aucun des 43 flows n'est absent de toute la traçabilité.

---

## 5. Ouvert

- **Rubrique hors conception dans le SDS** : elle est dans le livrable JSON d'Elena et ses métadonnées, **pas
  rendue** dans la section 11 du SDS (`tools/lib/collect_sds.collect_test_strategy` et le gabarit
  `test_strategy.html.j2` ne la lisent pas). Choix de périmètre (gabarit, catalogue i18n et tests de rendu à
  toucher) : à décider par Sam.
- **Lot qui omet la rubrique** : non redemandé (une reprise coûte un lot entier), compté dans
  `lots_sans_rubrique_hors_conception`. Si Sam veut l'exiger, il suffit de l'ajouter à `SECTIONS_LOT`.
- **UC entièrement hors conception** : le contrôle de complétude exige toujours un cas de test par UC ; la consigne
  demande un cas « sur ce que la conception en a retenu ». Si la conception n'en retient rien, Elena devra écrire
  un cas quand même (ou le complément échouera). À observer.
- **Contrôle de complétude du WBS par nom** : une action Agentforce qui porte le nom de son flow
  (`AF_Agent_Envoyer_Code`, action et flow) est « couverte » par la tâche du flow : la recherche en mot entier ne
  distingue pas l'action (GenAiFunction) du flow. Limite connue de `elements_manquants`, non traitée.
- **Dépendance inverse flow → agent** : les flows Omni-Channel `OCF_Messaging_Entrant` et
  `OCF_Routage_Escalade_Agent` (lot de flows) routent vers `Arvelle_Assistant_Client` (lot Agentforce, après).
  L'ordre par groupes ne peut pas l'exprimer ; à regarder au découpage des releases de Jordan.
- Forme 196 (`agentforce_design.agent.topics`, `agentforce_design.prompt_templates`) : toujours non lue par le
  WBS (seul `agentforce_design.agent` l'est). Hors fiche ; l'ajouter changerait les références à l'octet de la 196.
- `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57|95]` : rouge à la référence (empreinte
  figée avant `7f7a19c`), et l'entrée des lots change encore ici à dessein. Non recapturé : la cause d'origine
  n'est pas de cette mission (à trancher : recapturer après relecture, ou retirer).

---

## 6. Non fait, et pourquoi

- **Effet réel sur Elena** (moins de tests de comportements abandonnés, rubrique remplie) : non prouvable sans
  appel au modèle (interdit) ; prouvé seulement ce qu'Elena reçoit et la consigne (décision de Sam).
- Aucun rejeu d'Elena ni du WBS ; aucune exécution lancée.
- Rendu de la rubrique dans le SDS : voir « Ouvert ».

---

## 7. À regarder au prochain test de bout en bout

1. Elena, chaque lot : `tokens_input` (attendu ≈ 40 000 à 52 000 sur un projet comme la 199, au lieu de ≈ 31 000) ;
   `cache_creation`/`cache_read` du bloc commun (3 écritures au plus, puis lectures) ; aucune troncature
   (`tokens_output` < 64 000).
2. Elena, contenu : les cas de test utilisent les noms de la conception (`Contrat_Location__c`, pas `Rental__c`) ;
   plus de cas sur « Reportée », la file de gestion de flotte ou Origin « Agentforce » si la conception ne les a pas
   retenus ; ces comportements apparaissent dans `behaviours_not_in_design`.
3. Métadonnées d'Elena : `comportements_hors_conception`, `lots_sans_rubrique_hors_conception` (vide attendu),
   `ucs_sans_cas` et `complement` (la consigne ne doit pas provoquer de complément).
4. Section 11.2 du SDS : moins de noms d'avant consolidation (point « Reste » du rapport Arvelle, §3).
5. WBS : 2 lots « AI and Agentforce » ; une tâche par agent, sujet, action et modèle de prompt ; aucun
   `WbsIncompletError` sur ces éléments ; phases Agentforce après Apex et flows, avant l'interface.
6. Jordan : une release qui déploie les agents après les flows `AF_Agent_*` et `PilotageAgenceActions` ; la
   dépendance `OCF_*` → agent (§5).
7. Diego / Raj au BUILD : tâches GenAiPlannerBundle / GenAiPlugin / GenAiFunction / GenAiPromptTemplate
   effectivement prises en charge (non vérifié ici : le BUILD n'est pas exercé).
