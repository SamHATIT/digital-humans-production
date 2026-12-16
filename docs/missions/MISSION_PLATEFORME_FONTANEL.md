# Mission — Sept défauts de plateforme relevés au test Fontanel (exécution 200, 16/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-plateforme-fontanel`, branche `correctifs/plateforme-fontanel-20261216`, partie du studio `ui/interface-adaptative` à `fb6c918` (reprise « WBS seul », plafond Opus sur le consommé, limite des lots d'Elena à 128 000). Skill **dh-discipline-de-preuve** obligatoire. Lis d'abord `docs/missions/RAPPORT_WBS_REPRISE.md` (§ « Ouvert »).

## 0. Contexte
Exécution 200 du studio (projet 140 « Cycles Fontanel », 27 BR, 67 UC), base `dh_ui_db` en **lecture seule** pour toi. Terminée après deux reprises ; juge « à réviser » 6,62 (livrable 1285). Les données réelles de la 200 (livrables 1272 à 1285, `llm_interactions`, `credit_transactions`, `project_conversations`, `executions.degraded`) sont ta matière de preuve. Chaque section ci-dessous est indépendante : commite-les séparément, dans l'ordre, et si l'une bloque, écris pourquoi et passe à la suivante.

## 1. RAG : ouverture concurrente de la base
Constat : `rag_service.get_client()` crée `chromadb.PersistentClient` sans verrou. Au démarrage d'appels parallèles, deux fils l'ouvrent en même temps → `ValueError: Could not connect to tenant default_tenant` (worker du studio : 14:35:43 UTC, 2 échecs collection `business` ; 18:05:31 UTC, 2 échecs `technical`). L'appel perd alors son contexte RAG (marque `rag_unavailable`).
- Reproduis d'abord (test rouge : N fils qui appellent `get_client()` sur une base Chroma temporaire ; l'erreur ou des instances multiples doivent apparaître avant correction). Si tu ne parviens pas à reproduire, dis-le et explique ce que tu as essayé ; corrige quand même par un verrou à double vérification si la lecture du code le justifie, en le disant « lu, non reproduit ».
- Vérifie les autres singletons paresseux du même fichier (`get_openai_client`…) et ceux du coffre (`coffre_service`).

## 2. Brief tronqué dans le SDS
Constat : `projects.description` du projet 140 s'arrête à « On veut passer sur Salesforce pour : » (317 caractères) ; le texte complet (1 567 caractères, liste numérotée comprise) est dans `business_requirements`. Le juge note « brief tronqué », section 1.2 pauvre.
- Trouve qui remplit `description` et `business_requirements` à la création (formulaire du studio, Sophie, route de création) et pourquoi la liste est coupée.
- Trouve tous les lecteurs du brief (section writer, section 1.2, juge, contexte du chat `contexte_projet_chat`, Sophie, Olivia) et fais qu'ils lisent le brief complet. Pas de devinette : une seule source du brief, nommée.
- Test rouge sur le cas réel du projet 140 (texte copié en fixture, il est fictif).

## 3. Chat de Marcus : toutes les décisions d'architecture
Constat : `contexte_projet_chat._conception` plafonne le résumé à 3 000 caractères, objets d'abord, décisions coupées à 240 caractères → dans le chat, Marcus ne voyait ni AD-06 en entier ni AD-07 à AD-10 (il l'a dit lui-même dans le fil de la 200).
- Les décisions d'architecture (`data_model.architecture_decisions`) passent **en premier et en entier**. Mesure la taille réelle sur le livrable 1276 et fixe le plafond en conséquence (dis le coût en jetons d'entrée du chat Sonnet). Si une limite reste nécessaire, la troncature est annoncée au modèle (comme aujourd'hui) et ne coupe jamais une décision au milieu.
- Test rouge sur la conception 1276 réelle (fixture) : les 10 AD sont présentes en entier.

## 4. Atelier : les gestes doivent atteindre la révision
Constat : dans le studio, les boutons Valider / Annoter / Demander une reprise de l'atelier (`frontend/src/studio/Atelier.tsx`, `logique/atelier.ts`) n'envoient que des messages au chat de l'agent ; l'état est relu dans l'historique du chat. La révision de Marcus (`resume_architecture_task` → `retour_client`) ne lit que les annotations de la porte (`validation_history`, `ArchitectureReviewPanel`). Sam a validé des AD dans l'atelier en croyant que c'était enregistré.
- Lis les deux chemins. Propose et fais le changement le plus simple qui rende l'atelier **source de vérité** pour la porte d'architecture : les gestes de l'atelier deviennent des annotations structurées (`AnnotationStructuree` : `element_id` = AD-xx, statut, commentaire) relues par `retour_client` lors d'une révision, et l'approbation de la porte porte ces états. Une seule source : pas deux listes d'états qui divergent.
- Ce que voit le client doit rester clair : dis dans le rapport, textes FR à l'appui, ce qui se passe quand il valide, annote, demande une reprise, puis approuve ou demande la révision.
- Les autres documents de l'atelier (cas d'usage, exigences) : ne les branche que si le chemin de reprise existe (voir le bloc « hors d'atteinte » de `retour_client.py`) ; sinon, l'atelier doit dire clairement que le geste est une remarque au chat, pas une décision enregistrée. Pas de geste qui fait croire à un enregistrement qui n'existe pas.
- Tests rouges puis verts, backend et frontend (tests node, `tsc`, `vite build` avec les `node_modules` de **ce** worktree : `npm ci --ignore-scripts` ; ne touche pas à ceux du studio).

## 5. Version Salesforce de référence
Décision de Sam (16/12/2026, 15 h 08) : « la plateforme prend l'environnement du client s'il connecte une sandbox, sinon elle prend la dernière version ; c'est du SaaS, les clients ne peuvent pas rester sur une ancienne ». **Pas d'alerte** (refusée par Sam).
- Aujourd'hui `config/platform_state.yaml` est figé en `Summer 26` / API `67.0` (mis à jour le 13/07) et injecté dans les prompts ; le référentiel du coffre (`app/data/referentiel_sf.json`, `version_coffre.releases`) dit `Winter '27`. Winter '27 = API 68.0, en production depuis le 9-10/10/2026.
- Règle à coder : (1) org du client connectée au projet → version d'API la plus récente que l'org accepte (lue par le service de connexion Salesforce existant ; **aucun appel Salesforce dans cette mission** : faux client en test) ; (2) sinon → dernière version d'après le référentiel du coffre (nom de release → version d'API par une règle explicite et testée, pas une table à maintenir à la main si une règle suffit). Le fichier ne porte plus de version figée.
- Les directives de `platform_state.yaml` qui restent vraies (mode utilisateur par défaut, `with sharing` par défaut, retraits SOAP login() et Username-Password, State Managers, data: URI) restent. N'ajoute une directive Winter '27 que si elle est sourcée dans le coffre (cite la fiche) ; n'invente rien.
- Tests rouges puis verts : org connectée → sa version ; pas d'org → Winter '27 / 68.0 ; référentiel absent ou illisible → erreur nommée, pas de repli silencieux sur 67.0.

## 6. Elena : un lot coupé se redécoupe au lieu d'arrêter l'exécution
Constat : `SortieTronqueeError` « Elena : la partie lot_5 a atteint la limite de sortie » a arrêté la 200 (lots de 6 UC → 42 000 à 64 000 jetons de sortie ; `credit_transactions` 853 à 861). La limite est passée à 128 000 (`fb6c918`), mais un lot plus gros peut encore être coupé.
- Un lot coupé est redécoupé en deux moitiés, rappelées (en parallèle si la concurrence le permet), récursivement ; un lot d'**un seul** UC encore coupé → `SortieTronqueeError` nommée, comme aujourd'hui. Une réponse incomplète n'est toujours jamais utilisée. L'assemblage, la numérotation et le complément restent cohérents.
- Regarde si le WBS (`wbs_decoupe`) a le même défaut ; si oui, même traitement, sinon dis pourquoi.
- Tests rouges puis verts avec un faux routeur qui coupe au-delà de N UC ; contrôle négatif : un UC seul trop long arrête toujours.

## 7. Reprises : `retry-info` et conception en échec
Repris du rapport WBS reprise (§ « Ouvert ») :
- `GET /execute/{id}/retry-info` calcule son `resume_point` à part (`phase2` si Sophie a fini) : il doit donner le même point que `/retry` (une seule fonction, `point_de_reprise_execution`).
- En reprise `phase3`, si la conception de Marcus échoue (« Solution Design failed »), la course continue jusqu'aux experts et au SDS sans conception : **repli silencieux**, règle 6. L'exécution doit s'arrêter en échec nommé.
- Tests rouges puis verts, contrôle négatif pour chacun.

## 8. Preuves et rapport
- Mesure la suite complète avant (référence attendue : 4 échecs connus, `test_f1_5_chat_ancre` ×2, `test_vauclerc_b_extraits_experts` ×2 — à remesurer) et après. `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`, venv `/root/workspace/digital-humans-production/backend/venv/bin/python3`. Jamais deux suites en même temps.
- Migration seulement si nécessaire, appliquée à `dh_ui_correctifs` seulement, après sauvegarde ; dis-le en tête du rapport (il faudra l'appliquer au studio).
- Rapport `docs/missions/RAPPORT_PLATEFORME_FONTANEL.md` : par section, fait (avec preuve), constats infirmés, ouvert, non fait et pourquoi ; ce que voit le client (textes FR) pour §3 et §4 ; ce qu'il faudra regarder au prochain test de bout en bout.
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG. Les fixtures tirées de la 200 sont fictives, mais vérifie qu'aucune ne contient de secret (le dépôt est public).

## 9. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative` (le studio), ni aux autres worktrees, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/`, ni au coffre (`/root/workspace/coffre-sf`, lecture seule), ni au site public.
- Bases : seule `dh_ui_correctifs` est écrite. `dh_ui_db` en lecture seule (`PGOPTIONS='-c default_transaction_read_only=on'`) ; les autres bases sont interdites.
- **Aucun appel Anthropic, aucun appel Stripe, aucun appel Salesforce**, aucune exécution SDS ou BUILD dans le studio, aucune unité redémarrée, aucun appel au Spark.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
