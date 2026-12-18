# Mission — Plus aucune version d'API Salesforce en dur (18/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-versions-api`, branche `correctifs/versions-api-20261218`, partie du studio `ui/interface-adaptative` à `ea353f3` (mission plateforme Fontanel fusionnée, migration 037). Skill **dh-discipline-de-preuve** obligatoire. Lis d'abord `docs/missions/RAPPORT_PLATEFORME_FONTANEL.md`, §5 en entier (`app/services/version_salesforce.py`).

## 0. Décisions de Sam
- 16/12, 15 h 08 : « la plateforme prend l'environnement du client s'il connecte une sandbox, sinon elle prend la dernière version ; c'est du SaaS, les clients ne peuvent pas rester sur une ancienne ». Pas d'alerte.
- 18/12, 10 h 05 : les versions d'API encore en dur (BUILD, déploiement, état des lieux) sont **à corriger**.
- 18/12, 10 h 05 : la lecture de la version d'une org connectée (`sf org display`, synchrone, jusqu'à 30 s) est **acceptable** : la première connexion se fait à l'état des lieux (as-is) de Marcus. Ne pas la rendre asynchrone ; vérifie seulement qu'elle a bien lieu une fois, au plus tôt (as-is), et que le résultat mémorisé sert ensuite au BUILD et au déploiement.

## 1. Inventaire
Relevé au 18/12 (grep, à refaire et compléter toi-même, y compris `tools/`, `frontend/`, templates et fichiers générés) :
- `app/config.py` : `SF_API_VERSION = "67.0"` ;
- `app/api/routes/deployment.py` : `api_version = "59.0"` ;
- `app/services/sfdx_service.py` : `sourceApiVersion` 59.0 (×3), `<apiVersion>59.0` (×2), `api_version = "59.0"`, note « API Version: 59.0 » ;
- `app/services/salesforce/metadata_fetcher.py` : 65.0 (×2) ; `metadata_preprocessor.py` : `CURRENT_API_VERSION = 65.0`, seuils 50.0 / 58.0 ;
- `app/services/sf_admin_service.py` l. ~820 : `<apiVersion>59.0` ;
- `app/services/agent_executor.py` : `<apiVersion>60.0` (×2) ;
- `app/services/jordan_deploy_service.py` : `<version>59.0` (package.xml) ;
- prompts et gabarits des agents : `agents/roles/salesforce_developer_apex.py`, `salesforce_developer_lwc.py` (`<apiVersion>59.0`), `salesforce_devops.py` (`<version>59.0` ×2), `salesforce_admin.py` (Raj : « metadata XML for API version 59.0 », « FORBIDDEN PROPERTIES (API 59.0) »).
Classe chaque occurrence : version de travail (doit venir de `version_salesforce` pour l'exécution / le projet), exemple dans un prompt (doit afficher la version de l'exécution), seuil relatif (dépréciation, avertissement : dis s'il doit suivre la version courante), ou constante légitime (ex. plage SOAP 31.0-64.0 : un fait historique, reste).

## 2. Correction
- Une seule source : `version_salesforce` (org connectée → sa version ; sinon dernière release du coffre). Toute version de travail ci-dessus en dérive, pour l'exécution ou le projet concerné. Plus de valeur par défaut en dur ; un appelant sans exécution ni projet utilise la dernière release du coffre, explicitement.
- `SF_API_VERSION` : supprime-le s'il n'a plus de lecteur légitime, sinon dis pourquoi il reste et ce qu'il signifie.
- État des lieux (as-is) : le fetch des métadonnées d'une org connectée utilise la version de cette org (c'est la première connexion, décision de Sam du 18/12) ; vérifie que la valeur mémorisée par `version_salesforce` sert ensuite au BUILD et au déploiement de la même exécution, sans second `sf org display`.
- Prompts de Raj : le bloc « FORBIDDEN PROPERTIES (API 59.0) » est-il propre à 59.0 ou toujours vrai ? Lis-le ; garde ce qui est vrai pour toute version récente, retire la mention de version si elle ne sert à rien, et n'invente aucune nouvelle interdiction. Si un point dépend réellement de la version et que tu ne peux pas le sourcer (coffre en lecture : `/root/workspace/coffre-sf/coffre`), dis-le dans le rapport.
- Seuils de `metadata_preprocessor` : décide (relatifs à la version courante ou fixes) et justifie.

## 3. Tests
- Tests rouges puis verts : pour chaque fichier généré (sfdx-project.json, package.xml, *-meta.xml des classes, triggers, LWC, objets) et chaque prompt corrigé, la version est celle de l'exécution ; avec une org connectée simulée en 66.0 (faux lecteur, aucun appel Salesforce) → 66.0 partout ; sans org → 68.0 (Winter '27 d'après le référentiel du coffre).
- Contrôle négatif : un garde-fou (test) qui échoue si un littéral de version d'API (`\b[4-6][0-9]\.0\b` dans un contexte `apiVersion`, `sourceApiVersion`, `<version>`, `api_version`) réapparaît dans `app/`, `agents/` ou `tools/` hors liste blanche justifiée.
- Un seul `sf org display` par projet et par heure (déjà en place) : test sur la chaîne as-is → BUILD.

## 4. Preuves et rapport
- Suite complète avant (référence : 2 échecs connus `test_vauclerc_b_extraits_experts` ×2, plus éventuellement le test de chronologie WBS sensible à la charge — remesure) et après. `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`, venv `/root/workspace/digital-humans-production/backend/venv/bin/python3`. Jamais deux suites en même temps.
- Migration seulement si nécessaire, sur `dh_ui_correctifs` seulement (actuellement en 037), après sauvegarde.
- Rapport `docs/missions/RAPPORT_VERSIONS_API.md` : inventaire classé, fait (avec preuve), constats infirmés, ouvert, non fait et pourquoi, ce qu'il faudra regarder au prochain BUILD réel.
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG.

## 5. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative` (le studio), ni aux autres worktrees, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/`, ni au coffre (lecture seule), ni au site public.
- Bases : seule `dh_ui_correctifs` est écrite ; `dh_ui_db` en lecture seule ; les autres bases sont interdites.
- **Aucun appel Anthropic, Stripe ni Salesforce** (pas de `sf` réel : faux lecteur en test), aucune exécution SDS ou BUILD, aucune unité redémarrée, aucun appel au Spark.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
