# Rapport — version d'une org connectée par OAuth ou jeton ; PLATFORM STATE pour Sophie, Olivia et Marcus (18/12/2026)

Branche `correctifs/org-version-portees-20261218`, partie de `9922752` (fiche de mission ; studio à `fb5a9f3`).
**Rien n'est poussé ni fusionné.** Session autonome, sans humain pour répondre : les décisions prises seul sont
listées à la fin. Aucun appel Anthropic, Stripe ou Salesforce (faux sous-processus, faux client HTTP) ; aucun appel au
Spark ; aucune unité redémarrée ; aucune exécution SDS ou BUILD. **Aucune migration** ; `dh_ui_correctifs` n'a pas été
écrite. `dh_ui_db` : lecture seule (`SET default_transaction_read_only=on`), aucun identifiant déchiffré (seuls les
libellés et leur forme ont été regardés).

Un incident à signaler (règle 1) : la première version d'un de mes tests rouges (état des lieux) n'avait pas remplacé
`subprocess.run` ; elle a lancé **un** `sf org display --target-org admin@client.test` local (utilisateur fictif, jamais
authentifié sur ce serveur : sortie `2`, avertissement de mise à jour du CLI). Sans authentification, le CLI n'a aucun
jeton à envoyer : je n'ai aucun indice d'une requête vers Salesforce, mais je ne l'ai pas tracé au niveau réseau. La
fixture refuse désormais tout sous-processus réel par défaut.

## Commits

| Commit | Étape |
|---|---|
| `5bdbd86` | §1 — version lue par le chemin de connexion (CLI, sinon REST) ; état des lieux sans `sf` : échec nommé |
| `5d31579` | §2 — portées PLATFORM STATE par agent canonique du registre ; référence B2 (entrée `pm`) |
| `24189a9` | Deux régressions **introduites par `5d31579`**, trouvées par la suite « après » : rôles du front régénérés (`research`), test G1 rendu indépendant de la base |
| (dernier) | Rapport et CHANGELOG |

## Suite complète

Environnement : `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`, venv
`/root/workspace/digital-humans-production/backend/venv/bin/python3`, `python -m pytest tests/ -q -p no:cacheprovider`
(sans `-x`). Une seule suite à la fois (`cwd` des processus `pytest` vérifié avant chaque lancement).

- **Avant, premier passage** — `9922752`, worktree détaché `/tmp/orgv-ref`, **sans** `node_modules` :
  `5 failed, 2480 passed, 57 skipped, 7 xfailed in 2088.46s`. Échecs : les 2 `vauclerc_b` connus,
  `test_vauclerc_e_pause_opus` (à délais ; des tests ciblés tournaient dans mon worktree) et
  `test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage[sophie|marcus]` (503 : `@openuidev/lang-core`
  introuvable). Ces derniers couvrent le chat OpenUI, que le §2 touche : `npm ci --ignore-scripts` dans le
  `frontend/` des deux worktrees, puis référence relancée.
- **Avant** — `9922752`, avec `node_modules` : `2 failed, 2511 passed, 29 skipped, 7 xfailed in 2238.63s (0:37:18)`.
  Échecs : `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57|95]`, les 2 connus. Conforme à la
  fiche.
- **Après, premier passage** — `5d31579` : `4 failed, 2540 passed` — les 2 connus et **2 régressions de mon fait** :
  `test_g6_famille_roles_inventaire::test_le_front_lit_les_roles_generes_depuis_le_registre` (fichier généré du front
  non régénéré après l'alias `research`) et `test_g1_chat_trace_et_propositions::test_la_directive_de_langue_du_projet_ne_s_applique_pas_au_chat`
  (`pm` ayant une portée, le test sans base lisait l'exécution 42 : `UndefinedTable`). Corrigées dans `24189a9`.
- **Après** — `24189a9` : `2 failed, 2542 passed, 29 skipped, 7 xfailed in 2165.79s (0:36:05)`. Échecs : les 2
  `vauclerc_b` connus, seuls. 2542 = 2511 + 31 nouveaux tests (14 + 17).

## §1. Org connectée par OAuth ou par jeton

### Carte réelle des chemins de connexion (lu dans le code ; données : `dh_ui_db`, lecture seule)

| Chemin | Appelant aujourd'hui | Ce qui est stocké | Ce qui permet ensuite de parler à l'org | Projets dans `dh_ui_db` |
|---|---|---|---|---|
| **A. Modale Paramètres, « SFDX CLI »** (méthode par défaut) : `PUT /projects/{id}/settings` puis `POST /projects/{id}/test-salesforce {auth_method: sfdx}` → `sfdx force:org:display --target-org <utilisateur>` | `ProjectDetailPage` → `ProjectSettingsModal` | `sf_username`, `sf_org_id` et `sf_instance_url` (rendus par le CLI), `sf_connected` ; **aucun identifiant** | l'authentification `sf` du serveur (faite à la main par l'opérateur : `sf org login web`) | 126 à 134 (sans identifiant) |
| **B. Modale Paramètres, « OAuth »** : `PUT /settings` (clé + secret) puis `POST /test-salesforce {auth_method: oauth}` → `client_credentials` sur login/test.salesforce.com, puis `GET {instance}/services/data/` | idem | `project_credentials` `SALESFORCE_TOKEN` : **valeur = secret client (Fernet), libellé = clé client** ; `sf_connected` ; le jeton obtenu n'est **pas** stocké | rien d'autre que clé + secret : un jeton frais par `client_credentials` à chaque usage ; **pas d'authentification `sf`** | 84 |
| **C. Wizard API, étape 4** : `PUT /wizard/{id}/step/4 {sf_access_token}` ; test : `POST /wizard/{id}/test/salesforce` (`/services/oauth2/userinfo`) | **aucun appelant dans le frontend** (`wizardApi.updateStep` et `testSalesforce` ne sont appelés nulle part) | `SALESFORCE_TOKEN`, **valeur = jeton d'accès (Fernet), libellé = « Salesforce Access Token »** ; `sf_connected = True` posé **sans aucun test** | le jeton d'accès stocké (durée de vie d'une session Salesforce, pas de jeton de rafraîchissement) ; pas de `sf` | 85, 88, 105, 122, 125 (anciens) |
| **D. `environment_service`** (`sf org login access-token`, JWT, refresh token) | `api/routes/environments.py`, **non monté** dans `main.py` | — | — | `project_environments` : 0 ligne |

**Parcours du client dans le studio aujourd'hui** : page projet → Paramètres → Salesforce, méthode A (par défaut) ou
B. Le nouvel assistant de projet (`ProjectWizard`) n'a pas d'étape de connexion Salesforce. Le chemin C n'est plus
atteint par l'interface ; ses lignes existent encore en base.

### Fait (preuve exécutée)

- `lire_version_org` (`app/services/version_salesforce.py`) : **CLI** (`sf org display`) si le projet a un utilisateur
  (ou un id d'org) et que `sf` répond ; **sinon REST** : `GET {instance}/services/data/` → version la plus élevée
  servie, avec l'identifiant stocké — jeton d'accès (libellé « Salesforce Access Token ») tel quel, ou Connected App →
  jeton frais par `client_credentials` sur le même serveur d'authentification qu'à la connexion
  (`url_d_authentification`, désormais partagée avec la route OAuth). URL d'instance bornée par `url_guard` (SEC-09),
  redirections non suivies. **Aucun des deux** → `RuntimeError` portant les deux motifs, que `version_de_reference`
  nomme `VersionDeReferenceIntrouvable` (comme avant : pas de repli sur le coffre). Aucun secret dans les messages
  (testé). `LIBELLE_JETON_D_ACCES` est la constante du wizard (même valeur que les lignes en base).
- **État des lieux** (`_get_salesforce_metadata`) : il ne peut **pas** fonctionner sans `sf` — ses six lectures (org,
  types de métadonnées, objets, paquets, limites, describe) passent toutes par le CLI. Avant, pour une org B ou C,
  les six échouaient l'une après l'autre et la fonction rendait `success: True` avec 0 objet, 0 paquet, et
  l'enregistrait comme livrable : Marcus aurait conçu sur une org vide (repli silencieux). Désormais `sf org display`
  en échec → `success: False`, `error: "org_non_authentifiee_dans_sf: …"`, rien d'autre n'est tenté ni enregistré ;
  la phase 3.0 continue avec la note existante « Metadata retrieval failed - proceeding with empty state ». La version
  de l'org, elle, est lue par REST au premier appel d'expert.
- Tests `backend/tests/test_org_version_connectee.py` (14) : CLI ok → CLI seule, aucun appel REST ; CLI absente
  (`FileNotFoundError`) ou org hors `sf`, jeton stocké → REST, en-tête `Bearer` ; Connected App → `POST` token
  (`grant_type=client_credentials`, test.salesforce.com pour une sandbox) puis `GET` ; sans utilisateur → REST
  directement, `sf` jamais lancé ; ni CLI ni identifiant → erreur nommée avec les deux motifs ; jeton expiré (401) et
  Connected App refusée (400) → erreur nommée sans secret ; destination refusée → erreur, aucun appel HTTP ; **contrôle
  négatif** : projet non connecté → coffre (68.0), aucun `sf`, aucun HTTP, identifiant jamais lu ; appel d'expert
  (`apply_platform_state`) d'un projet connecté par jeton → bloc en 66.0 ; état des lieux sans `sf` → échec nommé.
  **Rouge → vert** : les deux fichiers copiés seuls dans `/tmp/orgv-ref` (`9922752`) → 12 des 14 échouent
  (`VersionDeReferenceIntrouvable` sur `FileNotFoundError` / `sf org display a échoué` ; attributs absents ;
  état des lieux qui lit l'org en CLI au lieu de s'arrêter) ; les 2 verts sont les contrôles (CLI seule ; projet non
  connecté). Après : 14/14.

### Proposition, non faite : un état des lieux pour les orgs B et C

1. **Connected App (B)** — au moment de l'état des lieux (pas de la connexion : le jeton de `client_credentials` ne se
   rafraîchit pas et expire avec la session), obtenir un jeton frais puis
   `sf org login access-token --instance-url … --alias dh-projet-<id> --no-prompt` (jeton par `SF_ACCESS_TOKEN`), et
   lancer les six lectures sur cet alias ; `sf org logout` à la fin. Coût : ~30 lignes et un test ; réserve : le
   trousseau du CLI du serveur porterait (temporairement) le jeton d'un client — à décider par Sam (cloisonnement).
2. **Jeton d'accès du wizard (C)** — expiré en quelques heures, sans rafraîchissement : rien à faire côté serveur ;
   demander une reconnexion (chemin A ou B). Retirer `sf_connected = True` posé sans test à l'étape 4 serait cohérent.
3. Alternative lourde : réécrire l'état des lieux en REST (sobjects, describe, limits, Tooling pour les paquets ;
   les types de métadonnées demandent l'API Metadata). Non recommandé maintenant.

## §2. Consignes PLATFORM STATE : Sophie, Olivia, Marcus

### Constat remesuré

- Code (inventaire AST des appels `generate_llm_response[_async]` / `generate_json_response`, `app/` et `agents/`) :
  `pm` (Sophie), `ba` (Olivia), `architect` (Marcus), `research_analyst` (Emma, rôle), `research` (Emma, lots du SDS,
  `sds_section_writer`), `sophie` (chat, analyse d'impact des CR), `apex_developer`, `lwc_developer`, `admin`,
  `devops`, `data_migration`, `qa_tester`, `trainer` ; trois appels dynamiques (`profile['agent_type']` du registre
  pour le chat studio et HITL ; relais interne de `llm_service`).
- `dh_ui_db.credit_transactions` (colonne `agent_type`, remplie depuis le 16/12) : `architect` 42, `qa_tester` 24,
  `ba` 15, `sophie` 14, `pm` 1, `research_analyst` 2, `devops` 2, `data_migration` 2, `trainer` 2, `juge_qualite` 1.
  `llm_interactions` porte l'`agent_id` canonique (`marcus`, `olivia`…), pas l'`agent_type`.
- Le YAML attendait `pm_orchestrator`, `business_analyst`, `solution_architect` ; la comparaison était faite sur le
  texte brut. Résultat : Sophie, Olivia, Marcus **et Emma** sans bloc, ainsi que, dans le chat, Diego (`apex`), Zara
  (`lwc`), Elena (`qa`), Aisha (`data`) ; Raj (`admin`) et Jordan (`devops`) le recevaient dans le chat.

### Fait (preuve exécutée)

- **Une seule table** : les alias de `config/agents_registry.yaml` (déjà la source de `llm_router.cle_tache`).
  `platform_state._scope_for` ramène l'`agent_type` à l'identifiant canonique, puis cherche la portée. Les listes du
  YAML sont en identifiants canoniques. `research` ajouté aux alias d'Emma (il était déjà Emma dans
  `llm_routing.yaml` ; aucune règle `routage_par_tache` ni requête RAG ne l'utilise — vérifié par `grep`).
- **Portées** (logique `full` / `review` / `design` / `short` inchangée) :

  | Agent | Portée | Pourquoi |
  |---|---|---|
  | Diego, Zara, Raj, Jordan, Aisha | `full` | inchangé : ils écrivent ou déploient du code et des métadonnées |
  | Elena | `review` | inchangé (`qa_tester`) ; `qa_engineer`, aussi alias d'Elena, était en `full` : doublon retiré |
  | Marcus | `design` | inchangé dans l'intention (le YAML le visait sous `solution_architect`) : architecture |
  | Olivia | `design` | idem (`business_analyst`) : ses UC fixent les règles d'accès et d'intégration |
  | **Emma** | `design` | elle rédige le SDS et l'analyse de couverture : la directive « ne pas prescrire de couches FLS/CRUD manuelles dans les sections sécurité du SDS » s'adresse d'abord au rédacteur du SDS |
  | Sophie | `short` | inchangé dans l'intention (`pm_orchestrator`) : extraction des BR, nommage et retraits suffisent |
  | Lucas | `aucune` | inchangé (rien avant) ; déclaré exprès |

- **Rien d'ignoré en silence** : un `agent_type` inconnu du registre, ou un agent du registre absent de toutes les
  listes, est écrit au journal (`WARNING`, une fois par motif et par processus) ; le test
  `test_aucun_agent_type_du_pipeline_n_est_oublie` énumère les `agent_type` du code (AST) et du registre et échoue sur
  tout oubli, doublon de portée ou agent manquant. Les appels de `juge_qualite` et `validateur_savoir_faire` passent
  directement par le routeur (`complete_sync`), sans injection : hors champ, comme avant.
- **Effet sur la taille des prompts du SDS** (exécution 200, projet 140 non connecté → Winter '27 / 68.0 ; blocs
  mesurés par `_build_block`, séparateur compris) : `design` 1 287 car., `short` 474 car. (`full` 1 573, `review` 653,
  inchangés). Appels du SDS de la 200 qui le reçoivent désormais (`llm_interactions` + `credit_transactions`) :
  Sophie 1 (Opus), Olivia 14 (Opus), Marcus 4 (Opus : conception, écarts, question) + 24 (Sonnet : WBS), Emma 2 (Opus).
  Total **+57 102 caractères**, ≈ **14 300 jetons** d'entrée (estimation à 4 car./jeton, non comptée par l'API — aucun
  appel Anthropic), soit ≈ **21 crédits** au barème `model_pricing` (Opus 2 / 1 000 jetons d'entrée, Sonnet 1) en
  borne haute, sans cache ; la 200 a consommé 18 512 crédits (somme `credit_transactions`) : +0,1 %. Les appels de la
  WBS de Marcus mettent leur prompt système en cache : le bloc, identique dans une exécution, y est écrit une fois puis
  relu à 0,05 crédit / 1 000 jetons ; l'effet réel est plus bas.
- **Chat — ce qui est voulu** : le code le dit deux fois. `_directives_systeme` (G1) applique PLATFORM STATE au chat
  et lui retire seulement la directive de langue ; `openui_chat.parties_systeme` écrit « l'état de la plateforme y est
  ajouté par `generate_llm_response` ». Le chat reçoit donc le bloc de la portée de son agent. Conséquence, dite
  platement : le chat de Marcus, d'Olivia et de Sophie le reçoit désormais (Marcus : ≈ 322 jetons de plus par tour,
  ≈ 0,3 crédit en Sonnet ; la 200 a eu 27 tours de chat de Marcus, ≈ 9 crédits), et aussi celui de Diego, Zara,
  Elena et Aisha, qui ne le recevaient pas. Si Sam préfère que le chat n'en reçoive aucun, le seul point à changer
  est la branche « chat » de `_directives_systeme` — mais le chat du studio (`studio_chat`) ne passe pas de `tache`,
  il faudrait donc d'abord lui en donner une (ce qui touche le consentement Opus) : non fait.
- Tests `backend/tests/test_portees_platform_state.py` (17) : énumération AST ; chaque `agent_type` du SDS → sa portée
  et son bloc avec la version de l'exécution (66.0, org simulée) ; Sophie, Olivia, Marcus de bout en bout par
  `generate_llm_response` jusqu'au routeur (faux) ; **contrôle négatif** : Lucas (`trainer`) ne reçoit rien, un
  inconnu ne reçoit rien et est signalé ; chat de Marcus : bloc oui, directive de langue non ; chat de Lucas : rien.
  **Rouge → vert** : sur `9922752`, 10 des 17 échouent (`architect`, `ba`, `pm`, `research`, `research_analyst`,
  `sophie` sans portée ; énumération : `research` inconnu du registre ; bout en bout ; inconnu non signalé ; chat de
  Marcus sans bloc) ; les 7 verts sont les contrôles (`full`, `review`, présence des agent_type). Après : 17/17.
- Référence à l'octet du lot B2 (`fixtures/ui_lot_b2_reference_requetes_pipeline.json`) : une seule entrée change,
  `generate_llm_response` / `pm`, qui porte désormais le bloc `short` (diff exécuté : une clé, `system_prompt`) ;
  retouchée seule, format de sérialisation vérifié identique, docstring du test mise à jour.

## Constats infirmés

- « `environment_service` sait faire `sf org login access-token` » : vrai dans le code, mais **inatteignable** — le
  routeur `environments.py` n'est pas monté dans `main.py` et `project_environments` est vide dans `dh_ui_db`.
- « Le parcours OAuth stocke un jeton » : non. Le chemin B stocke la clé et le secret de la Connected App ; le jeton
  est obtenu puis jeté. Seul le chemin C stocke un jeton d'accès. D'où la lecture REST à deux variantes.

## Ouvert

1. **`client_credentials` sur login/test.salesforce.com** : la route de connexion OAuth (chemin B) envoie la demande
   de jeton au serveur générique, et la lecture de version fait de même (même règle). D'après ce que je sais de
   Salesforce (lu, non vérifié ici), ce flux exige le domaine My Domain de l'org ; si c'est le cas, la connexion B
   elle-même échoue aujourd'hui, avant toute lecture de version. À vérifier au prochain test avec une org.
2. **SEC-09 sur la connexion OAuth** : `POST /projects/{id}/test-salesforce` (chemin B) envoie le jeton à
   `{sf_instance_url}/services/data/` sans passer par `url_guard` (contrairement au wizard et, désormais, à la lecture
   de version). Hors fiche, non corrigé.
3. **Libellé partagé, deux natures** : `GET /projects/{id}/settings` classe toute ligne `SALESFORCE_TOKEN` à libellé
   non vide en « oauth » ; une ligne du wizard s'affiche donc comme une Connected App de clé « Salesforce Access
   Token ». La lecture de version les distingue par ce libellé (seul discriminant stocké). Une colonne de nature
   (ou un type `SALESFORCE_CONNECTED_APP`) serait plus sûre : migration, non faite.
4. **Le projet 106** porte une ligne `SALESFORCE_TOKEN` dont le libellé ressemble à un nom d'utilisateur (ni clé
   client, ni libellé du wizard) ; il n'est pas connecté. S'il l'était, la lecture la traiterait comme une Connected
   App et échouerait avec une erreur nommée (pas de repli). Origine non trouvée.
5. **Version REST et version CLI** : je suppose (lu, non exécuté) que l'`apiVersion` de `sf org display` est la plus
   haute version servie par `/services/data/` ; si une org en avant-première servait une version que le CLI ne
   rapporte pas, les deux chemins pourraient différer d'une release.
6. Mémoire par processus et reconnexion dans l'heure : inchangés (Ouverts 1 et 5 du rapport versions d'API).

## Non fait, et pourquoi

- État des lieux des orgs B et C : proposé ci-dessus, non fait (décision de cloisonnement à prendre ; la fiche
  demandait de proposer).
- Chat sans PLATFORM STATE : non fait, le code dit que c'est voulu (voir §2) ; il faudrait d'abord donner une `tache`
  au chat du studio.
- Lucas sans bloc : laissé tel quel (la portée `short` — nommage Agentforce — lui serait utile ; hors fiche).
- Pas de migration : aucune colonne nécessaire.

## Au prochain test avec une org connectée

- Chemin A (CLI) : le journal ne doit montrer aucune ligne « version lue par REST » ; l'état des lieux doit réussir.
- Chemin B (OAuth) : vérifier d'abord que la connexion elle-même passe (Ouvert 1) ; puis qu'un appel d'expert
  journalise « version lue par REST » avec la version de l'org, et que la phase 3.0 dit
  `org_non_authentifiee_dans_sf` (au lieu d'un état des lieux « réussi » et vide).
- Les prompts de Marcus (conception, WBS) et d'Olivia doivent contenir
  `PLATFORM STATE (reference: Salesforce <release de l'org>, API <version>)` et les directives de conception ;
  celui de Sophie (extraction des BR) le bloc court ; aucun `WARNING [platform_state]` au journal du worker.

## Décisions prises seul (session sans humain)

1. Ordre de lecture : CLI d'abord dès que le projet a un utilisateur, REST ensuite. Le mode de connexion n'est pas
   stocké ; une org B dont l'utilisateur est aussi authentifié dans `sf` donne la même org, donc la même version.
2. Connected App : jeton frais par `client_credentials`, comme la connexion (« même chemin »), plutôt qu'un `GET`
   anonyme de `/services/data/`.
3. Inconnu de portée : avertissement au journal et test, pas d'exception (une exception casserait un appel LLM pour
   un `agent_type` hors pipeline).
4. Emma en `design` ; Lucas en `aucune` (inchangé) ; Elena en `review` seulement (doublon `qa_engineer` retiré).
5. Chat : même portée que l'agent (intention écrite du code), au lieu de le figer à l'état d'avant.
6. État des lieux : échec nommé quand `sf org display` échoue (petit, testé) ; la mise en place d'une authentification
   `sf` pour les orgs B et C est seulement proposée.
