# Rapport — Packs de recharge, estimation Opus mesurée, rubrique d'Elena en section 11 (14/12/2026, soir)

Session Claude Code autonome, worktree `/root/workspace/wt-packs`, branche `credits/packs-estimation-20261214`
(base `071ed58`, fiche de mission). Skill dh-discipline-de-preuve appliquée. **Rien n'est poussé ni fusionné.**
Aucun appel Anthropic, aucun appel au Spark, **aucun appel Stripe** (sessions Checkout remplacées par un faux, événements
signés avec un secret factice), aucune écriture Salesforce, aucune exécution SDS/BUILD, aucune unité redémarrée.
DeepSeek et GLM : non touchés.

Bases : `dh_ui_correctifs` lue en lecture seule (`PGOPTIONS=-c default_transaction_read_only=on`) pour les mesures, puis
**écrite une seule fois** par `alembic upgrade head` (migration 035, §1.7), après sauvegarde. `dh_ui_db` : non ouverte.
Autres bases : non touchées. Tests sur la base de test hermétique (`TEST_DATABASE_URL=$(cat …/test_db_url)
DH_ENV_FILE=.env.test`). Typage et build du frontend : `node_modules` du studio emprunté **en lecture** par un lien
symbolique non suivi (`frontend/node_modules`, ignoré par git), `vite build` écrit dans `/tmp/packs/dist`.

Convention : **exécuté** = commande lancée et sortie constatée ; **lu** = lu dans le code ou les données, non exécuté ;
**calculé** = calcul exécuté hors application.

Commits : `f4979d9` (§3), `e08bb5b` (§2), `bf4e9c5` (§1), `db2d850` (rapport et CHANGELOG), puis le correctif de
la garde B7 et la section 0.

---

## 0. Suite complète : référence mesurée et suite après

Commande (exécutée, sans `-x`, dans des copies détachées propres) :
`TEST_DATABASE_URL=… DH_ENV_FILE=.env.test python -m pytest tests/ -q -p no:cacheprovider`. Sorties résumées :
`preuves-packs/suite_reference_071ed58.txt`, `suite_apres_db2d850.txt`.

| Mesure | Code | Résultat |
|---|---|---|
| Référence (règle 4) | `071ed58`, `/tmp/packs/ref` | **4 failed, 2250 passed**, 57 skipped, 7 xfailed (54 min 50 s) |
| Après | `db2d850`, `/tmp/packs/apres` | **5 failed, 2296 passed**, 57 skipped, 7 xfailed (46 min 38 s) |
| Après correction du seul nouvel échec | commit suivant | test concerné vert (7/7 dans son fichier) ; suite complète **non relancée** |

- Référence : les 4 échecs connus (`test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage[sophie|marcus]`,
  `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57|95]`), identiques aux rapports précédents.
- Après : les 4 mêmes, et **un échec introduit par ce lot** : `test_vague_b_b7_tiers_source_unique::
  test_pricing_tsx_pas_de_nombre_nu_non_explique` — mon commentaire « (14/12/2026) » au-dessus du bloc d'achat dans
  `Pricing.tsx` est un nombre nu que la garde B7 refuse. Je ne l'avais pas lancé avant (je n'avais relancé que les tests
  du crédit et de Stripe). Commentaire réécrit sans date ; le fichier de test passe (7 verts).
- Totaux réconciliés : 2 250 + 47 tests ajoutés (10 + 7 + 30 collectés) − 1 = 2 296.
- Concurrence : pendant la référence, j'ai lancé des tests ciblés (quelques fichiers) dans le worktree de travail ;
  chaque session pytest a sa propre base (`<base>_<run_id>`). Aucun échec parasite à la référence (les 4 connus).
  La suite « après » a tourné seule (vérifié : aucun autre `python -m pytest`).
- Frontend (`node --experimental-strip-types --test`) : 17 fichiers, tous verts (opusConsent 12, packsCredits 5,
  compteurCredits 8, …) ; `tsc --noEmit -p tsconfig.app.json` propre ; `vite build` réussi.

---

## 1. Packs de recharge (§1 de la fiche) — commit `bf4e9c5`

### 1.1 Inventaire (lu, `grep` exécuté)

Constat du rapport barème §1.10 **confirmé** sur `071ed58` : `create_checkout_session` ne crée que des sessions
`subscription` (et `setup` pour le Free) ; `_dispatcher` du webhook ne traite ni `checkout.session.*` ni `charge.*`
(« type non géré ») ; `overage_credits` n'est écrit nulle part ; aucune table d'achats. **Aucun écran « compte /
facturation » connecté n'existe** : les écrans de facturation sont la page Tarifs (`Pricing.tsx`, publique, qui
appelle déjà `/api/billing/checkout` avec le jeton), `BillingSuccess.tsx` et le compteur de l'en-tête
(`CreditCounter.tsx`). Le bloc d'achat va donc dans la page Tarifs (décision prise seule, §6).

### 1.2 Ce qui est construit

- **Catalogue** `backend/config/packs_credits.yaml` (`packs_credits`) : `"1500"` 1 500 crédits / 1 000 centimes HT,
  `"5000"` 5 000 / 3 000, `"20000"` 20 000 / 11 000 ; `validite_mois: 12` ; `paliers: [pro, team]` ; `devise: eur` ;
  prix Stripe par pack lu dans `STRIPE_PRICE_ID_PACK_1500`, `…_5000`, `…_20000` **à chaque appel**. Clé inconnue ou
  manquante : le chargement échoue (règle 6). Un pack sans variable est **listé** `disponible: false` avec la raison
  (« prix Stripe non configuré (STRIPE_PRICE_ID_PACK_5000) ») et son achat rend **503** avec ce message.
- **Routes** (`/api/billing`) : `GET /packs` (catalogue, prix HT, droit d'achat du compte et raison du refus) ;
  `POST /packs/{pack}/checkout` : 404 pack inconnu, 503 prix non configuré ou Stripe non configuré, **403** Free
  (et Enterprise, facturé hors Stripe), **403** compte sans abonnement Stripe `active`/`trialing` (palier posé à la
  main, abonnement résilié, impayé) ; sinon `stripe.checkout.Session.create(mode="payment", line_items=[prix ×1],
  client_reference_id=<compte>, metadata={motif: pack_credits, user_id, pack, price_id}, payment_intent_data.metadata,
  invoice_creation={enabled: True})`, sans code promo ; retour vers `/billing/success?session_id=…&pack=…`.
- **Webhook** `checkout.session.completed` et `checkout.session.async_payment_succeeded`
  (`packs_credits_service.crediter_session`) : une session hors pack (abonnement) est ignorée comme avant ; un paiement
  non confirmé (`payment_status ≠ paid`, prélèvement asynchrone) est ignoré et crédité à `async_payment_succeeded` ;
  sont vérifiés le pack, le compte (`metadata.user_id` = `client_reference_id`, client Stripe du compte), le **prix**
  (`metadata.price_id` = prix configuré), la **devise** et le **montant HT** (`amount_subtotal` = prix du catalogue).
  Toute incohérence : rien n'est crédité, l'événement reste en `pending_reconciliation` (file existante de BILL-04).
  **Idempotence** : clé primaire de `stripe_events` (rejeu du même événement) **et** contrainte unique sur
  `achats_credits.stripe_session_id` (deux événements distincts pour la même session).
- **Migration `035_packs_credits`** : table `achats_credits` (compte, pack, crédits, montant HT, devise, session
  UNIQUE, intention de paiement, `achete_le`, `expire_le` = achat + 12 mois calendaires, `credits_restants`,
  `credits_retires`, `retire_le`, `motif_retrait`, contraintes `CHECK`) ; table `imputations_packs` (part d'un débit
  du grand livre prise sur un achat) ; `credit_transactions.credits_packs`, `credits_credites`, `achat_id`.
  Types de grand livre `topup` (achat, `credits_credites` > 0) et `topup_retrait` (< 0), `credits_consumed = 0`.
- **Consommation** (`CreditService._imputer` / `_desimputer`), sous le verrou du solde (`SELECT … FOR UPDATE` du solde,
  puis des achats) : chaque débit (`charge`, `reserve`, `settle`) prend d'abord sur les inclus du mois
  (`used_credits`), puis sur les packs **non expirés**, **du premier à expirer au plus tardif** (à expiration égale,
  l'achat le plus ancien) ; le règlement rend l'estimation à ses sources puis impute le coût mesuré ; la libération rend
  tout. Le dépassement d'un règlement (sortie au-delà de l'estimation) reste sur les inclus, comme avant. Sans pack,
  l'effet sur `used_credits` est identique à l'ancien code (`+ mesuré − estimé`). La **remise mensuelle** ne touche pas
  les packs. Le contrôle de quota compte `inclus restants + packs valides`.
- **`verify_ledger`** : `used_credits` = Σ (`credits_consumed − credits_packs`) des débits depuis la remise ; pour
  chaque achat, `crédits = restants + retirés + Σ imputations des débits` ; pour chaque débit,
  `credits_packs = Σ imputations`. Rend `packs_ok` et la liste des écarts.
- **Remboursement et litige** : `charge.refunded` retire `min(restant, ⌈crédits × remboursé / payé⌉ − déjà retirés)`
  (cumulé : un second remboursement partiel complète) ; `charge.dispute.created` retire tout le restant. Les crédits
  consommés ne sont pas repris ; ceux d'une réservation en cours au moment du retrait rejoignent les **retirés** quand
  elle est réglée ou libérée (ils ne reviennent pas au client). Ligne `topup_retrait` au grand livre. Un remboursement
  sans achat de pack (facture d'abonnement) est ignoré.
- **Affichage** : `/api/billing/balance` ajoute `inclus_restants`, `packs_credits`, `packs_expiration_proche`,
  `packs_utilisables` et la liste des packs valides ; `available` = inclus restants + packs (même valeur qu'avant sans
  pack). Compteur de l'en-tête : ligne « Packs 6 500 · exp. 2027-06-02 » sous la barre du mois (« gelés » pour un Free).
  Page Tarifs : bloc « Packs de recharge » pour un compte connecté Pro/Team (prix HT, prix au crédit, règles, pack
  indisponible montré avec sa raison, refus d'achat affiché) ; caché pour le Free et les visiteurs.
  `BillingSuccess` : message propre au retour d'un achat de pack.

### 1.3 Tests rouges puis verts (exécuté)

| Fichier | Base (avant le code) | Après |
|---|---|---|
| `tests/test_packs_1_recharge.py` | **28 rouges, 2 verts** (`preuves-packs/rouge_1_packs.txt`) | **30 verts** |
| `frontend/tests/packsCredits.test.ts` + `compteurCredits.test.ts` | 3 rouges (module absent, `lignePacks` absente), 6 verts | **13 verts** |

Honnêteté sur le rouge : les 28 rouges le sont **pour une raison de construction** (module, table ou route absents) ;
les 2 verts de la base le sont pour la même raison (route absente → 404 attendu par `test_checkout_pack_inconnu_404` ;
`charge.refunded` non géré → `handled: false` attendu par `test_remboursement_hors_pack_ignore`). Ils ne prouvent la
discrimination que sur la branche. **Pour cela, cinq mutations du code exécutées, toutes détectées**
(`preuves-packs/mutations_packs.txt`, code restauré, `diff -q` vide) : ordre d'expiration inversé → 2 échecs ; pack
remboursé recrédité à la libération → 1 ; montant HT non vérifié → 1 ; packs avant les inclus → 2 ; expiration
ignorée → 1.

Ce que couvrent les 30 tests : catalogue (3 packs, paliers, validité) ; pack sans prix listé indisponible + 503 (et
contrôle : les autres restent achetables) ; session `payment` et ses paramètres ; Team accepté ; Free 403 ; Pro sans
abonnement 403 ; abonnement résilié 403 ; pack inconnu 404 ; crédit + `topup` + expiration à 12 mois + rejeu et
`async_payment_succeeded` sans double crédit ; montant / prix / devise faux → réconciliation ; paiement asynchrone ;
session d'abonnement ignorée ; référence client incohérente ; inclus d'abord (et contrôle : pack intact tant que les
inclus suffisent) ; premier à expirer d'abord ; pack expiré refusé ; réservation / règlement / libération ; remise
mensuelle ; Free gelé ; `verify_ledger` détecte un pack corrompu ; **8 débits concurrents sur PostgreSQL** (5 passent,
3 refusés, pack à 0, journal cohérent) ; remboursement total, partiel, litige ; libération après remboursement ;
remboursement hors pack ; solde séparé (expiré et vide exclus).

Tests existants touchés : `test_credit_service.py` crée ses tables SQLite une à une ; le service lisant désormais les
achats, 12 tests (11 + `test_b2_pricing_nemotron`, qui réutilise la fixture) échouaient sur `no such table:
achats_credits` (exécuté) ; la fixture crée maintenant aussi `achats_credits` et `imputations_packs` → 30 verts sur les
trois fichiers qui l'utilisent. Les 11 autres fichiers du crédit et de Stripe (BILL-01, BILL-04, BILL-08, BILL-11,
barème 1-3, cache…) : verts au même passage (153 verts + ces 12).

### 1.4 Migration sur `dh_ui_correctifs` (exécuté)

- Base visée vérifiée avant : `settings.DATABASE_URL` → `127.0.0.1:5432/dh_ui_correctifs` ; version `034_reserve_juge_opus`,
  770 lignes au grand livre.
- Sauvegarde : `pg_dump -Fc -t credit_transactions -t credit_balances -t alembic_version` →
  `/tmp/packs/sauvegarde/avant_035.dump` (hors dépôt, 3 tables de données).
- `alembic upgrade head` → `034_reserve_juge_opus -> 035_packs_credits`. Relu : version `035_packs_credits`, 770 lignes,
  colonnes `achat_id`, `credits_credites`, `credits_packs`, tables `achats_credits` (0 ligne) et `imputations_packs`.
- `verify_ledger` sur chaque compte de la base, en lecture seule : 6 comptes `ok`, `packs_ok` partout ; **le compte 19
  (smoke) est `ok: False`** (`used_credits` 7 022, journal 38 324). **Écart antérieur, non causé par ce lot** : même
  somme par l'ancienne formule en SQL direct (38 324), aucune ligne n'a de `credits_packs`. Non corrigé (§4).
- Test de tête Alembic unique (`test_fusion_atelier_studio -k tete`) : vert.

---

## 2. Estimation Opus mesurée (GL-22, §2 de la fiche) — commit `e08bb5b`

### 2.1 Mesure (exécuté, lecture seule)

Script `docs/missions/preuves-packs/mesure_opus.py`, sortie `mesure_opus.json` : chaque charge Opus des exécutions 182,
185, 196, 198, 199 rapprochée de son appel `llm_interactions` (même méthode que `preuves-bareme/recalcul.py`), recalculée
au barème 032 (écritures du cache à 5 min), par agent. **Contrôle du script** : les totaux Opus par exécution égalent ceux
du rapport barème §1.7 (1 978, 3 341, 2 357, 4 618, 6 479) ; 0 charge Opus non rapprochée.

**Constat qui change la mesure** : sur 185, 196, 198 et 199, le plafond a été atteint et des appels d'agents routés sur
Opus sont **partis sur Sonnet** (marques `opus_repli_sonnet`, exécuté ; 198 : 5 suppléments de 1 920 acceptés, 199 : 6,
table `opus_consent_complements`). L'Opus *servi* sous-estime donc la *demande*. Deuxième mesure, « demande » : les
appels de Sophie, Olivia, Emma et Marcus hors chat et hors WBS (routé sur Sonnet par tâche), servis par Opus **ou**
repliés sur Sonnet, recomptés au tarif Opus avec leurs jetons (approximation : Opus aurait produit les mêmes jetons).

| Exé. | Compte (palier aujourd'hui) | Brief (car.) | BR | UC | Sophie | Olivia | Emma | Marcus | **Demande** | Opus servi |
|---|---|---|---|---|---|---|---|---|---|---|
| 182 | 19 (pro) | 3 659 | 20 | 32 | 76* | 323* | 263* | 1 175 | 1 837 | 1 978 |
| 185 | 19 (pro) | 3 659 | 28 | 39 | 112 | 414 | 590 | 1 811 | 2 927 | 3 341 |
| 196 | 2 (team) | 4 547 | 28 | 57 | 122 | 598 | 661 | 3 675 | 5 056 | 2 357 |
| 198 | 2 (team) | 4 366 | 30 | 95 | 127 | 1 269 | 3 265 | 5 581 | 10 242 | 4 618 |
| 199 | 2 (team) | 1 888 | 31 | 76 | 110 | 1 082 | 2 359 | 3 523 | 7 074 | 6 479 |

\* 182 : Sophie, Olivia et Emma étaient sur Sonnet **par routage** (Pro), pas par repli ; comptés au tarif Opus pour
l'hypothèse Team seulement. L'« Opus servi » de 182 et 185 comprend un appel WBS sur Opus (avant le routage par tâche du
06/12), exclu de la demande. Paliers : ceux des comptes aujourd'hui (lu) ; le routage à la date de 185 n'est pas connu
(Sophie, Olivia, Emma y étaient sur Opus).

Ce qui est connu **au moment du consentement** (lu : `GET /execute/opus-estimate` ne reçoit que le compte ; le
`POST /execute` connaît le projet) : le palier, donc le routage effectif (profil, `tier_overrides`, routage par tâche) ;
le brief au lancement seulement ; **ni les BR (extraites par Sophie après le lancement), ni les UC (Olivia)**. Le brief ne
prédit rien sur cinq points : la 199 a le brief le plus court (1 888) et 76 UC ; la 182, deux fois plus long, 32 UC.

### 2.2 Formule retenue et son erreur (calculé, `erreur_formule.py` → `erreur_formule.txt`)

Pour chaque agent du SDS (Sophie `pm`, Olivia `ba`, Emma `research_analyst`, Marcus `architect` — `agent_type` lus dans
`agents/roles`) **servi par le modèle à opt-in selon le routage effectif**, sa part = les jetons qu'il a demandés sur la
**199** (`JETONS_MESURES` : entrée, sortie, cache), **tarifés par `model_pricing`** ; plus la réserve du juge, inchangée
(§1.8 du rapport barème). Le repli Sonnet est estimé sur les mêmes jetons au tarif du repli. Les parts en jetons (et non
en crédits) suivent le barème s'il change, et donnent l'estimation Sonnet sans règle à part.

Au barème 032 (calculé avec les fonctions du serveur) : Sophie 110, Olivia 1 076, Emma 2 355, Marcus 3 521.
**Montant proposé : Team 8 384 crédits** (7 062 + 1 322 du juge ; Sonnet 3 532) ; **Pro 4 843** (Marcus 3 521 + 1 322 ;
Sonnet 1 761). Avant : 4 010 pour les deux (7 × 384 + 1 322). `estimer()` lui-même n'est pas appelable sur la base réelle
sans clé Anthropic (le routeur refuse de s'initialiser, constat du rapport barème) : il l'est dans les tests.

| Exé. | UC | Routage | Formule | Opus servi | Demande | Écart formule − demande |
|---|---|---|---|---|---|---|
| 182 | 32 | Team (4 agents) | 7 062 | 1 978 | 1 837 | +5 225 (+284 %) |
| 182 | 32 | Pro (Marcus) | 3 521 | 1 978 | 1 175 | +2 346 (+200 %) |
| 185 | 39 | Team | 7 062 | 3 341 | 2 927 | +4 135 (+141 %) |
| 185 | 39 | Pro | 3 521 | 2 225 | 1 811 | +1 710 (+94 %) |
| 196 | 57 | Team | 7 062 | 2 357 | 5 056 | +2 006 (+40 %) |
| 196 | 57 | Pro | 3 521 | 1 309 | 3 675 | −154 (−4 %) |
| 198 | 95 | Team | 7 062 | 4 618 | 10 242 | **−3 180 (−31 %)** |
| 198 | 95 | Pro | 3 521 | 640 | 5 581 | **−2 060 (−37 %)** |
| 199 | 76 | Team | 7 062 | 6 479 | 7 074 | −12 (0 %, arrondi par agent au lieu de par appel) |
| 199 | 76 | Pro | 3 521 | 3 523 | 3 523 | −2 |

Lecture : calée sur le cas réel de la 199 (ni marge, ni maximum des cinq), la formule couvre la 199 et les petits SDS,
et sous-estime la 198 (95 UC, 6 révisions de Marcus) d'un tiers : c'est là que le supplément proposé dans le fil sert de
filet (≈ 2 suppléments). Pour les petits SDS (32-39 UC), le montant est 2 à 4 fois la demande : c'est un **plafond**,
non débité tant qu'il n'est pas consommé — mais il affiche un chiffre plus élevé que nécessaire. Choisir le maximum des
cinq (la 198, 10 242 en Team) aurait gonflé tous les autres ; je ne l'ai pas fait.

### 2.3 L'information au consentement ne permet pas mieux (point 4 de la fiche)

**Au moment du consentement actuel, une estimation honnête ne peut être que forfaitaire** : ce qui fait varier la
demande (nombre d'UC, révisions de Marcus) n'est pas connu. Mesures (calculé) :

- Demande Team **par UC** : 57, 75, 89, 108, 93 — **par BR** : 92, 105, 181, 341, 228. Le nombre de BR (connu après
  Sophie) prédit mal (facteur 3,7) ; le nombre d'UC (connu après Olivia) prédit à un facteur 1,9 près.
- Emma + Marcus par UC : 45, 62, 76, 93, 77.

**Proposition, sans changer l'ordre du parcours** (non implémentée) : garder le consentement au lancement pour Sophie et
Olivia (part fixe mesurée, ~1 200 en Team), puis demander **le reste après Olivia**, quand les UC sont connues, à
~95 crédits par UC (Emma + Marcus) + la réserve du juge — sous la forme du « supplément » que la carte du fil sait déjà
proposer, sans pause tant que le client a accepté le principe au lancement. Erreur calculée sur les cinq exécutions
(`erreur_formule.txt`) : de **+2 % (198) à +111 % (182)**, jamais en dessous de la demande, au lieu de −31 % à +284 %
pour la formule au lancement.
Ce choix (deux temps de consentement) est à trancher par Sam.

### 2.4 Code et preuves (exécuté)

- `consentement_opus_service` : `JETONS_MESURES`, `AGENTS_SDS`, `estimer()` réécrite ; `APPELS_MARCUS_MAX` supprimée ;
  `EstimationOpus` : `agents_opus`, `parts_agents`, `credits_agents_estimes`, `credits_reserve_juge`, `credits_estimes`,
  `credits_repli_estimes`, `execution_de_reference` (les champs `credits_par_appel`, `appels_max`,
  `credits_marcus_estimes`, `credits_repli_par_appel` disparaissent, frontend adapté). **Refus explicites**
  (`ConsentementOpusConfigError` → 503) : le WBS routé sur le modèle à opt-in (les parts l'excluent, aucune mesure du
  WBS sur Opus) ; deux modèles à opt-in différents pour un même palier.
- Texte de l'écran `gl22-v3-20261214` (serveur et frontend) : « Sur votre abonnement, Sophie, Olivia, Emma et Marcus
  peuvent être servis par Opus … au prix de 8 384 crédits au plus pour cette exécution (Sophie 110, Olivia 1 076, …,
  dont 1 322 crédits réservés à la relecture du SDS par le juge de qualité …). Ce montant reprend la consommation mesurée
  sur un SDS réel de 76 cas d'usage ; un projet plus grand peut le dépasser. C'est un plafond … » ; bouton de refus
  « Refuser — Sophie, Olivia, Emma et Marcus utiliseront Sonnet ». Page de cadrage : agents servis au lieu de « 7 appels ».
- `studio_consentement` (carte du fil) : elle divisait le montant présenté par `APPELS_MARCUS_MAX` pour estimer « un
  appel » et proposer 2 appels de supplément. Heuristique **conservée** sous une constante locale `PARTS_PAR_APPEL = 7`
  (comportement inchangé hors mission) — ouvert, §3.
- `tests/test_packs_2_estimation_opus.py` : **6 rouges, 1 vert** sur la base (le Free, déjà sans consentement)
  → **7 verts** : Team (4 agents, parts = jetons × tarif), Pro (Marcus seul : contrôle négatif du routage), Free, **cas de
  la 199** (≥ 6 479 servis, chaque part à 16 crédits près de la demande mesurée, pas de marge ajoutée, l'ancien montant ne
  couvrait pas Marcus seul), repli sur les mêmes jetons, WBS sur Opus refusé, version v3.
- Tests mis à jour (assertions de l'ancienne formule, que la décision de Sam remplace) :
  `test_bareme_4_reserve_juge.py` (2), `test_vague2_c_gl22_consentement_opus.py` (1) ; 32 verts sur ces deux fichiers.
  Les 3 tests de lancement du second ont échoué au premier passage parce que la version du texte du frontend était
  encore v2 (vérification croisée serveur ↔ frontend) ; verts après la mise à jour du frontend.
- Frontend `opusConsent.test.ts` : 6 rouges puis **12 verts** (agents nommés FR/EN, parts, contrôle négatif Pro sans
  Sophie/Olivia/Emma, plus de « appels au plus », réserve du juge). `tsc --noEmit` propre ; contrôle négatif : réintroduire
  `estimation.appels_max` dans la page de cadrage → `TS2339`.

---

## 3. Rubrique d'Elena en section 11 (§3 de la fiche) — commit `f4979d9`

- `collect_test_strategy` rend `behaviours_not_in_design` : **`None` si le livrable ne la porte pas** (Elena d'avant la
  rubrique), liste vide si Elena déclare qu'il n'y a rien ; un élément texte devient `{behaviour: texte}`.
- `test_strategy.html.j2` : sous-section **11.7 « Comportements hors conception »** — phrase d'introduction et tableau
  UC ID / Comportement / Critère / Raison (échappé, `etext`) ; liste vide → « Aucun comportement demandé par les cas
  d'usage n'est absent de la conception. », sans tableau ; rubrique absente → **rien** (on n'affirme pas « rien hors
  conception » pour un SDS d'avant). Entrée 11.7 du sommaire sous la même condition. Catalogue FR complété (rendu
  strict) ; en-tête « UC ID » (neutre, comme 11.2) au lieu de « UC », que le contrôle des textes en dur refusait.
- Tests `tests/test_packs_3_rubrique_elena.py` : **9 rouges, 1 vert** (le contrôle négatif « absente → rien », déjà
  vrai) → **10 verts** ; tests du gabarit i18n, Arvelle 9, Elena (76 au total) verts.
- **Rendu hors ligne de la 199** (exécuté, `tools/build_sds.py`, lecture seule) : pas de 11.7 — **aucun livrable d'Elena
  en base ne porte la rubrique** (51 livrables `qa_qa_specifications`, ids 233 à 1268 : aucun ne la contient, exécuté) ; avec une rubrique injectée,
  11.7 et son entrée de sommaire apparaissent en français.

---

## 4. Ce qui ne s'est pas confirmé, et constats

- « Sur la 199, 6 479 crédits consommés contre 2 688 proposés » : **exact pour l'Opus servi**, mais la demande Opus de la
  199 était **7 074** : 2 lots d'Emma sont partis sur Sonnet au plafond. Même chose, plus marquée, sur 196 et 198.
- « 5 suppléments acceptés dans le fil » sur la 199 (rapport barème §3) : **6** dans `opus_consent_complements` (exécuté) ;
  5 sur la 198.
- Compte 19 (smoke) : solde ≠ journal **avant** ce lot (§1.4). Non corrigé.

## 5. Ouvert

- **Formule Opus** : forfaitaire faute d'information au consentement (−31 % sur la 198, +284 % sur la 182 en Team) ;
  proposition en deux temps au §2.3, à trancher par Sam. Calibrée sur une seule exécution (la 199) ; à recaler sur les
  prochains SDS (le script `mesure_opus.py` le fait en une commande) — en particulier un SDS **Pro réel** (Sophie, Olivia,
  Emma sur Sonnet), jamais mesuré sous le routage actuel.
- **Carte du fil** (`studio_consentement`) : « crédits d'un appel » = montant présenté hors juge / 7 (heuristique
  historique gardée). Avec le nouveau montant Team, un supplément proposé vaut 2 × ⌊7 062 / 7⌋ = 2 016 crédits.
- **TVA** : les prix sont HT ; la session ne calcule pas la TVA (`automatic_tax` non activé) — voir §7, à décider
  (Stripe Tax ou taux de TVA sur le prix).
- **Dette des inclus** : un règlement qui dépasse tout (inclus et packs) laisse `used_credits > included_credits` ; un
  pack acheté ensuite ne rembourse pas cette dette (elle s'efface à la remise du mois). Comportement d'avant conservé.
- `overage_credits` reste en base (toujours 0), lu par l'affichage historique ; les packs ne l'utilisent pas.
- Remboursement **partiel** : règle proportionnelle choisie seul (§6).
- Achat d'un pack pendant une réservation en cours : la réservation garde son imputation d'origine ; seul le règlement
  réimpute. Sans conséquence sur les montants (testé : journal cohérent).

## 6. Décisions prises seul (à confirmer par Sam)

1. **Identifiants des packs** : `1500`, `5000`, `20000` (route `/api/billing/packs/1500/checkout`).
2. **« Abonnement actif »** = un abonnement Stripe `active` ou `trialing`. Un impayé en grâce, un abonnement résilié, ou
   un palier posé à la main sans abonnement (compte admin) ne peuvent pas acheter.
3. **Résiliation** : les packs ne sont ni repris ni remboursés ; un compte repassé en Free les garde **gelés** (le Free
   vit sur son plafond du jour) jusqu'à leur expiration ; ils redeviennent utilisables en cas de réabonnement avant
   l'expiration.
4. **Remboursement partiel** : retrait proportionnel au montant remboursé, plafonné au non consommé ; litige : tout le
   restant dès l'ouverture (pas de réattribution si le litige est gagné : à traiter à la main).
5. **Pas de code promo** sur les packs (le montant HT est vérifié au webhook). **Facture Stripe** activée
   (`invoice_creation`).
6. **Date d'achat** = horodatage de l'événement Stripe (paiement confirmé) ; expiration = même jour + 12 mois (29/02 →
   28/02).
7. **Bloc d'achat dans la page Tarifs** (seul écran de facturation existant pour un compte connecté), caché au Free.
8. **Estimation Opus** calée sur la 199 (pas sur le maximum des cinq exécutions).

## 7. Ce que Sam doit créer dans Stripe

En mode test d'abord, puis en production (aucun appel Stripe dans cette session) :

1. **Trois produits** « Pack 1 500 crédits », « Pack 5 000 crédits », « Pack 20 000 crédits ».
2. **Un prix ponctuel** (`type=one_time`, pas récurrent) par produit, en **EUR** : 10,00 €, 30,00 €, 110,00 €.
   Le webhook compare `amount_subtotal` à **1 000 / 3 000 / 11 000 centimes** : le prix doit être **HT**
   (`tax_behavior=exclusive` si Stripe Tax est utilisé). Si Sam veut la TVA calculée par Stripe, activer Stripe Tax et me
   demander d'ajouter `automatic_tax={"enabled": True}` à la session (non fait : non vérifiable sans Stripe).
3. **Variables d'environnement** (backend) : `STRIPE_PRICE_ID_PACK_1500`, `STRIPE_PRICE_ID_PACK_5000`,
   `STRIPE_PRICE_ID_PACK_20000` = identifiants `price_…`. Tant qu'une variable manque, le pack est affiché indisponible.
4. **Événements du webhook** à ajouter à l'endpoint `/api/billing/webhook` (en plus de ceux des abonnements) :
   `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `charge.refunded`,
   `charge.dispute.created`.
5. Vérifier dans les réglages Stripe que la **facture** des paiements ponctuels est envoyée au client (Checkout
   `invoice_creation` activé côté code).

## 8. Clause CGV proposée (à faire valider par Sam ; les CGV publiées ne sont pas modifiées)

> **Article X — Packs de crédits complémentaires**
>
> **X.1 Objet.** Le Client titulaire d'un abonnement Pro ou Team en cours peut acheter des packs de crédits
> complémentaires, qui s'ajoutent aux crédits inclus dans son abonnement. Les packs ne sont pas proposés aux comptes
> gratuits (Free).
>
> **X.2 Prix.** Les packs sont proposés aux prix suivants, exprimés hors taxes : 1 500 crédits pour 10 € HT ; 5 000
> crédits pour 30 € HT ; 20 000 crédits pour 110 € HT. La TVA applicable au jour de l'achat s'ajoute à ces prix. Le prix
> est payable en une fois, à la commande, par les moyens de paiement proposés par notre prestataire de paiement.
>
> **X.3 Validité.** Les crédits d'un pack sont utilisables pendant douze (12) mois à compter de la date d'achat. À
> l'expiration de ce délai, les crédits non utilisés sont perdus, sans remboursement ni report.
>
> **X.4 Ordre de consommation.** Les crédits inclus dans l'abonnement pour la période en cours sont consommés en
> premier. Les crédits des packs ne sont consommés qu'une fois ces crédits inclus épuisés, en commençant par le pack dont
> la date d'expiration est la plus proche. Le renouvellement mensuel des crédits inclus n'affecte pas les crédits des
> packs.
>
> **X.5 Non-remboursement.** Les crédits consommés ne sont ni remboursables ni échangeables. Sous réserve du droit de
> rétractation lorsqu'il est applicable, un pack acheté n'est pas remboursable. En cas de remboursement accordé ou de
> contestation du paiement, les crédits non encore consommés du pack concerné sont retirés du compte.
>
> **X.6 Résiliation de l'abonnement.** La résiliation de l'abonnement n'entraîne ni le remboursement ni la perte
> immédiate des packs. Les crédits restants sont conservés jusqu'à leur date d'expiration mais ne peuvent être utilisés
> qu'avec un abonnement Pro ou Team actif ; ils redeviennent utilisables si le Client souscrit à nouveau avant leur
> expiration.
>
> **X.7 Facture.** Chaque achat de pack donne lieu à une facture, transmise par voie électronique à l'adresse du compte.

Points à vérifier avec un juriste : le **droit de rétractation** (contenu numérique fourni immédiatement : renonciation
expresse à recueillir au paiement si le Client est un consommateur ; la plateforme vise des professionnels) ; la
mention des crédits comme **prestation de service** prépayée (pas de monnaie électronique) ; la TVA selon le pays du
Client.

## 9. Non fait, et pourquoi

- **Aucun produit ni prix Stripe créé**, aucune session réelle : interdit par la fiche (§7 pour Sam).
- **Consentement en deux temps** (§2.3) : non implémenté — il change l'expérience du parcours ; proposition seulement.
- Écart du compte 19 : non corrigé (antérieur, hors périmètre ; écriture de données hors migration).
- Pas d'écran « compte / facturation » dédié créé : le bloc va dans la page Tarifs existante.
- Pas de test de bout en bout navigateur du bloc d'achat (logique testée sous node, `tsc` et `vite build` propres).
- TVA non calculée par la session (décision de Sam attendue, §7).
