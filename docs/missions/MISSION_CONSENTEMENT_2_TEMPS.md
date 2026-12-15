# Mission — Consentement Opus en deux temps, et packs perdus à la résiliation (15/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-consentement`, branche `credits/consentement-deux-temps-20261215`, partie du studio `ui/interface-adaptative` à `e3b47a8`. Le studio contient les packs (migration 035 appliquée à `dh_ui_db` le 15/12) et l'estimation Opus par agent. Skill **dh-discipline-de-preuve** obligatoire. Lis d'abord `docs/missions/RAPPORT_PACKS_ESTIMATION.md` en entier, surtout §2.1-§2.4 (mesures, formule, proposition en deux temps), §5 et §6.

## 0. Décisions de Sam (15/12, 8 h 19)
1. **Le consentement Opus se fait en deux temps** (proposition du §2.3) :
   - **au lancement**, le client consent pour Sophie et Olivia (part fixe mesurée), avec l'accord de principe pour la suite ;
   - **après Olivia**, quand le nombre d'UC est connu, le reste lui est proposé dans le fil : environ 95 crédits par UC pour Emma et Marcus, plus la réserve du juge. La forme est celle de la carte de supplément qui existe déjà.

   **L'ordre du parcours ne change pas.**
2. **À la résiliation de l'abonnement, les packs sont perdus.** Les crédits non utilisés des packs sont retirés quand la résiliation **prend effet** (fin de la période payée, événement Stripe `customer.subscription.deleted`, ou passage au Free), sans remboursement. Cela remplace le « gel » choisi seul par la mission précédente (§6.3).
3. Confirmé : pas de code promo sur les packs ; une facture Stripe par achat ; « abonnement actif » = `active` ou `trialing` ; remboursement partiel proportionnel.
4. Les CGV publiées ont été mises à jour le 15/12 (article 5) : elles disent « Lorsque la résiliation de l'abonnement prend effet, les crédits des packs non encore utilisés sont perdus, sans remboursement. » Le code doit faire exactement cela. Ne touche pas au site.

## 1. Consentement en deux temps
1. **Lis le code avant de concevoir.** Lis le consentement au lancement (`consentement_opus_service`, routes `/execute/opus-estimate` et `/execute`), la carte de supplément et la pause Opus (`studio_consentement`, `pause_opus`, `opus_consent_complements`), et `verifier_pour_appel`, réserve du juge comprise. Dis ce qui sert tel quel.
2. **Premier temps** : montant proposé = parts de Sophie et Olivia selon le routage du palier (mesurées, en jetons, au barème courant). Texte clair : la suite sera proposée après la rédaction des UC. Si le palier ne sert ni Sophie ni Olivia par Opus (Pro : Marcus seul), le premier temps vaut 0, et le client accepte seulement le principe. Dis comment c'est présenté.
3. **Second temps, après Olivia** :
   - le nombre d'UC est connu : calcule `crédits par UC × UC`, pour les agents servis par Opus parmi Emma et Marcus, plus la réserve du juge ;
   - présente-le dans le fil avec la carte existante, avant que le premier appel Opus d'Emma ou de Marcus ne parte ;
   - mesure la constante par UC sur `dh_ui_correctifs` par agent, avec le script de la mission précédente (`preuves-packs/mesure_opus.py`), plutôt que reprendre 95 sans vérifier ;
   - refus : les agents concernés passent sur Sonnet, annoncé, comme aujourd'hui ;
   - sans réponse : le comportement de pause existant s'applique (attente, rappel, repli) ;
   - **aucun appel Opus d'Emma ou de Marcus avant ce second accord.**
4. Montrer l'erreur sur les exécutions mesurées (182, 185, 196, 198, 199), comme le §2.3 : jamais sous la demande, sur-estimation la plus faible possible.
5. **Compatibilité** : une exécution lancée avec un consentement de l'ancienne forme se poursuit comme avant. Les versions de texte changent (`gl22-v4-…`), serveur et frontend.
6. Tests rouges puis verts. À couvrir :
   - le premier temps en Team et en Pro ;
   - le second temps calculé sur le nombre d'UC ;
   - aucun appel Opus d'Emma ou de Marcus avant l'accord, avec un faux routeur qui compte les appels ;
   - le refus, qui fait passer Emma et Marcus sur Sonnet, annoncé ;
   - la pause sans réponse ;
   - un consentement ancien qui continue ;
   - le cas de la 199.

## 2. Packs perdus à la résiliation
1. Quand l'abonnement prend fin (`customer.subscription.deleted`, ou abonnement qui passe en `canceled` ou au Free par le chemin existant), retire les crédits restants des packs valides du compte :
   - `credits_retires`, `retire_le`, `motif_retrait = 'resiliation'` ;
   - une ligne `topup_retrait` au grand livre ;
   - sous le verrou du solde ;
   - idempotent si l'événement est rejoué.
2. Une réservation en cours au moment du retrait suit la règle déjà en place pour un remboursement : sa part prise sur un pack rejoint les retirés au règlement ou à la libération.
3. Un réabonnement ne rend rien. Retire le chemin « gelé » de l'affichage et de la consommation s'il ne sert plus. Pas de branche morte.
4. Tests rouges puis verts, avec un contrôle négatif : une résiliation **programmée** (`cancel_at_period_end`), qui n'a pas encore pris effet, ne retire rien. Rejeu idempotent. `verify_ledger` cohérent.

## 3. Preuves et rapport
- Tests rouges puis verts, contrôles négatifs, et la suite complète avant et après, en mesurant d'abord la référence. Le frontend aussi : tests node, `tsc`, `vite build`, sans modifier le `node_modules` du studio.
- Migration seulement si nécessaire, appliquée à `dh_ui_correctifs` seulement, après sauvegarde.
- Rapport `docs/missions/RAPPORT_CONSENTEMENT_DEUX_TEMPS.md` : fait (avec preuve), constats infirmés, ouvert, non fait et pourquoi, **ce que voit le client à chaque temps** (textes FR), et **ce qu'il faudra regarder au prochain test de bout en bout**.
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG.

## 4. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative` (le studio), ni aux autres worktrees, ni à `/root/workspace/dh-atelier`, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/`, ni au site public.
- Bases : seule `dh_ui_correctifs` est écrite. `dh_ui_db` en lecture seule ; les autres bases sont interdites.
- **Aucun appel Anthropic, aucun appel au Spark, aucun appel Stripe**, aucune écriture Salesforce, aucune exécution SDS ou BUILD, aucune unité redémarrée.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
