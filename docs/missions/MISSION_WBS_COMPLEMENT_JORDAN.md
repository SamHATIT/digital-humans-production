# Complément à la mission WBS — périmètre de Jordan (décision de Sam, 07/12/2026, 13 h 20)

Constat : à l'essai 3, la passe Jordan produit 35 tâches. Sam : « Pourquoi Jordan aurait 35 tâches ? Il confirme la
connexion de l'org et pousse les devs à la fin. » Puis, sur la question des déploiements par phase : « Autant livrer
en phases car Diego a besoin des champs créés par Raj, etc. »

Réalité du code (vérifiée par Claude) : `phased_build_executor` enchaîne 6 phases (`data_model`, `business_logic`,
`ui_components`, `automation`, `security`, `data_migration`) et appelle `JordanDeployService` à la fin de chaque
phase (branche, commit, PR, `deploy_phase`), puis `generate_final_package_xml`. Les types `deploy_*` du WBS sont rangés
en phase 6 par `TASK_TYPE_TO_PHASE`.

## À faire

1. **Périmètre de la passe Jordan** (`wbs_par_destinataire.PASSES` ou équivalent dans le code de la mission) :
   - une tâche `setup_environment` : vérifier la connexion de l'org cible (et l'accès au dépôt si le BUILD l'exige) ;
   - **une tâche de déploiement par phase du BUILD qui contient du développement** (au plus 6), nommée d'après la
     phase et dépendante des tâches de développement de cette phase — plus de trio préparation / exécution /
     validation par phase, plus de CI/CD, packaging ou environnements multiples inventés.
   Cible : environ 7 tâches pour 196, pas 35.
2. **Contrôle transverse** : remplacer la règle « déploiement par phase = prepare + execute + validate » par :
   au moins une tâche de connexion de l'org ; une tâche de déploiement pour chaque phase du BUILD qui a du
   développement ; **refus** (complément puis `WbsIncompletError`, comme les autres règles) si Jordan dépasse un
   plafond raisonnable que tu fixes et motives (ex. 1 + nombre de phases + 1). Tests rouges d'abord, avec contrôle
   négatif.
3. **Vérification proportionnée (règle de Sam du 28/11)** : ne pas relancer le rejeu complet de 50 minutes. Rejouer
   **la seule passe Jordan** sur Bolt, avec le contexte réel de l'essai 3 (conception de 196 + résumé des tâches déjà
   produites), par le script de diagnostic existant (`preuves-wbs/diagnostic_passes/`), et appliquer le contrôle
   transverse au WBS de l'essai 3 dont la passe Jordan est remplacée par cette nouvelle sortie. Preuve : nombre et
   liste des tâches Jordan, contrôle complet.
4. Suites WBS et fusion ciblées vertes ; la suite complète seulement si tu touches à autre chose que le WBS.
5. Mettre à jour `RAPPORT_WBS_PASSES.md` (section dédiée « Complément Jordan », et les 5 lignes pour Sam), commiter.

Interdits et règles : ceux de `MISSION_WBS_PASSES.md` §3.
