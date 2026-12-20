# Mission — Mention IA sous la saisie, connexion de l'org à la création, et trois défauts d'interface (19/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-parcours-org`, branche `correctifs/parcours-org-mention-ia-20261219`, partie du studio `ui/interface-adaptative` à `4f2d583` (OAuth My Domain et état des lieux d'une org OAuth fusionnés). Skill **dh-discipline-de-preuve** obligatoire. Lis d'abord `docs/missions/RAPPORT_OAUTH_MYDOMAIN_ASIS.md` et `RAPPORT_ORG_VERSION_PORTEES.md` (carte des chemins de connexion). Une exécution SDS (201, projet 141) tourne dans le studio pendant ta mission : tu n'y touches pas.

## 0. Décisions de Sam (19/12)
- Charte du 27/11 (`claude/CHARTE_Posture_et_Positionnement.md`, §2) : sous chaque objet qui le nécessite, une ligne sobre, sans excuse : FR « Sophie est une IA et peut se tromper. » / EN « Sophie is AI and can make mistakes. » Le prénom change selon l'agent. Sam (17 h 36) : la placer **sous la zone de saisie**, avec le prénom de l'agent à qui l'on écrit, dans le fil comme dans l'Atelier. Le bandeau AI Act (`AiDisclosureBanner`, « Vous échangez avec une IA… ») et la mention des livrables restent.
- Sam (14 h 01-14 h 18) : la connexion de l'org doit pouvoir se faire **à la création du projet**, avant le lancement (aujourd'hui `ProjectWizard` crée le projet et lance le SDS d'un seul geste ; la connexion n'existe que dans Réglages, après).

## 1. Mention IA sous la zone de saisie
- `frontend/src/studio/ZoneSaisie.tsx` (et toute autre zone de saisie d'agent du studio : `StudioChatPage`, `ChatSidebarStudio`, chat de l'Atelier — inventorie-les). Une ligne sous la zone, discrète mais lisible, non masquable : « <Prénom> est une IA et peut se tromper. » selon l'agent destinataire du message en cours (le prénom affiché, pas l'identifiant technique). Si aucun agent unique n'est destinataire (plusieurs @, ou fil général) : décide une formulation fidèle à la charte (ex. « Les agents de Digital·Humans sont des IA et peuvent se tromper. ») et dis-la.
- Textes dans un module pur (comme `lib/aiDisclosure.ts`), FR/EN, testés. Vue Atelier comprise.
- Tests node rouges puis verts ; rendu vérifié dans le harnais Chromium (`frontend/tests/harness`, voir `chk_detail.mjs` pour la manière ; Playwright de `/root/workspace/wt-site-fusion/node_modules/playwright`, Chromium `/root/.cache/ms-playwright/chromium-1243/chrome-linux64/chrome`) : la ligne est visible sous la zone, avec le bon prénom.

## 2. Page de lancement : prix et durées écrits en dur
- `frontend/src/pages/ExecutionPage.tsx` (~l. 265 et 286) affiche « ≈ $0.11 · 3 to 5 minutes » (SDS) et « ≈ $0.40 · 6 to 12 minutes » (BUILD). Réalité mesurée : SDS Fontanel (67 UC) ≈ 12 700 crédits pour un passage propre, plus d'une heure.
- Aucun chiffre inventé : soit une estimation réellement calculée par le serveur (route existante d'estimation Opus / crédits, si elle convient), exprimée en **crédits** comme le reste du studio, soit retirer les chiffres et dire ce qui sera proposé au consentement. Dis ce que tu choisis et pourquoi. Même vérification sur les autres pages du studio (grep des `$` et « minutes » écrits en dur).

## 3. Réglages : la fenêtre se rouvre sur la méthode enregistrée
- `GET /projects/{id}/settings` ne rend `sf_auth_method` que si `sf_connected` ; un projet dont les identifiants OAuth sont enregistrés mais pas encore testés se rouvre sur « SFDX CLI » (vu le 19/12 sur le projet 141). La méthode doit être celle des identifiants enregistrés, connecté ou non. Le secret n'est jamais renvoyé ; dis clairement dans l'interface qu'un secret est enregistré (sans le montrer) et qu'il n'est à ressaisir que pour le changer — et que « Test Connection » utilise le secret enregistré si le champ est vide (vérifie que c'est le cas côté serveur, sinon fais-le).

## 4. Test SFDX : la vraie erreur
- `app/services/sfdx_auth_service.py` renvoie `SFDX failed: {stderr}` : l'utilisateur voit l'avertissement de mise à jour du CLI (« Warning: @salesforce/cli update available… ») au lieu de la cause. Lance le CLI avec `SF_DISABLE_AUTOUPDATE=true`, `SF_SKIP_NEW_VERSION_CHECK=true` (variables vérifiées par la mission précédente), lis la sortie `--json` et rends le message réel (ex. « No authorization information found for <utilisateur> » → « Cet utilisateur n'est pas connecté au CLI Salesforce du serveur. Utilisez plutôt la méthode OAuth. »). Tests avec faux sous-processus.

## 5. Org Salesforce à la création du projet
- Ajoute à `ProjectWizard` une étape **« Org Salesforce (facultatif) »**, avant le lancement : URL My Domain, clé, secret (méthode OAuth seulement — c'est le parcours client ; le texte d'aide de `lib/connexionSalesforce.ts` sert), bouton « Tester la connexion », et « Continuer sans org » explicite.
- Au lancement : le projet est créé, les identifiants enregistrés (routes existantes `PUT /projects/{id}/settings` et `POST /projects/{id}/test-salesforce`), la connexion testée ; **si le test échoue, le SDS ne part pas** : erreur claire, projet conservé, l'utilisateur corrige ou choisit « continuer sans org ». Puis le flux actuel (consentement Opus, lancement).
- **Le secret ne doit jamais être écrit dans le brouillon du wizard** (`localStorage`, `DRAFT_KEY`) ni dans aucun journal : test qui le prouve. La clé non plus, de préférence.
- Le récapitulatif avant lancement montre « Org connectée : <URL> » ou « Sans org (projet neuf) ».
- Tests rouges puis verts (node pour la logique, harnais Chromium pour l'étape si utile), backend si une route change.

## 6. Preuves et rapport
- Suite complète backend avant (référence : 2 échecs connus `test_vauclerc_b_extraits_experts` ×2 — remesure) et après ; tests node du front, `tsc -b`, `vite build` avec les `node_modules` de **ce** worktree (`npm ci --ignore-scripts`). Jamais deux suites en même temps. Ne lance pas la suite pendant que le worker du studio est chargé si tu vois des tests à délais échouer : relance-les seuls et dis-le.
- Pas de migration sauf nécessité (sur `dh_ui_correctifs` seulement, après sauvegarde).
- Rapport `docs/missions/RAPPORT_PARCOURS_ORG_MENTION_IA.md` : par section, fait (preuve), infirmé, ouvert, non fait et pourquoi ; **textes FR exacts** vus par l'utilisateur pour §1, §2, §3 et §5 ; captures du harnais si tu en fais (chemins).
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG.

## 7. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative` (le studio, exécution 201 en cours), ni aux autres worktrees, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/`, ni au coffre, ni au site public.
- Bases : seule `dh_ui_correctifs` est écrite ; `dh_ui_db` en lecture seule ; aucune autre base. Ne déchiffre aucun identifiant réel ; ne lis pas les identifiants du projet 141.
- **Aucun appel Anthropic, Stripe ni Salesforce** (faux client HTTP, faux sous-processus), aucune exécution SDS ou BUILD, aucune unité redémarrée, aucun appel au Spark.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
