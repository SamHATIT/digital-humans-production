# Rapport — Mission UI adaptative, lot C : vues interactives

Session Claude Code autonome (aucun humain pour répondre), 03/12/2026.
Worktree `/root/workspace/wt-ui-vues`, branche `ui/vues-interactives`, partie de `479fe5c`
(= `6023564` + la fiche de mission). Rien n'a été poussé ni fusionné.

Je n'ai rien écrit dans `/root/workspace/wt-ui-adaptative`, et je n'ai pas redémarré `dh-ui-backend`,
`dh-ui-worker` ni `dh-ui-frontend` (tous trois `active` en fin de session).
Je n'ai pas non plus touché à `/root/workspace/digital-humans-production`, à `digital_humans_db`,
aux unités `digital-humans-*`, à Salesforce ni au cloud Thesys.
Aucun appel LLM. La base `dh_ui_db` n'a été lue qu'en lecture seule : `set_session(readonly=True)` ou
`default_transaction_read_only=on`.

Discipline : « vérifié » veut dire exécuté, avec la sortie constatée. Sinon, j'écris « lu, non exécuté ».

| Commit | Objet |
|---|---|
| `d76d66b` | Logique pure des vues (filtres, liens UC → objet, écarts triés) + 19 tests |
| `87d0397` | Section de Marcus déduite du type d'élément d'Emma (familles F2 et F3) |
| `e173e3d` | Les trois vues, la page `/execution/:id/vues`, les captures |
| `faf29f9` | Un schéma déclaré cliquable dont aucun nœud n'est reconnu le dit |
| (suivant) | CHANGELOG et ce rapport |

---

## 0. Formes réelles mesurées avant de concevoir (règle 5)

Scripts lancés sur `dh_ui_db` en lecture seule (`/tmp/lotC/*.py`, repris dans `preuves-lot-c/`).

**Use cases d'Olivia** (`deliverable_items`) :
- en début de session : 6 010 `use_case` et 52 `use_case_raw` (non parsés), sur 70 exécutions ;
- en fin de session, 6 169 `use_case`. La session B2 lance des exécutions sur la même base.
- Les objets sont dans `sf_objects[]` (famille récente) ou dans `salesforce_components.objects` (768 UC, famille ancienne).
  On trouve parfois des `{api_name}` (64), une chaîne seule, ou rien (10).

**Lien UC → objet du modèle de Marcus**, mesuré sur les 54 exécutions qui ont les deux :
- 14 925 mentions d'objets dans les UC ;
- 6 351 correspondent exactement (sans la casse) à un objet décrit par Marcus ;
- 35 correspondent par leur premier identifiant (« Case (standard) ») ;
- 8 539 ne sont pas dans son modèle : `User`, `Report`, `Vehicle__c`… Ce sont précisément ce qu'Emma signale comme manquant.

  Le lien existe donc, par nom d'API, mais seulement pour une partie des mentions.

**Couverture d'Emma** : 62 rapports, en trois familles.

| Famille | Rapports | Ce qu'elle contient |
|---|---|---|
| F1 | 48 | `overall_coverage_score`, `verdict`, `by_category{score, missing…}`, `critical_gaps[{id, category, severity, what_is_missing, fix_instruction{action, target_path, content, uc_refs}}]`, `uncovered_use_cases[{id, title, parent_br}]` |
| F2 | 8 | `coverage_by_category{score, covered, gaps}`, `coverage_by_requirement` (**indexé par UC, pas par BR**), `critical_gaps[{element_type, element_value, severity, uc_refs, recommendation}]` |
| F3 | 6 | `coverage_report{coverage_score, gaps[{gap_id, uc_id, element_type, element_value, severity}]}` |

Détail des 1 136 `critical_gaps` :
- sévérités : high 556, medium 482, low 93, critical 5 ;
- `uc_refs` renseignés directement sur l'écart : 67 seulement ;
- `fix_instruction.uc_refs` présent sur 904 écarts, mais souvent vide (exécution 187 : 0 UC sur 20 écarts) ;
- actions : `ADD_OBJECT` 470, `ADD_TRACEABILITY` 184, `ADD_FLOW` 174, `ADD_TRIGGER` 85…

**Écarts de Marcus** (`architect_gap_analysis`, 62 analyses) :
- `gaps[{id, category (MAJUSCULES), uc_refs, gap_description, current_state, target_state, complexity, assigned_agent, effort_days}]` ;
- `uc_refs` présent sur 1 732 écarts sur 2 274 (échantillon tronqué à 50 par analyse) ;
- **sévérité absente** : `priority` n'est présent que sur 113 écarts sur 3 263. La complexité, elle, est toujours là.

**Automatisations de Marcus** : l'objet touché est écrit de plusieurs façons :
- `flows[].trigger.object` : 456 ;
- `flows[].trigger` en texte : 177 ;
- `apex_triggers[].object` : 86 ;
- `triggers[].object` : 57 ;
- `validation_rules[].object` : 25 ;
- `related_objects[]` : quelques-uns.

**Conceptions** :
- 68 `architect_solution_design` (4 sans `data_model`), 22 `_revised`, 6 `_rev1`, 3 `_rev2` ;
- 40 patchs de section (`*_patch_*`), qui ne portent qu'une section.

**Nœuds Mermaid 11.12** : mesuré dans le navigateur (`/tmp/lotC/scripts/mermaid_ids.js`).
- Un `erDiagram` rend chaque entité en `<g class="node default" id="<id du rendu>-entity-<nom>-<n>">`.

**Rejeu de la logique sur les 91 exécutions extraites** (`preuves-lot-c/c_mesure_formes_91_executions.txt`) :
- dernier livrable de chaque type, comme le fait la page ;
- **0 exception** ;
- 73 exécutions avec UC, 61 avec modèle, 54 avec ERD ;
- 43 couvertures : F1 31, F2 6, F3 6 ;
- écarts d'Emma : 948, dont 493 rattachés à une BR, 573 à un objet et 939 à une section. Aucun n'est sans aucun lien ;
- écarts de Marcus : 3 278, dont 2 359 rattachés à une BR et 83 avec une sévérité.

Attention : les exécutions 186 à 192 sont des copies, elles pèsent plusieurs fois dans ces totaux.

---

## 1. Fait (preuve exécutée)

### Logique pure : `frontend/src/components/vues/modele.ts` (`d76d66b`, `87d0397`)

Sans React, testée par `node --test --experimental-strip-types tests/vuesInteractives.test.ts`.

- **C1** :
  - `lireUcs` : BR prise dans `parent_ref`, puis `parent_br` ;
  - `filtrerUcs` : acteur, objet, BR, texte sans casse ni accent, recherche aussi dans le scénario et dans le texte brut d'un UC non parsé ;
  - `optionsCarte` ;
  - `indicateursCarte` : UC par BR, UC non parsés, écart entre le total annoncé et le total lu.
- **C2** :
  - `objetsDuModele`, `relationsDeObjet` ;
  - `automationsDeObjet` : champ explicite, ou déclencheur écrit en texte qui cite l'objet **mot pour mot, casse comprise** (« in case of » ne cite pas `Case`) ;
  - `ucsCitantObjet` ;
  - `identDepuisIdNoeud`.
- **C3** :
  - `ecartsEmma` (trois familles), `ecartsMarcus` ;
  - `sectionDe` ;
  - `trierEcarts` : critiques en tête, sévérité inconnue en dernier ;
  - `scoreGlobal`, `scoresParSection`, `couvertureParBr` ;
  - `choisirLivrables` : patchs de section exclus.
- **Règle des liens** : un lien n'est fait que s'il est écrit dans les données.
  - UC → BR : seulement par `deliverable_items`, jamais déduit du nom (`UC-005-01` ne donne pas `BR-005`).
  - Écart → objet :
    - `fix_instruction.content.object` ;
    - `content.api_name` pour `ADD_OBJECT` seulement ;
    - `element_value` (« Objet.Champ » → Objet) ;
    - un objet du modèle cité mot pour mot.

Preuves :
- **rouge d'abord** : squelette aux mêmes signatures, 19 échecs sur 19, tous des `ERR_ASSERTION` ou des erreurs sur les valeurs vides du squelette, aucune erreur d'import (`preuves-lot-c/c_tests_rouges_squelette.txt`) ;
- **vert** : 19/19 (`c_tests_verts.txt`). Suite node complète : 92/92 (73 avant le lot) ;
- **mutations** (`c_mutations.py`, `c_mutations.txt`) : six mutations du code, six tuées.
  - Mutations : citation insensible à la casse, clé d'objet sensible à la casse, tri sans sévérité, `ADD_FLOW` pris pour un objet, complexité prise pour une sévérité, BR devinée depuis le nom de l'UC.
  - La dernière survivait au premier passage : j'ai ajouté un contrôle négatif (UC absente de `deliverable_items` → aucune BR).
- **`87d0397`** : assertions `sectionDe('sf_object' | 'sf_field' | 'custom_object' | 'ui_component')` vues rouges, puis vertes. Contrôle négatif : `automation_rule` → null.

### Les vues (`e173e3d`)

**Accès** :
- page `/execution/:id/vues` ;
- bouton « Interactive views / Vues interactives » dans l'en-tête du visualiseur de livrables, pour les phases 2 (vers la carte) et 3 (vers le schéma).

**État dans l'URL** : `vue`, `acteur`, `objet`, `br`, `q`, `uc`, `section`, `ecart`, `source`. Chaque lien entre vues est une URL, et le retour arrière la défait (vérifié, voir plus bas).

**C1 — `CarteUseCases`** :
- une tuile par BR (id, titre de `pm_br_extraction`, nombre d'UC, UC non parsés) ;
- les UC en cartes compactes : id, titre, acteur, trois objets ;
- filtres et recherche ;
- indicateurs ;
- clic sur un UC : rendu A1 complet (`UseCaseCard`, déplié) dans un panneau latéral. La carte reste en place, décalée à droite à partir de 1280 px ;
- dans le panneau, les objets de l'UC renvoient au schéma, ou portent la mention « non modélisé ».

**C2 — `SchemaInteractif`** :
- l'ERD du lot A est cliquable ;
- une liste d'objets donne le même accès sans ERD ;
- le panneau montre les relations (avec lien vers l'objet voisin), les automatisations qui touchent l'objet, les UC qui le citent (lien vers l'UC, et « Ouvrir la carte filtrée sur cet objet »), puis les champs ;
- l'objet choisi est encadré (laiton, 4 px), les objets sans relation avec lui sont estompés, et le schéma défile jusqu'à lui ;
- arrivée par `?section=` : la section de la conception est rendue dépliée (`SolutionDesignView`, prop `sectionOuverte`).

**Sécurité du schéma** (demandé par la fiche) :
- `securityLevel: 'strict'` n'a pas changé ;
- le code du schéma ne contient aucune directive `click`. Il est généré par `erdDepuisJson`, qui n'en écrit pas ;
- les gestionnaires sont des `onClick` et `onKeyDown` React posés sur le **conteneur** du SVG (délégation) ;
- au clic, `closest('g.node[id]')` retrouve le nœud, et `identDepuisIdNoeud` lit l'entité dans son identifiant ;
- après chaque pose du SVG, un effet parcourt les `g.node[id]`. Il les rend focalisables (`tabindex=0`, `role=button`, `aria-label`, `aria-pressed`) et applique la mise en évidence par style ;
- aucun HTML n'est injecté en dehors du SVG produit par Mermaid en mode strict.

**C3 — `CouvertureEmma`** :
- score global ; verdict traduit (quatre valeurs mesurées) ; scores par section, en barres, avec un lien vers la section ;
- tableau par BR : UC (lien vers la carte), nombre d'écarts avec la part Emma / Marcus, pire sévérité, score UC (famille F2 seulement : moyenne des UC de la BR, colonne masquée sinon), UC non couverts ;
- liste des écarts d'Emma et de Marcus triés, avec filtre par source et par BR ;
- clic sur un écart :
  - recommandation ;
  - BR, UC (avec leur titre), objets (vers le schéma, ou vers la carte filtrée s'ils ne sont pas modélisés), section ;
  - « Autres informations » en repli lisible (`ReadableValue`) ;
- un écart sans aucun lien le dit ;
- une phrase compte les écarts qui ne nomment aucun UC connu.

**Langues** : toutes les chaînes nouvelles passent par `t(en, fr)`.

**Retouches de l'existant** :
- `UseCaseCard` : `defaultOpen` ;
- `SolutionDesignView` : `sectionOuverte` ;
- `MermaidRenderer` : `interaction` ;
- `erd.ts` : `ident` exporté, import `./json.ts` (pour `node --test`).

**Backend : aucun fichier modifié** (`git diff 479fe5c..HEAD -- backend` : 0 ligne).
Aucun des fichiers réservés à B2 n'a été touché : un `grep` sur la liste des fichiers modifiés ne renvoie rien.

### `faf29f9` — repli silencieux évité (règle 6)

Les clics dépendent du format d'identifiant de Mermaid 11.12. Si aucun nœud n'est reconnu, le schéma l'affiche maintenant.

`preuves-lot-c/garde_fou.js`, sortie `c_garde_fou_schema.txt` :

    normal  : avertissement=0, nœuds cliquables=22, erreurs console=0
    négatif : avertissement=1, nœuds cliquables=0, erreurs console=0

Le cas négatif sert le module `modele.ts` avec le motif modifié (`-entite-`), par interception Playwright.
Capture : `captures-lot-c/garde_fou_schema_non_cliquable.png`.

### Contrôles statiques

- `npx tsc --noEmit -p tsconfig.app.json` : 0 erreur, avant (`preuves-lot-c/c_tsc_avant.txt`, vide) comme après.
- eslint, avant/après, fichier par fichier (`preuves-lot-c/c_eslint_avant.txt`, `c_eslint_apres.txt`) :
  - `MermaidRenderer.tsx` : 2 → 2 (`no-explicit-any` et `only-export-components`, toutes deux préexistantes) ;
  - `DeliverableViewer.tsx` : 2 → 2 (préexistantes) ;
  - `ArchitectureView`, `erd`, `App`, `UseCasesView` : 0 → 0 ;
  - les 8 nouveaux fichiers : 0.
- `vite build` (sortie dans `/tmp/lotC/dist`, hors dépôt) : construit en 19,7 s.

### Captures et vérifications Playwright

Script `preuves-lot-c/captures.js`, Vite à moi sur 127.0.0.1:3024, `/api` vers 8022 en lecture seule. Utilisateur de test 26.

**Exécution 187, en anglais et en français, à 1440 et 768 px** (`captures-lot-c/ex187_*`) :
- carte non filtrée ;
- carte filtrée ;
- UC ouverte ;
- schéma avec un objet choisi et son panneau ;
- couverture ;
- écart ouvert ;
- résultat de la navigation ;
- section de Marcus.

Le fichier `*_verifications.txt` de chaque passe compte 19 vérifications à 1440 px et 17 à 768 px :
l'entrée par le visualiseur n'est testée qu'à 1440. Toutes réussies, **0 erreur console ou page** sur les quatre passes.
Ce que ces vérifications constatent :
- le lien du visualiseur mène à la carte ;
- filtre objet `Case` : 42 UC affichés = 42 annoncés dans la liste, et le filtre est dans l'URL ;
- panneau d'UC ouvert, la carte toujours affichée ; Échap le ferme ;
- **clic réel sur le nœud SVG `Case`** : objet dans l'URL, `aria-pressed=true`, panneau complet ;
- **Entrée au clavier** sur un autre nœud : son panneau s'ouvre ;
- schéma → carte filtrée sur `Case` : 42 UC = 42 annoncés dans le panneau ; retour arrière : schéma et panneau rétablis ;
- couverture : 94 écarts, ordre de sévérité respecté (élevée > moyenne > faible > non précisée) ;
- écart `marcus:GAP-001-01` ouvert : → `BR-001` sur la carte ; retour arrière : l'écart est rouvert ;
- lien de section → la section est affichée sur le schéma.

**Formes variées, en français à 1440 px** (`captures-lot-c/rejeu*`). L'exécution 26 n'a accès qu'à 187.
Les autres exécutions sont donc rejouées en servant les réponses de l'API, par interception Playwright,
depuis l'extraction en lecture seule (`preuves-lot-c/dump.py`). Le frontend est le vrai : seules les réponses viennent d'un fichier.

| Exécution | Forme | Vérifications | Console |
|---|---|---|---|
| 141 | F2, ERD, 1 UC non parsé | 17 ok | 0 erreur |
| 123 | F3, ERD | 17 ok | 0 erreur |
| 165 | F1, 10 UC non parsés | 17 ok | 0 erreur |
| 137 | F2, 13 objets, **aucune relation** | 12 ok | 0 erreur |
| 129 | **0 UC**, aucune relation, F3 sans écart | 2 ok | 0 erreur |

- 137 : pas d'ERD, la liste ouvre le panneau.
- 129 : la carte dit « Le livrable d'Olivia ne contient aucun use case (0 annoncé) ».

---

## 2. Non confirmé

- **Rendu sur un vrai navigateur d'utilisateur** : tout a été vu en Chromium headless (Playwright 1.63.0 de `/root/parcours_test`), à 1440 et 768 px. Ni Firefox, ni Safari, ni le tactile.
- **Mise en évidence** : elle colore le premier `path` ou `rect` du nœud. Vérifiée à l'œil sur les ERD de 187 et 141 seulement.
- La vérification « couverture : N écarts listés » de `captures.js` est un comptage informatif (`ok(true, …)`), pas une assertion.
- **Rejeux** : ils prouvent que les vues tiennent sur ces formes. Ils ne prouvent pas le cloisonnement des routes pour ces exécutions, qui n'ont pas été appelées. Le cloisonnement est celui du lot A, inchangé.

## 3. Ouvert

- **Écarts d'Emma de la famille F1 sans UC** : sur 187, aucun des 20 écarts d'Emma ne nomme d'UC (`fix_instruction.uc_refs: []`, et le texte d'Emma le dit : « Aucun UC spécifique n'a été fourni par l'analyse »).
  Le tableau par BR n'y compte donc que des écarts de Marcus. La vue l'affiche (« Emma 0 · Marcus 8 », et le nombre d'écarts reliés à aucune BR).
  Relier davantage demanderait qu'Emma renseigne `uc_refs`. C'est une évolution d'agent, hors périmètre.
- **Score de couverture par BR** : aucun rapport n'en donne.
  - F2 note les UC (`coverage_by_requirement`). J'en affiche la moyenne par BR, en le disant dans l'en-tête de colonne : 21 BR concernées sur l'extraction.
  - F1 et F3 : pas de score par BR, la colonne est masquée.
- **Sévérité de Marcus** : absente de 3 180 écarts sur 3 263. Ils apparaissent en « non précisée », après ceux d'Emma.
- **Le schéma ne montre que les objets qui ont une relation**, plus les objets personnalisés qui ont au moins un champ (choix du lot A, `erdDepuisJson`). Les autres objets ne sont accessibles que par la liste.
- **Plusieurs rapports de couverture par exécution** (15 exécutions) : la vue prend le plus récent et dit combien il y en a. Les précédents ne sont pas consultables ici.

## 4. Non fait, et pourquoi

- **Suite pytest** : non lancée. La fiche ne l'exige que si le backend est touché, et il ne l'a pas été (0 ligne de diff sous `backend/`). Je n'ai donc pas lancé de backend sur 8023.
- **Tests de composants React** : le dépôt n'a pas d'outillage de test DOM (pas de jsdom ni de testing-library). Les composants sont vérifiés par Playwright, la logique par `node --test`.
- **Rapport Telegram** (CLAUDE.md, « Reporting ») : envoi tenté en fin de session, refusé par l'API (`HTTP Error 401: Unauthorized`, le jeton du bot n'est plus valide). Je n'ai pas réessayé.
- **Captures EN/FR × 1440/768 sur les formes rejouées** : seulement en français à 1440 px. La matrice complète a été faite sur 187.

## 5. Décisions prises seul

1. **Une page dédiée** (`/execution/:id/vues`) plutôt qu'un onglet dans le visualiseur. Les trois vues se répondent ; la page rend les liens adressables et le retour arrière utilisable. On y entre par un bouton du visualiseur.
2. **État dans l'URL** plutôt que dans un état React partagé : les liens entre vues sont de simples URL.
3. **Panneau latéral superposé** (largeur 520 px). À partir de 1280 px, le contenu se décale pour rester visible. En dessous, le panneau recouvre et se ferme par Échap ou par « Fermer ».
4. **Conception utilisée** : la plus récente parmi `architect_solution_design`, `_revised` et `_revN` qui porte un `data_model`. Les patchs de section sont exclus. La source est affichée (« Source : architect_solution_design »).
5. **Couverture** : le rapport le plus récent. Les écarts de Marcus (`architect_gap_analysis`) sont listés avec ceux d'Emma, avec un filtre par source, car la fiche cite les deux sources.
6. **Aucun lien deviné** :
   - BR d'un UC seulement par `deliverable_items` ;
   - citation d'objet dans un texte sensible à la casse et en mot entier ;
   - complexité de Marcus jamais prise pour une sévérité ;
   - `OTHER` → aucune section.
7. **Types d'élément d'Emma** `sf_object`, `sf_field`, `custom_object`, `object`, `field` → section modèle de données ; `ui_component` → composants d'interface (`87d0397`). Je l'ai jugé non inventé : un objet ou un champ relève par définition du modèle de données.
8. **Rejouer d'autres exécutions par interception des réponses de l'API**, plutôt que de se connecter avec d'autres comptes ou de fabriquer un jeton. Ni écriture, ni contournement d'authentification.
9. **Verdicts d'Emma traduits** (quatre valeurs mesurées) ; une valeur inconnue est rendue telle quelle.

## 6. Erreurs commises

- **Section absente pour les écarts F2/F3** : mon premier `sectionDe` ne lisait que la catégorie. Je l'ai vu sur la capture du rejeu 123 (écart `Trip__c` sans section). Corrigé avec un test rouge d'abord (`87d0397`).
- **Message trompeur sur une exécution sans UC** : la carte de 129 affichait « Aucun use case ne correspond à ces filtres », sans aucun filtre. Corrigé (« Le livrable d'Olivia ne contient aucun use case (0 annoncé) »), et vérifié par la capture `rejeu129_fr_1440_C1_carte.png` de la passe finale. Pas de test unitaire : c'est un rendu.
- **Message de commit inexact** : `e173e3d` annonçait « 19 vérifications par passe ». C'est 19 à 1440 px et 17 à 768 px. Amendé avant tout push.
- **Un mutant survivait** (BR devinée depuis le nom de l'UC) : le test n'avait pas de contrôle négatif. Ajouté.
- Erreurs du script de captures, pas du produit :
  - libellé français de l'acte II ;
  - `innerText` qui renvoie le texte en capitales à cause du CSS : remplacé par `textContent` ;
  - sélecteur SVG ambigu.
- Une commande `rm -f $D/*` a été refusée par le garde-fou de l'outil. Je l'ai réécrite en `"${D:?}"/*.png`.

## 7. Nettoyage

- **Vite de test** : unité transitoire `dh-ui-c-frontend` arrêtée.
  - `systemctl is-active dh-ui-c-frontend` → `inactive` ;
  - `curl 127.0.0.1:3024` → `000` ;
  - aucun processus n'écoute sur 3024 ni sur 8023.
- **Aucun backend lancé** (pas de `dh-ui-c-backend`).
- `frontend/vite.config.lotc.ts` (non commité) supprimé.
- `frontend/node_modules` installé par `npm ci` : laissé en place (ignoré par git).
- **Fichiers de travail hors dépôt**, laissés en place : `/tmp/lotC/` (extraction de 91 exécutions, 33 Mo, données de la base de test), `/tmp/lotC/dist`.
  À supprimer quand le lot sera revu : `rm -rf /tmp/lotC`.
- **Services de B2** : `dh-ui-backend`, `dh-ui-worker` et `dh-ui-frontend` sont `active`. Je ne les ai jamais redémarrés.
