# Mission — Correctifs du SDS après le test Arvelle (exécution 199), 14/12/2026

Session Claude Code autonome, sans humain pour répondre (Sam est en mission chez un client aujourd'hui). Worktree `/root/workspace/wt-correctifs-sds`, branche `correctifs/sds-arvelle-20261214`, partie de `ui/interface-adaptative` à `7f7a19c` (le studio). Skill **dh-discipline-de-preuve** obligatoire. Pas de délai fixe : vise la fin de journée ; ce qui n'est pas prêt et prouvé reste hors de la branche, dit dans le rapport.

## 0. Décisions de Sam (14/12, 10 h 53)
- Démarrer les corrections des défauts relevés par le juge de qualité sur l'exécution 199 (SDS « Arvelle Utilitaires », 31 BR, 76 UC, juge 6,88/10 « à réviser », couverture 88 %).
- **Inclure le juge de qualité dans le routeur** : il doit être journalisé et débité comme les autres appels.
- Les tests de bout en bout coûtent cher : **pas cette mission**. Ils viendront plus tard dans la semaine, après les corrections. Ici : **0 appel Anthropic**.
- Le barème des crédits (`model_pricing`) n'est pas tranché : **ne le change pas**.
- La fusion dans le studio est faite par Claude après vérification, pas par toi.

## 1. Pièces
- Base de travail : **`dh_ui_correctifs`**, copie de `dh_ui_db` faite le 14/12 à 10 h 55 (159 exécutions, dont la 199). `backend/.env` du worktree y pointe déjà. La clé Anthropic y est volontairement invalide et `ANTHROPIC_BASE_URL=http://127.0.0.1:9` : ne les change pas.
- Exécution 199, livrables (`agent_deliverables`) : 1258 BR, 1259 UC, 1260 synthèse d'Emma, 1261-1262 architecture, 1263 rapport de couverture, 1264 gap analysis, 1265 WBS, 1266-1269 experts (données, formation, QA, devops), **1270 SDS assemblé**, **1271 revue du juge** (lis-la en entier : notes, erreurs, synthèse).
- Python : `/root/workspace/digital-humans-production/backend/venv/bin/python3` (comme le studio, voir `/root/workspace/dh-ui-env/env.sh`).

## 2. Travail, par ordre de priorité
Pour chaque point : trouve la cause dans le code et prouve-la sur les données de la 199 ; écris le test rouge ; corrige ; test vert ; ajoute un contrôle négatif. **Distingue les défauts de la chaîne**, ce que le code produit mal, **des erreurs de raisonnement du modèle** sur ce projet précis. Les secondes ne se corrigent pas ici : liste-les dans le rapport.

1. **Le juge passe par le routeur** (`app/services/porte_qualite_sds.py`, `httpx.post` direct vers api.anthropic.com, ligne ~124). Cible :
   - appel par `llm_router_service`, journalisé dans `llm_interactions` avec l'`execution_id` ;
   - débité en crédits sur le compte du projet comme tout appel Opus ;
   - coût au tarif Opus 5.5 réel (4 $ / 20 $ le million ; il calcule aujourd'hui avec 5 / 25) ;
   - compté dans le montant Opus accepté de l'exécution, comme les autres appels Opus. Si ce mécanisme le bloquerait ou l'arrêterait, dis-le et ne choisis pas à la place de Sam.

   Vérifie avec `grep` qu'il ne reste **aucun appel Anthropic direct** dans `app/` hors routeur ; liste ceux que tu trouves.
2. **Le validateur de couverture donne de faux négatifs** (rapport 1263 : 88 %, automatisations 39,6 %). Il déclare absents des éléments présents dans le SDS :
   - NamedCredential `Sage_API`, ExternalCredential `Sage_OAuth`, règles de validation, Matching/Duplicate Rule, MessagingChannel, GenAiPromptTemplate ;
   - des éléments renommés volontairement par l'architecture (`DisponibiliteVehiculeService` devenu `AvailabilityService`) ;
   - des sections qu'il ne lit pas : points d'intégration, agents Agentforce, modèles de prompt, sécurité.

   Recalcule la couverture de la 199 avant et après, **hors ligne**, sur les livrables stockés. Les vrais manques doivent rester des manques (contrôle négatif).
3. **L'annexe A réintroduit un modèle abandonné.** Code : `pm_orchestrator_service_v2.py` ~4637-4681, « H13: Append pre-generated UCs as Annexe A ». Elle est ajoutée après « Fin de la spécification », avec les noms d'avant la consolidation de l'architecture (Rental__c, Vehicle__c, Maintenance__c, Asset, ServiceContract, WorkOrder, Rental_Agreement__c, Bypass_Statut_Loue, ReservationOverlapService). Le SDS ne doit plus porter deux modèles contradictoires. Choisis la solution la plus sûre et justifie-la :
   - retirer l'annexe ;
   - ou l'aligner sur les noms retenus par l'architecture, à partir des tables de correspondance des décisions AD-xx.
4. **Le WBS vise « 31 UC » au lieu de 76** (TASK-245, TASK-281 : plan de recette et PV). Trouve d'où vient le nombre donné au WBS (probablement le nombre de BR, ou une liste d'UC tronquée), corrige-le et teste sur le prompt construit.
5. **L'ordre des releases est impossible** (12.8). La Release 4 (flows qui appellent `AvailabilityInvocable` et `InvoiceInvocable`) précède la Release 5 (Apex), ce qui contredit 12.3. Trouve où le calendrier est produit (passes du WBS, Aisha, ou assemblage). Garantis l'ordre des dépendances (Apex avant les flows qui l'appellent), par contrôle ou par construction.
6. **Section 1.2 : le brief est réduit** à « Secteur : Logistique, Service Cloud, Unlimited », avec un secteur faux. Le besoin réel n'est pas restitué. Trouve la source (champs du projet plutôt que brief ?) et corrige.
7. **L'index 3.1 s'arrête à UC-030-04.** Les UC-031-01 à 05 n'apparaissent qu'en annexe et dans la traçabilité 6.11, et BR-031 est « non renseigné » en 4.1. Cherche une borne ou une troncature (décalage d'une unité, plafond de lot).
8. **Les tests d'Elena vérifient des comportements absents de la conception** (statut « Reportée », file de gestion de flotte, Origin « Agentforce », Scheduled Flow de relance Sage, etc. ; voir 1271). Diagnostique ce qu'Elena reçoit en entrée : seulement les UC, ou aussi la conception ? Propose un correctif. Implémente-le seulement s'il reste contenu et prouvable sans appel réel ; sinon décris-le précisément pour Sam.
9. **Finitions de l'assemblage** :
   - colonnes vides en 7.4 (sévérité) et 10.4 (KPI, plan de communication) ;
   - statut affiché « EN COURS » sur un SDS terminé ;
   - bloc Mermaid invalide en 12.1 (identifiant de nœud avec espaces et parenthèses) : assainissement des identifiants à la génération, pour tous les diagrammes.

## 3. Preuves et rapport
- Tests rouges puis verts, contrôles négatifs, et la **suite complète avant et après**, avec les mêmes échecs connus que la référence (mesure-la d'abord, règle 4).
- Recalculs hors ligne sur la 199 : couverture avant/après, extrait de l'assemblage avant/après pour les points 3, 6, 7 et 9 quand ils sont produits sans modèle.
- Rapport `docs/missions/RAPPORT_CORRECTIFS_SDS_ARVELLE.md` : fait (avec preuve), constats infirmés, erreurs du modèle hors périmètre, ouvert, non fait et pourquoi. **Ce qui change dans les requêtes envoyées aux modèles** (pour le test de bout en bout à venir).
- Commits en français (défaut, cause, correctif, preuve), un par correctif ; entrée au CHANGELOG.

## 4. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative`, ni à `/root/workspace/dh-atelier`, ni à `/root/workspace/digital-humans-production` (le venv s'utilise en lecture), ni à `/root/workspace/dh-ui-env/`.
- Bases : seule `dh_ui_correctifs` est écrite. `dh_ui_db` en lecture seule (`PGOPTIONS='-c default_transaction_read_only=on'`). `dh_atelier_db`, `digital_humans_db` et `dh_ui_parallele` interdites.
- **Aucun appel Anthropic**, aucun appel au Spark, aucune écriture Salesforce, aucune exécution SDS ou BUILD lancée. Aucune unité systemd redémarrée.
- Ne modifie pas `model_pricing` ni le barème.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
