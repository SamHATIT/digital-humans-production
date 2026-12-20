# Rapport — mention IA sous la saisie, org Salesforce à la création, trois défauts d'interface (19/12/2026)

Branche `correctifs/parcours-org-mention-ia-20261219`, partie de `c3b472d` (fiche de mission ; studio à `4f2d583`).
**Rien n'est poussé ni fusionné.** Session autonome, sans humain pour répondre : les décisions prises seul sont
listées à la fin. **Aucun appel Anthropic, Stripe ou Salesforce** (faux sous-processus, faux client HTTP, requêtes du
navigateur interceptées par Playwright). Aucune exécution SDS ou BUILD, aucune unité redémarrée, aucun appel au Spark.
**Aucune migration**, aucune base écrite (les tests backend utilisent leur base de test hermétique). Ni le studio
(`wt-ui-adaptative`, exécution 201), ni les autres worktrees, ni `dh-ui-env`, ni le coffre n'ont été touchés.

Deux exécutions locales à signaler (règle 1) :
- `sfdx force:org:display --target-org personne@exemple.invalid --json` lancé **une fois**, avec un `HOME` vide
  (`mktemp -d`, supprimé ensuite) et `SF_DISABLE_AUTOUPDATE=true SF_SKIP_NEW_VERSION_CHECK=true
  SF_DISABLE_TELEMETRY=true`, pour mesurer la forme réelle de l'erreur (§4). Utilisateur fictif, aucune
  authentification : le CLI a échoué localement (code 2). Je n'ai pas tracé le réseau.
- Pour servir le harnais, `npx http-server` (commande du README) a commencé à **télécharger** le paquet depuis le
  registre npm (il n'est pas installé) ; je l'ai arrêté et remplacé par `python3 -m http.server 8199 --bind
  127.0.0.1`. README mis à jour.

## Commits

| Commit | Étape |
|---|---|
| `1240d33` | §1 — « <Prénom> est une IA et peut se tromper. » sous chaque zone de saisie d'agent |
| `5d70e63` | §2 — page de lancement : prix en dollars et durées écrits en dur retirés |
| `b10b791` | §3 — Réglages : méthode des identifiants enregistrés ; secret enregistré signalé |
| `a06d37c` | §4 — test SFDX : la vraie erreur du CLI |
| `55126e8` | §5 — org Salesforce à la création du projet (wizard) ; effacement des identifiants d'un essai raté |
| (dernier) | Rapport et CHANGELOG |

## Suite complète

Environnement : `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`, venv
`/root/workspace/digital-humans-production/backend/venv/bin/python3`, `python -m pytest tests/ -q -p no:cacheprovider`
(sans `-x`). `npm ci --ignore-scripts` dans le `frontend/` des deux worktrees **avant** la référence. Une seule suite à
la fois (`cwd` des processus `pytest` vérifié avant chaque lancement : aucune autre suite en cours). Des tests ciblés
ont tourné dans ce worktree pendant la référence (bases hermétiques distinctes) ; aucun échec parasite constaté.

- **Avant** — `c3b472d`, worktree détaché `/tmp/parcours-ref` : `2 failed, 2575 passed, 29 skipped, 7 xfailed in
  1712.91s (0:28:32)`. Échecs : `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57|95]`, les 2
  connus. Conforme à la fiche (remesuré).
- **Après** — `55126e8`, ce worktree : `2 failed, 2589 passed, 29 skipped, 7 xfailed in 1567.69s (0:26:07)`. Échecs :
  les 2 mêmes, seuls. 2589 = 2575 + 14 nouveaux tests (`test_parcours_org_reglages.py` 7, `test_sfdx_vraie_erreur.py`
  7). Aucune régression.

## §1. Mention IA sous la zone de saisie

### Inventaire des zones de saisie d'agent (lu dans le code, `grep textarea`)

| Zone | Où | Destinataire | Mention |
|---|---|---|---|
| `studio/ZoneSaisie.tsx` | fil de `StudioExecutionPage`, Salle (compacte), **Atelier** (compacte, `conversationCompacte`) | `@mention`, sinon l'agent par défaut (Atelier : Olivia / Sophie / Marcus selon le document ; Salle : le participant), sinon l'agent en cours, sinon Sophie (`destinataire`) | ajoutée |
| `components/studio/ChatSidebarStudio.tsx` | `ExecutionMonitoringPage` | agent sélectionné | ajoutée |
| `pages/StudioChatPage.tsx` | `/chat` | agent sélectionné (`courant`) | ajoutée |
| `pages/ProjectDetailPage.tsx`, onglet chat | `/project/:id` | Sophie | ajoutée |
| `components/ChatSidebar.tsx` (ancien) | **aucun appelant dans `src/`** (seul le harnais l'importe) | — | non touché |
| `studio/Atelier.tsx`, textarea d'annotation / reprise | Atelier, sous une ligne | aucun : texte enregistré, que Marcus lira à la révision, pas un message | non concernée |

### Fait (preuve exécutée)

- Textes dans `lib/aiDisclosure.ts` (module pur, à côté du bandeau AI Act, qui **reste**) :
  - FR **« Sophie est une IA et peut se tromper. »** — EN « Sophie is AI and can make mistakes. » — le prénom est le
    prénom affiché (`getAgentById(id).name[lang]`), pas l'identifiant ;
  - sans destinataire unique : FR **« Les agents de Digital·Humans sont des IA et peuvent se tromper. »** — EN
    « Digital·Humans agents are AI and can make mistakes. » ; un prénom vide ou une langue inconnue ne font jamais
    disparaître la ligne (repli sur la formulation collective / le français).
- « Destinataire unique » (`studio/logique/mentions.ts`, `destinataireUnique`) : `null` si **deux agents distincts**
  sont mentionnés (`@Marcus et @Olivia`) — le message ne part qu'au premier, mais l'utilisateur s'adresse à deux ;
  la même mention répétée reste unique. Dans `StudioChatPage`, avant le chargement de la liste des agents :
  formulation collective (pas de prénom deviné).
- Composant `AiMistakeNotice` : ligne de 11 px, `text-bone-3`, sans bouton de fermeture, sous la zone.
- `node --experimental-strip-types --test frontend/tests/mentionErreurIA.test.ts` : **rouge** (`does not provide an
  export named 'AI_MISTAKE_NOTICE_GROUP'`), puis **6/6**.
- Harnais Chromium (`tests/harness/chk_mention_ia.mjs`, nouvelles vues `saisie` et `atelier`) : **7/7** — la ligne est
  visible, son haut est sous le bas du `textarea`, le texte est exact :

  ```
  OK  fr-FR saisie "" → "Marcus est une IA et peut se tromper."
  OK  fr-FR saisie "@Zara peux-tu revoir le composant ?" → "Zara est une IA et peut se tromper."
  OK  fr-FR saisie "@Marcus et @Olivia, regardez UC-012" → "Les agents de Digital·Humans sont des IA et peuvent se tromper."
  OK  fr-FR atelier "" → "Olivia est une IA et peut se tromper."
  OK  fr-FR studio "" → "Sophie est une IA et peut se tromper."
  OK  en-US saisie "" → "Marcus is AI and can make mistakes."
  OK  en-US studio "" → "Sophie is AI and can make mistakes."
  ```
  Captures : `/tmp/parcours-captures/mention-{0..6}-*.png`.
- Constaté en route (règle 1) : la commande de construction du README du harnais (`npx vite build … tests/harness`)
  ne prend pas `vite.config.ts` (racine = `tests/harness`) : page blanche, « React is not defined ». Il faut
  `--config vite.config.ts`. README corrigé.

## §2. Page de lancement : prix et durées écrits en dur

### Choix : retirer les chiffres

Pas d'estimation serveur utilisable ici (lu, non exécuté) : `GET /execute/opus-estimate` ne couvre que la part des
agents servis par Opus, et son second temps est un prix **par cas d'usage**, nombre inconnu avant Olivia ; aucune route
ne calcule le coût total d'un SDS ni d'un BUILD avant lancement. Afficher l'estimation Opus comme « coût du SDS » serait
un autre chiffre faux. Le texte dit donc ce qui sera soumis, et quand.

### Fait (preuve exécutée)

Textes vus (`lib/textesLancement.ts`, `ExecutionPage`) :
- SDS : **« Coût en crédits, selon le nombre de cas d'usage : si un agent passe par Opus, le montant vous est soumis
  avant le lancement, puis après les cas d'usage. Durée selon le périmètre — plus d'une heure pour une soixantaine de
  cas d'usage. »** (la durée vient de la mesure Fontanel citée par la fiche : 67 UC, plus d'une heure).
- BUILD : **« Coût en crédits et durée selon le SDS validé. »**
- La ligne n'est plus en capitales 10 px (une phrase longue y était illisible) : 11 px, casse normale.

`tests/lancementSansChiffresInventes.test.ts` parcourt **tout `src/`** (hors commentaires) à la recherche d'un
montant en dollars (`$0.11`, `0,40 $`) ou d'une fourchette « N à M min » : rouge sur l'ancienne `ExecutionPage`
— exactement les 4 lignes (`265`, `266`, `286`, `287`) — vert après. Une première version de l'expression attrapait
« `3.5 ${…}` » (classes Tailwind) : resserrée, puis rouge/vert rejoués.

Autres pages (grep des `$`, `€`, « minutes ») : rien d'autre d'écrit en dur. `components/studio/ExecutionMetricsStudio.tsx`
affiche `$${cost.toFixed(2)} / $${limit}` sous « Crédits utilisés », avec une limite par défaut de 50 : **aucun
appelant** dans `src/` (grep) — non touché, signalé.

## §3. Réglages : la fenêtre se rouvre sur la méthode enregistrée

### Fait (preuve exécutée)

- `GET /projects/{id}/settings` : `sf_auth_method` = `"oauth"` si une Consumer Key est enregistrée, connectée ou non ;
  `"sfdx"` si un utilisateur est saisi (ou le projet connecté) ; sinon `null`. Nouveau champ
  `sf_consumer_secret_saved` (booléen ; le secret n'est jamais renvoyé). Une ligne du wizard (jeton d'accès, libellé
  « Salesforce Access Token ») n'est plus rendue comme Consumer Key : champ clé vide, `secret_saved` faux, méthode
  « oauth » (à reconnecter par OAuth, comme le dit l'état des lieux depuis le 19/12).
- « Test Connection » avec le champ secret vide utilise le secret enregistré : **vérifié côté serveur, pas modifié** —
  la fenêtre envoie `PUT` (clé lue + secret vide ; `update_project_settings` garde alors le secret courant) puis le
  test lit le secret stocké.
- Fenêtre : méthode initiale `methodeInitiale(sf_auth_method)` ; sous le champ secret, si un secret est enregistré :
  **« Un secret est enregistré (il n'est jamais affiché). Ne le ressaisissez que pour le changer : « Test Connection »
  utilise le secret enregistré si ce champ est vide. »** ; placeholder « •••••••• (secret enregistré) » ; l'astérisque
  « obligatoire » est retiré dans ce cas.
- `backend/tests/test_parcours_org_reglages.py` : **rouge 4/5** sur le code d'origine (méthode `None` pour l'OAuth non
  testé et pour l'utilisateur SFDX non testé, `KeyError: 'sf_consumer_secret_saved'`, libellé du jeton rendu comme
  clé) ; le 5ᵉ (« champ vide → `client_secret` = secret enregistré » dans le `POST` du jeton, faux client HTTP) passait
  déjà. Vert **5/5** ; voisins (`test_vague2_lot2_cloisonnement.py`, `test_oauth_mydomain.py`) : 48 passés.
- Front : `connexionSalesforce.test.ts` rouge (exports absents) puis vert.

## §4. Test SFDX : la vraie erreur

### Forme mesurée (exécutée, voir en tête)

```
$ HOME=<vide> SF_DISABLE_AUTOUPDATE=true SF_SKIP_NEW_VERSION_CHECK=true SF_DISABLE_TELEMETRY=true \
  sfdx force:org:display --target-org personne@exemple.invalid --json
rc=2
{"name": "NamedOrgNotFoundError",
 "message": "Parsing --target-org \n\tNo authorization information found for personne@exemple.invalid.\nSee more help with --help",
 "exitCode": 2, "code": "NamedOrgNotFoundError", "status": 2,
 "warnings": ["The \"force org display\" command has been deprecated. Use \"org display\" instead."], …}
stderr : vide (avec ces variables)
```

### Fait (preuve exécutée)

- `sfdx_auth_service` lance le CLI avec `SF_DISABLE_AUTOUPDATE=true` et `SF_SKIP_NEW_VERSION_CHECK=true`
  (environnement du processus conservé) et lit le JSON de stdout, même en échec (`message_erreur_cli`) :
  - `NamedOrgNotFoundError` / « No authorization information found » → **« Cet utilisateur n'est pas connecté au CLI
    Salesforce du serveur. Utilisez plutôt la méthode OAuth. »**
  - autre code → « Le CLI Salesforce a refusé (<code>) : <message> » (sans « Parsing --target-org » ni « See more help ») ;
  - pas de JSON → « Le CLI Salesforce a échoué : <stderr sans les lignes Warning> » ; rien → « Le CLI Salesforce a
    échoué (code de sortie N), sans message. » ; CLI absent → « Le CLI Salesforce n'est pas installé sur le serveur.
    Utilisez plutôt la méthode OAuth. »
- `backend/tests/test_sfdx_vraie_erreur.py` (faux `subprocess.run`) : **rouge 6/7** (`SFDX failed:  ›   Warning:
  @salesforce/cli update available…`, pas d'`env`), le 7ᵉ est le contrôle « succès inchangé » ; vert **7/7**.

## §5. Org Salesforce à la création du projet

### Fait (preuve exécutée)

- `ProjectWizard` : nouvel **acte V « Org Salesforce (facultatif) »** ; le lever de rideau devient l'acte VI (le
  message d'accueil dit « six actes »). Textes vus (`lib/orgCreation.ts`) :
  - titre « Org Salesforce (facultatif) » ; chapeau « Connectez l'org du client pour que Marcus parte de son état réel.
    Sans org, le projet part d'une org neuve ; vous pourrez la connecter plus tard dans les Paramètres du projet. »
  - choix « Connecter une org (OAuth) » / **« Continuer sans org »** ; sans choix : « Choisissez : connecter une org,
    ou continuer sans org. »
  - pavé « Application OAuth requise » (texte de `lib/connexionSalesforce.ts`) ; champs « URL My Domain de votre org
    (Setup → My Domain) * », « Consumer Key (Client ID) * », « Consumer Secret (Client Secret) * » (masqué) ;
  - bouton **« Tester la connexion »**, avec « Le test crée le projet pour y enregistrer la connexion ; le SDS ne
    démarre qu'au lever de rideau. » ; succès : « Connexion réussie. »
  - échec (au test ou au lancement) : **« La connexion à l'org a échoué : <cause du serveur> Le projet est créé et
    conservé ; le SDS n'a pas démarré. Corrigez les identifiants, ou choisissez « Continuer sans org ». »**
  - récapitulatif (acte VI, ligne « Org Salesforce ») : **« Org connectée : <URL> »** après un test réussi ;
    « Org à connecter au lancement : <URL> » si elle n'est pas encore testée ; **« Sans org (projet neuf) »**.
- Lancement (`preparerProjetEtOrg`) : projet créé (ou, s'il l'a déjà été par un test ou un lancement refusé, **mis à
  jour** avec le formulaire courant, jamais recréé) → `PUT /projects/{id}/settings` (URL, clé, secret) → `POST
  /projects/{id}/test-salesforce {auth_method: oauth}` ; échec → **aucun `POST /execute`**, retour à l'acte V avec le
  message ; succès → flux actuel (consentement Opus, lancement).
- « Continuer sans org » après un essai raté : `PUT /settings {sf_oauth_effacer: true}` (**ajout backend**, seul
  changement de route) supprime la ligne `SALESFORCE_TOKEN`, l'URL et `sf_connected`. Sans cela, le projet « sans
  org » garderait clé et secret, et l'état des lieux tenterait l'org B avec eux.
- **Secret et clé** : ils ne vivent que dans l'état React de l'étape (`saisieOrg`), jamais dans `data` ; le brouillon
  s'écrit par `brouillonWizard`, liste fermée des neuf champs du formulaire. Aucun `console.*` sur ce chemin (`api.ts`
  n'en a pas ; lu). Côté serveur, ni la route `PUT /settings` ni la route de test ne journalisent leur corps (lu,
  non exécuté sur un serveur réel).
- Tests :
  - `frontend/tests/orgCreation.test.ts` : rouge (module absent) puis **9/9** — saisie requise, récapitulatif exact,
    ordre créer → enregistrer → tester, échec sans lancement et projet conservé, réutilisation du projet, sans org
    (aucun envoi ; effacement après un essai raté), création refusée → aucun envoi, `brouillonWizard` sans clé ni
    secret même s'ils y sont glissés.
  - `backend/tests/test_parcours_org_reglages.py` : effacement **rouge** (identifiants restants) puis vert ; contrôle
    « sans le drapeau, rien n'est effacé » ; **7/7**.
  - Harnais Chromium `tests/harness/chk_wizard_org.mjs` (vue `wizard` : le vrai `ProjectWizard` sous `MemoryRouter`,
    toutes les requêtes `/api/` interceptées et comptées) : **26/26**. Parcours 1 : test refusé au lancement → ordre
    `POST projects → PUT settings → POST test-salesforce`, aucun `/execute`, message exact, retour à l'étape ; puis
    « Continuer sans org » → `PUT projects/501 → PUT settings (effacer) → POST execute`, un seul projet créé,
    navigation `/execution/909/monitor`. Parcours 2 : « Tester la connexion » réussi → rien n'est lancé, récapitulatif
    « Org connectée : https://acme.my.salesforce.com », un seul projet. À chaque étape : ni la clé ni le secret dans
    `localStorage` ni dans la console, et le brouillon existe bien (on regarde le bon endroit).
    **Contrôle négatif** : en glissant le secret dans le brouillon (modification temporaire, annulée), le harnais
    rend `KO après refus : ni secret ni clé dans localStorage`.
    Captures : `/tmp/parcours-captures/wizard-{1..5}-*.png`.

## Front — tests, types, construction

`npm ci --ignore-scripts` dans `frontend/` de ce worktree et du worktree de référence. Après le dernier commit :
`node --experimental-strip-types --test frontend/tests/*.test.ts` → **187/187** ; `npx tsc -b` → sortie 0 ;
`npx vite build` → construit.

## Constats infirmés

- Aucun constat de la fiche ne s'est révélé faux. Confirmés par exécution : méthode rouverte sur SFDX (test rouge §3) ;
  avertissement de mise à jour à la place de la cause (test rouge §4) ; les quatre chiffres en dur (test rouge §2).
- « Test Connection utilise le secret enregistré si le champ est vide » : **déjà vrai** côté serveur (vérifié par test,
  non modifié).

## Ouvert

1. **`CadragePage` (`/projects/new`)** : l'autre chemin de création (« la création commence par Sophie ») affiche un
   champ « Org cible » avec le placeholder « connectée à l'étape suivante », puis crée le projet et lance le SDS
   (`projects.create` l. 91, `executions.start` l. 114) **sans étape de connexion** (lu, non exécuté). La promesse du
   placeholder n'est pas tenue. La fiche nommait `ProjectWizard` ; même logique (`preparerProjetEtOrg`) réutilisable.
2. **Org connectée au wizard et `organization_type`** : `buildProjectPayload` envoie toujours « New Implementation »,
   même avec une org connectée. Non changé (hors fiche) ; Marcus lit l'état des lieux de l'org quand elle est connectée.
3. **Champ « Username * » de la modale en OAuth** (« Ouvert » 5 du 19/12) : inchangé ; l'étape du wizard ne le demande
   pas (inutile au Client Credentials Flow).
4. **`ExecutionMetricsStudio`** (dollars sous « Crédits utilisés », limite 50 par défaut) : sans appelant, à démonter.
5. `sfdx force:org:display` est déprécié (avertissement dans le JSON) ; laissé tel quel (le JSON est le même ; changer
   de commande n'était pas demandé).
6. Un test de connexion lancé depuis l'étape crée le projet ; si l'utilisateur abandonne ensuite le wizard, le projet
   reste (sans exécution). C'est annoncé sous le bouton.

## Non fait, et pourquoi

- Estimation chiffrée sur la page de lancement : aucune route ne la calcule (§2).
- `CadragePage` : voir « Ouvert » 1 (hors fiche).
- Pas de migration, aucune base écrite.

## Décisions prises seul (session sans humain)

1. **Plusieurs agents mentionnés** → « Les agents de Digital·Humans sont des IA et peuvent se tromper. » (fidèle à la
   charte : sobre, sans excuse, au pluriel). Même formulation tant que la liste des agents de `/chat` n'est pas chargée.
2. **Atelier** : la zone de saisie de l'Atelier est `ZoneSaisie` (compacte) — couverte ; le champ d'annotation d'une
   ligne n'est pas un message à un agent, pas de mention.
3. **§2 : retirer les chiffres** plutôt qu'afficher l'estimation Opus (partielle) comme coût du SDS ; la durée cite la
   seule mesure disponible (Fontanel, 67 UC, plus d'une heure).
4. **§3 : ancien jeton du wizard → méthode « oauth », champs vides** (à reconnecter par OAuth) plutôt que « sfdx ».
5. **§5 : « Tester la connexion » crée le projet** (les routes existantes de test sont par projet ; la fiche demandait
   de les réutiliser) ; le lancement réutilise et met à jour ce projet.
6. **§5 : récapitulatif honnête** : « Org connectée » seulement après un test réussi ; sinon « Org à connecter au
   lancement : <URL> » (la fiche ne prévoyait que deux formes ; la troisième évite de dire « connectée » avant le test).
7. **§5 : `sf_oauth_effacer`** ajouté à `PUT /settings` pour que « Continuer sans org » soit vrai après un essai raté.
8. **§5 : la clé n'est pas non plus dans le brouillon** (la fiche disait « de préférence ») ; l'URL non plus (l'étape
   entière vit hors du brouillon : à ressaisir si l'on recharge la page).
