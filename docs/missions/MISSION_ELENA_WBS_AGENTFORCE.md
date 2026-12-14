# Mission — Elena teste la conception, et le WBS couvre Agentforce (14/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-suite-sds`, branche `correctifs/elena-wbs-agentforce-20261214`, partie du studio `ui/interface-adaptative` à `530009e` (les correctifs Arvelle y sont fusionnés). Skill **dh-discipline-de-preuve** obligatoire. Lis d'abord `docs/missions/RAPPORT_CORRECTIFS_SDS_ARVELLE.md` : §2 pour le diagnostic d'Elena, §6 pour le WBS.

Une autre mission travaille en parallèle sur la branche `credits/bareme-aligne-20261214` : barème, crédits, consentement Opus, juge. **Ne touche pas** à `credit_service`, `model_pricing`, au consentement Opus ni à `porte_qualite_sds.py`.

## 0. Décisions de Sam (14/12, 14 h 19)
- **Faire le correctif d'Elena.** Son effet sera vérifié au prochain test de bout en bout. Ici, la preuve porte sur ce qu'Elena reçoit et sur la consigne qu'on lui donne.
- **Corriger le WBS** : il ne lit ni les agents Agentforce ni les modèles de prompt. Sur la 199, aucune tâche Agentforce n'en est sortie.
- **0 appel Anthropic**, aucun appel au Spark.

## 1. Elena teste la conception, pas seulement les UC
Diagnostic du 14/12 : Elena reçoit les UC d'Olivia complets, mais seulement le `data_model` allégé de l'architecture et un index de noms. Elle teste donc des comportements que la conception n'a pas retenus : statut « Reportée », file de gestion de flotte, Origin « Agentforce », etc. Correctif proposé, à faire :
1. **Ajouter aux lots d'Elena les tables de renommage** (`remplace`) des décisions d'architecture AD-xx, en format compact (environ 11 000 caractères sur la 199).
2. **Ajouter le détail des flows cités par la traçabilité des UC du lot**, filtrés par lot. Les 43 flows complets de la 199 font environ 102 000 caractères, d'où le filtrage. Fais de même pour les classes Apex et les agents ou actions Agentforce cités, si la traçabilité les donne.
3. **Consigne** : tester ce que la conception a retenu. Lister à part, dans une rubrique dédiée, les comportements des UC absents de la conception, au lieu de les tester.
4. **Garde-fous** :
   - **Taille du prompt par lot** : les lots sont de 6 UC (`UCS_PAR_LOT`), avec une sortie limitée à 64 000 jetons. Mesure l'entrée avant et après sur la 199 et reste dans des tailles raisonnables, la troncature d'Elena ayant déjà fait échouer la 199 une fois.
   - **Partie commune** (tables de renommage) : place-la en tête avec `MARQUEUR_CACHE`, comme les lots du WBS, pour qu'elle soit mise en cache une fois.
   - **Ordre et concurrence des lots inchangés.**
5. **Preuves hors ligne sur la 199** : prompts des lots reconstruits avant et après, avec ce qu'ils contiennent maintenant (renommages, flows du lot) et leur taille. Test rouge puis vert sur la construction du prompt, et contrôle négatif : un flow non cité par les UC du lot n'y figure pas.

## 2. Le WBS couvre Agentforce et les modèles de prompt
1. `wbs_decoupe.SPECS_ELEMENTS` (et ce qui en dépend) doit lire :
   - `automation_design.agentforce_agents` (agents, sujets, actions) ;
   - `automation_design.prompt_templates`.

   Chaque élément devient une tâche dans un lot. Choisis le groupe (lot Agentforce dédié ou groupe existant) et justifie-le. Place-le dans l'ordre des dépendances : après l'Apex et les flows que les actions appellent, avant l'interface si elle les expose.
2. Le contrôle de complétude du WBS (tous les éléments de la conception ont une tâche) doit couvrir ces nouveaux types. Un élément Agentforce sans tâche est un manque déclaré, pas silencieux.
3. **Preuve hors ligne sur la 199** (conception 1262 de la base `dh_ui_correctifs`) : liste des lots avant et après, et éléments Agentforce et modèles de prompt affectés à un lot. Test rouge puis vert, contrôle négatif : une conception sans Agentforce produit les mêmes lots qu'avant.
4. **Références à l'octet** des requêtes du WBS (`wbs_lots_reference_prompts.json`, `parallele_sds_reference_requetes.json`) : ne les recapture que si le changement les touche par construction. Prouve que l'écart vient de ce changement seul, comme l'a fait la mission précédente au point 5.

## 3. Preuves et rapport
- Tests rouges puis verts, contrôles négatifs, et suite complète avant et après. Mesure d'abord la référence : la mission précédente avait 4 échecs connus et un test instable.
- Rapport `docs/missions/RAPPORT_ELENA_WBS_AGENTFORCE.md` : fait (avec preuve), constats infirmés, ouvert, non fait et pourquoi. Ajoute **ce qui change dans les requêtes envoyées aux modèles**, et une **liste de ce qu'il faudra regarder au prochain test de bout en bout**.
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG.

## 4. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative`, ni à `/root/workspace/wt-bareme`, ni à `/root/workspace/wt-correctifs-sds`, ni à `/root/workspace/dh-atelier`, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/`.
- Bases : **`dh_ui_correctifs` en lecture seule** (`PGOPTIONS='-c default_transaction_read_only=on'` : l'autre mission y écrit). Tests sur la base de test hermétique (`TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`), une session pytest à la fois. `dh_ui_db` en lecture seule ; les autres bases sont interdites.
- **Aucun appel Anthropic**, aucun appel au Spark, aucune écriture Salesforce, aucune exécution SDS ou BUILD, aucune unité redémarrée.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
