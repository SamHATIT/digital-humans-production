# Mission F3 — Router par tâche : étude chiffrée et premier essai (WBS découpé sur Bolt contre Opus)

Rédigée le 05/12/2026 à la demande de Sam : « c'est la tâche qui compte, pas l'agent » ; distribuer Opus, Sonnet ou
Bolt selon la tâche pour tenir les coûts. Cette mission **étudie et mesure** ; elle ne change pas le routage en
production. Constat n° 12 de `/root/workspace/essai-anthropic-20261205/CONSTATS_ESSAI_20261205.md`. Même cadre que F1 §0.
Budget Anthropic : 5 $ au plus (essai Opus du §2.3 compris).

## 1. Contexte
Le routage est aujourd'hui par agent (`backend/config/llm_routing.yaml` : orchestrateur = Opus, travailleur = Sonnet).
Chaque appel enregistre déjà son agent et son mode dans `llm_interactions` (`marcus/design`, `marcus/wbs`,
`emma/fix_instructions`, `olivia/generate_uc`…). Bolt sur le Spark : `http://127.0.0.1:18084/v1`, `nemotron-bolt`,
contexte 131 072 (mesuré le 05/12) ; Inkling : `127.0.0.1:18085`, `inkling2-mini`. Ne rien modifier sur le Spark.

## 2. Objectifs
**F3.1 — Étude par tâche.** Depuis `llm_interactions` (toutes exécutions SDS et BUILD disponibles en lecture seule,
`dh_ui_db`, et une extraction en lecture seule de la production si nécessaire, sans écrire) : par (agent, mode) — nombre
d'appels, tailles d'entrée et de sortie (médiane, p95, max), durée, taux d'échec et de troncature, coût. Classer chaque
tâche : raisonnement d'architecte, longue sortie structurée, répétitif cadré, vérification, conversation, mécanique.

**F3.2 — Proposition de table de routage par tâche.** Pour chaque tâche : modèle proposé, repli annoncé, limite de sortie
et découpage obligatoire au-delà, mise en cache, confidentialité (contenus qui ne quittent pas le Spark), coût par SDS qui
en résulte comparé à aujourd'hui. La table est une proposition argumentée, pas une mise en service.

**F3.3 — Essai comparatif sur le WBS.** Entrée : la conception révisée de l'exécution 196 (sauvegardée dans
`/root/workspace/essai-anthropic-20261205/apres-revision/`). (a) WBS découpé par section sur Bolt, assemblage et
dépendances par script (ordre des types : données → sécurité → automatisations → Agentforce → interface), contrôle de
complétude par script (chaque composant de l'inventaire a sa tâche, sinon relance de la section) ; (b) WBS en un appel
sur Opus avec une limite de sortie suffisante. Comparer : complétude, cohérence des dépendances, attribution aux agents
du BUILD, durée, coût. Si F2 n'est pas encore livrée, construire l'inventaire minimal nécessaire au contrôle dans cette
mission, en le signalant.

**F3.4 — Deux essais de tâches plausibles sur Bolt.** `olivia/generate_uc` et `emma/fix_instructions` (avec citation
obligatoire) rejoués sur les entrées de l'exécution 196, jugés sur pièces contre les sorties d'Opus / Sonnet du 05/12.

## 3. Preuves exigées
Tableaux de l'étude reproductibles (requêtes et scripts commités), sorties brutes des essais, contrôle de complétude
exécuté, coût réel mesuré. Aucune modification de `llm_routing.yaml` en dehors d'un profil d'essai clairement nommé.

## 4. Rapport
`docs/missions/RAPPORT_F3_ROUTEUR.md` : l'étude, la table proposée, les résultats des essais, ce qui est prouvé, ce qui
ne l'est pas, la recommandation pour Sam.
