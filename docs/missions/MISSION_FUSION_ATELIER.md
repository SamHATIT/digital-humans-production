# Mission FUSION — l'atelier de finition SDS dans la branche du studio

Rédigée le 06/12/2026 à 21 h (heure de Paris), sur décision de Sam (« vas-y, lance la fusion »).
Skill obligatoire : `dh-discipline-de-preuve`. Rapport final : `docs/missions/RAPPORT_FUSION_ATELIER.md`.
Budget Anthropic : **0 $**. Aucun appel à un modèle n'est nécessaire : tout se prouve par les tests hermétiques.

## 0. Pourquoi

Demain (07/12), Sam veut lancer le test final sur Anthropic avec le brief **Vauclerc** (`vauclerc_b2b`) **dans le
studio**. Mais le studio (`ui/interface-adaptative`) n'a aucune des 29 corrections de l'atelier
(`atelier/finition-sds`) : export PDF + Word éditable, couverture d'Emma, sorties de Marcus/Olivia non tronquées,
plafonds Sonnet 5.5, budget par exécution, porte de qualité par juge expert, coffre de fiches comme contexte, cache de
prompts, WBS… Lancé tel quel, le test ne mesurerait pas le SDS fini. Il faut donc une branche qui contienne les deux.

## 1. Cadre

- **Branche de travail** : `fusion/atelier-dans-ui`, worktree `/root/workspace/wt-fusion-atelier`, partie de `22f7510`
  (tête de `ui/interface-adaptative`, tag `avant-fusion-atelier-ui-20261206`).
- **À fusionner** : `atelier/finition-sds` (tag `avant-fusion-atelier-sds-20261206`, tête `52efefb`).
  Base commune : `ba84714` (15/11). Côté studio : 131 commits ; côté atelier : 29.
- **Méthode** : un `git merge --no-ff atelier/finition-sds` (pas de rebase, pas de cherry-pick : l'historique des deux
  branches doit rester lisible). Résolution des conflits dans le commit de fusion ; adaptations ultérieures en commits
  séparés, un sujet par commit, message en français (défaut, cause, correctif, preuve exécutée) terminé par :
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  ```
- **Simulation déjà faite** (`git merge-tree`) : 20 fichiers en conflit — `CHANGELOG.md`, les 11 rôles
  `backend/agents/roles/salesforce_*.py`, `coffre_service.py`, `llm_router_service.py`, `llm_service.py`,
  `pm_orchestrator_service_v2.py`, `sds_section_writer.py`, `sophie_concierge_service.py`, `app/workers/worker.py`,
  `backend/config/llm_routing.yaml`. Le front de l'atelier ne touche que 2 fichiers.

## 2. Règle d'arbitrage des conflits (Sam)

1. **Par défaut, garder les deux intentions.** Un conflit n'est presque jamais « l'un ou l'autre » : chaque côté
   corrige quelque chose. Lire les deux commits concernés (`git log -p` des deux côtés sur le fichier) avant de résoudre.
2. **Quand les deux côtés répondent différemment au même problème, la décision de Sam la plus récente l'emporte.**
   Le studio porte les décisions du 05-06/12 (`docs/missions/MISSION_G_INTEGRATION.md` §1 et
   `RAPPORT_MISSION_G.md`), l'atelier celles du 27-29/11 (`backend/scripts/atelier/RAPPORT_BOUCLE.md` côté atelier).
   Cas déjà connus :
   - **WBS** : studio = WBS en local sur Bolt, découpé par lots (« je préfère lent et bien », 05/12) ; atelier = WBS
     exhaustif en passes par destinataire sur le modèle worker. → La règle du studio (modèle) s'applique ; garder de
     l'atelier ce qui ne la contredit pas (passes par destinataire, ordre du BUILD, cache) si c'est compatible, sinon
     le consigner.
   - **Jordan / Lucas** : studio = limite de sortie 32 000 (décision du 05/12) — ne pas redescendre.
   - **Elena** : studio = découpée (socle + lots de 10 UC) — garder.
   - **Routage** : « le routage est de la config, pas du code » ; profils `llm_routing.yaml` des deux côtés conservés
     (dont `atelier_inkling` et les plafonds Sonnet 5.5 de l'atelier, et les profils/rôles de la famille G6 du studio).
   - **Coffre** : le studio a lui aussi un `coffre_service.py`. Comprendre les deux avant de fusionner ; le résultat
     doit permettre `DH_CONNAISSANCE=coffre+rag` comme dans l'atelier.
3. **Chaque arbitrage non trivial** (où une intention d'un côté est abandonnée ou modifiée) est listé dans le rapport :
   fichier, ce que disait chaque côté, ce qui a été retenu, pourquoi.
4. **Jamais de repli silencieux** introduit par la fusion (règle 6 de la skill).

## 3. Points particuliers

- **Migrations Alembic.** Les deux côtés ont 027 et 028 (probablement identiques : comparer). Le studio a
  `029_statuts_portes_validation` et `030s_studio_complement_opus` ; l'atelier a `030_executionstatus_portes`, qui
  touche vraisemblablement le même enum que 029. Obtenir **une seule tête** Alembic, sans doublon de valeur d'enum
  (migration idempotente ou fusion de révisions, au choix motivé). **Preuve exigée** : `alembic upgrade head` complet
  sur une base jetable vide, puis sur une base jetable déjà migrée à la tête actuelle du studio (c'est l'état réel de
  `dh_ui_db`), puis `alembic heads` = 1. Ne **pas** migrer `dh_ui_db` : lister dans le rapport ce que Sam devra appliquer.
- **Script de parcours** (`backend/scripts/atelier/parcours_sds.py`) : il vise l'atelier (8012). Le rendre
  configurable (variable d'environnement ou argument `--base-url`, défaut inchangé) pour qu'il puisse viser le studio
  (`http://127.0.0.1:8022`, ou ce que le studio expose réellement — vérifier), sans rien changer d'autre à sa logique
  ni aux briefs (`briefs.json` : interdit de le modifier, il contient `vauclerc_b2b`). **Ne pas le lancer.**
- **Configuration** : comparer les **noms** de variables de `/root/workspace/dh-atelier/backend/.env` et
  `/root/workspace/wt-ui-adaptative/backend/.env` (jamais les valeurs) et lister dans le rapport celles que le studio
  devra recevoir pour que le code fusionné se comporte comme l'atelier (ex. `DH_CONNAISSANCE`,
  `DH_BUDGET_EXECUTION_USD`) et pour que le parcours Vauclerc tourne contre le studio (Stripe test, etc.). Ne modifier
  aucun des deux `.env`.
- **Front** : vérifier les 2 fichiers de l'atelier contre l'interface du studio (le studio a été profondément refait).

## 4. Preuves exigées (règle 4 : mesurer la référence d'abord)

Outils (comme la mission G) : depuis `backend/`, interpréteur
`/root/workspace/digital-humans-production/backend/venv/bin/python3`, `env -u GITHUB_TOKEN`,
`TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url)` (base jetable par exécution, détruite après),
`DH_ENV_FILE=backend/.env.test` si nécessaire. Front : depuis `frontend/` uniquement (pas depuis la racine) —
`node --test --experimental-strip-types tests/*.test.ts`, `npx tsc -b`, `npx eslint .`.
Les suites longues se lancent en arrière-plan (`setsid nohup … < /dev/null &`) avec un fichier de sortie.

1. **Référence avant fusion**, consignée avec les sorties brutes dans `docs/missions/preuves-fusion/` :
   - suite pytest complète sur `22f7510` (studio) — le rapport de G donne 0 échec / 1 865 passés : le **remesurer** ;
   - suite pytest complète sur `52efefb` (atelier), dans un worktree jetable (pas dans `/root/workspace/dh-atelier`,
     qui ne doit pas bouger) ;
   - front sur `22f7510` : node --test, tsc, eslint.
2. **Après fusion** : même suite complète, même front. Critère : **aucun test qui passait d'un côté ou de l'autre
   ne doit échouer après fusion**, sauf contradiction assumée par la règle 2 — dans ce cas le test est adapté dans un
   commit séparé qui le dit, et c'est listé. Les tests propres à l'atelier (porte de qualité, export éditable, budget,
   couverture d'Emma, WBS…) doivent être présents et verts.
3. **Démarrage** : l'application fusionnée s'importe (`python -c "import app.main"` avec l'environnement de test) et le
   worker ARQ s'importe. Si un démarrage réel est utile, le faire sur un port libre (ex. 8032) contre une base jetable,
   puis l'arrêter ; jamais contre `dh_ui_db`, `dh_atelier_db` ou `digital_humans_db`.

## 5. Interdits

- Aucune modification de `ui/interface-adaptative`, de `atelier/finition-sds` ni de la branche de production ; aucun
  `git push`, aucune fusion vers une autre branche que `fusion/atelier-dans-ui`.
- Ne pas toucher aux worktrees `/root/workspace/wt-ui-adaptative` (le studio tourne dessus, Sam le teste demain),
  `/root/workspace/dh-atelier`, `/root/workspace/digital-humans-production`.
- Ne pas toucher aux bases `dh_ui_db`, `dh_atelier_db`, `digital_humans_db`, ni aux unités `dh-ui-*`, `dh-atelier-*`,
  `digital-humans-*`, `cockpit*`, `nginx`. Aucune écriture Salesforce, aucun Stripe réel.
- Aucun appel à Anthropic ni aucun parcours / SDS / BUILD : Sam lance le test Vauclerc lui-même.
- Ne jamais afficher de secret dans le rapport ou les preuves.
- Ne pas baisser un seuil, désactiver une validation ou un test pour faire passer la fusion.
- Si un conflit résiste (même cause, 3 tentatives) ou si une contradiction demande un choix produit que la règle 2 ne
  tranche pas : le décrire dans le rapport et passer au reste ; s'arrêter proprement si la fusion ne peut aboutir.

## 6. Rapport final (`docs/missions/RAPPORT_FUSION_ATELIER.md`)

En tête, **5 lignes au plus pour Sam** : la fusion est-elle prête pour basculer le studio dessus, oui/non, et ce qu'il
faut faire avant de lancer Vauclerc. Puis, selon la skill : ce qui est fait (avec preuves), arbitrages de conflits
(tableau), tests avant/après (tableau), migrations à appliquer à `dh_ui_db`, variables `.env` à ajouter au studio,
commande exacte pour lancer le parcours Vauclerc contre le studio, ce qui ne s'est pas confirmé, ce qui reste ouvert,
ce qui n'a pas été fait et pourquoi. Commiter le rapport et les preuves sur `fusion/atelier-dans-ui`. Ajouter une
entrée au `CHANGELOG.md`.

## 7. Note pratique

Le worktree neuf n'a pas de `frontend/node_modules` : `npm ci` dans `frontend/` du worktree (jamais à la racine,
jamais en global). L'interpréteur Python indiqué est celui que l'atelier et la production utilisent déjà : les
dépendances de l'atelier y sont installées ; si un paquet manque, le dire au lieu de l'installer dans ce venv partagé.
