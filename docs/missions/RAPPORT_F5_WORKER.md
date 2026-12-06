# Rapport — Mission F5 : worker et reprise robustes, experts en parallèle, gabarit SDS en français

Session autonome du 05-06/12/2026, branche `ui/interface-adaptative`, partie de `07445e1`. Rien n'est poussé ni
déployé. Fiche : `docs/missions/F5_WORKER_REPRISE_GABARIT.md`. Preuves : `docs/missions/preuves-f5/`.

Je n'ai pas touché :
- à `/root/workspace/digital-humans-production` ;
- à `digital_humans_db` ;
- aux unités `digital-humans-*` ;
- à `/root/workspace/wt-routeur` ni à `/root/workspace/wt-studio`.

`dh_ui_db` (base du studio de test) :
- lue pour les mesures ;
- écrite seulement pour les scénarios réels (§3), et uniquement sur le compte et le projet dédiés que j'ai créés.

Légende :
- **exécuté** : commande lancée et sortie constatée ;
- **lu** : lu, non exécuté.

**Coût Anthropic : 0 $.** Aucun appel Anthropic : rejeux et scénarios sur Bolt (`nemotron-bolt`) ; tests en simulé.

---

## 0. Statut re-mesuré de chaque point, avant tout travail

Le backlog date du 30/09. La vague 1 / file C (16/09) avait déjà traité une grande partie des points ; je les ai
relus dans le code de la branche, puis vérifiés par des tests rouges (§1). Pour chaque point : ce qui existait
(lu), le défaut qui restait (exécuté : test rouge), et ce que j'ai fait.

| Point | Existait déjà (lu dans la branche) | Défaut restant, mesuré | Fait |
|---|---|---|---|
| CAL-01 | délai par **profil** (`job_timeout.py` : 3 600 s cloud, 21 600 s local, `DH_JOB_TIMEOUT_SECONDS`) | un seul délai pour toutes les tâches ; le plus long job cloud de l'exécution 196 (16:07 → 17:02, ≈ 55 min) = 92 % des 3 600 s | délai **par type de tâche** |
| CAL-02 | `_clore_en_echec` passe l'exécution en FAILED sur `CancelledError` | motif ajouté en **texte brut** à `logs` (liste JSON) : journal illisible, `failure_reason` vide, historique perdu ; aucune alerte admin ; délai et arrêt confondus | journal JSON, codes servis au client, alerte |
| CAL-03 | `/resume` et `/retry` suivent `last_completed_phase` (PROD-05) | checkpoint **inconnu** : journalisé puis ignoré ; `/resume` → `phase2`, `/retry` → `phase2_5`, workflow → Sophie rappelée | refus (409 / échec motivé) |
| CAL-04 | transitions `→ queued` depuis tout état non terminal, `failed → queued` | aucun (tests vague 1-C verts dans les suites) | — |
| CAL-05 | `_est_un_fantome` distingue reprise explicite et job orphelin | aucun en soi ; mais voir CAL-11 (relance automatique par ARQ) | — |
| CAL-07 | file mémorisée (`arq_queue_name`), `file_de_reprise` | file mémorisée rendue **même sans worker** (7 exécutions de `dh_ui_db` portent `digital-humans`) ; `start-build` en dur sur `"digital-humans"`, sans `_job_id` | file servie, BUILD identifié |
| CAL-11 | réconciliation au démarrage sur le statut ARQ du job (PROD-04) | (1) ARQ **relance** un job annulé par l'arrêt du worker (`max_tries` 5) : relance et refacturation automatiques ; (2) worker tué (SIGKILL) : `arq:in-progress` survit jusqu'à délai + 10 s, exécution « vivante » ; (3) pas de réconciliation après le démarrage | `max_tries=1`, battement de cœur, vérification périodique |
| CAL-10 | mode parallèle existant mais **désactivé** depuis `555bb2f` (13/06) ; cause corrigée le 15/11 (`62d7166`) | experts en série ; pas de plafond | parallèle sous plafond |
| GL-12 | gabarit bilingue (`6b8c22a`, vague 2-C) ; SDS 196 déjà en français | sans langue de projet : rendu **anglais** (défaut `"en"`) | défaut `fr` |
| GL-26 | historique du chat attribué au bon agent (vague 2-C) ; prompt d'Olivia correct | aucun test du rôle annoncé ; Marcus, Diego et Zara annonçaient un autre intitulé que le registre | test + 3 prompts |

---

## 1. Fait (avec preuve exécutée)

Commande des tests, depuis `backend/` :
`TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) env -u GITHUB_TOKEN <venv>/python3 -m pytest <fichiers> -q -p no:cacheprovider`.
Chaque test rouge a été vu échouer avant le correctif ; les sorties sont dans `preuves-f5/rouge_*.txt`.

### 1.1 Tests rouges, puis verts (exécuté)

| Point | Commit | Test (fichier) | Rouge d'abord | Après |
|---|---|---|---|---|
| CAL-01, CAL-11 (`max_tries`) | `d0718ae` | `test_f5_cal01_cal11_fonctions_worker.py` (dont un passage ARQ réel : un job à `job_try=2` n'est pas exécuté) | `rouge_cal01_cal11.txt` | vert |
| CAL-02 | `038078d` | `test_f5_cal02_delai_depasse.py` (ARQ réel, délai d'1 s) | `rouge_cal02.txt` : 3 échecs | vert |
| CAL-11 (battement) | `038078d` | `test_f5_cal11_battement.py` | `rouge_cal11_battement.txt` | vert |
| CAL-02, crédits | `8e59456` | `test_f5_cal11_battement.py::test_un_orphelin_clos_rend_ses_credits_reserves` | `rouge_cal11_credits.txt` | 8 verts |
| CAL-03 | `d8e1a0d` | `test_f5_cal03_reprise_inconnue.py` | `rouge_cal03.txt` (« Left contains one more item: 'pm' » : Sophie rappelée) | vert |
| CAL-10 | `59a0ff2` | `test_f5_cal10_experts_paralleles.py` | `rouge_cal10.txt` : 6 échecs | vert |
| CAL-10, troncature | `79e6cb5` | `…::test_apres_une_troncature_aucun_expert_en_attente_ne_demarre` | `rouge_cal10_troncature.txt` | vert |
| GL-12 | `ac50147` | `test_f5_gl12_francais_par_defaut.py` | `rouge_gl12.txt` : 2 échecs | vert |
| CAL-07 | `324b8a3` | `test_f5_cal07_file_environnement.py` | `rouge_cal07.txt` : 4 échecs | vert |
| GL-26 | `2a43292` | `test_f5_gl26_role_annonce.py` (11 agents × 3 sources, plus un contrôle négatif) | `rouge_gl26.txt` : Marcus, Diego, Zara | vert |

Contrôles négatifs, quand le correctif distingue deux cas :
- battement vivant jamais touché, même sans clé ARQ ;
- vérification périodique sans protocole de battement : rien n'est jugé ;
- réservation d'une autre exécution intacte ;
- plafond illisible refusé ;
- le test GL-26 détecte bien la présentation fautive d'origine.

### 1.2 Ce que fait le code, point par point (lu, et prouvé par les tests ci-dessus)

- **CAL-01** : `delai_tache(tache)` (`app/workers/job_timeout.py`).
  - SDS, architecture et BUILD : 7 200 s en cloud, 21 600 s en local ; maintenance : 600 s.
  - Surcharges : `DH_JOB_TIMEOUT_<TYPE>_SECONDS`, puis `DH_JOB_TIMEOUT_SECONDS`.
  - Un type inconnu ou une valeur illisible lèvent `ValueError` : pas de repli silencieux.
  - Chaque fonction est déclarée `func(..., timeout=delai_tache(...), max_tries=1)`.
- **CAL-02** : une `CancelledError` dans une tâche → `_clore_job_annule`.
  - `job_timeout` si le temps écoulé atteint le délai, sinon `job_interrompu`.
  - Entrée JSON dans `logs`, avec le code et le détail ; un ancien journal en texte est conservé comme entrée `texte`.
  - `failure_reason` sert le message client ; alerte admin (journal, `audit_logs`, Telegram s'il est configuré).
- **CAL-11** :
  - `max_tries=1` : ARQ ne relance plus un job interrompu, donc ni nouvel appel ni nouvelle facturation.
  - Battement Redis par job, tenu par un thread : TTL 90 s, renouvelé toutes les 20 s.
  - Au démarrage : battement vivant → l'exécution est laissée intacte ; expiré → FAILED (`worker_disparu`) ; inconnu → statut ARQ, comme avant.
  - Cron chaque minute (`reconcilier_battements_task`) : ne juge que les battements expirés.
  - Une exécution close orpheline rend ses réservations de crédits (`8e59456`).
- **CAL-03** : un checkpoint inconnu → `CheckpointInconnu`.
  - 409 sur `/resume` et `/retry`, avant toute écriture.
  - Dans le workflow, un échec motivé. Le repli « inconnu → BR » est retiré.
- **CAL-07** : `file_de_reprise(pool, execution)`.
  - La file mémorisée n'est reprise que si `<file>:health-check` existe, donc si un worker la sert.
  - Sinon, la file de l'environnement, avec un WARNING.
  - `start-build` passe par `enfiler_execution` : job identifié, plus de `"digital-humans"` en dur.
- **CAL-10** : phase 4 en `asyncio.gather` sous un sémaphore `DH_EXPERTS_CONCURRENCE` (défaut 4, ≥ 1).
  - L'échec d'un expert reste isolé, comme avant.
  - Une troncature F1.1 arrête la phase, et aucun expert en attente ne démarre ensuite.
- **GL-12** : `LANGUE_PAR_DEFAUT = "fr"` (`tools/lib/sds_i18n.py`, `collect_sds.py`).
- **GL-26** : test du rôle annoncé contre `agents_registry.yaml`. Prompts de chat de Marcus, Diego et Zara corrigés.
  - Référence octet par octet du chat (lot B) mise à jour pour la seule phrase de Marcus (`2c5d3ca`).
  - Olivia est « Business Analyst » dans le registre, et non « architecte de solution » comme l'écrivait le constat du 17/09.

---

## 2. Scénarios réels sur le studio de test (exécuté)

Cadre :
- backend 8022 et worker `dh-ui-worker`, base `dh_ui_db`, Redis base 4, file `dh-ui`, profil `test_gpu_complet` (Bolt) ;
- compte dédié créé pour la mission : user 27 `f5-essai@example.com`, projet 136 « [F5 essai worker] Demandes de formation », 15 000 crédits ;
- une seule exécution, la 197, traverse tous les scénarios ;
- script : `preuves-f5/scenarios/f5_studio.py` ; sorties brutes : `preuves-f5/scenarios/*.txt`.

| # | Scénario | Ce qui a été fait | Constaté |
|---|---|---|---|
| A | Délai dépassé | worker relancé avec `DH_JOB_TIMEOUT_SDS_SECONDS=150`, reprise de 197 | 00:54:50 : FAILED, `failure_reason.code = job_timeout` avec le message client ; journal JSON lisible avec `detail` ; alerte admin dans `audit_logs` (00:54:51) ; aucun appel LLM après la clôture (`A_delai_depasse_*.txt`) |
| B | Redémarrage d'un worker pendant une exécution vivante | second worker `dh-ui-worker-f5b` sur la même file ; 197 reprise et prise par f5b ; `systemctl restart dh-ui-worker` | « [Startup] Execution 197 laissee intacte : job exec197-201fe790bb1e bat » ; 197 reste RUNNING et passe en phase 2.5 (`B_redemarrage_autre_worker.txt`). Le code de la vague 1-C l'aurait aussi laissée intacte (job en cours dans la même file Redis) : B prouve que le battement ne régresse pas sur ce cas ; ce qu'il ajoute se voit en D |
| B2 | Arrêt (SIGTERM) du worker qui porte l'exécution | `systemctl stop dh-ui-worker-f5b` à 00:58:41 | 197 FAILED `job_interrompu` (« après 171 s, avant son délai ») et alerte ; ARQ remet le job en file, et l'autre worker le **refuse** : « exec197-201fe790bb1e:execute_sds_task max retries 1 exceeded ». Aucune relance automatique (`B2_arret_worker_proprietaire.txt`). Voir aussi §3 (appel de Marcus après la clôture) |
| C | Reprise d'une exécution FAILED depuis sa dernière phase | `POST /execute/197/resume` à 01:01:35 | « Execution resumed from phase2_5 » ; job `resume_from='phase2_5'` ; ni Sophie ni Olivia rappelées : les appels suivants sont tous de Marcus (`design`) (`C_reprise_failed.txt`) |
| D | Worker tué (SIGKILL), redémarré 5 s après | `kill -9` du worker à 01:04:31, puis `systemctl start` | au démarrage (01:04:38), « laissee intacte : job … bat », car le battement vit encore jusqu'à 90 s ; la vérification périodique de 01:06:07 clôt 197 en `worker_disparu`, message client servi (`D_sigkill_worker.txt`). Défaut trouvé : la réservation de crédits de l'appel en vol (39 crédits) restait débitée → corrigé en `8e59456` |
| D2 | D rejoué avec le correctif | reprise de 197, réservation 563 (77 crédits) vue, `kill -9` à 01:10:17, redémarrage 4 s après | 01:12:07 : FAILED `worker_disparu` ; réservations 562 et 563 libérées (« libérée : execution 197 orpheline ») ; `used_credits` passe de 142 à 26, soit la somme exacte des charges (`D2_sigkill_credits.txt`, `E_credits_execution_197.txt`) |

Après D et D2, le job tué restait dans la file `dh-ui`, et sa clé `arq:in-progress` aurait vécu le temps du délai plus 10 s (2 h). Je l'ai supprimé à la main : son entrée dans la file et ses 3 clés, pour ce seul job ; les commandes sont dans les fichiers de preuve. Sinon, il aurait été refusé à son tour (`job_try` 2 > `max_tries` 1), comme en B2.

### 2.1 Phase 4 avant/après sur Bolt (exécuté, `phase4_bolt/`)

Rejeu de la phase 4 de l'exécution 196 avec le code de production (`_execute_from_phase4`, vrais agents, vrai routeur, Bolt) sur une base jetable, détruite ensuite. Script : `rejeu_f5_phase4.py`.

| Plafond | Durée phase 4 | Appels | Issue |
|---|---|---|---|
| 1 (série) | 1 299 s | Aisha, Lucas, Elena | Elena (qa) tronquée à 64 000 jetons → `SortieTronqueeError`, phase arrêtée ; Jordan jamais appelé |
| 4 | 531 s | Jordan, Lucas, Aisha, Elena | même troncature d'Elena ; les 3 autres terminés avant |

Gain mesuré : ×2,4 sur l'horloge, avec un expert de plus terminé. Dans les deux passages, la phase finit en échec par la troncature d'Elena, ce qui est la protection F1.1 voulue.

Limites :
- le rejeu tourne avec un RAG vide (collections absentes de ce chemin, à l'identique dans les deux passages) ;
- Opus est servi par Sonnet (plafond), ce qui ne touche pas ces experts.

Ce rejeu a tourné sur le code d'avant `79e6cb5`. En série, Jordan n'a pas été appelé parce que `asyncio.run` a annulé sa tâche à la sortie, et non grâce au correctif. Le correctif « aucun expert en attente ne démarre après une troncature » n'est prouvé qu'en test simulé (§1.1).

### 2.2 SDS 196 régénéré en français (exécuté, `sds_196_rejeu/`)

`build_sds(196)` sur le jeu versionné de 196 :
- `lang="fr"` ;
- « Olivia a produit 57 cas d'usage à partir des 28 BR » ;
- 245 textes fixes du catalogue rendus en français ;
- 2 restent en anglais (« Validation Rules », « Permission Set »), mais ce sont des noms de métadonnées Salesforce cités dans du contenu généré, pas du gabarit.

---

## 3. Non confirmé, ou constaté sans explication

- **Appel en vol après un arrêt SIGTERM** (B2), constaté :
  - le job est annulé à 00:58:41 et l'exécution close ;
  - l'appel de Marcus déjà parti s'est pourtant terminé : charge de 4 crédits à 00:59:15 (`credit_transactions` 559), interaction #2385 journalisée à 00:59:47 ;
  - le processus ne s'est arrêté qu'à 00:59:50.
  - Explication probable (lu, non prouvé) : l'appel tourne dans un thread que l'annulation asyncio n'interrompt pas.
  - Conséquence : un appel est facturé au client après la clôture de son exécution. C'est un coût réel côté fournisseur. Rembourser ou non le client est une décision produit ; je ne l'ai pas prise.
- **Comptage de la troncature d'Elena** : `llm_interactions` note l'appel tronqué en succès, avec 38 624 jetons de sortie, alors que le routeur déclare la limite de 64 000 atteinte. Hypothèse non vérifiée : les jetons de raisonnement ne sont pas comptés dans `tokens_output`.
- **Emma `uc_digest`** a échoué en non bloquant pendant B2 : `[Phase 2.5] ⚠️ Emma failed: slice(None, 3, None) - Marcus will use raw UCs`. C'est une `KeyError` sur un dictionnaire traité comme une liste. Le défaut est préexistant, et je ne l'ai pas cherché : hors du périmètre F5.
- **Journal** : la vérification périodique écrit ses clôtures avec le préfixe `[Startup]`, hérité de `_marquer_echouee`. C'est cosmétique.

## 4. Ouvert

- **CAL-10, suite** : `reasoning_effort` et réduction des sorties JSON, non traités (ligne 🟡 au backlog).
- **Elena (qa, mode `spec`) tronquée à 64 000 jetons sur Bolt** dans les deux passages : la tâche est à découper, comme l'indique le message F1.1.
- **Appel en vol facturé après l'arrêt** (§3) : il faut décider s'il est remboursé, ou s'il doit être interrompu. Le fournisseur facture de toute façon.
- **Réservations orphelines hors exécution** : seules celles qui portent un `execution_id` sont rendues ; `list_pending_reservations` n'a toujours pas d'appelant pour le reste (chat, par exemple).
- **Lignes anglaises restantes** dans `standard_salesforce_asis.json`, relevées pendant GL-12 : données de référence, pas gabarit ; non traitées.

## 5. Non fait, et pourquoi

- **Scénarios sur Anthropic** : aucun. Bolt suffit à éprouver le worker, et le budget de 2 $ reste intact.
- **Test E2E complet de 197 jusqu'au SDS** : non mené. Les scénarios demandés (délai, redémarrage, reprise) ne l'exigent pas, et 197 a servi de cobaye aux arrêts successifs.
- **Rejeu de la phase 4 sur le code final (`79e6cb5`)** : non refait, faute d'apporter plus que le test simulé, pour 30 min de Bolt (§2.1).

## 6. Décisions prises seul

1. **Délai cloud de 3 600 à 7 200 s** pour SDS, architecture et BUILD : le plus long job cloud mesuré sur 196 atteignait 92 % de l'ancien délai. Local inchangé (21 600 s), maintenance à 600 s.
2. **`max_tries=1`** : un job interrompu n'est jamais rejoué par ARQ. La reprise passe par le bouton Reprendre, comme le demande la fiche (« jamais de relance ni de refacturation automatique »).
3. **Battement plutôt que propriété par worker** : il marche avec plusieurs workers sur une même file, et pour un SIGKILL. TTL 90 s et renouvellement toutes les 20 s : un orphelin est détecté en moins de 2 min 30.
4. **Vérification périodique chaque minute**, `second=7`, pour ne pas tomber sur les autres crons.
5. **File de reprise** : la file mémorisée n'est gardée que si un worker la sert (clé de santé ARQ) ; sinon, la file de l'environnement, avec un WARNING. Pas de refus, parce que l'utilisateur ne choisit pas la file.
6. **Plafond par défaut de 4 experts en parallèle** : il y a 4 experts dans une sélection SDS courante.
7. **Réservations rendues à la clôture d'un orphelin** : ajouté hors de la liste initiale, parce que le scénario D l'a montré et que la ligne CAL-02 du backlog le demandait (« libérer les crédits réservés »).
8. **Tests existants adaptés**, sans changer ce qu'ils vérifient :
   - `test_f1_1_troncature.py` fixe `DH_EXPERTS_CONCURRENCE` ;
   - le double de pool de `test_vague1_c_enfilage_identifie.py` répond à `exists` ;
   - la référence du lot B change pour la seule phrase de Marcus.
9. **Compte et projet dédiés** dans `dh_ui_db` pour les scénarios. Je les ai laissés en place : user 27, projet 136, exécution 197 FAILED (`worker_disparu`), 26 crédits consommés. Ils sont faciles à repérer (préfixe « [F5 essai worker] ») et à supprimer.
10. **Jobs orphelins supprimés à la main de Redis** après D et D2 (les seuls de 197), pour rendre une file `dh-ui` vide.

## 7. Erreurs commises pendant la mission

- **CAL-10** (`59a0ff2`) : j'ai introduit un défaut. Après une troncature, les experts en attente du sémaphore démarraient quand même. Je l'ai vu en relisant, test rouge, puis corrigé (`79e6cb5`).
- **GL-26** (`2a43292`) : le correctif a cassé la référence octet par octet du lot B (5 échecs), que je n'avais pas lancée avant de commiter. Je l'ai vu dans la suite complète, puis corrigé (`2c5d3ca`).
- **GL-12** : la docstring citait un hash faux ; corrigé en `6b8c22a`.
- **CAL-11** : je n'avais pas couvert les crédits réservés d'un orphelin. Le scénario réel D l'a montré ; corrigé (`8e59456`).
- **Suite complète** : un premier passage sur `2c09661` a été lancé alors que je modifiais `worker.py` et que d'autres tests tournaient sur la même base. Je l'ai arrêté et je ne l'ai pas compté ; la suite a été relancée proprement (§8).
- Un fichier de preuve (`B2_…`) a d'abord été écrit vide, parce que le grep portait sur une fenêtre trop courte ; je l'ai réécrit.

## 8. Suite complète comparée à la référence (exécuté)

Même commande, `tests/` entier, base de test du studio, aucun autre test lancé en parallèle.

| Passage | Échecs | Passés | Ignorés | xfail | Fichier |
|---|---|---|---|---|---|
| Référence `07445e1` (avant F5) | 2 | 1 648 | 57 | 7 | `pytest_reference_07445e1.txt` |
| `2a43292` (en cours de mission) | 7 | 1 725 | 57 | 7 | `pytest_suite_f5_2a43292.txt` |
| **`8e59456` (final, code)** | **0** | **1 762** | **29** | **7** | `pytest_suite_f5_8e59456.txt` (18 min 34 s) |

- Les 7 échecs de `2a43292` : les 2 de la référence, plus 5 de la référence octet par octet du lot B, cassée par GL-26 et corrigée par `2c5d3ca` (§7).
- Les lignes qui contiennent « failed » dans le fichier final sont des noms de tests passés (`…marque_l_execution_failed`), pas des échecs.
- **Non expliqué** : les 2 échecs de la référence (`test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage[sophie|marcus]`, validateur OpenUI en node) passent sur le passage final, et il y a 28 tests ignorés de moins (57 → 29). Aucun commit F5 ne touche ces tests ni leurs conditions d'ignorance (lu, non prouvé). Je soupçonne l'environnement (disponibilité d'un service au moment du passage) sans l'avoir vérifié, faute d'avoir lancé `-rs` sur les deux passages.
- Total collecté : 1 714 avant, 1 798 après (+84). Les nouveaux tests F5 en font l'essentiel : les 33 paramétrés de GL-26, plus ceux des autres fichiers `test_f5_*` (décompte non fait fichier par fichier).

## 9. Coût

**0 $ d'Anthropic**, sur un budget de 2 $. Tous les appels réels sont passés par Bolt (`nemotron-bolt`). Côté studio, le compte F5 est débité de 26 crédits internes, pour des appels Bolt.

## 10. Environnement rendu

- `env.sh redemarrer` puis `env.sh etat` : backend, worker et frontend actifs ; `/health` à 200 ; unités lancées avec le seul `backend/.env`, comme à mon arrivée.
- L'unité temporaire `dh-ui-worker-f5b` est arrêtée et n'existe plus.
- La file `dh-ui` est vide, et aucune clé `dh:battement*` ne reste.
- Les bases jetables des rejeux sont détruites.
- Ce qui reste dans `dh_ui_db` : le compte F5 (décision 9).
