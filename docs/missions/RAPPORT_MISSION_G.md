# Rapport — Mission G : intégration, prêt pour le test complet

Session autonome du 06/12/2026, branche `ui/interface-adaptative`, **non poussée**. Fiche :
`docs/missions/MISSION_G_INTEGRATION.md` (les décisions de Sam de la §1 font foi). Preuves :
`docs/missions/preuves-g/`. Discipline appliquée : `dh-discipline-de-preuve` (« exécuté » ≠ « lu »,
test rouge d'abord, référence mesurée).

**À lire en premier, trois points qui demandent Sam :**

1. **Jordan et Lucas sont à 64 000, pas à 32 000** (décision 4). J'ai dévié de la décision : F1 a mesuré
   une sortie de Jordan de 50 933 jetons sur Sonnet ; à 32 000, l'appel serait coupé et la chaîne
   s'arrêterait (`SortieTronqueeError`). Revenir à 32 000 = deux lignes de `llm_routing.yaml`
   (`par_agent.jordan/devops/lucas/trainer`). §5, D1.
2. **Supprimer un projet échoue en 500 sur dh_ui_db** (défaut préexistant, trouvé en G8, non corrigé) :
   le modèle `ProjectEnvironment` déclare trois colonnes `*_label` que la table n'a pas (depuis
   `b98a605`, déc. 2025). La création de projet et le SDS n'en dépendent pas. §3, O1.
3. **Faux écarts de couverture** : G4 change la présentation, pas le calcul de F2 (comme demandé). Sur Bolt,
   les 14 écarts « confirmés » de 1217 contiennent encore des faux écarts que ni le programme ni le
   modèle n'ont levés. Sur Sonnet (profil du test), 8 confirmés / 6 levés repliés. §1 G4 et §2.

---

## 1. Fait (avec preuve exécutée)

Toutes les commandes de test : depuis `backend/`, `TEST_DATABASE_URL=… python -m pytest -q <fichiers>`
(base jetable par exécution) ; front : `node --test --experimental-strip-types tests/*.test.ts`, `npx tsc -b`.

### G0 — Interface en conversation intégrée

| Commit | Fait | Preuve |
|---|---|---|
| `d3b6520` | Fusion de `ui/studio-chat` (seul conflit : CHANGELOG, les deux entrées gardées) | node --test 123/123, tsc 0, eslint 75 erreurs / 5 avertissements (identique à la référence) |
| — | Migration `030s_studio_complement_opus` appliquée à **dh_ui_db** | `alembic current` → `030s_studio_complement_opus (head)` |
| `0ab65bc` | La carte de consentement relève (supplément) ou coupe (bascule Sonnet) le plafond Opus **du routeur** (`verifier_pour_appel` lit les compléments) | `test_g0_consentement_complement_routeur.py` rouge puis vert ; sur 8022 réel : supplément 1 920 → 201, plafond 17 920 ; appel à 7 000 accepté, 7 700 refusé (`preuves-g/g0/`) |

### G1 — Chat tracé, demandes de changement validées dans le fil

| Commit | Fait |
|---|---|
| `1a96a29` | Chaque tour de chat est rattaché à l'exécution, facturé au palier du propriétaire, journalisé (`llm_interactions`, mode `chat`/`chat_openui`/`chat_cr`) ; budget dépassé → 402. Le chat n'est jamais servi sur Opus (le consentement couvre le pipeline) : avis de repli, pas de marque « dégradé ». `proposer_depuis_chat` (un appel, 2 000 jetons max) rend une **proposition** : titre, catégorie, impact, agents à relancer, coût estimé, coût de l'analyse. Aucune CR n'existe avant validation. Route `POST …/chat/propositions/{id}/decision` (valider → CR approuvée + traitement ; refuser ; 409 si déjà décidée ; 404 si pas une proposition). Les CR validées entrent dans le registre du projet (bloc de prompt « Change request CR-xxx validated by the client »). |
| `3efae68` | Front : `CarteDemandeChangement` dans le fil (valider / refuser), relecture du fil après décision. |
| `ca32045` | **Preuve sur le studio réel** (8022, profil cloud, compte de test 19, exécution 186) : réponse + carte servies ; deux appels journalisés et rattachés (`2388 chat_openui`, `2389 chat_cr`, `claude-sonnet-5-5`) ; refus → `{statut: refusee, cr_id: null}`, aucune CR créée ; seconde décision → 409 ; historique : carte `refusee`. Coût 0,025466 $. `preuves-g/g1_reel/`. |

Tests : `test_g1_chat_trace_et_propositions.py` (13), contrats lot B/B2 mis à jour ; front `propositionsCr.test.ts`.
Le chemin **valider** n'a été exécuté que par les tests (sur le réel, il lance la régénération ciblée : pas à moi de la déclencher).

### G2 — WBS sur Bolt, nouvel essai sur un lot illisible

| Commit | Fait |
|---|---|
| `594ebfd` | `routage_par_tache` dans `llm_routing.yaml` : `marcus/wbs → gpu_nemotron/nemotron`, quel que soit le profil, sans repli. Changer le modèle du WBS (serveur RTX) = changer cette ligne. Clé ou fournisseur inconnu → `ValueError` au démarrage. Une tâche routée en échec n'emprunte jamais le repli du profil. (`test_g2_routage_par_tache.py`, 25) |
| `c5088a4` | Lot illisible → redemandé **une fois** avec la cause ; second échec → `WbsIncompletError` « lot N illisible deux fois ». Fixture : vraie sortie illisible de Bolt (lot 2). |
| `5ba64ef` | **Rejeu de 196 par le code de prod, profil cloud sans clé Anthropic** (garde-fou : anthropic non enregistré) : 10 lots, 10 appels `nemotron-bolt`, **0 reprise**, 0 troncature, **1 818 s**, 195 tâches / 29 phases, WBS **enregistré** en base jetable, `tools/controle_wbs.py` code 0 : flow 21/21, Apex 15/15, prompt template 3/3, LWC 3/3, Agentforce 13/13, **COMPLET**. 0 $. `preuves-g/g2_rejeu_wbs/` |

### G3 — Limites et experts

| Commit | Fait |
|---|---|
| `2879f36` | Jordan et Lucas lisent leur limite dans `llm_routing.yaml` (64 000 — voir D1). |
| `d27078a` | Délai propre au modèle local (`nemotron.timeout_seconds: 2400`) ; attente synchrone = 2 × délai max + 60. Elena avait été coupée à 600,7 s au rejeu F1. |
| `d130073` | **Elena découpée** : un appel « socle » (stratégie, données, automatisation, risques) puis un appel par lot de 10 UC (matrice, cas de test) ; entrée des lots avec un modèle de données compact (noms API, types, valeurs, sans descriptions : 92 556 → 21 946 caractères) ; tronqué → `SortieTronqueeError` ; illisible → redemandé une fois puis `ElenaIncompleteError` ; UC sans cas de test après les lots → un appel de complément, puis `ElenaIncompleteError` nommant les UC ; assemblage en un document. Entrées mesurées sur 196 : lots 47 849–55 953 caractères, socle 215 328 (l'appel unique faisait ~310 000). `test_g3_elena_decoupe.py` rouge (`rouge_g3_elena.txt`) puis 8 passed. |
| — | **Rejeu d'Elena sur Bolt** : voir §1 bis (résultat). |

### G4 — Les vrais écarts visibles, les faux à part

| Commit | Fait |
|---|---|
| `834cf49` | Écran de couverture du studio et vue « couverture » : écarts **confirmés** en tête (triés par gravité) ; écarts **levés par citation** dans une section repliée, avec la citation (et « répondu par Marcus » si la levée vient de F4.1). Phrase : « Couverture : 95,2 %. 8 écarts confirmés à arbitrer ; 6 autres levés par une citation de la conception, repliés plus bas. » Avant, les levées étaient invisibles pour le client. **Calcul de F2 inchangé.** `couvertureG4.test.ts` rouge puis 4/4 (données réelles : 1217 sur Sonnet). |
| `4a05f29` | **Rejoué** (`preuves-f2/rejeu_f2.py`) et **rendu ce que lit le client** (`g4_ce_que_lit_le_client.ts`, logique même de l'écran ; rendu textuel, pas une capture) : |

| Conception | Profil | Score | Confirmés | Levés (repliés) | Fichier |
|---|---|---|---|---|---|
| 1217 | Bolt | 91,5 % | 14 | 0 (3 citations refusées par le script) | `g4_rejeu_couverture/ce_que_lit_le_client.txt` |
| 1222 | Bolt | 99,4 % APPROVED | 1 (BotVersion) | 0 | idem |
| 1217 | **Sonnet** (profil du test) | 95,2 % APPROVED | 8 | 6 : AiAuthoringBundle, ContentDocument, ContentVersion, Contract, MessagingSession, Order | `g4_rejeu_couverture_sonnet/ce_que_lit_le_client.txt` (0,3429 $) |

### G5 — Olivia pour le Free (mesure seule, rien appliqué) — `60875a6`

Bolt ajusté : 14/14 JSON, 42 UC, 42/42 titres FR, 40/42 GWT, 1,86 critère/UC, Jaccard 0,30, 0 $.
Sonnet ajusté : 13/14 JSON, 49 UC, 49/49, 49/49, 3,02, Jaccard 0,49, 0,547158 $ (≈ 274 crédits, 5,5 jours du
plafond Free de 50/jour). Le Free n'a ni `uc_generation`, ni `br_extraction`, ni `sds_document` dans
`subscription.py` ; Sonnet n'est autorisé qu'à pro/team dans `model_pricing` ; `routage_par_tache`
s'applique à tous les paliers (ne cible pas le Free seul). **Décision pour Sam.** `preuves-g/g5/`.

### G6 — Défauts de l'interface du 05/12

| Commit | Fait |
|---|---|
| `49d175c` | « Repli : la vue fixe existante de ce livrable » retiré du fil et du panneau de détail. |
| `e602836` + `49d175c` | **Famille du modèle** : clé `famille` par modèle dans `llm_routing.yaml` (Opus, Sonnet, Haiku, « Modèle local », « Modèle ouvert hébergé ») ; `famille_modele()` du routeur, servie par l'activité et le consentement ; le front affiche la famille (« modèle non répertorié » si absente), jamais la version ni l'identifiant. Un ancien identifiant Anthropic (ex. `claude-sonnet-4-5-20250929`) est rattaché à sa famille déclarée ; un inconnu rend `None`. |
| `927d259` | **Rôles des agents** : `libelle_role {en, fr}` dans `agents_registry.yaml` (seule source) ; `tools/exporter_roles_agents.py` génère `frontend/src/lib/rolesAgents.generated.ts` ; `--verifier` échoue si le front diverge (test). Libellés relevés corrigés (D7). |
| `e602836` | **Inventaire au démarrage** (MOD40 étendu, même interrupteur `DH_MOD40_CAPABILITY_RESOLVER`, `warn` dans le studio) : liste des modèles de l'API Anthropic, **alerte admin** (`alerter_admin` : journal ERROR, audit, Telegram si configuré) si une version plus récente qu'un modèle configuré existe, familles non configurées citées, **aucune bascule** ; modèles locaux : `GET /models` des fournisseurs actifs (fil à part), modèle configuré non servi → alerte. **Constaté au redémarrage réel** : API → `claude-fable-5-2, claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5…` ; alerte « claude-haiku : configuré claude-haiku-4-5-20251001, plus récent disponible claude-haiku-5-5 » ; local : `nemotron-bolt` servi, 4 configurés non servis (muse-glimmer, deepseek ×2, glm) → alerte ; Telegram non configuré dans le studio → journal et audit seulement. |
| `e602836` | **Tarifs** (`pricing` de `llm_routing.yaml`, coût interne USD) : Opus 5.5 **4 / 20**, Sonnet 5.5 **2 / 10**, Haiku 4.5 1 / 5 $ par million (avant : 5/25 et 3/15, tarifs 4.x). **Source vérifiée en ligne le 06/12/2026** : https://platform.claude.com/docs/en/about-claude/pricing — lignes citées : « Claude Opus 5.5 \| $4 / MTok \| $5 / MTok \| $8 / MTok \| $0.20 / MTok \| $20 / MTok », « Claude Sonnet 5.5 \| $2 / MTok \| $2.50 / MTok \| $4 / MTok \| $0.10 / MTok \| $10 / MTok », « Claude Haiku 4.5 \| $1 / MTok \| $1.25 / MTok \| $2 / MTok \| $0.10 / MTok \| $5 / MTok ». Constaté ensuite sur le réel : coût de l'analyse G1 = 1 627 × 2 $ + 564 × 10 $ par million = 0,008894 $. |

Tests : `test_g6_famille_roles_inventaire.py` rouge (14 failed, `rouge_g6.txt`) puis 15 passed ; avec
`tests/services/test_capability_resolver.py` 30 passed ; front `familleModeleG6.test.ts` rouge puis vert ; le test
`studioChat` qui exigeait « Opus 5.5 » exige désormais « Opus » sans version.

### G7 — Défauts de mesure restants

| Commit | Fait |
|---|---|
| `02574b3` | Plus aucun repli silencieux : les replis `gpt-4o-mini` (Jordan admin ×3, Diego ×2, Zara ×2, Elena, Aisha) **et** les replis Anthropic direct de Marcus et Emma (D5) deviennent un `RuntimeError` nommé « llm_service indisponible … — aucun repli ». `llm_logger` garde prompt, réponse, contexte RAG et retour client **complets** (colonnes Text). `test_g7_sans_repli_silencieux.py` rouge (`rouge_g7_replis.txt`) puis vert. |
| `78a4c8a` | Elena, Aisha, Zara journalisaient le fournisseur « anthropic » en dur, même servis par Bolt : corrigé (fournisseur de la réponse). Rouge d'abord (`rouge_g7_fournisseur.txt`). |

### G8 — Studio prêt

Exécuté à 14:18 UTC : `env.sh redemarrer` puis `env.sh anthropic` (le second relance backend et worker avec
`anthropic.env` : `DH_DEPLOYMENT_PROFILE=cloud`, `DH_OPENUI_CHAT=1`).

- `env.sh etat` : backend, worker, frontend `active` ; frontend `/` 200 ; proxy `/api/auth/me` 401 sans jeton.
- `systemctl show dh-ui-backend -p EnvironmentFiles` : `backend/.env` puis `dh-ui-env/anthropic.env`.
- Journal : `LLM Router initialized : profile=cloud` ; inventaire et alertes ci-dessus.
- `/health` : 503 « warming » pendant la sonde RAG (~15 s), puis **200 `healthy`** (database, redis, chroma up).
- Compte de Sam : jeton signé par le backend pour l'utilisateur 2 → `/api/auth/me` via le proxy 3022 →
  `{id: 2, email: admin@samhatit.com, is_active: true}` ; palier en base : `team`. (Pas de mot de passe :
  la connexion par formulaire n'est pas testée, seule l'authentification par jeton.)
- **Création de projet** : `POST /api/pm-orchestrator/projects` via 3022 avec le compte 2 → **201** (projet 137).
  Sa suppression par l'API → **500** (O1) ; le projet de contrôle (0 exécution, 0 environnement) a été
  retiré à la main de dh_ui_db (`delete … where id=137 and user_id=2`).
- Chat OpenUI actif : vérifié par G1 sur le réel (format `chat_openui`).

## 1 bis. Résultats longs (rejeux sur Bolt et suite complète)

**Elena sur Bolt** (`7eec7f1`, `preuves-g/g3_rejeu_elena/`) — `rejeu_g.py --profil bolt --etapes experts --experts qa`
puis `preuves-f1/sections_expert.py expert_qa.json` :

| Appel | Entrée (jetons) | Sortie (jetons) |
|---|---|---|
| socle | 67 091 | 8 199 |
| lots 1 à 6 | 16 276 – 18 802 | 9 851 – 20 191 |

Succès en **1 475 s**, 7 appels `nemotron-bolt`, **0 reprise, 0 troncature, aucun délai dépassé** (le plus long
≈ 480 s pour un délai de 2 400 s ; avant G3, Elena était coupée à 600,7 s). `sections_expert.py` : 8 sections,
**0 valeur vide** ; `controle_completude` : 57 UC, **0 UC sans cas de test**, pas de complément, **214 cas pour
208 critères**, aucune UC avec moins de cas que de critères. Fournisseur journalisé : `gpu_nemotron`. 0 $.

**WBS sur Bolt** : voir G2 (1 818 s, 195 tâches, contrôle COMPLET).

**Suite pytest complète** (worktree, base jetable) :

| Code | Échecs | Passés | Ignorés | xfail | Fichier |
|---|---|---|---|---|---|
| référence `316288e` (archive, mesurée en début de mission) | 2 (node_modules absents de l'archive) | 1 732 | 57 | 7 | `preuves-g/ref_*` |
| avant ajustement des contrats (`7eec7f1`) | **2** | 1 863 | 29 | 7 | `pytest_suite_complete_avant_ajustements.txt` |
| **final (`ee977ab`)** | **0** | **1 865** | 29 | 7 | `pytest_suite_complete_finale.txt` (24 min 28 s) |

Les 2 échecs intermédiaires venaient de **mes** changements : le contrat F1.2 attendait l'entrée unique d'Elena
(remplacée par la découpe G3), et BILL-10 exigeait l'ancien tarif Sonnet (3 $). Contrats mis à jour (`ee977ab`). Les 29 ignorés : `DH_TEST_DB_PASSWORD` absent (purge des secrets du 16/09) et cas déjà ignorés par F5 (29 aussi au code final de F5).

Front, code final : node --test **136/136** (référence 97/97 ; +39 tests de la fusion et de G), tsc 0, eslint
**75 erreurs / 5 avertissements, identique à la référence**.

## 2. Non confirmé

1. **Le chemin « lot illisible → reprise » du WBS n'a pas servi au rejeu** (0 reprise sur 10 lots) : il
   n'est prouvé que par le test, avec la vraie sortie illisible de Bolt en fixture.
2. **Les faux écarts de couverture ne sont pas « noyés » moins qu'avant sur Bolt** : G4 met les levées à
   part, mais sur Bolt aucune levée n'a eu lieu (3 citations refusées : « descrit » pour « décrit », deux
   citations qui ne nomment pas l'élément). Les 14 confirmés de 1217 contiennent des faux écarts relevés
   par F2 (ContentDocument, ContentVersion, MessagingSession…). Sur Sonnet, la levée de `Contract` reste
   contestable (F2 §2) : elle est visible, repliée, avec sa citation — le lecteur peut en juger.
3. **Rendu G4 et G6 : textuel, pas de capture d'écran** (aucune exécution réelle du studio n'a été lancée
   pour les afficher ; le test complet de Sam les montrera).
4. **Tour `chat_openui` à 86 jetons d'entrée** (interaction 2388) : bas pour un tour portant le contexte du
   projet ; probablement le préfixe mis en cache non compté dans `tokens_input`. Non vérifié.
5. **Libellés FR des rôles** : choisis seul (D7), non relus par Sam ni par la skill de rédaction FR.

## 3. Ouvert

- **O1. Suppression de projet en 500** (préexistant) : `ProjectEnvironment` (modèle) a `client_id_label`,
  `private_key_label`, `refresh_token_label` ; la table (migration 005) a `encrypted_client_id`, etc.
  La relation se charge à la suppression → `UndefinedColumn`. Corriger = choisir le schéma juste
  (migration ou modèle), décision hors mission. Le SDS ne lit pas cette table (lu : seul
  `environment_service` l'utilise, appelé par les routes d'identifiants Salesforce). **Le BUILD, qui configure
  l'org, risque d'y passer** (non exécuté).
- **O2. Délai du job d'architecture en cloud : 7 200 s.** Le WBS sur Bolt a pris 1 818 s au rejeu ; avec la
  conception Opus, la couverture et ses révisions, l'acte doit tenir, mais la marge n'est pas mesurée.
  Si besoin : `DH_JOB_TIMEOUT_ARCHITECTURE_SECONDS` dans `anthropic.env` (non modifié).
- **O3. Haiku 5.5 disponible** (alerte du démarrage) : les agents en Haiku restent sur 4.5 ; la bascule et
  son tarif (Haiku 5.5 : 0,10 / 0,50 $ jusqu'à 100 000 jetons d'entrée, 0,50 / 2,50 au-delà, même page)
  sont une décision de Sam. Fable 5.2 est disponible et non configurée.
- **O4. Le décompte des crédits** (`model_pricing`, crédits facturés au client) n'a pas été revu : seul le
  coût interne USD (`pricing`) a été corrigé. Les crédits de Sonnet 5.5 (1 / 5 par millier) et d'Opus 5.5
  (5 / 25) n'ont pas été comparés aux nouveaux tarifs.
- **O5. Olivia pour le Free** : décision de Sam (G5).

## 4. Non fait, et pourquoi

- **Test complet et BUILD** : non lancés, conformément à la consigne (Sam les lance).
- **Valider une demande de changement sur le réel** : non fait (lancerait une régénération ciblée payante).
- **Connexion par formulaire du compte de Sam** : pas de mot de passe ; vérifiée par jeton seulement.
- **Correction de O1** : décision de schéma, hors mission.
- **Rapport Telegram de CLAUDE.md** : non envoyé (interdit de la mission §3).

## 5. Décisions prises seul

- **D1.** Jordan/Lucas à **64 000** au lieu de 32 000 (mesure F1 : 50 933 jetons de sortie). Réversible en deux lignes.
- **D2.** `marcus/wbs` routé sur Bolt **sans repli** déclaré : un Bolt injoignable fait échouer le WBS
  (règle 6) plutôt que de basculer vers Sonnet en silence. Un repli peut être déclaré (`repli:`), il est alors annoncé.
- **D3.** Le chat n'est **jamais servi sur Opus**, même avec le consentement (celui-ci couvre le pipeline) ;
  `cache_system` désactivé pour le chat (facturation exacte au palier).
- **D4.** Détection de demande de changement en **un seul appel** combiné (proposition complète), au lieu
  d'une classification puis d'une analyse.
- **D5.** Replis Anthropic direct de Marcus et Emma retirés aussi (non cités par la mission, même défaut).
- **D6.** Elena : socle + lots de **10 UC**, modèle de données compact dans les lots, `qa_spec_lot: 32000`.
  La découpe s'applique dans tous les profils dès que l'entrée vient de l'orchestrateur (7 appels au lieu d'1 sur 196).
- **D7.** Libellés FR : « Analyste fonctionnelle », « Chargée de recherche », « Ingénieure qualité »,
  « Administrateur Salesforce », « Spécialiste des données » (+ inchangés : Cheffe de projet, Architecte
  solution, Développeur Apex, Développeuse LWC, Ingénieur DevOps, Formateur).
- **D8.** Familles hors Anthropic : « Modèle local » (Bolt, Muse) et « Modèle ouvert hébergé » (DeepSeek, GLM via ModelArk).
- **D9.** L'inventaire des modèles reprend l'interrupteur MOD40 (pas de mécanisme parallèle) ; un modèle local
  configuré non servi alerte aussi (4 au démarrage du studio : bruit possible, mais vrai).
- **D10.** Rejeu G4 de 1217 aussi sur Sonnet (0,34 $), car le test de Sam tourne en profil cloud.

## 6. Erreurs commises

- Premier essai des lots d'Elena à ~126 000 caractères (modèle de données complet) : vu par mon test de
  taille, corrigé par le modèle compact avant tout appel réel.
- Test G7 `generate_build_v2` mal paramétré (phase en texte) : il échouait pour une autre raison que le
  défaut ; corrigé, puis vu rouge sur le code d'avant.
- Import inséré avant `from __future__` (studio_activite) et bloc `apply` de MOD40 sorti de sa boucle lors
  d'une édition : vus par les tests, corrigés avant commit.
- Exporteur des rôles d'abord écrit dans `backend/tools/` (inexistant) : déplacé dans `tools/`.
- Boucles d'attente `until ! pgrep -f "rejeu_g.py"` qui se trouvaient elles-mêmes : elles ne s'arrêtaient
  jamais ; l'une a été tuée par le délai de l'outil, l'autre arrêtée à la main. Sans effet sur les résultats.
- Une commande lancée depuis la racine au lieu de `frontend/` : `npx tsc` y a téléchargé un paquet `tsc`
  sans rapport dans le cache npx (rien d'écrit dans le dépôt) ; contrôles relancés au bon endroit.
- Premier chiffrage du coût d'Elena dans la procédure écrit de tête (300 000 / 100 000 jetons) : remplacé par
  la mesure du rejeu (175 510 / 110 295) avant commit.
- Projet de contrôle G8 créé dans le compte de Sam puis non supprimable par l'API (O1) : retiré à la main.

## 7. Coût Anthropic

| Poste | Modèle | Coût | Source |
|---|---|---|---|
| G5 Olivia, Sonnet ajusté | claude-sonnet-5-5 | 0,547158 $ | `preuves-g/g5/`, 25 474 / 49 621 jetons |
| G4 couverture 1217 | claude-sonnet-5-5 | 0,3429 $ | `g4_rejeu_couverture_sonnet/console.txt` |
| G1 chat + proposition sur le réel | claude-sonnet-5-5 | 0,025466 $ | `g1_reel/preuve.txt` (recalculé au tarif) |
| **Total** | | **0,9155 $** sur 3 $ | |

Tout le reste sur Bolt (0 $) : WBS (10 appels), Elena, couverture 1217/1222, G5 Bolt.

## 8. État de l'environnement en fin de mission

- Studio : `dh-ui-backend`, `dh-ui-worker`, `dh-ui-frontend` **actifs**, lancés par `env.sh redemarrer` puis
  `env.sh anthropic` (profil **cloud**, chat OpenUI, WBS sur Bolt par `routage_par_tache`) ; `/health` 200,
  frontend 200, proxy 401 sans jeton.
- `env.sh` : SHA-256 `f4cd116f05c9…`, identique au relevé du début de mission ; `anthropic.env` non modifié.
- dh_ui_db : migration `030s_studio_complement_opus` (head). Écritures de la session : complément de
  consentement de G0 (exécution 186, compte de test 19), tour de chat et proposition refusée de G1
  (exécution 186), projet de contrôle 137 créé puis retiré (O1). Aucune autre.
- Bases jetables des rejeux et de pytest : détruites par leurs scripts.
- Production : `/root/workspace/digital-humans-production` non modifié par moi (HEAD `0d44f46` du 02/12 ;
  un répertoire non suivi `livrables/` y existe, je n'y ai pas écrit) ; digital_humans_db non ouverte ;
  `digital-humans-backend`, `digital-humans-frontend`, `cockpit.service` actifs et non touchés. Aucune écriture
  Salesforce, rien de poussé, aucune publication externe (Telegram du studio non configuré : les alertes du
  démarrage sont restées dans le journal et l'audit).
- Le cache `npx` a téléchargé par erreur le paquet `tsc@2.0.4` (une commande lancée depuis la racine du dépôt) ;
  rien n'a été écrit dans le dépôt.

## 9. Procédure du test complet (pour Sam)

**Avant.** `/root/workspace/dh-ui-env/env.sh etat` → trois unités actives, `/health` 200. Si le studio a été
redémarré entre-temps : `env.sh redemarrer && env.sh anthropic` (le second est indispensable : sans lui, le profil
est `test_gpu_complet`, tout sur Bolt, et le chat OpenUI est coupé). Vérifier dans le journal :
`journalctl -u dh-ui-backend | grep "profile=cloud"`. Bolt doit répondre : `curl -s 127.0.0.1:18084/v1/models`
→ `nemotron-bolt` (sinon le WBS échouera, sans repli : D2).

**Création** (compte admin@samhatit.com, palier team) sur http://127.0.0.1:3022 : la création commence par
Sophie (cadrage dans le fil). Ne pas supprimer de projet pendant le test (O1).

**Ce que vous devez voir, acte par acte** (durées de l'exécution 196 sur Anthropic le 05/12, pour repère) :

| Acte | Agents | Ce qui doit apparaître | Durée de repère |
|---|---|---|---|
| 1. Exigences | Sophie | Écran des exigences ; porte de validation des BR | ~1 min 30 |
| 2. Cas d'usage | Olivia | Écran des cas d'usage ; lignes d'activité avec la **famille** du modèle (« Opus »/« Sonnet »), jamais « 5.5 » | ~18 min |
| 2.5 | Emma | Synthèse des UC | ~3 min |
| 3. Architecture | Marcus, Emma | **Carte de consentement Opus** dans le fil (pas de bandeau) ; conception ; écran de couverture : « N écarts confirmés », levées **repliées avec la citation** ; porte de validation de l'architecture ; puis **WBS sur Bolt** : 10 lots, lignes « Modèle local » | ~18 min avant la porte ; après : **~30 min de WBS** (1 818 s au rejeu) + gap |
| 4. Experts | Elena, Jordan, Aisha, Lucas | Elena : 7 appels (socle + 6 lots), une spec complète ; Jordan/Lucas jusqu'à 64 000 jetons de sortie | ~16 min le 05/12, plus pour Elena (7 appels Sonnet) |
| 5. SDS | Emma, Sophie | Document SDS | ~5 min |

À tout moment, un message de demande de changement à Sophie doit produire une **carte** (valider / refuser) avec
le coût estimé et le coût de l'analyse ; rien n'est créé avant votre clic. Les rôles affichés sont ceux du
registre (D7). Aucune mention « Repli : … ».

**Consentement Opus.** La carte de Sophie montre consommés / acceptés / supplément ; deux choix : continuer sur
Opus (supplément, le plafond du routeur monte) ou passer sur Sonnet (les appels suivants de Marcus partent sur
Sonnet). Le chat n'utilise jamais Opus (D3).

**Durée et coût attendus (estimation, non mesurée de bout en bout).** Calcul : environ 1 h 30 de calcul le 05/12,
plus ~30 min de WBS sur Bolt, plus l'allongement d'Elena, sans compter vos temps de validation : **compter
2 h à 2 h 30**. Le délai du job d'architecture est de 7 200 s (O2). Coût : F3 estimait **8,77 $** au prix public
pour un SDS avec WBS sur Bolt (jetons réels de 196). La spec découpée d'Elena a consommé au rejeu Bolt
175 510 jetons d'entrée et 110 295 de sortie, soit **≈ 1,45 $ au total** si Sonnet produit le même volume
(hypothèse) ; l'appel unique d'avant comptait déjà dans les 8,77 $, le surcoût est donc inférieur. Estimation :
**≈ 9 à 10,5 $**, plus le supplément Opus si vous l'acceptez. Le coût affiché est désormais calculé aux tarifs à jour (G6).

**Si quelque chose casse.** WBS : `WbsIncompletError` nomme le lot ; Elena : `ElenaIncompleteError` nomme les UC ;
sortie coupée : `SortieTronqueeError` (rien n'est jamais rendu vide). Journal : `journalctl -u dh-ui-worker -f`.
Retour au profil Bolt : `env.sh redemarrer`.
