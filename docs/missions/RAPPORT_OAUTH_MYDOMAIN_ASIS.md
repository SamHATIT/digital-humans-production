# Rapport — connexion OAuth sur My Domain, et état des lieux d'une org connectée par OAuth (19/12/2026)

Branche `correctifs/oauth-mydomain-asis-20261219`, partie de `7f5e4ec` (fiche de mission ; studio à `8964229`).
**Rien n'est poussé ni fusionné.** Session autonome, sans humain pour répondre : les décisions prises seul sont
listées à la fin. **Aucun appel Anthropic, Stripe ou Salesforce** : faux client HTTP, faux sous-processus, résolution
DNS simulée ; le CLI `sf` du serveur n'a été lancé qu'avec `--help` et `--version`. Aucune exécution SDS ou BUILD,
aucune unité redémarrée, aucun appel au Spark. **Aucune migration** ; aucune base écrite.

Lectures locales à signaler : `ls ~/.sfdx` (noms de fichiers, nombre seulement : 4 utilisateurs authentifiés) et les
**clés** de `~/.sfdx/alias.json` (`digital-humans-dev`, `comite-ro`, `Production`, `sandbox-build`), pour mesurer le
risque d'écrasement décrit en décision 2. Aucun identifiant lu ni déchiffré.

## Commits

| Commit | Étape |
|---|---|
| `3fe25dd` | §1 — jeton `client_credentials` demandé au My Domain ; route OAuth bornée par `url_guard` ; messages de refus |
| `553ceab` | §2 — état des lieux d'une org OAuth : login par jeton, lectures sur l'alias, logout garanti |
| `5b332a1` | §1 — modale Paramètres : « URL My Domain de votre org (Setup → My Domain) », obligatoire en OAuth |
| (dernier) | Rapport et CHANGELOG |

## Suite complète

Environnement : `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`, venv
`/root/workspace/digital-humans-production/backend/venv/bin/python3`, `python -m pytest tests/ -q -p no:cacheprovider`
(sans `-x`). `npm ci --ignore-scripts` dans le `frontend/` des deux worktrees **avant** la référence. Une seule suite à
la fois (`cwd` des processus `pytest` vérifié avant chaque lancement ; aucune autre suite en cours).

- **Avant** — `7f5e4ec`, worktree détaché `/tmp/oauthmd-ref` : `2 failed, 2542 passed, 29 skipped, 7 xfailed in
  1521.80s (0:25:21)`. Échecs : `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57|95]`, les 2
  connus. Conforme à la fiche (remesuré).
- **Après** — `5b332a1`, ce worktree : `2 failed, 2575 passed, 29 skipped, 7 xfailed in 1559.97s (0:25:59)`. Échecs :
  les 2 mêmes, seuls. 2575 = 2542 + 33 nouveaux tests (24 + 9). Aucune régression.

## §1. Adresse d'authentification

### Fait (preuve exécutée)

- `version_salesforce.url_d_authentification(instance_url)` : une URL `*.my.salesforce.com` (production,
  `.develop.`, `.sandbox.`, `.scratch.`) **est** le serveur d'authentification — l'origine seule (un chemin copié
  depuis la barre d'adresse de Setup est retiré). `*.lightning.force.com` → `UrlMyDomainRequise`, qui nomme l'URL
  My Domain probable sans l'utiliser (voir « Ouvert » 1). `naXX` / `csXX` / `login` / `test.salesforce.com` →
  `UrlMyDomainRequise`. Une URL hors Salesforce est rendue telle quelle et **refusée par `url_guard`**.
- `url_guard.valider_url_salesforce` : `https`, port 443/8443, hôte `*.my.salesforce.com`, toutes les adresses
  résolues publiques. Appelée par la route OAuth (avant tout envoi : l'URL du jeton et l'URL d'instance sont la même
  origine, un contrôle couvre les deux — « Ouvert » 2 du 18/12 fermé), par la lecture de version REST et par l'état
  des lieux.
- `POST /projects/{id}/test-salesforce` (chemin B) : `POST <My Domain>/services/oauth2/token`, puis la sonde
  `/services/data/` sur la même origine ; `httpx.AsyncClient(follow_redirects=False)`. Refus du jeton :
  `message_refus_jeton` en français, sans secret (la clé et le secret sont masqués s'ils réapparaissaient) :

  | Réponse de Salesforce | Message affiché (extrait) |
  |---|---|
  | `invalid_grant` / `no client credentials user enabled` | « … dans l'External Client App (ou la Connected App), Policies → OAuth Policies : cochez « Enable Client Credentials Flow » et désignez un utilisateur « Run As ». » |
  | `… not supported on this domain` | « … l'URL de l'org doit être son URL My Domain (Setup → My Domain). » |
  | `invalid_client` / `invalid client credentials` | « … la clé client (Consumer Key) ou le secret client (Consumer Secret) est incorrect. » |
  | `invalid_client_id` / `client identifier invalid` | « … cette org ne connaît pas la clé client (Consumer Key) : vérifiez-la ; une application tout juste créée peut demander quelques minutes. » |

  Chaque message commence par « Salesforce a refusé le jeton OAuth (HTTP <statut>, <code> : <description>) — ».
  URL vide : « Indiquez l'URL My Domain de votre org (Setup → My Domain). »
- Modale (`ProjectSettingsModal.tsx`) — **constat** : en OAuth, l'URL était demandée (« Instance URL * ») mais
  l'astérisque n'était contrôlé nulle part ; la requête partait et le serveur répondait en anglais. **Désormais** :
  libellé « URL My Domain de votre org (Setup → My Domain) * », placeholder
  `https://votre-domaine.my.salesforce.com`, champ `required`, « Test Connection » refusé côté navigateur si l'URL
  est vide (aucune requête) ; pavé d'aide « Application OAuth requise » : External Client App (ou Connected App),
  « Enable Client Credentials Flow », utilisateur « Run As ». Le texte vit dans `src/lib/connexionSalesforce.ts`.
- Tests `backend/tests/test_oauth_mydomain.py` (24) : My Domain develop / sandbox / production / scratch → lui-même ;
  trois URL Lightning → erreur nommée avec la suggestion ; `naXX`, `csXX`, `login`, `test` → erreur nommée ; lecture
  de version d'une org B → `POST <My Domain>/services/oauth2/token` puis `GET <My Domain>/services/data/` ; route
  develop / sandbox / production → `POST <My Domain>/services/oauth2/token`, hôte contrôlé par `url_guard`, tous les
  appels sur l'origine ; **contrôles négatifs** : `https://collecte.example.com` et `http://acme.my.salesforce.com`
  refusés par `url_guard`, **aucun client HTTP créé** ; My Domain résolu en `10.0.0.7` refusé ; URL Lightning →
  message, aucun appel ; quatre refus du jeton → message clair, sans clé, secret ni jeton.
  **Rouge → vert** : sur `7f5e4ec` (fichier de test seul), **24 échecs sur 24** (`login.salesforce.com` au lieu du
  My Domain ; destinations hors Salesforce acceptées ; message brut `OAuth failed: …`). Après : 24/24.
  `test_org_version_connectee.py` : deux assertions fixaient l'ancienne règle (`test.salesforce.com`,
  `login.salesforce.com`) ; remplacées par le My Domain ; 14/14.
- Front : `node --experimental-strip-types --test frontend/tests/connexionSalesforce.test.ts` — rouge : module absent
  (`ERR_MODULE_NOT_FOUND`) ; vert 5/5 (contrôle négatif : URL saisie, ou méthode SFDX → rien ne bloque). Tous les
  fichiers de test node du front : 0 échec. `tsc -b` : sortie 0. `vite build` : construit.

## §2. État des lieux d'une org connectée par OAuth

### Syntaxe du CLI installé (exécuté : `--help` et `--version` seulement)

```
$ sf --version
@salesforce/cli/2.113.6 linux-x64 node-v22.23.5
$ sf org login access-token --help
  $ sf org login access-token -r <value> [--json] [--flags-dir <value>] [-d] [-s] [-a <value>] [-p]
  -a, --alias  -p, --no-prompt  -r, --instance-url (required)
  To use the command in a CI/CD script, set the SF_ACCESS_TOKEN environment variable to the access token.
  Then run the command with the --no-prompt parameter.
$ sf org logout --help
  $ sf org logout [--json] [--flags-dir <value>] [-c <value> -o <value>] [-a | ] [-p]
  -o, --target-org  -p, --no-prompt
```

Avec un `HOME` vide (`mktemp -d`) et `SF_DISABLE_AUTOUPDATE=true SF_SKIP_NEW_VERSION_CHECK=true
SF_DISABLE_TELEMETRY=true`, les huit commandes utilisées (`org login access-token`, `org logout`, `org display`,
`org list metadata-types`, `sobject list`, `sobject describe`, `package installed list`, `limits api display`)
répondent à `--help` (sortie 0) ; le CLI écrit alors dans `$HOME/.sfdx` et `$HOME/.sf` du répertoire temporaire.
Tous les plugins concernés sont « core » (`sf plugins --core`).

### Fait (preuve exécutée)

`_get_salesforce_metadata` (`pm_orchestrator_service_v2.py`) et `app/services/etat_des_lieux_oauth.py` :

1. **Org A** — l'utilisateur du projet répond à `sf org display` : **inchangée** (mêmes six lectures sur
   l'utilisateur, aucun login, aucun logout, aucun jeton demandé).
2. Sinon, l'identifiant stocké décide (`version_salesforce.nature_de_l_identifiant`, libellé = seul discriminant) :
   - **Org B** (Connected App / External Client App) : jeton frais (`client_credentials` au My Domain, `url_guard`) ;
     `HOME` temporaire (`/tmp/dh-asis-*`) ;
     `sf org login access-token --instance-url <My Domain> --alias dh-asis-<projet>-<exécution> --no-prompt --json`
     avec `SF_ACCESS_TOKEN` dans l'environnement de **cette seule commande** ; `sf org display` puis les six
     lectures sur l'alias ; dans un `finally`, `sf org logout --target-org <alias> --no-prompt --json` (protégé par
     `asyncio.shield` contre une seconde annulation), puis suppression du `HOME` temporaire (avec le fichier
     d'authentification qu'il contient), même si le logout échoue.
   - **Org C** (jeton d'accès du wizard) : `org_connectee_par_jeton: l'org a ete connectee par un jeton d'acces, qui
     expire sans pouvoir etre renouvele — reconnectez votre org par OAuth (Parametres du projet → Salesforce →
     OAuth)`. Aucun essai, aucun appel.
   - **Aucun identifiant** : `org_non_authentifiee_dans_sf: …` comme le 18/12.
3. Échecs nommés de l'org B : `org_oauth_jeton_refuse` (message du §1), `org_oauth_url_my_domain_requise`,
   `org_oauth_destination_refusee`, `org_oauth_login_sf_refuse`, `org_oauth_org_display_refuse`. Rien n'est
   enregistré comme livrable en cas d'échec ; la phase 3.0 continue avec sa note existante (« Metadata retrieval
   failed - proceeding with empty state »).
4. `_run_sfdx_async` accepte `env` (défaut `None` = environnement du processus : appel inchangé pour l'org A).

Tests `backend/tests/test_etat_des_lieux_oauth.py` (9) : org B → `sf org display` (utilisateur absent de `sf`),
login (arguments exacts, `SF_ACCESS_TOKEN` dans l'environnement du seul login), ≥ 6 lectures toutes sur
`dh-asis-140-201`, logout en dernier ; `HOME` temporaire unique, différent de celui du processus, **supprimé** ; le
jeton (et le secret) n'apparaissent **ni dans les arguments** d'aucun sous-processus, **ni dans les journaux capturés**
(`caplog`, niveau DEBUG), ni dans le résultat ; panne au milieu (`sobject list`) → logout quand même, rien
d'enregistré ; **annulation** (`CancelledError` pendant `package installed list`) → logout quand même, l'annulation
remonte ; login refusé → `org_oauth_login_sf_refuse`, logout quand même ; jeton refusé → `org_oauth_jeton_refuse`
(texte « Run As »), ni login ni logout ; org B sans utilisateur saisi → login direct ; **org A** → aucun login ni
logout, aucun jeton ; **org C** → erreur nommée, ni `sf` au-delà du `display`, ni HTTP ; sans identifiant → erreur du
18/12. **Rouge → vert** : sur `7f5e4ec`, **7 échecs sur 9** (org B → `org_non_authentifiee_dans_sf`, aucun login ;
org C → même erreur sans consigne) ; les 2 verts sont les contrôles (org A ; sans identifiant). Après : 9/9.
Tests voisins (versions d'API, SEC-15 `org_info`, LOT-C sans shell, SEC-09) : 138 passés, 27 ignorés (routeur
`agent-tester` démonté, préexistant).

### BUILD et déploiement — analyse (lu, non exécuté ; rien codé)

Oui, **tout passe par `sf`**, sur l'utilisateur du projet (`projects.sf_username`), dans le trousseau global du
serveur :

| Où | Commande |
|---|---|
| `jordan_deploy_service.py:178` | `SFDXService(target_org=sf_username)` → `sfdx_service.py:129, 820, 891, 938` (`--target-org`) |
| `sf_admin_service.create_sf_admin_service` (`:1085`) | `SFAdminService(target_org=sf_username)` ; `sf org display` (`:608`), `sf project deploy start` (`:671`, `:706`) ; **`None` si `sf_username` est vide** (« No Salesforce config ») |
| `utils/build_guard.obtenir_preuve_org` (`:203`) | `sf data query --target-org <cible>` (preuve d'org non productive, SEC-08) |
| `agent_executor.py:368, 860` | config globale `salesforce_config.org_alias` (`sf org display`, `sf project deploy start`) |

Conséquence pour une org B : sans `sf_username`, Jordan n'a pas de service d'administration ; avec le nom de
l'utilisateur Run As, chaque commande échoue (« No authorization information found ») et `build_guard` refuse
l'écriture faute de preuve — un refus, pas un repli. Deux verrous de plus, indépendants d'OAuth : les écritures sont
fermées tant que `DH_SALESFORCE_WRITES_ENABLED` (`build_guard.py:57`) n'est pas vraie ; et une **Developer Edition** (comme
l'org de démonstration de Sam) n'est pas une sandbox (`IsSandbox = false`) : elle n'est acceptée que si son
identifiant figure dans `DH_SALESFORCE_TEST_ORG_IDS`.

**Proposition, non faite** : le même mécanisme autour de la phase de déploiement — `session_sf_oauth` ouvre l'alias
une fois par exécution BUILD (ou par lot), et `SFDXService`, `SFAdminService` et `obtenir_preuve_org` reçoivent
`target_org=<alias>` et l'`env` (ils lancent aujourd'hui `subprocess.run` sans `env` : il faut le faire suivre,
≈ 6 points d'appel). Le jeton `client_credentials` dure le temps d'une session Salesforce : pour un BUILD long, rouvrir
l'alias par lot plutôt qu'une fois.

## Constats infirmés

- Aucun constat de la fiche ne s'est révélé faux. Confirmés par exécution : la route et la lecture de version
  demandaient le jeton à `login.salesforce.com` (tests rouges du §1) ; l'état des lieux d'une org B échouait en
  `org_non_authentifiee_dans_sf` (tests rouges du §2).
- Le libellé « Instance URL * » laissait croire à un contrôle : il n'y en avait aucun (lu dans le code, confirmé par
  le test du front, rouge).

## Ouvert

1. **`lightning.force.com` → `my.salesforce.com`** : je pense la correspondance systématique (domaines améliorés :
   `X.lightning.force.com` ↔ `X.my.salesforce.com`, idem `.develop.`, `.sandbox.`, `.scratch.`), mais je ne l'ai pas
   relue dans la documentation Salesforce pendant cette session (pas de requête vers un domaine Salesforce). Donc
   pas de conversion : l'erreur nomme l'URL probable et l'utilisateur la vérifie dans Setup → My Domain. Si Sam
   confirme la règle, la conversion est une ligne dans `url_d_authentification`.
2. **Comportement réel de `sf org login access-token` avec un jeton `client_credentials`** : non exécuté. Le CLI
   valide le jeton auprès de l'org au login (je le suppose, non vérifié) ; le nom d'utilisateur enregistré sera celui
   du Run As. Le premier état des lieux réel le dira (journal, ci-dessous).
3. **`sf org logout` et la révocation** : je suppose (lu dans l'aide, non vérifié) que le logout supprime
   l'authentification locale sans révoquer le jeton chez Salesforce ; le jeton reste valable jusqu'à l'expiration de
   la session. Le `HOME` temporaire est supprimé dans tous les cas.
4. **Arrêt brutal du worker** (`kill -9`) pendant un état des lieux : le `finally` ne s'exécute pas ; un répertoire
   `/tmp/dh-asis-*` contenant le jeton resterait jusqu'au nettoyage de `/tmp` (jeton expirant avec la session). Un
   nettoyage au démarrage du worker (`/tmp/dh-asis-*` de plus d'une heure) serait simple ; non fait.
5. **Champ « Username * » en OAuth** : toujours affiché comme obligatoire, sans contrôle ; il n'est pas nécessaire au
   Client Credentials Flow. S'il contient le Run As, l'état des lieux tente d'abord `sf org display` sur cet
   utilisateur dans le trousseau du serveur (échec attendu, sans effet), puis passe à l'org B. Laissé tel quel.
6. « Ouvert » 3 et 4 du 18/12 (libellé partagé jeton/Connected App ; projet 106) : inchangés.

## Non fait, et pourquoi

- Conversion Lightning → My Domain : voir « Ouvert » 1.
- Accès `sf` des orgs B pour le BUILD et le déploiement : analyse et proposition seulement (la fiche demandait de ne
  coder que si trivial ; ce ne l'est pas : faire suivre `env` dans deux services et la garde).
- Retrait de `sf_connected = True` posé sans test à l'étape 4 du wizard (proposition 2 du 18/12) : hors fiche.
- Pas de migration, aucune base écrite.

## Ce que Sam doit faire dans l'interface, et ce qu'il doit voir

**Dans l'org Salesforce** (`https://orgfarm-9444748502-dev-ed.develop.my.salesforce.com`) :
1. Setup → External Client App Manager → New External Client App ; activer OAuth ; portée au minimum « Manage user
   data via APIs (api) » ; cocher « Enable Client Credentials Flow ».
2. Dans les Policies de l'application : « Enable Client Credentials Flow » et un utilisateur **Run As** (un
   administrateur de l'org : l'état des lieux lit types de métadonnées, paquets installés et limites).
3. Copier la Consumer Key et le Consumer Secret.

**Dans le studio** : projet LogiFleet → Paramètres → Salesforce → « OAuth App ».
- Le pavé jaune s'intitule « Application OAuth requise » et nomme « Enable Client Credentials Flow » et « Run As ».
- Champ « URL My Domain de votre org (Setup → My Domain) * » : `https://orgfarm-9444748502-dev-ed.develop.my.salesforce.com`.
- « Username » : laisser vide ou mettre l'utilisateur Run As (les deux fonctionnent).
- Consumer Key, Consumer Secret, puis « Test Connection ».
- **Attendu** : bandeau vert « Connected via OAuth! ». Sinon, un bandeau rouge commençant par « Salesforce a refusé
  le jeton OAuth (HTTP 400, … ) — » suivi de la consigne (tableau du §1) ; URL vide : « Indiquez l'URL My Domain de
  votre org (Setup → My Domain), de la forme https://votre-domaine.my.salesforce.com. » ; URL Lightning : « URL My
  Domain requise : … elle est probablement https://….my.salesforce.com ».
- Puis lancer le SDS.

## Ce qu'il faudra regarder dans les journaux pendant le premier état des lieux réel

Worker (phase 3.0, Marcus as-is), dans cet ordre :
- `[Metadata] org OAuth du projet <id> : accès sf temporaire ouvert (alias dh-asis-<id>-<exécution>, https://orgfarm-9444748502-dev-ed.develop.my.salesforce.com)`
- `[Metadata] ✅ Org info retrieved: <édition> edition` (je m'attends à « Developer Edition », non vérifié), puis les lignes `metadata types`, `objects`,
  `installed packages`, `Org limits`, et les cinq `describe` (`Case`, `Contact`, `Account`, `Lead`, `Opportunity`) ;
- `[Metadata] ✅ Full metadata stored in DB` ;
- `[Metadata] accès sf temporaire fermé (alias dh-asis-…)` — **toujours**, même en cas d'erreur.

À ne **pas** voir : `org_non_authentifiee_dans_sf`, `Metadata retrieval failed`, un jeton (`00D…!`) dans une ligne
quelconque. En cas d'échec, la ligne `[Metadata] ❌ org OAuth du projet <id> : <code>: …` nomme l'étape
(`org_oauth_jeton_refuse`, `org_oauth_login_sf_refuse`, …).

Après l'exécution, sur le serveur : `ls -d /tmp/dh-asis-* 2>/dev/null` ne rend rien ; `~/.sfdx/alias.json` ne contient
aucun alias `dh-asis-*` (le trousseau du serveur n'a pas été touché). Les experts (Marcus, Olivia…) doivent porter
`PLATFORM STATE (reference: Salesforce <release de l'org>, API <version>)` avec la version lue sur l'org.

## Décisions prises seul (session sans humain)

1. **Pas de conversion Lightning → My Domain** : erreur nommée avec l'URL probable (règle 6 ; documentation non
   relue pendant la session).
2. **`HOME` temporaire pour le CLI de l'état des lieux** (au-delà de la fiche, qui demandait l'alias sur le CLI du
   serveur) : le serveur a 4 utilisateurs authentifiés dans `sf`, dont un alias `Production`. `sf org login
   access-token` enregistre l'authentification sous le **nom d'utilisateur** du jeton : si le Run As était l'un
   d'eux, le login écraserait son authentification et le logout l'effacerait. Le `HOME` temporaire rend cela
   impossible et supprime le fichier d'authentification à la fin. Vérifié : les commandes utilisées se chargent avec
   un `HOME` vide (`--help`).
3. **Une URL hors Salesforce est refusée par `url_guard`** (liste de suffixes `*.my.salesforce.com`), pas par
   `url_d_authentification` : la frontière SEC-09 reste en un seul endroit.
4. **Origine seule** : un chemin collé après le My Domain est retiré (pas une devinette : l'hôte ne change pas).
5. Message d'erreur de la route : `Connection error: …` laissé tel quel pour les erreurs réseau (aucun secret n'y
   figure) ; seuls le refus du jeton et l'URL vide sont traduits.
6. Commits §1 : `jeton_frais_connected_app` et `nature_de_l_identifiant` sont entrés avec le §1 (code partagé) et ne
   sont appelés qu'à partir du §2.
