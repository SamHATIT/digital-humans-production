# Mission UI adaptative — Lot A : validation des livrables, user stories d'Olivia, architecture de Marcus

Rédigée le 02/12/2026 pour une session Claude Code lancée sur le VPS. Accord de Sam le 02/12.
Branche `ui/interface-adaptative`, répertoire `/root/workspace/wt-ui-adaptative`, partie de `a2a23e4`.

## 0. Cadre — à lire avant toute action

- **Tu travailles uniquement dans `/root/workspace/wt-ui-adaptative`**, sur la branche `ui/interface-adaptative`.
  Interdits : toucher `/root/workspace/digital-humans-production` (code servi en production), la base
  `digital_humans_db`, les unités `digital-humans-*`, `git push`, toute écriture Salesforce.
- **Environnement de test** (déjà monté) : `/root/workspace/dh-ui-env/env.sh {etat|redemarrer|arreter}`.
  Backend 127.0.0.1:8022, worker (Redis 4, file `dh-ui`), frontend 127.0.0.1:3022 (proxy `/api` vers 8022).
  Base `dh_ui_db` = copie de la production du 02/12 (92 projets, 146 exécutions ; l'exécution 186 est complète).
  Profil `test_gpu_complet` : tous les agents sur Bolt (Spark). Logs : `journalctl -u dh-ui-backend|dh-ui-worker|dh-ui-frontend`.
- **Tests** : `cd backend && TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) /root/workspace/digital-humans-production/backend/venv/bin/python -m pytest tests/ -q`.
  La suite est hermétique (une base jetable par exécution). Mesure de référence en cours :
  `/root/workspace/dh-ui-env/logs/pytest_reference.log` — **re-mesure toi-même avant de commencer** (règle 4).
- **Frontend** : React 19 + Vite + Tailwind 4, pas de framework de test. Preuve visuelle = captures Playwright
  du frontend de test (connexion avec un compte de la base copiée ; crée au besoin un utilisateur de test
  dans `dh_ui_db` uniquement, et dis-le).
- **Skill à appliquer** : `dh-discipline-de-preuve` (installée dans `~/.claude/skills` ; les 7 règles, en particulier : test rouge d'abord,
  contrôle négatif, jamais de repli silencieux, distinguer « exécuté » de « lu »).
  Olivia = Business Analyst (use cases / user stories), Marcus = Solution Architect. Ne pas inverser.
- Commits atomiques en français sur la branche : défaut ou besoin, cause, changement, **preuve exécutée**.
  Entrée datée dans `CHANGELOG.md` à la fin du lot.

## 1. Constats de départ (vérifiés le 02/12, à re-vérifier — règle 5)

- `frontend/src/components/StructuredRenderer.tsx` rend en tableaux/listes certains livrables JSON
  (BRs, rapport de couverture, analyse d'écarts, specs QA/DevOps/formation/migration) ; le reste tombe
  dans `FallbackJSON` (JSON brut). Les use cases d'Olivia (`ba_use_cases`, 81 en base) et la conception
  de Marcus (`architect_solution_design`, 68 ; `architect_as_is`, 70 ; `architect_wbs`, 49) n'ont pas de rendu dédié.
- `DeliverableViewer.tsx` associe phases et types de livrables (`PHASE_DELIVERABLE_MAP`).
- `ValidationGatePanel.tsx` : validation par **porte entière** (approuver / rejeter + annotations en texte libre).
- **Défaut connu** (`backend/app/api/routes/orchestrator/validation_gate_routes.py`, `_tracer_annotations_non_relues`) :
  les annotations d'un rejet sont stockées dans `execution.validation_history` mais **aucun agent ne les relit** ;
  la relance repart sans le retour du client. Le code le dit lui-même (« Voir SPEC_VAGUE3 §6 »).
- Les validations BR (`WAITING_BR_VALIDATION`) et architecture (`WAITING_ARCHITECTURE_VALIDATION`) passent
  par `execution_routes.py`, pas par les portes de `validation_gate_routes.py`. Cartographie les deux chemins.

## 2. Objectifs du lot A

**A1 — Rendu des use cases / user stories d'Olivia.** Dans `StructuredRenderer`, un rendu dédié pour
`ba_use_cases` (et `research_analyst_uc_digest`) : regroupement par BR, une carte par UC (titre, acteur,
déclencheur, scénario, critères d'acceptation, objets Salesforce touchés si présents). Pars des formes JSON
**réelles** en base (échantillonne plusieurs exécutions : les formes varient), avec repli lisible si un champ manque.

**A2 — Rendu de l'architecture de Marcus.** Rendu dédié pour `architect_solution_design` (+ `_revised`),
`architect_as_is`, `architect_wbs` : modèle de données (objets, champs, relations) en tableau, plus un
diagramme Mermaid généré depuis le JSON via le `MermaidRenderer` existant ; automatisations, intégrations,
décisions d'architecture en sections lisibles. Même exigence : formes réelles, repli lisible.

**A3 — Validation et commentaires section par section, réellement relus.**
- Frontend : sur les livrables soumis à validation, chaque élément (BR, UC, composant d'architecture,
  section de SDS) peut être marqué « OK » ou « à modifier » avec un commentaire. L'envoi produit des
  annotations **structurées** (`element_id`, `type_livrable`, `statut`, `commentaire`).
- Backend : accepter ces annotations structurées (en gardant la compatibilité avec le texte libre actuel),
  les stocker, et **les réinjecter dans le prompt de l'agent qui relance** (Sophie pour les BR, Olivia pour
  les UC, Marcus pour l'architecture, Emma pour le SDS…). Retirer l'avertissement `_tracer_annotations_non_relues`
  seulement quand la réinjection est prouvée.
- Preuve exigée : un test qui échoue sur le code actuel (annotations absentes du prompt de relance) et passe
  après ; un contrôle négatif (une validation sans annotation ne modifie pas le prompt) ; puis un passage réel
  sur l'environnement de test (un rejet commenté sur une copie de l'exécution 186 → le prompt de relance contient
  le commentaire, visible dans les logs ou en base).

## 3. Hors périmètre (lots suivants)

- OpenUI / interface générée dans le chat (lot B, après l'essai d'une heure).
- Vues interactives (carte des user stories cliquable, schéma de Marcus cliquable) : lot C.
- Toute modification de la production, tout déploiement, toute fusion.

## 4. Rapport attendu

`docs/missions/RAPPORT_UI_LOT_A.md`, avec les sections : fait (preuve exécutée : commande et sortie),
non confirmé, ouvert, non fait et pourquoi. Captures d'écran avant/après dans `docs/missions/captures-lot-a/`.
Suite de tests : référence mesurée au départ et résultat à la fin (passés / échoués / ignorés), écarts expliqués.

Références : note de cadrage https://claude.ai/artifact/W8PjpRoD3JktmJRXPLyHo6 ·
étude technique https://claude.ai/artifact/8KPxKB8TnqT2b6WpXbB1Dg
