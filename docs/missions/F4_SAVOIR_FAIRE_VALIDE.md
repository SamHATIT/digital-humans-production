# Mission F4 — Questions entre agents et savoir-faire validé (inspirés d'Hermes)

Rédigée le 05/12/2026 à la demande de Sam, qui veut retrouver dans Digital·Humans trois fonctions d'Hermes (Nous Research,
licence MIT) : la mémoire commune (traitée par F1.4, mémoire de projet), la communication entre agents, l'apprentissage
par création de compétences. À lancer **après F1 et F2** : une chaîne fiable d'abord. Même cadre que F1 §0. Budget
Anthropic : 3 $ au plus (validateur Opus compris). Lancée par enchaînement automatique après F2, le 05/12 au soir.

## 1. Questions entre agents
- Un agent peut poser une question à un autre agent pendant sa tâche (ex. Emma à Marcus : « où est le modèle de prompt de
  BR-020 ? » au lieu de le déclarer manquant ; un expert à Marcus : « la suite du modèle de données »).
- Passage obligé par l'orchestrateur ; nombre maximal d'allers-retours par tâche, budget en crédits, délai ; échange
  enregistré, rattaché à l'exécution, visible du client dans le fil (lien avec la direction « salle de revue » des
  maquettes) ; jamais d'échange entre projets.
- Preuve : rejeu des écarts d'Emma du 05/12 où une question à Marcus lève le faux écart avec citation.

## 2. Savoir-faire validé
- **Origine** : une leçon candidate ne naît que d'un fait vérifié — erreur corrigée qui passe ensuite tests ou
  déploiement, rejet d'Elena suivi d'une correction acceptée, correction du client. Exemple du 05/12 : « dans une règle de
  validation, tester IsClosed plutôt qu'un libellé de statut ».
- **Validateur** (décision de Sam : pas lui) : un modèle validateur dans le rôle d'un architecte Salesforce relecteur
  (Opus), sur critères fixes — vraie (citation de la documentation officielle tirée du coffre), générale (aucune donnée
  client, contrôle par script en plus du modèle), sans contradiction avec les leçons admises. Le rôle de validateur est un
  réglage : modèle, expert humain, ou les deux pour les leçons à fort impact.
- **Non-régression** : avant admission, rejeu sur des livrables passés (ex. conception de l'exécution 196) ; une leçon qui
  dégrade est refusée.
- **Format** : compétence au standard agentskills.io (comme les skills existants), versionnée, réversible ; on sait où
  chaque leçon a servi.
- **Usage** : les leçons admises sont chargées par les agents concernés selon la tâche ; elles alimentent plus tard la
  charte des réflexes et l'entraînement d'Inkling et Bolt.

## 3. Rapport
`docs/missions/RAPPORT_F4_SAVOIR_FAIRE.md`, même plan que F1.
