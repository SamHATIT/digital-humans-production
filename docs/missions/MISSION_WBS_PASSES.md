# Mission WBS — passes par destinataire dans le WBS par lots

Rédigée le 07/12/2026 à 10 h 30 (heure de Paris), sur décision de Sam : « ça il faudrait faire la correction car
c'est important, on risque d'avoir des WBS tronqués ». Skill obligatoire : `dh-discipline-de-preuve`.
Rapport final : `docs/missions/RAPPORT_WBS_PASSES.md`. Budget Anthropic : **0 $** (tout sur Bolt).
Sam attend ce correctif pour lancer le test final Vauclerc sur Anthropic dans le studio : aller droit au but.

## 0. Constat (mesuré par Claude le 07/12, à remesurer — règle 4)

Branche de départ : `ui/interface-adaptative` à `d24b76f` (studio fusionné avec l'atelier, voir
`docs/missions/RAPPORT_FUSION_ATELIER.md` § 3 et § 9.2). Le WBS est produit par Marcus en mode `wbs`, par lots de
sections (`app/services/wbs_decoupe.py`), routé sur Bolt (`routage_par_tache` marcus/wbs dans `llm_routing.yaml`),
avec contrôle de complétude limité à 5 catégories (flow, Apex, prompt template, LWC, Agentforce).

Rejeu G2 de l'exécution 196 (`docs/missions/preuves-g/g2_rejeu_wbs/wbs_resultat.json`, 195 tâches, contrôle COMPLET) :
- Raj 143, Diego 20, **Elena 17** (dont **5 `test_unit` pour 15 classes/triggers Apex**), **Jordan 5** (1 seul
  `setup_environment`, 2 `deploy_prepare`, 2 `deploy_execute`, 1 `deploy_validate`), **Lucas 4**, Zara 3, **Aisha 2**,
  Marcus 1.
- Tout le travail transverse (tests, déploiement, reprise de données, documentation, formation) tient dans **un seul
  lot** (`transverse`) : il sort maigre, et rien ne le contrôle.

L'atelier avait répondu à ce problème par `app/services/wbs_par_destinataire.py` (décision de Sam du 28/11 : « le WBS
est la liste de tâches de l'équipe dans la version Team : il doit rester exhaustif ») : squelette, puis une passe par
destinataire dans l'ordre du BUILD, chaque passe recevant le squelette et le résumé des tâches déjà produites, puis une
fusion. Ce module est présent mais **n'est plus branché** depuis la fusion ; les modes `wbs_squelette` / `wbs_lot` de
Marcus sont inertes.

## 1. Objectif

Un WBS exhaustif pour **chaque destinataire**, sans perdre ce que le WBS par lots du studio apporte. Cible :
1. **Garder** les lots de sections du studio pour les éléments de conception (modèle de données, sécurité,
   automatisation, Apex, Agentforce, interface) avec leur contrôle de complétude et le routage sur Bolt (décision du
   05/12 : « je préfère lent et bien », WBS en local, modèle changeable par la config sans toucher au code).
2. **Remplacer le lot `transverse` unique** par des **passes par destinataire**, dans l'ordre du BUILD, reprises de
   `wbs_par_destinataire.PASSES` : Jordan (environnements, dépôt, CI/CD, chaque déploiement et sa validation), Aisha
   (reprise de données), Elena (tests), Lucas (documentation, formation), Marcus (revues). Chaque passe reçoit les
   phases et le **résumé des tâches déjà produites** par les lots (pour déclarer ses dépendances sans dupliquer).
   Une passe dont la matière est grande (typiquement Elena : un test par classe/trigger Apex, par flow, par LWC…) est
   **elle-même découpée** en sous-lots, pour qu'aucun appel ne risque la troncature.
3. **Contrôle de complétude du transverse, par script** (comme `elements_manquants`), au minimum :
   - chaque classe et chaque trigger Apex inventoriés ont au moins une tâche `test_unit` qui les nomme ;
   - chaque phase du BUILD qui contient du développement a son déploiement (`deploy_prepare` / `deploy_execute` /
     `deploy_validate`) — ou une règle équivalente motivée ;
   - au moins un `setup_environment` et un `setup_repository` ;
   - si la conception décrit une reprise de données, des tâches Aisha qui la couvrent ;
   - documentation technique, guide utilisateur et formation présents.
   Manque → **un** appel de complément ciblé, puis, s'il manque encore, `WbsIncompletError` qui nomme ce qui manque.
   Jamais de repli silencieux.
4. **Cache** : la partie commune des prompts (conception, phases) porte `MARQUEUR_CACHE` comme dans l'atelier, pour
   que le cache 1 h s'applique si le WBS est un jour routé vers Anthropic ; sans effet sur Bolt.
5. **Troncature** : chaque appel garde la détection de troncature du studio (sortie coupée = erreur, pas acceptée).
6. Fusion finale : numérotation globale, dépendances renumérotées et vérifiées, format de sortie inchangé (lu par le
   BUILD et `TASK_TYPE_TO_PHASE`), `metadata` qui dit combien d'appels, de passes, de compléments.

Réutiliser au maximum le code existant (`wbs_decoupe`, `wbs_par_destinataire`, modes de Marcus) ; supprimer ou
documenter ce qui devient mort ; ne pas réécrire ce qui marche.

## 2. Preuves exigées

Outils : depuis `backend/`, `/root/workspace/digital-humans-production/backend/venv/bin/python3`, `env -u GITHUB_TOKEN`,
`TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url)`, `DH_ENV_FILE=.env.test`. Suites longues en
arrière-plan (`setsid nohup … < /dev/null &`).
1. Tests unitaires rouges d'abord pour chaque règle de contrôle du §1.3 (avec contrôle négatif), et pour la fusion des
   passes (dépendances, numérotation, pas de doublon).
2. Suite pytest complète : référence sur `d24b76f` (la fusion donnait 1 924 passés / 0 échec sur `6e280ee`, +3 tests
   au commit `d24b76f` : remesurer), puis sur le code final : **0 échec**.
3. **Rejeu réel de l'exécution 196 sur Bolt**, par le même chemin que le rejeu G2 (`git show 5ba64ef` : script et
   méthode ; base jetable, profil cloud **sans clé Anthropic** — garde-fou « anthropic non enregistré »). Comparer au
   rejeu G2 : nombre de tâches par destinataire et par type, nombre d'appels, troncatures, reprises, durée, contrôle
   des 5 catégories **et** contrôle transverse. Critère : contrôle complet sur les deux, aucune troncature, Elena avec
   un `test_unit` par classe/trigger Apex, Jordan avec environnement + dépôt + déploiements par phase.
   Durée G2 : 1 818 s ; signaler la nouvelle durée (Sam accepte « lent et bien », mais il faut la connaître : le job
   d'architecture a un délai de 7 200 s en cloud — vérifier que le total y tient, sinon le dire).
4. Bolt (`nemotron-bolt`, 127.0.0.1:18084) est partagé : ne pas lancer plus d'un rejeu à la fois.

## 3. Interdits

- Travailler uniquement sur la branche `wbs/passes-par-destinataire` (worktree `/root/workspace/wt-wbs-passes`).
  Aucun `git push`, aucune fusion vers une autre branche : Claude fera l'avance rapide du studio après lecture du
  rapport.
- Ne pas toucher à `/root/workspace/wt-ui-adaptative` (le studio tourne dessus, Sam va y lancer Vauclerc), ni à
  `/root/workspace/dh-atelier`, ni à `/root/workspace/digital-humans-production`, ni aux bases `dh_ui_db`,
  `dh_atelier_db`, `digital_humans_db` (lecture seule de `dh_ui_db` tolérée pour copier ce que le rejeu G2 copiait),
  ni aux unités `dh-ui-*`, `dh-atelier-*`, `digital-humans-*`, `cockpit*`, `nginx`, `n8n`.
- Aucun appel Anthropic, aucune écriture Salesforce, aucun parcours ni SDS complet.
- Ne pas baisser un seuil, désactiver une validation ou un test.
- Ne jamais afficher de secret.
- Si une cause résiste à 3 tentatives : l'écrire dans le rapport et s'arrêter proprement.

## 4. Rapport (`docs/missions/RAPPORT_WBS_PASSES.md`)

En tête, **5 lignes pour Sam** : le WBS est-il prêt pour Vauclerc (oui/non), répartition par destinataire avant/après
sur 196, durée du WBS. Puis, selon la skill : fait (preuves), tests avant/après, rejeu (tableau comparatif), ce qui
ne s'est pas confirmé, ouvert, pas fait et pourquoi. Commiter rapport, preuves (`docs/missions/preuves-wbs/`) et une
entrée au `CHANGELOG.md`. Commits en français (défaut, cause, correctif, preuve), terminés par :
`Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`

## 5. Note pratique

Le worktree neuf n'a pas de `frontend/node_modules` ; le front n'est pas concerné par cette mission, ne pas l'installer.
