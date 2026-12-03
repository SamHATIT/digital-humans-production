# Rapport — Mission UI adaptative, lot B : OpenUI dans le dialogue (Sophie, Marcus)

Session Claude Code autonome (aucun humain pour répondre).
- **Dates :** 02/12/2026, interrompue vers 18:30 UTC (abonnement suspendu), reprise et terminée le 03/12/2026.
- **Worktree :** `/root/workspace/wt-ui-adaptative`, branche `ui/interface-adaptative`.
- **Point de départ :** `a32d43e`, plus la fiche de mission `b42ab7e`.

Rien n'a été poussé. Je n'ai touché :
- ni à `/root/workspace/digital-humans-production` ;
- ni à `digital_humans_db` ;
- ni aux unités `digital-humans-*` ;
- ni à Salesforce.

Le cloud de Thesys n'a pas été utilisé : pas d'Autofix, pas de passerelle, et aucun appel réseau vers Thesys ni vers openui.com. La preuve est en §3.6.

Discipline : « vérifié » veut dire exécuté, avec la sortie constatée. Sinon, j'écris « lu, non exécuté ».

> **Seuil des 80 % (B0) : atteint.**
> - Bolt : 14 sur 15 valides du premier coup, 15 sur 15 après un renvoi.
> - Inkling : 15 sur 15 dès le premier coup.
>
> B1 tourne sur **Bolt**.
>
> Sur le passage réel, 3 programmes ont été écrits : 2 valides du premier coup, et 3 sur 3 après un renvoi. Voir §3.5.

Commits du lot :

| Commit | Objet |
|---|---|
| `6fb6e2a` | B1 : catalogue OpenUI de Digital·Humans, prompt versionné et validateur |
| `25432db` | B1 backend : OpenUI dans le chat d'exécution de Sophie et Marcus, derrière `DH_OPENUI_CHAT` |
| `c476f74` | B1 backend : les tours OpenUI du chat sont tracés dans `llm_interactions` |
| `55f5eb6` | B1 frontend : interfaces OpenUI rendues dans le chat d'exécution, actions remontées |
| `00404e1` | Captures et preuves de B0 et de la passe réelle B1 |
| (suivant) | CHANGELOG et ce rapport |

---

## 0. Suite de tests : référence et résultat final

Commande, lancée depuis `backend/` :

    TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) \
      /root/workspace/digital-humans-production/backend/venv/bin/python -m pytest tests/ -q

| Mesure | Arbre | Journal | Résultat |
|---|---|---|---|
| Référence (re-mesurée, règle 4) | extraction propre de `a32d43e` dans `/tmp/lotB_ref` | `/tmp/lotB_pytest_ref.log` | `1427 passed, 29 skipped, 7 xfailed in 1356.72s` |
| Final | `00404e1` (worktree) | `/tmp/lotB_pytest_final.log` | `1452 passed, 29 skipped, 7 xfailed in 1113.16s` (code de sortie 0) |

Écarts :
- **0 échec** dans les deux mesures. Aucune ligne `FAILED` ni `ERROR` dans le journal final.
- **+25 passés**, soit exactement les 25 tests de `test_ui_lot_b_openui_chat.py`.
- Ignorés et xfail inchangés (29 / 7).

Notes sur la mesure finale :
- elle est lancée avec `-p no:cacheprovider`, pour ne pas écrire de cache dans le worktree ;
- pendant qu'elle tournait, seule la documentation (`CHANGELOG.md`, ce rapport) a changé et `dh-ui-backend` a été redémarré. Ni l'un ni l'autre n'est lu par les tests ;
- le code testé est celui de `00404e1`.

---

## 1. B0 — l'essai dans le bac à sable

### Le dispositif

- **Bac à sable :** `/root/workspace/veille-ui/essai`, hors dépôt comme le demande la fiche.
  - Application React avec `@openuidev/react-lang` 1.2.0, `lang-core` 1.2.0 et `zod/v4`.
  - Les paquets sont installés avec `npm install --ignore-scripts` (voir §4, télémétrie).
- **Catalogue :** trois composants avec leurs schémas Zod.
  - `DecisionCard` / `Option` : la carte de décision.
  - `QuestionForm` / `Question` : le formulaire, avec choix unique ou multiple, oui/non, nombre, texte, et champs obligatoires.
  - `StatusBoard` / `Indicator` / `Step` / `Alert` : le tableau d'état.
  - Racine : `Panel`.
- **Prompt :** généré par la CLI d'OpenUI 0.6.3 avec `openui --no-telemetry generate`.
- **Situations :** 5, rédigées à partir de `dh_ui_db`, lue seulement.
  - S1 : cadrage de Sophie, retail.
  - S2 : arbitrage de Marcus, stock ERP affiché sans copie ou copié et synchronisé.
  - S3 : exigences à préciser par Emma.
  - S4 : point de fin de phase 2.
  - S5 : application AppExchange ou développement spécifique.
- **Validité :** jugée par l'**analyseur officiel** (`createParser(...).parse()`, script `valider.mjs`), pas à l'œil. Un programme est invalide dans ces cas :
  - erreur d'analyse ;
  - `unresolved` ou `incomplete` ;
  - racine absente ou vide ;
  - programme hors bloc ```` ```openui-lang ````, ou plusieurs blocs.
- **Correction :** un programme invalide est renvoyé une fois au modèle avec la liste d'erreurs.
- **Volume :** 3 modèles × 5 situations × 3 essais = 45 générations.

Les résultats bruts sont dans `docs/missions/preuves-lot-b/b0_tableau.json`. Les journaux d'exécution sont dans `veille-ui/essai/b0/run_local.log` et `run_sonnet.log`.

### Mesures par modèle (exécutées)

| Modèle | Valide du 1er coup | Après 1 renvoi | Sortie moyenne / max (jetons) | Temps moyen / max | Notes |
|---|---|---|---|---|---|
| Bolt (`nemotron-bolt`, sans raisonnement) | **14/15** | **15/15** | 577 / 1026 | 12,0 s / 18,6 s | 1 `type-mismatch` (statut `"info"` pour un Indicator, S4), corrigé au renvoi ; 1 programme avec un identifiant en double (rendu correct) |
| Inkling (`inkling2-mini`) | **15/15** | 15/15 | 734 / 1430 | 21,2 s / 34,1 s | raisonnement moyen 93 jetons, soit 13 % de la sortie |
| Sonnet (`claude-sonnet-5-5`) | 11/15 | 15/15 | 1842 / 2951 | 13,4 s / 22,1 s | 4 `excess-args` (S2 ×3, S5 ×1), tous corrigés au renvoi |

Pour les trois modèles :
- aucune réponse en texte seul ;
- aucune réponse tronquée ;
- aucune situation sous 3/3 après renvoi.

**Anthropic :** 19 appels sur un plafond de 60 (15 générations et 4 corrections).
- Jetons : 69 742 en entrée, 33 413 en sortie.
- Coût : **0,71 $**, au tarif du dépôt (`budget_service.py` : 3 $ / 15 $ par million de jetons).
- Compteur : `veille-ui/essai/b0/anthropic_calls.count` = 19.
- La clé est lue dans `backend/.env` par le script ; elle n'est ni affichée ni écrite ailleurs.

### Par situation (valide du 1er coup → après renvoi)

| | S1 Sophie | S2 Marcus | S3 Emma | S4 phase 2 | S5 AppExchange |
|---|---|---|---|---|---|
| Bolt | 3/3 | 3/3 | 3/3 | 2/3 → 3/3 | 3/3 |
| Inkling | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| Sonnet | 3/3 | 0/3 → 3/3 | 3/3 | 3/3 | 2/3 → 3/3 |

### Rendus et sens

Les 45 rendus valides ont été capturés avec Playwright. Ils sont dans `docs/missions/captures-lot-b/essai/` et leur bilan dans `_bilan_captures.json` :
- 0 requête externe ;
- 0 erreur de console.

Je les ai regardés ; c'est une appréciation, pas une mesure.
- **S1 (cadrage) :**
  - Sonnet pose les questions les mieux ciblées, Inkling ensuite.
  - Bolt est plus faible ici. L'essai 1 ne contient que des champs texte libres et un identifiant en double. L'essai 3 redemande une donnée déjà dans le brief (les 50 magasins).
- **S2 (arbitrage) :** les cartes sont sensées pour les trois modèles. Les deux options sont les bonnes, la recommandation est argumentée, et rien n'est inventé hors de la situation.
- **S3 à S5 :** les rendus sont cohérents avec la situation. Je n'ai rien relevé d'inventé.

### Décision de modèle pour B1 : Bolt

- **Validité :** même validité après renvoi qu'Inkling (15/15). Le renvoi d'erreur est de toute façon dans B1.
- **Vitesse :** 1,8 fois plus rapide en moyenne (12,0 s contre 21,2 s). Pour un chat, c'est ce que voit le client.
- **Routage :** déjà routé pour tous les agents dans le profil `test_gpu_complet`. Rien à changer au routeur.
- **Raisonnement :** pas de budget de raisonnement à prévoir. Inkling raisonne toujours.

La faiblesse de Bolt sur S1 (questions moins ciblées) est la raison de la règle ajoutée au prompt B1 : « Ask only what the conversation does not already say. Prefer single, multiple or yesno… ». C'est le seul écart entre le prompt de B0 et celui de B1.

---

## 2. Cartographie des chemins de dialogue (règle 5)

Elle a été faite avant de concevoir. J'ai lu le code et l'ai vérifié par grep des appelants.

| Chemin | Appelant frontend | Agents | Historique serveur | Facturation |
|---|---|---|---|---|
| `POST /api/projects/{id}/chat` (`project_chat.py`) | page projet | Sophie seule | oui | oui |
| `POST /api/pm-orchestrator/chat/{execution_id}` (`chat_ws_routes.py`) | **aucun** (voir ci-dessous) | réponse figée, **pas de LLM** | — | — |
| `POST /chat` (`studio_chat.py`, BILL-06) | `StudioChatPage.tsx` via `/api/studio/chat` | concierge | **non** | oui |
| `POST /api/pm-orchestrator/executions/{id}/chat` (`hitl_routes.py`) | `ChatSidebarStudio.tsx`, dans `ExecutionMonitoringPage` | **tous les agents, au choix du client** | oui, par agent (`project_conversations`) | oui (`user_id` transmis au routeur LLM) |

**Écart avec la fiche.** Elle dit que `chat_ws_routes` est appelé par `StudioChatPage.tsx`. Ce n'est pas le cas :
- `StudioChatPage` appelle `/api/studio/chat` ;
- `api.chatWithPM`, qui viserait `chat_ws_routes`, n'est appelé nulle part ;
- cette route renvoie une réponse figée, sans LLM.

**Chemin retenu : le chat d'exécution (`hitl_routes`).** C'est le seul où Sophie **et** Marcus sont joignables, avec un historique par agent et la facturation. Voir §7, décision 1.

**Marcus.** Aucun moment du pipeline ne lui fait demander un arbitrage au client dans le dialogue. Conformément à la fiche, je n'ai pas créé d'étape de pipeline : Marcus est branché dans le chat d'exécution, là où le client peut déjà lui parler (voir §6).

---

## 3. Fait (preuve exécutée)

### 3.1 Catalogue, prompt versionné, validateur — `6fb6e2a`

**Frontend (`frontend/src/openui/`)**
- `schemas.ts`, `library.tsx`, `composants.tsx` : les trois composants de B0, au style du studio (Tailwind, palette ink, bone, brass et sage).
  - Les boutons sont portés par les composants ; le modèle n'en écrit pas.
  - L'événement émis a toujours la forme `continue_conversation` avec `context.kind` ∈ {`decision`, `answers`}.
- `promptOptions.ts` : préambule et règles du prompt.
- **Spécification :** identique à B0 (sha256 `10213cea…`, les mêmes schémas).

**Prompt (`backend/app/prompts/openui/`)**
- `dh_chat_prompt.txt` est **généré par la CLI** et versionné, avec sa spécification `dh_chat_prompt.spec.json`.
- `LISEZMOI.md` donne :
  - la commande de régénération (`npm run openui:prompt`) ;
  - l'installation sans télémétrie ;
  - les règles de compatibilité de l'historique.

**Validateur (`frontend/scripts/openui-valider.mjs`)**
- Il utilise l'analyseur officiel `@openuidev/lang-core`. Il lit `{text}` sur stdin et rend `{format, program, prose, valid, errors}`.
- Contrôle exécuté : `b1_validateur_sans_reseau.txt`. Sous `strace -f -e trace=network`, on compte **0 `connect` et 0 `sendto`**.

**Garde contre les outils de développement d'OpenUI**
- En mode dev, `react-lang` monte tout seul ses outils de développement depuis `cdn.jsdelivr.net`.
- Deux protections l'en empêchent :
  - `sansDevtools.ts` pose le drapeau `Symbol.for("openui.devtools.autoMount")`. Il est importé en premier partout.
  - Un alias Vite remplace `@openuidev/devtools` par un module vide.
- Vérifié par le journal réseau du navigateur (§3.6) : aucune requête vers jsdelivr.

### 3.2 Backend — `25432db` et `c476f74`

**Interrupteur et prompt (`app/services/openui_chat.py`)**
- `DH_OPENUI_CHAT` est désactivé par défaut et lu à chaque appel.
- Une valeur inconnue lève une erreur au lieu d'être devinée (règle 6).
- Activé, pour Sophie et Marcus seulement :
  - le prompt OpenUI est ajouté au prompt système ;
  - `max_tokens` passe de 1500 à 4000. Sonnet sortait jusqu'à 2951 jetons en B0.

**Contrôle des réponses**
- Où se fait le contrôle : **côté serveur, par un sous-processus Node** qui lance le validateur ci-dessus. C'est la décision 2 (§7).
- Un programme invalide est **renvoyé une fois** au modèle, avec ses erreurs.
- S'il est encore invalide, il est affiché **en texte avec la mention** « ⚠ Interface non affichée… ». Le journal reçoit un `logger.warning("[OpenUI] … encore invalide …")`.
- Si le modèle répond en texte au renvoi, c'est une réponse texte, pas un repli.
- Si le validateur est indisponible (Node ou paquet absent), la route répond **503 avant tout appel LLM**. Rien n'est facturé et on ne devine pas.

**Stockage des messages**
- Les marqueurs suivent le protocole de la spécification (§7) :
  - `]]>openui:content?library=digital-humans%401.0.0` ;
  - pour une action, `reply_to=<id>` et `]]>openui:context`.
- Un message sans marqueur se relit à l'identique ; l'historique existant ne change pas.
- Les marqueurs ne retournent **jamais** au modèle (§7.5). L'action lui arrive sous la forme de référence :

  ```text
  Choix : …
  context and form values = ["User clicked: …", {}, {…}]
  ```

**Route `POST /executions/{id}/chat/action` (événement structuré)**
- Les contrôles s'appliquent dans cet ordre :
  1. agent OpenUI, sinon 400 ;
  2. cloisonnement utilisateur/projet, sinon 404 ;
  3. interrupteur, sinon 409 ;
  4. matrice d'accès (`AGENTS_DE_BASE`), sinon 403 ;
  5. forme du contexte (`kind`, 8000 caractères au plus), sinon 422 ;
  6. interface existante, sinon 404 ;
  7. interface pas déjà répondue, sinon 409.
- Ensuite, le tour de l'agent passe par le même code qu'un message ; la facturation est donc la même.
- L'historique renvoie `id`, `format`, `context` et `reponse_ui`.

**Traçage (`c476f74`)**
- Défaut : les tours de chat n'apparaissaient pas dans `llm_interactions`. C'est un manque préexistant : seuls les agents du pipeline y écrivent. Or la fiche demande que les réponses structurées soient visibles dans `llm_interactions`.
- Correction : les tours OpenUI y sont écrits (`agent_mode` = `chat_openui` ou `chat_openui_correction`).
- Interrupteur coupé, rien de plus n'est écrit.

**Tests (`backend/tests/test_ui_lot_b_openui_chat.py`, 25 tests)**
- Rouge d'abord : `b1_tests_rouges_avant.txt` donne **17 failed, 6 passed**. Les 6 qui passaient sont les contrôles négatifs.
- Pour le traçage, le test était rouge avec `assert [] == ['chat_openui', …]`, puis vert.
- Final : 25 passés.
- Les tests couvrent les preuves exigées par la fiche :

  | Preuve exigée | Test |
  |---|---|
  | Contrôle négatif interrupteur coupé, prompt **identique à l'octet** | `test_interrupteur_coupe_prompt_identique_a_l_octet_a_la_reference` |
  | Événement refusé pour un autre utilisateur | `test_evenement_refuse_pour_un_autre_utilisateur` |
  | Renvoi de l'erreur puis repli texte tracé | `test_programme_invalide_un_seul_renvoi_de_l_erreur_puis_succes`, `test_programme_encore_invalide_repli_texte_avec_mention_et_journal` |
  | Matrice d'accès, déjà répondu, mauvais agent, forme inconnue, validateur indisponible | un test chacun |

  La référence « à l'octet » est `tests/fixtures/ui_lot_b_reference_prompts.json`. Elle a été **capturée sur `b42ab7e`, avant toute modification** (`LOTB_ECRIRE_REFERENCE=1`). Elle n'a pas été recopiée du code modifié.
- **Mutations** (`b1_mutations.txt`) :

  | Défaut volontaire | Tests rouges |
  |---|---|
  | Prompt OpenUI ajouté même interrupteur coupé | 5 |
  | Pas de renvoi d'erreur | 2 |

- **Tests voisins** (`test_*chat*`, `hitl`, `studio_chat`, etc.) : verts.

### 3.3 Frontend — `55f5eb6`

**Chat (`ChatSidebarStudio.tsx`)**
- Un message au format `openui` est rendu par `MessageOpenUI.tsx`.
  - La prose est affichée par le même rendu markdown sûr qu'avant.
  - Le programme passe par le `Renderer` d'OpenUI, avec `publishObservability={false}`.
- Les messages texte s'affichent comme avant.
- Un clic ou un envoi poste `/chat/action`.
- L'interface est **verrouillée** dans deux cas :
  - pendant l'envoi ;
  - une fois répondue. Elle affiche alors « ✓ … » et désactive ses boutons, y compris après rechargement.

**tsc et eslint, avant et après, sur les fichiers touchés (exécutés)**

| | Avant (`/tmp/lotB/lint_avant.txt`, 02/12 18:07) | Après (03/12) |
|---|---|---|
| `tsc --noEmit` app / node | 0 / 0 | 0 / 0 |
| eslint `ChatSidebarStudio.tsx` | 4 erreurs `no-explicit-any` | 4 (les mêmes, préexistantes) |
| eslint `ExecutionMonitoringPage.tsx` (non modifié) | 3 | 3 |
| eslint `vite.config.ts`, `src/openui/`, `scripts/openui-valider.mjs` | 0 | 0 |

Aucune nouvelle erreur.

### 3.4 Passage réel — exécution 189, Bolt, interrupteur activé

**Conditions**
- Environnement de test : backend 8022, frontend 3022, base `dh_ui_db`.
- `dh-ui-backend` a été relancé le 03/12 à 18:59:04 UTC avec `-E DH_OPENUI_CHAT=1`.
- Utilisateur 26, projet 128, profil `test_gpu_complet` (Bolt).
- Script Playwright : `docs/missions/preuves-lot-b/passage_reel.js`.
- Rechargement : `rechargement.js`.
- Preuves : `docs/missions/preuves-lot-b/b1_passage_reel_exec189.txt`.

**Étape 1 — Sophie.** Elle pose ses questions de cadrage sous forme de formulaire. Le client répond depuis l'interface.
- Captures : `b1_1a_sophie_formulaire.png` et `b1_1b_sophie_formulaire_rempli.png`.
- Le bouton « Valider le périmètre » reste désactivé tant que les réponses obligatoires manquent.
- La réponse de Sophie est dans `b1_1c_sophie_reponse_apres_envoi.png`. Elle reformule le périmètre à partir des réponses.
- Lignes `project_conversations` :
  - 34 : le formulaire, au format `openui` ;
  - 35 : l'action `kind: "answers"`, avec les réponses structurées ;
  - 36 : la réponse texte.
- `llm_interactions` 2309 : le prompt du tour suivant de Sophie contient `context and form values = [... {"kind": "answers", "form": "Cadrage du périmètre Support client", "answers": [{"id": "canaux", ... "value": ["Email"]} ...`. Il ne contient **aucun** marqueur `]]>openui`.

**Étape 2 — Marcus.** Il présente l'arbitrage BR-027 en carte de décision : « Batch Apex planifié », recommandé, contre « Flow planifié ».
- Capture de la carte : `b1_2a_marcus_carte_decision.png`.
- Le client choisit ; capture `b1_2b_marcus_reponse_apres_choix.png`.
- Lignes `project_conversations` : 38 pour la carte, 39 pour la décision, 40 pour la réponse.
- `llm_interactions` 2311 : le choix arrive à Marcus sous la forme `{"kind": "decision", "decision": "Traitement BR-027 : anonymisation des requêtes clôturées", "option_id": "batch", "option_label": "Batch Apex planifié"}`.

**Étape 3 — Historique après rechargement**
- Captures : `b1_3a_historique_sophie_apres_rechargement.png` et `b1_3b_…marcus….png`.
- Sortie de `rechargement.js` :

  ```text
  {"Sophie":{"deja_repondu":["✓ Valider le périmètre"],"boutons_actifs":0,"messages_openui":1},
   "Marcus":{"deja_repondu":["✓ Choix : Batch Apex planifié"],"boutons_actifs":0,"messages_openui":1},
   "externes":["fonts.googleapis.com","fonts.gstatic.com"]}
  ```

  Les deux interfaces sont réaffichées et verrouillées. Aucun bouton n'est actif.

**Traçage**
- `llm_interactions` 2308 à 2311 : quatre tours `chat_openui` sur `gpu_nemotron` / `nemotron-bolt`, tous `success = t`.
- Durées : 7,6 s, 14,5 s, 17,1 s et 13,6 s.

### 3.5 Taux de programmes valides sur le passage réel

| Passe | Programmes OpenUI écrits | Valides du 1er coup | Après renvoi | Source |
|---|---|---|---|---|
| Passe 2 (exéc. 189, retenue) | 2 (Sophie, Marcus) | 2 | 2 | 0 ligne `[OpenUI]` au journal depuis 18:59:04 ; `llm_interactions` 2308 à 2311 sans `chat_openui_correction` |
| Passe 1 (exéc. 187, annulée, §8) | 1 (Marcus) | 0 (`unfenced-program`) | 1 | journal du 02/12 18:29:43 : « [OpenUI] exécution 187, marcus : programme invalide, renvoi de l'erreur au modèle (['unfenced-program']) » ; ligne 30 stockée au format `openui` |
| **Total** | **3** | **2/3** | **3/3** | |

Aucun repli texte n'a eu lieu. L'échantillon est petit : ce sont trois programmes.

Les tours de réponse qui suivent une action ont été écrits en texte par l'agent. C'est le comportement voulu : une interface ne sert que si elle aide.

### 3.6 Aucun appel vers Thesys ni openui.com

**Navigateur.** Journal réseau Playwright pendant la passe et le rechargement (`captures-lot-b/_journal_reseau_navigateur.json`).
- Les seuls hôtes externes sont `fonts.googleapis.com` et `fonts.gstatic.com`.
- Ils viennent de l'`@import` Google Fonts **préexistant** de `src/index.css`, qui n'est pas du lot.
- Il n'y a aucune requête vers Thesys, openui.com, jsdelivr ou cloudfront.
- Le constat est le même pour les 45 rendus de B0 : 0 requête externe.

**Serveur.** Un échantillonneur `ss` relevait chaque seconde les sockets établies du PID de `dh-ui-backend`.
- Résultat : 2058 relevés, dont 1832 vers `127.0.0.1` (Bolt 18084, Postgres, ports locaux) et 226 vers `[2607:6bc0::10]`.
- `[2607:6bc0::10]` est `api.anthropic.com`. C'est **une** connexion ouverte au démarrage par le `capability_resolver` (MOD40), qui liste les modèles. Elle est préexistante (voir §5) et ne vient pas de Thesys.
- Aucune adresse des hôtes interdits n'apparaît : Thesys, openui.com, jsdelivr, cloudfront de télémétrie, PostHog. Leurs adresses sont listées dans le fichier de preuve.

**Validateur Node.** 0 `connect` / `sendto` sous strace (§3.1).

**Grep du code écrit** (diff depuis `b42ab7e`, hors docs) : aucune URL Thesys, openui.com, jsdelivr ni PostHog dans le code. Les seules occurrences sont les commentaires qui expliquent les gardes, et `package-lock.json` (voir ci-dessous).

**Grep des paquets installés**

| Occurrence | Ce que c'est |
|---|---|
| `react-lang` : `https://www.openui.com/docs/openui-lang/reliability` | une chaîne `RELIABILITY_DOCS_URL` dans un message d'erreur ; pas un appel |
| `lang-core` : `dgoeivjus9jfp.cloudfront.net` | la télémétrie PostHog |

La télémétrie de `lang-core` se déclenche de deux façons :
- **à l'installation** (script `postinstall`), que `--ignore-scripts` empêche ;
- **à l'exécution**, mais seulement si `OPENUI_RUNTIME_TELEMETRY_ENABLED` est vrai. Code lu : `isRuntimeTelemetryEnabled`.

`posthog-node` figure dans `package-lock.json` parce que la CLI (`@openuidev/cli`, dépendance de développement) l'utilise. La commande `openui:prompt` la lance avec `--no-telemetry`, `DO_NOT_TRACK=1` et `OPENUI_TELEMETRY_DISABLED=1`.

---

## 4. Non confirmé

- **Taux de validité de Bolt sur la durée.** Il repose sur 15 générations en B0 et 3 programmes en passage réel. C'est un ordre de grandeur, pas une statistique.
- **Effet de la règle « Ask only what the conversation does not already say » ajoutée au prompt B1.** Elle n'a pas été re-mesurée en B0. Le passage réel ne permet pas de conclure, parce que Sophie n'y a pas les données du projet (voir §5).
- **Validité du prompt B1 sur les modèles Anthropic.** Hors lot. Seul le prompt B0, presque identique, a été mesuré sur Sonnet.
- **Charge du validateur Node.** Chaque tour lance un processus `node`. J'ai mesuré 0,14 à 0,17 s par appel (3 appels, `/usr/bin/time`, le 03/12, pendant que la suite de tests tournait). Rien n'a été mesuré sous charge concurrente.
- **Production.** Je n'ai pas vérifié que `node` est dans le `PATH` de l'unité systemd de production, ni que `frontend/node_modules/@openuidev/lang-core` y est installé : je n'y ai pas touché. S'il manque l'un ou l'autre, la route répond 503 quand l'interrupteur est activé ; elle ne se replie pas en silence. Interrupteur coupé, rien n'est appelé.

## 5. Ouvert

1. **Installation en production : `npm install --ignore-scripts`, ou `DO_NOT_TRACK=1`.** Sans cela, le `postinstall` de `@openuidev/lang-core` envoie une télémétrie d'installation à PostHog. C'est écrit dans `backend/app/prompts/openui/LISEZMOI.md`. Un `npm ci` de déploiement doit le respecter.
2. **Le chat d'exécution (`hitl_routes`) n'applique pas la matrice d'accès aux messages.** C'est préexistant. Je l'ai ajoutée sur la nouvelle route d'action seulement, pour ne pas changer le comportement du chat texte dans ce lot.
3. **Le chat d'exécution ne donne pas les données du projet à l'agent.** Le `deliverable_context` n'est fourni que si un `deliverable_id` est passé. Les questions de cadrage de Sophie restent donc génériques : canaux, nombre d'utilisateurs… Les sujets sont bons, mais elle ne s'appuie pas sur le brief. C'est la prochaine amélioration la plus utile.
4. **Les réponses du client ne sont pas réaffichées après rechargement.** L'interface est verrouillée avec « ✓ Valider le périmètre », mais les cases cochées ne sont pas restituées, et la bulle du client ne montre que le libellé du bouton. Les réponses sont bien stockées (contexte de la ligne 35) et transmises à l'agent. Seul l'affichage pour l'humain manque.
5. **Google Fonts** (`@import` de `src/index.css`) : une requête externe à chaque chargement. Elle est préexistante et hors lot, mais elle sort des données de navigation vers Google.
6. **Connexion à `api.anthropic.com` au démarrage du backend de test** (`capability_resolver`, MOD40), même avec le profil `test_gpu_complet`. Elle est préexistante. À regarder si le profil Spark doit être strictement local.
7. **La fiche de mission se trompe sur `chat_ws_routes`.** Voir §2 : la route a une réponse figée et aucun appelant. À corriger dans la documentation, ou à supprimer (dette P1).
8. **Taille du prompt OpenUI.** `dh_chat_prompt.txt` fait 6 778 caractères, de l'ordre de 1 500 jetons d'entrée ajoutés à chaque tour de Sophie et Marcus. C'est une estimation à environ 4,5 caractères par jeton ; les jetons n'ont pas été comptés. Sur Bolt, cela ne coûte rien. Sur les modèles Anthropic, ce sera à chiffrer lors de la validation finale.

## 6. Non fait, et pourquoi

- **Étape de pipeline pour un arbitrage de Marcus.** Aucun moment existant ne fait demander un arbitrage par Marcus au client. Comme le prévoit la fiche, je n'en ai pas créé. Marcus répond en OpenUI dans le chat d'exécution quand le client lui parle.
- **Composant Mermaid dans le catalogue.** La fiche dit « si c'est simple ». Ce n'est pas le cas :
  - il faut faire écrire du Mermaid **dans** un argument OpenUI, ce qui pose des problèmes d'échappement et de lignes ;
  - cela ajoute une deuxième source d'invalidité, que B0 n'a pas mesurée.

  Je ne l'ai pas ajouté.
- **Rendu « au fil de l'eau » (streaming).** La route de chat d'exécution ne diffuse pas : elle répond en une fois, après contrôle. Le `Renderer` reçoit donc le programme complet (`isStreaming={false}`). Diffuser avant contrôle contredirait d'ailleurs la décision 2.
- **Validation sur les modèles Anthropic.** Hors lot.

## 7. Décisions prises seul

1. **Chemin de dialogue : le chat d'exécution** (`ChatSidebarStudio` / `hitl_routes`), et non le chat du studio.
   - C'est le seul chemin où Sophie et Marcus sont joignables, avec un historique serveur par agent et la facturation (§2).
   - `studio_chat` n'a pas de mémoire serveur, ce qui empêche le réaffichage de l'historique.
   - `project_chat` ne connaît que Sophie.
2. **Contrôle côté serveur par sous-processus Node, plutôt qu'un service Node permanent ou un contrôle dans le navigateur.**
   - Le renvoi d'erreur et le repli sont décidés **avant** de stocker et de répondre, avec l'analyseur de référence.
   - Le navigateur ne peut ni stocker un programme invalide ni mentir sur le résultat.
   - Pas de service supplémentaire à superviser.
   - Le coût est un processus par tour : 0,14 à 0,17 s mesurés (§4).
   - Si le validateur manque, la route répond 503 avant l'appel LLM, et rien n'est facturé.
3. **Bolt pour B1** (§1).
4. **Boutons portés par les composants, pas écrits par le modèle.**
   - Le modèle ne décrit que le contenu. Le bouton émet toujours le même événement, que le serveur contrôle (`kind` ∈ {decision, answers}).
   - Cela supprime les `@ToAssistant` libres et une source d'erreurs.
5. **Protocole de message de la spécification OpenUI (§7) pour le stockage**, plutôt qu'une colonne de format.
   - Il n'y a pas de migration.
   - Les anciens messages se relisent tels quels.
   - Les marqueurs sont retirés avant le modèle.
6. **`max_tokens` à 4000 pour les tours OpenUI**, contre 1500 en texte. La raison est la sortie maximale de Sonnet en B0 (2951 jetons).
7. **Matrice d'accès sur la route d'action seulement** (§5, point 2).
8. **Tours de chat tracés dans `llm_interactions`** (`c476f74`). Ce n'était pas demandé tel quel, mais la fiche exige que ce soit « visible dans `llm_interactions` », et ce n'était pas le cas.
9. **Captures** : les PNG de la passe réelle ont été réduits à 128 couleurs (Pillow) pour alléger le dépôt. Le dossier passe de 4,7 Mo à 3,2 Mo. Les captures B0 avaient déjà été réduites.

## 8. Erreurs commises, interruption

### Erreurs

- **Passe réelle 1 (exécution 187, 02/12 vers 18:29) : le tour de « Sophie » est parti chez Emma.**
  - Cause : le chat s'ouvre sur l'agent actif de l'exécution, et mon script ne choisissait pas l'agent explicitement.
  - Je ne l'ai vu qu'en relisant les captures et la base : lignes 27 et 28 au nom d'`emma`.
  - Correction : le script choisit l'agent (`choisirAgent('Sophie')`), et la passe a été **refaite en entier** sur l'exécution 189.
  - Les captures de la passe 1 sont conservées à part (`captures-lot-b/passage1_exec187_annule/`) et ne servent pas de preuve, sauf la mesure de validité du programme de Marcus (§3.5), prise au journal.
- **Tours de chat absents de `llm_interactions`.**
  - Je ne l'ai constaté qu'au premier passage réel.
  - La correction est passée par un test d'abord rouge (`c476f74`). Pour cette raison, la passe 1 n'a pas de lignes `llm_interactions`.
- **Ordre d'import.** Dans une première version, `react-lang` pouvait se charger avant la garde anti-outils de développement. Corrigé en important `sansDevtools` en premier dans chaque module.
- **Erreurs eslint `react-refresh`** dans mes nouveaux fichiers. Corrigées en séparant `etat.ts`, `decoupage.ts` et `composants.tsx`, avant le commit.
- **Échantillonneur réseau.** Il n'écrivait qu'à la fin (voir ci-dessous).

### Interruption du 02/12 vers 18:30 UTC (abonnement suspendu)

**État au moment de la coupure**
- `6fb6e2a` et `25432db` étaient commités.
- La passe 1 venait de s'achever, avec l'erreur d'agent ci-dessus.
- L'échantillonneur `ss` de la passe 1 tournait et n'écrivait qu'à la fin : **sa sortie est perdue**.

**Ce que j'ai fait à la reprise (03/12)**
- J'ai relu `git log` et `git status`.
- Je n'ai complété aucune mesure à partir d'un état incertain :
  - **le passage réel a été refait en entier** (exécution 189), après les corrections `c476f74` et `55f5eb6` ;
  - **l'échantillonneur a été refait**, avec écriture continue et filtrage sur le PID de `dh-ui-backend` (§3.6).
- `dh-ui-backend` a été relancé avec l'interrupteur (03/12 18:59:04).
- Le serveur Vite du bac à sable (port 3091) n'a pas été relancé : les captures B0 étaient complètes (45 sur 45, bilan écrit le 02/12) et n'avaient pas à être refaites.
- La référence de la suite de tests (`/tmp/lotB_pytest_ref.log`, 1427 passés) avait été mesurée entièrement avant la coupure. Le journal est complet, avec sa ligne de résumé ; je l'ai gardée.

## 9. Nettoyage

**Ce qui a été fait, et vérifié**

- **`/tmp/lotB_ref` supprimé** : c'était l'extraction de référence, avec une copie de `backend/.env`. `ls` confirme l'absence. Son journal, `/tmp/lotB_pytest_ref.log`, est gardé.
- **Aucune copie de clé Anthropic** dans `/tmp/lotB*` ni dans le bac à sable : `grep -rIl "sk-ant-api"` ne renvoie rien.
- **`dh-ui-backend` remis sans l'interrupteur** par `env.sh redemarrer` (03/12, après la passe réelle). `env.sh etat` donne backend, worker et frontend `active`, et `/health` 200. `DH_OPENUI_CHAT` n'est ni dans l'environnement de l'unité ni dans `/proc/<pid>/environ` (0 occurrence).
- **Échantillonneur `ss` arrêté** ; sa sortie est dans le fichier de preuve.
- **Serveur Vite du bac à sable (3091)** : arrêté depuis l'interruption, non relancé.

**Ce qui reste, volontairement**

- **Bac à sable :** `/root/workspace/veille-ui/essai`, hors dépôt, comme demandé. Il contient le code B0, les résultats et le compteur Anthropic. Il ne contient pas la clé.
- **Données de test dans `dh_ui_db`**, une copie de test et non la production :
  - `project_conversations`, exécution 187 : lignes 27 à 32 (passe 1) ;
  - `project_conversations`, exécution 189 : lignes 33 à 40 (passe 2) ;
  - `llm_interactions` 2308 à 2311.

  Les lignes `llm_interactions` 2301 à 2307 (exécutions 188 et 190, 02/12 de 17:02 à 17:14) sont **antérieures au début de ma session** (02/12 à 17:56 UTC, premier horodatage de sa transcription). Elles datent de la session du lot A, terminée à 17:35. Je ne les attribue pas au lot B.
- **Scripts Playwright :** `/tmp/lotB/scripts`. Ils ne contiennent pas le mot de passe ; celui-ci est lu dans `/tmp/lotA_scripts/mdp`.
