# Mission — TVA par Stripe Tax sur les abonnements et les packs (15/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-stripe-tax`, branche `credits/stripe-tax-20261215`, partie du studio `ui/interface-adaptative` à `e3b47a8`. Skill **dh-discipline-de-preuve** obligatoire. Petite mission, ciblée.

Une autre mission travaille en parallèle sur la branche `credits/consentement-deux-temps-20261215` : consentement Opus, et retrait des packs à la résiliation dans le webhook `customer.subscription.deleted`. **Ne touche pas** au consentement Opus, ni au traitement de `customer.subscription.*` dans le webhook, ni à `credit_service`.

## 0. Décisions de Sam (15/12, 8 h 35) et état de Stripe
- **La TVA est calculée par Stripe Tax**, selon le pays du client. Les prix affichés restent HT (Pro 79 €, Team 1 490 €, packs 10 / 30 / 110 €).
- **Mode test, configuré par Claude le 15/12** (ne refais rien côté Stripe) :
  - Stripe Tax actif, avec un comportement par défaut `exclusive` et le code fiscal `txcd_10103001` (SaaS à usage professionnel) ;
  - siège social à Paris ; immatriculation FR `standard` active ;
  - prix des packs créés en `exclusive` ;
  - **nouveau prix Team mensuel 1 490 € `exclusive`**, car l'ancien était `inclusive`, ce qui aurait fait payer 1 490 € TTC. Son identifiant est dans `/root/workspace/dh-ui-env/stripe_packs_test_20261215.txt`. Il sera posé dans l'environnement au déploiement ;
  - le prix Pro est `unspecified` : le défaut `exclusive` s'applique.

## 1. Travail
1. **Lis le code avant de modifier.** Lis toutes les créations de session Checkout et de portail : abonnement (`stripe_service.create_checkout_session`), carte du Free (`mode="setup"`), packs (`packs_credits_service` ou équivalent), portail client. Liste-les dans le rapport.
2. **Abonnements et packs** :
   - `automatic_tax={"enabled": True}` ;
   - `tax_id_collection={"enabled": True}`, pour que le client professionnel saisisse son numéro de TVA (autoliquidation intra-UE gérée par Stripe) ;
   - `billing_address_collection="required"` ;
   - quand un client Stripe existe déjà : `customer_update={"address": "auto", "name": "auto"}`.

   La session du Free en mode `setup` ne facture rien : ne change rien, et dis-le.
3. **Contrôle du webhook des packs** : il compare `amount_subtotal` au prix HT du catalogue. Vérifie, en lisant la documentation de l'objet Checkout Session dans la version de la bibliothèque `stripe` du venv, que `amount_subtotal` reste hors taxe avec une taxe `exclusive`, et que `amount_total` inclut la taxe. Adapte si besoin, et trace aussi le montant de taxe (`total_details.amount_tax`) dans l'achat s'il existe une colonne libre, sinon dans les métadonnées ou le journal. **Pas de migration**, sauf si elle est indispensable.
4. **Facture des packs** : `invoice_creation` est déjà activé. Vérifie qu'il est compatible avec `automatic_tax` (lu dans la documentation de la bibliothèque).
5. **Garde explicite** : si Stripe Tax est demandé alors qu'un prix configuré est `inclusive` (comme l'ancien prix Team), il faut le dire, pas facturer un TTC en silence. Ajoute un contrôle au démarrage, ou au premier checkout, qui **journalise en erreur** un prix `inclusive` utilisé avec `automatic_tax` (la lecture du prix demande un appel Stripe, donc pas de contrôle dans les tests réels). Si c'est trop intrusif, décris-le à la place, sans l'implémenter.
6. **Tests rouges puis verts**, avec un Stripe factice : paramètres de chaque session (abonnement Pro et Team, packs), session `setup` inchangée (contrôle négatif), webhook des packs avec un montant HT et une taxe séparée (crédit accordé), montant HT faux (refusé, comme avant).

## 2. Preuves et rapport
- Tests rouges puis verts, contrôles négatifs, et la suite complète avant et après, en mesurant d'abord la référence.
- Rapport `docs/missions/RAPPORT_STRIPE_TAX.md` : fait (avec preuve), ouvert, non fait et pourquoi, et **ce qu'il faudra faire au passage en production** :
  - activer Stripe Tax en mode réel, avec le siège et l'immatriculation ;
  - créer les prix réels en `exclusive` ;
  - poser les variables d'environnement ;
  - ajouter les événements au webhook ;
  - régler la question OSS pour les clients particuliers d'autres pays de l'UE.
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG.

## 3. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni au studio (`/root/workspace/wt-ui-adaptative`), ni aux autres worktrees, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/` (lecture du fichier des prix permise), ni au site.
- Bases : aucune écriture. `dh_ui_correctifs` et `dh_ui_db` en lecture seule. Tests sur la base de test hermétique.
- **Aucun appel Stripe, aucun appel Anthropic, aucun appel au Spark**, aucune unité redémarrée.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
