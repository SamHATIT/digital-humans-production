# Réécriture de l’historique du 08/12/2026 — table de correspondance

Le dépôt est public. Avant la première publication de la branche `ui/interface-adaptative`,
un mot de passe de comptes de test écrit en dur dans `backend/scripts/atelier/parcours_sds.py`
(commit d’origine `8d265db`, 06/12) a été retiré de l’historique non publié, à la demande de Sam.
Il est désormais lu dans `DH_PARCOURS_MOT_DE_PASSE` (environnement ou fichier d’environnement
de l’instance) ; absent, le script s’arrête en le disant.

- Outil : `git filter-branch --index-filter`, sur les commits postérieurs au parent de `8d265db`
  des six branches locales qui le portaient (aucune n’était publiée).
- Seul `backend/scripts/atelier/parcours_sds.py` change ; messages, dates, auteurs et nombre de
  commits sont identiques (vérifié branche par branche).
- Conséquence : les 44 commits ci-dessous ont un nouvel identifiant. Les identifiants cités dans
  les messages, les rapports de mission et le CHANGELOG sont les **anciens** : cette table les
  relie aux nouveaux.

| Ancien | Nouveau | Date | Titre |
|---|---|---|---|
| `8d265db` | `ad27ee7` | 2026-12-06 | Script de parcours de l'atelier et briefs, repris à l'identique |
| `b51dae5` | `9ee0de4` | 2026-12-06 | Parcours de l'atelier : peut viser le studio (--instance studio), défaut inchangé |
| `8ca6913` | `ae17ef5` | 2026-12-06 | Budget par exécution : une valeur illisible de DH_BUDGET_EXECUTION_USD est refusée |
| `daf8b1d` | `98c303c` | 2026-12-06 | WBS par destinataire : la docstring dit que le module n'est plus branché |
| `9f49a11` | `e22c934` | 2026-12-06 | Tests de garde : export Word éditable, sa route, plafonds de sortie |
| `6e280ee` | `40426bc` | 2026-12-06 | Export du SDS en phase 6 : la réponse du studio (F1.7a) l'emporte, /sds-editable la sert |
| `77db2c8` | `548b091` | 2026-12-06 | Mission FUSION : rapport final, preuves et entrée au CHANGELOG |
| `d24b76f` | `046bcd3` | 2026-12-07 | Liste des exécutions : un statut de pause du BUILD ne fait plus tomber la route en 500 |
| `f160f72` | `782234c` | 2026-12-07 | Mission WBS : fiche (passes par destinataire dans le WBS par lots) |
| `500d569` | `22488c9` | 2026-12-07 | WBS : passes par destinataire à la place du lot transverse unique, contrôle transverse par script |
| `57af60c` | `ddcae75` | 2026-12-07 | WBS : l'enveloppe asyncio de l'orchestrateur couvre toute la chaîne d'appels du WBS |
| `15a2ed3` | `a60da54` | 2026-12-07 | WBS : la passe par destinataire ne réécrit plus tout le WBS (cadrage du prompt + garde-fou) |
| `29eea0f` | `7116eeb` | 2026-12-07 | WBS : les appels des passes sont journalisés (mode tronqué à 20 caractères refusé par la base) |
| `4e6158f` | `a229544` | 2026-12-07 | Mission WBS : rapport final, preuves du rejeu 196 sur Bolt et entrée au CHANGELOG |
| `bc02010` | `421f109` | 2026-12-07 | WBS, complément Jordan : connexion de l'org + un déploiement par phase du BUILD, plafond contrôlé |
| `679c3f6` | `f4cba35` | 2026-12-07 | Complément Jordan : preuves (passe Jordan rejouée sur Bolt, lots 4 et 9), rapport et CHANGELOG |
| `ba08d46` | `e24b8ed` | 2026-12-07 | WBS, complément reprise : un appel coupé est rejoué une fois, plafond de sortie par appel en config |
| `fd1e8cb` | `e5f8bca` | 2026-12-07 | Complément reprise : preuves (sonde Bolt, mutations 7/7, mesures des sorties), rapport et CHANGELOG |
| `d656e8b` | `f8545db` | 2026-12-07 | Complément reprise : suite complète sur ba08d46 (1949 passés, 2 échecs identiques à la référence) |
| `4f8f544` | `8936f24` | 2026-12-07 | Test Vauclerc : plafonds de sortie des experts et du WBS relevés (décisions de Sam du 07/12) |
| `f711501` | `789929b` | 2026-12-07 | Mission correctifs Vauclerc : énoncé (entrées des experts, Elena, fiche projet, consentement Opus) |
| `3c7357f` | `63a36ac` | 2026-12-07 | Correctifs Vauclerc, lot A : livrables d'Aisha et de Jordan analysés, sections 12.7 / 12.8 demandées à Jordan |
| `23d099b` | `d90015c` | 2026-12-07 | Rapport correctifs Vauclerc : première version (lot A, accès dh_ui_db refusé) |
| `5e8fb66` | `5c9d438` | 2026-12-07 | Correctifs Vauclerc, lot B : un extrait par expert, aucune liste coupée au milieu |
| `3305269` | `12cba0a` | 2026-12-07 | Rapport correctifs Vauclerc : lot B |
| `8ac5c86` | `4685b30` | 2026-12-07 | Correctifs Vauclerc, lot C : Elena dans son délai, annulation effective, expert en échec visible |
| `2ef12ae` | `71f968c` | 2026-12-07 | Rapport correctifs Vauclerc : référence de la suite (23 échecs), lot C |
| `41ef808` | `1db1bf4` | 2026-12-07 | Correctifs Vauclerc, lot D : la fiche projet en vigueur, lue par chaque agent et par le SDS |
| `1bc3a83` | `737d084` | 2026-12-07 | Rapport correctifs Vauclerc : lot D, analyse et plan du lot E, CHANGELOG |
| `83fc075` | `f8c1664` | 2026-12-07 | Rapport correctifs Vauclerc : suite complète finale (1 986 passés, 22 échecs, aucun nouveau) |
| `a25dcd0` | `4c28e24` | 2026-12-08 | Mission correctifs Vauclerc, suite : énoncé (B bis Aisha et Lucas, alignement des 20 tests WBS-Sonnet, lot E) |
| `8d1f711` | `0d1722e` | 2026-12-08 | Correctifs Vauclerc, suite B bis : Aisha reçoit les règles hors objets, Lucas tous ses critères (exécution 198) |
| `b5e4f5d` | `c22d993` | 2026-12-08 | Rapport correctifs Vauclerc, suite : commit du lot B bis |
| `22b620a` | `00734de` | 2026-12-08 | Rapport correctifs Vauclerc, suite : commit de l'alignement |
| `94b56d0` | `e0fb535` | 2026-12-08 | Tests alignés sur la décision durable WBS-Sonnet (20 tests rouges depuis 4f8f544) |
| `081119c` | `bb3a1f9` | 2026-12-08 | Correctifs Vauclerc, lot E : pause réelle de l'appel sur le consentement Opus (15 min, relance dans le fil, 15 min) |
| `f20ab38` | `a4bbc02` | 2026-12-08 | Rapport correctifs Vauclerc, suite : commit du lot E |
| `9f10052` | `b052b25` | 2026-12-08 | Rapport correctifs Vauclerc, suite : suite complète finale (2 038 passés, 2 échecs de référence, aucun nouveau) |
| `45c45b7` | `8059bdb` | 2026-12-08 | Tests : le cache agents.id suit la base de test (test_f42 ne dépend plus de l'ordre) |
| `978ae1d` | `5055ac6` | 2026-12-08 | Rapport correctifs Vauclerc, suite : réponses de Sam (11 h 18) et correctif de test_f42 |
| `fa6aed5` | `a9c8c5b` | 2026-12-08 | Rapport correctifs Vauclerc, suite : fixture 198 gardée dans le dépôt (décision de Sam, 12 h 41) |
| `a7924c0` | `651ebe6` | 2026-12-08 | Sonde RAG : le premier /health après une inactivité sert le dernier vert au lieu d'un 503 |
| `6e030d9` | `473af07` | 2026-12-08 | Intégration : correctifs Vauclerc (lots A à E, test_f42) dans le studio |
| `5a6d88a` | `d14bd7e` | 2026-12-08 | Intégration : correctif de la sonde RAG dans le studio |
