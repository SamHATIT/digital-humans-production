# Rapport — TVA par Stripe Tax sur les abonnements et les packs (15/12/2026)

Session Claude Code autonome, worktree `/root/workspace/wt-stripe-tax`, branche `credits/stripe-tax-20261215`
(base `70eca33` = `e3b47a8` + la fiche de mission). Skill dh-discipline-de-preuve appliquée. **Rien n'est poussé ni
fusionné.** Aucun appel Stripe (sessions Checkout et lecture des prix remplacées par des faux, événements signés avec
un secret factice), aucun appel Anthropic, aucun appel au Spark, aucune unité redémarrée. Bases : aucune ouverte hors
la base de test hermétique (`TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`).
Lu dans `/root/workspace/dh-ui-env/` : seulement `stripe_packs_test_20261215.txt` (fichier des prix).

Périmètre de la session parallèle (`credits/consentement-deux-temps-20261215`) : non touché — ni le consentement
Opus, ni `customer.subscription.*` dans le webhook, ni `credit_service`. Un seul fichier commun possible :
`tests/test_packs_1_recharge.py`, où trois lignes sont ajoutées au faux Checkout (§1.6).

Convention : **exécuté** = commande lancée et sortie constatée ; **lu** = lu dans le code ou la documentation, non
exécuté ; **je suppose** = ni l'un ni l'autre.

Commits : `2cd3b82` (tests rouges), `70c65f3` (correctif), `0217fff`, `5e93275`, `3ff8277` (rapport, CHANGELOG), puis la section 0.

---

## 0. Suite complète : référence mesurée et suite après

Commande (exécutée, sans `-x`, dans deux copies détachées propres, `/tmp/stax/ref` puis `/tmp/stax/apres`) :
`TEST_DATABASE_URL=$(cat …/test_db_url) DH_ENV_FILE=.env.test python -m pytest tests/ -q -p no:cacheprovider`.
Sorties résumées : `preuves-stripe-tax/suite_reference_70eca33.txt`, `suite_apres_3ff8277.txt`.

| Mesure | Code | Résultat |
|---|---|---|
| Référence (08:18 → 08:59) | `70eca33` (code de `e3b47a8`) | `4 failed, 2297 passed, 57 skipped, 7 xfailed` |
| Après (09:38 → 10:13) | `3ff8277` (code de `70c65f3`) | `4 failed, 2312 passed, 57 skipped, 7 xfailed` |

- Échecs **identiques** (exécuté : `diff` des lignes `FAILED`, vide) : `test_f1_5_chat_ancre.py::test_interrupteur_active_meme_ancrage[sophie|marcus]`,
  `test_vauclerc_b_extraits_experts.py::test_entrees_d_elena_inchangees[57|95]` — les quatre échecs connus, sans lien
  avec Stripe.
- +15 passés = les 15 cas de `tests/test_stripe_tax_1_tva.py` (2 abonnement, 3 packs, 1 setup, 5 garde, 4 webhook).
- Sessions parallèles : la suite de référence de l'autre session (`/tmp/consent/ref`) puis sa suite « après »
  (`/tmp/consent/apres`) tournaient ; chacune des miennes a été lancée **après la fin** de la sienne (attente sur son
  PID), et a tourné seule parmi les suites complètes. Des passages ciblés de l'autre session ont pu coïncider ; aucun
  échec parasite constaté (mêmes 4 échecs).

---

## 1. Fait

### 1.1 Inventaire des sessions Stripe (lu)

| Session | Emplacement | Facture ? | Changement |
|---|---|---|---|
| Abonnement Pro / Team, `mode="subscription"` | `stripe_service.create_checkout_session` (route `POST /api/billing/checkout`) | oui | paramètres TVA + garde |
| Carte du Free, `mode="setup"` | `stripe_service.preparer_inscription_free` | **non** (recueille une carte sans débit) | **aucun**, volontairement |
| Pack de crédits, `mode="payment"` | `packs_credits_service.creer_session_achat` (route `POST /api/billing/packs/{pack}/checkout`) | oui (+ facture `invoice_creation`) | paramètres TVA + garde |
| Portail client | `stripe_service.create_portal_session` (`stripe.billing_portal.Session.create`) | ne crée pas de session de paiement | aucun : la bibliothèque n'a pas de paramètre fiscal sur la session de portail ; voir §2.2 |

Recherche exécutée : `grep -rn "checkout.Session.create\|billing_portal" backend --include=*.py` → ces quatre appels
seulement (trois `checkout.Session.create`, un `billing_portal.Session.create`).

### 1.2 Paramètres de TVA (exécuté)

`stripe_service.parametres_tva(customer_id)` rend, pour toute session payante :
`automatic_tax={"enabled": True}`, `tax_id_collection={"enabled": True}`, `billing_address_collection="required"`,
et `customer_update={"address": "auto", "name": "auto"}` quand un client Stripe est passé. Les deux sessions payantes
passent **toujours** un client (`get_or_create_customer` le crée au besoin avant la session) : `customer_update` est
donc toujours présent. La docstring de la bibliothèque dit de `customer_update` : « Can only be provided when
`customer` is provided » (lu, `stripe/params/checkout/_session_create_params.py`, `stripe==15.1.0`).

Tests : `test_abonnement_session_avec_tva[pro|team]`, `test_pack_session_avec_tva[1500|5000|20000]` — les quatre
clés comparées à l'égalité. Contrôle négatif : `test_session_setup_du_free_inchangee` — l'ensemble des clés de la
session `setup` est exactement `{customer, mode, success_url, cancel_url, metadata}`, et aucun prix n'est lu.

### 1.3 Montants du webhook des packs (lu dans la bibliothèque, puis exécuté)

Lu dans `stripe/checkout/_session.py` (`stripe==15.1.0`, celle du venv) :
- `amount_subtotal` : « Total of all items before discounts or taxes are applied. »
- `amount_total` : « Total of all items after discounts and taxes are applied. »
- `total_details.amount_tax` : « This is the sum of all the tax amounts. »

Donc, avec un prix `exclusive`, `amount_subtotal` reste le HT et le contrôle existant (`amount_subtotal` = prix HT du
catalogue) reste juste : il n'a pas été modifié. **Je suppose**, sans l'avoir lu dans la bibliothèque (sa docstring
ne distingue pas `inclusive` / `exclusive`), qu'avec un prix `inclusive` le sous-total contient déjà la taxe et que
`amount_total` = `amount_subtotal`.

Ajouté à `crediter_session` : si `amount_total` ≠ HT du catalogue + `total_details.amount_tax`, la session n'est pas
créditée et l'événement part en réconciliation (`montant TTC … ≠ HT … + taxe …`). Ça couvre le prix `inclusive`
(hypothèse ci-dessus) et une remise imprévue (pas de code promo sur les packs). Taxe absente = 0 : les événements
antérieurs, sans `total_details`, passent comme avant (vérifié par les tests des packs existants, verts).

`total_details` arrive au gestionnaire sous forme de `dict` (exécuté : `stripe.Webhook.construct_event` sur un
événement signé, puis `to_dict()` → `type(o["total_details"])` = `dict`), donc `.get` y est sûr — la même conversion
que BILL-04 ; les tests postent de toute façon sur la vraie route signée.

Trace de la taxe : **pas de colonne libre** sur `achats_credits` (lu, `app/models/pack_credits.py`) et pas de
migration. La taxe et le TTC sont écrits dans la note de la transaction `topup`
(`pack 1500 : 1500 crédits, 10.00 € HT, TVA 2.00 €, TTC 12.00 €, valable jusqu'au …`) et dans le journal
(`Pack … crédité … HT 1000, TVA 200 centimes`).

Tests : HT + TVA séparée → crédité, note vérifiée (`test_pack_ht_plus_tva_credite_et_tva_tracee`) ; autoliquidation,
taxe 0 → crédité ; HT faux (1 200 + 240) → refusé, comme avant ; total incohérent (HT 1 000, taxe 167, total 1 000)
→ refusé, note « TTC ».

### 1.4 Facture des packs et `automatic_tax` (lu seulement)

Lu dans la bibliothèque : `automatic_tax` — « Settings for automatic tax lookup for this session and resulting
payments, invoices, and subscriptions » ; `invoice_creation` — « Generate a post-purchase Invoice for one-time
payments. » La bibliothèque ne signale aucune incompatibilité entre les deux et la description d'`automatic_tax`
couvre explicitement les factures qui résultent de la session. **Non vérifié par exécution** (aucun appel Stripe
permis) : la création réelle d'une session `payment` avec les deux paramètres reste à faire en mode test (§3).

### 1.5 Garde des prix `inclusive` (exécuté)

`stripe_service.controler_prix_pour_tva(price_id)`, appelée juste avant chaque création de session payante :
- lit le prix une fois par processus (`stripe.Price.retrieve`), au premier checkout qui l'utilise — aucun appel au
  démarrage, aucun appel dans les tests (faux) ;
- si `tax_behavior == "inclusive"` : `logger.error("TVA : le prix Stripe … est `inclusive` alors que Stripe Tax est
  demandé …")` **à chaque checkout** (le résultat est en cache, l'erreur ne l'est pas) ;
- si la lecture échoue : erreur « contrôle du prix … impossible », non mise en cache, nouvel essai au checkout suivant ;
- `exclusive` et `unspecified` (défaut du compte `exclusive`) : rien.

**Décision (prise seul, à valider)** : la garde **ne bloque pas** le checkout. La fiche demande de journaliser en
erreur ; bloquer couperait la vente d'un abonnement pour une erreur de configuration côté Stripe, alors que le
dommage est une TVA prise sur notre marge (le client paie le prix affiché), pas une surfacturation du client. Le
webhook des packs, lui, refuse de créditer une session TTC incohérente (§1.3) ; le webhook des abonnements
(`customer.subscription.*`) n'a pas été touché (périmètre de l'autre session).

Tests : erreur sur prix `inclusive` (abonnement Team et pack 5000) ; contrôle négatif `unspecified` / `exclusive` ;
une seule lecture pour deux checkouts mais deux erreurs ; lecture en panne → deux erreurs, deux lectures, deux
sessions créées.

### 1.6 Tests rouges puis verts (exécuté)

- Rouge, au commit `2cd3b82` : `tests/test_stripe_tax_1_tva.py` → **12 failed, 3 passed**. Les 3 verts sont les
  contrôles négatifs attendus (setup du Free, autoliquidation, HT faux refusé). Raisons des échecs (assertions, pas
  d'erreur d'import) : `AssertionError: ('automatic_tax', None)` ×5, `assert None == {'enabled': True}` ×5, aucune
  erreur journalisée, note sans TVA, session TTC incohérente créditée. Sortie : `preuves-stripe-tax/01_rouge.txt`.
- Vert, au commit `70c65f3` : `test_stripe_tax_1_tva.py`, `test_packs_1_recharge.py`,
  `test_vague1_b_bill04_stripe_robuste.py`, `test_bareme_3_remise_mensuelle.py` → **75 passed**
  (`preuves-stripe-tax/02_vert.txt`).
- `tests/test_packs_1_recharge.py` : le faux Checkout fournit aussi un faux `stripe.Price.retrieve`. Sans lui, la
  garde aurait tenté un appel réel (bloqué par la garde réseau de `tests/hermetic.py`, puis journalisé en erreur) :
  le faux évite toute tentative. Aucun autre test n'appelle les deux fonctions de création de session (recherche
  exécutée : `grep -rn "billing/checkout\|create_checkout_session\|creer_session_achat\|packs/.*/checkout" tests`).

---

## 2. Ouvert

### 2.1 Abonnements existants
Les abonnements créés avant ce correctif n'ont pas `automatic_tax` : Stripe continuera de les facturer sans TVA à
chaque renouvellement. En mode test, sans importance ; en production il n'y en a pas encore (je suppose : non
vérifié, aucune lecture Stripe permise). S'il y en avait, il faudrait les modifier (`automatic_tax` sur
l'abonnement) — non fait.

### 2.2 Portail client
Le portail permet de changer de formule : il utilise les prix listés dans **sa configuration** (tableau de bord
Stripe, Settings → Billing → Customer Portal), pas les variables d'environnement. Si cette configuration propose
encore l'ancien prix Team `inclusive`, un changement de formule par le portail le réutilisera, et la garde ne le
verra pas (elle ne s'exécute qu'au Checkout). À vérifier dans le tableau de bord — non fait (aucun appel Stripe).

### 2.3 Ancien prix Team et webhook
Quand `STRIPE_PRICE_ID_TEAM` portera le nouveau prix, un événement sur un abonnement de l'**ancien** prix Team
(`PRICE_ID_TO_TIER` ne le connaît plus) retombe sur le palier déjà enregistré de la ligne `stripe_subscriptions`
s'il existe, sinon part en réconciliation « price_id inconnu » (lu, `_appliquer_abonnement`). Non modifié :
`customer.subscription.*` est le périmètre de l'autre session.

### 2.4 Remboursements de packs
`retirer_sur_remboursement` calcule la part retirée par `amount_refunded / amount` de la charge, deux montants TTC :
le ratio reste juste avec la TVA (lu, non testé avec taxe).

### 2.5 Affichage
Les prix affichés restent HT (décision de Sam). La page Tarifs ne mentionne pas « HT » ni « TVA en sus » — non
vérifié ici, non modifié (hors périmètre de la fiche).

---

## 3. Au passage en production

1. **Stripe Tax en mode réel** : l'activer, déclarer le siège (Paris), l'immatriculation FR `standard`, le
   comportement par défaut `exclusive` et le code fiscal `txcd_10103001` (comme en test, fiche §0).
2. **Prix réels en `exclusive`** : Pro 79 €, Team 1 490 €, packs 10 / 30 / 110 €. Un `tax_behavior` ne se change
   plus une fois fixé (docstring de `Price.tax_behavior`, lue) : créer de nouveaux prix si un prix existant est
   `inclusive`. La garde de §1.5 le signalera en erreur au premier checkout sinon.
3. **Variables d'environnement** : `STRIPE_PRICE_ID_PRO`, `STRIPE_PRICE_ID_TEAM` (nouveau prix `exclusive` ; en test
   son identifiant est dans `dh-ui-env/stripe_packs_test_20261215.txt`), `STRIPE_PRICE_ID_PACK_1500/5000/20000`.
   Les identifiants de prix étant lus à l'import de `stripe_service` (Pro, Team), un redémarrage du backend est
   nécessaire après les avoir posés.
4. **Webhook** : les événements déjà gérés doivent être abonnés sur l'endpoint réel —
   `customer.subscription.created/updated/deleted`, `invoice.payment_succeeded`, `invoice.payment_failed`,
   `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `charge.refunded`,
   `charge.dispute.created` (liste lue dans `stripe_service._dispatcher`). Aucun nouvel événement n'est requis par la
   TVA.
5. **Portail client** : vérifier que sa configuration ne propose que les prix `exclusive` (§2.2).
6. **Clients particuliers d'autres pays de l'UE (OSS)** : au-delà de 10 000 € de ventes à distance B2C intra-UE par
   an, la TVA du pays du client est due (règle européenne citée de mémoire, à confirmer par le comptable) ; il faut soit s'inscrire au guichet unique OSS (et ajouter l'immatriculation
   correspondante dans Stripe Tax pour que la TVA du pays du client soit calculée), soit restreindre la vente aux
   professionnels (rendre le numéro de TVA obligatoire, `tax_id_collection.required="if_supported"`, disponible dans
   la bibliothèque, lu). **Décision de Sam à prendre** ; sans elle, Stripe Tax applique ce que permettent les
   immatriculations déclarées (seulement FR à ce jour) — je suppose, d'après le fonctionnement de Stripe Tax, non
   vérifié.
7. **Essai réel en mode test avant production** : une session d'abonnement et une de pack, avec adresse FR, adresse
   UE + numéro de TVA (autoliquidation), et adresse hors UE ; vérifier le total, la facture du pack, et que le
   webhook crédite le pack (taxe tracée dans la note).

---

## 4. Non fait, et pourquoi

- **Contrôle au démarrage** : écarté au profit du premier checkout — un contrôle au démarrage ferait un appel Stripe
  à chaque démarrage du backend et des workers, et rien dans les tests ; au premier checkout, l'appel n'a lieu que
  quand le prix sert.
- **Blocage du checkout sur prix `inclusive`** : non fait, décision au §1.5.
- **Colonne de taxe sur `achats_credits`** : pas de migration (fiche : seulement si indispensable) ; la taxe est dans
  la note de transaction et le journal.
- **Webhook des abonnements** (contrôle de la taxe sur les factures d'abonnement) : non fait, périmètre de l'autre
  session (`customer.subscription.*`) et hors fiche.
- **Aucun essai contre Stripe**, même en mode test : interdit par la fiche.
