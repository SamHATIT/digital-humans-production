# Mission — WBS sans trou sur l'intégration, reprise « WBS seul », plafond Opus sur le consommé (16/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-wbs-reprise`, branche `correctifs/wbs-reprise-20261216`, partie du studio `ui/interface-adaptative` à `fa7f87d` (consentement en deux temps et Stripe Tax fusionnés, migration 036). Skill **dh-discipline-de-preuve** obligatoire.

## 0. Contexte : le test de bout en bout du 16/12 (exécution 200, « Cycles Fontanel »)
- Studio, base `dh_ui_db` (lecture seule pour toi), projet 140, exécution 200. 27 BR, 67 UC, conception de Marcus (livrable 1276, 224 000 caractères) **approuvée par Sam** à 14:17:21 UTC.
- **Échec à 14:32:05 UTC** dans `resume_architecture_task` :
  `WbsNonProduitError: WBS non produit : WbsIncompletError: WBS incomplet après un appel de complément ; éléments de la conception sans tâche : apex : ErpStockClient / SyncStockErpQueueable / SyncStockErpService / JournalSynchroService.`
  Le WBS tourne sur Sonnet (`routage_par_tache.marcus/wbs`), par lots en parallèle (`wbs_par_destinataire.py`, `wbs_decoupe.py`), garde `_exiger_wbs` dans `pm_orchestrator_service_v2.py`. Les entrées et sorties des appels sont dans `llm_interactions` (execution_id = 200) et le grand livre dans `credit_transactions`.
- `last_completed_phase = phase3_3_coverage_gate` : le retry actuel repart en `phase3`, donc **refait les 4 appels Opus de Marcus** (~2 700 crédits) et la conception que Sam a validée. Il n'existe aucun point de reprise « WBS seul ».
- Pause Opus du 1er temps (marque `degraded` de l'exécution 200) : à 13:42:36 UTC, `consommes = 1234` sur un plafond de 1403 pour Olivia (appel suivant estimé 192), alors que le grand livre final ne donne que **1 044 crédits Opus** pour Sophie et Olivia (pm 101 + ba 943). Hypothèse de Claude, **non vérifiée** : le plafond compte les réservations des appels parallèles d'Olivia avant leur règlement (lignes « réservation : max_tokens=… ; réglée : … »). Sam a payé un supplément de 400 crédits peut-être pour rien.

## 1. WBS : les tâches d'intégration ne doivent plus manquer
1. **Lis avant de concevoir** : l'inventaire des éléments de la conception, l'attribution aux destinataires (Diego/apex, Zara/lwc, Raj/admin, Aisha/data, Jordan/devops, Elena/qa, Lucas/trainer), les prompts des lots, l'appel de complément, la garde. Dis pourquoi ces quatre classes sont restées sans tâche, preuve à l'appui, en relisant les entrées/sorties réelles du run 200 dans `llm_interactions` (lecture seule) : étaient-elles dans l'inventaire du lot apex ? dans son prompt ? la sortie les citait-elle sous un autre nom ? le complément les a-t-il reçues ?
2. Corrige la cause, pas le symptôme. Pas de repli silencieux : si un élément reste sans tâche après le complément, l'échec reste nommé.
3. Tests rouges puis verts, construits sur les données réelles du run 200 (conception 1276 et sorties enregistrées des lots, rejouées par un faux routeur) : le cas qui échouait passe ; contrôle négatif : un élément réellement absent des sorties fait toujours échouer la garde.
4. Si un rejeu réel aide, tu peux utiliser **Bolt ou Inkling sur le Spark** (tunnels `127.0.0.1:18084` et `18085`, gratuits). Dis-le dans le rapport. Jamais Anthropic.

## 2. Point de reprise « WBS seul »
1. Après une conception approuvée à la porte d'architecture, un échec du WBS doit pouvoir reprendre **au WBS**, en gardant la conception en vigueur, la couverture d'Emma et l'approbation de Sam (`validation_history`). Ajoute le point de reprise (checkpoint posé quand la porte est approuvée, ou dérivé de l'état réel) et branche-le dans `/execute/{id}/retry` et `/resume` (`SDS_RESUME_POINTS`, `point_de_reprise_exige`, `resolve_resume_point`). Un checkpoint inconnu reste refusé (409).
2. La reprise ne doit faire **aucun appel Opus de Marcus** ni rappeler Olivia ou Emma. Le consentement en deux temps déjà accordé reste valable (pas de nouvelle demande pour ce qui a été accepté).
3. Tests rouges puis verts avec un faux routeur qui compte les appels par agent et par tâche : reprise au WBS → seuls les appels WBS partent, puis les experts. Contrôle négatif : une exécution dont la porte d'architecture n'a **pas** été approuvée ne reprend pas au WBS.
4. Écris dans le rapport **la procédure exacte** pour reprendre l'exécution 200 du studio au WBS une fois la branche fusionnée (route, paramètres, ce qu'il faut voir dans le fil), et ce qu'elle coûtera (estimation fondée sur le grand livre du run 200 : WBS ≈ 1 620 crédits Sonnet mesurés).

## 3. Plafond Opus : ne compter que le consommé
1. Vérifie d'abord l'hypothèse du §0 sur les données du run 200 (grand livre, réservations, marque de pause) et sur le code (`consentement_opus_service.verifier_pour_appel`, `pause_opus`, `credit_service`). Si elle est fausse, dis-le et explique l'écart 1 234 / 1 044 ; ne corrige rien qui ne soit pas prouvé.
2. Si elle est vraie : le plafond compare **le consommé réglé + l'estimation de l'appel demandé** (et, si des appels du même agent sont en vol, leur estimation, pas leur réservation au max_tokens) au montant accepté. Explique le choix.
3. Tests rouges puis verts : appels Opus parallèles d'Olivia dont les réservations dépassent le plafond mais pas la consommation → pas de pause ; contrôle négatif : une consommation réelle qui dépasse → pause.

## 4. Libellés faux constatés pendant le test (petits, à faire ensuite)
- `frontend/src/studio/CarteConsentement.tsx` : « Le prochain appel de Marcus » en dur dans l'alerte de plafond ; l'agent doit être celui qui atteint le plafond (Olivia au 1er temps).
- `backend/app/services/pause_opus.py` : texte du plafond « l'appel suivant de ba » → prénom via `PRENOMS`.
Tests rouges puis verts, frontend compris (tests node, `tsc`, `vite build` sans toucher au `node_modules` du studio).

## 5. Preuves et rapport
- Mesure la suite complète avant (référence : 4 échecs connus `test_f1_5_chat_ancre` ×2, `test_vauclerc_b_extraits_experts` ×2, à remesurer) et après. Base de test : `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`, venv `/root/workspace/digital-humans-production/backend/venv/bin/python3`.
- Migration seulement si nécessaire, appliquée à `dh_ui_correctifs` seulement, après sauvegarde.
- Rapport `docs/missions/RAPPORT_WBS_REPRISE.md` : fait (avec preuve), constats infirmés, ouvert, non fait et pourquoi, procédure de reprise de l'exécution 200, ce qu'il faudra regarder à la reprise.
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG.

## 6. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative` (le studio, une exécution y est en échec et doit rester telle quelle), ni aux autres worktrees, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/`, ni au site public.
- Bases : seule `dh_ui_correctifs` est écrite. `dh_ui_db` en lecture seule (`PGOPTIONS='-c default_transaction_read_only=on'`) ; les autres bases sont interdites.
- **Aucun appel Anthropic, aucun appel Stripe**, aucune écriture Salesforce, aucune exécution SDS ou BUILD dans le studio, aucune unité redémarrée. Le Spark seulement en lecture de modèles (Bolt/Inkling), si utile.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
