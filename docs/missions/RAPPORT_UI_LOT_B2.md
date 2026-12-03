# Rapport — Mission UI adaptative, lot B2 : finition du dialogue OpenUI (contexte, langues, historique, cache)

Session Claude Code autonome, sans humain pour répondre.
- **Date :** 03/12/2026, de 22:00 à 23:30 UTC environ.
- **Worktree :** `/root/workspace/wt-ui-adaptative`, branche `ui/interface-adaptative`.
- **Point de départ :** `f7cfc54`, plus la fiche de mission `6023564`.

Rien n'a été poussé. Je n'ai touché :
- ni à `/root/workspace/digital-humans-production` ;
- ni à `digital_humans_db` ;
- ni aux unités `digital-humans-*` ;
- ni au Spark (lecture seule : arguments de vLLM et journaux du conteneur `vllm-bolt`) ;
- ni à Salesforce, ni au cloud de Thesys.

**Aucun appel de génération aux modèles Anthropic.** Une réserve : à chaque démarrage, le backend de test liste les
modèles Anthropic (`capability_resolver`, MOD40, préexistant, déjà relevé au lot B §5.6). Je l'ai redémarré trois
fois (22:28, 22:38, et à la remise en état) : ce sont trois appels de liste, sans génération ni coût.

Discipline : « vérifié » veut dire exécuté, avec la sortie constatée. Sinon, j'écris « lu, non exécuté ».

Commits du lot :

| Commit | Objet |
|---|---|
| `7626795` | Référence à l'octet des requêtes du pipeline, capturée **avant** toute modification |
| `e769bad` | Backend : contexte du projet (F1), prompt en partie fixe cachable + partie variable et palier (F4), réponses relues (F3) |
| `cd92c4a` | Trois défauts trouvés au passage réel : journal de correction perdu (défaut du lot B), langue des tours d'action, langue des libellés |
| `81bf495` | Frontend : écrans OpenUI bilingues (F2), réponses du client réaffichées (F3) |
| `5368526` | Script de mesure du cache Anthropic (non lancé), captures et preuves |
| `970b45d` | Script de mesure : second tour possible sur une autre exécution |
| (suivant) | CHANGELOG et ce rapport |

---

## 0. Suite de tests : référence et résultat final

Commande, lancée depuis `backend/` :

    TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) \
      /root/workspace/digital-humans-production/backend/venv/bin/python -m pytest tests/ -q -p no:cacheprovider

| Mesure | Arbre | Journal | Résultat |
|---|---|---|---|
| Référence (re-mesurée, règle 4) | extraction propre de `f7cfc54` dans `/tmp/lotB2_ref` | `/tmp/lotB2_pytest_ref.log` | `1452 passed, 29 skipped, 7 xfailed in 1341.90s`, code de sortie 0 |
| Final | `5368526` (worktree) | `/tmp/lotB2_pytest_final.log` | `1479 passed, 29 skipped, 7 xfailed in 981.43s`, code de sortie 0 |

Écarts :
- **0 échec** dans les deux mesures. Aucune ligne `FAILED` ni `ERROR` dans le journal final (`grep -c` = 0).
- **+27 passés** : exactement les 27 tests collectés dans `test_ui_lot_b2_contexte_cache.py` (26) et
  `test_ui_lot_b2_requetes_pipeline_reference.py` (1).
- Ignorés et xfail inchangés (29 / 7).
- Le code testé est celui de `5368526`. Le commit suivant, `970b45d`, ne touche que `backend/scripts/` (le script de
  mesure, qu'aucun test n'importe) : `git diff --stat 5368526 HEAD -- backend/app backend/tests` est vide.
- Pendant la mesure, l'environnement de test a été remis sans l'interrupteur (`env.sh redemarrer`) ; les tests
  n'utilisent pas ces services (base hermétique créée par la suite).

La référence n'a pas été reprise du rapport du lot B : elle a été mesurée, et elle tombe sur le même total (1452).

---

## 1. Fait (preuve exécutée)

### 1.1 F4 — prompt en deux parties, palier résolu, durée de vie réglable (`e769bad`)

**Constat de départ, vérifié.** La fiche disait « lu dans le code, à vérifier » :
- le chat d'exécution appelait `generate_llm_response` sans `execution_id` ni `subscription_tier`. Le palier n'était
  donc pas résolu, `_should_cache_system` rendait faux, et **aucun** tour de chat n'était mis en cache. C'est lu dans
  le code, puis confirmé par le test rouge `test_palier_resolu_pour_les_tours_openui` (`KeyError: 'subscription_tier'`) ;
- l'ordre du prompt était : profil avec le nom du projet, consigne de langue, puis prompt OpenUI. Un tel prompt
  change d'un projet et d'une langue à l'autre dès ses premières lignes.

**Changement**

- `openui_chat.parties_systeme` construit deux parties :
  - **fixe** : profil générique, où « Tu es en charge du projet "{project_name}" » devient « …du projet décrit dans
    la section « CONTEXTE DU PROJET » ci-dessous », suivi du prompt OpenUI ;
  - **variable** : `CONTEXTE DU PROJET`, nom du projet, contexte F1, consigne de langue.
- `hitl_routes._tour_agent` passe la partie fixe en `system_prompt`, la variable en `system_prompt_variable`, et
  `subscription_tier`. Le palier est celui du propriétaire du projet, c'est-à-dire l'utilisateur courant déjà
  vérifié : la même résolution que le pipeline (exécution → projet → utilisateur).
- Routeur (`llm_router_service`) :
  - nouveau champ `LLMRequest.system_prompt_variable`, à `None` par défaut ;
  - **Anthropic** : `system` devient deux blocs. Le point de cache (`cache_control`) est sur le premier seulement ;
    le second n'en a jamais. L'éligibilité (≥ 4 096 caractères) se mesure sur la partie fixe ;
  - **autres fournisseurs** (vLLM/Bolt, Ollama, OpenAI) : un seul message système, « fixe\n\nvariable » ;
  - `prompt_caching.ttl` dans `llm_routing.yaml` : `"5m"` (laissé tel quel) ou `"1h"`. Une valeur inconnue arrête
    le routeur au démarrage (règle 6). Le coût d'une écriture compte ×2 à 1 h, et ×1,25 à 5 min comme avant.
- `llm_service` : quand une partie variable existe, la directive de langue projet et l'état de la plateforme y vont,
  et non dans la partie fixe. Constat exécuté au passage : pour les types `pm` (Sophie) et `architect` (Marcus) du
  chat, `apply_platform_state` n'ajoute rien, car ces types ne sont pas dans les portées de `platform_state.yaml`.
  La référence capturée le montre : `pm`, 30 caractères, sans `PLATFORM STATE`.

**Tests (`tests/test_ui_lot_b2_contexte_cache.py`)**
- Rouge d'abord : `preuves-lot-b2/b2_tests_rouges_avant.txt` → **20 failed, 1 passed**. Le test qui passait est le
  contrôle négatif « interrupteur coupé ».
- Preuves demandées par la fiche :

  | Preuve | Test |
  |---|---|
  | Bloc fixe avec `cache_control`, bloc variable sans | `test_anthropic_deux_blocs_fixe_en_cache_variable_sans` (comparaison exacte de `kw["system"]`) |
  | Partie fixe identique d'un projet à l'autre et d'une langue à l'autre | `test_partie_fixe_identique_d_un_projet_et_d_une_langue_a_l_autre[sophie, marcus]` : deux projets, un message en français et un en anglais, `fixes[0] == fixes[1]` |
  | Palier résolu | `test_palier_resolu_pour_les_tours_openui` (`"pro"`) |
  | Durée de vie : 5 min par défaut, 1 h possible, inconnue refusée | `test_anthropic_duree_de_vie_1h_lue_dans_le_yaml`, `test_duree_de_vie_inconnue_refusee_pas_devinee`, `test_reglage_du_depot_laisse_a_5_minutes` |
  | Bolt : un seul message, fixe puis variable | `test_bolt_recoit_un_seul_message_systeme_fixe_puis_variable` |

- **Contrôle négatif 1 : appels du pipeline identiques à l'octet.**
  - `tests/test_ui_lot_b2_requetes_pipeline_reference.py`, avec la référence
    `fixtures/ui_lot_b2_reference_requetes_pipeline.json`.
  - La référence a été **capturée sur le code non modifié** (`LOTB2_ECRIRE_REFERENCE=1`, `git diff app/` vide) et
    commitée seule, avant tout changement (`7626795`).
  - Elle couvre la requête réellement construite :
    - kwargs de `messages.stream` pour Anthropic, dans cinq cas : cache éligible, trop court, sans cache, sans
      système, avec température ;
    - corps JSON envoyés à vLLM, Ollama et OpenAI ;
    - requête construite par `generate()` ;
    - kwargs transmis par `generate_llm_response` (état de la plateforme compris).
  - Le test compare l'égalité des objets **et** les octets de la sérialisation canonique. Vert après le lot.
- **Contrôle négatif 2 : interrupteur coupé, prompt identique à l'octet.** La référence du lot B
  (`test_interrupteur_coupe_prompt_identique_a_l_octet_a_la_reference` et ses variantes `0/false/off/""`) est verte.
  `test_interrupteur_coupe_ni_partie_variable_ni_palier_ni_contexte` vérifie en plus qu'aucun contexte n'est ajouté.
- **Mutations** (`preuves-lot-b2/b2_mutations.txt`) :

  | Défaut volontaire | Résultat |
  |---|---|
  | M1 `ttl` toujours écrit dans `cache_control` (pipeline modifié) | 2 rouges, dont la référence du pipeline |
  | M2 nom du projet dans la partie fixe | 2 rouges |
  | M3 BR supprimées non filtrées | 2 rouges |
  | M4 BR non filtrées par exécution | **survivait** (21 verts). J'ai ajouté au test une BR d'une autre exécution du même projet ; la mutation est ensuite rouge (1 failed) |

### 1.2 F1 — le contexte du projet (`e769bad`)

`app/services/contexte_projet_chat.py`, appelé **seulement interrupteur activé** :
- **Sophie** : le brief, puis les BR en lignes `BR-001 | MUST | <titre>`.
  - Le brief est pris dans le même ordre que l'extraction des BR : `business_requirements`, puis
    `requirements_text`, puis `description`.
  - Le titre est le début de l'exigence, coupé à 110 caractères.
- **Marcus** : les BR, puis le résumé de `architect_solution_design` : titre, objets standard et personnalisés,
  décisions de conception (`design_principles`) et risques. Quand rien n'existe, le texte le dit : « aucune
  conception enregistrée », « aucune exigence extraite ». Un livrable illisible est dit illisible, pas deviné.
- **Bornes** : 4 000 caractères pour le brief, 4 000 pour les BR, 3 000 pour la conception.
  - La troncature est **dite dans le texte** remis au modèle, par exemple « [… brief tronqué : N caractères sur M non
    montrés] » ou « [… K exigences sur 200 non montrées] ».
  - Elle est aussi dite **au journal** : `[Contexte chat] exécution X, agent : N caractères, ~J jetons estimés ;
    tronqué — …`.
  - Les jetons sont **estimés** à 4 caractères par jeton, et non comptés.
- **Cloisonnement** : le projet est celui que la route a déjà vérifié comme appartenant à l'utilisateur. Les BR sont
  filtrées sur ce projet **et** cette exécution, les BR supprimées sont exclues, et le livrable est filtré sur
  l'exécution. Tests : une BR d'un autre client et une BR d'une autre exécution du même projet sont absentes.

**Mesure sur les données réelles** (exécution 189, projet copie de 125, exécuté à blanc par
`scripts/mesure_cache_chat_anthropic.py`, `preuves-lot-b2/mesure_a_blanc.txt`) :

| Agent | Partie fixe | Contexte F1 | Partie variable totale | Tronqué |
|---|---|---|---|---|
| Sophie | 7 262 car. (~1 816 jetons est.) | 7 576 car. (~1 894 jetons est.) | 7 833 car. | non |
| Marcus | 7 114 car. (~1 779 jetons est.) | 6 026 car. (~1 507 jetons est.) | 6 283 car. | non |

Le journal du passage réel donne les mêmes chiffres, par exemple « [Contexte chat] exécution 191, sophie :
7576 caractères, ~1894 jetons estimés ; non tronqué ».

**Différence mesurée sur le passage réel.** Les questions de cadrage ont été comparées au lot B (exécution 189), même
brief, même message français. Le classement « déjà dans le brief » est **mon jugement**, à la lecture du brief
(`/tmp/lotB2/brief_projet130.txt`, identique au projet 125).

| Passage | Questions | Redemandent ce que le brief dit |
|---|---|---|
| Lot B, exéc. 189, français, sans contexte | 5 | **4** : canaux (le brief dit email), nombre d'utilisateurs (2 agents et 1 responsable), données existantes (comptes et contacts existent), activer Agentforce (objectif 6) |
| B2, exéc. 192, français | 10 | **3** en tout ou partie : « dans quelle org » (le brief dit l'org existante), « d'autres canaux au-delà de l'email » (le brief ne cite que l'email), « la sandbox est-elle la seule livraison » (le brief le dit) |
| B2, exéc. 193, anglais | 10 | **1** : « how many support agents and managers » (2 et 1 dans le brief). « Other channels later? » porte sur l'avenir, je ne le compte pas |

Les autres questions partent du brief et le précisent : le champ d'offre existe-t-il, les quatre files nommées
conviennent-elles, Agentforce est-il provisionné, SLA 4 h Enterprise mesuré 24/7, anonymisation automatique ou revue.
Sur l'exécution 192, Sophie cite les files, les SLA, Knowledge et l'anonymisation par leur nom. Ce n'est pas zéro :
3 questions sur 10 reviennent encore sur le brief en français.

### 1.3 F2 — écrans OpenUI dans les deux langues (`81bf495`)

Les textes portés par les composants passent par `useLang` / `t(en, fr)` :
- Arbitrage / Decision ;
- Choisir / Choose, Choisi / Chosen ;
- recommandé / recommended ;
- Recommandation : / Recommendation:, et le message envoyé « Choix : … » / « Choice: … » ;
- Questions, Oui / Yes, Non / No, Envoyer / Send, Réponses envoyées / Answers sent ;
- réponse(s) obligatoire(s) manquante(s) ;
- « Point d'étape » et les libellés des étapes ;
- erreur de rendu ;
- « ✓ retenu » / « ✓ chosen », et le résumé de la bulle.

**Avant / après sur le même historique** (exécution 189 du lot B, interface en anglais, script `verif_affichage.js`) :
- **avant** : frontend de `f7cfc54` servi à part. Libellés français dans l'interface anglaise : « Arbitrage »,
  « Recommandation : », « Oui », « Non » (`avant_affichage_exec189.txt`) ;
- **après** : les libellés des composants sont en anglais : « Decision », « Recommendation: », « Yes », « No »,
  « Chosen ». Ce qui reste en français est soit du texte écrit par le modèle (« Voici l'arbitrage », la
  recommandation), soit le libellé stocké de la réponse (« ✓ Choix : … », données du lot B). Le script en relève les
  extraits (`apres_affichage_exec189.txt`, `rechargement_b2.txt`, champ `extraits`).

**Contenu écrit par le modèle, vérifié sur le passage réel.** Ce n'était pas acquis ; trois défauts ont été trouvés
et corrigés (§1.5) :

| Exécution | Interface | Consigne reçue (`llm_interactions`) | Langue des réponses |
|---|---|---|---|
| 193 | anglais | « RESPONSE LANGUAGE: Reply in English » sur les 5 tours, 2316 à 2320 | anglais, questions et options comprises (captures `b2_en_exec193_*`) |
| 192 | français | « LANGUE DE RÉPONSE : Réponds en français » sur les 5 tours, 2321 à 2325 | français (captures `b2_fr_exec192_*`) |

### 1.4 F3 — réafficher les réponses du client (`e769bad` côté serveur, `81bf495` côté interface)

- **Serveur.** L'historique rend `reponse_ui = {message, context}`, où `context` est le contexte stocké de l'action.
  Test rouge d'abord : `assert {'message': 'Valider'} == {..., 'context': ...}` (`b2_f3_rouge_avant.txt`), puis vert.
- **Interface.**
  - Le formulaire répondu part des réponses stockées. Il les rattache par position si l'identifiant concorde, sinon
    par identifiant, et reste en lecture seule.
  - L'option retenue est **marquée** : « ✓ » et texte laiton.
  - La carte de décision encadre l'option retenue et l'étiquette « ✓ retenu ».
  - La bulle du client résume ce qu'il a répondu : une ligne « question — réponse », ou « Choix retenu : … ».

Mesures sur le même historique (exécution 189), interface en anglais :

| | Cases cochées | Champs remplis | Option retenue | Lignes de résumé | Boutons actifs |
|---|---|---|---|---|---|
| Avant (`f7cfc54`) | 0 | 0 | 0 | 0 | 0 |
| Après | 4 (Sophie) | 1 (Sophie) | 1 (Marcus) | 5 (Sophie), 1 (Marcus) | 0 |

Après rechargement des exécutions du passage réel (`rechargement_b2.txt`) :
- exécution 192 : 10 réponses cochées **et marquées visiblement** (`reponses_marquees_visibles` = 10) ;
- exécution 193 : 9 réponses cochées et 1 champ rempli.

Captures : `b2_3_rechargement_exec192_sophie_fr.png`, `b2_3c_marcus_repondu_exec192_fr.png`,
`b2_3d_sophie_repondu_exec193_en.png`.

### 1.5 Trois défauts trouvés au passage réel, corrigés avec test rouge d'abord (`cd92c4a`)

Rouges d'abord : `preuves-lot-b2/b2_correctifs_rouges_avant.txt` (4 failed).

1. **Le renvoi de correction n'était jamais tracé dans `llm_interactions`. Défaut du lot B, donc d'une instance
   précédente.**
   - Constat. Au passage 1 (exécution 191), le journal dit « [OpenUI] … marcus : programme invalide, renvoi de
     l'erreur au modèle (['several-blocks']) », puis « ❌ [LLM Logger] Failed to log: StringDataRightTruncation value
     too long for type character varying(20) ».
   - Cause. `agent_mode = "chat_openui_correction"` fait 22 caractères, alors que la colonne en accepte 20. Le test du
     lot B espionnait `log_llm_interaction` et ne pouvait pas le voir ; `llm_logger` avale l'erreur.
   - Correctif. Le mode devient `chat_openui_corr`, avec des constantes dans `openui_chat`, et l'assertion du lot B
     suit le nouveau nom.
   - Test. `test_modes_journalises_tiennent_dans_la_colonne_agent_mode` compare les modes à la longueur réelle de la
     colonne du modèle.
   - Vérifié en réel. Les lignes `chat_openui_corr` 2320 (exécution 193) et 2324 (exécution 192) sont bien écrites.
     Le rapport du lot B (§3.5) comptait les corrections par l'absence de lignes `chat_openui_correction` : cette
     absence ne prouvait rien, puisque de telles lignes ne pouvaient pas être écrites. Le comptage de la passe 2 du
     lot B reste vrai, car il s'appuyait aussi sur le journal (0 ligne `[OpenUI]`).
2. **La langue d'un tour d'action était perdue.**
   - Constat. Ligne 2313 : après « Answers sent », la consigne devient « reply in the language of the client's last
     message ». Sophie répond en français (ligne 44) à un client dont l'interface est en anglais. La langue d'un
     libellé de bouton est souvent indécidable.
   - Correctif. Un champ optionnel `langue_interface` est ajouté au chat et à l'action. Le frontend envoie `lang`, et
     `avec_consigne_langue(…, langue_interface)` l'utilise quand le message ne dit pas sa langue. C'est la règle
     prévue par `langue_reponse.py`, que le chat d'exécution ne pouvait pas appliquer jusqu'ici. Le champ n'est lu
     que sur le chemin OpenUI.
3. **Les libellés de l'interface étaient recopiés du brief français.**
   - Constat. Ligne 2312 : la consigne « Reply in English » était bien à la fin du prompt. La prose de Sophie est en
     anglais, mais ses 6 questions sont en français, reprises du brief.
   - Correctif. La consigne de la partie variable couvre aussi « titres, questions, options et libellés de boutons,
     même si le contexte du projet ci-dessus est dans une autre langue ».
   - Vérifié en réel. Exécution 193 : 10 questions et toutes les options en anglais.

Un quatrième défaut a été trouvé à l'œil sur une capture : **une case radio désactivée et cochée est grise sur gris**
dans le thème sombre. Mon premier comptage (`input:checked` = 10) donnait le DOM juste, mais un humain ne voyait pas
la réponse : c'est un cas de la règle 2, une assertion qui ne mesurait pas ce que voit le client. Correctif : la
réponse retenue est marquée « ✓ » en laiton (`openui-reponse-retenue`), et le zoom de la capture la montre lisible.

### 1.6 Passage réel sur Bolt (interrupteur activé)

**Conditions**
- `dh-ui-backend` a été relancé avec `-E DH_OPENUI_CHAT=1` : le 03/12 à 22:28:07 UTC, puis à 22:38:09 avec les
  correctifs.
- Profil `test_gpu_complet` (Bolt, `nemotron-bolt`). Utilisateur 26, palier `pro`.
- Trois copies fraîches de l'exécution 186, faites avec le script du lot A `copie_186.py`, pour partir d'un historique
  vide :

  | Exécution | Projet | Passe |
  |---|---|---|
  | 191 | 130 | passe 1, anglais, **défauts constatés** |
  | 192 | 131 | français |
  | 193 | 132 | anglais, après correctifs |

**Lignes `llm_interactions`** (toutes `success = t`, `nemotron-bolt`)

| Exéc. | Lignes | Contenu |
|---|---|---|
| 191 | 2312–2315 | Sophie formulaire (12,9 s), réponse texte en **français** (défaut 2) ; Marcus carte (20,2 s), puis tour d'action à **4 000 jetons de sortie** (plafond atteint), invalide `several-blocks`, corrigé, mais correction **non tracée** (défaut 1) |
| 193 | 2316–2320 | Sophie formulaire en anglais (14,1 s), puis réponse avec interface (15,2 s) ; Marcus carte (21,2 s), action (7,4 s) invalide `unfenced-program`, **2320 `chat_openui_corr`** valide |
| 192 | 2321–2325 | Sophie formulaire en français (17,8 s), réponse texte (13,9 s) ; Marcus carte invalide `excess-args`, **2324 `chat_openui_corr`** valide (10,0 s), action (10,8 s) |

**`project_conversations`** : lignes 41 à 64. La sortie brute des deux tables est dans
`preuves-lot-b2/lignes_base.txt`.

**Validité des programmes**
- 10 programmes OpenUI écrits sur les trois passes.
- **7 valides du premier coup, 10 sur 10 après un renvoi.**
- Aucun repli texte : aucune ligne « encore invalide » au journal.

**Rechargement.** Mesures en §1.4. Aucun bouton actif sur les interfaces répondues. En revanche, Marcus et Sophie
ont parfois écrit une **nouvelle** interface après la réponse du client, et celle-ci est active, à juste titre ; voir
§3, point 3.

**Réseau du navigateur.** Les seuls hôtes externes sont `fonts.googleapis.com` et `fonts.gstatic.com`, comme au
lot B (`@import` préexistant de `index.css`). Il n'y a aucune requête vers Thesys, openui.com ni jsdelivr
(`b2_*_journal_reseau_navigateur.json`). Je n'ai pas refait d'échantillonnage `ss` côté serveur : le lot n'ajoute
aucun code réseau.

### 1.7 Cache de préfixe sur Bolt (Spark, lecture seule)

- **Configuration, lue dans `docker logs vllm-bolt`.** `enable_prefix_caching=True`, valeur par défaut de vLLM V1 :
  le drapeau n'est pas passé explicitement, contrairement à Inkling.
- **Mais** le journal du moteur dit : « Setting attention block size to **4544 tokens** to ensure that attention page
  size is >= mamba page size », puis « kv lcm block sizes 4544 ». C'est le cas au démarrage du 27/11 comme à celui du
  02/12 (le moteur en service). Bolt est un modèle hybride Mamba, et son cache de préfixe ne réutilise que des
  **blocs entiers de 4 544 jetons**.
- **Mesure, avec les compteurs `vllm:prefix_cache_*_total` de `/metrics`** :

  | Passe | Jetons interrogés | Jetons trouvés |
  |---|---|---|
  | 191 | 24 469 | **0** |
  | 193 | 21 175 | **0** |
  | 192 | 21 248 | **0** |

  Le compteur `hits_total` est resté à 9 088 du début à la fin.
- **Conclusion.**
  - Les deux tours d'un même agent partagent environ 3 700 jetons de prompt système. Une partie fixe commune à tous
    les projets fait environ 1 800 jetons. Les deux restent **en dessous d'un bloc**, donc l'ordre fixe-puis-variable
    **n'apporte aucun gain de latence sur Bolt** dans sa configuration actuelle.
  - Il ne nuit pas non plus : le contenu envoyé est le même.
  - Un gain supposerait un bloc plus petit, réglé côté vLLM. Je n'ai rien modifié sur le Spark.

### 1.8 Script de mesure pour le 04/12 (non lancé)

`backend/scripts/mesure_cache_chat_anthropic.py`
- Il joue deux tours successifs construits **exactement comme la route** (`parties_systeme` +
  `contexte_projet_chat.construire`). Il les envoie par `_call_anthropic`, qui passe outre la réservation de crédits
  et le journal, et lit `cache_creation_input_tokens` et `cache_read_input_tokens`.
- Il sort en code 2 si rien n'a été écrit ni lu en cache.
- Il tourne **à blanc par défaut** et ne fait les deux appels qu'avec `--appeler`, pour un `max_tokens` de 400.
- `--execution-2` joue le second tour sur un **autre projet**, pour vérifier que la partie fixe est lue en cache d'un
  projet à l'autre. Exécuté à blanc sur les exécutions 192 et 189 : l'assertion « partie fixe identique » passe sur
  deux projets réels.
- Ce qu'il faut attendre, et que je n'ai pas mesuré :
  - tour 1 : `cache_creation` environ égal aux jetons de la partie fixe, `cache_read` à 0 ;
  - tour 2 : l'inverse.

---

## 2. Non confirmé

- **Le cache Anthropic réel.** Rien n'a été envoyé à Anthropic. Je n'ai vérifié que la requête construite (tests) et
  les tailles. Le nombre réel de jetons de la partie fixe n'a pas été compté : ~1 816 est une estimation à 4
  caractères par jeton.
- **Seuil minimal de mise en cache.** La documentation Anthropic a été lue par un sous-agent le 03/12, sur
  `https://platform.claude.com/docs/en/build-with-claude/prompt-caching` (redirigée depuis docs.claude.com) :
  « 512 tokens for … Claude Opus 5.5, … Claude Sonnet 5.5 ». Ce sont les deux modèles du profil `cloud`
  (`claude-opus-5-5`, `claude-sonnet-5-5`). Sous le seuil, il n'y a pas d'erreur : « processed without caching, and
  no error is returned ».
  - La partie fixe (~1 800 jetons estimés) **dépasse ce seuil d'un facteur 3 environ**.
  - Elle dépasse aussi le filtre du routeur (≥ 4 096 caractères ; 7 262 et 7 114 mesurés).
  - Je n'ai pas relu la page moi-même ; la citation vient du rapport du sous-agent.
- **Effet des questions de Sophie sur la durée.** La comparaison porte sur un passage par langue, donc sur 10
  questions chacune. Le classement « déjà dans le brief » est un jugement.
- **Partage du cache entre clients.** La partie fixe est la même pour tous les projets (vérifié). J'en déduis que,
  chez Anthropic, tous les tours de Sophie d'une même organisation et d'un même modèle partageraient la même entrée de
  cache. Je ne l'ai **pas** vérifié dans la documentation : c'est l'objet de `--execution-2` le 04/12.

## 3. Ouvert

1. **Durée de vie du cache : 5 min laissés, avec un arbitrage chiffré** (tarifs de la page lue le 03/12 ; partie
   fixe ~1 816 jetons, estimation).

   | Opus 5.5 (entrée 4 $/MTok) | Coût de la partie fixe par tour |
   |---|---|
   | Sans cache | 0,0073 $ |
   | Écriture 5 min (×1,25) | 0,0091 $ |
   | Écriture 1 h (×2) | 0,0145 $ |
   | Lecture (×0,05 sur Opus et Sonnet 5.5) | 0,0004 $ |

   - Une session de 6 tours, dont 3 après une pause de plus de 5 min (un humain qui lit et répond) :
     - à 5 min : 4 écritures et 2 lectures, soit **0,037 $** ;
     - à 1 h : 1 écriture et 5 lectures, soit **0,016 $** ;
     - sans cache : 0,044 $.
   - Les 6 tours en moins de 5 min : 0,011 $ à 5 min, contre 0,016 $ à 1 h.
   - Règle : **1 h l'emporte dès qu'un seul tour de l'heure arrive après plus de 5 min de pause**. Un tour isolé coûte
     plus cher avec cache qu'avec rien à 5 min (×1,25), et encore plus à 1 h (×2).
   - Mais si le cache est partagé entre tous les clients (§2), un trafic d'au moins un tour de Sophie toutes les
     5 minutes le garde chaud, et 5 min suffit.
   - Les montants sont de l'ordre du centime par tour. L'enjeu est faible tant que le volume est faible.
   - À décider le 04/12, après la mesure.
2. **La partie variable n'est pas mise en cache, alors qu'elle est la plus grosse** : ~1 900 jetons de contexte F1,
   contre ~1 800 de partie fixe. Or elle est stable d'un tour à l'autre d'une même conversation. Un second point de
   cache (Anthropic en accepte 4) à la fin de la partie variable économiserait environ 0,007 $ par tour sur Opus. Ce
   serait contraire à la consigne de ce lot (« bloc variable non mis en cache »), donc je ne l'ai pas fait. C'est à
   discuter le 04/12.
3. **Après une décision, l'agent redessine parfois une interface.** Exécutions 191, 192 et 193 : Marcus réécrit une
   carte de décision après le choix ; exécution 193 : Sophie répond par une nouvelle interface. Au passage 1, ce tour
   a atteint les 4 000 jetons de sortie (ligne 2315). Le client voit alors une seconde carte active. C'est un
   comportement du modèle, pas un défaut d'affichage. Le levier est le prompt OpenUI, par exemple « après une
   décision, confirme en texte » ; il est généré par la CLI et versionné, et je ne l'ai pas modifié dans ce lot.
4. **Le multiplicateur de lecture du cache dans le routeur est faux pour les modèles 5.5** (préexistant). Le routeur a
   `CACHE_LECTURE_X = 0.10`, alors que la documentation lue donne 0,05 pour Opus et Sonnet 5.5. Le coût d'une lecture
   en cache est donc surestimé du double. Je ne l'ai pas changé : cela touche à la facturation, hors périmètre.
5. **`llm_logger` avale les erreurs d'écriture** (préexistant). C'est ce qui a caché le défaut 1 pendant tout le
   lot B : un repli silencieux au sens de la règle 6. À traiter à part.
6. **Le chat texte (interrupteur coupé) n'a toujours ni palier ni cache.** C'est voulu, pour garder la référence à
   l'octet. Sans palier, les `tier_overrides` (Sonnet pour Sophie au palier Pro, Nemotron au Free) ne s'appliquent
   pas non plus au chat texte. C'est un comportement préexistant, à décider. Sur le chemin OpenUI, le palier
   s'applique désormais, y compris aux `tier_overrides`, comme dans le pipeline.
7. **La mention de repli et le refus 503 du serveur restent en français seulement** (`MENTION_REPLI`, le message 503).
   Ce sont des textes du serveur, pas des composants.
8. **La bulle du client est longue** quand le formulaire a 10 questions : chaque question est reprise en entier. Ce
   point est lisible sur la capture `b2_3d`, mais pourrait être replié.

## 4. Non fait, et pourquoi

- **Mesure du cache sur Anthropic** : prévue le 04/12 avec Sam. Le script est prêt et n'a pas été lancé.
- **Modification du prompt OpenUI** (point 3 ci-dessus) : hors des objectifs du lot, et il faudrait re-mesurer la
  validité.
- **Second point de cache sur la partie variable** (point 2) : contraire à la fiche.
- **Tests frontend automatisés** : le frontend n'a pas d'outillage de test unitaire (pas de vitest). F2 et F3 sont
  prouvés par Playwright, avant et après sur le même historique, et par les captures.

## 5. Décisions prises seul

1. **Tout le lot reste derrière l'interrupteur.** Contexte, deux parties, palier et `langue_interface` ne
   s'appliquent qu'aux tours OpenUI. Interrupteur coupé, le chat est celui de la référence du lot B, à l'octet.
2. **Palier pris sur l'utilisateur courant** (`current_user.subscription_tier`), plutôt que par l'appel de
   `_resolve_tier_for_execution`. Le résultat est le même, puisque le propriétaire du projet est vérifié par la
   route. On évite ainsi une session de base de plus. Je n'ai pas passé `execution_id`, qui aurait aussi déclenché le
   contrôle budgétaire et la directive de langue projet : un changement de comportement non demandé.
3. **Deux blocs Anthropic seulement si une partie variable existe.** Sinon, le code d'avant reste identique, y compris
   `cache_control` à `{"type": "ephemeral"}` exactement quand la durée de vie est 5 min.
4. **Autres fournisseurs : concaténation**, puisqu'ils n'ont pas de blocs.
5. **Profil générique par remplacement du nom du projet**, et non par une réécriture du registre des agents. Le
   registre sert aussi ailleurs.
6. **Copies fraîches de l'exécution 186** (191, 192, 193), plutôt que l'exécution 189. Celle-ci portait déjà
   l'historique du lot B, qui serait entré dans le prompt et aurait faussé la comparaison des questions. Les messages
   français sont ceux du lot B, mot pour mot.
7. **Correction du défaut 1 du lot B dans ce lot.** Il empêchait la preuve exigée (« lignes `llm_interactions`
   citées ») pour les corrections.
8. **PNG réduits à 128 couleurs**, comme au lot B : 7,7 Mo → 2,7 Mo.

## 6. Erreurs commises

- **Second serveur Vite sur le même `node_modules`.** Pour la capture « avant », j'ai servi l'extraction de
  `f7cfc54` (port 3023) avec un lien symbolique vers `frontend/node_modules` du worktree. Ce second Vite a réécrit le
  cache d'optimisation partagé (`node_modules/.vite`). Le serveur de test 3022 a alors servi deux copies de React :
  « Invalid hook call », page vide.
  - J'ai arrêté le Vite 3023 et redémarré `dh-ui-frontend` (22:30:42), qui a reconstruit son cache.
  - Aucune donnée n'est touchée. La capture « avant » avait été prise auparavant, depuis le 3023.
- **Mutation M4 survivante.** Mon test de cloisonnement ne couvrait qu'un autre projet. Il a été complété avant le
  commit (§1.1).
- **Comptage F3 par le DOM seulement.** Le premier « 10 cases cochées » ne prouvait pas ce que voit le client
  (§1.5, quatrième défaut).
- **Détection naïve des libellés** dans le script de vérification. La première version comparait des sous-chaînes :
  « No » était trouvé dans « Non », et `text-transform` cachait « Arbitrage ». Je l'ai corrigée (mot entier,
  insensible à la casse, extraits) avant de retenir les mesures.

## 7. Nettoyage et état laissé

**Ce qui a été fait, et vérifié**
- **Environnement remis comme je l'ai trouvé.** `env.sh redemarrer` (03/12, 22:50:17 UTC), puis `env.sh etat` :
  - backend, worker et frontend `active` ;
  - `/health` 200 (il répondait 503 à mon arrivée, à cause d'un comptage Chroma périmé, préexistant) ;
  - l'unité ne porte plus que `DH_CHROMA_PATH`. `DH_OPENUI_CHAT` est absent de l'environnement de l'unité et de
    `/proc/<pid>/environ` (0 occurrence).
- **`/tmp/lotB2_ref` supprimé** : c'était l'extraction de référence, avec une copie de `backend/.env`. `ls` confirme
  l'absence. Son journal, `/tmp/lotB2_pytest_ref.log`, est gardé.
- **Vite 3023 arrêté** : `pgrep` ne renvoie rien.
- **Aucune clé Anthropic** dans `/tmp/lotB2` : `grep -rIl "sk-ant-api"` ne renvoie rien.
- **Spark** : rien modifié. J'ai seulement lu `ps`, `docker ps`, `docker logs` et `/metrics`.

**Ce qui reste, volontairement**
- **Données de test dans `dh_ui_db`**, une copie de test et non la production :
  - projets 130, 131 et 132, et exécutions 191, 192 et 193, copies de 186 ;
  - `project_conversations` 41 à 64 ;
  - `llm_interactions` 2312 à 2325.
- **`/tmp/lotB2/`** : scripts, journaux et sorties brutes. Le mot de passe de test n'y est pas ; il est lu dans
  `/tmp/lotA_scripts/mdp`.
- **Journaux de tests** : `/tmp/lotB2_pytest_ref.log` et `/tmp/lotB2_pytest_final.log`.
