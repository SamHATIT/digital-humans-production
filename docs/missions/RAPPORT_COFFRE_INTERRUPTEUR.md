# Rapport — Le coffre Salesforce derrière un interrupteur, comparé au RAG

Session Claude Code autonome, sans humain pour répondre, nuit du 04 au 05/12/2026 (22:55 → 04:40 UTC).
Worktree `/root/workspace/wt-ui-adaptative`, branche `ui/interface-adaptative`, partie de `8129f2e` (+ la fiche
`ae99099`). **Rien n'a été poussé ni fusionné.**

Je n'ai touché ni à `/root/workspace/digital-humans-production` (seul son venv a servi d'interpréteur, comme aux
lots précédents), ni à `digital_humans_db`, ni aux unités `digital-humans-*`, ni au Spark (appels d'inférence
seulement), ni à Salesforce, ni au coffre (lu, jamais écrit : `git -C coffre status` propre en fin de session).
**Aucun appel de génération aux modèles Anthropic.** Réserve, la même qu'au lot B2 : à chaque démarrage, le backend
et le worker de test passent par `capability_resolver` (MOD40, mode `warn`, préexistant), qui **liste** les modèles
Anthropic (`GET /v1/models`, lu dans le code, non exécuté isolément) ; le journal le montre aux 4 démarrages que
j'ai provoqués (23:22:50, 23:23:36, 23:47:20, 23:47:53). Ce sont des appels de liste, sans génération ni coût.
Vérifié aussi pendant K5 : aucune connexion ouverte vers `2607:6bc0::` (api.anthropic.com) ; les connexions HTTPS
sortantes du worker allaient vers OpenAI (embeddings du RAG) et Hugging Face.

Discipline : « vérifié » = exécuté, sortie constatée ; sinon « lu, non exécuté ».

| Commit | Objet |
|---|---|
| `690a460` | K3 : référence à l'octet des contextes RAG (112 captures), capturée **avant** toute modification |
| `14997aa` | K2 : interrupteur `DH_SOURCE_CONNAISSANCE` (`rag` / `coffre` / `mixte`), service du coffre, démarrage qui refuse |
| (suivants) | K4 : scripts, questions, résultats ; K5 : preuves ; CHANGELOG et ce rapport |

---

## Recommandation pour le passage du 05/12 : `rag`

**Garder `rag` (interrupteur coupé, comportement identique à l'octet).** Ne passer ni à `coffre` ni à `mixte` le 05/12.

Ce qui fonde la recommandation (K4 ; juge Inkling, **indicatif**) :

| Mesure | Coffre | RAG | Lecture |
|---|---|---|---|
| Vue réaliste, ce que voient les agents (54 paires) | 26 | 26 | égalité : la troncature des agents à 1 200–2 000 car. et leurs requêtes constantes dominent |
| Vue potentiel, extraits 1 500 (94 paires) | 31 | 61 | RAG devant, **même sur les questions couvertes** (25 contre 44) |
| Variante Apex, extraits 6 000 (40 paires) | **29** | 9 | le coffre l'emporte à nouveau (02/12 : 28 contre 10), mais avec un contexte 4 fois plus long |
| Latence médiane d'une recherche | 1 à 10 ms | 37 à 66 s | environ quatre ordres de grandeur d'écart (reranking du RAG sur CPU) |
| Couverture (réaliste) | Aisha 0/6, Olivia 2/6 | — | trous réels : requête data constante, BR en français |

- **`coffre`** n'apporte aucun gain mesuré dans le produit tel qu'il est aujourd'hui (26 contre 26). Il retirerait
  tout contexte à Aisha et à quatre BR sur six d'Olivia. Son seul bénéfice certain est la latence : ~44 s de moins
  par appel d'agent, et ~4 300 jetons d'entrée de moins pour Marcus (K5).
- **`mixte`** retient le coffre précisément là où, avec des extraits de 1 500, Inkling préfère le RAG (§4.2). Il
  garde aussi les ~40 s du RAG sur environ la moitié des appels. Rien ne le justifie cette nuit.
- **Ce qui ferait changer d'avis**, dans cet ordre :
  1. lancer `k4/juger_anthropic.py --lancer` (estimation affichée sans `--lancer`), pour confirmer ou infirmer
     Inkling ;
  2. rendre `EXTRAIT_MAX` réglable et refaire la variante face à un RAG de même taille ;
  3. lever la troncature et construire des requêtes à partir de la tâche, côté agents (hors périmètre de cette fiche).
  Si 1 et 2 confirment la variante, `coffre` avec des extraits de 6 000 devient le bon choix pour Diego, et la
  latence plaide pour lui partout ailleurs.

**Risques si l'on bascule quand même** :
- trous de couverture (data, BR en français) : chaque agent touché reçoit un contexte vide, signalé comme tel ;
- +212 à +233 Mo de mémoire par processus (backend et worker) ;
- 17 à 18 s de construction de l'index au démarrage, en tâche de fond ; le serveur répond pendant ce temps ;
- un coffre absent ou vide arrête le démarrage (c'est voulu, règle 6) ;
- `DH_COFFRE_PATH` devra être posé là où l'on bascule (l'environnement de production n'a pas été lu cette nuit).

---

## 0. Suite de tests : référence et résultat final

Commande, depuis `backend/` : `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url)
/root/workspace/digital-humans-production/backend/venv/bin/python -m pytest tests/ -q -p no:cacheprovider`
(sorties : `docs/missions/preuves-coffre/suite_complete.txt`).

| Mesure | Arbre | Résultat |
|---|---|---|
| Référence (re-mesurée, règle 4) | extraction propre de `8129f2e` (`git archive`, `/tmp/coffre_ref`) | `1455 passed, 57 skipped, 7 xfailed`, code 0 |
| Final 1, machine chargée (récupération K4 en parallèle) | `14997aa` | `1 failed, 1512 passed, 29 skipped, 7 xfailed`, code 1 |
| Final 2, machine peu chargée | `14997aa` | **`1513 passed, 29 skipped, 7 xfailed`, code 0** |

Écarts, expliqués :
- **+30 passés** : les 28 tests de `test_coffre_interrupteur.py` et les 2 de `test_coffre_reference_contextes_rag.py`.
- **−28 ignorés / +28 passés** : ces 28 tests (lots B et B2, validateur OpenUI) s'ignorent quand
  `frontend/node_modules` manque, ce qui est le cas de l'extraction `git archive`. Vérifié : sur le sous-ensemble
  `-k "openui or lot_b2 or cache_1h or lot_b_ or vues"`, la référence donne `37 passed, 28 skipped` (26 lignes
  `SKIPPED … validateur OpenUI absent (frontend/node_modules…)`), le worktree `65 passed, 0 skipped`.
  Bilan : 1455 + 28 + 30 = 1513.
- **L'échec du premier passage** : `test_vague1_b_bill01_reservation_atomique.py::test_n_debits_simultanes_pour_un_solde_de_n_moins_un`,
  `InvalidRequestError('This session is provisioning a new connection; concurrent operations are not permitted')`.
  C'est un test de concurrence ; il a échoué pendant que la récupération K4 occupait ~4 cœurs. Lancé seul : 3 fois
  vert dans le worktree, 3 fois vert dans la référence ; vert dans le passage complet à froid. Le lot ne touche à
  aucun code de crédits (`git diff 8129f2e --stat` : `main.py`, `rag_service.py`, `sophie_concierge_service.py`,
  `worker.py`, `coffre_service.py`). Je le classe **instable sous charge, préexistant** — non prouvé au-delà.

---

## 1. K1 — Cartographie (règle 5), avant de concevoir

Tout ce qui suit est **lu dans le code** (grep des appelants) ou **mesuré** (commande citée). Les mesures sur le coffre
sont faites sur `/root/workspace/coffre-sf/coffre` (dépôt lu, rien écrit).

### 1.1 Appelants du RAG

Commande : `grep -rn "query_rag\|query_collection\|get_salesforce_context\|get_code_context" backend/app backend/agents`.

| Appelant | Fonction | Agent / collections (registre) | Requête | Taille demandée | Usage dans le prompt |
|---|---|---|---|---|---|
| Olivia `_get_rag_context` (mode `generate_uc`) | `get_salesforce_context` | `business_analyst` → business, operations | `Salesforce {category} {title} {description}`[:500], tirée de la BR (souvent **en français**) | 5 | tronqué à **1 200** car. (lot de 2 BR) ou 1 500 (BR seule) |
| Marcus `_get_rag_context` (mode `design` seulement) | `get_salesforce_context` | `solution_architect` → technical, operations, business | objets standard détectés dans les UC + résumé, sinon requête générique | 8 | **non tronqué** (médiane mesurée en base : ~21 500 car.) |
| Diego (`spec`, `build`) | `get_salesforce_context` | `apex_developer` → apex, technical | constante : « Apex best practices bulkification governor limits security » | 3 | 2 000 (spec) / 1 500 (build) |
| Zara (`spec`, `build`) | idem | `lwc_developer` → lwc, technical | constante : « LWC best practices wire events accessibility » | 3 | 2 000 / 1 500 |
| Raj (`spec`, `build`, `build_v2`) | idem | `admin` → operations, technical | constante (relations, validation rules, objets standard) | 5 | 2 000 / 1 500 |
| Elena (`spec`) | idem | `qa_tester` → technical, operations, apex | constante : « Apex testing best practices » | 3 | 2 000 |
| Jordan (`spec`) | idem | `devops` → technical, operations | constante : « Salesforce DevOps CI/CD SFDX deployment » | 3 | 2 000 |
| Aisha (`spec`, `build`) | idem | `data_migration` → technical, operations | constante : « Salesforce data migration data loader ETL » | 3 | 2 000 / 1 500 |
| Lucas (`sds_strategy`, `delivery`) | idem | `trainer` → business, operations | constante : « Salesforce training best practices user adoption » | 3 | 1 500 |
| Concierge de Sophie (`_recherche_rag`) | `query_collection` ×2 | business, technical, **public seulement** | message du visiteur | 3 par collection, sans reranking, 8 s max | 6 000 car. max |
| `get_code_context` | — | apex / lwc | — | — | **aucun appelant** dans `app/` ni `agents/` |
| Sophie (agent PM), Emma | — | — | importent le RAG, **ne l'appellent pas** (`rag_context=None`) | — | — |

Constats :
- **Les agents ne voient qu'un extrait.** Sept agents sur neuf coupent le contexte à 1 200–2 000 caractères, en-tête
  compris : en pratique **un extrait, parfois deux**. Seul Marcus reçoit tout.
- **Sept requêtes sur neuf sont des constantes** : le contexte de Diego est le même quelle que soit la tâche. Seules
  Olivia (BR) et Marcus (objets détectés) interrogent avec le contenu du projet.
- **Le RAG n'a pas toujours servi** (mesuré dans `llm_interactions` de `dh_ui_db`, prompts contenant
  `CONTEXTE EXPERT SALESFORCE`) : 0 sur 374 appels d'avril à septembre 2026, 117 sur 117 en novembre. L'exécution
  182 est marquée `degraded: rag_unavailable` (« collection apex : NomicBertModel … get_extended_attention_mask »).
- Olivia et Lucas ne tracent pas leur contexte (`rag_context=None` dans `_log_interaction`) : on ne le lit que dans
  le prompt.

### 1.2 Ce que couvre le coffre, face au RAG et aux agents

Mesures (`docs/missions/preuves-coffre/couverture_coffre_par_agent.txt`, script `/tmp/coffre_k4/couverture_agents.py`) :

- **18 758 fiches `.md`** hors `_exclus` (3 932 fiches) et `.obsidian` — la fiche de mission dit 22 690 : c'est le
  total **avec** `_exclus` (18 758 + 3 932 = 22 690). 18 441 sont indexées : 12 `verification: rejet` et 305 pages
  `type: index` (listes de liens) écartées. 250 fiches `a_relire` sont gardées.
- Le coffre est **la documentation développeur** de developer.salesforce.com : 12 233 `api_reference`, 3 385 guides,
  1 989 `feature`. Domaines principaux : field-reference 2 795, apex-ref 2 514, object-reference 2 001, Revenue
  Management 1 402, Data 360 765, lwc 703, apex 597, apex-dev 568, Visualforce 509, Aura 502, composants Lightning 479,
  Tooling 361, REST 324, Metadata 323, B2B Commerce 309, CLI 301…
- Le RAG (Chroma `chromadb_v2`, compté en lecture seule dans SQLite) : technical 72 597, operations 40 441, business
  21 051, apex 21 735, lwc 6 032 chunks, tous `visibility: public`. Ses catégories : `reference_guide`, **`sales_cloud`
  6 750, `service_cloud` 3 019, `marketing_cloud` 2 221, `release_notes` 4 344**, `expert_books`, `community_synthesis`,
  `apex_code`, `test_class`, `lwc_code` 5 831. **C'est l'aide fonctionnelle (Sales/Service/Marketing Cloud), les
  notes de version, des livres d'experts et du code d'exemple**, que le coffre n'a pas.

| Agent | Besoin | Fiches du coffre dans ses domaines | Lecture |
|---|---|---|---|
| Diego (Apex) | Apex, SOQL, limites, événements | 8 799 (dont apex-ref 2 459, apex 597, apex-dev 558) | **couvert** (comparaison du 02/12 : coffre préféré 28/10) |
| Zara (LWC) | LWC, composants, sécurité | 1 911 (lwc 690, Aura 500, référence des composants 463) | couvert côté API ; pas de code d'exemple comparable à `lwc_code` (5 831 chunks du RAG) |
| Elena (QA) | tests Apex/LWC | 4 451 | couvert pour les tests unitaires ; **rien sur la recette fonctionnelle (UAT)** |
| Jordan (DevOps) | CLI, DX, Metadata API, déploiement | 1 163 (CLI 293, Metadata 289, DX 164) | couvert |
| Aisha (données) | Data Loader, Bulk API, LDV | 6 154 (dont Data Loader 52, Bulk/asynch 127, LDV 33) | partiel : beaucoup de référence d'objets, peu de méthode de migration |
| Raj (admin) | objets, champs, règles, profils, flows | 5 228 (surtout référence d'objets et de champs) | **faible pour la configuration déclarative** : titres « validation rule » 5, « permission set » 4, « page layout » 4, « record type » 7 |
| Marcus (architecte) | modèle de données, partage, intégration, produits | 10 697 | couvert côté plateforme ; **pas l'aide fonctionnelle Sales/Service Cloud** |
| Olivia (BA) | fonctionnel, objets standard | tout le coffre | **faible** : fiches développeur, en anglais, face à des BR souvent en français |
| Lucas (formation) | adoption, formation | tout le coffre | **pas couvert** : 7 titres « training / adoption / trailhead » |

(Correspondance des noms vérifiée dans `backend/config/agents_registry.yaml` : **Raj = admin**, Elena = QA,
Jordan = DevOps. Le `CLAUDE.md` du dépôt les présente autrement ; le registre fait foi.)

### 1.3 Documents propres à un projet

- Ils vivent **dans les mêmes collections Chroma** que le corpus public, marqués `visibility: private`, `project_id`,
  `document_id` (`ingest_document`, route `POST /projects/{id}/documents`). `filtre_visibilite(project_id)` rend
  « public OU (privé ET ce projet) ».
- **Ils ne sont pas dans le coffre** (le coffre est un corpus public, sans notion de projet).
- Mesuré : `project_documents` de `dh_ui_db` compte **0 ligne**, et le Chroma de test n'a **aucun chunk privé**
  (`visibility` : 161 856 `public`, 0 `private`). Le chemin « documents du projet » n'a donc pas de donnée réelle
  à servir cette nuit : il est prouvé par les tests (banc Chroma temporaire), pas par le passage réel.


## 2. K2 — L'interrupteur

Commit `14997aa`. Fichiers : `backend/app/services/coffre_service.py` (nouveau), `rag_service.py`,
`sophie_concierge_service.py`, `main.py`, `workers/worker.py`. **Aucun agent modifié** (`git diff 8129f2e --stat --
backend/agents` vide).

### 2.1 Réglages

| Variable | Valeurs | Défaut | Refus au démarrage |
|---|---|---|---|
| `DH_SOURCE_CONNAISSANCE` | `rag`, `coffre`, `mixte` (casse et espaces exacts) | `rag` si absente | toute autre valeur (`Coffre`, `rag `, `true`, `1`…) |
| `DH_COFFRE_PATH` | dossier du coffre | aucun (pas de chemin absolu dans le code) | en `coffre`/`mixte` : absent, introuvable, ou sans fiche hors `_exclus`/`.obsidian` |
| `DH_COFFRE_SEUIL_COUVERTURE` | 0 à 1 | 0,5 | non numérique ou hors bornes (en `coffre`/`mixte`) |

En mode `rag`, le coffre n'est ni lu ni vérifié : un `DH_COFFRE_PATH` faux n'arrête rien (test
`test_mode_rag_ne_lit_pas_le_coffre`). La vérification est appelée **en premier** dans `startup_event` (backend) et
dans `startup` (worker) ; elle ne lit qu'un nom de fichier. L'index se construit ensuite dans un thread
(`asyncio.to_thread(prechauffer)`), hors du chemin du démarrage (leçon A6 : uvicorn n'ouvre le port qu'à la fin du
startup).

### 2.2 Le coffre côté recherche

- **BM25** (k1 = 1,4, b = 0,75), pondération reprise du 02/12 : titre ×3, `noms_api` ×2, corps. Listes inversées en
  tableaux numpy ; seul l'extrait borné de chaque fiche reste en mémoire.
- **Extrait** : titre + Essentials + Facts + Edge cases + Example, sans Related ni Source, **1 500 caractères au plus**,
  troncature dite (`[… fiche tronquée : N caractères omis]`).
- **Couverture** d'une requête par une fiche : part du poids IDF des mots de la requête que la fiche contient (un mot
  absent du coffre, typiquement un mot français, compte avec le poids maximal). Une fiche n'est servie que si sa
  couverture atteint le seuil (0,5).
- **Domaines par agent** (`DOMAINES_PAR_AGENT`, motif sur le champ `domaine`), comme le RAG choisit ses collections :
  apex, lwc, qa, devops, data, admin, architect ; Olivia, Lucas, Sophie : tout le coffre. Raison mesurée : sur tout
  le coffre, la requête réelle de Marcus ramenait « Data Models » du SDK mobile iOS, celle de Jordan une fiche
  « CI/CD Integration (Retired) ». La comparaison du 02/12 ne cherchait que dans les fiches Apex.
- **Mesures sur le coffre réel** (script `/tmp/coffre_k4/mesure_index.py`, sortie citée au commit) : 18 441 fiches,
  111 360 termes ; **construction 9,0 s** (18,3 s dans le backend réel, en parallèle du reste du démarrage) ;
  **+212 Mo** de RSS par processus (première version : +408 Mo, corps entiers gardés — corrigé avant commit) ;
  **0,4 à 1,1 ms** par requête (médiane de 5).

### 2.3 Les trois modes

| | `rag` | `coffre` | `mixte` |
|---|---|---|---|
| Connaissance générale | Chroma (public), reranking | fiches du coffre ≥ seuil | fiches ≥ seuil, puis RAG public (reranking) pour les places restantes |
| Documents du projet | Chroma (public OU privé de ce projet), mêlés au reste | Chroma, **privé ET ce projet seulement**, au plus la moitié des places, en premier | idem |
| Domaine non couvert | — | **dit** : journal `WARNING [CONNAISSANCE] le coffre ne couvre pas…`, `couverture.couvert = false`, phrase dans le prompt ; **aucun extrait du RAG** | dit, puis complété par le RAG (dit aussi : « complété par le RAG ») |
| Coût Chroma sans projet | embeddings + requêtes | **aucun** (test `…sans_projet_ne_touche_pas_chroma`) | seulement si le coffre ne remplit pas |

Documents du projet en mode coffre, exactement : pour chaque collection de l'agent, `get(where=privé ET project_id,
limit=1)` sans embedding ; si un document existe, requête Chroma avec ce seul filtre ; reranking ; au plus
⌈n/2⌉ extraits, placés en tête, source `projet:<fichier>`.

Forme rendue : `query_rag` garde ses clés (`documents`, `sources`, `context`, `count`, `scores`, `collections_used`)
et en ajoute (`source_connaissance`, `couverture`, `extraits`, `latence_ms`). `get_salesforce_context` garde son
cadre (`=== CONTEXTE EXPERT SALESFORCE (…) ===` … `=== FIN CONTEXTE EXPERT ===`). Chaque extrait porte sa source :
`--- Source: coffre:<fiche> (couverture: 0.83) ---`, `--- Source: projet:<fichier> (pertinence: …) ---`,
`--- Source: rag:<collection>:<source> (pertinence: …) ---`. Le concierge met `[coffre:<fiche>]` en tête de chaque
extrait. `get_code_context` (sans appelant) suit l'interrupteur aussi.

**Mode `mixte` — définition retenue** : « coffre d'abord, complété par le RAG au-delà du seuil » (exemple de la
fiche). Justification chiffrée : §4.

## 3. K3 — Preuves

| Preuve | Où | Résultat exécuté |
|---|---|---|
| Référence à l'octet capturée **avant** toute modification | `690a460`, `tests/fixtures/coffre_reference_contextes_rag.json` (112 captures : 4 portes du RAG, 11 types d'agents × 3 projets × reranking, `_get_rag_context` réel des 9 agents, concierge) | écrite sur `8129f2e` (`git diff app/ agents/` vide) ; verte sous `PYTHONHASHSEED=1,2,3` |
| Contrôle négatif : mode `rag` identique à l'octet | `test_mode_rag_contextes_identiques_a_l_octet_a_la_reference` | vert après le lot ; **rouge** si l'on ajoute une espace dans `=== FIN CONTEXTE EXPERT ===` (mutation avant commit) et si `rag` passe par le coffre (M6) |
| Rouge d'abord | `preuves-coffre/tests_rouges_avant.txt` | 24 failed, 3 passed sur une ébauche vide (les 3 verts : défaut `rag`, `rag` n'ouvre pas le coffre, cloisonnement mixte — attendus verts sans le code) |
| Valeur inconnue refusée | `test_valeur_inconnue_refusee_pas_devinee[6 valeurs]`, `test_demarrage_du_backend_arrete_sur_valeur_inconnue` (le service de notification n'est pas appelé) | vert ; M1 et M7 rouges |
| Coffre absent / vide refusé | `test_coffre_absent_refuse`, `test_coffre_vide_refuse` (seules des fiches dans `_exclus`), `test_demarrage_du_worker_arrete_sur_coffre_absent` | vert ; M8 rouge |
| La recherche ne bloque pas la boucle | `test_recherche_ne_bloque_pas_la_boucle` : recherche de 0,6 s de calcul Python ; battement de 10 ms ; **contrôle négatif dans le même test** (appel direct dans la boucle : écart > 0,5 s) ; via `rechercher_async` : écart max < 0,2 s | vert ; M3 rouge |
| Index construit une fois, sous verrou | `test_index_construit_une_seule_fois_sous_concurrence` (8 threads, 1 construction) | vert ; M4 rouge |
| Non-couverture dite, pas comblée | `test_mode_coffre_domaine_non_couvert_est_dit`, `test_fiche_partiellement_touchee_sous_le_seuil_n_est_pas_servie` | vert ; M5 et M9 rouges |
| Source citée | `test_mode_coffre_contexte_vient_du_coffre_et_du_projet`, `test_agents_inchanges_lisent_le_coffre` (vrai Diego) | vert ; M10 rouge |
| Cloisonnement des documents du projet | `…contexte_vient_du_coffre_et_du_projet` (PROJET-8 absent pour le projet 7), `test_mode_mixte_ne_sert_que_le_public_et_le_projet` | vert ; M2 rouge |

Mutations : `docs/missions/preuves-coffre/mutations.txt`. **M9 (seuil ignoré) a d'abord survécu** : mes requêtes
« non couvertes » ne touchaient aucune fiche, si bien qu'ignorer le seuil ne changeait rien. J'ai ajouté
`test_fiche_partiellement_touchee_sous_le_seuil_n_est_pas_servie` ; M9 est alors rouge.


## 4. K4 — Comparaison RAG / coffre par agent, sans Anthropic

**Protocole** (`docs/missions/preuves-coffre/k4/`, tableau complet et détail par question : `k4/rapport_k4.md`)
- 94 questions (`questions_k4.json`, construites par `questions_k4.py`) : les 40 questions Apex du 02/12 plus 6 par
  agent (Diego, Raj, Zara, Elena, Jordan, Aisha, Lucas, Olivia, Marcus), soit 148 paires selon les vues.
- Deux vues :
  - **« réaliste »** : le contexte que l'agent voit vraiment, c'est-à-dire le vrai `_get_rag_context` de l'agent,
    avec sa requête et sa troncature (1 200 à 2 000 caractères ; Marcus n'est pas tronqué) ;
  - **« potentiel »** : la question elle-même sert de requête, 5 extraits, protocole du 02/12.
- Génération par **Bolt** (`nemotron-bolt`), à température basse, avec la même consigne pour les deux sources.
  Jugement **à l'aveugle** par **Inkling** (`inkling2-mini`) : l'ordre A/B est tiré au hasard avec une graine fixe,
  le juge donne une note sur 10 et une préférence. **Ce résultat est indicatif.**
- Le jugement s'est terminé à 03:51 UTC, code 0. Il reste 2 erreurs du juge sur 148 paires (toutes deux en vue
  réaliste). 9 verdicts ont été obtenus au 3ᵉ essai, à température 0,6.

**Préférences d'Inkling, toutes questions** (exécuté : `comparer_k4.py rapport`, puis ventilation par couverture)

| Vue | Coffre préféré | RAG préféré | Égalité | Erreurs |
|---|---|---|---|---|
| réaliste (54 paires) | **26** | **26** | 0 | 2 |
| potentiel (94 paires) | **31** | **61** | 2 | 0 |
| potentiel, questions que le coffre couvre (71) | 25 | 44 | 2 | — |
| potentiel, questions non couvertes (23) | 6 | 17 | 0 | — |
| réaliste, questions couvertes (43) | 22 | 21 | 0 | — |

**Par agent** (coffre / RAG préféré ; couverture du coffre)

| Agent | Réaliste | Potentiel | Couverture réaliste | Couverture potentiel |
|---|---|---|---|---|
| Diego (apex) | 3 / 3 | 17 / 29 | 6/6 | 43/46 |
| Raj (admin) | 3 / 3 | 0 / 6 | 6/6 | 4/6 |
| Zara (lwc) | 2 / 4 | 2 / 3 (1 égalité) | 6/6 | 4/6 |
| Elena (QA) | 3 / 2 (1 erreur) | 1 / 5 | 6/6 | 5/6 |
| Jordan (DevOps) | 3 / 3 | 1 / 5 | 6/6 | 5/6 |
| Aisha (data) | 3 / 2 (1 erreur) | 2 / 4 | **0/6** | 3/6 |
| Lucas (trainer) | 3 / 3 | 2 / 3 (1 égalité) | 6/6 | 5/6 |
| Olivia (BA) | 2 / 4 | 3 / 3 | **2/6** | 2/6 |
| Marcus (architecte) | 4 / 2 | 3 / 3 | 6/6 | **0/6** |

**Latence et taille** (médianes de la récupération ; mesurées sur ce VPS, en CPU)
- Coffre : de 1 à 530 ms selon l'agent, généralement moins de 10 ms. RAG : de 37 à 66 s, à cause du reranking BGE
  sur CPU. Mixte : moins d'1 ms quand le coffre couvre ; 20 à 45 s quand le RAG doit compléter (49 questions sur 94).
- En vue réaliste, la taille vue est la même pour les deux sources (la troncature domine) : un extrait, parfois deux.
  Exceptions : Aisha et Olivia reçoivent du coffre un contexte quasi vide (253 caractères, la phrase « non couvert »).

### 4.1 Lecture

- **En vue réaliste, la source ne change presque rien** : 26 contre 26. C'est cohérent avec K1 : sept agents
  tronquent le contexte à un extrait, avec une requête constante. Ce que l'agent voit dépend plus de cette
  troncature que de la source.
- **En vue potentiel, le RAG l'emporte nettement** (61 contre 31), **y compris quand le coffre couvre la question**
  (44 contre 25). Le seuil de couverture n'a donc pas filtré les cas où le coffre perd : une fiche qui passe le seuil
  n'est pas pour autant une meilleure source que le RAG.
- **Diego** : 17 contre 29 sur 46 questions, l'inverse du 02/12. La variante du §4.4 l'explique pour l'essentiel.
- **Trous du coffre** :
  - Aisha : 0 sur 6 en réaliste, parce que la requête constante de l'agent data ne trouve rien dans les domaines data ;
  - Olivia : 2 sur 6, BR en français ;
  - Marcus : 0 sur 6 en potentiel, brief en français.

### 4.2 Ce que cela dit de `mixte`

Tel qu'il est défini (le coffre quand il couvre, sinon le RAG en complément), `mixte` retient la réponse du coffre
sur les questions couvertes. Or c'est précisément là qu'Inkling préfère le RAG, 44 fois contre 25 en vue potentiel.
**Estimé** (non généré) : `mixte` ferait au mieux comme le coffre sur 71 questions et comme le RAG sur 23, donc moins
bien que `rag` seul. En vue réaliste, il ferait jeu égal. Il coûterait les ~40 s du RAG sur environ la moitié des
appels. Aucune mesure ne le justifie cette nuit, avec des extraits de 1 500 caractères.

### 4.3 Coût en jetons

Mesuré en K5, sur deux appels de Marcus : le coffre fait économiser environ 4 300 jetons d'entrée par appel
`design` (2 994 caractères de contexte contre 24 862). Ailleurs, la troncature rend les tailles égales.

### 4.4 Variante : extraits de 6 000 caractères (40 questions Apex)

Exécuté (`variante_extrait.py recuperation | generation | jugement | resume`, terminé à 04:26 UTC, code 0). La
sélection est la même (domaines de Diego, seuil 0,5, 5 fiches), la consigne aussi (« potentiel »), le générateur
aussi (Bolt) ; en face, c'est la même réponse RAG. **Seule la borne de l'extrait change**, de 1 500 à 6 000
caractères.

| Extraits du coffre | Coffre préféré | RAG préféré | Erreurs juge | Note moy. coffre / RAG |
|---|---|---|---|---|
| 1 500 caractères (passage principal, ces 40 questions) | 16 | 24 | 0 | — |
| **6 000 caractères** | **29** | **9** | 2 | 8,33 / 7,01 |
| rappel 02/12 (fiches `apex-*`, ≤ 6 000, Sonnet + Opus) | 28 | 10 | — | — |

- Avec des extraits de 6 000 caractères, **on retrouve le résultat du 02/12**. La borne de 1 500 coupe les
  « Facts », ce qui explique l'essentiel de l'inversion, avec le même juge et le même générateur.
- **Confusion non levée** : le contexte du coffre fait alors 20 103 caractères en médiane, contre 4 765 pour le RAG,
  et les réponses tirées du coffre sont plus longues (1 422 caractères en médiane, contre 1 019). Un juge peut
  préférer le plus long. Il faudrait un RAG à taille égale pour séparer les deux effets ; ce n'est pas fait.
- Cela ne change pas ce que voient les agents aujourd'hui : leur propre troncature (1 200 à 2 000 caractères)
  s'applique après la source, quelle qu'elle soit. Le gain n'existe que si l'on relève à la fois la borne du coffre
  et la troncature des agents.
- Cinq verdicts ont été obtenus au 3ᵉ essai (température 0,6).


## 5. K5 — Passage réel limité, sur Bolt

**Conditions** (`docs/missions/preuves-coffre/k5/`)
- État trouvé (`etat_unites_avant.txt`) : `dh-ui-backend`, `dh-ui-worker`, `dh-ui-frontend` actifs depuis le
  03/12 22:50:17 UTC, environnement `DH_CHROMA_PATH=…/chromadb_v2` (+ `PYTHONPATH` pour le worker) ; `/health`
  répondait **503** (`chroma: stale … 86 910 s`).
- 23:22:44 UTC : backend et worker relancés avec les commandes de `env.sh` **plus**
  `-E DH_SOURCE_CONNAISSANCE=coffre -E DH_COFFRE_PATH=/root/workspace/coffre-sf/coffre`. Le frontend n'a pas été
  touché. Journal du backend : `[CONNAISSANCE] source=coffre … seuil=0.50` à 23:22:49, puis
  `index du coffre construit : 18 441 fiches … construction_s 18.309, memoire_octets 233 439 232` à 23:23:07 —
  le serveur répondait déjà (index construit dans son thread).
- Copie fraîche de l'exécution 186 par le script du lot A (`/tmp/lotA_scripts/copie_186.py`), puis
  `status=FAILED, last_completed_phase='phase2_5_emma'` (`preparer_k5.py`) pour que `POST /retry` (utilisateur 26,
  API du backend de test) reprenne en phase 3, Marcus. Rien d'autre n'est modifié.

| Mode | Exécution / projet | Reprise | Arrêt |
|---|---|---|---|
| `coffre` | 194 / 133 | `202 retrying from phase3` à 23:23:06 | annulée à 23:45:27 après `gap` (Marcus) |
| `rag` | 195 / 134 | `202 retrying from phase3` à 23:47:25 | annulée à 23:57:22 après les deux `design` |

Les deux exécutions finissent en `FAILED` (l'annulation d'un job en cours est marquée ainsi par le worker :
« Execution 194 annulee (timeout ou arret du worker) »).

**Lignes `llm_interactions`** (`execution_194_195_lignes.txt`, toutes `success = t`, Bolt)

| Ligne | Exéc. | Agent / mode | `rag_context` (car.) | Prompt (car.) | Jetons d'entrée | Durée (s) |
|---|---|---|---|---|---|---|
| 2327 | 194 (coffre) | marcus / design | **2 994** | 53 100 | 14 629 | 141,1 |
| 2328 | 194 (coffre) | marcus / design | **2 994** | 83 277 | 21 869 | 233,0 |
| 2335 | 195 (rag) | marcus / design | **24 862** | 74 968 | 18 973 | 257,3 |
| 2336 | 195 (rag) | marcus / design | **24 862** | 100 000 (plafond du journal) | 26 072 | 274,1 |

Contexte tracé, mode coffre (ligne 2327, en-têtes) :

    === CONTEXTE EXPERT SALESFORCE (source: coffre) ===
    Sources: coffre (2)
    Documents: 2
    --- Source: coffre:salesforce-large-data-volumes-bp--ldv-deployments-best-practices-searching (couverture: 0.55) ---
    # Searching
    --- Source: coffre:apex-dev--apex-triggers-bestpract (couverture: 0.53) ---
    # Trigger and Bulk Request Best Practices
    === FIN CONTEXTE EXPERT ===

Contexte tracé, mode rag (ligne 2335, en-têtes) :

    === CONTEXTE EXPERT SALESFORCE (RAG V3 + Reranking) ===
    Collections: technical, operations, business
    Documents: 8
    --- Source: malmqvist_anti_patterns (pertinence: 0.98) ---   (×2)
    --- Source: malmqvist_anti_patterns (pertinence: 0.93) ---   (×4)
    --- Source: malmqvist_anti_patterns (pertinence: 0.85) ---   (×2)

Lecture :
- **La source est citée dans le prompt tracé** : `coffre:<fiche>` en mode coffre ; c'est le critère de K5.
- Marcus demande 8 extraits ; **2 seulement passent le seuil** en mode coffre, et ils sont peu pertinents pour une
  conception de modèle de données (recherche en gros volumes, triggers). Le RAG rend 8 extraits d'**un seul**
  livre d'experts, par paires de même pertinence (doublons probables : le concierge note déjà « le corpus contient
  des doublons »). Aucun des deux contextes n'est bon pour cette requête ; le coffre coûte ~4 300 jetons d'entrée
  de moins par appel `design`.
- Je n'ai pas comparé la qualité des conceptions produites (hors critère, et un seul échantillon).
- Les experts (Elena, Jordan, Aisha, Lucas) n'ont pas été atteints : arrêt volontaire après Marcus pour libérer
  Bolt pour K4.

**Remise en état** (`etat_unites_apres.txt`) : 23:46 UTC, backend et worker relancés avec les commandes exactes de
`env.sh` (sans `DH_SOURCE_CONNAISSANCE` ni `DH_COFFRE_PATH`) ; `backend/.env` ne contient aucune des deux variables
(`grep -c` = 0). `env.sh etat` : trois unités actives, `/health` **200** (`chroma: up` — la relance a rafraîchi la
sonde qui était périmée au départ).


## 6. Non confirmé

- **Les préférences d'Inkling.** Un petit modèle local juge un domaine expert ; il est donné **à titre indicatif**.
  Il boucle dans son raisonnement sur une partie des paires (fins `length` à 12 000 et à 24 000 jetons) ; les
  verdicts obtenus au 3e essai (température 0,6) sont marqués `temperature` dans `jugement_inkling_k4.json`.
  Aucun contrôle de la fiabilité du juge (accord avec un juge fort) n'a été fait cette nuit : c'est l'objet de
  `juger_anthropic.py`.
- **L'inversion par rapport au 02/12** (28 contre 10 pour le coffre alors ; 16 contre 24 cette nuit, sur les mêmes
  40 questions) : on revient à 29 contre 9 en passant seulement la borne des extraits à 6 000 caractères (§4.4).
  C'est la cause principale, mais elle n'est pas isolée de la taille totale du contexte (20 103 contre 4 765
  caractères) ni de la longueur des réponses. Les autres différences restent non testées : générateur, juge,
  périmètre de recherche (fiches `apex-*` seules le 02/12), seuil (APEX-01 n'a aucun contexte du coffre cette nuit).
- **Le chemin « documents du projet »** n'a pas de donnée réelle (0 document dans `dh_ui_db`, 0 chunk privé) :
  prouvé par les tests sur un Chroma temporaire seulement.
- **La qualité des conceptions de Marcus** produites en K5 avec l'une ou l'autre source n'a pas été comparée.

## 7. Ouvert

1. **Requêtes constantes.** Sept agents sur neuf interrogent avec une phrase fixe. Le contexte ne dépend donc pas
   de la tâche, quelle que soit la source ; c'est la limite principale des deux systèmes, plus que le choix de la
   source. Hors périmètre (« ne toucher aucun agent »).
2. **Troncature à 1 200–2 000 caractères** dans les prompts de sept agents : un extrait, parfois deux, en-tête compris.
3. **Olivia et le français.** Le BM25 sur un coffre anglais ne couvre pas une BR en français (4 sur 6 non couvertes).
   Une traduction de la requête (ou des mots-clés extraits par le modèle) serait le correctif ; non fait.
4. **Taille d'extrait 1 500 et seuil 0,5** : la variante à 6 000 caractères inverse le résultat sur l'Apex (§4.4).
   La borne `EXTRAIT_MAX` est une constante du module : la rendre réglable, puis la mesurer avec un RAG de même
   taille, est la prochaine expérience.
5. **L'annulation ARQ n'arrête pas le thread de l'agent** : après l'annulation de l'exécution 195 (23:57:22), une ligne
   `emma / fix_instructions` (2337) a encore été écrite à 23:58:54, et le worker gardait une requête ouverte sur
   Bolt. Préexistant, constaté en passant.
6. **Mémoire** : +212 à +233 Mo par processus (backend et worker) en mode coffre ou mixte.
7. **Latence du RAG** : ~44 s médiane par recherche avec reranking sur ce VPS (CPU), à chaque appel d'agent ;
   le coffre : ~2 ms.
8. Le RAG rend des **doublons** (K5 : 8 extraits d'un même livre par paires de même pertinence) — déjà noté par le
   concierge ; non traité.

## 8. Non fait, et pourquoi

- **Jugement par Sonnet et Opus** : préparé (`k4/juger_anthropic.py`, sans `--lancer` il ne fait qu'estimer), non
  lancé — interdit cette nuit, à la main de Sam le 05/12.
- **Experts (Elena, Jordan, Aisha, Lucas) en passage réel** : non atteints en K5 ; arrêt volontaire après Marcus pour
  libérer Bolt (K4).
- **Correctifs côté agents** (requêtes construites depuis la tâche, troncature) : hors périmètre de la fiche.
- **Lint** : `ruff` n'est installé ni dans le PATH ni dans le venv ; non lancé.

## 9. Décisions prises seul

1. **Raj = administrateur**, Elena = QA, Jordan = DevOps : le registre fait foi contre le `CLAUDE.md`.
2. **Fiches ignorées** : `verification: rejet` (12) et `type: index` (305) ; `a_relire` (250) gardées.
3. **Domaines par agent** pour le coffre (motifs sur `domaine`), Olivia/Lucas/Sophie sur tout le coffre.
4. **Seuil de couverture 0,5**, extrait 1 500 caractères, BM25 du 02/12 : repris ou choisis, puis mesurés en K4.
5. **Non couvert = rien du coffre**, pas de fiche faible servie « pour avoir quelque chose » ; le prompt le dit.
6. **Documents du projet** : au plus la moitié des places, en tête ; filtre « privé ET ce projet » (pas le public).
7. **`get_code_context`** (sans appelant) suit quand même l'interrupteur, pour qu'aucun chemin ne lise le RAG en douce.
8. **K4 en deux vues** : « réaliste » (le vrai `_get_rag_context`, tronqué comme dans le prompt) et « potentiel »
   (protocole du 02/12). Mixte : contextes mesurés (latence, sources), réponses non générées ; sa qualité est
   **estimée** à partir des deux autres (coffre quand il couvre, RAG sinon).
9. **K5 par `/retry`** sur une copie de 186 mise en « échouée après Emma » : la seule façon, sans modifier le code,
   de rejouer Marcus par le vrai backend et le vrai worker. Arrêt par `/cancel` après les appels `design`.
10. **Jugement Inkling** : 3 essais par paire, le dernier à température 0,6 (boucles de raisonnement).

## 10. Erreurs commises pendant la session

- **Mesure mémoire d'abord trop lourde** : la première version gardait le corps entier des fiches (+408 Mo). Corrigé
  avant commit (extraits seulement, +212 Mo).
- **M9 a survécu** au premier passage de mutations (§3) : test ajouté.
- **`timeout 5400` trop court** sur la récupération K4 : coupée à 73/94, reprise (le script reprend où il s'arrête).
- **`pkill -f` a tué mon propre shell** (le motif figurait dans sa ligne de commande) ; les processus ont ensuite été
  arrêtés par PID. Aucun effet hors de mes scripts.
- **Plafond Inkling porté à 24 000 jetons** : n'a rien réglé et a ralenti le jugement d'environ 45 min ; revenu à
  12 000 avec un essai à température plus haute.
- Une commande d'affichage a imprimé dans ma sortie de terminal le mot de passe de la base de test (lecture de
  `backend/.env` par `grep`). Il n'a été écrit nulle part ailleurs (ni fichier, ni commit, ni rapport).

## 11. Nettoyage et état laissé

- **Environnement de test** remis comme trouvé (`k5/etat_unites_avant.txt` / `etat_unites_apres.txt`) : mêmes
  commandes que `env.sh`, sans `DH_SOURCE_CONNAISSANCE` ni `DH_COFFRE_PATH` ; `backend/.env` inchangé (aucune des deux
  variables). `/health` : 200 juste après la relance (23:46) ; revérifié à 04:40 : de nouveau **503**, `chroma: stale … 16 855 s`,
  comme dans l'état trouvé (base et Redis `up`). Unités : `DH_SOURCE_CONNAISSANCE`/`DH_COFFRE_PATH` absentes de leur
  environnement (`systemctl show`, 0 occurrence). Aucun processus K4 encore actif.
- **Base `dh_ui_db`** : deux copies de 186 ajoutées (projets 133 et 134, exécutions 194 et 195, `FAILED` après
  annulation), 12 lignes `llm_interactions` (2326–2337), toutes sur `nemotron-bolt`. Laissées pour Sam (comme aux
  lots A et B2).
- **Hors dépôt** : `/tmp/coffre_ref` (extraction de référence, avec une copie de `backend/.env`) — supprimé en fin de session (vers 03:55 UTC, vérifié : `ls` ne le trouve plus) ;
  `/tmp/coffre_k4/` (scripts d'appoint, journaux) laissé.
- Coffre : `git -C /root/workspace/coffre-sf/coffre status --short` vide, HEAD `e1fb427c` inchangé.
