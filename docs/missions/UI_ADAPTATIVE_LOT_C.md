# Mission UI adaptative — Lot C : vues interactives (carte des use cases d'Olivia, schéma de Marcus, couverture d'Emma)

Rédigée le 03/12/2026 pour une session Claude Code lancée sur le VPS. Accord de Sam le 03/12 (« oui »).
Branche **`ui/vues-interactives`**, répertoire **`/root/workspace/wt-ui-vues`**, partie de `6023564`
(= lots A et B, correctifs du lot A, fiche B2). Olivia = Business Analyst, Marcus = Solution Architect, Emma = Research Analyst.

## 0. Cadre — à lire avant toute action

- **Une autre session Claude Code (lot B2) travaille en même temps** dans `/root/workspace/wt-ui-adaptative`
  (branche `ui/interface-adaptative`) : chat d'exécution, OpenUI, routeur LLM. **N'y écris rien.** Ne touche pas, dans ton
  répertoire non plus, aux fichiers qu'elle modifie : `backend/app/api/routes/hitl_routes.py`, `backend/app/services/openui_chat.py`,
  `llm_router_service.py`, `llm_service.py`, `langue_reponse.py`, `backend/config/llm_routing.yaml`,
  `frontend/src/components/studio/ChatSidebarStudio.tsx`, `frontend/src/openui/`. La fusion se fera après, pas par toi.
- **Ne redémarre jamais** `dh-ui-backend`, `dh-ui-worker`, `dh-ui-frontend` (B2 les utilise et peut les relancer : si une
  requête échoue pendant un redémarrage, attends et refais-la).
- **Ton environnement à toi** :
  - frontend : `npm ci` dans `frontend/`, puis Vite sur **127.0.0.1:3024** avec une config à toi non commitée (exemple :
    `/root/workspace/wt-ui-adaptative/frontend/vite.config.ui-test.ts`) ;
  - si tu ajoutes ou modifies une route backend, sers-la depuis **ton** backend sur **127.0.0.1:8023**, lancé en unité
    transitoire `systemd-run --unit=dh-ui-c-backend` avec `EnvironmentFile=/root/workspace/wt-ui-adaptative/backend/.env`
    et `DH_CHROMA_PATH=/opt/digital-humans/rag/chromadb_v2` (voir `/root/workspace/dh-ui-env/env.sh` pour la commande
    exacte), sans worker ; ton Vite pointe alors `/api` vers 8023. Sinon, pointe vers 8022.
  - Base `dh_ui_db` en **lecture seule** (copie de prod). Aucune écriture en base, aucun appel LLM dans ce lot.
  - Arrête ton Vite et ton backend en fin de session.
- Interdits, comme aux lots précédents : `/root/workspace/digital-humans-production`, `digital_humans_db`, unités
  `digital-humans-*`, `git push`, écriture Salesforce, cloud Thesys.
- Données : utilisateur de test 26 (`lot-a-ui@example.com`, mot de passe dans `/tmp/lotA_scripts/mdp`), exécution 187
  (copie de 186 : use cases, conception, couverture), et d'autres exécutions complètes de `dh_ui_db` pour vérifier que les
  vues tiennent sur des formes variées (85 `ba_use_cases`, 62 rapports de couverture, 62 analyses d'écarts).
- **Skill** : `dh-discipline-de-preuve`. Commits atomiques en français avec preuve ; entrée datée dans `CHANGELOG.md`.
- Langues : tout texte d'interface passe par `useLang` / `t(en, fr)` (voir les correctifs du lot A). Aucune nouvelle chaîne en dur.

## 1. Objectifs

**C1 — Carte des use cases d'Olivia, interactive.** À partir des données réelles (`deliverable_items` via
`GET /api/deliverables/executions/{id}/use-cases`, rendu A1 `UseCasesView`) :
- une vue « carte » : les BR en colonnes ou en lignes, leurs UC en cartes compactes ; filtres par acteur, par objet
  Salesforce touché, par BR ; recherche texte ;
- clic sur une UC : le détail complet (le rendu A1) dans un panneau, sans quitter la carte ;
- indicateurs visibles : nombre d'UC par BR, UC non parsées, écart entre le total annoncé et le total lu (déjà mesuré au lot A).

**C2 — Schéma de Marcus, cliquable.** Sur l'ERD généré depuis le JSON (`erd.ts`, `MermaidRenderer` en mode lisible) :
- clic sur un objet : panneau avec ses champs, ses relations, les automatisations qui le touchent, et **les UC d'Olivia qui le
  citent** (lien vers C1, filtrée sur cet objet) ;
- l'objet choisi est mis en évidence sur le schéma ;
- **sécurité** : ne passe pas Mermaid en `securityLevel: 'loose'` et n'utilise pas ses directives `click` ; attache les
  gestionnaires après le rendu, sur les nœuds du SVG (identifiants), et dis comment dans le rapport.

**C3 — Couverture d'Emma, lisible et navigable.** À partir de `research_analyst_coverage_report` et `architect_gap_analysis` :
- score de couverture et écarts par BR et par section, critiques en tête ;
- clic sur un écart : la BR, les UC et l'objet ou la section de Marcus concernés (liens vers C1 et C2) ;
- formes réelles mesurées sur plusieurs exécutions, repli lisible (`ReadableValue`) si un champ manque.

Pas de nouvelle étape de pipeline, pas de modification des agents. Si une donnée manque pour relier deux vues (par
exemple aucun lien UC → objet dans certaines formes), dis-le et affiche ce qui existe, sans inventer de lien.

## 2. Preuves exigées

- Formes JSON réelles mesurées en base avant de concevoir (règle 5), et chiffrées dans le rapport.
- Pour toute logique pure (filtres, liens UC → objet, tri des écarts) : tests `node --test` comme
  `frontend/tests/brReviewCounts.test.ts`, rouges d'abord, avec contrôles négatifs.
- `tsc --noEmit` : 0 erreur ; eslint avant/après sur chaque fichier touché, aucune nouvelle erreur.
- Si tu touches au backend : tests pytest rouges puis verts (`TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url)`),
  et la suite complète en fin de lot comparée à une référence re-mesurée sur une extraction propre de `6023564`.
- Captures Playwright en **anglais et en français**, à **1440 px et 768 px**, dans `docs/missions/captures-lot-c/` :
  la carte (filtrée et non filtrée), une UC ouverte, le schéma avec un objet choisi et son panneau, la couverture avec un
  écart ouvert et sa navigation. Console du navigateur sans erreur.

## 3. Hors périmètre

Le chat et OpenUI (B2), le routeur LLM et le cache, la validation sur Anthropic (04/12 avec Sam), l'anglais restant hors
de tes nouvelles vues, toute modification de la production, tout push, toute fusion.

## 4. Rapport attendu

`docs/missions/RAPPORT_UI_LOT_C.md` : fait (preuve exécutée), non confirmé, ouvert, non fait et pourquoi, décisions prises
seul, erreurs commises, nettoyage.
