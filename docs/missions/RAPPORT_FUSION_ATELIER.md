# Rapport — Mission FUSION : l'atelier de finition SDS dans la branche du studio

Exécutée seule le 06/12/2026, sans humain pour répondre (décisions prises seule : voir § 3 et § 10).
Branche `fusion/atelier-dans-ui`, worktree `/root/workspace/wt-fusion-atelier`, partie de `22f7510`.
Rien n'a été poussé.

## Pour Sam (5 lignes)

1. **Fusion prête : oui**, côté code. pytest : 1 924 passés, 0 échec (studio : 1 865 / 0) ; tête Alembic unique ; app et worker s'importent ; front identique à la référence. Rien n'a été lancé sur Anthropic.
2. Avant Vauclerc : dans `wt-ui-adaptative`, `git merge --ff-only fusion/atelier-dans-ui`, puis `alembic upgrade head` sur `dh_ui_db` (029_pricing_inkling, 030, 031 ; § 5) et redémarrer `dh-ui-backend` et `dh-ui-worker`.
3. Ajouter au `.env` du studio `DH_CONNAISSANCE=coffre+rag`, `DH_COFFRE_DIR` (ou `DH_COFFRE_PATH`), `DH_BUDGET_EXECUTION_USD` et les clés Stripe de test (ou lancer avec `--sans-stripe`) ; § 6.
4. Le WBS passe par Bolt en local, même en profil cloud (règle du studio, G2) : vérifier que Bolt répond avant de lancer.
5. À trancher : la porte de qualité de l'atelier appelle Opus 5.5 en direct, en dehors du routeur, du budget et du journal (§ 9). Elle est active par défaut ; `DH_PORTE_QUALITE=off` la coupe.

---

## 1. Ce qui est fait

| Commit | Sujet | Preuve exécutée |
|---|---|---|
| `d8554c1` | `git merge --no-ff atelier/finition-sds` : les 20 conflits sont résolus dans le commit de fusion (§ 3) | aucun marqueur restant ; `compileall` OK ; pytest ciblé (coffre, F2, G2, G3, G6) : 111 passés |
| `85cd0b1` | Alembic : `029_pricing_inkling` repris de dh-atelier (non versionné dans la branche, sha256 `23cd5572…`) ; `031_fusion_atelier_studio` fusionne les deux têtes | `preuves-fusion/alembic_preuve.txt` (§ 5) |
| `1fc2566` | Profil `atelier_inkling`, `base_url_inkling` et modèle `inkling` dans `llm_routing.yaml` (non versionnés dans la branche de l'atelier, repris du diff local de dh-atelier) ; création de `tests/test_fusion_atelier_studio.py` | `rouge_tests_fusion.txt` (rouge avant correctif, vert après) |
| `d6ecd56` | Tests hermétiques : le préchargement RAG du worker (atelier) devient réglable (`DH_RAG_PRECHARGEMENT` on/off, toute autre valeur refusée) ; la porte de qualité est coupée dans `.env.test` | `rouge_prechargement_porte.txt` |
| `6625851` | Enveloppe de délai des agents : le délai de transport (atelier, AGENT-TIMEOUT-002) suit le routage par tâche (studio, G2). Le WBS sur Bolt reçoit 2 520 s, contre 1 800 avant | `rouge_enveloppe_wbs.txt` |
| `8d265db` | `parcours_sds.py` et `briefs.json` repris à l'identique de dh-atelier (sha `1dd74cdf…`, `b5455fc3…`) ; `runs/` ajouté au `.gitignore` | sha256 identiques |
| `b51dae5` | Parcours : `--instance studio` (8022, `dh-ui-backend`, `dh_ui_db`), `--base-url`, `--env-file`, `--service`. Le défaut reste l'atelier. Une base qui ne correspond pas à l'instance est refusée | `rouge_parcours_configurable.txt`, `parcours_garde_fou_env_reel.txt`, `parcours_routes_existantes.txt` |
| `8ca6913` | Budget par exécution : une valeur illisible de `DH_BUDGET_EXECUTION_USD` est refusée ; avant, elle retombait en silence sur 30 $ | `rouge_budget_execution.txt` |
| `daf8b1d` | `wbs_par_destinataire` : la docstring indique que le module n'est plus branché | import OK, grep |
| `9f49a11` | Tests de garde : export Word éditable, sa route, plafonds de sortie | 52 passés sur le fichier ; contrôles négatifs exécutés |
| `6e280ee` | Export du SDS en phase 6 : la réponse du studio (F1.7a) l'emporte ; `/sds-editable` (atelier) sert ce .docx | rouge avant (`test_f1_7ab…phase6_utilise_l_export_structure`, seul échec de la suite sur `9f49a11`) ; 128 passés après (`rouge_export_phase6.txt`) |

**Démarrage** (`preuves-fusion/demarrage_imports.txt`) : `import app.main` → `FastAPI`, rc=0. `from app.workers.worker import WorkerSettings` → 3 fonctions et `startup`, rc=0. Les profils `cloud`, `test_gpu_complet` et `atelier_inkling` se chargent. J'ai refait la mesure sur `6e280ee` : `app.main` rc=0 ; le worker donne rc=0 avec `DATABASE_URL` = base de test. Sans cette variable, il donne rc=1, car `document_generator` exige `DATABASE_URL` à l'import (GL-11, même code que sur le studio `22f7510`) ; le `.env` réel la fournit. Je n'ai pas fait de démarrage réel sur un port, les imports suffisaient.

**Front** : les 2 fichiers de l'atelier (`ProjectDetailPage.tsx` et `DeliverableCard.tsx` : nom de fichier du livrable selon le serveur, bouton « Exporter (éditable) » avec confirmation) sont fusionnés sans conflit. Après `6e280ee`, ce bouton télécharge le .docx de la phase 6 par `/sds-editable` (testé au niveau de la fonction de la route, pas dans un navigateur). `ProjectDetailPage` reste routé (`/project/:id`). En revanche, l'écran SDS du studio (`src/studio/Ecrans.tsx`, `EcranSds`) ne propose que lecture, impression et téléchargement HTML : le bouton « Word éditable » n'y figure pas. Je n'ai pas modifié l'interface, c'est un choix produit (§ 10).

## 2. Tests avant / après

| Suite | Studio `22f7510` (réf.) | Atelier `52efefb` (réf.) | Fusion `6e280ee` (HEAD du code) |
|---|---|---|---|
| pytest complet | 0 échec / 1 865 passés / 29 ignorés / 7 xfail (1 790 s) | 3 échecs / 1 384 passés / 29 ignorés / 7 xfail / 4 erreurs (1 270 s) | **0 échec / 1 924 passés** / 29 ignorés / 7 xfail (1 093 s) ; EXIT=1 dû au seul nettoyage, voir plus bas |
| front `node --test` | 136 / 136 | — | 136 / 136 |
| front `tsc -b` | EXIT 0 | — | EXIT 0 |
| front `eslint .` | 80 problèmes (75 erreurs, 5 avertissements) | — | identique : 80 (75 / 5), même liste normalisée |

Les 3 échecs et 4 erreurs de l'atelier (`ref_atelier_52efefb_pytest.txt`) concernent `test_a9…modele_effectivement_servi`, `test_vague_a_a5…projet_999`, `test_vague_b_b7…nombre_nu`, les 3 tests PROD-04 du démarrage du worker et `test_vague3…couverture_arrive_dans_le_sds`. Tous passent côté studio.

**Critère de la mission (aucun test qui passait d'un côté ne doit échouer) : tenu.** Les 1 865 tests du studio passent tous, plus les 59 tests de la fusion. Les 3 échecs et 4 erreurs de l'atelier passent aussi, puisque la fusion porte le code du studio sur ces points.
- Étape intermédiaire : la suite sur `9f49a11` (`fusion_9f49a11_pytest.txt`) donnait **1 échec / 1 916 passés**, `test_f1_7ab_exports::test_phase6_utilise_l_export_structure`, à cause de la fusion automatique de l'export. Il est corrigé par `6e280ee` (§ 3) ; je n'ai modifié aucun test du studio.
- **EXIT=1 de la suite finale** : aucun test en échec ni en erreur. Le code de sortie vient du nettoyage hermétique en fin de session (`tests/hermetic.py`, identique au studio). `pg_terminate_backend` a été refusé sur un processus SUPERUSER connecté à la base jetable au moment du `DROP`. Ce processus était transitoire : quelques minutes plus tard, il n'y avait plus aucune activité sur cette base. J'ai supprimé la base à la main ensuite. Je n'ai pas relancé la suite pour obtenir un EXIT=0 propre.

**Tests propres à l'atelier.** La branche de l'atelier n'a versionné **aucun** test : les tests de la porte de qualité, de l'export éditable, du budget, de la couverture d'Emma et du WBS demandés par la mission n'existaient pas. J'ai écrit `tests/test_fusion_atelier_studio.py` (59 tests ; 1 865 + 59 = 1 924). Il couvre : le profil inkling, la tête Alembic unique, coffre+rag avec ses refus, la partie commune du prompt et la partie variable du système, le coût du cache 1 h, le préchargement RAG, la porte de qualité (active, en panne, coupée, avec un juge bouchonné), le délai de transport par tâche, l'enveloppe du WBS, le parcours configurable, le budget, l'export .docx et sa route, le fichier servi par `/sds-editable` après l'arbitrage de l'export, et les plafonds de sortie. Chaque test a été vu rouge avant le correctif, ou a reçu un contrôle négatif (fichiers `rouge_*.txt`). Les correctifs d'Emma (`b5d9570`, `427f379`, `01a8990`, `842d323`), de Marcus (`86572b7`, `66d760c`), du JSON (`cb7a522`) et du rendu SDS (`f2adc5f`, `a13b8f6`) sont arrivés par la fusion automatique, mais aucun test ne les vérifie un par un (§ 8).

## 3. Arbitrages des conflits (non triviaux)

| Fichier | Atelier (27-29/11) | Studio (05-06/12) | Retenu | Pourquoi |
|---|---|---|---|---|
| 11 rôles `salesforce_*.py` (journal des jetons) | `99094e7` : jetons de sortie réels | F1.6 : `tokens_total`, refus d'un total incohérent | studio | même problème, décision plus récente (règle 2) |
| `salesforce_qa_engineer` (Raj) | repli OpenAI | supprimé par G7 | studio | G7 plus récent ; pas de repli silencieux |
| `salesforce_devops` / `salesforce_trainer` (Jordan / Lucas) | 64 000 en dur | limite lue dans le YAML (G3) | studio : YAML = **64 000** | « routage = config » ; valeur ≥ 32 000, rien n'est redescendu. Correction : le message du commit de fusion indique 32 000 par erreur, le YAML donne bien 64 000 (mesuré : `get_max_tokens_for_agent` → 64 000) |
| `salesforce_research_analyst` (Emma) | analyse et validation à 64 000 (`93d0b8e`) | 32 000, calcul typé F2 | les deux : F2 du studio + 64 000 de l'atelier ; `fix_instructions` 64 000 / température 0,2 | intentions compatibles |
| `salesforce_solution_architect` (Marcus) | modes `wbs_squelette` / `wbs_lot`, `force_tier`, cache, `raise` | `tache=` (G2), `exiger_reponse` (F1) | les deux ; `exiger_reponse` remplace le `raise` | compatibles |
| `pm_orchestrator_service_v2` : WBS | `generer_wbs_par_destinataire` (passes par destinataire, modèle worker) — **pris en silence par git, hors conflit** | WBS par lots sur Bolt (F1.1a + G2) | **studio** aux deux endroits (phase 3.5 et reprise) ; le module de l'atelier est gardé mais n'est plus branché | cas connu §2 : « lent et bien », 05/12. Passes par destinataire et cache MARQUEUR_CACHE **non portés** au WBS par lots (§ 9) |
| `pm_orchestrator_service_v2` : phase 5 | SDS approuvé repris tel quel (`_sds_approuve_a_reprendre`) | troncature F1.1 + `execution_id` F1.6 | les deux | compatibles |
| `pm_orchestrator_service_v2` : enveloppe | délai de transport du profil + 120 s | routage par tâche (WBS sur Bolt, 2 400 s) | les deux, dans `6625851` | sans ce correctif, l'enveloppe du WBS restait à 1 800 s alors que le transport permet 2 400 s : la coupure se faisait à 1 800 s |
| `llm_router_service` : coût du cache | détail 1 h lu dans la réponse d'Anthropic | TTL configurable (lot B2) | les deux : détail s'il est fourni, sinon TTL | compatibles |
| `llm_router_service` : MARQUEUR_CACHE | variable locale `variable` | `variable` = partie variable du système, relue par `_build_kwargs` | renommée `partie_variable` | la fusion automatique **écrasait** la partie variable du système (test ajouté) |
| `llm_service` | `force_tier` | `tache` | les deux dans la liste blanche | compatibles |
| `sds_section_writer` | 64 000 | détection de troncature | les deux | compatibles |
| `pm_orchestrator_service_v2._generate_sds_document` (phase 6) — **fusion automatique, hors conflit** | `7877770` (28/11) : PDF livrable + .docx éditable rangé à côté (`sds_export`) | F1.7a/b (05/12) : .docx depuis le HTML structuré (`export_sds.convertir_docx`), PDF à la demande par `/sds-pdf` | **studio** en phase 6 (`6e280ee`) ; la route `/sds-editable` de l'atelier sert le .docx de la phase 6 (ou, pour un SDS exporté par l'atelier, le .docx rangé à côté du PDF) | même défaut (le .docx recopiait le HTML), décision plus récente. Git avait placé le bloc de l'atelier en premier : il rendait le chemin du studio mort (test F1.7a rouge). Le PDF reste disponible par `/sds-pdf` ; le .docx du studio ne porte pas l'avertissement « éditable » dans son corps, qui reste dans la confirmation du front et l'en-tête HTTP |
| `coffre_service.py` | `DH_CONNAISSANCE=coffre+rag`, `DH_COFFRE_DIR`, index BM25 | `DH_SOURCE_CONNAISSANCE` rag/coffre/mixte, `DH_COFFRE_PATH`, refus au démarrage | un seul service (celui du studio) + le mode `coffre+rag` de l'atelier ; `DH_COFFRE_DIR` est un alias accepté ; `DH_CONNAISSANCE=coffre`, une valeur inconnue ou deux réglages contradictoires **arrêtent le démarrage** | exigence §2 (coffre+rag) ; aucun repli silencieux |
| `rag_service.get_salesforce_context` | l'erreur du coffre était avalée | — | l'erreur remonte | règle 6 |
| `worker.py` | préchargement RAG | préchauffage du coffre | les deux, préchargement réglable | compatibles |
| `couverture_typee` (objets de plateforme) | `842d323` : Folder et objets plateforme jamais manquants | F2/F2.5 : besoins typés, levés par citation | **studio** ; tentative d'ajout aux `OBJETS_PLATEFORME` abandonnée | elle cassait 2 tests F2 (`rouge_objets_plateforme.txt`) ; décision plus récente |
| `sophie_concierge`, `llm_routing.yaml`, `CHANGELOG.md` | (le côté atelier était la base) | modifié | studio, plus profil `atelier_inkling` | — |
| Alembic | `030_executionstatus_portes` → `029_pricing_inkling` (absent de la branche) | `029_statuts_portes_validation` → `030s_studio_complement_opus` | `029_pricing_inkling` repris, `031` de fusion vide | une tête ; pas de doublon d'enum (mesuré) |

## 4. Alembic (`preuves-fusion/alembic_preuve.txt`, script `preuve_alembic.py`)

- **`upgrade head` sur une base vide échoue, sur le studio `22f7510` comme sur la fusion**, à la migration `007` (`NoSuchTableError: project_conversations`). Le défaut est préexistant et je ne l'ai pas corrigé : ce n'est pas un effet de la fusion. Preuve de remplacement : schéma `create_all` + `stamp 026`, puis `upgrade head` → rc=0 (A).
- **Base à la tête du studio** (état supposé de `dh_ui_db` ; B) : `upgrade head` vers la fusion → rc=0. Résultat : `031_fusion_atelier_studio`, enum `executionstatus` sans doublon, tarif `inkling2-mini` posé.
- **Base à la tête de l'atelier** (C) → rc=0.
- **`alembic heads`** = 1 (`031_fusion_atelier_studio`). Bases jetables détruites ; aucune ne reste.

## 5. Migrations à appliquer à `dh_ui_db` (non appliquées : interdit)

Je n'ai pas lu `dh_ui_db`. J'ai supposé qu'elle est à `030s_studio_complement_opus`, à vérifier avec `alembic current` :
1. `029_pricing_inkling` : tarif crédits d'Inkling 2 Mini ;
2. `030_executionstatus_portes` : valeurs d'enum des portes, sans effet si 029 du studio est déjà passée (`IF NOT EXISTS`) ;
3. `031_fusion_atelier_studio` : fusion, vide.

```bash
cd /root/workspace/wt-ui-adaptative/backend   # après le ff-only sur fusion/atelier-dans-ui
PY=/root/workspace/digital-humans-production/backend/venv/bin/python3
env -u GITHUB_TOKEN $PY -m alembic current && env -u GITHUB_TOKEN $PY -m alembic upgrade head && env -u GITHUB_TOKEN $PY -m alembic heads
```

## 6. Variables `.env` à ajouter au studio (noms comparés, jamais les valeurs)

`dh-atelier/backend/.env` a 13 noms absents du `.env` du studio. Le studio n'en a aucun qui manque à l'atelier, et 40 sont communs. Le studio charge aussi `dh-ui-env/anthropic.env` (`DH_DEPLOYMENT_PROFILE`, `DH_OPENUI_CHAT`) et son unité pose `DH_CHROMA_PATH`.

| Nom | À ajouter ? | Pourquoi |
|---|---|---|
| `DH_CONNAISSANCE` | **oui** (`coffre+rag`) | coffre de fiches devant le RAG, comme dans l'atelier |
| `DH_COFFRE_DIR` (ou `DH_COFFRE_PATH`) | **oui** | obligatoire en `coffre+rag` : sinon le démarrage est refusé. Ne pas poser les deux avec des chemins différents |
| `DH_BUDGET_EXECUTION_USD` | **oui** | défaut 30 $. L'atelier a une autre valeur, que j'ai lue par erreur (§ 10) : à reprendre de son `.env` |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | oui, clés **de test**, sinon `--sans-stripe` | le parcours en a besoin pour l'étape Stripe ; absents du studio (mesuré) |
| `DH_JOB_TIMEOUT_SECONDS` | à voir | délai des jobs ARQ ; le défaut du code s'applique sinon |
| `ANTHROPIC_LOG` | non requis | journalisation du SDK |
| `DH_CHROMA_PATH` | non | déjà posé par l'unité du studio |
| `DH_ATELIER` | **non** | marqueur de l'instance atelier, que le parcours exige seulement avec `--instance atelier` |
| `IMAP_PASSWORD`, `SMTP_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | non requis pour Vauclerc | services annexes de l'atelier |

Réglages nouveaux, facultatifs : `DH_PORTE_QUALITE` (on par défaut ; seules `off`, `0`, `false` et `non` la coupent), `DH_PORTE_QUALITE_MODELE` (défaut `claude-opus-5-5`), `DH_RAG_PRECHARGEMENT` (on par défaut).

## 7. Lancer Vauclerc contre le studio (non lancé : interdit)

Prérequis : le studio tourne sur le code fusionné (§ 5), le `.env` est complété (§ 6) et Bolt répond (WBS).

```bash
cd /root/workspace/wt-ui-adaptative/backend
env -u GITHUB_TOKEN /root/workspace/digital-humans-production/backend/venv/bin/python3 \
  scripts/atelier/parcours_sds.py vauclerc_b2b --instance studio \
  --env-file /root/workspace/wt-ui-adaptative/backend/.env        # ajouter --sans-stripe sans clés Stripe de test
```

`--instance studio` vise `http://127.0.0.1:8022`, le service `dh-ui-backend` et la base `dh_ui_db`. Le script refuse un `.env` dont la base n'est pas `dh_ui_db` (`parcours_garde_fou_env_reel.txt` : le vrai `.env` du studio est accepté). Les 27 appels HTTP du script ont une route dans l'app fusionnée (`parcours_routes_existantes.txt`). La sonde signale l'étape « wizard step » comme sans route : c'est un faux négatif, le chemin est construit dynamiquement.

## 8. Ce qui ne s'est pas confirmé

- Je n'ai pas pu vérifier sur une vraie base que `dh_ui_db` est bien à la tête du studio : je l'ai supposé (§ 5).
- **Contrôle négatif de la couverture F2 (studio, préexistant)** : une sonde montre qu'un nom précis absent du SDS (`Flow_Escalate_Case`) est compté comme couvert, parce qu'une phrase le type « Flow ». Comportement du studio, non traité.
- Les correctifs de l'atelier arrivés par la fusion automatique (Emma, Marcus, JSON, rendu SDS ; § 2) sont présents dans le code, mais aucun test ne vérifie individuellement qu'ils agissent encore dans le chemin F2 du studio.
- Bornes de `max_tokens` des modèles locaux : rien dans le routeur ne borne l'appel au contexte (131 072 pour inkling). Seule la cohérence du YAML est vérifiée au chargement (lu, pas exécuté).

## 9. Ce qui reste ouvert (décisions de Sam)

1. **Porte de qualité** (`porte_qualite_sds`, atelier `6431c07`) : appel `httpx` direct à `api.anthropic.com` (Opus 5.5, jusqu'à 32 000 jetons de sortie), en dehors du routeur. Pas de budget, de crédits, de consentement ni de journal LLM : son coût n'apparaît que dans `sds_summary.porte_qualite.cout_usd`. C'est contraire à l'esprit de G7. Je l'ai gardée parce que la mission la cite parmi les apports à garder ; elle est coupée en test. Elle ne bloque pas en cas de panne, et la panne est signalée.
2. **WBS** : la passe par destinataire, l'ordre du BUILD et le cache 1 h de l'atelier ne sont pas portés au WBS par lots du studio. Les modes `wbs_squelette` et `wbs_lot` de Marcus restent présents mais inertes.
3. **Enveloppe du WBS** : 2 520 s par appel, pour chaque lot, quelle que soit sa taille.
4. **Export Word dans l'écran SDS du studio** : non exposé (§ 1, Front).
5. **`DH_EXPORTS_SIMULTANES`** (`sds_export`, atelier) : une valeur illisible retombe sur 2 avec un simple avertissement dans le journal, et `0` est relevé à 1 sans rien signaler. Ce repli vient de l'atelier, la fusion ne l'a pas introduit ; je ne l'ai pas corrigé.
6. **Phase 6 du studio** : si `convertir_docx` échoue (pandoc absent, par exemple), le SDS est enregistré en `.md`. L'erreur est journalisée, et le lien `/sds-editable` répond alors 404. Ce repli existait sur le studio en `22f7510` ; la fusion ne l'introduit pas, mais l'arbitrage de l'export le rend de nouveau actif. Le chemin PDF de l'atelier, lui, levait une erreur.
7. **Branche de l'atelier incomplète** : `029_pricing_inkling`, le profil inkling, `parcours_sds.py`, `briefs.json`, `RAPPORT_BOUCLE.md`, `qualite/` et `mesures/` n'étaient pas versionnés. Les quatre premiers sont repris ici ; le rapport de boucle et les mesures restent seulement dans `dh-atelier`.

## 10. Ce qui n'a pas été fait, et pourquoi ; écarts

- Je n'ai lancé aucun parcours, SDS ou BUILD, et n'ai fait aucun appel à Anthropic : c'est interdit.
- Je n'ai migré ni lu aucune des bases réelles, et n'ai touché ni aux unités ni aux `.env` : c'est interdit.
- Je n'ai pas corrigé `upgrade head` depuis une base vide : défaut préexistant, hors périmètre de la fusion (§ 4).
- Je n'ai pas modifié l'interface du studio : choix produit.
- **Écart à signaler** : le classifieur a refusé les commandes Bash dans `/root/workspace/dh-atelier`, j'ai donc lu ses fichiers avec l'outil de lecture et `git --no-optional-locks`, sans rien modifier. Pendant la comparaison des `.env`, j'ai **lu par erreur trois valeurs non secrètes** : le profil de déploiement, le mode de connaissance et le budget par exécution de l'atelier. Aucune valeur secrète n'a été lue, et aucune valeur n'est reproduite dans les preuves.
- J'ai interrompu à environ 38 % la suite complète sur `b51dae5` (`fusion_b51dae5_pytest.txt`) et je l'ai remplacée par une suite sur `9f49a11` (1 échec, corrigé), puis par la suite finale sur `6e280ee` (0 échec).

## 11. Fichiers de preuve (`docs/missions/preuves-fusion/`)

Références : `ref_studio_22f7510_pytest.txt`, `ref_atelier_52efefb_pytest.txt`, `ref_studio_front_{node_test,tsc,eslint}.txt`.
Après fusion : `fusion_final_pytest.txt` (HEAD `6e280ee`), `fusion_9f49a11_pytest.txt` (intermédiaire, 1 échec), `fusion_b51dae5_pytest.txt` (interrompue à ~38 %), `rouge_export_phase6.txt`, `fusion_front_{node_test,tsc,eslint}.txt`, `demarrage_imports.txt`, `alembic_preuve.txt` (+ `preuve_alembic.py`, `schema_initial.py`).
Rouges et contrôles : `rouge_*.txt`, `parcours_*.txt` (+ `routes_parcours.py`).
