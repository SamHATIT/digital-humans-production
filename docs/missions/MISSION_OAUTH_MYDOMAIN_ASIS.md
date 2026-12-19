# Mission — Connexion OAuth sur My Domain, et état des lieux d'une org connectée par OAuth (19/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-oauth-mydomain`, branche `correctifs/oauth-mydomain-asis-20261219`, partie du studio `ui/interface-adaptative` à `8964229`. Skill **dh-discipline-de-preuve** obligatoire. Lis d'abord `docs/missions/RAPPORT_ORG_VERSION_PORTEES.md` en entier (carte des chemins de connexion A/B/C/D, « Proposition, non faite », « Ouvert » 1 et 2).

## 0. Contexte et décisions de Sam
- 19/12, 14 h 01 : Sam va tester **dans l'interface du studio** la connexion d'une org Developer Edition de démonstration neuve (My Domain `https://orgfarm-9444748502-dev-ed.develop.my.salesforce.com`) par le chemin B (Paramètres du projet → Salesforce → OAuth, External Client App avec Client Credentials Flow et un utilisateur « Run As »), puis lancer un SDS (LogiFleet) avec cette org connectée. Il a approuvé : corriger l'adresse d'authentification, et connecter temporairement l'org au CLI `sf` du serveur pendant l'état des lieux.
- Documentation Salesforce (lue par Claude le 19/12) : le jeton du Client Credentials Flow se demande en `POST https://<My Domain>/services/oauth2/token` ; `login.salesforce.com` ne convient pas à ce flux.

## 1. Adresse d'authentification
- Aujourd'hui `version_salesforce.url_d_authentification` rend `https://login.salesforce.com` (ou `test.salesforce.com` pour une sandbox), utilisée par `POST /projects/{id}/test-salesforce` (chemin B) et par la lecture de version en REST.
- Règle à coder : une URL d'instance My Domain (`*.my.salesforce.com`, y compris `*.develop.my.salesforce.com`, `*.sandbox.my.salesforce.com`, `*.scratch.my.salesforce.com`) → **c'est elle** le serveur d'authentification. Une ancienne URL d'instance (`naXX.salesforce.com`, `xxx.lightning.force.com`) : dis ce qui est juste (conversion `lightning.force.com` → `my.salesforce.com` si c'est sûr et documenté ; sinon erreur nommée demandant l'URL My Domain). Pas de devinette silencieuse.
- La route de test OAuth passe par `url_guard` (SEC-09, « Ouvert » 2) pour l'URL d'instance et l'URL de jeton.
- Vérifie le formulaire du studio (`frontend/src/components/ProjectSettingsModal.tsx`) : en OAuth, l'URL de l'org est-elle demandée et obligatoire ? Le libellé doit dire « URL My Domain de votre org (Setup → My Domain) ». Message d'erreur clair si le jeton est refusé (ex. Client Credentials Flow non activé dans les Policies, utilisateur Run As absent), sans aucun secret.
- Tests rouges puis verts (faux client HTTP) : My Domain develop/sandbox/production → POST sur `<My Domain>/services/oauth2/token` ; contrôle négatif : URL hors Salesforce refusée par `url_guard`, aucun appel.

## 2. État des lieux d'une org connectée par OAuth
- Aujourd'hui `_get_salesforce_metadata` ne fonctionne qu'avec le CLI `sf` ; pour une org B il échoue désormais en erreur nommée (`org_non_authentifiee_dans_sf`).
- À faire (proposition 1 du rapport, approuvée) : pour une org B, au moment de l'état des lieux, obtenir un jeton frais (client_credentials), puis `sf org login access-token --instance-url <My Domain> --alias dh-asis-<projet>-<exécution> --no-prompt` (jeton passé par la variable d'environnement `SF_ACCESS_TOKEN`, **jamais** dans les arguments ni dans les journaux), lancer les lectures de l'état des lieux sur cet alias, et **dans tous les cas** `sf org logout --target-org <alias> --no-prompt` à la fin (bloc `finally`), y compris en cas d'erreur ou d'annulation. Vérifie la syntaxe exacte de la version du CLI `sf` installée sur le serveur (`sf org login access-token --help`, `sf --version` : lecture d'aide seulement, aucune connexion réelle).
- Une org A (CLI déjà authentifiée) : inchangée. Une org C (jeton d'accès du wizard) : erreur nommée « reconnectez votre org par OAuth », pas d'essai.
- Analyse seulement (ne pas coder sauf si trivial et testé) : le BUILD et le déploiement (Jordan, `sf_admin_service`, `sfdx_service`) passent-ils aussi par `sf` ? Si oui, une org B ne pourra pas recevoir de déploiement : dis exactement où et propose le même mécanisme.
- Tests rouges puis verts (faux sous-processus, faux client HTTP) : org B → login, lectures sur l'alias, logout ; erreur au milieu → logout quand même ; le jeton n'apparaît ni dans les arguments du sous-processus ni dans les journaux capturés ; org A → aucun login ni logout ; org C → erreur nommée.

## 3. Preuves et rapport
- Suite complète avant (référence attendue : 2 échecs connus `test_vauclerc_b_extraits_experts` ×2 — à remesurer) et après. `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`, venv `/root/workspace/digital-humans-production/backend/venv/bin/python3`. `npm ci --ignore-scripts` dans le `frontend/` de ce worktree pour les tests node, `tsc`, `vite build`. Jamais deux suites en même temps.
- Pas de migration sauf nécessité absolue (sur `dh_ui_correctifs` seulement, après sauvegarde).
- Rapport `docs/missions/RAPPORT_OAUTH_MYDOMAIN_ASIS.md` : fait (avec preuve), constats infirmés, ouvert, non fait et pourquoi, **ce que Sam doit faire dans l'interface et ce qu'il doit voir** (textes FR), ce qu'il faudra regarder dans les journaux pendant le premier état des lieux réel.
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG.

## 4. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative` (le studio), ni aux autres worktrees, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/`, ni au coffre, ni au site public.
- Bases : seule `dh_ui_correctifs` est écrite ; `dh_ui_db` en lecture seule ; les autres bases sont interdites. Ne déchiffre aucun identifiant réel.
- **Aucun appel Anthropic, Stripe ni Salesforce** : aucune connexion `sf` réelle (`--help` et `--version` seulement), aucune requête HTTP vers Salesforce. Aucune exécution SDS ou BUILD, aucune unité redémarrée, aucun appel au Spark.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
