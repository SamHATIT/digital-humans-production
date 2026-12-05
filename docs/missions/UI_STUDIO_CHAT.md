# Mission UI-S — Le studio devient une interface de conversation (chat central, objets dynamiques par étape)

Rédigée le 05/12/2026. Accord de Sam le 05/12 (« cette fois-ci n'oublie pas d'intégrer l'interface »). Branche
`ui/studio-chat`, répertoire `/root/workspace/wt-studio`, partie de `6760703`. **Cette mission remplace l'intention mal
traduite des lots A/B/C** : ils ont livré des vues fixes et un chat à écrans enfermé dans un panneau, alors que Sam
voulait que l'interface elle-même devienne la conversation. Relis la §1 avant chaque décision.

## 1. La demande de Sam, mot pour mot (05/12/2026) — elle fait foi
- « J'aimerais bien faire évoluer l'interface qu'utilisent mes clients pour avoir quelque chose de moins "site web" et plus
  interface dynamique avec un chat en interface centrale (un peu à la Google Studio) et des objets et outils dynamiques
  selon les besoins. Il faut aussi qu'il puisse échanger avec tous les agents et échanger sur des formulaires ou des
  documents, tableaux etc. selon les étapes. […] Garde la charte graphique et l'identité mais porte une bonne touche de
  modernisme. »
- « C'est très bien les frises de chaque côté mais ça fait trop site web et pas interface de studio moderne. […] Le menu à
  gauche n'est là que parce qu'il est cliquable, sinon quel intérêt de lui dire qu'il est dans l'architecture à droite et
  à gauche. On ne devrait en avoir qu'un, et qui est cliquable pour voir les étapes passées par exemple, et signale où on
  en est. Le principal écran est une fenêtre de chat avec éventuellement les lignes d'activité de l'agent, par exemple les
  requêtes qu'il fait, comme quand Claude "pense" ou "réfléchit", et la possibilité pour le client d'engager le dialogue
  s'il le souhaite. Inutile de compliquer les choses. »
- Sur le consentement Opus : « inutile d'avoir un bandeau puisque la zone de dialogue permet d'alerter le client et d'être
  sûr qu'il réponde, on est en mode interactif après tout. »
- Sur les vues livrées le 05/12 : « ça n'a rien d'adaptatif, c'est un tableau dans un site web ».

## 2. Les maquettes de référence (validées comme direction par Sam le 05/12)
Dans `docs/missions/maquettes-studio/` (balisage HTML d'un canevas de conception : styles en ligne, lis-les comme une
spécification visuelle ; `support.js` n'est pas fourni, ne cherche pas à les exécuter) :
- `Main.dc.html` — l'écran de suivi : une seule colonne d'actes cliquable à gauche, le fil au centre (séparateur par acte,
  livrable d'Olivia rendu en écran dans le fil avec ses gestes, lignes d'activité repliables de Marcus, question du client
  en cours de route et réponse de l'agent), zone de saisie « l'agent continue de travailler pendant que vous écrivez »,
  panneau de détail à droite **seulement au clic** sur un élément.
- `Fil.dc.html` — direction B, **mode par défaut** : une colonne centrale, actes en pastilles, formulaire de cadrage
  pré-rempli par Sophie dans le fil, carte de consentement Opus dans le fil, raccourcis @ pour tous les agents.
- `Atelier.dc.html` — direction A, **quand un livrable volumineux sort** (exigences, cas d'usage, conception, SDS) : le
  chat à gauche, le livrable ouvert à droite comme espace de travail (tableau filtrable, états, actions).
- `Salle.dc.html` — direction C, **aux portes de validation** (exigences, architecture) : participants, document au
  centre avec commentaires sur une ligne, discussion à droite, correction proposée sous forme de différence à appliquer.
Charte : `frontend/src/styles/tokens.css` (ink, bone, brass, couleurs d'acte), Cormorant Garamond italique pour les noms
d'agents et les titres, Inter pour le texte, JetBrains Mono pour les repères. Moderne : coins arrondis, pastilles,
densité d'outil, pas d'ornement de site.

## 3. Cadre
- Interdits : `/root/workspace/digital-humans-production`, `digital_humans_db`, unités `digital-humans-*`, `git push`,
  écriture Salesforce, cloud Thesys. Skill `dh-discipline-de-preuve` ; tests rouges d'abord ; commits atomiques en
  français ; `CHANGELOG.md`.
- **Une autre session (missions F1, F2, F4) travaille dans `/root/workspace/wt-ui-adaptative` et utilise
  l'environnement de test** (`dh-ui-backend` 8022, `dh-ui-worker`, `dh-ui-frontend` 3022) : ne redémarre aucune de ces
  unités, n'écris rien dans ce répertoire. Lance ton propre serveur Vite sur **127.0.0.1:3023** (configuration à toi,
  proxy `/api` vers 8022). Le backend peut redémarrer sous tes pieds : réessaie.
- Partage des fichiers avec F1 : F1 modifie la visionneuse et la connexion (`frontend/src/services/api.ts`), le contexte
  du chat côté serveur (`contexte_projet_chat.py`, route du chat dans `hitl_routes.py`) et le routeur. **N'y touche pas** :
  ajoute tes fonctions dans de nouveaux fichiers ; si tu as besoin d'une évolution côté serveur, mets-la dans de nouveaux
  modules et routes, et liste dans le rapport ce qui devra être raccordé à l'intégration.
- Données réelles pour construire et capturer : exécution 196 (projet 135) dans `dh_ui_db`, en lecture seule (exigences,
  cas d'usage, conception révisée, écarts, SDS). Connexion de test comme les lots précédents (rapports
  `RAPPORT_UI_LOT_B.md`, `RAPPORT_UI_CORRECTIFS_A.md`).
- Générations : catalogue OpenUI du lot B (`frontend/src/openui/`, validateur `frontend/scripts/openui-valider.mjs`,
  prompt versionné) sur Bolt `127.0.0.1:18084` ; Anthropic 2 $ au plus pour deux ou trois générations de contrôle.

## 4. Objectifs
**S1 — L'écran d'exécution devient le fil.** `/execution/:id/monitor` remplacé par l'écran de la maquette `Main` /
`Fil` : une seule colonne d'actes (cliquable : un acte terminé ramène le fil à cet acte et ouvre son livrable ; l'acte en
cours est signalé) ; plus de seconde frise, plus de grand portrait d'agent ni de « live preview » décoratif ; en-tête
mince (projet, exécution, modèle en cours, durée, crédits).

**S2 — Lignes d'activité réelles.** Chaque agent au travail montre ses étapes repliables, tirées d'événements réels
(progression enregistrée, appels journalisés, recherches RAG) — jamais de texte inventé. Ce qui n'est pas observable
n'est pas affiché ; le rapport dit quelles sources tu as branchées.

**S3 — Dialoguer avec tous les agents.** Zone de saisie toujours disponible, mention @ de n'importe lequel des onze
agents, jointure de document ; l'agent en cours répond sans interrompre son travail. Sophie et Marcus peuvent répondre par
un écran (lot B) ; les autres en texte tant que le serveur ne l'ouvre pas (à lister pour l'intégration).

**S4 — Les livrables arrivent dans le fil, sous la forme qui convient.** À la sortie de chaque livrable, un message de
l'agent avec un écran construit depuis le livrable réel et les gestes de l'étape : exigences en cartes à valider ou
corriger, couverture exigence → cas d'usage avec les trous, cas d'usage (bouton vers l'atelier), écarts d'Emma à arbitrer,
choix d'architecture à trancher, SDS (lire, imprimer, télécharger). Écran généré via le catalogue quand c'est possible,
vue fixe actuelle en repli (dite comme repli).

**S5 — L'atelier pour les gros livrables.** Ouverture à la demande d'un espace de travail à droite (maquette `Atelier`) :
tableau filtrable des cas d'usage, des exigences, sections de la conception ; actions (valider, annoter, demander une
reprise) qui partent dans le fil comme messages.

**S6 — La salle aux portes de validation.** Aux portes `WAITING_BR_VALIDATION` et `WAITING_ARCHITECTURE_VALIDATION`,
mise en page `Salle` : document au centre, commentaire sur un élément, discussion à droite avec les agents concernés,
valider / demander une révision. Réutilise ce qui marche dans `ArchitectureReviewPanel` et la validation élément par
élément du lot A.

**S7 — Le consentement dans le fil.** Quand le montant Opus accepté approche, Sophie le dit dans le fil avec une carte à
deux choix (continuer sur Opus avec le supplément estimé / passer sur Sonnet), comme dans `Fil.dc.html`. Côté serveur
(nouveaux modules) : lecture de la consommation et enregistrement d'un consentement complémentaire tracé. La mise en pause
de l'exécution en attendant la réponse touche le routeur (zone de F1) : la préparer, la décrire, la lister pour
l'intégration, sans la brancher.

**S8 — Le cadrage dans le fil.** La création de projet commence par Sophie : formulaire pré-rempli depuis le brief
(nom, produit, org cible, existant ou greenfield, objectif), qui relève les contradictions avec le brief (cas du 05/12 :
brief « org existante » saisi en greenfield).

## 5. Preuves exigées
- **Contrôle de conformité** dans le rapport : chaque phrase de la §1 en face de l'écran qui la satisfait et de la capture
  qui le prouve ; ce qui n'est pas satisfait est dit.
- Captures Playwright sur 3023 avec l'exécution 196 : fil par défaut, acte passé rouvert, lignes d'activité, @mention et
  réponse, livrable d'Olivia dans le fil, atelier ouvert sur les cas d'usage, salle à la porte d'architecture, carte de
  consentement, cadrage ; bureau 1440 px, sombre ; un écran à 390 px ; console sans erreur ; aucun appel réseau externe
  autre que les polices.
- Tests (rouges d'abord) sur la logique nouvelle (sélection du mode, construction des écrans depuis les livrables, données
  d'activité, consentement côté serveur). Suite complète verte comparée à la référence re-mesurée sur `6760703`.

## 6. Hors périmètre
Déploiement, fusion avec `ui/interface-adaptative` (elle se fera avec F1 à l'intégration), écrans du BUILD.

## 7. Rapport
`docs/missions/RAPPORT_UI_STUDIO_CHAT.md` : conformité (§5), fait (preuve exécutée), non confirmé, ouvert, à raccorder à
l'intégration (fichiers de F1 et routeur), décisions prises seul, erreurs, coût Anthropic.
