# Mission — Deux correctifs avant le test de bout en bout du 11/12 au soir

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-parallele-sds`, branche `perf/parallele-sds-20261209` (lis d'abord `docs/missions/RAPPORT_PARALLELE_SDS.md`, §8.1 et S7). Skill **dh-discipline-de-preuve** obligatoire. **Délai : terminé et commité avant 16 h 30 (heure de Paris, 15 h 30 UTC)** ; Sam fait un test de bout en bout par l'interface en fin de journée, après fusion par Claude. Si un correctif n'est pas prêt et prouvé à temps, laisse-le de côté proprement (rien de demi-fait dans la branche) et dis-le dans le rapport.

## 0. Décisions de Sam (11/12, 12 h 44)
- Corriger avant le test, si possible, les deux défauts préexistants notés par la mission du 09/12.
- La branche sera fusionnée dans `ui/interface-adaptative` par Claude, avec `DH_CONCURRENCE_WBS=12` posé dans l'environnement du studio. **Ne fusionne pas toi-même, ne touche pas à l'environnement du studio.**
- La queue des passes du WBS reste telle quelle.

## 1. Correctif A — contexte du projet de la section 3 d'Emma (§8.1)
Défaut : l'orchestrateur (`pm_orchestrator_service_v2.py`, appel de `generate_uc_section_batched`) passe `project_context={"name":…, "description":…}`, alors que `sds_section_writer.generate_uc_section_batched` lit `project_context.get("project", {})` et `get("business_requirements")` : `context_block` est toujours vide, donc ni contexte projet dans le prompt, ni `MARQUEUR_CACHE`.
1. Vérifie d'abord (règle 4) ce que la fonction attend et ce que les autres appelants lui passent ; vérifie dans une trace réelle (198, `dh_ui_parallele`, lecture) que le bloc est vide.
2. Test rouge : sur un appel réel de l'orchestrateur (faux routeur), le prompt de chaque lot de la section 3 contient le contexte du projet et le marqueur ; contrôle négatif.
3. Correctif dans l'appelant (passer la structure attendue, avec les données réelles du projet et des BR), sans changer le reste du prompt.
4. Le marqueur existant, la section 3 a une partie commune marquée : branche-la sur `amorce="debut"` comme le WBS (décision de Sam du 09/12 : amorce seulement s'il existe une partie commune marquée). Vérifie que la partie commune dépasse le minimum de mise en cache (512 jetons pour Sonnet 5.5 et Opus 5.5, doc Anthropic) ; sinon pas d'amorce, dis-le.
5. Mets à jour les références à l'octet qui changent **par construction** (section 3 seulement) en le disant explicitement dans le commit et le rapport ; toute autre référence doit rester identique.

## 2. Correctif B — prix des lectures de cache dans le routeur (S7.3)
Défaut : `CACHE_LECTURE_X = 0.10` (`llm_router_service.py`) pour tous les modèles. Doc Anthropic « prompt caching » (vérifiée par Claude le 11/12) : lectures de cache **0,1 × l'entrée en général, mais 0,05 × pour Opus 5.5 et Sonnet 5.5** (Sonnet 5.5 : entrée 2 $, lecture 0,10 $ ; Opus 5.5 : entrée 4 $, lecture 0,20 $ ; Haiku 5.5 : 0,01 $ sur 0,10 $, et 0,05 $ sur 0,50 $ au-delà de 100 000 jetons). Écritures : 1,25 × (5 min), 2 × (1 h), inchangées.
1. Trouve tous les endroits où le coût des lectures et écritures de cache est calculé (routeur, débit des crédits, `executions.total_cost`, juge de qualité s'il compte le cache) ; dis lesquels sont concernés.
2. Test rouge : coût calculé pour un appel Sonnet 5.5 et Opus 5.5 avec lectures de cache = valeur de la grille ; contrôle : un modèle à 0,1 × reste à 0,1 ×.
3. Correctif : multiplicateur de lecture par modèle (table explicite ; un modèle absent de la table : refus explicite ou valeur par défaut **dite** dans le journal, pas de repli silencieux).
4. Ne change pas le barème des crédits (`model_pricing`) : c'est une décision de Sam à venir (protocole du 08/12).

## 3. Preuves
- Tests rouges puis verts, contrôles négatifs, suite complète avant / après (mêmes échecs connus : `test_f1_5_chat_ancre` ×2 ; les tests sensibles aux délais déjà notés).
- Aucun appel Anthropic réel, aucun rejeu Spark : les tests suffisent (le test de bout en bout de Sam ce soir servira de vérification réelle).
- Rapport : ajoute une partie « Correctifs du 11/12 » au rapport existant (fait, preuves, ce qui change dans les requêtes, non fait). Commits en français : défaut, cause, correctif, preuve ; entrée au CHANGELOG.

## 4. Interdits
- Ne pousse rien, ne fusionne rien. Ne touche ni à `/root/workspace/wt-ui-adaptative`, ni à `/root/workspace/dh-atelier`, ni à `/root/workspace/digital-humans-production`, ni à `/root/workspace/dh-ui-env/anthropic.env`.
- `dh_ui_db` en lecture seule ; seule base écrite : `dh_ui_parallele` ; `dh_atelier_db` et `digital_humans_db` interdites.
- Aucune unité redémarrée, aucun conteneur du Spark, aucun appel Anthropic, aucune écriture Salesforce.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
