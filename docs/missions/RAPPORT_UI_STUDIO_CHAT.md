# Rapport — Mission UI-S : le studio devient une interface de conversation

Session autonome du 05/12/2026, sans humain pour répondre. Branche `ui/studio-chat` (worktree `/root/workspace/wt-studio`),
**non poussée, non déployée**. Fiche : `docs/missions/UI_STUDIO_CHAT.md`. Discipline appliquée : `dh-discipline-de-preuve`.

Commits de la mission (du plus ancien au plus récent) :

| Commit | Objet |
|---|---|
| `31e52c7` | S2/S7 serveur : activité réelle d'une exécution, consentement Opus complémentaire (table, migration 030s, routes) |
| `f16e548` | Logique pure du studio (actes, mode, activité, mentions, consentement, cadrage, écrans, fil) + tests |
| `dbdb2ba` | Fuseau : heures sans fuseau de `state_history` lues en UTC (défaut introduit par moi, corrigé test rouge d'abord) |
| `5e308e5` | S7 serveur : sans la table des compléments, consommation lisible et refus 503 dit (défaut : 500) |
| `b64a8e2` | Logique : gestes de l'atelier, modèle d'en-tête, libellés des experts, motif d'indisponibilité |
| `da7b6c8` | Écrans : le studio remplace `/execution/:id/monitor` ; la création commence par Sophie (`/projects/new`) |
| `7fead2a` | Corrections trouvées en relisant les captures (extraits du cadrage, numéros d'actes, ligne en cours, défilement) |
| `8874bd9` | Test de descente 023c : ordre de la chaîne (030s d'abord) — régression introduite par `31e52c7` |
| *(dernier commit)* | Captures, scripts de preuve, rapport, CHANGELOG |

---

## 1. Conformité à la demande de Sam (§1, mot pour mot) et aux maquettes (§2)

Captures : `docs/missions/captures-studio/`, prises sur **mon** Vite `127.0.0.1:3023`, bureau 1440×900 en sombre, plus une
à 390×844. Chaque scène est consignée dans `journal.json` (console, hôtes externes, requêtes non servies, écritures).
**Résultat mesuré sur les 13 scènes : 0 erreur console ; hôtes externes = `fonts.googleapis.com` et `fonts.gstatic.com`
seulement ; 0 requête non servie ; 0 écriture**, sauf l'unique `POST …/193/chat` de la scène 04, voulue (voir §2.4).

| Phrase de Sam | Ce qui y répond | Capture |
|---|---|---|
| « moins "site web", plus interface dynamique avec un chat en interface centrale (un peu à la Google Studio) » | `/execution/:id/monitor` est maintenant `StudioExecutionPage` : un fil de conversation central, plein écran, avec un en-tête mince (projet, exécution, modèle, durée, crédits) au lieu du gabarit du site | `01_fil_defaut.png` |
| « des objets et outils dynamiques selon les besoins » | Chaque livrable arrive dans le fil comme un **écran construit sur le livrable réel** : exigences par catégorie, couverture des cas d'usage, décisions de conception, écarts d'Emma, SDS (lire, imprimer, télécharger). Sophie et Marcus répondent au chat par un écran OpenUI | `01`, `05_livrable_olivia.png`, `08`, `04_mention_reponse.png` |
| « échanger avec tous les agents » | Zone de saisie toujours présente : @mention des 11 agents (puces et autocomplétion), destinataire affiché avant l'envoi, mention inconnue refusée | `04b_mention_question.png`, `04` |
| « échanger sur des formulaires ou des documents, tableaux etc. selon les étapes » | Pièce jointe (un livrable de l'exécution ou un fichier téléversé). **Atelier** : le chat à gauche, le livrable en grand à droite (tableau filtrable, états, gestes valider / annoter / reprendre qui partent comme messages à l'agent). **Salle** aux portes de validation. **Cadrage** en formulaire dans le dialogue | `06_atelier_cas.png`, `07_salle_architecture.png`, `09a`, `09b` |
| « Garde la charte graphique et l'identité, avec une bonne touche de modernisme » | Jetons existants (ink, bone, brass, couleurs des actes), Cormorant italique pour les noms d'agents, avatars existants ; mise en page en bulles et cartes arrondies, d'après les maquettes `Main` et `Fil` | toutes |
| « On ne devrait avoir qu'un [menu], cliquable pour voir les étapes passées, et qui signale où on en est » | **Une seule** colonne d'actes (I à VI) : actes terminés cliquables (le fil défile jusqu'à l'acte et le panneau de détail ouvre son livrable), acte en cours marqué avec sa durée, porte marquée « attend votre validation ». Sur mobile, la même liste en pastilles | `02_acte_passe_rouvert.png`, `03`, `07`, `10_mobile_390.png` |
| « Le principal écran est une fenêtre de chat avec éventuellement les lignes d'activité de l'agent, par exemple les requêtes qu'il fait, comme quand Claude "pense" » | Blocs « Activité · n étapes · durée » repliables, un par agent et par acte, construits sur les appels réellement journalisés : libellé du mode, objet (titre du prompt, jamais le prompt), modèle, jetons, durée, heure. Plus les livrables remis, et l'agent en cours | `03_lignes_activite.png` |
| « et la possibilité pour le client d'engager le dialogue s'il le souhaite » | La saisie reste ouverte pendant que l'agent travaille (« Marcus continue de travailler pendant que vous écrivez ») | `03`, `08` |
| « Inutile de compliquer les choses » | Le mode par défaut est le fil. L'atelier ne s'ouvre que sur demande, la salle qu'à une porte, le panneau de détail qu'au clic | `01`, `06`, `07` |
| Consentement Opus : « inutile d'avoir un bandeau puisque la zone de dialogue permet d'alerter le client » | **Carte de Sophie dans le fil** : chiffres consommés / acceptés / supplément, deux choix (continuer sur Opus ou passer sur Sonnet). Aucun bandeau | `08_carte_consentement.png`, `08b_…` |
| Vues du 05/12 : « un tableau dans un site web » | Les tableaux ne sont plus la vue principale : le livrable est résumé en écran dans le fil, et le tableau n'apparaît qu'en atelier, comme espace de travail à côté de la conversation | `05` contre `06` |

Maquettes : `Main` (colonne d'actes, fil, détail au clic, saisie « l'agent continue ») → `01`, `02`, `03`. `Fil`
(pastilles d'acte, formulaire de cadrage, carte Opus, raccourcis @) → `10`, `09`, `08`, `04b`. `Atelier` → `06`.
`Salle` → `07`.
**Écart assumé avec `Salle`** : le document central est `ArchitectureReviewPanel`, réutilisé comme demandé (S6), sans
commentaires ancrés ni diff à appliquer. La fiche demandait la réutilisation, et ce composant n'a ni l'un ni l'autre.

---

## 2. Fait, avec preuve exécutée

### 2.1 Références mesurées (règle 4), puis branche

| Mesure | Référence `6760703` (mesurée dans cette session) | Branche `ui/studio-chat` |
|---|---|---|
| pytest complet (`TEST_DATABASE_URL`, base jetable) | `1485 passed, 57 skipped, 7 xfailed` (`git archive 6760703` dans `/tmp/uis_ref`) | voir §2.6 |
| `node --test tests/*.test.ts` | 92 / 92 | **118 / 118** (+26 : `tests/studioChat.test.ts`) |
| `npx tsc -b` | exit 0 | exit 0 |
| `npx eslint .` | 75 erreurs, 5 avertissements | **75 erreurs, 5 avertissements** (identique) ; **0** problème dans les fichiers de la mission |

### 2.2 Serveur (nouveaux fichiers, aucun fichier de F1 touché)

- `GET /api/studio/executions/{id}/activite` (`studio_activite.py`). Sources branchées :
  - `llm_interactions` : appels, avec mode, modèle, jetons, durée et titre du prompt ;
  - `agent_deliverables` : livrables remis ;
  - `execution.state_history` : transitions ;
  - `agent_execution_status` : agents en cours.

  Ce qui est déclaré **non observable** (champ `non_observable`) :
  - les requêtes RAG, qui ne sont pas journalisées en base ;
  - l'horodatage par agent de `/progress`.

  Le prompt n'est jamais renvoyé : un test le vérifie.
- `GET …/consommation-opus` et `POST …/consentement-complementaire` (`studio_consentement.py`, modèle
  `consentement_opus_complement.py`, migration `030s_studio_complement_opus.py`, **non appliquée**).
  - Le cloisonnement passe par `verify_execution_access` : l'exécution d'un autre compte répond 404.
  - Corps incohérent → 422 ; pas de consentement accepté, ou exécution d'un autre compte → 409.
  - Table absente → la lecture dit pourquoi et le POST répond 503 (pas de 500, pas de repli muet).
- Preuve : `tests/test_ui_studio_chat_serveur.py`, **15 passed**. Tests rouges d'abord :
  `docs/missions/preuves-studio/serveur_tests_rouges_avant.txt`.
  - Deux tests de cloisonnement passaient « rouges » pour une mauvaise raison (route absente → 404). J'ai ajouté un
    contrôle positif : le propriétaire reçoit 200.
  - Le mutant « critère du prochain appel » survivait (87,6 % dépasse aussi 80 %). Le cas discriminant à 76,7 % l'a tué.
- En direct sur mon backend 8023 (exécution 193, compte de test) : `activite` 200 (36 événements), `consommation-opus`
  200, exécution 196 d'un autre compte → 404, sans jeton → 401 (`activite_193_direct_8023.json`).

### 2.3 Front (logique pure testée, puis écrans)

- Logique pure dans `frontend/src/studio/logique/` : 26 tests, dont des contrôles négatifs. Mutations faites, toutes
  tuées :
  - filtre « no LLM » du modèle d'en-tête ;
  - filtres rôle et agent de `etatsAtelier` ;
  - bornage de phrase du cadrage ;
  - « un seul produit » remplacé par « au moins un ».

  Un mutant est équivalent et noté comme tel : « cas sans exigence compté », où une clé vide n'est jamais un
  identifiant de BR.
- Écrans dans `frontend/src/studio/*.tsx` et `pages/StudioExecutionPage.tsx`, `pages/CadragePage.tsx`. Routes dans
  `App.tsx` :
  - `/execution/:id/monitor` sert le studio, et l'ancien écran reste sur `/execution/:id/theatre` ;
  - `/projects/new` sert le cadrage avec Sophie, et l'ancien tunnel reste sur `/projects/new/casting`.

### 2.4 Captures (S1 à S8) — comment elles ont été obtenues

- **Exécution 196 (projet 135, compte 2)**, rejouée **en lecture seule** :
  - `rejeu_196.py` appelle les **routes réelles** de ce worktree (TestClient) sur `dh_ui_db`, ouverte avec
    `default_transaction_read_only=on` (vérifié par `SHOW`), avec le propriétaire injecté à la place de
    l'authentification. 58 réponses, toutes 200.
  - `rejeu.js` les sert au navigateur par `page.route` et intercepte toute écriture qui concerne 196 ou 135
    (méthode du lot C, décision 8).
  - Aucun jeton fabriqué, aucune donnée copiée en base.
- **Instant T simulé** (scènes 03, 07, 08, 08b) : le rejeu ne garde que les événements, livrables et messages
  antérieurs à T. Le statut est **posé** (dit dans `journal.json`) et l'horloge du navigateur est figée sur T
  (`page.clock`). Les durées affichées ont été recalculées à la main :
  - scène 03 : 35 min 58 s depuis 16:04:02, et acte en cours depuis 16:28:24 ;
  - scène 08 : acte en cours depuis 41 min 36 s.
- **Scène 08** : la consommation Opus servie est celle de **fin d'exécution** (5 884 / 6 720), posée à 17:10. La carte
  dit vrai sur `dh_ui_db` : boutons désactivés avec le motif « table … absente : migration 030s non appliquée ».
  `08b` simule la table présente (boutons actifs), et c'est dit comme tel.
  À la scène 03, la carte est retirée, parce que ces chiffres de fin d'exécution seraient faux à 16:40.
- **Scène 04, @mention et réponse : seule scène en direct**, sur l'exécution 193 du compte de test (196 appartient à un
  autre compte et doit rester en lecture seule).
  - Pour que Marcus réponde par un écran, le chat de 193 est routé vers **mon** backend 8023, lancé avec
    `DH_OPENUI_CHAT=1`. Le 8022 ne l'a pas.
  - Réponse en 92 s : un écran OpenUI « Arbitrage » à trois options, après une correction (`several-blocks`).
  - Modèle mesuré dans `llm_interactions` : `nemotron-bolt`, 4 964→1 625 puis 6 652→329 jetons. **0 appel
    Anthropic.**
  - Écritures réelles dans `dh_ui_db` (exécution 193 seulement) :
    - le message ;
    - deux lignes `llm_interactions` ;
    - trois réservations de crédits réglées (5, 5 et 1, compte 26) ;
    - le passage du classifieur de demandes de changement (« non classé »).

### 2.5 Défaut préexistant trouvé pour S8 (lu, non corrigé : hors périmètre)

- `frontend/src/lib/wizardPayload.ts` code en dur `organization_type: 'New Implementation'`. Le cas du 05/12
  (« org existante » enregistré en greenfield) vient de là, quel que soit le brief.
- Le cadrage de Sophie pose `organization_type` selon la confirmation du client : « Existing Org Enhancement » ou
  « New Implementation ».
- Lu, non exécuté : Marcus (phase 3.0) décide existant ou greenfield d'après la présence de `sf_username`, pas
  d'après `organization_type`. Le champ seul ne suffit donc pas ; voir §5.

### 2.6 Suite complète serveur sur la branche

| Exécution | Résultat |
|---|---|
| Branche avant `8874bd9` (`/tmp/studio_pytest_branche.txt`) | `1 failed, 1527 passed, 29 skipped, 7 xfailed` : **régression de ma part**, voir §7 |
| Branche après `8874bd9` (`/tmp/studio_pytest_branche2.txt`) | **`1528 passed, 29 skipped, 7 xfailed`, exit 0** |
| Référence `6760703` | `1485 passed, 57 skipped, 7 xfailed` |

**Rapprochement des totaux** : référence 1 485 + 57 + 7 = 1 549 tests ; branche 1 549 + mes 15 = 1 564. Aucun test perdu.

**Écart de tests ignorés (57 contre 29)** : il est entièrement expliqué par l'environnement de la référence (une archive
`git archive` sans `node_modules`), pas par le code. La référence relancée avec `-rs`
(`/tmp/studio_pytest_ref_skips.txt`) redonne `1485 / 57 / 7`, et ses tests ignorés se répartissent ainsi :
- 14 dans `test_ui_lot_b_openui_chat.py` et 14 dans `test_ui_lot_b2_contexte_cache.py` : « validateur OpenUI absent
  (frontend/node_modules/@openuidev/lang-core) ». Ces 28 tournent et passent sur la branche.
- 27 dans `test_lot_c_injection_commandes.py` (routeur `agent-tester` démonté), plus 1 dans `test_wizard_phase5.py` et
  1 dans `test_wbs_task_types.py` (`DH_TEST_DB_PASSWORD` absent) : ce sont les 29 tests ignorés de la branche.

---

## 3. Non confirmé

- **Pause réelle de l'exécution** en attendant la réponse à la carte : non branchée, et c'est voulu (routeur et zone F1,
  voir §5). La carte le dit au client : « l'exécution continue en attendant ; sans réponse, l'appel qui dépasserait
  passe sur Sonnet, et c'est annoncé ».
- **Le supplément accepté n'est pas encore lu par le routeur** : il est tracé, mais il n'élargit pas le plafond tant que
  `verifier_pour_appel` ne l'additionne pas (§5).
- **Salle des exigences** (`WAITING_BR_VALIDATION`, `ElementReview` du lot A, « tout valider », reprise) : écrite,
  compilée, **non capturée**. La §5 ne demandait que la porte d'architecture.
- **Gestes de l'atelier** (valider, annoter, reprendre) : logique testée, écran capturé, mais aucun geste cliqué en
  capture. Un geste envoie un message à l'agent par la route de chat existante.
- **Pièce jointe** (livrable ou téléversement) et lancement depuis le cadrage (`executions.start`) : écrits, compilés,
  non exercés en capture. Exercer le lancement aurait créé un projet et lancé une exécution réelle.
- Le libellé des puces de l'atelier compte des **cas** (Automatisation · 28), alors que l'écran d'exigences du fil
  compte des **exigences** (Automatisation · 13). Ce sont les deux bons chiffres, mais l'unité n'est dite que par
  l'onglet.

## 4. Ouvert

- Sophie extrait le brief par **règles écrites** (déterministes, testées, sans appel réseau avant que le projet existe),
  pas par un modèle. Une extraction par LLM demande une route serveur.
- Les spécifications des sept experts n'ont pas d'écran construit : elles s'affichent en repli dit comme tel
  (« Repli : la vue fixe existante de ce livrable »), avec un libellé lisible.
- Les écrans de livrable sont construits côté client sur le livrable réel, **pas générés par le catalogue OpenUI**.
  Le catalogue sert aux réponses de Sophie et Marcus dans le chat (décision 6).
- `project_type` ne peut pas être posé par `ProjectCreate` (lu dans le schéma) : seul `organization_type` l'est.

## 5. À raccorder à l'intégration (fichiers de F1, routeur, base)

1. **Routeur (F3) — consentement complémentaire.** Dans `consentement_opus_service.verifier_pour_appel`, appelé par
   `LLMRouterService._appliquer_consentement_opus` :
   - plafond = `credits_acceptes` + somme des `opus_consent_complements.credits_supplementaires` de l'exécution ;
   - une ligne `bascule_sonnet` vaut refus, donc repli annoncé.

   `studio_consentement.lire_consommation` fait déjà ce calcul pour l'affichage : le réutiliser.
2. **Pause d'exécution (routeur et machine d'état).**
   - Quand `lire_consommation(...).alerte` est vrai et qu'aucune réponse n'est tracée, le prochain appel Opus attend au
     lieu de partir.
   - Proposition : un état `WAITING_OPUS_CONSENT`, posé par le routeur avant l'appel, avec reprise sur
     `POST …/consentement-complementaire`.
   - Sans réponse au bout d'un délai, on garde le comportement actuel (repli Sonnet annoncé).
   - Non écrit, parce que la fiche l'interdit dans cette mission.
3. **Migration `030s_studio_complement_opus`** (`down_revision = 029_statuts_portes_validation`) : à appliquer, et à
   fusionner avec la 030 de F si elle existe. Tant qu'elle manque, l'écran le dit (503 et motif).
4. **`DH_OPENUI_CHAT=1`** sur l'environnement visé, pour que Sophie et Marcus répondent par un écran. Le 8022 ne l'a pas
   aujourd'hui.
5. **`frontend/src/services/api.ts` (F1)** : je n'y ai rien ajouté. `donnees.ts` appelle `api.get` et `api.post` avec
   les chemins `/api/studio/executions/...`. À regrouper dans `api.ts` si F1 le souhaite.
6. **Route de chat (F1, `hitl_routes.py`)** : utilisée telle quelle (`POST …/chat`, `deliverable_id` en option). Aucune
   modification.
7. **Validation des cas d'usage** : l'état de chaque ligne est relu dans les messages au BA. Aucune route ne stocke une
   validation de cas (le lot A en a une pour les exigences). Une route serveur rendrait l'état durable et indépendant
   du texte.
8. **`wizardPayload.ts`** : retirer le `organization_type` codé en dur (§2.5), et décider si `sf_username` ou
   `organization_type` gouverne la phase 3.0 de Marcus.
9. **Ancien écran** `/execution/:id/theatre` et ancien tunnel `/projects/new/casting` : à retirer une fois la
   transition validée.
10. Vite de preuve : `frontend/vite.config.studio.ts` **n'est pas commité** (copie dans `preuves-studio/`).

## 6. Décisions prises seul

1. **Exécution 196 rejouée par interception** (routes réelles, base en lecture seule forcée), plutôt que fabriquer un
   jeton du compte 2 ou copier des données.
2. **Mon propre backend sur 127.0.0.1:8023**, depuis ce worktree. Le 8022 sert le code de `wt-ui-adaptative` et ne
   connaît pas mes routes. Il est lancé avec une copie chmod 600 de l'environnement de dh-ui-backend, plus
   `DH_SONDE_FOURNISSEURS_S=0`, `DH_MOD40_CAPABILITY_RESOLVER=off` et, pour la scène 04, `DH_OPENUI_CHAT=1`.
   Vite : `/api/studio/executions` et le chat de 193 vont vers 8023, le reste de `/api` vers 8022.
3. **Supplément proposé = 2 appels de Marcus** (`credits_presentes // 7 × 2`, soit 1 920 sur 196), et **alerte dès
   80 %** ou dès que le prochain appel dépasserait. Ce sont des constantes nommées (`SEUIL_ALERTE`,
   `APPELS_SUPPLEMENT`).
4. **Phrases de livrable factuelles et gabaritées** (« 57 cas d'usage pour 28 exigences ; chaque exigence en a au moins
   un »), calculées sur le livrable. Je ne les attribue jamais à un agent comme s'il les avait dites.
5. **Pas de génération catalogue pour les écrans de livrable** : ils sont construits sur le livrable réel, ce qui est
   déterministe et sans coût. OpenUI reste réservé aux réponses de chat de Sophie et Marcus.
6. **Clic sur un acte terminé** : le fil défile jusqu'à l'acte et le panneau de détail ouvre son dernier livrable
   (pour les cas d'usage : la liste des 57 cas, chacun ouvrable).
7. **`/projects/new` remplacé** par le cadrage avec Sophie, et l'ancien tunnel gardé sur `/projects/new/casting`.
8. **Fil épinglé en bas** comme une conversation, lâché dès que le client remonte.
9. **Carte de consentement montrée seulement si l'exécution vit ou attend à une porte** : une exécution terminée n'a
   plus d'appel à consentir.
10. Mes GET sur 8023 ont pu écrire des lignes d'audit ou de journal dans `dh_ui_db` (lu, non vérifié ligne à ligne).
    Les écritures voulues de la scène 04 sont listées au §2.4.

## 7. Erreurs (les miennes, dites platement — règle 7)

- **Fuseau** : j'ai lu les heures sans fuseau de `state_history` en heure locale, ce qui décalait les actes d'une
  heure à Paris. Corrigé test rouge d'abord, avec `TZ=Europe/Paris` (`dbdb2ba`).
- **500 sur `consommation-opus`** en base réelle (table non migrée) : je ne l'avais pas prévu. Corrigé test rouge
  d'abord (`5e308e5`).
- Une erreur d'arithmétique dans l'un de mes tests (18 min au lieu de 17 min 53,1 s), corrigée avant le commit.
- Erreurs ESLint dans mes premiers fichiers : exports mêlés avec react-refresh, refs lues au rendu, setState dans un
  effet. Corrigées ; 0 aujourd'hui.
- Première capture : « useLang must be used within a LangProvider » sur les routes plein écran. Corrigé dans `App.tsx`.
- Trouvés **en relisant les captures**, tous introduits par moi (`b64a8e2`, `7fead2a`) :
  - l'en-tête affichait « build_sds (no LLM) » comme modèle ;
  - les types bruts `qa_qa_specifications` s'affichaient ;
  - la barre de saisie était transparente au-dessus du fil ;
  - le fil s'ouvrait en haut ;
  - l'atelier s'ouvrait au bas du tableau ;
  - l'analyse portait le numéro « II » comme les cas d'usage ;
  - un agent en cours sans message disparaissait ;
  - l'extrait du cadrage était le paragraphe entier (972 caractères) ;
  - le produit cité en clair (« Service Cloud ») n'était pas repris.
- **Test rouge non retrouvé** pour `etatsAtelier` : le journal montre le test écrit avant le code, mais pas son
  exécution en rouge. J'ai compensé après coup par deux mutations (filtre rôle, filtre agent), toutes deux tuées.
  C'est une preuve plus faible qu'un rouge d'abord, et je le dis.
- **Régression dans la suite serveur** : ma clé étrangère `opus_consent_complements → opus_consents` faisait échouer
  le test de descente de la migration 023c (DependentObjectsStillExist). Je l'ai vue dans la suite complète, pas
  avant. Corrigé dans `8874bd9` : le test suit l'ordre de la chaîne Alembic (030s descend avant 023c). Aucune
  migration n'est modifiée et l'assertion est inchangée.
- Nettoyage : un `pkill -f` sur le motif de mon Vite a aussi tué le shell qui le lançait, parce que sa propre ligne
  de commande contenait le motif. Vérifié ensuite : seuls mon Vite 3023 et ce shell ont été arrêtés. Le Vite de
  dh-ui-frontend (pid 1493255) et les unités dh-ui-backend, dh-ui-worker et dh-ui-frontend sont restés actifs.
  Mon 8023 a été arrêté par son pid réel, et `/tmp/uis_8023.env` (secrets) a été détruit avec `shred -u`.
- Mesure de référence pytest : trois tentatives ratées avant la bonne.
  1. Mauvais mot de passe de base.
  2. Arrêt à la limite de 10 min.
  3. Archive serveur seule, alors qu'un test lit un fichier du front.

  La quatrième, sur une archive complète, est la référence ci-dessus.

## 8. Coût Anthropic

**0 $.** Aucun appel de génération Anthropic. Le seul tour de modèle de la mission (scène 04, plus le classifieur de
Sophie) est passé par `nemotron-bolt` sur 127.0.0.1:18084. Vérifications :
- `llm_interactions` de 193 ;
- journal de 8023 : 3 lignes « LLM Request », toutes `provider=gpu_nemotron/nemotron` ;
- 0 occurrence de `api.anthropic.com`.

Budget autorisé : 2 $.

## 9. Ce qui n'a pas été fait, et pourquoi

- Rien n'est poussé ni déployé (consigne).
- Aucun redémarrage de dh-ui-backend, dh-ui-worker ou dh-ui-frontend. Rien n'a été écrit dans `wt-ui-adaptative`,
  `wt-routeur`, `digital-humans-production` ou `digital_humans_db`.
- La pause d'exécution et la lecture du supplément par le routeur ne sont pas écrites (zone F1 et routeur, §5).
- Le rapport Telegram n'a pas été envoyé : le jeton du bot était invalide (401) au rapport précédent, et l'envoi publie
  vers un service externe sans validation humaine.
