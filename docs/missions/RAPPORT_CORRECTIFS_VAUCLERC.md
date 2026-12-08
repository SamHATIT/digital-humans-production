# Rapport — correctifs issus du test Vauclerc (exécution 198)

Nuit du 07 au 08/12/2026, session autonome, branche `correctifs/vauclerc-20261207` (rien de poussé).
Mission : `docs/missions/MISSION_CORRECTIFS_VAUCLERC.md`. Skill appliquée : `dh-discipline-de-preuve`.
**Rapport final** (lots A à D faits et prouvés, E analysé et planifié sans code).
**Complété le 08/12 au matin** (suite : B bis, alignement des 20 tests, E codé et prouvé), section
« Suite du 08/12 » ci-dessous ; l'historique de la nuit n'est pas réécrit.

## Synthèse (à lire en premier)

### Suite du 08/12 (mission `MISSION_CORRECTIFS_VAUCLERC_SUITE.md`, session autonome du matin)

Décisions de Sam du 08/12 (7 h 47) appliquées : lot E à 15 + 15 min, relance par le fil seul ;
WBS sur Sonnet durable ; lots d'Elena 3 par 3 inchangés ; pas de marqueur d'invalidation manuelle.
Les mesures sont faites sur **l'exécution 198 réelle** (contexte extrait par Claude, versé au dépôt
en fixture `backend/tests/fixtures/vauclerc_ctx198.json.gz`, sans secret : recherche de clés,
mots de passe et adresses e-mail vide).

| Lot | Commit | Preuve en une ligne |
|---|---|---|
| B bis — Aisha et Lucas sur 198 | `8d1f711` | tests rouges 7 puis 33 verts ; sur 198 plus aucun manque pour les trois experts ; Lucas 85 730 jetons (≤ 116 603 avant), 362/362 critères ; Aisha 18/18 règles avec formule ; mutations 12/12 ; Elena identique à l'octet |
| Alignement des 20 tests sur WBS-Sonnet (§ 0.2) | `94b56d0` | avant : 20 échecs, 116 passés ; après : 139 passés (3 tests ajoutés) ; chaque test lit le fournisseur déclaré, un test fixe la décision, contrôles négatifs ; mutations 5/5 |
| E — pause du consentement Opus | `081119c` | 15 tests rouges puis 18 verts (supplément → Opus, bascule → Sonnet, silence → relance dans le fil puis Sonnet « sans réponse du client », annulation → sortie immédiate, hors agent inchangé) ; mutations 15/15 ; l'appel est en pause, pas l'exécution |

Suite complète finale (`f20ab38`) : **2 038 passés, 2 échecs** (les deux `test_f1_5` de la référence, environnement), aucun nouvel échec, les 20 tests du § 0.2 verts. Voir « Suite complète finale de la suite du 08/12 » plus bas.

**Décisions prises seul ce matin (à relire)** :

1. **Lot E, l'appel en pause et non l'exécution** (option non tranchée par Sam) : carte et relance
   dans le fil, marque `pause_consentement_opus` dans `executions.degraded`, champ `pause` de
   `consommation-opus`. Pas de nouvel état dans la machine à états. Motif dans la section E.
2. **Lot E, marge de job** : une pause n'est commencée que si elle tient avant l'échéance du job ARQ
   moins 15 min (`DH_OPUS_PAUSE_MARGE_JOB_S`, défaut 900 s, choisi seul). Sinon, repli immédiat et
   dit. Conséquence : en fin de job SDS, le client n'est pas consulté.
3. **Lot E, `complete_sync`** : le contexte de l'agent est désormais copié dans le thread du pool
   (défaut trouvé en passant ; le jeton du lot C et le propriétaire des crédits n'y étaient pas
   visibles). C'est un changement de comportement de ce chemin.
4. **Lucas sur 198** : la conception lui arrive en résumé structurel (noms des éléments) pour que
   les 362 critères tiennent. Il perd le détail de `security_model`, `ui_components`, `reporting`,
   `queues`. À regarder au prochain SDS.
5. **Fixture 198 versée au dépôt** (`vauclerc_ctx198.json.gz`, 375 ko) : contexte de l'exécution de
   test Vauclerc, sans secret (recherche de clés, mots de passe, e-mails : vide), comme la fixture
   196 déjà versée. À retirer si tu préfères que ces données restent hors du dépôt.

**Réponses de Sam (08/12, 11 h 18)** : décisions 2 (marge de job), 3 (`complete_sync`) et 4 (Lucas en
résumé structurel) validées ; correctif de `test_f42` demandé (fait, voir ci-dessous) ; la carte en
pause sera regardée au prochain test. Décision 5 (fixture 198 dans le dépôt) : **gardée** (Sam, 12 h 41 :
les tests ne lisent pas `dh_ui_db` et l'exécution 198 peut changer ; seul cas qui reproduit les défauts).
`dh-ui-worker` (arrêté depuis 7 h 30 par le redémarrage de Redis, sans lien avec la mission) relancé
par Claude à la demande de Sam à 11 h 18.

**Ce qui reste ouvert** :

- ~~`test_f4_2_savoir_faire::test_f42_orchestrateur_injecte_et_trace_les_lecons` échoue dans un
  sous-ensemble de fichiers (clé étrangère `agents`), aussi sans le lot E. Il dépend de l'ordre ;
  cause non cherchée.~~ **Corrigé par Claude le 08/12 (`45c45b7`)** : cache nom → `agents.id`
  d'`agent_pk_resolver` qui survivait à la base de test, désormais vidé par `db_session`. Défaut
  antérieur à la branche (même échec sur `f711501`). Preuves : `f42_paire_avant.txt` (1 échec),
  `f42_paire_apres.txt` (17 passés), `f42_sous_ensemble.txt`, `suite_finale_f42.txt` (2 038 passés,
  2 échecs de référence).
- Rien n'a été vu dans le studio ni dans un vrai worker (aucune exécution lancée, aucun appel
  Anthropic) : la carte en pause n'a pas été vue à l'écran.

**Effet attendu (suite)** :

- **Qualité** : Lucas reçoit ses 362 critères et Aisha ses 18 règles avec leur formule ; au plafond
  Opus, le client décide avant que l'appel ne parte, au lieu de découvrir un repli déjà fait.
- **Coût** : B bis ajoute ≈ 51 000 jetons d'entrée Sonnet par SDS (≈ 0,15 $) par rapport à la nuit.
  Les deux experts restent plus petits qu'avant tout correctif. Le lot E ne fait aucun appel de plus ;
  une pause occupe une place ARQ (`max_jobs = 10`) jusqu'à 30 min.

Ce qui suit (« Fait », « Pas fait », « Ce que Sam doit décider ») est le rapport de la nuit,
conservé tel quel. Les décisions 1, 4, 5 et 6 sont tranchées depuis (mission de suite) ; la 6 ne
demande rien : **pas de marqueur d'invalidation**, on passe par l'agent correspondant.

### Rapport de la nuit

### Fait

| Lot | Commit | Preuve en une ligne |
|---|---|---|
| A — livrables d'Aisha / Jordan analysés, 12.7 / 12.8 demandées | `3c7357f` | 10 tests rouges puis 13 verts ; réponses réelles de 196 : Aisha et Elena lues, Jordan et Lucas (coupées) refusées avec la cause |
| B — un extrait par expert, aucune liste coupée | `5e8fb66` | sur la doublure 196 : tous les manques reproduits avant, plus aucun après (57 et 95 UC) ; entrées −27 % (Jordan, Aisha), −4 % (Lucas), Elena identique à l'octet ; mutations 6/6 |
| C — Elena dans son délai, annulation effective, échec visible | `8ac5c86` | faux agent lent : 17 appels sur 20 après le délai avant, **0** après ; Elena sur 198 prévue 49 → 22 min (enveloppe 3 600 s) ; échec dit dans le fil, la couverture et la section du SDS ; mutations 10/10 |
| D — fiche projet en vigueur, greenfield, artefacts en vigueur | `41ef808` | fiche modifiée par une autre session entre deux agents : le second voit la nouvelle valeur ; SDS section 1 = colonne, section 5 greenfield « pas d'org existante » (contrôle : projet existant inchangé) ; 7 rouges puis 8 verts ; mutations 10/11 (1 équivalent attendu) |

### Pas fait / en cours

- **E — pause du consentement Opus : non codé**, choix fait seul et motivé. La pause doit traverser
  quatre délais imbriqués et deux paramètres sont à toi. L'analyse et le plan précis sont dans la
  section E.

### Ce que Sam doit décider

1. **Accès en lecture à `dh_ui_db`** : refusé deux fois à cette session par le contrôle de
   permissions (lecture du `.env` du studio). Je ne l'ai pas contourné. Conséquence : aucune mesure
   n'a été faite sur l'exécution 198. Les mesures hors ligne sont faites sur l'exécution **196**, dont une
   extraction réelle est dans le dépôt (`backend/tests/fixtures/f1_exec196.json.gz`). Il faudra soit
   m'accorder la lecture, soit relancer les scripts de `preuves-correctifs-vauclerc/` sur 198.
2. **Prompt de Jordan** : j'ai ajouté deux clés obligatoires (`testing_strategy`, `release_schedule`).
   Coût attendu : environ 1 000 à 2 000 jetons de sortie de plus par appel de Jordan (estimation, non
   mesurée), soit 0,01 à 0,02 $ sur Sonnet.

3. **Lots d'Elena en parallèle, 3 à la fois** (`DH_ELENA_LOTS_CONCURRENCE`, 1 redonne la série). Avec
   les trois autres experts, cela fait jusqu'à 6 appels Sonnet simultanés en phase 4. Si le fournisseur
   limite le débit, baisser la valeur : aucun code à toucher.
4. **20 tests de la suite échouent depuis le commit de config `4f8f544`** (WBS sur Sonnet, plafonds
   relevés, décisions du 07/12). Ce sont `test_g2_routage_par_tache` (18), `test_wbs_passes::plafond`
   et `test_fusion_atelier_studio::délai de transport`. Ils encodent l'ancienne décision (WBS sur
   Bolt). Je n'y ai pas touché : c'est à toi de dire si la décision du 07/12 est durable (alors les
   tests suivent) ou temporaire.
5. **Lot E, avant le code** : la durée d'attente et de relance (je propose 15 min + 15 min), ce
   qu'est une relance (fil seul, ou aussi un e-mail), et si l'exécution doit afficher un statut
   « en attente du client » (machine à états) ou seulement l'appel en pause.
6. **Lot D, invalidation explicite** : le schéma `agent_deliverables` n'a aucun marqueur « invalidé ».
   La règle `version_en_vigueur` fait foi. *(Tranché le 08/12 par Sam : pas de marqueur ; une
   conception se corrige en passant par l'agent correspondant. Plus rien à faire.)*

### Effet attendu

- **Qualité** : l'erreur bloquante « sections 12.7 / 12.8 vides » de la porte (1257) a une cause
  corrigée : le prompt ne demandait pas ces clés. Ce n'est pas vérifié sur un vrai appel (aucun appel
  Anthropic cette nuit).
- **Qualité, lot B** : les entrées que Lucas, Jordan et Aisha déclaraient manquantes leur sont données en
  entier : 95/95 UC, critères d'acceptation, toutes les tâches du WBS (résumé par phase), écarts,
  effectifs, champs et règles de validation, volumes, règles de reprise. C'est mesuré hors ligne sur la
  doublure 196, pas sur 198.
- **Qualité, lot C** : l'erreur bloquante « stratégie de test vide » (scène XI) avait pour cause
  le délai d'Elena. Son enveloppe passe de 1 200 à 3 600 s, pour une durée prévue de 22 min sur 198.
  Si un expert échoue quand même, le SDS le dit dans la section concernée et le fil prévient : la
  porte ne découvre plus un vide muet.
- **Coût** : A est neutre, hors les quelques jetons de Jordan ci-dessus. B réduit l'entrée par appel
  d'environ 23 000 jetons pour Jordan, 32 000 pour Aisha et 4 000 pour Lucas (estimation sur 196).
  À l'échelle de 198 (×1,3 environ), c'est ≈ 75 000 jetons d'entrée Sonnet par SDS, soit **≈ 0,15 $**
  (le double si les experts passent deux fois). C'est faible : le coût de 198 vient surtout des sorties
  d'Elena et d'Emma (voir la mission).
  C supprime les appels après annulation : sur 198, 6 lots d'Elena (4 à 9) à ≈ 0,6 $, soit
  **≈ 3,6 $ évités** (chiffre de la mission, non remesuré). Il évite aussi le second passage des
  experts quand le premier échouait au délai. Le parallèle ne change pas le nombre d'appels.
- **Qualité, lot D** : une demande de changement acceptée en cours d'exécution est vue par chaque agent
  suivant et par le SDS (ligne produit). Une section 5 greenfield ne décrit plus une org inexistante.
  **Coût** : ≈ 290 jetons d'entrée par appel d'agent (fiche complète), soit ≈ 0,06 $ pour 100 appels
  sur Sonnet (estimation).

---

## Mesure de référence

- Suite complète, sur une copie figée de `f711501` (`/tmp/ref-f711501`), exécutée au début de la
  nuit : **1 928 passés, 23 échecs**, 57 ignorés, 7 xfail, en 25 min
  (`preuves-correctifs-vauclerc/reference_pytest_f711501.txt`).
- Ce n'est pas le « 2 échecs » des rapports précédents (règle 4). Les 23 échecs :
  - 18 dans `test_g2_routage_par_tache`, 1 dans `test_wbs_passes::test_plafond_de_sortie_lu_dans_la_config`,
    1 dans `test_fusion_atelier_studio::test_delai_de_transport_suit_le_routage_par_tache`.
    Ils suivent le commit de config `4f8f544` : WBS routé sur Sonnet, plafond du lot relevé à 128 000.
    Les assertions attendent encore `gpu_nemotron/nemotron` et 64 000 (sorties lues dans le fichier).
  - 2 dans `test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage` (déjà connus, environnement).
  - 1 dans `test_vague1_b_bill01_reservation_atomique::test_n_debits_simultanes…` (concurrence ; non
    analysé).

## Lot A — livrables d'Aisha et de Jordan

### Constat remesuré

- **Lu, dans le code** : `salesforce_devops.py` et `salesforce_data_migration.py` rangeaient
  `{"raw_markdown": content}` ; `salesforce_trainer.py` analysait, mais un échec devenait
  `{"raw_content", "parse_error": True}`, sans erreur.
- **Hypothèse de la mission infirmée** : le rangement brut n'est **pas** la cause du vide de 12.7 / 12.8.
  - `tools/lib/collect_sds.collect_devops` relisait déjà `raw_markdown` avec un parser tolérant ; les
    sections 12.1 à 12.6 se remplissaient d'ailleurs.
  - Le gabarit `docs/sds/templates/partials/cicd_deployment.html.j2` lit `devops.testing_strategy`
    (12.7) et `devops.release_schedule` (12.8).
  - Le prompt `backend/prompts/agents/jordan_devops.yaml` (mode `spec`) ne demandait **aucune** de ces
    deux clés. Le gabarit date d'avril (`e62a1c6`), il a été écrit sur une sortie qui les contenait
    spontanément.
  - **Non vérifié sur 1255** : je n'ai pas pu relire le livrable (accès refusé, voir plus haut).
    C'est une déduction appuyée sur le code, pas un constat sur 198.
- **Exécuté, sur la base de test** : avec un livrable de Jordan déjà analysé (forme nouvelle), l'ancien
  collecteur rendait 12.7 **vide** (`<tbody>\n</tbody>`, dans `a_tests_rouges.txt`). Changer les agents
  sans changer les collecteurs aurait vidé les sections 9 et 12.

### Correctif (`3c7357f`)

- `backend/app/services/sortie_json.py` : `lire_sortie_json(contenu, agent)`.
  - Prend l'objet du premier `{` au dernier `}`. Il ne découpe pas aux balises ``` : une valeur peut en
    contenir.
  - Ne tente que des réparations sans perte : virgules finales, échappements invalides.
  - Un JSON coupé n'est **pas refermé** : il lève `SortieIllisibleError`, qui nomme l'agent et la cause.
- Aisha, Jordan et Lucas l'emploient. Un échec donne `success: False` avec la cause, puis
  l'orchestrateur trace `expert_failed` (sa visibilité est renforcée au lot C).
- `tools/lib/collect_sds.py` : `_contenu_expert` lit les deux formes, l'objet analysé et l'ancien
  `raw_markdown`. Elena garde la forme ancienne : hors périmètre, aucune régression.
- `jordan_devops.yaml` : `testing_strategy` (unitaires, intégration, recette) et `release_schedule`
  (cadence, fenêtre, phases de MEP alignées sur le WBS, correctifs urgents) ajoutés au schéma, avec une
  règle « toutes les clés sont obligatoires ».

### Preuves exécutées

- Tests rouges d'abord : `tests/test_vauclerc_a_sorties_json.py`, **10 échecs, 3 passés** avant le
  correctif (`preuves-correctifs-vauclerc/a_tests_rouges.txt`).
  - Les 3 tests déjà verts étaient attendus : Lucas analysait déjà un JSON lisible, et l'ancien
    `raw_markdown` se rendait déjà.
- Après le correctif : **13 passés**.
  - Les assertions portent sur le contenu rendu dans `sub-12-7` / `sub-12-8`, avec une marque, et pas
    sur la seule présence du titre.
- Contrôles négatifs :
  - un JSON nu est accepté ;
  - un ancien livrable `raw_markdown` est encore rendu en 12.7 ;
  - un JSON tronqué est refusé.
- Réponses réelles de 196 (`a_lecture_livrables_196.py` → `.txt`) :
  - Aisha (1226) : analysée, 10 clés ;
  - Elena (1228) : analysée, 9 clés ;
  - Jordan (1229) et Lucas (1227) : **refusées avec la cause** (`Expecting ',' delimiter`, ligne 196
    / 446). Ce sont les deux réponses coupées à 16 000 jetons sur 196, déjà connues (F1.1).
- Suites voisines (SDS, agents, F1, G3, retour client, reprise) : **251 passés, 0 échec**.

### Non vérifié

- Que Jordan remplisse effectivement les deux nouvelles clés : aucun appel réel cette nuit.

## Lot B — entrées des experts

### Constat remesuré (hors ligne, doublure 196)

- **Données.** 198 étant illisible pour cette session, j'ai pris :
  - l'exécution 196 réelle (conception révisée 1222, 57 UC, 82 écarts) ;
  - le WBS du rejeu de 196 sur Bolt au format actuel, « par destinataire », **345 tâches** (198 en
    a 356).
  - Script : `preuves-correctifs-vauclerc/donnees_196.py`. Une variante agrandie à 95 UC, en dupliquant
    des UC, sert aux contrôles de non-coupure.
- **Méthode.** `b_mesure_entrees.py` exécute les **vrais agents** avec un faux `_call_llm` qui capture
  le prompt, puis cherche chaque élément attendu.
  - L'oracle a été écrit avant le correctif.
  - Les jetons sont estimés à car. / 2,3 (ratio des journaux de 196, F1.2) : il n'y a pas de tokenizer
    local, et aucun appel n'a été fait.
- **Avant** (`b_mesure_avant.txt`), les manques de 198 se retrouvent sur 196 :
  - **Lucas** : WBS coupé après TASK-168 (177 tâches sur 345 absentes ; sur 198 la coupe tombait après
    TASK-158) ; 82 écarts sur 82 absents ; 208 critères d'acceptation sur 208 absents ; 14 de ses 15
    tâches absentes ; effectifs absents. À 95 UC, 6 UC manquent en plus (coupe à 80 000 car.).
  - **Jordan** : 49 champs absents (les champs des objets standard ; modèle de données résumé aux noms)
    et 1 règle de validation.
  - **Aisha** : volumes par objet et 7 règles de reprise sur 7 absents (jamais transmis par
    l'orchestrateur).
- **Taille avant** (prompt complet) :
  - Jordan : 198 550 car. ≈ 86 300 jetons (198 : 112 k mesurés par Claude) ;
  - Aisha : 275 152 ≈ 119 600 (198 : 160 k) ;
  - Lucas : 201 176 ≈ 87 500 (198 : 115 k) ;
  - Elena, socle : 354 257 ≈ 154 000 (198 : 197 k).
  - Rapport 198 / 196 ≈ 1,3, constant d'un expert à l'autre.

### Correctif (`5e8fb66`)

`backend/app/services/extraits_experts.py`, une règle écrite par sujet :

- **Commun.** Le WBS est transmis **entier en résumé par phase** : identifiants de toutes les tâches,
  effort, agents, plus les jalons et les effectifs (`resource_allocation`). Les tâches de l'expert sont
  en détail. Avant, chaque expert recevait les 345 tâches avec 5 ou 6 champs : c'était le plus gros
  poste de son entrée.
- **Jordan** : inventaire des métadonnées. Chaque objet avec **tous ses champs** (`api_name:type`), ses
  types d'enregistrement et ses règles de validation ; chaque flow, trigger, classe, règle de
  validation, composant et élément de sécurité, par nom. Il reçoit aussi le chemin critique.
- **Aisha** : modèle de données entier, intégrations, volumes (`data_volume_estimates` de la synthèse
  d'Emma), `migration_considerations` et `risk_areas` de l'analyse d'écarts.
- **Lucas** : sécurité, composants, rapports et files en entier ; tous les UC avec acteur et **critères
  d'acceptation** ; tous les écarts ; volumes et effectifs.
  - Choix : le scénario principal (`main_flow`) cède sa place aux critères d'acceptation, comme le
    demande la mission, à taille égale.
  - Une section « Gaps » est ajoutée au gabarit `lucas_trainer.yaml`.
- **Jamais de coupe.** Au-delà de la limite, l'extrait passe en **résumé déclaré** (`[INPUT REDUCED …]`,
  une ligne par élément). S'il dépasse encore, il part entier avec un avertissement dans le journal.
- **Branchements.**
  - L'orchestrateur ajoute `complements_contexte(...)` au contexte commun.
  - `entree_bornee.pour_expert` délègue pour Jordan et Aisha.
  - Le chemin `sds_strategy` de Lucas n'appelle plus `borner`.
- **Elena** n'est pas touchée : l'empreinte de son socle et de ses lots est identique avant et après.

### Preuves exécutées

- **Tests rouges** : `tests/test_vauclerc_b_extraits_experts.py`, **11 échecs** avant
  (`b_tests_rouges.txt`).
  - Les 11 tests déjà verts avant le correctif sont des garde-fous, pas des preuves : taille ≤ avant,
    empreinte d'Elena, contrôle négatif. Ils étaient verts par construction.
- **Après** : **22 passés**.
  - Aucun manque, pour les trois experts, à 57 et à 95 UC.
  - Taille ≤ avant.
  - Elena identique.
  - Contrôle négatif : la même entrée coupée en son milieu fait apparaître des manques.
  - À une limite artificielle de 50 000 car., chaque UC, chaque tâche et chaque écart restent nommés,
    et la réduction est déclarée.
- **Mutations 6/6 détectées** (`b_mutations.txt`) :
  - dernière tâche de chaque phase retirée ;
  - critères d'acceptation retirés ;
  - champs retirés de l'inventaire ;
  - volumes non transmis ;
  - coupe au lieu du résumé ;
  - écarts de Lucas non rendus.
- **Après** (`b_mesure_apres.txt`), à 57 UC :
  - Jordan : 145 399 car. ≈ 63 200 jetons (**−27 %**) ;
  - Aisha : 201 286 ≈ 87 500 (**−27 %**) ;
  - Lucas : 192 587 ≈ 83 700 (**−4 %**) ;
  - Elena : inchangée.
  - À 95 UC : Jordan −26 %, Aisha −25 %, Lucas −3 %.
- `test_f1_2_entrees_declarees.py` a été mis à jour : il exigeait l'ancienne entrée de Jordan et
  d'Aisha. Suites voisines : 196 passés.
  - Le seul échec, `test_fusion_atelier_studio::test_delai_de_transport_suit_le_routage_par_tache`,
    **échoue aussi sur la référence `f711501`** (exécuté) : il est antérieur à cette mission.

### Choix et limites

- Jordan ne reçoit plus les dépendances des tâches des autres agents, seulement les siennes, plus les
  phases et le chemin critique. Je l'ai jugé suffisant pour une séquence de déploiement par phase. À
  surveiller au prochain SDS.
- **Non vérifié sur 198**, ni sur un vrai appel : je ne sais pas si les experts cessent de déclarer des
  `missing_inputs`. Les éléments qu'ils déclaraient manquants sur 198 sont reconstitués d'après la
  mission, pas relus en base.
- **Piste de coût non prise (Elena, à décider)** : le socle d'Elena reçoit lui aussi les 345 tâches du
  WBS avec leurs critères de validation (≈ 154 000 jetons sur 196, 197 000 sur 198). Le même résumé par
  phase le réduirait fortement. La mission demandait « sans régression » pour Elena : je n'y ai pas
  touché.

## Lot C — Elena, annulation, visibilité

### Constat remesuré

- **Hypothèse de la mission confirmée par exécution** : `asyncio.wait_for(asyncio.to_thread(agent.run))`
  n'arrête pas le thread.
  - Test : un faux agent fait 20 appels LLM espacés de 50 ms, avec une enveloppe de 0,2 s.
  - Avant le correctif, **17 appels sur 20 sont émis après le délai**, et 18 après l'annulation du job
    (`c_tests_rouges.txt`).
- `_delai_enveloppe` donnait 1 200 s à tous les experts, quel que soit le nombre de lots d'Elena (lu).
- `render_expert_coverage` écrivait « intervenu » pour tout expert retenu, même en échec (lu, puis
  vérifié par le test fonctionnel de la phase 4).

### Correctif (`8ac5c86`)

- **Annulation** (`backend/app/services/annulation.py`).
  - Un jeton par appel d'agent, posé dans une ContextVar avant `to_thread` : le contexte est copié dans
    le thread, comme le propriétaire des crédits et le registre des troncatures.
  - Il est annulé au délai, à l'annulation du job et à la sortie.
  - `LLMRouterService.complete`, la barrière par où passent tous les appels, refuse tout nouvel appel
    d'un agent annulé (`AppelAnnuleError`).
  - Limite : un appel déjà parti se termine ; aucun autre ne part.
- **Délai d'Elena : choix de lots en parallèle sous un plafond**, avec une enveloppe proportionnelle.
  - Motif : en série, 198 prendrait environ 49 min, plus que l'enveloppe et proche de celle du job SDS
    (2 h pour tout le pipeline). À 3 lots à la fois, environ 22 min, pour le même coût (mêmes appels).
  - Plafond : `DH_ELENA_LOTS_CONCURRENCE` (défaut 3, valeur illisible refusée).
  - Enveloppe : (1 socle + ⌈lots / plafond⌉ vagues + 1 complément) × 600 s, où 600 s = 2 × la plus
    longue durée de lot mesurée. Sur 198 : 3 600 s ; elle reste sous la borne du job (7 200 s).
  - Chaque lot tourne dans une copie du contexte : crédits, troncatures et annulation le suivent.
  - Après un premier échec (troncature, lot illisible deux fois, annulation), **aucun lot en attente ne
    démarre**, comme pour la phase 4 (F1.1).
- **Visibilité d'un expert en échec** :
  - **Fil** : un message dans le fil de Sophie et dans celui de l'expert (rôle `alerte_execution` ; le
    studio rend tout rôle autre que `user`). Il nomme la cause et la section N.
  - **Statut** : `executions.degraded` (`expert_failed`), déjà exposé par l'API, et le statut d'agent
    `failed`, inchangés. Il n'y a pas de nouveau statut d'exécution : cela demanderait une migration de
    l'enum, jugée hors de proportion.
  - **SDS** :
    - la couverture dit « **en échec** (cause) — section N non produite » ;
    - les sections 9 à 12 affichent « Section non produite : cause », ou « aucun livrable » sans cause
      connue ;
    - si le contenu vient d'un passage précédent, elles affichent « le dernier passage a échoué ».
    - Les textes sont traduits (catalogue GL-12).

### Preuves exécutées

- `tests/test_vauclerc_c_experts.py` : rouges avant (`c_tests_rouges.txt`), **13 passés** après.
- Contrôles négatifs :
  - un agent dans son délai fait ses 20 appels ;
  - sans échec, aucune mention dans la section 11 ;
  - plafond 1 → un seul appel à la fois.
- `test_g3_elena_decoupe` : les 2 tests qui comptent les appels dans l'ordre (appel 2 = lot 1, appel 3
  = sa reprise) passent maintenant en série explicite (`DH_ELENA_LOTS_CONCURRENCE=1`). Un test parallèle
  équivalent a été ajouté : un lot tronqué empêche les lots en attente.
- Mutations (`c_mutations.txt`) : **10/10 détectées**.
  - 2 mutants équivalents attendus ne le sont pas : retirer l'annulation du `finally` seule, ou de la
    branche délai seule. L'autre branche annule aussi. Retirer **toutes** les annulations est détecté.
  - Le test parallèle « lot tronqué » a été écrit après le code : la mutation qui retire le drapeau
    d'arrêt le fait échouer, il discrimine donc bien.
- Durée prévue sur 198 (`c_duree_elena_198.py` → `.txt`), mesurée sur le vrai agent avec des appels
  simulés, socle 283 s et lots 265 s, divisés par 100 :
  - **2 935 s (49 min) en série** ;
  - **1 344 s (22 min) à 3 lots** ;
  - 11 appels dans les deux cas.
- Suites voisines (routeur, crédits, consentement, phase 4, reprise, SDS, F1, G3, G7) : **259 passés**.

### Non vérifié

- Le débit réel de Sonnet avec 6 appels simultanés : aucun appel cette nuit.
- L'affichage du message `alerte_execution` dans le studio : lu dans `frontend/src/studio/donnees.ts`
  (tout rôle autre que `user` est rendu comme un message de l'agent), pas vu à l'écran.

---

## Lot D — fiche projet en vigueur, existant greenfield, artefacts en vigueur

### Constat (lu, puis reproduit par les tests rouges)

- La ligne « Produit Salesforce : Service Cloud » de la section 1 vient du **texte**
  `projects.business_requirements`, écrit une fois à la création par l'assistant (bloc « Contexte »)
  et jamais remis à jour. La colonne `projects.salesforce_product`, que modifie une demande de
  changement, n'était lue ni par le SDS (`collect_execution_metadata` ne la sélectionnait pas) ni de
  façon garantie par les agents.
- Section 5 : aucune branche greenfield. Le gabarit annonce « Marcus a examiné l'org existante » et
  affiche l'`organization` de la référence standard (« Developer Edition »).
- `_load_existing_artifacts` : aucun `ORDER BY`. Un type contenant `solution_design`, y compris
  `…_patch_…`, devient ARCHITECTURE. **Mesuré** : sur une petite table, PostgreSQL choisit un
  parcours d'index et la mise à jour HOT garde l'ordre d'insertion, donc le défaut d'ordre ne se voit
  pas toujours. En parcours séquentiel, la ligne ancienne mise à jour l'emporte sur la plus récente.

### Choix (décision de Sam du 07/12 : « chaque agent le lit en démarrant »)

**Relire à chaque appel d'agent** plutôt qu'invalider un cache. L'orchestrateur n'a aucun cache de la
fiche à invalider : le seul « cache » est l'objet `Project` de la session SQLAlchemy, qui peut être
périmé. Une lecture de colonnes coûte une requête par appel d'agent, négligeable devant un appel LLM.

### Correctif (`41ef808`)

- `app/services/fiche_projet.py` :
  - `lire()` fait un SELECT de colonnes, hors cache de session. Un projet introuvable lève une
    erreur : rien n'est deviné.
  - `bloc_prompt()` produit le bloc « PROJECT SHEET IN FORCE » : la fiche prévaut sur le brief
    initial. En greenfield, il précise « there is NO existing Salesforce org ».
- Orchestrateur `_run_agent_interne` : le bloc est placé **en tête** de `retour_client`, à chaque
  appel. Une fiche illisible laisse l'agent tourner, mais la dégradation `fiche_projet_illisible` est
  tracée (journal ERREUR et exécution, règle 6).
- SDS :
  - `collect_execution_metadata` lit `salesforce_product` et `project_type`.
  - La ligne « Produit Salesforce : » du brief est remplacée par la colonne. Elle est retirée si la
    colonne est vide.
  - En greenfield, la section 5 dit « Pas d'org Salesforce existante : il s'agit d'un projet
    greenfield ». Elle donne une table « Org cible » : l'édition vient de la ligne « Édition
    Salesforce : » du brief, le produit de la fiche. La 5.2 devient « Objets standard de base ».
    Un projet existant garde l'ancien rendu.
- `_load_existing_artifacts` :
  - tri `ORDER BY id` ;
  - les types `_patch_` sont ignorés ;
  - conception, couverture et WBS viennent **uniquement** de `version_en_vigueur`, déjà appliquée en
    fin de fonction.
- **« Types invalidés exclus »** (mission) : le schéma `agent_deliverables` n'a **aucun marqueur
  d'invalidation** (colonnes lues dans `app/models/agent_deliverable.py`). La conception en vigueur
  est donc décidée par la règle unique `version_en_vigueur`, que la boucle ne court-circuite plus. Si
  une invalidation explicite est voulue, il faut une colonne ou un type dédié : c'est une décision de
  schéma, non prise cette nuit. *(08/12, Sam : pas de marqueur, on passe par l'agent
  correspondant ; cette piste est close.)*

### Preuves exécutées

- `tests/test_vauclerc_d_fiche_projet.py`, 8 tests. Rejoués sur le code d'avant (`2ef12ae`, worktree
  jetable) : **7 échecs, 1 contrôle vert** (`d_tests_rouges_v2.txt`). Après le correctif : **8 passés**.
  - La fiche est modifiée par une **autre session** entre deux `_run_agent` : le second agent voit
    « Manufacturing Cloud » et plus « Service Cloud », ainsi que la mention greenfield.
  - Contrôle : l'objet de session est bien périmé, et `lire()` voit pourtant la nouvelle valeur.
  - Section 1 du SDS (doublure 196) : « Produit Salesforce : Manufacturing Cloud », et la ligne du
    brief a disparu. Contrôle : « Secteur : Agentforce » reste.
  - Greenfield : section 5 avec « Pas d'org Salesforce existante », « Enterprise Edition » et
    « Manufacturing Cloud », sans `<th>Developer Edition</th>`. **Contrôle négatif** : un projet
    existant garde la table et « Developer Edition ».
  - Un patch de conception n'est jamais ARCHITECTURE. Un patch de gap ne remplace pas l'analyse des
    écarts.
  - Le plus récent l'emporte, même après une mise à jour de l'ancienne ligne (parcours séquentiel
    forcé, `SET LOCAL`).
- Trois de ces tests ont été corrigés après leur premier passage rouge (`d_tests_rouges.txt`, 6/7
  rouges). Ce sont des défauts de mes propres tests, dits ici :
  - (a) la prose du client dans 196 cite « Service Cloud ». Elle n'est pas réécrite (voir plus bas) :
    l'assertion porte sur la ligne structurée ;
  - (b) le brief contenait déjà « Édition : Unlimited ». Le test remplace cette ligne au lieu d'en
    ajouter une seconde ;
  - (c) le test d'ordre **passait avant le correctif**. Il force maintenant le parcours séquentiel et
    échoue bien sur l'ancien code.
- Mutations (`d_mutations.txt`) : **10/11 détectées**. La mutation non détectée remet la conception
  dans la boucle seule : c'est un mutant équivalent, car `version_en_vigueur` réécrit ARCHITECTURE
  juste après. Retirer à la fois ce filtre et celui des patchs est détecté. Le test « patch de gap » a
  été ajouté après une première série où la mutation « patch accepté » n'était pas détectée. Il
  échoue sur l'ancien code.
- Deux tests existants ajustés (régressions causées par ce lot, trouvées par les suites voisines) :
  - `test_f5_gl12` : sa fausse ligne SQL ne contenait pas les nouvelles colonnes ;
  - `test_f1_4::sans_fait_etabli` : l'invariant « aucun `retour_client` » devient « le bloc contient
    exactement la fiche ». C'est voulu (décision de Sam).
- Suites voisines (F1.3, F1.4, F4.2, savoir-faire, coffre, UI lot B, vagues 2 et 3, GL-12, SDS,
  Vauclerc, version en vigueur, registre) : **711 passés, 0 échec** (après les deux ajustements ; premier passage 708 / 2).

### Effet attendu

- **Qualité** : une demande de changement acceptée en cours d'exécution est vue par chaque agent
  suivant, et par la rédaction du SDS (section 1). Une section 5 greenfield ne décrit plus une org
  inexistante comme celle du client.
- **Coût** : le bloc fait environ 660 caractères, soit **≈ 290 jetons** pour une fiche complète en
  greenfield (estimation à 2,3 caractères par jeton). Il est ajouté une fois par appel d'agent, et
  plus si l'agent le répète dans chacun de ses appels LLM. Ordre de grandeur pour 100 appels :
  29 000 jetons d'entrée, **≈ 0,06 $ sur Sonnet**. Non mesuré sur 198.

### Non fait / limites

- La **prose libre** du brief et de la description (« gérer tout le support dans Service Cloud »)
  n'est pas réécrite : ce sont les mots du client. Seule la ligne structurée l'est. Les agents
  reçoivent la consigne que la fiche prévaut.
- Le « Secteur : Autre » vu en 198 vient aussi du brief. Il n'y a pas de colonne secteur à jour
  pour le corriger (`grep -iE "sector|industry|edition"` sur `app/models/project.py` : aucune colonne).
- L'édition cible vient du brief, pas d'une colonne : il n'y en a pas non plus. Si l'édition change
  par demande de changement, le SDS ne le verra pas.

---

## Lot E — pause réelle sur le consentement Opus : analyse et plan (pas de code)

**Décision prise seule : pas de code cette nuit.** La mission autorise ce choix (« sans code à moitié
fait »). Deux raisons, détaillées plus bas :

- une pause qui tient doit traverser **quatre délais imbriqués**, dont deux que j'ai moi-même posés
  ou modifiés au lot C ;
- deux paramètres relèvent de Sam : la durée d'attente, et ce qu'est une « relance ».

Le code ci-dessous a été lu, pas exécuté.

### Où le repli se décide aujourd'hui (lu)

`LLMRouterService._appliquer_consentement_opus` (`llm_router_service.py`, vers la ligne 1573) :

1. `verifier_pour_appel` répond `plafond`, c'est-à-dire « consommés + estimation de l'appel > accepté
   + suppléments du fil ».
2. Le routeur choisit aussitôt `repli_sans_consentement`, pose la marque `degraded`
   (`opus_repli_sonnet`) et rend `avis_repli`.

La carte du fil (`studio_consentement.lire_consommation`) s'allume à 80 % ou au plafond, et propose
`2 × crédits par appel`. Ces crédits par appel sont ceux de l'écran de lancement, divisés par
`APPELS_MARCUS_MAX`. Rien ne relie ce montant à l'estimation de l'appel **suivant réel**. Le module
le dit lui-même : « la mise en pause … préparée et décrite, non branchée ».

### Les quatre délais qu'une pause doit traverser (lus)

| Couche | Valeur | Effet d'une pause de N minutes |
|---|---|---|
| Enveloppe d'agent `_delai_enveloppe` (orchestrateur) | 600 à 3 600 s, et Elena ≥ 1 200 s (lot C) | délai dépassé → le jeton d'annulation du lot C est annulé → l'appel en pause est refusé (`AppelAnnuleError`) → l'agent échoue |
| `complete_sync` (appel depuis une boucle active) | `2 × délai du fournisseur le plus lent + 60`, soit ≥ 1 260 s | `future.result(timeout)` coupe l'attente |
| Job ARQ `delai_tache("sds")` | 7 200 s en cloud | tout le SDS, pause comprise, doit tenir dedans |
| Lots d'Elena en parallèle (lot C) | 3 threads | un lot en pause bloque un fil du pool ; les autres continuent sur Opus tant qu'ils tiennent dans le plafond, d'où le mélange de modèles constaté |

### Plan précis (≈ une demi-journée avec ses preuves)

1. **Module `app/services/pause_opus.py`** :
   - `attendre_decision(db_factory, execution_id, user_id, besoin, delai_s, relance_s)` ;
   - la fonction note l'id du dernier complément, puis interroge `opus_consent_complements` toutes
     les `DH_OPUS_PAUSE_SONDAGE_S` (5 s par défaut) ;
   - à chaque tour, elle appelle `annulation.verifier()` : une exécution annulée sort de la pause ;
   - elle rend `supplement`, `bascule` ou `sans_reponse`.
2. **Routeur** : sur le code `plafond`, et **seulement si un jeton d'annulation est posé** (c'est-à-dire
   dans un agent lancé par l'orchestrateur, jamais dans la boucle du serveur), appeler la pause avant
   le repli :
   - réponse `supplement` → revérifier, puis servir Opus ;
   - réponse `bascule` → repli actuel, avec le motif du client ;
   - pas de réponse au délai → relance, puis nouvelle attente `relance_s` ;
   - toujours pas de réponse → repli **avec le motif « sans réponse du client »**, sur la marque
     `degraded` et dans le fil.

   Hors agent (route HTTP, chat), le comportement actuel reste, et le journal le dit.
3. **Montant proposé ≥ appel suivant** :
   - le routeur écrit la demande en cours (estimation de l'appel, plafond, consommés) dans une marque
     `pause_consentement_opus` sur l'exécution ;
   - `lire_consommation` propose `max(2 × par_appel, consommés + estimation − plafond)` ;
   - test : un appel estimé à 3 × par_appel donne une proposition qui le couvre.
4. **Enveloppe suspendue pendant la pause** : le `Jeton` du lot C gagne un compteur `en_pause_s`, et
   `_run_agent_interne` remplace `asyncio.wait_for(…, timeout)` par une boucle `asyncio.wait` dont
   l'échéance recule de la durée de pause. Même principe pour `complete_sync`, ou bien la pause
   n'est autorisée que hors boucle active (le cas des agents, qui appellent depuis leur thread).
5. **Job ARQ** : la pause totale admise est bornée par
   `delai_tache("sds") − durée déjà écoulée − marge`. Si elle ne tient pas, le repli est immédiat
   et dit, jamais une coupure muette du job.
6. **Elena en parallèle** : à la première pause, les lots non lancés attendent (même drapeau que
   l'arrêt du lot C). Sinon les autres lots passent sur Opus puis Sonnet, et le modèle est encore
   mélangé.
7. **Preuves prévues** :
   - test rouge sur l'actuel : au plafond, l'appel part sur Sonnet en moins d'une seconde ;
   - verts :
     - supplément écrit par une autre session pendant la pause → Opus servi ;
     - bascule → Sonnet, motif client ;
     - silence → relance tracée, puis Sonnet avec le motif « sans réponse » ;
     - annulation pendant la pause → aucun appel ;
     - enveloppe d'agent non dépassée par une pause plus longue qu'elle ;
     - hors agent → comportement actuel inchangé (contrôle négatif) ;
   - mutations sur chaque branche.

### Ce que Sam doit fixer avant le code

- **Durée d'attente et de relance** par défaut. Ma proposition : 15 min, puis 15 min. Une pause plus
  longue occupe une place ARQ (`max_jobs = 10`) et rapproche le job de ses 7 200 s.
- **Ce qu'est une « relance »** : un second message dans le fil seulement, ou aussi un e-mail ou une
  notification ? Le code actuel n'a qu'un canal sûr : le fil.
- **Exécution réellement en pause** (statut visible « en attente du client » dans la progression)
  ou seulement l'appel ? Le plan ci-dessus met l'appel en pause et pose une marque lisible. Un vrai
  statut toucherait la machine à états (24 états).

---

## Suite du 08/12 — B bis : Aisha et Lucas sur l'exécution 198

### Constat remesuré (règle 4)

`b_mesure_entrees.py 198` sur HEAD `a25dcd0`, avant correctif (`bbis_mesure_198_avant.txt`) :
mêmes chiffres que la mesure de Claude (`/root/workspace/dh-ui-env/mesure_b_198.txt`).

- **Aisha** : 16 règles de validation absentes sur 18 (2 noms figurent ailleurs dans le texte),
  17 formules sur 18 absentes. Cause (lue puis vérifiée) : sur 198, Marcus range ses
  `validation_rules` (18), mais aussi 9 `custom_fields` et 1 `record_types`, dans
  `architecture.automation_design`, aucune sur les objets ; l'extrait d'Aisha reçoit `data_model`
  en entier et `automation_design` en résumé structurel, qui réduit une liste de dictionnaires à
  `<18 items>` (les règles n'ont pas de clé `name`).
- **Lucas** : 362 critères d'acceptation sur 362 absents. Cause (mesurée,
  `bbis_niveaux_lucas_198.txt`) : l'extrait détaillé fait 282 487 car. (≈ 122 800 jetons), à peine
  au-dessus de sa limite (270 000) ; le seul repli était le résumé complet, qui ramène chaque UC à
  « N acceptance criteria ». Répartition de l'extrait détaillé : conception 112 504 car. (dont
  `security_model` 48 085, `ui_components` 29 214), UC 74 941 (dont critères 55 554), tâches de
  Lucas 30 576, écarts 24 784, WBS résumé 22 018.
- `volumes_utilisateurs` (« 2 agents + 1 responsable ») : propre à 196, le contrôle n'est plus fait
  que si le contexte contient la ligne (oracle modifié et dit ici).

### Choix pour Lucas (motivé, mesuré sur 198)

Trois pistes de la mission évaluées :

| Piste | Entrée de Lucas sur 198 | Retenue ? |
|---|---|---|
| Conception résumée d'abord, critères entiers (niveau intermédiaire) | 197 179 car. ≈ **85 730 jetons** | **oui**, c'est ce qui part sur 198 |
| Forme compacte : en plus, UC réduits à id, titre, acteur, critères ; écarts et tâches en une ligne | 147 282 car. ≈ 64 036 jetons | oui, en dernier recours seulement |
| Lucas découpé en lots d'UC avec assemblage | non mesuré | non : plus d'appels, un assemblage à écrire et à prouver, alors que les deux niveaux ci-dessus tiennent largement sous 117 k |

- La réduction devient **graduée** (`extraits_experts.NIVEAUX`, commun aux trois experts) : 0 tout
  en détail ; 1 la conception entière en résumé structurel, le reste en détail ; 2 en plus, UC,
  écarts et tâches de l'expert en une ligne. Le premier niveau qui tient part ; chaque réduction est
  déclarée dans les notes d'entrée (`[INPUT REDUCED — …]`) et au journal.
- Pour Lucas, le niveau 2 garde quand même `id, title, actor, acceptance_criteria` de chaque UC
  (`champs_uc_resume`) : **aucun niveau ne supprime plus un critère**.
- Ce que Lucas perd sur 198 par rapport au niveau 0 : le détail de `security_model`,
  `ui_components`, `reporting`, `queues` (il en garde les noms d'éléments). Je l'ai jugé moins
  important que les critères, qu'il réclamait. À surveiller au prochain SDS.
- Pourquoi pas « tâches des autres agents en simple décompte par phase » (piste de la mission) :
  les identifiants de toutes les tâches ne coûtent que ≈ 13 000 car. et Lucas déclarait le WBS
  coupé comme manque sur 198 ; je les ai gardés.

### Correctif Aisha

`extraits_experts.elements_hors_objets(archi)` : règles de validation, champs et types
d'enregistrement rangés **hors de `data_model`**, dans toute section de la conception, transmis en
détail (formule, message, type, description) sous `model_elements_outside_objects`, avec une note
d'entrée qui les compte. Jordan les avait déjà par nom et objet dans son inventaire (inchangé).

### Preuves exécutées

- **Oracle étendu avant le correctif** (`b_mesure_entrees.py`) : champs de `automation_design`,
  formules des règles pour Aisha, jeu 198 (`python b_mesure_entrees.py 198`).
- **Tests rouges** (`tests/test_vauclerc_b_extraits_experts.py`, 6 tests ajoutés) : sur l'ancien
  `extraits_experts.py`, **7 échecs** (`bbis_tests_rouges_v2.txt`) : 198 Aisha et Lucas, règles en
  détail, critères au niveau le plus fort (198 et 196 agrandi), et Aisha sur 196 à 57 et 95 UC (la
  règle de `automation_design` de 196 n'avait jamais été contrôlée : l'oracle de la nuit ne
  regardait pas les formules).
  - Un de mes tests était faux au premier passage (`bbis_tests_rouges.txt`) : le contrôle de
    rattachement « critère après son UC » cherchait l'identifiant d'UC dans tout le texte, où il
    figure d'abord dans la conception. Recherche bornée à la liste des UC, rejoué sur l'ancien code :
    toujours rouge.
- **Après** : **33 passés**. Sur 198 (`bbis_mesure_198_apres.txt`) :
  - Jordan 181 810 car. ≈ 79 048 jetons (inchangé), aucun manque ;
  - Aisha 267 777 car. ≈ **116 425 jetons** (+3 630 pour les règles), aucun manque ; avant tout
    correctif : 148 357 ;
  - Lucas 197 179 car. ≈ **85 730 jetons**, aucun manque ; avant tout correctif : 116 603 ; après le
    lot B de la nuit : 38 433 (mais sans critères) ;
  - Elena : empreinte `beb8a4095705614f`, identique.
  - `mesure_b_198.py` de Claude, rejoué : plus aucune ligne `MANQUE`.
- **Contrôles négatifs** conservés et étendus à 198 : l'entrée coupée en son milieu fait apparaître
  des manques (3 experts) ; sur 198 Lucas n'est réduit qu'au niveau 1 (écarts détaillés présents).
- **Mutations 12/12 détectées** (`bbis_mutations.txt`, les 6 de la nuit plus 6) : règles hors objets
  non transmises, champs non cherchés, noms seuls au lieu du détail, critères résumés au niveau 2,
  pas de niveau intermédiaire, niveau intermédiaire qui ne résume pas la conception. La mutation
  « champs non cherchés » n'était pas détectée au premier passage (leurs noms figurent dans les
  `sf_fields` des UC) : le test vérifie maintenant leur description.
- **Suites voisines** (18 fichiers qui touchent extraits, agents experts, entrée bornée) :
  **271 passés, 3 échecs**, tous dans la référence : 2 `test_f1_5` (environnement), 1
  `test_fusion_atelier_studio` (§ 0.2, traité au lot suivant) (`bbis_suites_voisines.txt`).

### Effet attendu

- **Qualité** : Lucas reçoit les 362 critères d'acceptation et Aisha les 18 règles avec leur
  formule. Non vérifié sur un vrai appel (aucun appel Anthropic).
- **Coût** : par rapport à la nuit, +47 300 jetons d'entrée pour Lucas et +3 600 pour Aisha par
  passage, soit ≈ 51 000 jetons Sonnet ≈ **0,15 $ par SDS** (3 $/M, estimation à 2,3 car./jeton).
  Par rapport à avant tout correctif, les deux restent plus petits (Lucas −31 000, Aisha −32 000
  jetons).

## Suite du 08/12 — alignement des 20 tests sur la décision WBS-Sonnet (§ 0.2)

Commit à part, sans code de production : tests et texte `motif` de la config.

- **Avant** (fichiers de HEAD `b5e4f5d`, rejoués, `alignement_avant.txt`) : **20 échecs**, 116 passés,
  sur `test_g2_routage_par_tache` (18), `test_wbs_passes::test_plafond_de_sortie_lu_dans_la_config`,
  `test_fusion_atelier_studio::test_delai_de_transport_suit_le_routage_par_tache`.
- **Ce qui a changé dans les assertions** (règle 2 : chaque assertion prouve encore quelque chose) :
  - les 16 cas profil × palier vérifient « routé sur le fournisseur **déclaré** dans la config »
    (lu dans `llm_routing.yaml`), et, dans le même cas, **contrôle négatif** : la règle pointée sur
    Bolt dans une config temporaire donne Bolt. Sans ce contrôle, le test passerait aussi si le
    profil servait Sonnet par hasard ;
  - `test_la_decision_durable_est_dans_la_config` : le fournisseur déclaré est Sonnet. C'est le
    seul endroit où la décision est écrite en dur ;
  - `test_sans_la_regle_le_profil_reprend_le_wbs` : règle retirée, cloud/team → Opus ;
  - débit : appel réel du routeur en cloud palier **team** (où le profil donnerait Opus) →
    transport `[Sonnet]`, pas de repli Opus ; la variante « routé ailleurs par la config → Bolt »
    est gardée en test séparé ;
  - échec sans repli : passé en profil **freemium**, dont la chaîne rejoue Sonnet sur Sonnet (le
    test le vérifie d'abord). En cloud, la chaîne est vide : le test n'aurait rien discriminé ;
  - plafond du lot : 128 000 (config) au lieu de 64 000, passes 40 000 inchangées ;
  - délai de transport du WBS : celui du fournisseur déclaré (0 pour Anthropic, « inconnu ») ;
    contrôle : règle pointée sur Bolt → 2 400 s, différent du délai du profil.
- **Après** : **139 passés** (`alignement_apres.txt`).
- **Mutations 5/5 détectées** (`alignement_mutations.txt`) : règle de tâche ignorée (20 échecs),
  tâche en échec qui suit la chaîne du profil, config remise sur Bolt, plafond remis à 64 000,
  délai de transport calculé sans la tâche.
- Le texte `motif` de `marcus/wbs` disait encore « WBS en local … un WBS sur Sonnet coûterait 4 à
  13 $ » : réécrit pour dire la décision du 08/12 (aucun code ne lit ce texte, `grep`).

## Suite du 08/12 — lot E : pause réelle sur le consentement Opus

### Choix (décision de Sam § 0.1, option non tranchée prise ici)

**L'appel est mis en pause, pas l'exécution.** Motif : c'est l'option la plus légère qui reste
visible. Un statut « en attente du client » dans la machine à états (24 états) demanderait une
migration de l'enum, des transitions depuis chaque phase où un agent peut appeler Opus et leur
retour, et toucherait la reprise ; pour une attente de 30 min au plus, bornée par le job, c'est
hors de proportion. La visibilité est assurée par deux canaux existants :

- **carte dans le fil** de Sophie (rôle `alerte_execution`, déjà rendu par le studio ;
  `context_summary.type = pause_consentement_opus`, étapes `demande`, `relance`, `sans_reponse`).
  La relance passe **par le fil seul**, comme décidé ;
- **marque sur l'exécution** : `executions.degraded`, motif `pause_consentement_opus`, avec
  `etat` (`en_attente`, `relance`, `levee`), échéance, agent, estimation de l'appel, manque, puis
  `issue`. Elle est rendue par la progression (`degraded` y est déjà exposé) et par
  `GET /api/studio/executions/{id}/consommation-opus`, qui gagne un champ `pause` et force
  l'alerte pendant la pause. La carte du studio dit alors « l'appel attend votre réponse jusqu'à
  HH:MM » et affiche l'estimation de l'appel réellement en attente.
  - Réserve : `degraded` sert aussi aux dégradations ; une pause levée par un supplément y reste
    tracée (`issue: supplement`), sans être une dégradation. Aucun code ne traite une marque
    inconnue comme bloquante (`DEGRADATIONS_BLOQUANTES` = persistance seule) ; le front ne filtre
    que `opus_repli_sonnet` (lu).

### Correctif

- `app/services/pause_opus.py` :
  - réglages `DH_OPUS_PAUSE_ATTENTE_S` (900), `DH_OPUS_PAUSE_RELANCE_S` (900),
    `DH_OPUS_PAUSE_SONDAGE_S` (5), `DH_OPUS_PAUSE_MARGE_JOB_S` (900) ; une valeur illisible est
    refusée ;
  - `attendre_decision` : écrit la marque et la carte, sonde `opus_consent_complements` (décision
    postérieure à la demande), relance dans le fil à 15 min, rend `supplement`, `bascule`,
    `sans_reponse` ou `impossible` (avec le motif) ;
  - sort aussitôt si le jeton d'agent est annulé (délai, job annulé) ou si l'exécution a une
    demande d'annulation (`cancel_requested_at`) : `AppelAnnuleError`, marque `issue: annulee` ;
  - **une pause à la fois par exécution** (verrou par exécution, dans le processus du worker) :
    un autre appel Opus de la même exécution attend la fin de la pause, puis revérifie. Le client
    n'est sollicité qu'une fois, et aucun lot ne part sur Opus pendant qu'un autre attend (point 6
    du plan de la nuit) ;
  - après une pause **sans réponse**, l'appel suivant ne repause pas (repli immédiat, même motif)
    tant que le client n'a rien répondu depuis.
- **Routeur** (`_appliquer_consentement_opus`) : au code `plafond`, dans un agent (jeton posé, hors
  thread principal), la pause avant le repli. Supplément → revérification, Opus servi ; bascule →
  repli `bascule_client` ; sans réponse → repli avec le code `sans_reponse_client` et le motif sur
  la marque `opus_repli_sonnet` et dans `avis_repli`. Hors agent : repli immédiat comme avant,
  journalisé (« plafond hors agent … repli immédiat »).
- **Supplément proposé ≥ appel suivant** : `lire_consommation` propose
  `max(2 × crédits par appel, consommés + estimation de l'appel en attente − plafond)`.
- **Les quatre délais** (tableau de la nuit) :
  - enveloppe d'agent : `annulation.attendre_agent` remplace `asyncio.wait_for` dans
    `_run_agent_interne` ; l'échéance recule du temps de pause compté par le jeton (sans pause,
    même comportement : délai → tâche annulée, `TimeoutError`) ;
  - `complete_sync` depuis une boucle active : l'attente ajoute la durée maximale de pause, et le
    contexte de l'agent est copié dans le thread du pool. **Défaut trouvé en passant** : ce
    chemin ne copiait pas le contexte (`ThreadPoolExecutor` ne le fait pas) ; le jeton du lot C,
    le propriétaire des crédits et l'exécution courante n'y étaient donc pas visibles. Je l'ai
    corrigé ici parce que la pause en dépend ; c'est un changement de comportement de ce chemin
    (les contrôles du lot C et de B1 s'y appliquent désormais) ;
  - job ARQ : les trois tâches posent leur échéance (`annulation.poser_echeance_job`, valeur de
    `delai_tache`) ; une pause qui ne tient pas avant `échéance − marge` n'est pas commencée, le
    repli est immédiat et le motif le dit. Hors ARQ, l'échéance est inconnue : la pause n'est
    bornée que par ses deux attentes, et le journal le dit ;
  - lots d'Elena en parallèle : couverts par le verrou par exécution ci-dessus.
- **Studio** : `logique/consentement.ts` lit `pause` (en pause, relancée, échéance, estimation de
  l'appel en attente) ; le texte de la carte ne dit plus « l'exécution continue en attendant ».

### Preuves exécutées

- **Tests rouges** (`tests/test_vauclerc_e_pause_opus.py`) : **15 échecs sur 15** sur le code
  d'avant (`e_tests_rouges.txt`), puis les 2 tests d'échéance du job, rouges avant leur code
  (« assert None is not None »). Le test « hors agent » était rouge par sa seule assertion de
  journal : le comportement (repli immédiat) est celui d'avant, c'est le contrôle négatif.
- **Après** : **18 passés** (`e_tests_verts.txt`), avec des délais réduits (0,8 s + 0,8 s) :
  - supplément écrit par une autre session pendant la pause → transport `[Opus]`, aucun repli ;
  - bascule → `[Sonnet]`, marque `bascule_client` ;
  - silence → durée ≥ attente + relance, fil `demande`, `relance`, `sans_reponse`, `[Sonnet]`,
    motif « sans réponse du client » sur la marque et dans `avis_repli` ;
  - appel suivant après un silence : pas de nouvelle pause ;
  - jeton annulé pendant la pause → sortie en moins de 0,5 s, aucun appel ; demande d'annulation
    de l'exécution par une autre session → sortie, aucun appel, marque `annulee` ;
  - hors agent → repli immédiat, ni carte ni marque, journalisé (contrôle négatif) ;
  - `consommation-opus` pendant la pause : `pause` renseignée, alerte, supplément qui couvre un
    appel de 2 300 crédits alors que l'ancien en proposait 2 000 (contrôle dans le test) ;
  - enveloppe : un agent en pause 0,6 s avec une enveloppe de 0,3 s n'est pas coupé ; contrôle :
    la même durée sans pause est coupée ;
  - `complete_sync` avec une attente réduite à 0,3 s ne coupe pas une pause de 1,6 s ;
  - job qui s'arrête dans 0,5 s → repli immédiat, motif « job » ;
  - deux appels simultanés au plafond → une seule demande dans le fil, les deux sur Sonnet après
    la bascule ;
  - réglages par défaut 900 / 900 ; valeurs illisibles refusées ;
  - les tâches ARQ SDS et reprise d'architecture posent l'échéance d'ARQ, sans fuite hors du job.
- **Mutations 15/15 détectées** (`e_mutations.txt`) : pas de pause au plafond ; pause permise hors
  agent ; pas de relance ; annulation du jeton non vérifiée ; demande d'annulation de l'exécution
  ignorée ; pause sans réponse oubliée ; échéance du job ignorée ; pas d'attente de la pause en
  cours ; motif « sans réponse » perdu ; supplément proposé sans l'appel en attente ; pause non
  exposée ; enveloppe sans la durée de pause ; `complete_sync` sans la pause, puis sans le contexte ;
  tâche ARQ sans échéance.
  - Premier passage interrompu (dit ici) : un test en échec laissait son thread en pause, qui
    gardait sa session ; la suppression des tables de la fixture l'attendait, et le passage restait
    bloqué jusqu'au `timeout` de 300 s. Arrêté par SIGINT (le `finally` a restauré la source,
    vérifié par `grep`), puis les tests ont reçu un ménage : jetons annulés et threads attendus
    avant la suppression des tables. Second passage complet : 15/15, sans blocage.
- **Studio** : `node --test tests/studioChat.test.ts` : le nouveau test rouge d'abord (1 échec),
  puis 27 passés ; `familleModeleG6` 5 passés. `tsc -p tsconfig.app.json` (avec le
  `node_modules` de prod en lien temporaire, retiré ensuite) : 8 erreurs, toutes dans
  `src/openui` (module `@openuidev/react-lang` absent), aucune dans les fichiers touchés.

- **Suites voisines** (61 fichiers : routeur, consentement, annulation, workers, orchestrateur,
  Elena) : **783 passés, 1 échec** (`e_suites_voisines.txt`) :
  `test_f4_2_savoir_faire::test_f42_orchestrateur_injecte_et_trace_les_lecons` (clé étrangère
  `agent_deliverables_agent_id_fkey`). Il passe seul et dans son fichier ; le **même sous-ensemble
  sans le lot E** (worktree jetable sur `22b620a`) donne le même échec, 765 passés
  (`e_suites_voisines_sans_lot_e.txt`) : il dépend de l'ordre des fichiers et préexiste au lot E.
  Cause non cherchée.

### Non vérifié

- Le comportement réel dans le worker ARQ et dans le studio (aucune exécution lancée) ; l'affichage
  de la carte en pause n'a pas été vu à l'écran.
- La pause est **par processus** : si deux workers traitaient la même exécution (ce que la
  réconciliation empêche), le verrou ne les coordonnerait pas.

## Suite complète finale (exécutée)

`docs/missions/preuves-correctifs-vauclerc/suite_finale_41ef808.txt`, sur HEAD `41ef808`, même
base de test et même commande que la référence :

| | Référence `f711501` (avant lot A) | Finale `41ef808` (après lot D) |
|---|---|---|
| Passés | 1 928 | **1 986** |
| Échecs | 23 | **22** |
| Ignorés / xfail | 57 / 7 | 57 / 7 |

- **Aucun nouvel échec.** Les 22 échecs restants figurent tous dans la référence (`comm` des deux
  listes) : 20 viennent du commit de config `4f8f544` (point 4 des décisions), et 2 sont
  `test_f1_5` (environnement).
- **Un échec de la référence a disparu** :
  `test_vague1_b_bill01_reservation_atomique::test_n_debits_simultanes_pour_un_solde_de_n_moins_un`.
  Aucun de mes commits ne touche `credit_service.py` (`git log` vide sur ce fichier). C'est un test
  de concurrence : je le crois **instable**, pas corrigé. Cette hypothèse n'est pas vérifiée par des
  passages répétés.
- +58 passés : les 56 tests des quatre fichiers `test_vauclerc_*` (13 + 22 + 13 + 8), le test
  parallèle ajouté à `test_g3_elena_decoupe` (lot C), et `bill01`.

## Suite complète finale de la suite du 08/12 (exécutée)

`docs/missions/preuves-correctifs-vauclerc/suite_finale_suite_0812.txt`, sur HEAD `f20ab38`, même
base de test et même commande que la référence et que la finale de la nuit :

| | Référence `f711501` | Finale de la nuit `41ef808` | **Finale du 08/12 `f20ab38`** |
|---|---|---|---|
| Passés | 1 928 | 1 986 | **2 038** |
| Échecs | 23 | 22 | **2** |
| Ignorés / xfail | 57 / 7 | 57 / 7 | 57 / 7 |

- **Aucun nouvel échec** : `comm -23` des listes d'échecs (finale contre référence) est vide. Les
  2 restants sont `test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage[sophie|marcus]`,
  connus (environnement), non traités par cette mission.
- **Les 20 tests du § 0.2 sont verts.**
- +52 passés depuis la nuit : 20 tests alignés, 32 tests ajoutés (B bis 11, alignement 3, E 18).
  2 038 + 2 = 2 040 = 1 986 + 22 + 32 : le compte tombe juste.
- `test_f4_2_savoir_faire::test_f42_orchestrateur_injecte_et_trace_les_lecons` **passe** dans la
  suite complète. Son échec n'apparaît que dans le sous-ensemble des suites voisines du lot E, avec ou
  sans le lot E : l'hypothèse d'une dépendance à l'ordre des fichiers tient, sans être démontrée.
- `bill01` (concurrence) passe aussi, comme à la finale de la nuit ; non rejoué en boucle.

## Ce qui n'a pas été fait, et pourquoi

- **Lot E (code)** : voir la section E. Il faut d'abord tes décisions (point 5).
- **Mesures sur 198** : l'accès à `dh_ui_db` a été refusé (point 1). Toutes les mesures hors ligne
  sont faites sur la doublure 196. Les scripts sont prêts à être relancés sur 198.
- **Aucun rejeu Bolt** : aucun lot ne l'a rendu indispensable.
- **Rien n'est poussé ni déployé.** Aucune unité, base ou autre worktree n'a été touché. Aucun appel
  Anthropic.

### Suite du 08/12 — non fait

- **Lucas découpé en lots d'UC** : évalué, non retenu (voir B bis) ; non mesuré.
- **Statut d'exécution « en attente du client »** : non fait, par choix (section E).
- **Aucun rejeu sur une vraie exécution**, aucun appel Anthropic, aucune écriture Salesforce,
  aucun SDS ni BUILD lancé. Rien n'est poussé. Aucune unité, aucune base hors base de test, aucun
  autre worktree touché ; seul un worktree jetable `/tmp/ref-e` (sur `22b620a`), retiré ensuite,
  et un lien `node_modules` temporaire vers le front de prod, en lecture, retiré aussitôt.
