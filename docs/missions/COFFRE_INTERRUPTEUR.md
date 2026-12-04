# Mission — Le coffre Salesforce derrière un interrupteur, comparé au RAG

Rédigée le 04/12/2026 pour une session Claude Code lancée sur le VPS, la nuit du 04 au 05/12. Accord de Sam le 04/12
(« ok, vas y »). But : que le passage de bout en bout sur Anthropic, prévu avec Sam le 05/12, puisse tourner avec le
coffre activé. Branche `ui/interface-adaptative`, répertoire `/root/workspace/wt-ui-adaptative`, partie de `8129f2e`.
Personne d'autre ne travaille sur cette branche cette nuit.

## 0. Cadre

- Le cadre des lots UI s'applique (`docs/missions/UI_ADAPTATIVE_LOT_B2.md` §0) : interdits `/root/workspace/digital-humans-production`,
  `digital_humans_db`, unités `digital-humans-*`, `git push`, écriture Salesforce ; environnement de test `env.sh`
  (backend 8022, worker, frontend 3022, base `dh_ui_db`, profil `test_gpu_complet` = Bolt) ; skill `dh-discipline-de-preuve` ;
  référence de tests re-mesurée sur une extraction propre de `8129f2e` ; commits atomiques en français avec preuve ;
  entrée datée dans `CHANGELOG.md`. Remets l'environnement de test dans l'état où tu l'as trouvé (interrupteur coupé).
- **Aucun appel aux modèles Anthropic.** Les générations et les jugements de cette nuit passent par le Spark :
  Bolt `http://127.0.0.1:18084/v1` (`nemotron-bolt`), Inkling `http://127.0.0.1:18085/v1` (`inkling2-mini`).
  Ne modifie rien sur le Spark.
- **Le coffre est en lecture seule** : `/root/workspace/coffre-sf/coffre`, dépôt git à part (22 690 fiches `.md`,
  dossier `_exclus` à ignorer, configuration Obsidian à ignorer). Tu n'y écris rien, tu n'y commites rien.
- Travaux antérieurs à lire avant de concevoir : `/root/workspace/coffre-sf/comparaison_rag/` (comparaison du
  02/12 sur le périmètre Apex : BM25 sur le coffre contre le RAG, générateur Inkling, juges Sonnet et Opus à
  l'aveugle — coffre préféré 28 fois, RAG 10 ; `comparer.py`, `questions.json`, `rapport.md`) et
  `/root/workspace/coffre-sf/etat/` (état de l'ingestion).
- **Le RAG ne doit jamais bloquer la boucle d'événements** (constat déjà fait sur ce projet : un appel RAG synchrone
  dans une route `async` gelait le serveur). Toute recherche dans le coffre suit la même règle : hors de la boucle
  (thread), index construit une fois, avec un verrou, et mesuré (temps de construction, mémoire, latence par requête).

## 1. Objectifs

**K1 — Cartographie (règle 5), avant de concevoir.**
- Tous les appelants du RAG (`rag_service.query_rag`, `query_collection`, `get_salesforce_context`,
  `get_code_context`, et les autres) : agent, collection, taille demandée, usage dans le prompt.
- Ce que couvre le coffre, par domaine, face aux collections du RAG et aux besoins de chaque agent (les 11 agents
  de `backend/config/agents_registry.yaml` ; Olivia = Business Analyst, Marcus = Solution Architect). Chiffre-le.
- Les documents propres à un projet (visibilité `filtre_visibilite(project_id)`) : où ils vivent, et le fait qu'ils
  ne sont pas dans le coffre.

**K2 — L'interrupteur.**
- Variable `DH_SOURCE_CONNAISSANCE` : `rag` (défaut, comportement actuel **identique à l'octet**), `coffre`, `mixte`.
  Une valeur inconnue arrête le démarrage (règle 6). En mode `coffre` ou `mixte`, un coffre absent ou vide arrête
  le démarrage : jamais de repli silencieux sur le RAG.
- Mode `coffre` : la connaissance générale Salesforce vient du coffre ; les documents propres au projet continuent de
  venir de leur source actuelle (dis exactement comment). Un domaine que le coffre ne couvre pas est **dit** (journal,
  et dans les métadonnées de la réponse), pas comblé en douce.
- Mode `mixte` : définis-le (par exemple coffre d'abord, complété par le RAG au-delà d'un seuil) et justifie-le avec
  les mesures de K4.
- Les résultats rendus gardent la forme attendue par les appelants actuels, pour ne toucher aucun agent. Chaque extrait
  porte sa source (fiche du coffre ou collection RAG), visible dans le prompt tracé.

**K3 — Preuves.**
- Tests rouges d'abord puis verts ; contrôle négatif : en mode `rag`, les contextes construits pour un jeu d'appels de
  référence (capturé **avant** toute modification, comme aux lots B et B2) sont identiques à l'octet ; valeur inconnue
  refusée ; coffre absent refusé ; une recherche ne bloque pas la boucle (test qui le prouve).
- Suite complète en fin de lot, comparée à la référence.

**K4 — Comparaison RAG / coffre, par agent, sans Anthropic.**
- Questions de référence pour chaque agent qui consulte la connaissance (reprends celles du 02/12 pour l'Apex et
  ajoutes-en pour Olivia, Marcus, Zara, Raj, Elena, Jordan, Aisha, Lucas), tirées de situations réelles de `dh_ui_db`.
- Pour chaque question : extraits du RAG, extraits du coffre, et réponse générée par Bolt avec chacun.
- Jugement à l'aveugle par Inkling (ordre tiré au hasard), **à titre indicatif** : écris-le comme tel. Prépare le même
  jugement par Sonnet et Opus (script prêt, non lancé), pour que Sam puisse le lancer le 05/12 s'il le veut.
- Rapport par agent : couverture, préférence, latence, taille des extraits, cas où le coffre manque.

**K5 — Passage réel limité, sur Bolt.**
- Interrupteur en mode `coffre` sur `dh-ui-backend` et `dh-ui-worker` : rejoue au moins une étape réelle d'un agent qui
  consulte la connaissance (par exemple Marcus ou Diego) sur une copie fraîche de l'exécution 186 (script du lot A
  `copie_186.py`), et montre dans `llm_interactions` que les extraits viennent du coffre (source citée). Puis même étape en
  mode `rag` pour comparaison. Remets l'environnement à `rag` à la fin.

## 2. Hors périmètre

Toute modification du coffre ou de son ingestion, le Spark, Anthropic, la production, le push, la fusion. Le
passage de bout en bout sur Anthropic se fera avec Sam le 05/12.

## 3. Rapport attendu

`docs/missions/RAPPORT_COFFRE_INTERRUPTEUR.md`, mêmes sections que les lots UI, et **en tête** : la recommandation
de mode (`rag`, `coffre` ou `mixte`) pour le passage du 05/12, avec ses raisons chiffrées et ce qui reste risqué.
