# Rapport — Mission WBS : passes par destinataire dans le WBS par lots

Session autonome du 07/12/2026, branche `wbs/passes-par-destinataire` (worktree `/root/workspace/wt-wbs-passes`),
départ `f160f72` (= `d24b76f` + la fiche de mission). Non poussée, rien fusionné. Coût Anthropic : **0 $**.

## Pour Sam (5 lignes) — mis à jour après le complément reprise (07/12)

1. **WBS prêt pour Vauclerc : oui.** Un appel coupé (sortie emballée de Bolt) est maintenant **rejoué une fois** avec la même entrée. Une seconde coupure arrête le WBS en nommant l'appel, et une sortie coupée n'est jamais acceptée. Plafond par appel, réglable dans `llm_routing.yaml` : **passe 40 000 jetons** (environ 2 × la plus grosse passe mesurée, 19 902), **lot 64 000** (inchangé ; § 9). Coupure vérifiée sur Bolt réel (`stop_reason=length`), reprise vérifiée par les tests.
2. **Jordan : 43 → 7 tâches** (rejoué sur Bolt avec le contexte réel de l'essai 3) : 1 vérification de la connexion de l'org, puis 1 déploiement par phase du BUILD (6). Plafond par script : 1 + nombre de phases + 1 = 8. Les lots ne créent plus de tâches Jordan ; vérifié sur les lots 4 et 9, rejoués (§ 8).
3. **Répartition sur 196, avant (G2) → après** : Elena 17 → **91** (`test_unit` 5 → **31**) · Lucas 4 → **15** · Aisha 2 → 10 · Marcus 1 → 5 · Jordan 5 → **7** · Raj 143 → 154 · Diego 20 → 23 · Zara 3 → 3. Total : environ 310 tâches.
4. **Durée du WBS sur Bolt : 4 148 s (69 min)** à l'essai 3 (G2 : 1 818 s). Une reprise coûte en plus le temps de l'appel coupé. Selon le débit mesuré à l'essai 2, c'est **environ 25 min au pire pour une passe et 40 min pour un lot** : estimation, non mesurée (§ 9).
5. **Délai du job d'architecture : 10 800 s**, selon ta décision ; je le pose à la bascule (profil de test du studio, pas modifié ici). Avec ce délai, l'essai 3 plus une reprise de lot au pire tient (environ 6 550 s pour le WBS). Pas de rejeu complet du code final (règle de proportion).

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

  *Traité par le complément reprise (§ 9)* : un appel coupé est rejoué une fois, et le WBS ne s'arrête qu'à la seconde coupure du même appel. Avant ce complément, une troncature arrêtait proprement l'exécution en nommant la cause, mais il fallait relancer. Sur 3 essais, 1 s'est arrêté pour cette raison, un autre sur un défaut de prompt corrigé depuis.
- **Durée dans le job de reprise d'architecture** (gap + WBS + phases 4 à 6, délai 7 200 s en cloud). Le WBS seul prend 4 148 s sur cet essai, ce qui laisse environ 3 050 s pour le gap, les experts et le SDS sur Anthropic. Ce n'est pas mesuré de bout en bout (parcours complet interdit). *Décision de Sam du 07/12* : 10 800 s dans le profil de test du studio, posé par Claude à la bascule. L'enveloppe du WBS suit ce réglage.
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


## 8. Complément Jordan (décision de Sam du 07/12, fiche `MISSION_WBS_COMPLEMENT_JORDAN.md`)

**Constat mesuré** : à l'essai 3, Jordan avait 43 tâches. 35 venaient de sa passe, qui demandait plusieurs environnements, un dépôt, une chaîne CI/CD et le trio préparation/exécution/validation pour chaque phase. Les **8 autres venaient des lots de conception**, qui créaient leurs propres déploiements (TASK-119 à 121 dans le lot 4, TASK-158 et 169 dans Agentforce, TASK-202 à 204 dans l'interface ; `complement_jordan/controle.txt`).

**Correctif (`bc02010`)** :
- **Passe Jordan** : exactement 1 `setup_environment` (connexion de l'org cible et accès au dépôt utilisé par le BUILD), puis exactement 1 `deploy_execute` par phase du BUILD qui contient du développement. Chaque déploiement porte le nom de sa phase, `target_build_phase` et ses dépendances. Rien d'autre.
- **Contrôle transverse** : au moins un `setup_environment` ; un `deploy_execute` lié pour chaque phase avec développement ; **plafond Jordan = 1 + nombre de phases + 1** sur tout le WBS (8 pour 196).
  - Motif du plafond : une connexion, une livraison par phase (`phased_build_executor` appelle `JordanDeployService` à la fin de chaque phase), et une tâche de marge si l'accès au dépôt fait l'objet d'une tâche à part.
  - Le trio préparation/exécution/validation et `setup_repository` ne sont plus exigés (contrôle négatif testé).
- **Refus** :
  - une passe Jordan au-delà du plafond est redemandée une fois avec la cause, puis le WBS s'arrête (`WbsIncompletError`) ;
  - **décision prise seul** : un **lot** qui rend une tâche Jordan est redemandé une fois, de la même façon, et les lots ont pour consigne de ne pas en créer. Sans cela, le plafond aurait été dépassé par les lots en fin de WBS, sans remède possible ;
  - un plafond dépassé au contrôle final arrête le WBS **sans appel de complément** : un complément ajoute des tâches, il ne peut pas en retirer.

**Preuves** :
- **Tests** : 22 échecs avant le correctif (`complement_jordan_tests_rouges.txt`), puis `test_wbs_passes` + F1 + G2 + fusion + types : **123 passés, 1 ignoré**. Mutations des nouvelles règles : **7/7 détectées** (`complement_jordan_mutations.txt`).
- **Passe Jordan seule, rejouée sur Bolt** avec le contexte réel de l'essai 3 : conception 1222 et résumé des 205 tâches de ses lots, reconstruit depuis les réponses brutes (`complement_jordan/essai3.py`, `jordan_essai3.txt`). Résultat : **67 s, fin normale, 7 tâches** :
  - `JOR-001 setup_environment` « Check target Salesforce org connection and repository access for BUILD » ;
  - `JOR-002` à `JOR-007` : un `deploy_execute` « Deploy BUILD phase N — <phase> » pour chacune des phases 1 à 6, avec 25, 24, 17, 45, 57 et 18 dépendances.
- **Contrôle sur le WBS de l'essai 3 dont la passe Jordan est remplacée** (`complement_jordan/controle.txt`) :
  - 5 catégories : `{}` ;
  - transverse tel quel : `plafond_jordan` (15 tâches pour 8), dû aux 8 tâches Jordan des lots de l'essai 3 ;
  - transverse sans ces 8 tâches, que la règle des lots refuse désormais : **`{}`, complet**.
- **Les lots respectent-ils la consigne ?** Lots 4 et 9 rejoués sur Bolt avec le nouveau prompt (`complement_jordan/lot4.txt`, `lot9.txt`) : **0 tâche Jordan** dans chacun (ils en produisaient 3 à l'essai 3). Le lot 9 est lisible (27 tâches). La réponse du lot 4 est un JSON illisible (12 tâches, toutes Raj, dans le brut) : le mécanisme G2 existant l'aurait redemandé une fois, sans rapport avec la règle Jordan.

**Ce qui n'est pas vérifié** :
- **pas de rejeu complet** (règle de proportion de Sam du 28/11) : le WBS assemblé par le code final, de bout en bout, n'a pas été mesuré ;
- les lots 1-3 et 5-8 n'ont pas été rejoués avec la nouvelle consigne ; si l'un d'eux rendait encore une tâche Jordan, il serait redemandé une fois (environ 2 à 5 min) ;
- les passes postérieures à Jordan (p3 à p7) de l'essai 3 citaient des ids globaux calculés avec les 35 anciennes tâches Jordan. Dans le réassemblage, une référence vers une tâche décalée peut pointer à côté ou finir dans `prerequisites` ; ce n'est pas le cas dans un vrai passage, où ces ids sont calculés sur la nouvelle passe ;
- suite complète non relancée : je n'ai touché qu'au WBS (consigne de la fiche, § 4). La dernière suite complète (`29eea0f`) donnait 1 931 passés et 2 échecs d'environnement.


## 9. Complément reprise (décision de Sam du 07/12, fiche `MISSION_WBS_COMPLEMENT_REPRISE.md`)

**Constat** : à l'essai 2, la passe Aisha a été coupée à 64 000 jetons au bout d'une quarantaine de minutes. Rejouée seule, elle se termine en 50 à 75 s. Avec l'ancienne règle, une seule sortie emballée faisait échouer tout le WBS.

**Plafonds** (`ba08d46`, `llm_routing.yaml`, `routage_par_tache.marcus/wbs.plafond_sortie`) :

| Genre | Appels concernés | Plafond | Motif (mesures, `complement_reprise/mesure_sorties.txt`) |
|---|---|---|---|
| `passe` | passes par destinataire, sous-passes, complément transverse | **40 000** | Plus grosse passe lisible : 19 902 (p5_r, essai 3) ; environ 2 ×. Plus grosse passe journalisée : 30 454 (p5, essai 3, JSON illisible, sous le plafond). |
| `lot` | lots de conception et leur complément | **64 000** (inchangé) | Plus gros lot lisible : 49 711 (lot 3, essai 1). 2 × dépasserait l'ancien plafond ; le baisser couperait des lots légitimes. Plus gros lot journalisé : 59 395 (lot 3, essai 3, illisible, sous le plafond). |

- **Aucun appel journalisé des essais 1 à 3 ne dépasse son plafond** : 38 appels, script `mesure_sorties.py` qui relit la config.
- Limite : les passes de l'essai 2, dont la passe Aisha coupée, n'ont pas été journalisées (défaut des modes de plus de 20 caractères, corrigé en `29eea0f`), elles ne figurent donc pas dans cette mesure.
- **Décision prise seul** : le lot garde 64 000. Le plafond « environ 2 × le plus gros appel » ne baisse donc rien pour les lots. Une boucle de lot reste coupée à 64 000, comme avant, mais elle est désormais rejouée au lieu d'arrêter le WBS.
- **Lecture du plafond** : il est lu par `routeur.plafond_sortie("marcus/wbs", genre)` avant le premier appel. Il est validé au démarrage du routeur : un dict `{lot, passe}` exactement, des entiers > 0, pas de booléen. Si la valeur est illisible, le démarrage s'arrête ; si l'entrée est absente, le WBS refuse de partir. Il n'y a **aucune valeur de repli dans le code**.

**Reprise** (`_lot_wbs_lisible`, `_tentative_wbs`) :
- **Une reprise par appel, quelle que soit la cause** : coupure, JSON illisible, mauvais destinataire, plafond Jordan. Un appel ne peut donc pas consommer deux reprises de causes différentes.
- Si la première tentative a été coupée, la reprise rejoue **la même entrée**. Pour les autres causes, la cause est ajoutée au prompt, comme avant.
- La reprise est journalisée sous le mode `<appel>_r` (`wbs_lot_3_r`, `wbs_lot_p5_r`, `wbs_lot_ct_r`, 12 caractères au plus) et comptée dans `metadata["reprises"]` (numéro de l'appel et cause).
- **Si la seconde tentative échoue** : `WbsIncompletError("lot p4 inutilisable deux fois (sortie coupée à la limite de 40000 jetons (stop_reason=length) ; puis …)")`. Les coupures sont alors remontées au registre de troncatures de l'orchestrateur, ce qui conserve l'arrêt F1.1 et l'alerte admin.
- **Chaque tentative a son propre registre de troncatures.** Sans cela, une coupure rattrapée par la reprise aurait quand même déclenché l'arrêt F1.1 de `_run_agent`. Une mutation le vérifie.
- Une sortie coupée n'est jamais analysée ni assemblée.

**Preuves** :
- **Tests rouges d'abord** : 14 échecs sur la base `679c3f6` (`complement_reprise_tests_rouges.txt`).
  - Coupure puis succès : le WBS est produit et 1 reprise est comptée, pour un lot comme pour une passe.
  - Double coupure : erreur qui nomme l'appel.
  - Une seule reprise, toutes causes confondues.
  - Plafond lu dans la config (`max_tokens` effectivement passé à 40 000 / 64 000), avec contrôle négatif paramétré sur 6 valeurs illisibles, plus un contrôle positif.
- **Règle 2, un test vert pour une mauvaise raison** : `test_plafond_illisible_refuse_au_demarrage` passait **avant** le correctif. Le message « option inconnue » contenait lui aussi le mot `plafond_sortie`. J'ai resserré l'assertion (`\.plafond_sortie : `, le préfixe propre à la validation) et ajouté un contrôle positif ; le test est maintenant rouge sans le correctif.
- **Mutations : 7/7 détectées** (`complement_reprise/mutations.txt`) : pas de reprise sur coupure, coupure acceptée, registre partagé, coupures non remontées, plafond en dur, validation absente, plafond absent deviné.
- **Suites WBS + F1 + G2 + fusion : 128 passés** (`complement_reprise/suites_wbs_fusion.txt`). **Suite complète sur `ba08d46` : 1 949 passés, 2 échecs** (`complement_reprise/suite_complete_ba08d46.txt`). Ce sont les 2 mêmes échecs `test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage[sophie|marcus]` que sur la référence `d24b76f` (1 897 passés), donc aucune régression.
- **Appel réel à Bolt** (`complement_reprise/sonde_coupure.py`, `sonde_coupure_bolt.txt`), routé `marcus/wbs` → `gpu_nemotron/nemotron`, Anthropic non enregistré.
  - Demande de 300 jetons : le routeur applique son plancher GPU de 2 000.
  - Résultat : **2 000 jetons de sortie, `stop_reason=length`, une entrée dans le registre de troncatures**, en 29 à 31 s.
  - La coupure est donc bien détectée sur Bolt par le chemin même qu'emprunte le WBS.

**Ce qui n'est pas vérifié** :
- **Pas de rejeu complet** : la reprise n'a pas été observée sur une vraie boucle de Bolt, seulement dans les tests, avec un faux LLM qui coupe.
- **Le temps perdu par une coupure est estimé, pas mesuré.** Au débit de la passe Aisha de l'essai 2 (64 000 jetons en environ 40 min), une passe coupée à 40 000 coûte environ 25 min. Le débit de la sonde, 2 000 jetons en 30 s sur un contexte court, donnerait environ 10 min. Les deux chiffres sont des estimations.
  - « Quelques minutes » n'est pas atteignable avec un plafond égal à 2 × le plus gros appel légitime, puisque celui-ci prend déjà environ 20 000 jetons.
  - Baisser davantage le plafond des passes est un réglage de config : à décider sur pièces.
- La sonde passe par `rt.generate`, que le WBS emploie. En revanche, `_tentative_wbs` lui-même n'a été exercé sur Bolt que pendant les rejeux antérieurs au complément.
