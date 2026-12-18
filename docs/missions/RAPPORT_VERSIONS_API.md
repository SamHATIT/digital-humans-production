# Rapport — plus aucune version d'API Salesforce en dur (18/12/2026)

Branche `correctifs/versions-api-20261218`, partie de `95ce1ae` (fiche de mission, code = `ea353f3`). **Rien n'est
poussé ni fusionné.** Session autonome, sans humain pour répondre : les décisions prises seul sont listées à la fin.
Aucun appel Anthropic, Stripe ou Salesforce (pas de `sf` réel : faux sous-processus et faux client HTTP dans les
tests) ; aucun appel au Spark ; aucune unité redémarrée ; aucune exécution SDS ou BUILD. **Aucune migration** : aucune
colonne n'a été nécessaire ; `dh_ui_correctifs` n'a pas été écrite.

## Commits

| Commit | Étape |
|---|---|
| `f58d872` | Source unique (`version_salesforce`) ; as-is : version de l'org lue et mémorisée ; org vierge ; `SF_API_VERSION` supprimé |
| `24c10d8` | BUILD et déploiement : `sfdx_service`, Jordan (+ `execution_id` jamais transmis), Flow de Raj, exécuteur d'agents, route de paquet |
| `e81816d` | Prompts du BUILD (Diego, Zara, Raj, Jordan) ; constantes de prompt mortes retirées ; règle 2 de Raj |
| `8d40bfe` | Seuils d'ancienneté sourcés ; fetcher Tooling ; tableau qualité META001 ; sonde OAuth |
| `7ef0f83` | Tests (47), rouge → vert mesuré commit par commit |
| (dernier) | Rapport et CHANGELOG |

## Suite complète

Environnement : `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`, venv
`/root/workspace/digital-humans-production/backend/venv/bin/python3`, `python -m pytest tests/ -q -p no:cacheprovider`.
Une seule suite à la fois (vérifié par le `cwd` des processus `pytest` avant chaque lancement) ; `node_modules`
installés (`npm ci --ignore-scripts`) dans le `frontend/` des deux worktrees.

- **Avant** — `95ce1ae`, worktree détaché `/tmp/versions-api/ref` :
  `3 failed, 2463 passed, 29 skipped, 7 xfailed in 2492.76s (0:41:32)`.
  Échecs : `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57|95]` (les 2 connus) et
  `test_vauclerc_e_pause_opus::test_complete_sync_ne_coupe_pas_un_appel_en_pause` (test à délais, sensible à la
  charge ; des tests ciblés tournaient en même temps dans mon worktree). La fiche annonçait 2 échecs + peut-être le
  test de chronologie WBS : mesuré, c'est 2 + un autre test à délais ; le test WBS est passé.
- **Après** — `7ef0f83` (ce worktree) :
  `2 failed, 2511 passed, 29 skipped, 7 xfailed in 2152.45s (0:35:52)`.
  Échecs : les 2 `vauclerc_b` connus, seuls. 2511 = 2463 + 47 nouveaux tests + `pause_opus` redevenu vert.
- Passage intermédiaire des voisins (59 fichiers, avant le dernier ajustement) : 7 échecs, dont 5 **introduits par
  moi** (3 `g7`, 1 `lot_d`, 1 `sec03`), corrigés avant les commits (voir §3).

## §1 Inventaire classé

Refait au 18/12 : `git grep` sur `backend/app`, `backend/agents`, `backend/prompts`, `backend/config`, `backend/data`,
`tools/`, `scripts/`, `frontend/src` (hors `node_modules`), avec et sans contexte (`apiVersion`, `sourceApiVersion`,
`<version>`, `api_version`, `API 6x.0`, `/services/data/v`, noms de release). **`tools/`, `scripts/` et
`frontend/src` : aucune occurrence.** La fiche en listait 19 ; j'en ai relevé 9 de plus (marquées ✚).

**Versions de travail → désormais `version_salesforce` (exécution / projet ; sans contexte : coffre, explicitement)**

| Où | Avant | Après |
|---|---|---|
| `app/config.py` `SF_API_VERSION` | 67.0 | **supprimé** (voir §2) |
| `app/salesforce_config.py` `SalesforceConfig.api_version` ✚ | `settings.SF_API_VERSION` | supprimé |
| `pm_orchestrator_service_v2` as-is : `--api-version` de `sf org list metadata-types` ✚ | 67.0 (via ci-dessus) | version de l'org, lue par l'as-is |
| `pm_orchestrator_service_v2._create_metadata_summary` (repli) ✚ | 67.0 | version de l'org |
| `data/standard_salesforce_asis.json` (org vierge, lue par l'as-is greenfield) ✚ | « Summer '26 (API 67.0) » | posée au chargement (`charger_asis_standard`) |
| `sfdx_service` : `sourceApiVersion` ×3, `<apiVersion>` ×2, `generate_sfdx_package` (défaut), notes de version | 59.0 | `SFDXService._version_api()` |
| `api/routes/deployment.py` `api_version` | 59.0 | `None` → exécution, sinon coffre |
| `sf_admin_service` Flow (l. ~820) | 59.0 | version de l'exécution |
| `jordan_deploy_service` package.xml final | 59.0 | version de l'exécution / du projet |
| `agent_executor` `_class_meta` / `_trigger_meta` | 60.0 | version de son exécution |
| `salesforce/metadata_fetcher.py` ×2 | 65.0 | `apiVersion` de son `sf org display` (absent → échec) |
| `metadata_preprocessor.CURRENT_API_VERSION` | 65.0 | paramètre obligatoire (version de l'org analysée) |
| `api/routes/projects.py` sonde OAuth ✚ | `/services/data/v59.0/` | `/services/data/` puis la version la plus récente servie |

**Exemples dans un prompt → la version de l'exécution (`$api_version`)**

| Où | Avant |
|---|---|
| `prompts/agents/diego_apex.yaml` ✚ (gabarit réellement lu) | `<apiVersion>59.0` |
| `prompts/agents/zara_lwc.yaml` ✚ | `<apiVersion>59.0` |
| `prompts/agents/raj_admin.yaml` ✚ | « API version 59.0 », « FORBIDDEN PROPERTIES (API 59.0) », « API 67.0 (Summer 26 checklist) » |
| `prompts/agents/jordan_devops.yaml` (deploy) | aucune version demandée pour package.xml → `<version>$api_version</version>` |
| `agents/roles/*.py` `BUILD_PROMPT` (Diego, Zara, Raj), `DEPLOY_PROMPT` (Jordan) | 59.0 — **constantes mortes, retirées** |

Constat sur les prompts (lu, puis confirmé par les tests qui rendent le vrai gabarit) : la fiche citait les constantes
Python ; or `PromptService` ne lit que les YAML, et ces constantes n'ont **aucun lecteur** (`git grep -nE
'\b(BUILD_PROMPT|SPEC_PROMPT|DEPLOY_PROMPT)\b'` : seulement leurs définitions). Les versions vivantes étaient dans
les YAML, que la fiche ne citait pas.

**Seuils relatifs — décision au §2.** `metadata_preprocessor` 50.0 / 58.0 ; `quality_dashboard` META001 `< 50.0` ✚.

**Constantes légitimes (restent)**

- `config/platform_state.yaml` : « SOAP login() (API 31.0-64.0) retires in Summer 27 » — fait historique.
- `metadata_preprocessor.DERNIERE_VERSION_DEPRECIEE = 40.0` — fait historique sourcé (§2).
- Commentaires et docstrings qui disent « avant : 59.0 / 67.0 » ; la docstring de `version_salesforce` (table du coffre).
- `budget_service` (75.0), `alertes_fournisseurs` (60.0), etc. : prix et délais, sans rapport.

## §2 Correction — fait

- **Une seule source.** `version_salesforce` gagne `version_du_coffre()` (appelant sans contexte, explicitement),
  `version_du_projet()`, `version_api(execution_id, project_id)` et `memoriser_version_org()`. Un `execution_id`
  `"0"` ou `""` (les rôles le passent en texte) n'est plus pris pour une exécution. Plus aucune valeur par défaut en dur.
- **`SF_API_VERSION` supprimé.** Ses seuls lecteurs (`git grep`) étaient `SalesforceConfig.api_version`, lu
  uniquement par l'as-is (`--api-version`, repli du résumé). `Settings` a `extra = "ignore"` : un `.env` qui porte
  encore la variable démarre (lu dans `app/config.py`, non exécuté contre un vrai `.env` de production).
- **Jordan ne transmettait pas l'exécution** (trouvé pendant la mission) : `JordanDeployService` lisait
  `getattr(self, "execution_id", None)` sans jamais le poser ; `sf_admin_service` recevait `None` et déployait dans la
  version du **coffre** même pour un projet connecté. `PhasedBuildExecutor` passe désormais `execution_id`, et
  Jordan le transmet à `SFAdminService` et à `SFDXService` (test `test_jordan_transmet_l_execution_au_service_admin`).
- **État des lieux (as-is).** `_get_salesforce_metadata` lisait déjà `sf org display` (async) sans se servir de
  `apiVersion`, puis passait 67.0 à `metadata-types`. Désormais la version lue est mémorisée
  (`memoriser_version_org`), sert à `--api-version` et au résumé de Marcus ; illisible → erreur nommée (l'as-is
  échoue comme avant, avec le message). Pas de second `sf org display` : la mémoire de `version_salesforce` sert
  ensuite.
- **Raj, « FORBIDDEN PROPERTIES (API 59.0) ».** Lu dans le coffre (`api-metadata--customobject`) : sept des huit
  propriétés sont documentées comme champs de `CustomObject`, disponibles depuis l'API 18.0 à 35.0 selon le champ ;
  la huitième, `enableChangeDataCapture`, n'y apparaît pas (le coffre ne la cite que pour
  `Test.enableChangeDataCapture()` en Apex). **Rien n'est propre à 59.0.** (Le message du commit `e81816d` dit « ces
  champs … existent depuis l'API 18 à 35 » pour les huit : c'est trop large pour `enableChangeDataCapture` ; non
  amendé, le commit n'étant pas le dernier.) Mention de version retirée. Liste
  inchangée (aucune interdiction ajoutée ni retirée, vérifié par test). La justification « will cause deployment
  failure » n'est sourcée pour aucune des huit isolément ; je l'ai remplacée par ce que le coffre dit : la liste est
  celle du gabarit d'objet minimal, et certaines ont des dépendances (`enableBulkApi`/`enableSharing`/
  `enableStreamingApi` ensemble ; `enableEnhancedLookup` exige `enableSearch`). **Non sourcé** : que
  `enableChangeDataCapture` ne soit pas un champ de `CustomObject` (le coffre n'a pas la liste complète des champs ;
  je ne l'ai donc pas écrit dans le prompt).
- **Seuils (`metadata_preprocessor`, `quality_dashboard` META001).** Décision :
  - **HIGH, fixe** : ≤ 40.0. Fait historique : 31.0–40.0 dépréciées à partir de Summer '27, retirées en Summer '28
    (coffre `api-metadata--meta-api-eol`). Ce n'est pas une version de travail, il ne doit pas suivre la courante.
  - **MEDIUM, relatif** : plus de 9 releases sous la version courante (`RELEASES_SUPPORT_GARANTI`), Salesforce
    garantissant le support « au moins trois ans » (coffre `api-end-of-life`, `api-metadata--meta-api-eol`).
    Avec 68.0 : < 59.0. META001 suit la même règle (version de l'exécution ; route `/file` : coffre).
  - Avant : 50.0 / 58.0, sans source, contre une « courante » de 65.0. Effet : une classe en 41–49 passe de HIGH à
    MEDIUM ; une classe en 58.0 reste MEDIUM avec 68.0.

## §3 Tests — fait

`backend/tests/test_versions_api.py`, 47 tests. Rouge puis vert, **mesuré** dans un worktree détaché sur chaque commit
(seul ce fichier copié) :

```
95ce1ae : 46 failed, 1 passed   (le passant : contrôle négatif du garde-fou)
f58d872 : 37 failed, 10 passed
24c10d8 : 16 failed, 31 passed
e81816d :  5 failed, 42 passed
8d40bfe : 47 passed
```

Raisons des rouges sur `95ce1ae` lues une par une (`--tb=line`) : `assert '59.0' == '66.0'` / `'68.0'`, `'67.0' ==
'66.0'` (as-is), fonctions absentes, `JordanDeployService` sans `execution_id`, gabarits contenant 59.0. Aucun rouge dû
au test lui-même — sauf deux erreurs **de mes tests**, trouvées en passant au vert et corrigées dans le test : une clé
de dictionnaire écrasée par un autre drapeau (`NO_TEST_CLASS`) et une arithmétique fausse (66 − 9 = 57, donc 56 est
signalée, pas 57).

- Fichiers générés : `sfdx-project.json`, `package.xml` (paquet et final de Jordan), `*-meta.xml` (classe, trigger,
  Flow, exécuteur d'agents), notes de version, route de paquet — **66.0 avec l'org simulée, 68.0 sans**, et aucune
  autre version présente dans le fichier. Les `*-meta.xml` des LWC et des objets ne sont pas générés par la
  plateforme : ils viennent du modèle, guidé par les gabarits (testés ci-dessous). Les objets n'ont pas d'apiVersion.
- Prompts : `generate_build` de Diego, Zara, Raj et `_execute_deploy` de Jordan rendent le **vrai** gabarit YAML
  avec les variables que le rôle passe : 66.0 / 68.0, aucune autre version, aucun `$api_version` non remplacé.
- Garde-fou : `\b[4-6][0-9]\.0\b` dans un contexte `apiVersion`, `sourceApiVersion`, `<version>`, `api_version`,
  `API_VERSION`, `API version`, `/services/data/v`, sur `backend/app`, `backend/agents`, `tools` (fiche) et aussi
  `backend/prompts`, `backend/config`, `backend/data` (où étaient les versions vivantes). Liste blanche : deux
  entrées justifiées dans le test. Contrôle négatif : il trouve les 3 littéraux réintroduits dans un arbre factice.
  Il a d'ailleurs attrapé deux de mes propres commentaires (« SF_API_VERSION (67.0) »), reformulés.
- Chaîne as-is → BUILD (`test_chaine_as_is_puis_build_une_seule_lecture_de_l_org`) : as-is, `SFAdminService`,
  paquet SFDX, bloc PLATFORM STATE, prompt de Diego — **1** `sf org display` au total.
- Deux tests existants appelaient `generate_build` sans base (`test_g7_sans_repli_silencieux`,
  `test_lot_d_agents_contrat`) : `generate_build` lit maintenant le projet de l'exécution avant l'appel LLM. Ils isolent
  cette lecture (`_projet_de_l_execution → None`), commentaire à l'appui. Un troisième
  (`test_vague1_a_sec03…ecrit_bien_un_fichier_normal`) construit `AgentExecutor` sans `__init__` : c'est le code qui
  a été rendu tolérant (`getattr(self, "execution", None)`), pas le test.

## §0, décision du 18/12 : « une fois, au plus tôt (as-is) » — vérifié, avec une nuance

Exécuté (faux lecteur, vrais `_directives_systeme` et portées du YAML) :

```
pm               bloc=False lectures_org=0      ← Sophie
ba               bloc=False lectures_org=0      ← Olivia
research_analyst bloc=False lectures_org=0      ← Emma
architect        bloc=False lectures_org=0      ← Marcus
apex_developer / lwc_developer / admin / devops / qa_tester / data_migration   bloc=True lectures_org=1
trainer          bloc=False lectures_org=0
```

- Avant l'as-is, aucun appel ne lit l'org : **la première lecture est bien l'as-is** (j'avais d'abord supposé que
  Sophie lisait l'org la première ; c'était faux, l'exécution l'a infirmé).
- Avant la mission, l'as-is ne mémorisait rien : le premier appel d'un expert (Elena, Jordan, Aisha en SDS, puis le
  BUILD) relisait l'org (synchrone, ≤ 30 s). Désormais une seule lecture sur la chaîne, **dans le même processus et
  dans l'heure** (voir « Ouvert »).

## Constats infirmés

- « Les versions des prompts sont dans `agents/roles/*.py` » (fiche §1) : ces constantes sont mortes ; les gabarits
  lus sont les YAML de `backend/prompts/agents/`.
- « La première connexion se fait à l'as-is » : **confirmé** par l'exécution ci-dessus ; ma propre hypothèse
  contraire est infirmée.
- « FORBIDDEN PROPERTIES (API 59.0) » : rien de propre à 59.0 (coffre).

## Ouvert

1. **Mémoire par processus.** La version d'org mémorisée vit dans le processus (`_cache_org`), une heure. Le BUILD
   lancé plus d'une heure après le SDS, ou dans un autre worker, relit l'org (une lecture `sf org display`, ≤ 30 s) ;
   les routes de l'API (tableau qualité) ont leur propre mémoire. Conforme à la règle de Sam (la version courante de
   l'org), mais ce n'est pas « la valeur mémorisée à l'as-is ». La figer par exécution demanderait une colonne
   (migration) et une décision : figer ou suivre l'org si elle monte de release entre SDS et BUILD. Non fait.
2. **Portées de PLATFORM STATE (hors fiche, exécuté ci-dessus).** Sophie (`pm`), Olivia (`ba`) et Marcus
   (`architect`) ne reçoivent **aucun** bloc PLATFORM STATE : le YAML attend `pm_orchestrator`, `business_analyst`,
   `solution_architect`, qui ne sont pas les `agent_type` passés à `generate_llm_response`. Les directives
   « design » (user mode, with sharing, intégrations) n'atteignent donc pas Marcus. Défaut antérieur, non corrigé ici
   (changerait les prompts du SDS).
3. **Projets connectés par OAuth seulement (lu, non exécuté).** `lire_version_org` passe par `sf org display` sur
   l'utilisateur du projet. Un projet connecté par OAuth sans authentification `sf` sur le serveur ferait échouer la
   lecture → `VersionDeReferenceIntrouvable` sur tout appel d'expert. Défaut de la mission Fontanel, non mesuré.
4. **Deux notions d'« org connectée ».** L'as-is part en mode « existant » si `sf_username` est renseigné, mais
   `_get_salesforce_metadata` et `version_salesforce` exigent `sf_connected`. Un projet avec utilisateur mais non
   connecté : as-is vide, version du coffre. Cohérent pour la version, à clarifier pour l'as-is.
5. **Reconnexion à une autre org dans l'heure** : la version mémorisée n'est pas oubliée par la route de connexion
   (et ne pourrait l'être que dans le processus de l'API, pas dans celui du worker).

## Non fait, et pourquoi

- Aucune migration, aucune écriture en base : rien ne le demandait.
- Sonde OAuth (`/services/data/` puis `/services/data/vXX.0/`) : testée avec un faux client HTTP seulement ; non
  essayée contre Salesforce (interdit). Hypothèse non vérifiée ici : la liste des versions est servie à un client
  authentifié et triable par `version`.
- `marcus_as_is_v2.fetch_and_preprocess_metadata` (fetcher Tooling + préprocesseur) : **aucun appelant** hors de son
  paquet (`git grep`) ; corrigé et testé, mais ce chemin ne tourne pas aujourd'hui.
- Routes `deployment` et `agent_tester` : démontées dans `main.py` ; corrigées quand même (versions en dur), sans
  les remonter.
- Pas de nouvelle directive de release dans `platform_state.yaml` (hors fiche).

## Ce qu'il faudra regarder au prochain BUILD réel

1. Projet **sans** org : `sfdx-project.json` / `package.xml` / `*-meta.xml` en **68.0** ; prompts de Diego/Zara/Raj
   avec `<apiVersion>68.0` ; package.xml de Jordan en `<version>68.0`.
2. Projet **avec** org : la même chose dans la version de l'org ; dans les journaux, un seul `sf org display` de
   version par heure et par processus (l'as-is en fait un pour ses métadonnées, qui alimente la mémoire). Vérifier que
   `sf org list metadata-types --api-version <version de l'org>` répond.
3. Le déploiement Jordan → `sf_admin_service` : `sourceApiVersion` = version de l'org du projet (avant : coffre).
4. Org en release plus ancienne que le coffre (fenêtre de release Salesforce) : déployer en 68.0 sur une org 67.0
   échouerait — c'est précisément pourquoi l'org connectée prime ; à observer si un projet sans org déploie quand même
   sur une org (incohérence `sf_username` / `sf_connected`, Ouvert 4).
5. Rapport d'as-is : drapeaux LOW_API_VERSION selon la nouvelle règle (HIGH ≤ 40.0 ; MEDIUM sous courante − 9).

## Décisions prises seul (session sans humain)

1. Constantes `BUILD_PROMPT` / `DEPLOY_PROMPT` retirées plutôt que corrigées : sans lecteur, elles dupliquaient les
   YAML et divergeaient.
2. `SF_API_VERSION` supprimé (aucun lecteur légitime après correction de l'as-is).
3. Seuils : HIGH fixe (≤ 40.0, fait sourcé) ; MEDIUM relatif (courante − 9, support garanti de 3 ans sourcé).
4. Raj : liste inchangée, mention de version retirée, justification remplacée par les seules dépendances sourcées.
5. Jordan (`deploy`) : la version est désormais demandée explicitement pour package.xml.
6. Sonde OAuth : version la plus récente servie par l'org plutôt que celle du coffre (une org en retard de release
   aurait échoué en 68.0).
7. Garde-fou étendu à `backend/prompts`, `backend/config`, `backend/data` en plus des dossiers de la fiche.
8. Mémoire par exécution (colonne) non faite : migration et décision de fond (Ouvert 1).
