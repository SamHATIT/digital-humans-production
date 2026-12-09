# Mission — Parallélisme à l'intérieur des phases du SDS (09/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-parallele-sds`, branche `perf/parallele-sds-20261209`, partie de `ui/interface-adaptative` à `98d6565`. Skill **dh-discipline-de-preuve** obligatoire (preuve exécutée, test rouge d'abord, contrôle négatif, jamais de repli silencieux, commits en français : défaut / cause / correctif / preuve, entrée au CHANGELOG).

## 0. Décisions de Sam (09/12, 15 h 34 → 15 h 38)
- L'ordre **entre** les phases est imposé (BR → UC → architecture → spécifications → WBS → SDS, portes de validation) : on n'y touche pas.
- **À l'intérieur** des phases, ce qui est séquentiel par implémentation et non par dépendance doit tourner en parallèle. Le Spark en a besoin : 6,9 jetons/s sur un flux, 154 jetons/s agrégés à 20 flux (mesure d'août) ; un SDS séquentiel gâche le Spark.
- **Cache** : lancer dix appels d'un coup avec le même contexte fait écrire (et payer) le cache dix fois avant toute lecture. Règle retenue : **un appel d'amorce d'abord, puis les autres une fois le préfixe écrit**, sur Anthropic comme sur vLLM.
- Lancement immédiat de la mission (« tant qu'à faire »). La fusion dans `ui/interface-adaptative` (le studio des tests de bout en bout du week-end) sera décidée par Sam après vérification par Claude : **ne fusionne pas toi-même**.

## 1. État constaté (09/12, Claude, branche du studio)
| Phase | Travail | Aujourd'hui |
|---|---|---|
| 2 — Olivia | UC par lots de BR (`pm_orchestrator_service_v2.py`, boucle `for i in range(0, len(business_requirements), BATCH_SIZE)` vers la ligne 1030) | séquentiel |
| 3.5 — WBS | lots par destinataire (`agents/roles/salesforce_solution_architect.py`, boucle vers la ligne 872 ; `wbs_decoupe.py`, `wbs_par_destinataire.py`) | séquentiel |
| 4 — experts | `asyncio.Semaphore(concurrence_experts())`, `DH_EXPERTS_CONCURRENCE` (défaut 4), échecs isolés, troncature qui arrête (F1.1) | **déjà parallèle : c'est le modèle à suivre** |
| 5 — Emma | sections du SDS (`sds_section_writer.py`, sous-lots de la section 3, H13) | séquentiel |
Vérifie ces constats avant de t'en servir (règle 4 : mesurer, ne pas reprendre).

## 2. Travail, dans l'ordre
1. **Dépendances réelles d'abord** (règle 5). Pour chaque boucle ci-dessus et pour la boucle des lots d'Elena (`salesforce_qa_tester.py` vers la ligne 833) : un tour lit-il le résultat d'un tour précédent (numérotation des UC ou des tâches qui continue, dédoublonnage, contexte cumulé, consolidation) ? Écris le constat dans le rapport, avec les lignes. **Une boucle à dépendance réelle reste séquentielle**, ou n'est parallélisée qu'après avoir déplacé la dépendance dans une étape de consolidation déterministe (renumérotation après coup, par exemple), test à l'appui.
2. **Un seul mécanisme commun** : une fonction utilitaire (ex. `app/services/parallele.py`) qui exécute une liste de tâches avec un plafond, **amorce** (la première tâche seule, puis les autres), ordre des résultats identique à l'ordre d'entrée, échec isolé et tracé par tâche, troncature qui arrête tout (même règle que F1.1 : une tâche en attente ne démarre plus). Plafond par phase réglable par variable d'environnement (`DH_CONCURRENCE_UC`, `DH_CONCURRENCE_WBS`, `DH_CONCURRENCE_SECTIONS`, défaut 4), **1 redonne exactement le comportement actuel**. Valeur invalide : refus explicite au démarrage, jamais de repli silencieux (règle 6). La phase 4 peut passer sur ce mécanisme si c'est sans risque ; sinon laisse-la.
3. **Cache** : vérifie si les appels de ces phases portent un `cache_control` sur une partie commune (routeur `llm_router_service.py`, `cache_read_input_tokens` / `cache_creation_input_tokens`). Si oui, l'amorce doit être faite de sorte que les appels suivants lisent le cache ; si non, dis-le dans le rapport et **ne change pas la politique de cache** (hors périmètre, décision de Sam à venir).
4. **Tests (rouges d'abord)**, avec un faux routeur, environnement étanche (`tests/hermetic.py`) :
   - plafond respecté (concurrence maximale mesurée), amorce terminée avant le départ des autres ;
   - ordre des résultats = ordre d'entrée, quel que soit l'ordre d'achèvement ;
   - **plafond 1 : requêtes identiques à l'octet à celles d'avant** (référence capturée avant toute modification, comme au lot B2 : `docs/missions/` du lot B2, commit `7626795`) ; plafond > 1 : même ensemble de requêtes, à l'octet ;
   - échec d'une tâche isolé et tracé ; troncature qui arrête ; valeur de plafond invalide refusée ;
   - contrôle négatif : un test qui échouerait si l'on exécutait tout en série sous un plafond 4 (sinon le test de concurrence ne prouve rien, règle 2).
   - Suite complète avant / après : mêmes résultats, aucun échec nouveau (mesure la référence avant de commencer).
5. **Mesures réelles**, sur une **copie** de la base : `dh_ui_parallele`, **déjà créée par Claude le 09/12** (restauration d'un `pg_dump` de `dh_ui_db`, 158 exécutions dont la 198) ; `backend/.env` du worktree pointe déjà dessus, ne le change pas. Jamais d'écriture dans `dh_ui_db`. S'inspirer de `/root/workspace/dh-ui-env/rejeu_wbs_198.py` et `/root/workspace/dh-ui-env/mesure_haiku/run_wbs_haiku_198.py` (rejeu d'une phase sur l'exécution 198 hors parcours complet).
   - **Spark (gratuit, prioritaire)** : profil local (Inkling 2 Mini, `http://127.0.0.1:18085` via le tunnel existant ; vérifie qu'il répond, ne touche à aucun conteneur du Spark), sur 198 : lots du WBS et sections d'Emma au minimum, UC d'Olivia si le rejeu est simple ; plafond 1 puis 4, éventuellement 8. Mesure : durée murale, jetons, débit agrégé.
   - **Anthropic** : un seul rejeu, lots du WBS de 198 au plafond 4 (profil du studio, Sonnet), pour la durée et l'effet de l'amorce sur le cache ; la référence séquentielle est déjà dans `llm_interactions` de 198 (lecture seule). **Plafond de dépense : 10 $** ; au-delà, arrête et écris-le.
   - Qualité : la sortie parallèle doit être équivalente à la sortie séquentielle (même structure, mêmes lots couverts, nombre de tâches/UC/sections comparable). Note les écarts.
6. **Rapport** `docs/missions/RAPPORT_PARALLELE_SDS.md` : constats de dépendances, ce qui est parallélisé et ce qui ne l'est pas (et pourquoi), preuves (commandes et sorties), tableau des mesures (phase × plafond × fournisseur : durée, jetons, coût, cache lu/écrit), recommandation de plafonds par défaut pour Anthropic et pour le Spark, ce qui reste ouvert, ce qui n'a pas été fait et pourquoi. Commite le rapport à chaque étape.

## 3. Interdits
- Ne pousse rien. Ne fusionne pas dans `ui/interface-adaptative`.
- Ne touche ni à `/root/workspace/wt-ui-adaptative`, ni à `/root/workspace/dh-atelier`, ni à `/root/workspace/digital-humans-production`, ni à `/root/workspace/wt-correctifs-vauclerc`.
- Bases : `dh_ui_db` en lecture seule (`PGOPTIONS='-c default_transaction_read_only=on'`) ; `dh_atelier_db` et `digital_humans_db` interdites ; seule base écrite : `dh_ui_parallele` (créée par toi, laissée en place à la fin, Claude décidera de sa suppression).
- Ne redémarre ni n'arrête aucune unité (`dh-ui-*`, `dh-atelier-*`, `digital-humans-*`, `cockpit*`, nginx, n8n) ni aucun conteneur du Spark. Si un rejeu a besoin d'un backend, lance-le en processus local sur un port libre (≥ 8090), arrêté à la fin.
- Aucune écriture Salesforce, aucun BUILD, aucune exécution SDS complète. Anthropic : uniquement le rejeu prévu au point 5, 10 $ au plus.
- Ne change pas `config/llm_routing.yaml` de façon commitée (une modification locale pour une mesure est permise, annulée ensuite et notée, comme pour la mesure Haiku du 08/12).
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
