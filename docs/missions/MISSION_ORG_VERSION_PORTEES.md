# Mission — Version d'une org connectée par OAuth ou jeton, et consignes de plateforme pour Sophie, Olivia et Marcus (18/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-org-version`, branche `correctifs/org-version-portees-20261218`, partie du studio `ui/interface-adaptative` à `fb5a9f3` (missions plateforme Fontanel et versions d'API fusionnées ; migration 037). Skill **dh-discipline-de-preuve** obligatoire. Lis d'abord `docs/missions/RAPPORT_VERSIONS_API.md` (§ « Ouvert » 2 et 3) et `RAPPORT_PLATEFORME_FONTANEL.md` §5.

## 0. Décisions de Sam
- 16/12 : version de travail = celle de l'org connectée du client ; sinon la dernière d'après le coffre. Pas d'alerte.
- 18/12, 10 h 05 : la lecture de la version d'une org (jusqu'à 30 s) à l'état des lieux est acceptable.
- 18/12, 18 h 21 : corriger les deux points ci-dessous.

## 1. Org connectée par OAuth ou par jeton
Constat (lu par Claude, non exécuté) : `version_salesforce.lire_version_org` lit la version par `sf org display` sur l'utilisateur du projet. Or `sf_connected = True` est posé aussi par des chemins **sans** authentification `sf` sur le serveur :
- `api/routes/projects.py` (~l. 465-476) : OAuth, jeton testé sur `/services/data/...` ;
- `api/routes/wizard.py` (~l. 225-232 et ~343-350) : jeton d'accès stocké (`CredentialType.SALESFORCE_TOKEN`) ;
- `environment_service.py` sait faire `sf org login access-token` (~l. 573).
Un tel projet ferait échouer `lire_version_org` → `VersionDeReferenceIntrouvable` sur **tout appel d'expert** (et sur l'état des lieux).
- Établis d'abord la carte réelle : pour chaque chemin de connexion, ce qui est stocké (jeton chiffré, instance, utilisateur, alias `sf`) et ce qui permet ensuite de parler à l'org. Dis lequel est le parcours du client dans le studio aujourd'hui.
- La version de l'org est lue **par le même chemin que celui qui a connecté l'org** : CLI `sf` si l'org est authentifiée dans `sf` ; sinon REST avec le jeton stocké (`GET {instance}/services/data/` → version la plus récente servie). Pas de repli silencieux sur le coffre : une org connectée dont la version ne peut pas être lue par aucun de ses chemins → erreur nommée, comme aujourd'hui, avec le motif.
- Vérifie aussi l'état des lieux (`_get_salesforce_metadata`) pour une org connectée par jeton : s'il ne peut pas fonctionner sans `sf`, dis-le et propose (sans le faire si c'est gros) : `sf org login access-token` au moment de la connexion, ou autre.
- Tests rouges puis verts avec faux sous-processus et faux client HTTP (aucun appel Salesforce) : CLI ok → CLI ; CLI absent, jeton ok → REST ; ni l'un ni l'autre → erreur nommée ; contrôle négatif : projet non connecté → coffre, sans aucune lecture.

## 2. Consignes PLATFORM STATE : Sophie, Olivia, Marcus
Constat (exécuté par la mission versions d'API) : `config/platform_state.yaml` attend les portées `pm_orchestrator`, `business_analyst`, `solution_architect`, mais les `agent_type` passés à `generate_llm_response` sont `pm`, `ba`, `architect` (et `research_analyst` pour Emma). Sophie, Olivia et Marcus ne reçoivent **aucun** bloc PLATFORM STATE : les directives de conception (user mode, with sharing, intégrations OAuth/JWT, State Managers) n'ont jamais atteint Marcus.
- Fais correspondre les portées aux `agent_type` réellement utilisés (relève-les dans le code et dans `llm_interactions` / `credit_transactions` de `dh_ui_db`, lecture seule). Une seule table de correspondance ; un `agent_type` inconnu du YAML doit être visible (test qui énumère les `agent_type` du pipeline et vérifie qu'aucun n'est oublié), pas ignoré en silence.
- Garde la logique de portée existante (`full`, `review`, `design`, `short`) ; dis quelle portée reçoit chacun et pourquoi (Emma : rédige le SDS et l'analyse de couverture).
- Mesure l'effet sur la taille des prompts du SDS (caractères ajoutés par appel, × nombre d'appels sur la 200) et dis-le en crédits estimés.
- Tests rouges puis verts : chaque agent du SDS reçoit le bloc attendu avec la version de l'exécution ; contrôle négatif : le chat ne le reçoit pas s'il ne le recevait pas avant (ou dis ce qui est voulu).

## 3. Preuves et rapport
- Suite complète avant (référence attendue : 2 échecs connus `test_vauclerc_b_extraits_experts` ×2 — à remesurer) et après. `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`, venv `/root/workspace/digital-humans-production/backend/venv/bin/python3`. Jamais deux suites en même temps. `npm ci --ignore-scripts` dans le `frontend/` de ce worktree si un test node est nécessaire.
- Migration seulement si nécessaire, sur `dh_ui_correctifs` seulement (actuellement en 037), après sauvegarde.
- Rapport `docs/missions/RAPPORT_ORG_VERSION_PORTEES.md` : fait (avec preuve), constats infirmés, ouvert, non fait et pourquoi, ce qu'il faudra regarder au prochain test avec une org connectée.
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG.

## 4. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative` (le studio), ni aux autres worktrees, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/`, ni au coffre (lecture seule), ni au site public.
- Bases : seule `dh_ui_correctifs` est écrite ; `dh_ui_db` en lecture seule ; les autres bases sont interdites. Ne déchiffre aucun identifiant réel.
- **Aucun appel Anthropic, Stripe ni Salesforce** (faux sous-processus et faux client HTTP), aucune exécution SDS ou BUILD, aucune unité redémarrée, aucun appel au Spark.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
