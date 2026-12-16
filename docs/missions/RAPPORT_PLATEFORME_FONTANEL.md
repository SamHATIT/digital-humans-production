# Rapport — mission plateforme Fontanel (16/12/2026)

Branche `correctifs/plateforme-fontanel-20261216`, partie de `378dda9` (fiche de mission). **Rien n'est poussé ni
fusionné.** Session autonome, sans humain pour répondre : les décisions prises sont listées à la fin (§ « Décisions »).
Aucun appel Anthropic, Stripe ou Salesforce ; aucun appel au Spark ; aucune unité redémarrée ; aucune exécution SDS ou
BUILD dans le studio. `dh_ui_db` lue seulement (`default_transaction_read_only=on`).

## ⚠️ En tête : une migration (037), à appliquer au studio AVANT d'y déployer le code

- `backend/alembic/versions/037_revue_atelier.py` (down_revision `036_consentement_deux_temps`) : ajoute
  `executions.revue_atelier` (JSONB, nullable) — §4.
- Appliquée à **`dh_ui_correctifs` seulement**, le 16/12 à 19:03 UTC, après sauvegarde
  `/root/workspace/backups/dh_ui_correctifs-avant-037-20261216-1903.dump` (46 Mo, 57 `TABLE DATA`).
- `dh_ui_db` (studio) est toujours en 036, sans la colonne. Le modèle `Execution` déclare la colonne : **déployer le
  code avant la migration casse toutes les requêtes sur `executions`**. Ordre : sauvegarde, `alembic upgrade head`,
  puis code.

## Commits

| Commit | Section |
|---|---|
| `c022473` | §1 RAG : ouverture de Chroma sous verrou |
| `30e749a` | §2 Brief : une seule source nommée ; la 1.2 lit la liste numérotée |
| `30c415e` | §3 Chat de Marcus : décisions d'architecture en premier et en entier |
| `16d1afe` | §4 Atelier : gestes = annotations portées par la porte (migration 037) |
| `3885e99` | §5 Version Salesforce : org connectée, sinon dernière release du coffre |
| `7693c77` | §6 Elena : lot coupé redécoupé récursivement |
| `2fbcc85` | §7 Reprises : `retry-info` = `/retry` ; conception en échec → échec nommé |
| `94e2225` | Test GL-12 : colonne `requirements_text` oubliée au §2 |
| (dernier) | Rapport et CHANGELOG |

Chaque message de commit dit le défaut, la cause, le correctif et la preuve exécutée.

## Suite complète (exécutée)

Environnement : `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`, venv
`/root/workspace/digital-humans-production/backend/venv/bin/python3`, `python -m pytest tests/ -q -p no:cacheprovider`.
Une seule suite à la fois.

- **Avant** — `378dda9`, worktree détaché `/tmp/fontanel/ref` :
  `4 failed, 2370 passed, 57 skipped, 7 xfailed in 2363.76s (0:39:23)`.
  Échecs : `test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage[sophie|marcus]` (validateur OpenUI : pas de
  `node_modules` dans ce worktree) et `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57|95]`.
  La référence annoncée par la fiche (4 échecs connus) est confirmée par la mesure.
- **Après** — `94e2225` :
  `3 failed, 2463 passed, 29 skipped, 7 xfailed in 1859.60s (0:30:59)`.
  - `vauclerc_b[57|95]` : les 2 échecs connus de la référence.
  - `test_parallele_sds_boucles::test_wbs_amorce_jusqu_au_debut_puis_tous_les_lots_d_un_coup` : assertion de
    chronologie (« lot 7 : pas parti entre le début et la fin du lot 1 », écart de 11 ms). Relancé seul : 3 succès
    sur 3 ; vert aussi au passage complet précédent. Code du WBS non modifié par la mission : test sensible à la
    charge, pas une régression.
  - `test_f1_5_chat_ancre` ×2 est vert : `node_modules` est installé dans ce worktree (§4). Cela explique aussi la
    baisse des tests ignorés (57 → 29), dont les tests `@exige_validateur` qui tournent désormais.
  - Passage complet précédent (`2fbcc85`) : `3 failed, 2463 passed`. Un des échecs était **un défaut que j'avais
    introduit au §2** : `test_f5_gl12` simule la ligne SQL de `collect_sds`, et je n'y avais pas ajouté la colonne
    `requirements_text` mise au `SELECT`. Ce test n'était pas dans mes voisins du §2. Corrigé par `94e2225`.

---

## §1 RAG : ouverture concurrente de la base — fait

**Reproduit avant correction**, hors code de l'application puis par test : 16 fils qui ouvrent
`chromadb.PersistentClient` (chromadb 1.3.4) sur une base temporaire → 239 `ValueError: Could not connect to tenant
default_tenant` sur 30 essais (script `/tmp/fontanel/repro/repro_chroma.py`, hors dépôt).

- Correctif : `rag_service` — un `RLock` de module, double vérification, pour `get_client`, `get_collection` et
  `get_openai_client` (trois singletons paresseux sans verrou).
- Autres singletons vérifiés (lu) : ceux du coffre (`obtenir_index`, `_index_atelier_a_jour`) avaient déjà leur
  verrou ; inchangés.
- Preuve : `tests/test_fontanel_1_rag_client_concurrent.py` — 11 rouges (jusqu'à 15 `ValueError` et 16 clients
  distincts par essai ; 8 clients OpenAI au lieu d'1), puis 11 verts. Voisins RAG et LOT-E (P12) verts.
- Écueil : un premier essai déplaçait le corps de `get_openai_client` ; le test structurel de LOT-E l'a refusé. Le
  corps est resté dans la fonction.

## §2 Brief « tronqué » dans le SDS — fait ; constat en partie infirmé

**Infirmé** : rien n'est tronqué. Mesuré dans `dh_ui_db`, projet 140 : `projects.description` (317 caractères) est le
champ « description » de l'assistant ; `business_requirements` (1 567 caractères) est le brief complet composé par
`wizardPayload.buildProjectPayload`, liste des 7 objectifs comprise (« 1. … » sous « ## Objectifs métier »). Les deux
champs sont remplis à la création par l'assistant du studio.

**Ce qui faisait paraître le brief tronqué** (lu et exécuté sur la fixture) :
- section 1.2 (`tools/lib/collect_sds._parse_initial_needs`) : ne lisait que les puces « - » ; la liste numérotée
  était perdue, d'où les 3 « besoins » (secteur, produit, édition) ;
- reprise : Marcus recevait `project_summary = project.description` (317 caractères) ;
- chat de Sophie (`/api/projects/{id}/chat`) : `description[:500]` seulement ; `business_requirements_raw` n'était lu
  par aucun prompt ;
- la règle du brief était recopiée à la main dans `contexte_projet_chat`.

**Correctif** : `app/services/brief_projet.py` est la source unique et nommée (`business_requirements`, puis
`requirements_text`, puis `description` substantielle avec avertissement : règle BR-FOOTGUN-FIX inchangée). Elle est
lue par `resolve_brief_text`, le chat ancré, le chat de Sophie (plafond 4 000 annoncé), les experts et `collect_sds`
(chargé par chemin, sans importer le paquet `app`). En reprise, `project_summary` est le résumé de Sophie relu dans son
livrable `pm_br_extraction`, sinon le brief complet (journalisé). Section 1.2 : une ligne numérotée « 1. » / « 2) »
est un besoin ; les contraintes restent hors de la liste (décision Arvelle, contrôle négatif conservé).

**Lecteurs non modifiés, et pourquoi** (lu) : `_contexte_projet_section3` (aucun appelant, section 3 retirée,
Arvelle point 3) ; `emma_write_input.project_info` (`build_sds` n'en lit rien) ; Olivia (elle reçoit les BR
structurés, pas le brief) ; le juge (il lit le SDS seul). La section 1.1 « Description » lit toujours la colonne
`description`, qui est bien la description.

Preuve : `tests/test_fontanel_2_brief_complet.py` sur le brief réel du projet 140 (fixture fictive, sans secret) :
6 rouges sur les 10 tests gardés, puis 10 verts. Un 7ᵉ test rouge, sur les contraintes, a été retiré : il
contredisait la décision Arvelle (contrôle négatif `test_controle_negatif`).

## §3 Chat de Marcus : toutes les décisions d'architecture — fait

- Ancien code rejoué sur la conception 1276 (référence `378dda9`) : 3 072 caractères, AD-01 à AD-05 coupées à 240,
  AD-06 coupée au milieu, AD-07 à AD-10 absentes ; 2 755 caractères sur 5 755 non montrés.
- Nouveau : en-tête, puis les décisions (`data_model.architecture_decisions`) **en premier et en entier** (sujet,
  décision, « Remplace : … »), puis objets, principes, risques. Mesuré sur 1276 : 12 101 caractères, dont 9 450 pour
  l'en-tête et les 10 AD.
- Plafond `PLAFOND_CONCEPTION` porté de 3 000 à **16 000 caractères** : environ 4 000 jetons d'entrée (estimation à
  4 caractères par jeton, non mesurée par un tokenizer), soit environ 0,008 $ par tour Sonnet hors cache (prix
  d'entrée de 2 $/MTok, celui du routeur).
- Au-delà du plafond, la coupe se fait entre deux blocs, jamais dans une décision, et nomme au modèle les décisions
  non montrées.

**Ce que voit le client** : rien de nouveau à l'écran. Marcus, dans le fil, a désormais les 10 décisions. Si une
conception dépassait le plafond, le modèle recevrait : « [… résumé de conception tronqué : N décisions
d'architecture non montrées sur M : AD-xx, … . Dis-le si la question porte sur ce qui manque.] », et il pourrait donc
le dire au client.

Preuve : `tests/test_fontanel_3_chat_decisions_architecture.py` (fixture 1276 réduite, fictive) : 3 rouges, puis 4
verts.

## §4 Atelier : les gestes atteignent la révision — fait (migration 037)

**Constat confirmé** (dans `dh_ui_db`) : sur la 200, `project_conversations` 147 à 175 (14:14:48 → 14:19:56) ne sont
que des messages « I validate AD-xx. » au chat de Marcus. La porte a été approuvée à 14:17:21 avec
`annotations: null`, et AD-03 à AD-10 ont été validées *après* l'approbation. Rien n'était enregistré.

**Correctif** : l'atelier devient la source de vérité de la porte d'architecture, avec une seule liste.
- `executions.revue_atelier` : un geste par AD-xx, au format `AnnotationStructuree` de type architecture.
  « Valider » = ok ; « Annoter » = ok + commentaire ; « Demander une reprise » = `a_modifier` + commentaire
  obligatoire.
- Routes `GET/PUT/DELETE /execute/{id}/revue-atelier[/{AD-xx}]` : 409 hors de la porte d'architecture, 404 pour une
  décision absente de la conception en vigueur, 422 pour une reprise sans commentaire.
- `/resume` à la porte d'architecture fusionne ces annotations dans la décision, refuse un même élément annoté des
  deux côtés et une approbation avec une reprise demandée, puis vide la revue. Il ne reste qu'une liste :
  `validation_history`.
- `retour_client` : AD-xx = élément de `data_model`, ce qui donne une révision ciblée. Une remarque sur un élément
  validé est maintenant relue ; elle était perdue.
- Cas d'usage, exigences, et conception hors de la porte : pas de chemin de reprise (bloc « hors d'atteinte » de
  `retour_client.py`). Ces gestes restent des **remarques** au chat, et l'atelier le dit. L'état « validé » a été
  retiré dans ce mode.

**Ce que voit le client (textes FR, `frontend/src/studio/logique/atelier.ts`, `TEXTES_ATELIER`)** :
- Conception, porte ouverte — bandeau : « Vos gestes sur les décisions sont enregistrés pour la porte
  d’architecture. Ils partent avec votre décision dans la salle de revue : « Approuver » les garde comme validés ;
  « Demander une révision » envoie vos reprises et vos annotations à Marcus. »
  Boutons : « Valider », « Annoter », « Demander une reprise », « Retirer mon geste », « Valider les décisions
  restantes ». Commentaire de reprise exigé : « Dites ce qu’il faut reprendre : c’est ce que Marcus lira. »
  Conversation : « Vos gestes à droite sont enregistrés pour la porte d’architecture ; écrivez-moi ici pour en
  discuter. »
- Cas d'usage, exigences — bandeau : « Ici, vos gestes sont des remarques envoyées à l’agent dans le fil : ils ne
  sont pas enregistrés comme décision et ne relancent aucune reprise. » Conversation : « Vos remarques à droite me
  parviennent comme messages ; elles ne sont pas enregistrées comme décision. »
- Conception, porte fermée : « La porte d’architecture n’est pas ouverte : vos gestes seraient des remarques à Marcus
  dans le fil, pas des décisions enregistrées. »
- Salle de revue (résumé) : « Atelier : N décision(s) validée(s), N annotée(s), N reprise(s) demandée(s) — elles
  partent avec votre décision. »
- « Approuver » avec une reprise demandée est refusé : « Des décisions sont marquées « reprise demandée » dans
  l’atelier : demandez une révision, ou retirez ces gestes dans l’atelier pour approuver. »
- « Demander une révision » est permis avec les seuls gestes de l'atelier : Marcus reçoit les reprises et les
  annotations, et les validations restent acquises.

Preuve : backend `tests/test_fontanel_4_atelier_revue.py` 9 rouges, puis 13 verts. Deux contrôles étaient verts
avant pour une mauvaise raison (route absente ; « AD-06 » refusé comme section inconnue), ce qui est dit dans le
commit. Frontend `tests/atelierRevue.test.ts` rouge sur `378dda9` (export absent), puis 5 verts ; 19 fichiers node
verts, `tsc -b` à 0 erreur, `vite build` OK (`npm ci --ignore-scripts` dans **ce** worktree seulement). Le test
`etatsAtelier` (états relus dans le chat) est retiré : il décrivait le comportement corrigé.

## §5 Version Salesforce de référence — fait

- Avant (exécuté sur `378dda9`) : bloc injecté « PLATFORM STATE (reference: Salesforce Summer 26, API 67.0) ». Le
  BUILD (`sf_admin_service`) cherchait la version sous une clé absente (racine du YAML : `['platform_state']`) et se
  rabattait **toujours** sur 67.0. Un YAML illisible coupait l'injection sans rien dire.
- Règle codée (`app/services/version_salesforce.py`, décision de Sam du 16/12 à 15 h 08, sans alerte) :
  1. si le projet a une org connectée (`sf_connected`), c'est sa version : `apiVersion` de `sf org display --json`
     sur l'alias de `SalesforceConfig.from_project` (le service de connexion existant), mémorisée une heure ;
  2. sinon, c'est la dernière release du référentiel du coffre (`referentiel_sf.json`, `version_coffre.releases`) :
     aujourd'hui **Winter '27 → 68.0**.
- Release → API sans table à maintenir : **API = 3 × AA + {Winter −13, Spring −12, Summer −11}**. Vérifiée dans les
  deux sens sur les 39 paires de la fiche du coffre `apex-dev-previous-versions-pdfs` (30.0 Spring '14 → 68.0
  Winter '27), recopiées dans `fixtures/fontanel_versions_api_coffre.txt`.
- Source illisible (référentiel absent ou mal formé, org connectée muette) → `VersionDeReferenceIntrouvable`. Rien
  n'est deviné : pas de repli sur 67.0.
- `platform_state.yaml` ne porte plus de version : `{api_version}` est remplacé à l'injection. Les directives toujours
  vraies restent (user mode, with sharing, retraits SOAP login() et Username-Password, data: URI, State Managers).
  **Aucune directive Winter '27 ajoutée** : je n'en ai pas sourcé dans le coffre pendant la mission, et la fiche
  interdit d'inventer.
- `llm_service._directives_systeme` passe `execution_id` (4 appels) ; `sf_admin_service` écrit `sourceApiVersion`
  avec la version de l'exécution.
- Preuve : `tests/test_fontanel_5_version_salesforce.py` rouge (collecte : module absent), puis 16 verts. Org
  connectée simulée par un faux lecteur : aucun appel Salesforce. Fixture de référence B2 mise à jour (Summer 26 /
  67.0 → Winter '27 / 68.0). Voisins : 339 passés.

**Ouvert (§5)** — d'autres versions en dur, hors du périmètre de la fiche (lu, non modifié) :
- `SF_API_VERSION` (67.0) dans la config et dans l'état des lieux (as-is) ;
- `metadata_fetcher` (65.0) ;
- `sfdx_service` / `deployment.py` (59.0).

Ils sont à ramener sur `version_salesforce` dans une mission dédiée : ils touchent le BUILD et le déploiement, qu'on
ne peut pas tester ici sans Salesforce.

Autre point : `sf org display` est un `subprocess.run` synchrone (jusqu'à 30 s), appelé une fois par heure et par
projet connecté, depuis le chemin des appels LLM. Il peut bloquer la boucle asyncio du worker pendant cette durée.
Non mesuré : aucune org connectée ici.

## §6 Elena : un lot coupé se redécoupe — fait ; WBS non modifié (dit pourquoi)

- Défaut (dans `dh_ui_db`) : `llm_interactions` `spec_lot_5` = 64 000 jetons de sortie (la limite d'alors).
  `SortieTronqueeError` « la partie lot_5 a atteint la limite de sortie » a arrêté la 200. Lot 6 de la reprise :
  67 853.
- Correctif (`agents/roles/salesforce_qa_tester.py`) : chaque appel de lot a son propre registre de troncatures, ce
  qui attribue la coupure au bon appel même quand les lots tournent en parallèle. Le traitement :
  - un lot de plus d'un UC coupé est redécoupé en deux moitiés, rappelées en parallèle, récursivement ; la réponse
    coupée n'est jamais utilisée ;
  - un UC seul encore coupé lève une `SortieTronqueeError` qui **nomme l'UC**. Elle est réinscrite au registre de
    l'orchestrateur (`troncature.reinscrire` : arrêt et alerte F1.1 comme avant) ;
  - `arret` est posé **tout de suite** : aucun lot en attente ne part pendant la remontée de la récursion. Ce défaut
    a été trouvé en lisant mon propre premier jet ; le test l'attrape (voir plus bas) ;
  - le complément est redécoupable aussi ; l'assemblage reste dans l'ordre des UC ;
  - les libellés de `lots_sans_rubrique` sont « 5.1 », « 5.2 »… en cas de découpe ; `metadata.redecoupages` trace
    chaque découpe ;
  - `agent_mode` est borné à 20 caractères (`String(20)`), à cause des moitiés `lot_5ab…`.
- Preuve : `tests/test_fontanel_6_elena_redecoupe.py`, avec un faux routeur qui coupe au-delà de N UC : 4 rouges,
  puis 4 verts. Les cas couverts :
  - moitiés ;
  - récursion jusqu'à un UC (chaque UC demandé seul exactement une fois) ;
  - **contrôle négatif** : un UC seul trop long arrête, avec l'UC nommé et le registre de l'orchestrateur rempli ;
  - **contrôle négatif** : sans coupure, rien ne change (1 + nombre de lots appels, `redecoupages` vide).
- Tests modifiés, qui décrivaient l'ancien comportement :
  - `test_g3_elena_decoupe::test_troncature_arrete_les_lots_suivants` devient `test_troncature_d_un_lot_le_redecoupe` ;
  - `test_vauclerc_c::test_en_parallele_un_lot_tronque_empeche_les_lots_en_attente` bornait le nombre d'appels
    (1 + 3). Exécuté avec le redécoupage, il voyait les lots 1 à 5 demandés, légitimement : les lots 4 et 5 partent
    pendant que le lot 1 se redécoupe. L'assertion porte maintenant sur la propriété visée : aucun lot ne démarre
    après la coupure **définitive**. **Contrôle négatif exécuté** : sans le `arret.set()` immédiat, 3 échecs sur 3 ;
    avec, 3 succès sur 3.
- Voisins Elena et troncature (12 fichiers) : 143 passés ; 2 échecs, `vauclerc_b[57|95]`, déjà en échec à la
  référence.

**WBS (`wbs_decoupe`) — non modifié, et pourquoi** (mesuré dans `dh_ui_db` et lu) : les lots du WBS sont bornés à
`MAX_ELEMENTS_PAR_LOT = 12` éléments de conception. Sur la 200, le plus gros lot a produit 59 680 jetons de sortie
pour une limite de 128 000, soit moins de la moitié. Un lot coupé y est déjà rejoué une fois avec la même entrée,
puis l'exécution s'arrête en échec nommé, sans repli silencieux. Le même redécoupage serait possible, mais aucune
mesure ne le justifie aujourd'hui : je ne l'ai pas fait. À revoir si un lot du WBS dépasse environ 100 000 jetons.

**Constaté en lisant le code (non exécuté sur une base)** : `spec_complement_reprise` fait 23 caractères et dépassait
déjà `llm_interactions.agent_mode` (`String(20)`) avant la mission. Le nouveau bornage le ramène à 17.

## §7 Reprises — fait

1. **`retry-info`** : exécuté sur `378dda9` avec l'état de la 200, `retry-info` annonçait « phase1 » alors que
   `/retry` enfile « phase3_5 ». Avec un checkpoint inconnu, il annonçait « phase1 » et `can_retry` vrai, alors que
   `/retry` répond 409. Correctif : `_point_de_reprise_sds` (`point_de_reprise_execution` + `resolve_resume_point`)
   est la seule fonction des deux routes. En cas de refus, `/retry` répond 409 et `retry-info` renvoie
   `resume_point: null`, `can_retry: false`, `resume_refusal` (la raison). Avec des tâches BUILD en échec, le point
   reste `build_tasks`. **Aucun appelant frontend** de `getRetryInfo` (grep) : le changement de forme (champ
   `resume_refusal`) n'a pas de lecteur à adapter.
2. **Conception en échec en reprise `phase3`** : exécuté sur `378dda9`, la conception échoue (« Solution Design
   failed: Unknown error »), puis Aisha, Lucas, Elena et Jordan sont appelés, puis `write_sds` : repli silencieux.
   Correctif : `ConceptionNonProduiteError`, qui porte les causes des deux essais (deux appels, puis un appel).
   L'exécution passe en FAILED et le checkpoint reste avant la conception. Le même code sert à une première
   exécution (lu, non exécuté : le test couvre la reprise `phase3`).

Preuve : `tests/test_fontanel_7_reprises.py` — sur `378dda9` : 5 failed, 1 passed (le contrôle négatif « conception
réussie, la course continue », vert des deux côtés). Sur la branche : 6 passed. Contrôles négatifs : porte non
approuvée → `phase3` des deux côtés ; checkpoint inconnu → refus dit. Voisins (25 fichiers : retry, reprise WBS,
`execute_workflow`, points de reprise) : 332 passés.

---

## Ce qu'il faudra regarder au prochain test de bout en bout

1. **Migration 037 appliquée au studio avant le code** (voir l'en-tête).
2. Atelier, porte d'architecture ouverte : valider ou annoter des AD, puis lire `executions.revue_atelier`. Ensuite
   « Demander une révision » : `validation_history[-1].annotations` doit porter les AD, `revue_atelier` doit être
   vide, et la révision de Marcus doit cibler `data_model`. Sur la 200, ces gestes n'ont jamais quitté le chat.
3. Chat de Marcus : lui demander AD-07 à AD-10. Il doit les citer en entier.
4. SDS section 1.2 du projet 140 : les 7 objectifs numérotés. Le juge ne doit plus noter « brief tronqué ».
5. Prompts : « PLATFORM STATE (reference: Salesforce Winter '27, API 68.0) » et `sourceApiVersion` 68.0 au BUILD,
   pour un projet sans org connectée. Avec une org connectée, sa version ; surveiller la latence du premier appel
   (`sf org display`).
6. Elena : `llm_interactions` `spec_lot_*a`, `spec_lot_*b` et `metadata.redecoupages` si un lot est coupé. Pas de
   `SortieTronqueeError` sauf pour un UC seul, alors nommé dans l'erreur.
7. Journaux du worker : plus de « Could not connect to tenant default_tenant » au démarrage des appels parallèles.
8. Après un échec : le point affiché par `retry-info` doit être celui que `/retry` enfile.

## Non fait, et pourquoi

- Directive Winter '27 dans `platform_state.yaml` : pas de source dans le coffre consultée pendant la mission ; la
  fiche interdit d'inventer.
- Autres versions d'API en dur (67.0, 65.0, 59.0 : voir §5 « Ouvert ») : hors de la fiche ; elles touchent le
  déploiement, qu'on ne peut pas tester sans Salesforce.
- WBS : pas de redécoupage, aucune mesure ne le justifie (voir §6).
- Aucun test de bout en bout : la mission interdit les appels Anthropic et Salesforce.

## Décisions prises seul (session sans humain)

1. §2 : la colonne `description` reste la description (section 1.1). Le brief vient de `business_requirements`, sans
   fusion des deux champs.
2. §2 : les contraintes restent hors de la 1.2 (décision Arvelle). Un test qui les y voulait a été retiré.
3. §3 : plafond de 16 000 caractères (12 101 mesurés sur 1276, avec de la marge) plutôt qu'aucun plafond.
4. §4 : migration 037, la colonne étant nécessaire pour enregistrer les gestes hors de `validation_history` avant la
   décision. Approuver avec une reprise demandée est refusé, pour garder une seule vérité. Cas d'usage et exigences
   restent des remarques au chat, faute de chemin de reprise.
5. §5 : l'org connectée est lue par `sf org display` (CLI déjà utilisée par la plateforme), mémorisée une heure. Une
   org connectée mais muette est une erreur nommée, sans repli sur le coffre : la règle de Sam dit « l'environnement
   du client s'il connecte une sandbox ».
6. §6 : découpe en deux moitiés (`(n + 1) // 2`), au plus 2 appels simultanés par découpe. Le WBS n'est pas modifié.
7. §7 : `retry-info` rend un refus explicite (`resume_refusal`) au lieu d'une erreur HTTP : la route reste une
   lecture.
8. Tests anciens réécrits quand ils décrivaient le comportement corrigé (`etatsAtelier`, G3, vauclerc_c), chaque fois
   avec la raison dans le test et le commit.
