# Mission — Packs de recharge, estimation Opus mesurée, rubrique d'Elena dans le SDS (14/12/2026, soir)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-packs`, branche `credits/packs-estimation-20261214`, partie du studio `ui/interface-adaptative` à `bfec7a2`. Le studio contient déjà les correctifs Arvelle, le barème aligné (migrations 032-034, appliquées à `dh_ui_db` le 14/12 à 18 h 25) et Elena/WBS Agentforce. Skill **dh-discipline-de-preuve** obligatoire. Lis d'abord `docs/missions/RAPPORT_BAREME_CREDITS.md` : §1.8 pour l'estimation et la réserve du juge, §1.10 pour l'inventaire et le plan des packs, §3 pour l'ouvert. Lis aussi `docs/missions/RAPPORT_ELENA_WBS_AGENTFORCE.md` §5, pour la rubrique non rendue.

## 0. Décisions de Sam (14/12, 18 h 19)
- **Construire les packs de recharge** : 1 500 crédits à 10 €, 5 000 à 30 €, 20 000 à 110 €, prix HT. Pour Pro et Team seulement, pas pour le Free.
  - **Ordre de consommation** : les crédits inclus du mois d'abord, puis ceux des packs.
  - **Validité d'un pack** : 12 mois à compter de l'achat.
  - Ces règles iront dans les CGV.
- **L'estimation Opus proposée au client devient une formule mesurée sur les vrais SDS**. Aujourd'hui, elle compte 7 appels de Marcus, alors qu'Opus sert aussi d'autres agents selon le palier et le profil : sur la 199, 6 479 crédits consommés au nouveau barème, contre 2 688 proposés.
- **Rendre dans la section 11 du SDS la rubrique d'Elena** `behaviours_not_in_design` (comportements demandés par les UC et absents de la conception).
- DeepSeek et GLM (ModelArk) **restent désactivés** pour l'instant. Ne les touche pas.

## 1. Packs de recharge
Suis le plan du §1.10 du rapport barème, en l'adaptant à ce que tu trouves :
1. **Catalogue en configuration** (`packs_credits`), un identifiant de prix Stripe par pack, lu dans l'environnement (`STRIPE_PRICE_ID_PACK_1500`, etc.). Un pack sans prix configuré est **refusé explicitement**, pas masqué en silence.
2. **Achat** : route `POST /api/billing/packs/{pack}/checkout`. Free refusé (403), compte sans abonnement actif refusé. Session Stripe `mode="payment"`, avec métadonnées compte et pack et `client_reference_id`.
3. **Webhook** `checkout.session.completed` (et `async_payment_succeeded`) :
   - vérifier le prix et le montant contre le catalogue ;
   - **idempotence** : `stripe_events` et une contrainte unique sur la session dans une table d'achats (compte, pack, crédits, montant, session, date d'achat, **date d'expiration à 12 mois**, crédits restants).
4. **Crédit et consommation**, sous le verrou du solde :
   - les inclus d'abord, puis les packs, du plus ancien au plus proche de l'expiration ;
   - un pack expiré n'est plus utilisable ;
   - la remise mensuelle ne touche pas aux packs ;
   - le grand livre trace l'achat (`topup`) et l'origine de chaque débit (inclus ou pack) ;
   - `verify_ledger` est adapté.
5. **Remboursement et litige** (`charge.refunded`, `charge.dispute.created`) : retrait des crédits non consommés du pack concerné, tracé.
6. **Affichage** : le solde montre séparément les inclus du mois et les packs, avec leur date d'expiration la plus proche. Une page ou un bloc d'achat dans les écrans de facturation existants, Pro et Team seulement, avec les prix HT.
7. **CGV** : **ne modifie pas** les CGV publiées. Rédige dans le rapport la clause proposée, en français, à faire valider par Sam : objet, prix HT et TVA, validité 12 mois, ordre de consommation, non-remboursement des crédits consommés, résiliation de l'abonnement (que deviennent les packs ?), facture.
- **Aucun appel à l'API Stripe**, même en mode test : tests avec un Stripe factice. Les prix Stripe seront créés ensuite par Claude ou Sam.

## 2. Estimation Opus mesurée (GL-22)
1. Mesure sur `dh_ui_correctifs` (exécutions 182, 185, 196, 198, 199 au moins) la consommation Opus **au nouveau barème**, par agent et par exécution. Croise-la avec ce que l'on sait **au moment du consentement** : brief, nombre de BR s'il est connu, palier, profil de routage, agents servis par Opus.
2. Propose une formule, par exemple une part fixe plus une part par BR ou par UC attendu, par agent servi par Opus selon le routage effectif. Montre l'erreur de la formule sur chaque exécution mesurée. Vise à couvrir le cas réel sans le gonfler : le supplément proposé dans le fil reste le filet de sécurité.
3. Implémente-la dans `consentement_opus_service.estimer`, avec la réserve du juge (§1.8, inchangée). Tests rouges puis verts, et le cas de la 199.
4. Si l'information disponible au moment du consentement ne permet pas une estimation honnête, dis-le, et propose où placer le consentement (par exemple après Sophie, quand les BR sont connues), **sans changer l'ordre du parcours**.

## 3. Rubrique d'Elena dans la section 11
Rends `behaviours_not_in_design` dans la section 11 du SDS : collecte dans `tools/lib/collect_sds.collect_test_strategy`, gabarit `test_strategy.html.j2`, catalogue i18n FR/EN. C'est un tableau UC, comportement, critère, raison. S'il n'y a rien, une phrase sobre, pas de tableau vide. Tests de rendu, avec un contrôle négatif quand la rubrique est absente.

## 4. Preuves et rapport
- Tests rouges puis verts, contrôles négatifs, suite complète avant et après, en mesurant d'abord la référence.
- Migrations appliquées à `dh_ui_correctifs` seulement, après une sauvegarde des tables touchées.
- Rapport `docs/missions/RAPPORT_PACKS_ESTIMATION.md` :
  - fait (avec preuve), constats infirmés, ouvert, non fait et pourquoi ;
  - la clause CGV proposée ;
  - ce que Sam doit créer dans Stripe : produits, prix, variables d'environnement, événements du webhook.
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG.

## 5. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative` (le studio), ni aux autres worktrees, ni à `/root/workspace/dh-atelier`, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/`, ni au site public, ni aux CGV publiées.
- Bases : seule `dh_ui_correctifs` est écrite. `dh_ui_db` en lecture seule. `digital_humans_db`, `dh_atelier_db` et `dh_ui_parallele` interdites.
- **Aucun appel Anthropic, aucun appel au Spark, aucun appel Stripe**, aucune écriture Salesforce, aucune exécution SDS ou BUILD, aucune unité redémarrée.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
