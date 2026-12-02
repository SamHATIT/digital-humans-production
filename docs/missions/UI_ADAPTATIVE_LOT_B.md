# Mission UI adaptative — Lot B : OpenUI dans le dialogue avec les agents

Rédigée le 02/12/2026 pour une session Claude Code lancée sur le VPS. Accord de Sam le 02/12 (« lance lot B »).
Branche `ui/interface-adaptative`, répertoire `/root/workspace/wt-ui-adaptative`, partie de `a32d43e`
(= lot A `089e372` + fusion de `0d44f46`, qui aligne les tests : les 3 échecs connus du lot A passent désormais).

Découpage retenu (étude technique, §« choix du pilote ») : **la validation des livrables reste en code classique
(fait au lot A) ; OpenUI sert au dialogue avec les agents.** Pilote : les questions de cadrage de **Sophie** et
les arbitrages de **Marcus** (Solution Architect). Olivia = Business Analyst. Ne pas inverser.

## 0. Cadre — à lire avant toute action

Tout ce qui suit reprend le cadre du lot A (`docs/missions/UI_ADAPTATIVE_LOT_A.md` §0), qui reste valable :
- **Travail uniquement** dans `/root/workspace/wt-ui-adaptative` (branche `ui/interface-adaptative`) et dans le bac
  à sable `/root/workspace/veille-ui/essai` (B0). Interdits : `/root/workspace/digital-humans-production`, la base
  `digital_humans_db`, les unités `digital-humans-*`, `git push`, toute écriture Salesforce.
- **Environnement de test** : `/root/workspace/dh-ui-env/env.sh {etat|redemarrer|arreter}` — backend 127.0.0.1:8022,
  worker (Redis 4, file `dh-ui`), frontend 127.0.0.1:3022, base `dh_ui_db` (copie de prod), profil `test_gpu_complet`
  (tous les agents sur Bolt). L'utilisateur de test 26 et les exécutions 187 à 190 du lot A sont réutilisables.
- **Tests** : `cd backend && TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) /root/workspace/digital-humans-production/backend/venv/bin/python -m pytest tests/ -q`.
  **Re-mesure la référence toi-même au départ** (règle 4), sur une extraction propre de `a32d43e`.
- **Skill** : `dh-discipline-de-preuve` (test rouge d'abord, contrôle négatif, jamais de repli silencieux,
  « exécuté » ≠ « lu »).
- **Modèles** :
  - Spark : Bolt `http://127.0.0.1:18084/v1` (modèle `nemotron-bolt`), Inkling `http://127.0.0.1:18085/v1`
    (modèle `inkling2-mini` ; il raisonne toujours, prévois un `max_tokens` large et mesure la part de raisonnement).
  - Anthropic : **uniquement dans B0**, Sonnet (l'identifiant du profil `cloud` de `backend/config/llm_routing.yaml`),
    clé lue dans `backend/.env` du worktree, **jamais affichée ni écrite ailleurs**. Plafond : 60 appels au total
    (45 générations + corrections). Note le coût.
  - Tout le développement et le passage réel de B1 se font sur le Spark (décision de Sam). La validation finale sur
    les modèles Anthropic est hors lot.
- **Interdit absolu : le cloud de Thesys.** Ni Autofix, ni la passerelle (gateway), ni aucun appel réseau vers Thesys
  ou openui.com depuis le code, avec des données client ou non. Vérifie-le (grep des URL dans ce que tu installes et
  écris ; aucun appel sortant pendant le passage réel). Le dépôt cloné `/root/workspace/veille-ui/openui`
  (commit `2d9a646`) sert de documentation : spécification `spec/*.md`, paquets `react-lang`, `lang-core`, CLI.
- **Paquets** : `@openuidev/react-lang` et `@openuidev/lang-core` en **1.2.0** et `zod` (import `zod/v4`).
  Installation dans le bac à sable, puis dans `frontend/` du worktree seulement. Ne touche pas aux `node_modules`
  de la production.
- Commits atomiques en français : besoin ou défaut, cause, changement, **preuve exécutée**. Entrée datée dans
  `CHANGELOG.md` à la fin.

## 1. B0 — L'essai d'une heure (bac à sable, hors Digital·Humans)

But : savoir si Bolt, Inkling et Sonnet écrivent un OpenUI valide sur nos situations, et à quel coût.

1. Petite application React dans `/root/workspace/veille-ui/essai` avec `@openuidev/react-lang`.
2. Trois composants maison déclarés avec leurs schémas Zod :
   - **carte de décision** : titre, options comparées (libellé, description, avantages, inconvénients, recommandation),
     boutons de choix qui renvoient `@ToAssistant` avec la décision ;
   - **formulaire de questions** : choix unique ou multiple, oui/non, nombre, texte ; champs obligatoires ;
     envoi des réponses structurées ;
   - **tableau d'état** : indicateurs, étapes, alertes.
   Génère le prompt avec l'outil en ligne de commande d'OpenUI ; garde le texte généré.
3. Cinq situations réelles, rédigées à partir de vraies données de `dh_ui_db` (lecture seule) :
   - les questions de cadrage de Sophie pour un projet retail ;
   - l'arbitrage de Marcus sur le stock d'un ERP (affichage sans copie vs copie synchronisée) ;
   - les exigences à préciser par Emma ;
   - un point d'étape en fin de phase 2 ;
   - un choix entre une application AppExchange et du spécifique.
4. Générations : 3 modèles × 5 situations × 3 essais = 45 réponses.
5. Mesures, par modèle et par situation :
   - part valide du premier coup (analyseur d'OpenUI, pas un jugement à l'œil) ;
   - part corrigée après **un** renvoi de l'erreur au modèle ;
   - jetons (sortie, et raisonnement pour Inkling), temps de réponse ;
   - capture Playwright de chaque rendu valide, regardée par toi : l'écran a-t-il du sens (bonnes options,
     questions pertinentes, rien d'inventé hors de la situation) ?
6. **Décision de modèle pour B1** : prends le meilleur modèle local selon les mesures, et écris pourquoi.
   Si aucun modèle local n'atteint 80 % de réponses valides après un renvoi, **continue quand même B1 sur ce
   modèle** (le repli texte le protège), mais écris-le en tête du rapport : c'est une information pour Sam,
   pas une raison de s'arrêter.

Livrable B0 : `docs/missions/RAPPORT_UI_LOT_B.md` §B0 (tableau des mesures) et captures dans
`docs/missions/captures-lot-b/essai/`. Le code du bac à sable reste hors dépôt.

## 2. B1 — OpenUI dans le chat du studio (branche)

### Constats de départ (à re-vérifier — règle 5 : cartographie avant de concevoir)

Trois chemins de dialogue existent ; cartographie-les (appelants frontend, agents joignables, stockage de
l'historique, facturation) avant de choisir où brancher :
- `POST /api/projects/{id}/chat` (`project_chat.py`, Sophie, avec historique) ;
- `POST /api/pm-orchestrator/chat/{execution_id}` (`orchestrator/chat_ws_routes.py`, appelé par `StudioChatPage.tsx`) ;
- `POST /chat` hors projet (`studio_chat.py`, BILL-06, sans mémoire serveur).
Le chat affiche aujourd'hui du markdown simple. Vérifie s'il existe un moment où Marcus demande un arbitrage
au client dans le dialogue. **S'il n'existe pas, ne crée pas d'étape de pipeline** : branche Marcus là où le
client peut déjà lui parler, et dis-le dans le rapport (§« non fait »).

### Objectifs

- **Catalogue Digital·Humans** dans `frontend/` : les trois composants de B0, au style du studio (Tailwind 4),
  plus, si c'est simple, le rendu Mermaid existant comme composant. Prompt généré par la CLI et **stocké dans le
  dépôt** côté backend (fichier versionné), avec la commande pour le régénérer.
- **Interrupteur** : variable d'environnement (par ex. `DH_OPENUI_CHAT`), **désactivée par défaut**. Désactivé,
  le prompt envoyé au modèle est **identique à l'octet** à aujourd'hui (contrôle négatif exigé, comme au lot A).
  Activé, seuls Sophie et Marcus reçoivent le prompt OpenUI dans le chat retenu.
- **Réponse** : l'agent répond en OpenUI quand une interface aide (questions de cadrage, arbitrage) et en texte
  sinon. Le message stocke le programme OpenUI tel quel, avec un marqueur de format, pour pouvoir le réafficher
  plus tard (historique).
- **Rendu** : `Renderer` au fil de l'eau dans le chat. Les messages texte existants s'affichent comme avant.
- **Actions** : un clic ou un envoi de formulaire remonte au backend en **événement structuré** (message + données),
  traité avec les contrôles habituels (cloisonnement utilisateur/projet, matrice d'accès, facturation), et rangé
  dans l'historique. L'agent reçoit la décision ou les réponses dans son tour suivant.
- **Erreurs, sans repli silencieux (règle 6)** : si le programme est invalide, un seul renvoi de l'erreur au
  modèle ; si c'est encore invalide, affichage en texte **avec une mention visible et une trace en journal**.
  Décide où se fait le contrôle (petit service Node à côté du backend, ou contrôle dans le navigateur qui renvoie
  l'erreur) et justifie le choix dans le rapport.

### Preuves exigées

- Tests backend : rouge d'abord, puis vert ; contrôle négatif interrupteur coupé (prompt identique à l'octet) ;
  événement structuré refusé pour un autre utilisateur ; renvoi d'erreur puis repli texte tracé.
- `tsc --noEmit` et eslint mesurés avant/après sur les fichiers touchés (pas de nouvelle erreur).
- **Passage réel** sur l'environnement de test, interrupteur activé, Bolt (ou le modèle retenu en B0) :
  1. Sophie pose ses questions de cadrage sous forme de formulaire ; le client répond depuis l'interface ;
     Sophie reçoit les réponses structurées (visible dans `llm_interactions`).
  2. Marcus présente un arbitrage en carte de décision ; le client choisit ; le choix arrive à Marcus.
  3. Réaffichage de l'historique après rechargement de la page.
  Captures Playwright de chaque étape dans `docs/missions/captures-lot-b/`, et mesure du taux de programmes valides
  sur le passage réel.
- Preuve qu'aucun appel ne part vers Thesys (grep + journal réseau du navigateur pendant le passage réel).

## 3. Hors périmètre

- La validation des livrables (lot A, terminée) et ses trois défauts d'affichage connus (compteurs de la page BR,
  tableau du modèle de données coupé en largeur réduite, mélange anglais/français) : **ne pas les traiter ici**.
- Les portes de validation configurables et la migration `029` (branche `fix/statuts-portes-validation`).
- Les vues interactives (lot C), la validation finale sur les modèles Anthropic, toute modification de la
  production, tout déploiement, toute fusion, tout push.

## 4. Rapport attendu

`docs/missions/RAPPORT_UI_LOT_B.md`, mêmes sections qu'au lot A : suite de tests (référence et final, écarts
expliqués), B0 (mesures), fait (preuve exécutée : commande et sortie), non confirmé, ouvert, non fait et pourquoi,
décisions prises seul, erreurs commises, nettoyage.

Références : étude technique https://claude.ai/artifact/8KPxKB8TnqT2b6WpXbB1Dg ·
note de cadrage https://claude.ai/artifact/W8PjpRoD3JktmJRXPLyHo6 · rapport du lot A `docs/missions/RAPPORT_UI_LOT_A.md`.
