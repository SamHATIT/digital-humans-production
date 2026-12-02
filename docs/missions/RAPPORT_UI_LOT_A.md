# Rapport — Mission UI adaptative, lot A

Session Claude Code autonome (aucun humain pour répondre), 02/12/2026.
Worktree `/root/workspace/wt-ui-adaptative`, branche `ui/interface-adaptative`,
partie de `bd59df3` (= `a2a23e4` + la fiche de mission, aucun code en plus).
Rien n'a été poussé. Je n'ai touché ni à `/root/workspace/digital-humans-production`, ni à
`digital_humans_db`, ni aux unités `digital-humans-*`, et rien n'a été écrit dans Salesforce.

Discipline : « vérifié » veut dire exécuté, avec la sortie constatée. Sinon, j'écris
« lu, non exécuté ».

Commits du lot :

| Commit | Objet |
|---|---|
| `5c5f9dd` | A3 backend : le retour du client est relu par l'agent qui relance |
| `5beda07` | A1 backend : route de lecture des use cases d'Olivia |
| `026ac75` | A1 + A2 frontend : use cases d'Olivia et architecture de Marcus lisibles |
| `37d33e6` | A3 frontend : validation élément par élément, annotations structurées |
| `d864c12` | A3 : ERD de la revue d'architecture depuis le JSON, captures et passage réel |
| (suivant) | CHANGELOG et ce rapport |

Les commits ont été faits au fil de l'eau, chacun après ses tests ciblés.
La suite complète n'a tourné qu'à la fin (§0), sur `d864c12`.

---

## 0. Suite de tests : référence et résultat final

Commande, lancée depuis `backend/` :

    TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) \
      /root/workspace/digital-humans-production/backend/venv/bin/python -m pytest tests/ -q

| Mesure | Arbre | Journal | Résultat |
|---|---|---|---|
| Référence (re-mesurée, règle 4) | extraction propre de `bd59df3` dans `/tmp/lotA_ref` | `/tmp/lotA_pytest_ref_propre.log` | `3 failed, 1388 passed, 29 skipped, 7 xfailed in 1382.37s` |
| Final | `d864c12` (worktree) | `/tmp/lotA_pytest_final.log` | `3 failed, 1423 passed, 29 skipped, 7 xfailed in 1072.89s` |

Échecs de la référence, tous trois antérieurs au lot :
- `test_a9_fournisseurs_locaux::test_yaml_reel_declare_un_modele_effectivement_servi` ;
- `test_vague_a_a5_concierge_cloisonnement::test_un_tour_concierge_ne_fait_sortir_aucun_chunk_du_projet_999` ;
- `test_vague_b_b7_tiers_source_unique::test_sophie_pm_yaml_pas_de_nombre_nu_non_explique`.

La référence fournie par l'environnement (`dh-ui-env/logs/pytest_reference.log`, 16:32) donnait
`4 failed, 1387 passed`. Le quatrième échec était
`test_vague1_b_bill01_reservation_atomique::test_n_debits_simultanes_pour_un_solde_de_n_moins_un`.
Il est passé dans ma mesure. Le journal `pytest_bill01.log`, que je n'ai pas lancé, le montre passer
seul (11 passés). C'est donc un test intermittent (concurrence), sans lien avec le lot.

Une première mesure lancée sur le worktree pendant que je le modifiais a été abandonnée,
parce qu'elle mélangeait deux états du code. La référence a été refaite sur une extraction propre.

Écarts :
- échecs : **les mêmes trois, nom par nom** (lignes `FAILED` des deux journaux) ;
- **+35 passés**, soit 31 (`test_ui_lot_a_retour_client.py`) + 2 (`test_ui_lot_a_use_cases_route.py`)
  + 2 nouveaux cas du test paramétré `test_vague3_annotations_kwarg` ;
- ignorés et xfail inchangés (29 / 7).

---

## 1. Fait (preuve exécutée)

### Cartographie des deux chemins de validation (règle 5)

Lu dans le code, puis exécuté par les tests et le passage réel :
- **BR et architecture** passent par `POST /api/pm-orchestrator/execute/{id}/resume`
  (`execution_routes.py`), avec les statuts `WAITING_BR_VALIDATION` et `WAITING_ARCHITECTURE_VALIDATION`.
  Avant le lot, ce chemin n'écrivait rien dans `validation_history`.
- **Portes configurables** (`after_expert_specs`, `after_sds_generation`, `after_build_code`) :
  elles passent par `POST /validation-gate/submit` (`validation_gate_routes.py`).
- Les agents qui relancent réellement après chaque décision :

  | Porte | Ce qui est relancé | Qui relit le retour |
  |---|---|---|
  | BR | Olivia, `generate_uc` | Olivia, par BR |
  | Architecture rejetée | Marcus `patch` / `fix_gaps` | Marcus, par section |
  | Experts | Elena, Jordan, Aisha, Lucas | chacun reçoit le retour |
  | SDS | `write_sds` = « build_sds (no LLM) » (0 jeton sur l'exécution 186) | personne |
  | BUILD | rien qui relise un commentaire | personne |

### A3 backend : le retour du client est relu (`5c5f9dd`)

- **Contrat**, dans `app/services/retour_client.py` :
  - forme `{element_id, type_livrable, statut: ok|a_modifier, commentaire}` ;
  - un statut `a_modifier` exige un commentaire ;
  - les champs inconnus sont refusés ;
  - le texte libre historique reste accepté.
- **Refus explicites** (400, ou 422 pour la forme), pas de repli silencieux (règle 6) :
  - un type que personne ne relirait (section SDS, use case) ;
  - une section d'architecture inconnue ;
  - une approbation portant des éléments « à modifier » ;
  - des annotations envoyées sur une reprise qui n'est ni BR ni architecture.
- **Réinjection** :
  - `_run_agent` passe le bloc à part (`task_data["retour_client"]`) ;
  - Olivia, Marcus, Elena, Jordan, Aisha et Lucas l'ajoutent à leur prompt ;
  - le bloc commence par « ## RETOUR DU CLIENT — A PRENDRE EN COMPTE ».
- **Ciblage** :
  - Olivia ne reçoit que les commentaires des BR de son lot ;
  - pour Marcus, un commentaire de section ne va qu'au patch de cette section, et le commentaire global (`architecture`) va à toutes les sections ;
  - une section commentée est révisée même si Emma n'y a relevé aucun écart (`sections_a_reviser`).
- **Traçabilité** :
  - `/resume` écrit les décisions BR et architecture dans `validation_history`, avec ou sans annotation ;
  - `annotations_applied` dit la vérité porte par porte ;
  - `_tracer_annotations_non_relues` est conservé pour SDS et BUILD, où personne ne relit.

**Test rouge d'abord (règle 3)** : `docs/missions/preuves-lot-a/a3_tests_rouges_avant_correctif.txt`.
Lancé sur les tests écrits avant le branchement, il donne `18 failed, 13 passed in 83.44s`.
- Les 18 échecs disent ce qui manquait :
  - « pas de section RETOUR DU CLIENT dans le prompt de relance », pour les 6 agents ;
  - 422 sur les annotations structurées ;
  - aucun historique tracé par `/resume` ;
  - aucun refus.
- Les 13 succès sont les contrôles négatifs. Ils vérifient une absence, déjà vraie sur l'ancien code,
  et c'est attendu.

**Après le correctif** : `tests/test_ui_lot_a_retour_client.py`, 31 passés.
- Le prompt est capturé au niveau de `generate_llm_response`, donc après tout l'assemblage de l'agent.
- Contrôles négatifs : le prompt est identique à l'octet dans quatre cas :
  - sans annotation ;
  - après une approbation ;
  - avec seulement des éléments OK ;
  - en mode non relance.
- Seule la dernière décision compte.
- Un commentaire sur une autre BR n'entre pas dans le lot.

Tests voisins (vague3, reprises, export, prod06, bill05, enfilage, lot D BA) : 87 passés.

**Assertion inversée, dite en clair (règle 2)** : `test_vague3_annotations_kwarg` affirmait
`annotations_applied=False` sur `after_expert_specs`. C'était la description du défaut.
L'assertion attend maintenant `True`, et `False` reste vérifié pour `after_sds_generation` et
`after_build_code` (test paramétré).

### A1 backend : route des use cases (`5beda07`)

Sur l'exécution 186, le livrable `ba_use_cases` n'est qu'un pointeur de 153 caractères vers
`deliverable_items`, et aucune route n'exposait cette table.

`GET /api/deliverables/executions/{id}/use-cases` :
- même cloisonnement que le reste du routeur (404 pour un autre utilisateur) ;
- tri par identifiant ;
- un UC non parsé est rendu brut avec `parse_success=false`.

Preuve : `tests/test_ui_lot_a_use_cases_route.py`, rouge avant (404 « Not Found »), 2 passés après.

### A1 + A2 frontend (`026ac75`)

Les formes ont été mesurées sur `dh_ui_db` : 5 791 UC, 68 conceptions, 70 as-is et 49 WBS.
Les variantes rencontrées sont gérées : scénarios alternatifs des deux familles, critères
`{given, when, then}` ou texte, champs Salesforce en objet ou en texte, parents polymorphes.

- **Olivia** (`UseCasesView.tsx`) :
  - UC regroupés par BR, une carte par UC (titre, acteur, déclencheur, préconditions, scénario, alternatives, critères, objets, champs, automatisations) ;
  - un UC non parsé est montré brut et signalé ;
  - l'écart entre le total annoncé et le total lu est affiché.
- **Synthèse d'Emma** (`UcDigestView`) : par BR, transverses, recommandations.
- **Marcus** (`ArchitectureView.tsx`) :
  - modèle de données en tableau, avec les champs au dépliage ;
  - relations ;
  - `erDiagram` Mermaid généré depuis le JSON (`erd.ts`, parents polymorphes scindés) ;
  - automatisations, intégrations, décisions et risques ;
  - as-is et WBS en sections lisibles.
- **Repli** (`ReadableValue.tsx`) : toute clé inconnue est rendue en texte, listes ou tableaux, jamais en JSON brut.
- `architect_solution_design_revised` est ajouté à la phase 3.

Captures Playwright avant/après sur l'exécution 187 (copie de 186), dans `docs/missions/captures-lot-a/` :
- **avant** : `avant_phase2_*`, `avant_phase3_*`. On y voit le pointeur de 153 octets, le JSON brut du
  digest, de l'as-is et du WBS, et quatre compteurs pour la conception ;
- **après** : `apres_phase2_*`, `apres_phase3_*`, `apres_A1_*`, `apres_A2_*`.

Aucune erreur dans la console. `tsc --noEmit` : 0 erreur, avant comme après.

### A3 frontend (`37d33e6`, `d864c12`)

- **BR** (`BRValidationPage`) :
  - contrôle « OK / À modifier » + commentaire par BR ;
  - `element_id` = `br_id`, l'`id` que reçoit Olivia ;
  - envoi avec la reprise.
- **Architecture** (`ArchitectureReviewPanel`) :
  - « Réviser » ouvre la conception (rendu A2), avec un contrôle par section et par objet du modèle de données ;
  - l'approbation est refusée par l'interface si un élément est « à modifier ».
  - Défaut préexistant trouvé à la lecture : la zone « Revision feedback » était saisie puis jamais
    envoyée (`onRevise()` sans argument). Elle devient l'annotation `architecture`, qui vaut pour l'architecture entière.
- **ERD de ce panneau** (`d864c12`) :
  - il avait son propre générateur, qui donnait « Syntax error in text » sur l'exécution 186 (parent `Case / EmailMessage`) ;
  - il utilise maintenant `erdDepuisJson`.
- **Porte experts** (`ValidationGatePanel`) : une ligne par expert, avec sa spécification dépliable.
- **Portes SDS et BUILD** : avertissement explicite que personne ne relira le commentaire.
  L'ancien placeholder promettait le contraire.

Lint, mesuré avant et après sur chaque fichier existant :
- erreurs eslint inchangées : StructuredRenderer 20, DeliverableViewer 2, ValidationGatePanel 3,
  ArchitectureReviewPanel 6, BRValidationPage 0, ExecutionMonitoringPage 3, api.ts 5 ;
- nouveaux fichiers : 0 erreur.

Captures : `avant_A3_architecture`, `avant_A3_br*`, `apres_A3_architecture`, `apres_A3_br*`
(dont `apres_A3_br_rempli`) et `apres_A3_rejet_reel_envoye`.
`*_A3_experts_statut_simule` : voir §2.

### Passage réel A3 sur l'environnement de test

Le détail complet, avec les requêtes SQL et leurs sorties, est dans
`docs/missions/preuves-lot-a/a3_passage_reel.txt`. Le modèle est Bolt (profil `test_gpu_complet`) :
aucun coût API.

**Architecture, exécution 188** (copie de 186, en `WAITING_ARCHITECTURE_VALIDATION`) :
- **Envoi depuis l'interface** (Playwright) : rejet avec « security_model à modifier », « data_model OK »
  et un commentaire global. `resume` répond 202. La décision est dans `validation_history`.
- **Écarts d'Emma** : seulement en `data_model` (17) et `automation` (3).
  La section `security_model` n'a été révisée qu'à cause du retour client.
- **Prompts de Marcus** (`llm_interactions`) :
  - 2301 (patch data_model) et 2302 (patch automation_design) : en-tête et commentaire global présents,
    commentaire sécurité absent (contrôle négatif réel) ;
  - 2303 (patch security_model) : les deux commentaires sont présents.
- **Effet sur le livrable** : 6 permission sets avant, aucun pour les superviseurs. Après :
  `DH_Support_Supervisor` (« Permission set dédié aux superviseurs du support, distinct des agents… »).

**BR, exécution 190** (copie de 186, en `WAITING_BR_VALIDATION`) :
- **Envoi depuis l'interface** : commentaire sur BR-001 et BR-002 en OK. `resume` répond 202, la reprise est enfilée sur `dh-ui`.
- **Prompts d'Olivia** :
  - 2304 (lot BR-001/002) : en-tête et commentaire présents, BR-002 listée comme validée ;
  - 2305 (lot BR-003/004) : ni en-tête ni commentaire (contrôle négatif réel).

Les deux exécutions ont été annulées une fois la preuve acquise (voir §3 pour ce que l'annulation a laissé passer).

---

## 2. Non confirmé

- **Porte experts en réel** : jamais mise en pause, parce que la base ne connaît pas le statut
  `WAITING_EXPERT_VALIDATION` (§3). La capture `*_experts_statut_simule` a été prise en simulant
  ce statut par interception réseau Playwright : c'est le rendu, pas un passage réel.
  La relecture par Elena, Jordan, Aisha et Lucas n'est prouvée que par les tests unitaires
  (prompt capturé), pas par un appel LLM réel.
- **Rendu A1/A2 sur toutes les formes** : les formes ont été mesurées en base sur les 68 conceptions,
  70 as-is, 49 WBS et 5 791 UC. Mais le rendu n'a été regardé (captures) que sur l'exécution 187,
  copie de 186. Les autres exécutions ne sont couvertes que par le repli `ReadableValue`,
  lu dans le code et non regardé une à une.
- **Effet du commentaire global** (« privilégier le déclaratif ») sur le patch de Marcus : il est présent
  dans les trois prompts, mais je n'ai pas mesuré s'il a changé le contenu des automatisations.
- **Fonctionnement sur les modèles de production** (Opus, Sonnet, Haiku) : le passage réel a
  tourné sur Bolt seulement. Le bloc injecté est le même texte quel que soit le modèle (lu dans le
  code), mais la façon dont chaque modèle en tient compte n'est pas mesurée.

---

## 3. Ouvert

- **L'enum `executionstatus` n'a pas `WAITING_EXPERT_VALIDATION`, `WAITING_SDS_VALIDATION`
  ni `WAITING_BUILD_VALIDATION`.** La requête `select enum_range(null::executionstatus)` sur
  `dh_ui_db`, copie de la production du 02/12, renvoie :
  `{PENDING,RUNNING,COMPLETED,FAILED,CANCELLED,waiting_br_validation,WAITING_BR_VALIDATION,WAITING_ARCHITECTURE_VALIDATION,waiting_architecture_validation}`.
  Aucune migration du dépôt ne les ajoute : grep sans résultat sur les `.py` et `.sql` de migration.
  Les portes configurables ne peuvent donc pas mettre une exécution en pause sur une base de ce schéma.
  Le défaut est antérieur au lot. Le schéma n'a pas été modifié : c'est une migration à décider.
- **Le bloc peut contredire les écarts d'Emma** : au patch de `data_model`, le bloc liste `data_model`
  dans « éléments validés tels quels » (le client l'a marqué OK), alors qu'Emma impose de le patcher
  (17 écarts). Le prompt contient donc deux consignes en tension. Il faudrait sans doute dire
  « validé par le client, mais à corriger pour les écarts ci-dessous ».
- **`client_notes` des BR** : la page BR permet de les éditer, mais aucun agent ne les relit.
  Constaté par grep, ni corrigé ni testé.
- **L'annulation laisse finir les appels en vol** : les jobs ARQ ont été interrompus
  (188 à 17:09:31, 190 à 17:13:16), puis deux appels LLM sont encore arrivés
  (2306 Marcus `gap` à 17:13:34 et 2307 Olivia à 17:14:21). Le statut final `FAILED`
  (et non `CANCELLED`) est voulu : le test existant
  `test_vague1_c_cal02_annulation_et_reprise::test_un_job_annule_marque_l_execution_failed` l'exige.
  Ce qui reste ouvert, c'est l'appel déjà parti, qui va jusqu'au bout. Le comportement est antérieur au lot. Il était sans coût ici (Bolt), mais il compterait
  sur des modèles payants.
- **Lint préexistant** : 39 erreurs eslint dans les fichiers existants touchés, toutes antérieures
  et inchangées. Non traitées, hors périmètre.

---

## 4. Non fait, et pourquoi

- **« Sophie pour les BR »** : Sophie ne relance jamais après la validation des BR (lu dans
  l'orchestrateur, confirmé par le passage réel 190 où seule Olivia est appelée). Le retour sur les BR
  va donc à Olivia, qui produit les UC à partir des BR. Faire relancer Sophie serait une nouvelle
  étape de pipeline, hors du lot.
- **« Olivia pour les UC »** : aucun chemin ne relance Olivia une fois les UC produits. Une annotation
  `use_case` est refusée avec un 400 qui le dit, plutôt qu'acceptée puis ignorée. L'interface n'offre
  pas de contrôle par UC.
- **« Emma pour le SDS »** : le SDS final est assemblé sans LLM (`write_sds` = « build_sds (no LLM) »,
  0 jeton sur l'exécution 186). Une annotation `sds_section` est refusée (400), et l'interface
  avertit que le texte libre des portes SDS et BUILD ne sera relu par personne.
- **Retrait de `_tracer_annotations_non_relues`** : retiré pour les portes dont la réinjection est
  prouvée, gardé pour SDS et BUILD, conformément à la mission.

---

## 5. Décisions prises seul

1. **Stockage** dans le JSONB existant `execution.validation_history`, sans migration. Seule la
   **dernière décision** d'une porte est relue, pour éviter qu'un ancien rejet revienne après une approbation.
2. **Retour client passé à part** (`task_data["retour_client"]`), puis ajouté en fin de prompt par
   chaque agent, plutôt que mêlé aux données d'entrée. Le bloc est ainsi identifiable dans
   `llm_interactions`, et le prompt reste identique à l'octet quand il n'y a rien.
3. **Refuser plutôt que deviner** : un type, une section ou une porte sans lecteur donne un 400 explicite.
   Une approbation avec des éléments « à modifier » est refusée.
4. **Commentaires BR à Olivia** et non à Sophie (§4).
5. **Sections d'architecture commentées révisées même sans écart d'Emma**. Sinon, le commentaire
   sur `security_model` n'aurait jamais atteint Marcus : c'est exactement ce que montre l'exécution 188.
6. **Environnement de test** :
   - création de l'utilisateur **id 26, `lot-a-ui@example.com`**, dans `dh_ui_db` uniquement.
     L'e-mail en `.local` est refusé (422) par la validation d'e-mail ;
   - quatre copies de l'exécution 186 rattachées à cet utilisateur, par le script `/tmp/lotA_scripts/copie_186.py`,
     hors dépôt :

     | Projet | Exécution | Usage |
     |---|---|---|
     | 126 | 187 | captures |
     | 127 | 188 | architecture |
     | 128 | 189 | experts, restée `COMPLETED` faute de statut |
     | 129 | 190 | BR |

---

## 6. Erreurs commises pendant la session

- **File ARQ** : mon script de copie a d'abord gardé `arq_queue_name='digital-humans'`. Le premier job
  de reprise de 188 a donc été enfilé sur la file `digital-humans` **de la base Redis 4**, celle de
  l'environnement de test.
  - Sans effet sur la production : le worker de production lit sa propre base Redis (1 par défaut),
    et le job n'a jamais été consommé.
  - Correction : remise à NULL de `arq_queue_name` sur 187 à 190, suppression du job orphelin dans la base 4,
    correction du script, nouvelle soumission depuis l'interface (enfilée sur `dh-ui`).
- **Doublons dans `deliverable_items`** sur 190 (`UniqueViolation` dans le journal du worker) : la copie
  avait aussi recopié les UC de 186, et Olivia en a régénéré. C'est un artefact de mes copies : en
  production, une exécution en attente de validation BR n'a pas encore d'UC.
- **Mesure de référence contaminée** : abandonnée et refaite (§0).
  Le `pkill` qui l'a arrêtée a aussi tué mon propre shell.
- **Commit `026ac75`** : la première version importait `./review`, qui n'était pas dans le commit. Je l'ai
  amendée avant toute suite (non poussée).

---

## 7. Nettoyage

- `/tmp/lotA_ref`, l'extraction de référence qui contenait une copie de `backend/.env` en 600, est supprimé en fin de session.
- Les exécutions 187 à 190 et l'utilisateur 26 restent dans `dh_ui_db`, pour une relecture des captures.
- Le mot de passe de l'utilisateur 26 est dans `/tmp/lotA_scripts/mdp` (600).
