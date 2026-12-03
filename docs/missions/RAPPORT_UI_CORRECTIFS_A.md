# Rapport — Correctifs du lot A (trois défauts d'affichage)

Session Claude Code autonome, sans humain pour répondre. Démarrée le 02/12/2026, interrompue vers 18:30 UTC
(abonnement suspendu), reprise le 03/12/2026.
Worktree `/root/workspace/wt-ui-correctifs`, branche `ui/correctifs-lot-a`, partie de `05787c1`
(= `a32d43e` + la fiche de mission).

Rien n'a été poussé. Je n'ai écrit ni dans `/root/workspace/wt-ui-adaptative`, ni dans la base `digital_humans_db`,
ni dans `dh_ui_db` (aucune écriture : les suppressions, `validate-all` et `resume` des scénarios ont été interceptés
dans le navigateur). Je n'ai touché ni aux unités `digital-humans-*` ni à `dh-ui-*`. Aucun fichier backend n'a été modifié.
Une écriture involontaire hors de mon répertoire est décrite au §6.

Discipline : « vérifié » veut dire exécuté, avec la sortie constatée. Sinon, j'écris « lu, non exécuté ».

## Commits

| Commit | Objet |
|---|---|
| `a8e7f40` | D1 : compteurs de revue cohérents sur la page des exigences |
| `3f138af` | Captures « avant » (code de `05787c1`), en/fr × 1440/768 |
| `f1f2c3e` | D2 : modèle de données de Marcus lisible, schéma à taille naturelle |
| `74f3933` | D3 : textes d'interface bilingues dans les rendus de livrables et de revue |
| (suivant) | Scripts de preuve, CHANGELOG et ce rapport |

## Environnement

- Mon Vite : `127.0.0.1:3023`, avec la config non commitée `frontend/vite.config.correctifs.ts` (proxy `/api` vers
  `127.0.0.1:8022`). `npm ci` a été lancé dans `frontend/` de mon worktree.
- Un second Vite temporaire sur `127.0.0.1:3024` a servi l'extraction propre de `05787c1`
  (`/tmp/correctifsA/base`) pour le contrôle négatif de D1 et pour la mesure eslint de référence. Il n'était plus
  actif à la reprise ; je ne l'ai pas relancé.
- Playwright : le module de `/root/.npm/_npx/dd4723f69cd11a73/node_modules` (1.59.1), via `NODE_PATH`.
- Données : utilisateur 26, projet 129 et exécutions 187 (conception de Marcus, use cases d'Olivia), 188 (revue
  d'architecture) et 189 (porte des experts). États mesurés au départ et à la reprise : 187 `completed`,
  188 `failed`, 189 `completed`, 190 `failed`. Projet 129 : 29 BR, toutes `validated`.
  Les statuts `waiting_architecture_validation` (188) et `waiting_expert_validation` + porte `after_expert_specs`
  (189) sont **simulés par interception réseau** (`page.route`), comme au lot A.
- Scripts : `docs/missions/preuves-correctifs-a/` (`captures.js`, `br_suppression.js`, `hors_revue.js`, `sonde.js`,
  `sonde_revue.js`, `eslint_compare.sh`, `chaines_en_dur.cjs`). Ils lisent le mot de passe dans `/tmp/lotA_scripts/mdp`.

---

## D1 — Compteurs contradictoires sur la page des exigences

### Cause constatée

Mesuré par `captures.js` sur le code de base. Page `/br-validation/129?executionId=190`, avec BR-001 « à modifier »
et BR-002 « OK » :

    barre : 29 validated 0 modified 0 pending
    aide  : Mark a requirement "To change" and comment: … (1 OK · 1 to change)

La cause lue dans la fiche est confirmée à la lecture du code et par cette mesure. La barre lit `stats`, le statut
serveur (`validate-all` a été lancé sur ce projet pendant le lot A, d'où 29 `validated`). La ligne d'aide compte la
revue locale.

Second défaut, constaté par exécution (`br_suppression.js`, base) : BR-001 est annotée, puis supprimée. Le DELETE
est intercepté et la liste renvoyée est la vraie liste moins BR-001. La BR disparaît de l'écran, mais son
annotation part dans `/resume` :

    resume : [BR-001 a_modifier « Also handle billing@ … », BR-002 ok]

### Correctif

- `reviewState.ts` : `restreindre` réduit la revue aux éléments présents. `compterRevue` renvoie OK, à modifier et
  sans avis, avec sans avis = présentes − OK − à modifier.
- `BRValidationPage.tsx`, en mode revue : la barre affiche « N OK · N à modifier · N sans avis · N éditée(s) »
  (en anglais : « to change », « not reviewed », « edited »). « Éditées » est le statut serveur `modified`.
  La parenthèse de la ligne d'aide est retirée. Seules les annotations des BR présentes sont envoyées.
- Hors mode revue, le rendu est inchangé.

### Preuves

- `frontend/tests/brReviewCounts.test.ts` : **rouge avant** (`does not provide an export named 'compterRevue'`),
  **5/5 après**. Le test couvre le comptage, la suppression, le non-envoi et l'incomplet sur une BR supprimée. Il
  comporte deux contrôles négatifs : une BR présente bloque toujours, et « sans avis » n'est jamais négatif.
  Commande : `node --test --experimental-strip-types tests/brReviewCounts.test.ts`.
- Navigateur, `br_suppression.js` après correctif
  (`preuves-correctifs-a/apres_D1_suppression.json`) :

      avant suppression : 1 OK 1 to change 27 not reviewed 0 edited      (1+1+27 = 29)
      après suppression : 1 OK 0 to change 27 not reviewed 0 edited      (28 présentes)
      resume            : [BR-002 ok]
      contrôle sans suppression : resume = [BR-001 a_modifier, BR-002 ok]

- Contrôle négatif hors mode revue (`/br-validation/129`), en capture pleine page, en/fr × 1440/768 :
  - le 02/12, base (Vite 3024) contre D1 : **identiques au pixel**, 4/4 ;
  - le 03/12, refait sur l'état final (D2 et D3 compris) contre les captures de base : la seule différence est un
    rectangle de 16 × 12 px dans l'en-tête, le compteur de crédits (14 893 → 14 879,
    `D1_hors_revue_final_seule_difference_credits.png`). En noircissant cette zone, la différence est `None`.
    Je ne sais pas ce qui a consommé ces 14 crédits. En dehors du login, mes scripts n'envoient aucune
    requête d'écriture qui ne soit pas interceptée. Je n'ai pas cherché plus loin.
- Captures : `captures-correctifs-a/{avant,apres}_br_{en,fr}_{1440,768}.png`.

---

## D2 — Modèle de données coupé à droite, schéma illisible

### Causes constatées (mesures DOM, `captures.js` + `sonde.js`, code de base)

| Mesure | 1440 px | 768 px |
|---|---|---|
| Tableau des objets : largeur / conteneur | 682 / 506 | 682 / 610 |
| Conteneur `overflow-x-auto` : `scrollWidth` / `clientWidth` | 682 / 506 | 682 / 610 |
| Cellules tronquées par `line-clamp` (rôle) | 17 | 17 |
| ERD de la vue d'architecture : rendu / viewBox | 456 / 2 148 (échelle 0,212) | 560 / 2 148 (0,261) |
| ERD du panneau de revue | 1 106 / 2 148 (0,515) | 610 / 2 148 (0,284) |

- **L'`overflow-x-auto` fonctionnait** : `scrollWidth` > `clientWidth`, le défilement existait. Aucun ancêtre en
  `overflow-hidden` ne coupait le tableau. Les ancêtres mesurés sont `max-h-[600px] overflow-y-auto` (le
  visualiseur) puis la carte `overflow-hidden`, plus large que le tableau. Le problème venait de deux choses :
  - la largeur minimale du tableau était de 682 px. Les noms d'API, en chasse fixe et sans point de coupure,
    imposaient leur largeur (`ContentDocumentLink`, colonne de 165 px ; `AI_Response_Audit_Log__c`, 242 px), et le
    tableau avait six colonnes ;
  - la place disponible n'était que de 506 px à 1440, parce que le livrable est dans la colonne centrale de la
    mise en page à trois colonnes. À 768, la grille passe à une colonne et la place est plus grande (610 px).

  La barre de défilement horizontale se trouvait au bas d'un tableau plus haut que la fenêtre de 600 px du
  visualiseur : on ne la voyait pas, et les colonnes de droite semblaient coupées.
- En plus, le rôle des objets était tronqué par `line-clamp-2`.
- **Schéma** : avec `useMaxWidth`, Mermaid rétrécit le SVG à la largeur du conteneur. Le zoom existant utilisait un
  `transform`, qui ne change pas la zone de défilement.
- Panneau de revue : le tableau des objets était dans un conteneur `overflow-hidden`, avec `truncate` sur le rôle.
- **Barre de navigation par-dessus le tableau : non confirmé.** En capture de fenêtre après défilement
  (`avant_archi_fenetre_*.png`), l'en-tête fixe reste en haut et le tableau est dessous. Le recouvrement vu au lot A
  est un artefact de la capture d'élément plus haute que la fenêtre : Playwright y incruste l'en-tête fixe. On
  retrouve le même artefact dans certaines captures d'élément de ce lot (`*_revue_onglet_*`, `*_archi_modele_*`).
  **Non corrigé**, puisque ce n'est pas un défaut de l'application.

### Correctif

- `deliverables/Coupable.tsx` : points de coupure `<wbr>` après `_`, `.` et `/` dans les identifiants. Un segment
  de trois caractères ou moins reste collé au précédent (`Log__c`, `Knowledge__kav`). Le composant est utilisé dans
  la colonne objet et dans toutes les cellules de `Tableau`.
- Tableau des objets : la nature passe sous le libellé (cinq colonnes au lieu de six). Le rôle s'affiche en entier,
  sans `line-clamp`, avec un minimum de 9rem et `overflow-wrap:anywhere`. L'`overflow-x-auto` reste en repli.
- `MermaidRenderer` :
  - nouvelle option `lisible`, qui rend le schéma à la taille du viewBox × zoom, avec défilement ;
  - bouton **Agrandir / Enlarge**, qui ouvre un plein écran par portail (Échap pour fermer) ;
  - le pourcentage de zoom devient le bouton de réinitialisation. L'icône « agrandir » servait à cela ; elle sert
    maintenant à « Agrandir ».

  `lisible` est appliqué aux deux ERD (vue d'architecture, panneau de revue). Les autres schémas gardent leur
  rendu, avec le bouton Agrandir en plus.
- Panneau de revue : `overflow-x-auto` remplace `overflow-hidden`, et le rôle s'affiche en entier.

### Preuves (après correctif, refaites le 03/12 après l'interruption)

| Mesure | 1440 px | 768 px |
|---|---|---|
| Tableau des objets : largeur / conteneur | 506 / 506 | 610 / 610 |
| Tableau des relations | 506 / 506 | 610 / 610 |
| Cellules tronquées | 0 | 0 |
| ERD vue d'architecture : rendu / viewBox | 2 148 / 2 148 (échelle 1) | idem |
| ERD panneau de revue | 2 148 / 2 148 (échelle 1) | idem |
| Plein écran : rendu, fermeture par Échap | 2 148 px, fermé | idem |
| Zone de revue (colonne de boutons en plus) : `scrollWidth` = `clientWidth` | 1 122 = 1 122 | 626 = 626 |
| Onglet « Modèle de données » du panneau | 1 172 = 1 172 | 676 = 676 |

- À 390 px de large (`sonde.js 390`), le tableau mesure 482 px et défile horizontalement : c'est le repli prévu.
- Stabilité du schéma (`sonde_revue.js`, 4 chargements, mesures à 1, 3 et 6 s) : `2148/2148` partout.
- Sources : `captures-correctifs-a/apres_mesures.json` (clés `archi`, `revue_svg`, `plein_ecran`) et
  `preuves-correctifs-a/D2_mesures_zone_revue.json`.
- Captures : `{avant,apres}_archi_{modele,fenetre,schema}_*`, `apres_archi_plein_ecran_*`,
  `{avant,apres}_revue_{onglet,remplie}_*`.

---

## D3 — Mélange de l'anglais et du français

### Cause constatée

Lue dans le code, puis mesurée par `chaines_en_dur.cjs`, qui parcourt l'arbre syntaxique TypeScript. Aucun des neuf
fichiers n'utilisait `useLang`. Les composants du lot A étaient écrits en dur en français, les panneaux plus anciens
en dur en anglais. Constaté en capture : en anglais, la vue d'architecture affichait « Modèle de données » et
« Diagramme (généré depuis les relations) » à côté de « Collapse ».

### Correctif

- Neuf fichiers passent par `t(en, fr)` : `ArchitectureView`, `UseCasesView`, `ReadableValue`, `review.tsx`,
  `StructuredRenderer`, `ValidationGatePanel`, `ArchitectureReviewPanel`, `DeliverableViewer` et `MermaidRenderer`.
- Les tables de libellés deviennent des paires `[anglais, français]`.
- Les messages d'erreur de validation sont bilingues. Les erreurs de chargement posées dans un effet sont gardées à
  `null` ou `''` et traduites au rendu, pour ne pas mettre `t` dans les dépendances d'effet.
- Les données des agents ne sont pas traduites : texte des BR et des UC, noms d'objets, sévérités `[high]`, libellé
  de porte servi par le backend.
- Français : vouvoiement, mêmes termes que `BRValidationPage` et `ExecutionMonitoringPage` (« use cases »,
  « à modifier », « Annuler »).
- `ArchitectureView` avait un helper local nommé `t` (lecture de champ JSON), qui aurait masqué `t` de `useLang`. Il
  est renommé `champ`.
- Le groupe « Sans BR » des use cases prend une clé vide. Son libellé est traduit au rendu, et il est toujours trié
  en dernier, comme avant.

### Preuves

- `chaines_en_dur.cjs` sur les neuf fichiers :

      base 05787c1 : TOTAL restantes : 259
      après        : TOTAL restantes : 0

  Chaque exception est listée avec sa raison dans `D3_inventaire_{avant,apres}.txt` :
  - paire `[en, fr]` passée à `t` au rendu ;
  - mot identique dans les deux langues (OK, Type, Description, Impact, Parent, Agent, Phase) ;
  - terme Salesforce (Flow, Trigger, Handler, Platform events, Screen flows, Master-Detail, Lookups) ;
  - classe CSS ;
  - code Mermaid généré ;
  - valeur de donnée comparée.

  **Limite du script** : il ne repère pas un mot isolé en minuscules sans accent (« oui », « non »). Je les ai
  cherchés à la main (`grep` sur `'oui'`, `'non'`, `'standard'`, `'custom'`, etc.) : il ne restait que des clés
  JSON.
- Captures après correctif, en/fr × 1440/768 : les textes sont dans la langue choisie (`apres_mesures.json`, clés
  `br_compteurs`, `revue_texte`, `experts_texte`, `uc_texte`).
- Console du navigateur : **aucune erreur** sur les cinq écrans, aux quatre combinaisons, avant comme après
  (`{avant,apres}_console_errors.json`, listes vides).

---

## Preuves transverses

- `npx tsc --noEmit -p tsconfig.app.json` : sortie vide, code 0 (dernière exécution après la dernière modification
  du code, celle de `MermaidRenderer`).
- `npx vite build --outDir /tmp/correctifsA/dist-verif` : `✓ built in 40.16s`. Seuls les avertissements de taille
  de bloc, qui existaient déjà, s'affichent.
- `node --test --experimental-strip-types tests/*.test.ts` : 73 tests, 73 réussis, 0 échec.
- eslint, par fichier touché, sur la base (extraction de `05787c1`) et sur l'arbre final
  (`preuves-correctifs-a/eslint_avant_apres.txt`) : **aucune nouvelle erreur**. Les erreurs qui restent existaient
  déjà sur la base, nombre et règle identiques :
  - ArchitectureReviewPanel : 6 ;
  - DeliverableViewer : 2 ;
  - MermaidRenderer : 2 ;
  - StructuredRenderer : 20 ;
  - ValidationGatePanel : 3 ;
  - 0 sur les autres fichiers, y compris `Coupable.tsx` et le test.
- La suite backend n'a pas été lancée : aucun changement backend, conformément à la fiche.

---

## Non confirmé

- Le recouvrement du tableau par la barre de navigation (D2) : c'est un artefact de capture, pas un défaut.
- « L'`overflow-x-auto` ne suffit pas » : le défilement fonctionnait. Le défaut venait de la largeur minimale du
  tableau et d'une barre de défilement hors de vue.

## Ouvert

- **Libellé de porte** : « Expert Specifications Review » est servi par le backend (`gate_label`), donc reste en
  anglais en français. Hors périmètre, puisque le backend n'est pas modifié.
- **Débordement de la page des exigences à 768 px** : la page pleine fait 865 px de large (839 px en français),
  avant comme après. Je ne l'ai pas corrigé : ce n'est pas l'un des trois défauts.
- **Spécification QA en JSON brut** dans la porte des experts (exécution 189). C'est le repli de
  `StructuredRenderer` quand `test_scenarios` est absent : le contenu commence par `raw_markdown`. Comportement
  antérieur, non traité.
- **Défilement horizontal sous ~500 px** : le tableau défile, et la barre reste au bas du tableau, donc peu visible.
- La colonne `Tableau` générique garde son `line-clamp-4`, avec le texte complet au survol, pour les sections autres
  que le modèle de données (automatisations, décisions). La fiche ne visait que le modèle de données.
- Les erreurs eslint antérieures (33 au total) ne sont pas traitées.

## Non fait, et pourquoi

- Pas de fusion dans `ui/interface-adaptative` et pas de push : interdits par la fiche.
- Pas d'écriture en base : les états nécessaires ont été simulés par interception.
- Le rendu à taille naturelle n'a pas été étendu aux autres schémas Mermaid (flows, SDS) : la fiche visait les deux
  ERD, et je voulais limiter l'impact. Ces schémas ont seulement le bouton Agrandir en plus.

## Décisions prises seul

1. Regrouper « Nature » sous le libellé, plutôt que garder six colonnes et défiler. C'est ce qui fait tenir le
   tableau à 1440 et à 768.
2. Couper les noms d'API aux `_`, `.` et `/`, plutôt que n'importe où (`break-all`), pour garder les noms lisibles.
3. Ajouter le bouton Agrandir à tous les schémas Mermaid (ajout pur), mais le rendu à taille naturelle aux deux ERD
   seulement.
4. Calculer le SVG dimensionné sur la chaîne (`DOMParser`), mémoïsée, et non par mutation du DOM (voir §6).
5. Garder « use cases », « flows » et « WBS » en français, comme le reste du studio.

---

## 6. Erreurs commises, interruptions

- **Écriture hors de mon répertoire** : en voulant ignorer ma config Vite, j'ai ajouté une ligne
  `vite.config.correctifs.ts` à `git rev-parse --git-path info/exclude`. Ce fichier est
  `/root/workspace/digital-humans-production/.git/info/exclude`, partagé par tous les worktrees. J'ai vu le chemin
  juste après et retiré la ligne. `tail` montre que le fichier finit de nouveau par
  `frontend/vite.config.ui-test.ts`, la ligne déjà présente avant. Aucun autre fichier de ce dépôt n'a été touché.
- **Première version de D2 défectueuse** : je posais `width` et `height` sur le SVG par `useLayoutEffect`. Elle
  donnait échelle 1 au premier passage, mais `sonde_revue.js` a montré un retour à `width="100%"` vers 6 à 10 s.
  React réapplique `dangerouslySetInnerHTML` à chaque rendu du parent (la page de suivi se rafraîchit), parce
  qu'un nouvel objet est passé à chaque rendu. Je l'ai remplacée avant le commit par une transformation de la chaîne
  SVG, mémoïsée ; c'est elle qui a été mesurée stable.
- **Une nouvelle erreur eslint introduite puis retirée** avant commit : `Coupable.tsx` exportait aussi `segments`
  (`react-refresh/only-export-components`).
- **Un `useEffect` qui aurait dépendu de `t`** dans `ArchitectureReviewPanel` (`react-hooks/exhaustive-deps`) :
  corrigé avant commit, avec l'erreur gardée à `null` ou `''` et traduite au rendu.
- **Scripts de capture** : deux échecs de sélecteur au premier lancement (texte de bouton avec icône ; panneau
  retrouvé par un bouton dont le libellé change). Ils sont corrigés et les captures ont été refaites en entier. Un
  gestionnaire de route a aussi échoué une fois sur une page en cours de fermeture : il est rendu tolérant, et la
  capture a été relancée.
- **Interruption du 02/12, ~18:30 UTC** (abonnement suspendu). À ce moment, D1 et les captures « avant » étaient
  commités, et D2 était écrit mais pas commité. À la reprise du 03/12 :
  - mes deux Vite (3023, 3024) étaient arrêtés. J'ai relancé le 3023 ; le 3024 n'était plus nécessaire ;
  - **toutes les mesures D2 ont été refaites** (`sonde.js` 1440/768/390, `sonde_revue.js`, `captures.js archi revue`)
    plutôt que reprises de l'avant-interruption. Elles donnent les mêmes valeurs ;
  - le contrôle négatif de D1 a été refait sur l'état final ;
  - le backend de test répondait 503 sur `/health` au premier appel, puis 200 ; son pid avait changé. Il a changé
    encore une fois pendant la session (un login a renvoyé un corps vide, la mesure a été relancée en entier après
    retour à 200). Je ne l'ai jamais redémarré moi-même ; je suppose que c'est l'autre session (lot B), sans l'avoir
    vérifié.

- **Arrêt du Vite** : `pkill -f "vite --config vite.config.correctifs.ts"` a aussi tué le shell qui le lançait,
  puisque le motif figurait dans sa propre ligne de commande. Le commit final, enchaîné dans la même commande, n'a
  pas eu lieu ; il a été refait à part. Le motif ne pouvait pas viser le Vite du lot B (`vite.config.ui-test.ts`,
  port 3022), qui tourne toujours.

## Fin de session

Mon Vite sur 3023 est arrêté : `ss -ltnp` ne montre plus que `127.0.0.1:3022` (lot B). `frontend/vite.config.correctifs.ts`
reste non suivi et non commité. `frontend/node_modules` vient de mon `npm ci`.
