# Rapport — Mission WBS : passes par destinataire dans le WBS par lots

Session autonome du 07/12/2026, branche `wbs/passes-par-destinataire` (worktree `/root/workspace/wt-wbs-passes`),
départ `f160f72` (= `d24b76f` + la fiche de mission). Non poussée, rien fusionné. Coût Anthropic : **0 $**.

## Pour Sam (5 lignes)

1. **WBS prêt pour Vauclerc : oui, avec deux risques chiffrés** (§ 6) : 1 rejeu sur 3 a fini en arrêt propre sur une sortie emballée de Bolt, et le job de reprise d'architecture est serré à 7 200 s.
2. **Répartition sur 196, avant (G2) → après (rejeu n° 3)** : Raj 143 → 154 · Elena 17 → **91** (`test_unit` 5 → **31**, chaque classe/trigger Apex en a au moins un) · Jordan 5 → **43** (4 environnements, 1 dépôt, prepare/execute/validate pour chacune des 6 phases du BUILD) · Diego 20 → 23 · Lucas 4 → **15** · Aisha 2 → 10 · Marcus 1 → 5 · Zara 3 → 3. Total : 195 → **345 tâches**.
3. **Durée du WBS sur Bolt : 4 148 s (69 min)**, contre 1 818 s pour G2. Détail : 9 lots ≈ 2 730 s, dont ~9 min de deux reprises pour JSON illisible ; 7 passes ≈ 1 420 s. 19 appels, 0 troncature.
4. **Contrôles complets** : les 5 catégories (flow 21/21, Apex 15/15, prompt 3/3, LWC 3/3, Agentforce 13/13) et le nouveau contrôle transverse : `{}` dans les métadonnées et `{}` recalculé par script sur le livrable.
5. **À faire avant de lancer** : pour avoir de la marge, poser `DH_JOB_TIMEOUT_ARCHITECTURE_SECONDS=10800` dans `anthropic.env`. Je ne l'ai pas modifié. Ce réglage relève aussi l'enveloppe du WBS, qui suit désormais le délai du job.

---

## 1. Ce qui est fait (4 commits)

| Commit | Défaut → correctif |
|---|---|
| `500d569` | Le lot `transverse` unique est remplacé par les **passes par destinataire** (Jordan, Aisha, Elena, Lucas, Marcus), dans l'ordre de `wbs_par_destinataire.PASSES`. Ajout de **`controle_transverse`** : un complément ciblé, puis `WbsIncompletError`. Ajout de `assembler(globales_depuis=)` pour que les passes citent les ids globaux. Les modes morts `wbs_squelette` / `wbs_lot` et la fusion de l'atelier sont supprimés. |
| `57af60c` | **Enveloppe asyncio de l'orchestrateur** : elle valait 2 520 s pour tout le WBS (mesuré), ce qui aurait coupé la chaîne d'appels dans le vrai pipeline. Elle vaut maintenant le délai du job (`delai_tache("architecture")`, 7 200 s en cloud). |
| `15a2ed3` | **Prompt de passe recadré** : le rejeu n° 1 montrait Bolt en train de réécrire tout le WBS depuis TASK-001. Ajout d'un garde-fou par code : une passe qui rend une tâche d'un autre destinataire est redemandée une fois, puis l'agent s'arrête en nommant la cause. Rien n'est filtré en silence. |
| `29eea0f` | **Journalisation des passes** : `llm_interactions.agent_mode` est un `String(20)`, et les modes que j'avais donnés aux passes (22 caractères) étaient refusés par la base. Les interactions étaient donc perdues. Nouveaux modes : `wbs_lot_p<k>`, `wbs_lot_ct`, suffixe `_r`. Le script de rejeu écrit la réponse brute de chaque appel. |

Les deux derniers défauts, c'est moi qui les avais introduits dans `500d569` ; c'est le rejeu réel qui les a révélés.

### Ce que fait le WBS maintenant (mode `wbs` de Marcus)
1. **Lots de conception inchangés** : 9 lots sur 196, contrôle des 5 catégories, un complément, routage `marcus/wbs` vers Bolt.
2. **Passes** : leur contexte commun est les sections transverses de la conception, les écarts non affectés, l'index des composants, puis les phases et le résumé des tâches des lots marqués « EXISTING TASKS — NEVER REPRODUCE ». Vient ensuite `MARQUEUR_CACHE`, puis la consigne de la passe et le résumé des passes précédentes. La partie commune est **identique pour toutes les passes** (vérifié par test), donc le cache 1 h s'appliquera si le WBS passe un jour sur Anthropic. Sur 196 : Jordan, Aisha, Elena tests unitaires 1/2 et 2/2 (15 Apex en sous-passes de 12 au plus), Elena intégration et recette, Lucas, Marcus, soit **7 appels**.
3. **Contrôle transverse par script** (`wbs_par_destinataire.controle_transverse`) :
   - chaque classe et chaque trigger Apex inventoriés sont nommés, en mot entier, par une tâche **`test_unit`** ;
   - chaque phase du BUILD qui contient du développement a un **`deploy_execute` et un `deploy_validate` liés**. Le classement est celui du BUILD (`PhasedBuildExecutor.group_tasks_by_phase`, sur une copie). Le lien est soit `target_build_phase`, soit une dépendance directe. Motif : le BUILD déploie par phase, un déploiement unique ne suffit pas ;
   - au moins un `deploy_prepare`, un `setup_environment` et un `setup_repository` ;
   - une tâche Aisha si la conception porte une **section** de reprise (clé `*migration*`, `data_load*`, `reprise*`). Une mention en passant dans un texte ne compte pas ; la conception 1222 n'a pas de telle section (mesuré) ;
   - au moins un `doc_technical`, un `doc_user` et un `doc_training`.
4. **Troncature** : chaque passe passe par `_appel_lot_wbs`. Une sortie coupée lève `SortieTronqueeError`, sans reprise.
5. **Fusion** : les ids `TASK-NNN` se suivent dans l'ordre des parties. Une partie ajoutée ne renumérote pas les précédentes. Les dépendances sont réécrites et vérifiées, et un id inconnu va dans `prerequisites`. Le format de sortie est inchangé. `metadata` porte `appels`, `lots`, `passes`, `complements`, `reprises`, `controle_completude` et `controle_transverse`.

### Décisions prises seul (à relire)
- **Aisha n'entre pas dans l'assiette du contrôle de déploiement** : une reprise de données se charge, elle ne se déploie pas, et sa passe vient après celle de Jordan. Les rapports de Raj (phase 6) restent concernés.
- **Pas de reprise après une troncature**, même pour une passe. L'orchestrateur arrête l'exécution dès qu'une troncature est enregistrée (règle F1.1), et changer cela n'était pas dans le périmètre (§ 3 : ne pas désactiver une validation).
- **Enveloppe du WBS = délai du job**. Chaque appel reste borné par le transport (2 400 s) ; seul le job borne la chaîne.
- **Rejeu sans `.env` du studio ni `dh_ui_db`** : ma première tentative de lire le `.env` du studio a été refusée par le garde-fou de permissions. Le rejeu tourne donc sur `.env.test` du worktree. Les tarifs Bolt sont posés à partir des migrations 014 et 027 du dépôt. Le profil est `cloud`, la clé Anthropic vidée, et le garde-fou G2 a vérifié « `marcus/wbs` → `gpu_nemotron/nemotron`, anthropic enregistré : False ».

## 2. Tests

| Mesure | Résultat | Preuve |
|---|---|---|
| Nouveau fichier `tests/test_wbs_passes.py` exécuté sur `d24b76f` | **28 échecs / 0 passé** (rouge d'abord) | `preuves-wbs/tests_rouges_sur_d24b76f.txt` |
| Mutations : chaque règle du contrôle et de la fusion désactivée tour à tour | **10/10 détectées** (le test passe au rouge) | `preuves-wbs/mutations.txt` |
| Garde-fous ajoutés après le rejeu (enveloppe, recopie, longueur du mode) | chacun rouge avant le correctif, vert après | messages de `57af60c`, `15a2ed3`, `29eea0f` |
| Suite complète, référence `d24b76f` (worktree figé) | **1 897 passés, 2 échecs**, 57 ignorés, 7 xfail | `preuves-wbs/reference_pytest_d24b76f.txt` |
| Suite complète, code final `29eea0f` | **1 931 passés, 2 échecs**, 57 ignorés, 7 xfail | `preuves-wbs/final_pytest.txt` |

**Les 2 échecs sont les mêmes avant et après** : `test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage[sophie|marcus]`. Cause exécutée : le validateur OpenUI ne trouve pas `@openuidev/lang-core`, parce que le worktree neuf n'a pas de `frontend/node_modules` et que la mission (§ 5) interdit de l'installer. Cela n'a rien à voir avec le WBS. **La mission demandait 0 échec : ce critère n'est pas atteint, pour cette raison d'environnement.**

La fiche annonçait 1 924 passés sur `6e280ee`. J'ai mesuré 1 897 passés et 2 échecs sur `d24b76f`, et je n'ai pas cherché à expliquer l'écart avec ce chiffre de document.

Trois anciens tests ont été adaptés, sans baisser aucun seuil :
- F1 et G2 : le compte d'appels devient « lots de conception + 7 passes », et le faux modèle répond aux passes ;
- fusion : l'égalité stricte à 2 520 s devient une borne basse ≥ 2 520 s.

## 3. Rejeu réel de 196 sur Bolt (script `preuves-wbs/rejeu_wbs.py`, dérivé de `rejeu_g.py`)

| | G2 (06/12) | Essai 1 (`500d569`) | Essai 2 (`15a2ed3`) | **Essai 3 (`29eea0f`)** |
|---|---|---|---|---|
| Issue | succès | **arrêt** : passe Jordan tronquée à 64 000 jetons | **arrêt** : passe Aisha tronquée à 64 000 jetons | **succès** |
| Durée | 1 818 s | 2 393 s | 2 955 s | **4 148 s** |
| Appels | 10 | 10 | 12 (10 journalisés : défaut corrigé par `29eea0f`) | **19** (9 lots + 7 passes + 3 reprises) |
| Reprises (JSON illisible) | 0 | 0 | 1 (lot 1) | 3 (lots 1 et 3, passe p5) |
| Troncatures | 0 | 1 | 1 | **0** |
| Tâches / phases | 195 / 29 | — | — | **345 / 53** |
| Contrôle 5 catégories | complet | (lots complets) | (lots complets) | **complet** (`controle_wbs.py` code 0) |
| Contrôle transverse | n'existait pas | — | — | **complet** (`{}`, recalculé par script) |
| Compléments | 0 | — | — | 0 |
| Coût | 0 $ | 0 $ | 0 $ | 0 $ |

**Par type, sur l'essai 3** :
- Elena : `test_unit` 31, `test_integration` 56, `test_uat` 4.
- Jordan : `setup_environment` 4, `setup_repository` 1, `deploy_prepare` 12, `deploy_execute` 12, `deploy_validate` 14.
- Lucas : `doc_technical` 7, `doc_user` 4, `doc_training` 4.
- Marcus : 5 revues.
- Aisha : 10 chargements de données de référence.

**Vérification du livrable** (`preuves-wbs/verification_livrable.txt`) :
- ids séquentiels sans doublon, **0 dépendance pendante** ;
- chacune des 15 classes/triggers Apex a de 1 à 3 tâches `test_unit` qui la nomment ;
- chaque phase du BUILD (1 à 6) a son `deploy_execute` lié ;
- 160 références non résolues sont gardées dans `prerequisites` (G2 en avait 368).

## 4. Ce qui ne s'est pas confirmé

- **« La passe Aisha boucle à cause du résumé de Jordan »** : réfuté. Rejouée seule sur Bolt, sans puis avec le résumé de Jordan, elle se termine en 75 s puis 50 s (fin normale, 10 et 11 tâches ; `diagnostic_passes/aisha*.txt`). La troncature de l'essai 2 n'est pas reproduite, et sa réponse brute est perdue (défaut corrigé dans `29eea0f`). **Sa cause reste inconnue.**
- **Le correctif de la passe Jordan** est confirmé : le prompt de l'essai 1 rejoué faisait réécrire le WBS depuis TASK-001 ; le prompt corrigé donne 21 tâches Jordan en 82 s (`diagnostic_passes/jordan_*.txt`). À l'essai 3, la passe Jordan a donné 35 tâches.

## 5. Ce qui reste ouvert

- **Sorties emballées de Bolt.** Deux appels ont atteint, ou presque, la limite de 64 000 jetons :
  - la passe Aisha de l'essai 2 (cause inconnue) ;
  - le lot 3 de l'essai 3, à 59 395 jetons, alors que son code n'a pas changé (29 618 jetons en G2), avant d'être redemandé parce que son JSON était illisible.

  Une troncature arrête proprement l'exécution en nommant la cause, mais il faut alors relancer. Sur 3 essais, 1 s'est arrêté pour cette raison, un autre sur un défaut de prompt corrigé depuis.
- **Durée dans le job de reprise d'architecture** (gap + WBS + phases 4 à 6, délai 7 200 s en cloud). Le WBS seul prend 4 148 s sur cet essai, ce qui laisse environ 3 050 s pour le gap, les experts et le SDS sur Anthropic. Ce n'est pas mesuré de bout en bout (parcours complet interdit). Recommandation : `DH_JOB_TIMEOUT_ARCHITECTURE_SECONDS=10800` dans `anthropic.env`. L'enveloppe du WBS suit ce réglage.
- Les sous-passes « tests unitaires » d'Elena produisent aussi des `test_integration` (59 tâches pour 31 `test_unit`). Ce n'est pas faux, mais c'est hors consigne.
- Lu, non exécuté : le disjoncteur (`MAX_TOTAL_LLM_CALLS = 80`) compte les `llm_calls` de `agent_execution_status`, c'est-à-dire par agent. Les 19 appels internes du WBS ne devraient donc pas le déclencher.
- `force_tier` reste un paramètre de `_call_llm` de Marcus sans appelant depuis la suppression de `wbs_lot`. Il est inoffensif et je l'ai laissé.

## 6. Ce qui n'a pas été fait, et pourquoi

- **Pas d'installation de `frontend/node_modules`** (interdit au § 5), d'où les 2 échecs d'environnement.
- **Pas de modification de `anthropic.env`**, de `dh-ui-env` ni du studio (interdits) : le relèvement du délai du job est recommandé, pas appliqué.
- **Pas de quatrième rejeu.** La règle est trois tentatives par cause ; les trois essais ont échoué sur trois causes différentes, et le troisième est un succès complet.
- **Pas de parcours ni de SDS complet**, pas de `git push`, aucune fusion.

## 7. Fichiers

- `backend/app/services/wbs_par_destinataire.py` (réécrit, pur), `wbs_decoupe.py` (`assembler(globales_depuis=)`)
- `backend/agents/roles/salesforce_solution_architect.py` (boucle lots + passes, modes morts supprimés)
- `backend/app/services/pm_orchestrator_service_v2.py` (enveloppe du WBS, commentaire)
- `backend/tests/test_wbs_passes.py` (nouveau, 34 tests), `test_f1_1a_wbs_decoupe.py`, `test_g2_wbs_lot_illisible.py`, `test_fusion_atelier_studio.py`
- `docs/missions/preuves-wbs/` (tous les fichiers de preuve cités ci-dessus)
