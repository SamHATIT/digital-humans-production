# Mission UI adaptative — Correctifs du lot A (trois défauts d'affichage)

Rédigée le 02/12/2026 pour une session Claude Code lancée sur le VPS. Demande de Sam le 02/12 (« corrige les 3 défauts »).
Branche **`ui/correctifs-lot-a`**, répertoire **`/root/workspace/wt-ui-correctifs`**, partie de `a32d43e`.

## 0. Cadre — à lire avant toute action

- **Une autre session Claude Code (lot B) travaille en même temps** dans `/root/workspace/wt-ui-adaptative`
  (branche `ui/interface-adaptative`). **N'y écris rien**, ne redémarre pas l'environnement de test
  (`dh-ui-backend`, `dh-ui-worker`, `dh-ui-frontend`), ne touche pas à ses fichiers ni à ses `node_modules`.
  La fusion de tes commits dans `ui/interface-adaptative` sera faite après la fin du lot B, pas par toi.
- Interdits, comme au lot A : `/root/workspace/digital-humans-production`, la base `digital_humans_db`,
  les unités `digital-humans-*`, `git push`, toute écriture Salesforce. Aucune modification du backend.
- **Ton frontend** : installe les dépendances dans `frontend/` de ton répertoire (`npm ci`), puis lance un
  Vite à toi sur **127.0.0.1:3023**, avec un proxy `/api` vers le backend de test **127.0.0.1:8022** (déjà
  démarré, ne le relance pas). Fais-le avec une config Vite à toi, non commitée (exemple :
  `/root/workspace/wt-ui-adaptative/frontend/vite.config.ui-test.ts`, à copier et adapter au port 3023).
  Arrête ton Vite en fin de session.
- **Données** : base `dh_ui_db` (copie de prod), en lecture via l'interface. Utilisateur de test 26
  (`lot-a-ui@example.com`, mot de passe dans `/tmp/lotA_scripts/mdp`), exécutions 187 (captures),
  188 (architecture), 190 (BR). Les états ont pu changer pendant le lot A (188 et 190 annulées) : s'il te faut
  une exécution en `WAITING_BR_VALIDATION` ou `WAITING_ARCHITECTURE_VALIDATION`, simule l'état par
  interception réseau Playwright et dis-le, plutôt que de modifier la base. Si tu dois écrire en base, c'est
  `dh_ui_db` seulement, et tu le dis.
- **Skill** : `dh-discipline-de-preuve`. « Vérifié » = exécuté et constaté ; sinon « lu, non exécuté ».
- Commits atomiques en français : défaut, cause, changement, **preuve exécutée**. Entrée datée dans `CHANGELOG.md`.

## 1. Les trois défauts (constatés sur les captures du lot A, `docs/missions/captures-lot-a/`)

### D1 — Compteurs contradictoires sur la page des exigences (`BRValidationPage.tsx`)

Constat (`apres_A3_br_rempli.png`) : en haut, « 0 validated · 0 modified · 29 pending » ; juste au-dessus des
cartes, « (1 OK · 1 to change) ». Cause lue dans le code, à confirmer : les compteurs du haut viennent du
statut serveur des BR (`stats`, mis à jour par l'édition et par `validate-all`), la ligne d'aide vient de la revue
élément par élément (`compter(review)`). Deux notions, mêmes mots.

Correctif attendu :
- **En mode revue** (`executionId` présent) : les compteurs du haut montrent la revue —
  `N OK · N à modifier · N sans avis`, avec « sans avis » = BR non supprimées − OK − à modifier. Le nombre de BR
  **éditées** par le client (statut serveur `modified`) reste affiché, sous un libellé qui dit ce que c'est
  (« éditée(s) » / « edited »). La parenthèse en double de la ligne d'aide disparaît.
- Une BR supprimée après avoir été annotée ne compte plus, et son annotation n'est pas envoyée.
- **Hors mode revue** : comportement inchangé (contrôle négatif : capture avant/après identique).

### D2 — Modèle de données de Marcus coupé à droite, schéma illisible (`ArchitectureView.tsx`)

Constat (`apres_A2_modele_de_donnees_et_diagramme.png`, largeur 532 px) : la colonne de droite des tableaux est
coupée (« Objet UNIQU… », « EntitlementI… ») ; le schéma `erDiagram` est réduit au point d'être illisible ; la barre
de navigation paraît recouvrir le tableau.

Correctif attendu :
- Aucune colonne coupée à aucune largeur : trouve **pourquoi** l'`overflow-x-auto` existant ne suffit pas (parent
  en `overflow-hidden`, largeur fixée, troncature CSS ?) et corrige la cause. Le contenu se lit en entier, avec
  défilement horizontal si nécessaire.
- Schéma : il ne doit plus être rétréci jusqu'à l'illisible. Rendu à une taille lisible avec défilement, et un
  bouton « Agrandir / Enlarge » qui l'ouvre en plein écran (zoom du `MermaidRenderer` existant si possible).
  Applique-le aux deux schémas (vue d'architecture et panneau de revue `ArchitectureReviewPanel`).
- Barre de navigation : vérifie si le recouvrement est réel (capture de la fenêtre après défilement) ou un
  artefact de la capture pleine page (en-tête fixe). Corrige seulement s'il est réel, et dis ce que tu as constaté.

### D3 — Mélange de l'anglais et du français

Constat : l'application est bilingue (`contexts/LangContext.tsx`, `const { t } = useLang(); t('English', 'Français')`,
bascule dans l'en-tête). Les composants du lot A ont leurs textes **en dur en français** (`deliverables/*` :
`ArchitectureView`, `UseCasesView`, `ReadableValue`, `review.tsx`, plus les ajouts du lot A dans
`StructuredRenderer`, `ValidationGatePanel`, `ArchitectureReviewPanel`) ; les panneaux existants
`ArchitectureReviewPanel`, `ValidationGatePanel`, `StructuredRenderer` et `DeliverableViewer` sont **en dur en
anglais** (aucun n'utilise `useLang`).

Correctif attendu :
- Tous les textes d'interface de ces fichiers passent par `t(en, fr)`, dans les deux langues. Les données
  produites par les agents (texte des BR, des UC, noms d'objets) ne se traduisent pas.
- Français : vouvoiement, termes du studio déjà utilisés ailleurs (regarde `BRValidationPage` et
  `ExecutionMonitoringPage` pour le ton). Anglais : naturel, pas de calque du français.
- Les messages d'erreur de validation côté interface aussi (ex. « Commentaire manquant pour : … » est déjà bilingue
  dans `BRValidationPage` ; vérifie les autres).
- Preuve : un petit script (non commité ou dans `docs/missions/preuves-correctifs-a/`) qui liste les chaînes
  visibles restantes en dur dans ces fichiers, avant et après, avec les exceptions justifiées.

## 2. Preuves exigées

- `tsc --noEmit` : 0 erreur ; eslint mesuré avant/après sur chaque fichier touché, pas de nouvelle erreur.
- Captures Playwright **avant/après**, en **anglais et en français**, à **1440 px et 768 px** de large, dans
  `docs/missions/captures-correctifs-a/` : page des exigences en mode revue (avec 1 OK et 1 à modifier saisis),
  vue d'architecture (modèle de données + schéma), panneau de revue d'architecture, porte des experts
  (statut simulé, comme au lot A), use cases d'Olivia.
- Console du navigateur sans erreur sur ces écrans.
- La suite backend n'est pas concernée (aucun changement backend) : ne la lance pas.

## 3. Hors périmètre

OpenUI et le chat (lot B, en cours ailleurs), le backend, les portes configurables et la migration `029`,
toute fusion, tout push.

## 4. Rapport attendu

`docs/missions/RAPPORT_UI_CORRECTIFS_A.md` : pour chaque défaut, la cause constatée, le correctif, la preuve
(captures, commandes et sorties) ; non confirmé ; ouvert ; non fait et pourquoi ; erreurs commises.
