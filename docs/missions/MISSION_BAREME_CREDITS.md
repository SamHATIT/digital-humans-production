# Mission — Barème des crédits aligné sur le coût réel, et packs de recharge (14/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-bareme`, branche `credits/bareme-aligne-20261214`, partie du studio `ui/interface-adaptative` à `530009e`. Le studio contient déjà les correctifs Arvelle, fusionnés le 14/12, dont le juge de qualité passé par le routeur et débité. Une autre mission travaille en parallèle sur la branche `correctifs/elena-wbs-agentforce-20261214` (Elena, WBS) : ne touche pas à `elena_decoupe.py`, `wbs_decoupe.py`, ni aux prompts d'Elena et du WBS. Skill **dh-discipline-de-preuve** obligatoire. Lis d'abord `docs/missions/RAPPORT_CORRECTIFS_SDS_ARVELLE.md` (point 1) et le protocole du 08/12 (§ « Ce qu'on sait déjà » ci-dessous).

## 0. Décisions de Sam (14/12, 14 h 18 ; proposition de Claude de 11 h acceptée)
- **Règle : 1 crédit = 0,002 $ de coût Anthropic, quel que soit le modèle.** Le cache et la réflexion sont comptés comme Anthropic les facture (réflexion = sortie).
- Barème pour 1 000 jetons :

  | Modèle | Entrée | Sortie | Lecture du cache | Écriture du cache 5 min / 1 h |
  |---|---|---|---|---|
  | Sonnet 5.5 (2 $ / 10 $ le million) | 1 | 5 | 0,05 | 1,25 / 2 |
  | Opus 5.5 (4 $ / 20 $ le million) | 2 | 10 | 0,1 | 2,5 / 4 |
  | Modèles locaux du Spark (nemotron-bolt, inkling2-mini, etc.) | 0,2 | 1 | — | — |

- Les lignes Haiku et les anciens modèles sont **désactivées**. Pas de Haiku dans les paliers (décision antérieure).
- Les paliers ne changent pas : Free 300 crédits par jour (modèles locaux), Pro 15 000 par mois, Team 100 000 par mois.
- **Juge de qualité et consentement Opus (décision de Sam, 14h19)** : la part du juge est **réservée dans le montant Opus proposé au client**, pour qu'il juge toujours avec Opus sans faire tomber les autres appels au plafond.
- **Packs de recharge, prix HT, Pro et Team seulement (pas le Free)** : 1 500 crédits à 10 €, 5 000 à 30 €, 20 000 à 110 €.

## 1. Ce qu'on sait déjà (protocole du 08/12, mesuré)
- Aujourd'hui, `model_pricing` porte Opus à 5 / 25 et Sonnet à 1 / 5 : Opus y est compté 2,5 fois plus cher par dollar.
- `credit_transactions` a `cache_read_tokens` et `cache_creation_tokens`, mais **une seule colonne d'écriture** : 5 min et 1 h ne sont pas distingués.
- Le correctif B du 11/12 a mis les lectures de cache au prix de la grille dans le **coût interne** du routeur. Le débit des crédits les compte peut-être encore autrement : vérifie.
- Remise à zéro mensuelle : `last_reset_at` = 26/04/2026 sur les comptes `admin@samhatit.com` (production et studio). La remise ne semble pas passer.
- Exécution 185 : le grand livre compte 5 213 crédits Sonnet au total, alors que les seuls appels du BUILD en font 6 660 recalculés depuis `llm_interactions`. Soit des appels non débités, soit des doublons.
- Base de travail : **`dh_ui_correctifs`** (copie de `dh_ui_db` du 14/12 ; `backend/.env` y pointera). Tests sur la base de test hermétique : `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`.

## 2. Travail, dans l'ordre
1. **Inventaire, avant toute modification.** Liste tous les endroits où un crédit est calculé ou débité, et où un tarif est lu : `model_pricing`, `credit_service`, routeur, réservations, consentement Opus, affichage du compteur, estimations (GL-22), concierge. Dis lesquels lisent `model_pricing` et lesquels ont leurs propres constantes.
2. **Barème** : migration Alembic qui pose les valeurs du §0 et désactive les lignes Haiku et anciens modèles. Avant de désactiver, vérifie l'effet d'une ligne inactive sur les exécutions historiques (lecture d'historique, recalculs). Un modèle inconnu ou inactif doit être **refusé explicitement**, sans repli silencieux.
3. **Cache et réflexion dans le débit** : lecture et écriture du cache débitées selon le barème, par modèle. Si l'écriture 5 min et 1 h n'est pas distinguable, distingue-la (le routeur reçoit `cache_creation` détaillé de l'API) et enregistre les deux. Réflexion débitée comme sortie.
4. **Test de garde** : un test qui échoue si un modèle actif de `model_pricing` (et du débit du cache) s'écarte de la règle « 1 crédit = 0,002 $ ». Les tarifs publics sont écrits dans le test, avec leur source. Les modèles locaux sont l'exception déclarée.
5. **Rapprochement** : chaque appel de `llm_interactions` doit avoir une charge dans `credit_transactions`, une seule. Mesure-le sur les exécutions récentes (185, 196, 198, 199) de `dh_ui_correctifs`. Explique l'écart de la 185 ; corrige si c'est un défaut du code.
6. **Remise mensuelle des soldes** : trouve pourquoi `last_reset_at` reste au 26/04 (tâche absente, non planifiée, en échec ?), test rouge, correctif.
7. **Recalcul hors ligne** des crédits des SDS 182, 185, 196, 198 et 199 avec l'ancien barème et le nouveau (depuis les jetons enregistrés). Tableau dans le rapport ; la 199 doit tomber autour de 500 × son coût en dollars.
8. **Réserve du juge dans le montant Opus** : l'estimation proposée au consentement (GL-22) inclut le coût estimé du juge, au nouveau barème. Le juge consomme sur cette réserve ; les autres appels Opus ne l'entament pas. Si la réserve ne suffit pas, le repli Sonnet reste annoncé, comme aujourd'hui. Fais un test rouge sur le cas de la 199 (2 309 crédits restants avant le juge), et un contrôle négatif.
9. **Packs de recharge** : inventaire de ce qui existe (produits Stripe, routes, achat de crédits, tables). S'il existe un mécanisme, pose le catalogue du §0 en configuration (Stripe reste en mode test ; aucun produit créé dans le Stripe réel). S'il n'existe pas, décris ce qu'il faudrait construire (routes, webhook, idempotence, écriture du crédit, CGV) **sans le construire**.

## 3. Preuves et rapport
- Tests rouges puis verts, contrôles négatifs, suite complète avant et après (référence mesurée d'abord : 4 échecs connus, plus un test instable noté par la mission précédente).
- Rapport `docs/missions/RAPPORT_BAREME_CREDITS.md` : fait (avec preuve), constats infirmés, ouvert, non fait et pourquoi. Ajoute **ce qui change pour un client** : crédits d'un SDS avant et après, et ce que couvrent les paliers.
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG.

## 4. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative`, ni à `/root/workspace/wt-correctifs-sds`, ni à `/root/workspace/wt-suite-sds`, ni à `/root/workspace/dh-atelier`, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/`.
- Bases : seule `dh_ui_correctifs` est écrite (migration comprise). `dh_ui_db` en lecture seule ; `digital_humans_db`, `dh_atelier_db` et `dh_ui_parallele` interdites.
- **Aucun appel Anthropic, aucun appel au Spark**, aucune écriture Salesforce, aucune action dans Stripe hors mode test, aucune exécution SDS ou BUILD, aucune unité redémarrée.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
