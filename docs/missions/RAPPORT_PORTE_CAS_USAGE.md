# Rapport — porte « Revue des cas d'usage » après Olivia, coût estimé et élagage (20/12/2026)

Branche `feature/porte-cas-usage-20261220`, partie de `b56a100` (fiche de mission). **Rien n'est poussé ni fusionné.**
Session autonome, sans humain pour répondre : les décisions prises seul sont listées au § « Décisions ». Aucun appel
Anthropic, Stripe ou Salesforce ; aucun appel au Spark ; aucune unité redémarrée ; aucune exécution SDS ou BUILD.
`dh_ui_db` lue seulement (`default_transaction_read_only=on`). Aucun identifiant déchiffré.

## ⚠️ En tête : une migration (038), à appliquer au studio AVANT d'y déployer le code

- `backend/alembic/versions/038_porte_cas_usage.py` (down_revision `037_revue_atelier`) :
  1. valeur `WAITING_USE_CASE_VALIDATION` du type `executionstatus` (`ADD VALUE IF NOT EXISTS`, hors transaction) ;
  2. colonne `executions.revue_cas_usage` (JSONB, nullable).
- Appliquée à **`dh_ui_correctifs` seulement**, le 20/12 à 15:53 UTC, après sauvegarde
  `/root/workspace/backups/dh_ui_correctifs-avant-038-20261220-1552.dump` (46 740 211 octets, 57 `TABLE DATA`).
  Commande (authentification *peer* de l'utilisateur `postgres` sur le socket local, aucun mot de passe lu) :
  `sudo -u postgres env HOME=/tmp DH_ENV_FILE=.env.test DATABASE_URL=postgresql://postgres@/dh_ui_correctifs?host=/var/run/postgresql <venv>/python3 -m alembic upgrade 038_porte_cas_usage`
  → `Running upgrade 037_revue_atelier -> 038_porte_cas_usage` ; `alembic current` → `038_porte_cas_usage (head)` ;
  colonne `revue_cas_usage|jsonb` présente ; valeur d'enum présente. Aller-retour `downgrade 037` (colonne retirée,
  0 ligne non nulle avant) puis `upgrade 038` : exécuté, colonne revenue.
- `dh_ui_db` (studio) est toujours en `037_revue_atelier` (lu à 15:53 UTC). Le modèle `Execution` déclare la colonne :
  **déployer le code avant la migration casse toutes les requêtes sur `executions`**.

## Commits

| Commit | Contenu |
|---|---|
| `70b5a3c` | Porte `after_use_cases` après Olivia, active par défaut ; statut, état, migration 038 ; lecteurs filtrés |
| `c093aa6` | Revue : retirer / rétablir / commenter, fusion rédigée par Olivia, propositions du chat, coût estimé de la suite |
| `f0abb13` | Routes ; « Valider les cas d'usage » = décision de la porte (`/resume`) ; second temps à la porte ; chat d'Olivia ; `agents_bascule` |
| `0bb0f2d` | Frontend : écran de la porte, atelier « cas » en mode décision, carte de proposition, carte de bascule nommée |
| `454e9d2` | Erreur de la formule mesurée ; la note de l'écran dit que l'estimation est prudente |
| `22b8b4f` | Tests : cache du palier par exécution vidé à chaque base de test recréée (défaut trouvé par la suite complète) |
| (ce commit) | Rapport, CHANGELOG |

## Lu d'abord (§1) — ce qui sert tel quel

- **Porte BR** (`after_br_extraction`, `WAITING_BR_VALIDATION`) : modèle suivi pour le statut, l'exclusion des zombies,
  `pending_validation`, la décision tracée dans `validation_history` (`ValidationGateService.enregistrer_decision`,
  qui reçoit désormais des `details`).
- **Porte d'architecture** (`after_architecture`, `revue_atelier`, migration 037) : modèle suivi pour la colonne JSONB
  d'état de revue et pour l'atelier en mode décision.
- **Reprise** : `CHECKPOINT_TO_RESUME_POINT['phase2_ba'] = 'phase2_5'` sert tel quel : après validation, la reprise
  part à Emma (`resume_from="phase2_5"`) ; le checkpoint d'Olivia est déjà écrit quand la porte se pose.
- **UC** : stockage en base d'abord (`deliverable_items`, `ba`, `use_case`). Un seul lecteur côté orchestrateur,
  `_get_use_cases` (Emma digest et couverture, Marcus, `common_context` d'Elena par lots, WBS, SDS, reprise
  d'architecture) ; `_get_use_case_count` et `consentement_opus_service.compter_uc` comptent. **Filtrer ces trois
  points suffit** pour que les lecteurs ne voient que les UC retenus (prouvé par mutation, ci-dessous).
- **Consentement en deux temps** : `JETONS_PAR_UC`, `part_second_temps`, `proposer_second_temps`, `reserve_juge`,
  `lire_complements`, `annoncer_repli`, table `opus_consent_complements` (objet `second_temps`) servent tels quels ;
  la porte enregistre la réponse dans cette même table, avec sa propre version de texte.
- **Propositions** (`propositions_cr.py`, marqueur `]]>dh:`) : mécanisme repris, avec deux formats ajoutés
  (`proposition_uc`, `decision_uc`).
- **Routeur** : `generate_llm_response(agent_type="ba", tache="revue_uc")` ; facturé au grand livre comme tout appel ;
  consentement appliqué (`_appliquer_consentement_opus`).

## Fait (avec preuve exécutée)

### §0.1 Porte après Olivia — fait
- Statut `WAITING_USE_CASE_VALIDATION`, état `waiting_use_case_validation` (transitions depuis `sds_phase2_complete`
  et `queued`, vers `sds_phase2_5_running`, `queued`, `failed`, `cancelled`) ; `DEFAULT_VALIDATION_GATES["after_use_cases"]=True`.
- Posée après Olivia, reposée sur toute reprise tant qu'elle n'est pas franchie ; une exécution d'avant la porte
  (aucune revue ouverte) continue comme avant.
- Preuve : `tests/test_porte_uc_1_arret.py` **rouge** (8 échecs : `KeyError after_use_cases`, statut absent, Emma
  appelée) puis **vert** (8 passés) : arrêt après Olivia, aucun appel d'Emma ni de Marcus avant la décision (faux
  routeur qui compte), reprise après redémarrage pendant la porte, exécution ancienne sans porte inchangée.
- La porte existe sans Opus en jeu : sans consentement accepté, `choix_suite` = `repli` et le coût est en crédits
  Sonnet (`test_controle_negatif_sans_consentement_pas_de_second_temps`).

### §0.2 Coût estimé en tête — fait ; erreur mesurée (voir « Formule »)
- Phrase servie par le serveur, recalculée à chaque geste (chaque route renvoie l'état complet).
- Preuve : `test_retirer_baisse_le_cout_du_bon_montant` — calcul attendu fait **dans le test** (Decimal, hors
  application) : 1 604 crédits pour 6 UC, 1 448 pour 5, 1 291 pour 4 ; la part du juge ne bouge pas.

### §0.3 Gestes — fait
- Retirer (sans IA, gratuit, immédiat), Rétablir (un retrait seulement), Commenter (≤ 2 000 caractères), Fusionner
  avec… (≥ 2 cas ; Olivia rédige ; montré avant application ; accepter/refuser ; une seule fusion en attente).
- Chat d'Olivia pendant la porte : proposition structurée (retraits, fusions rédigées, gain en crédits) ; seule
  l'acceptation change la liste ; une décision par proposition (409 la seconde fois) ; un message ordinaire ne
  propose rien et ne modifie rien.
- Preuves : `test_porte_uc_2_revue.py` (11 passés) et `test_porte_uc_3_routes.py` (11 passés) : fusion acceptée,
  sources tracées, **un** appel `ba/revue_uc` facturé (vrai routeur, transport factice) ; fusion refusée → rien ;
  proposition acceptée → la liste change ; refusée → rien ; message ordinaire → rien.

### §0.4 Garde-fous — fait
- Identifiants stables : un cas retiré est marqué, jamais renuméroté ; un cas fusionné est une nouvelle ligne
  numérotée à la suite dans l'exigence de sa première source (ex. `UC-001-04`), avec `fusion_de` et `parent_brs`.
- Exigence sans UC retenu : signalée (`brs_sans_cas`) ; la validation exige une **confirmation explicite**
  (`confirmer_brs_sans_cas: true`, tracée dans la décision).
- Journal des gestes dans `executions.revue_cas_usage.journal`, rattaché à l'exécution ; l'état survit à une nouvelle
  session (`test_l_etat_survit_a_une_nouvelle_session`).
- Lecteurs : `_get_use_cases`, `_get_use_case_count`, `compter_uc` filtrent les ids exclus. **Mutations** : filtre ôté
  de `compter_uc` → le test échoue (`assert 6 == 5`) ; filtre ôté de `_get_use_cases` → le test échoue ; fichiers
  restaurés (`git checkout`).

### §0.5 Carte de bascule Sonnet — fait ; ce qui arrive au juge
- `lire_consommation` sert `agents_bascule` : agents servis par le modèle du consentement qui n'ont pas fini (d'après
  le checkpoint), plus le juge s'il juge avec ce modèle ; Emma, Marcus et le juge retirés si le second temps a déjà
  été refusé. Une liste illisible est dite (`agents_bascule_indisponible`), jamais devinée.
- La carte dit : « Si vous passez sur Sonnet : Olivia, puis Emma, Marcus et le juge de qualité passeront sur Sonnet. »
- **Le juge** : après une bascule choisie à la carte, `verifier_pour_appel` rend `(False, "bascule_client")` — il
  **juge sur Sonnet** (exécuté : `test_carte_de_bascule_nomme_les_agents_et_le_juge_bascule`). Le second temps
  n'est alors plus proposé (`second_temps_a_la_porte` → None), conforme au constat de la 202.
- Preuve frontend : harnais Chromium, contrôle « carte de bascule » (texte exact ci-dessus).

### §0.6 « Valider les cas d'usage » = la porte ; atelier « cas » en mode décision — fait
- Le bouton envoie `POST /resume` `{action: "approve_use_cases", …}` ; il n'écrit plus au chat d'Olivia (contrôle
  Chromium : aucun `POST …/chat`).
- `modeAtelier(document, {architecture, casUsage})` : chaque document a sa porte ; « cas » en décision pendant la
  porte des UC, en remarques hors porte ; « conception » inchangé. `atelierRevue.test.ts` mis à jour (l'ancienne
  assertion `modeAtelier('cas', true) === 'remarque'` portait sur la porte d'architecture : elle est gardée comme
  contrôle négatif, `{architecture: true, casUsage: false}` → `remarque`).
- Second temps intégré à la porte (§0.1) : un seul arrêt ; montant calculé sur la liste finale ; refus → « Emma,
  Marcus et le juge de qualité passent sur {modèle} », annoncé (`test_second_temps_refuse_sonnet_annonce_en_nommant_les_agents`) ;
  montant périmé (la liste a bougé) → 409 `second_temps_perime`.

### §0.7 Parcours par étape — porte laissée ouverte
- Rien de construit. L'état de la revue (`revue_cas_usage`) et la décision tracée (UC initiaux, retenus, exigences
  confirmées) suffisent à livrer « BR + UC retenus » à cette porte ; un arrêt définitif à la porte n'est qu'une
  autre action de `/resume` (aujourd'hui refusée : seule `approve_use_cases` est admise).

### Frontend — fait
- `node --test --experimental-strip-types tests/*.test.ts` : **196 passés, 0 échec** (référence `b56a100`, worktree
  détaché `/tmp/porteuc/ref` : 187/187). `tests/porteCasUsage.test.ts` **rouge** (module absent) puis vert (9 tests).
- `npx tsc -b` : sans erreur. `npx vite build` : construit.
- Harnais Chromium `frontend/tests/harness/chk_porte_cas.mjs` (vues `revue_cas`, `atelier_cas`, `bascule` ; serveur
  simulé par Playwright) : **23 contrôles OK**, journal `docs/missions/preuves-porte-uc/chk_porte_cas_20261220.log`,
  captures `chk_porte_cas_ouverte.png`, `chk_porte_cas_revue.png`, `chk_porte_cas_atelier.png`. Contrôle négatif :
  confirmation des BR sans UC ôtée de `corpsValidation` → le script échoue (code 1, attente du refus « BR-003 »
  expirée) ; fichier restauré.
- Commande : `npx vite build --config vite.config.ts --base ./ --outDir dist-harness --emptyOutDir tests/harness`,
  `python3 -m http.server 8199 --bind 127.0.0.1` dans `tests/harness/dist-harness/`, puis
  `CHROMIUM_PATH=/root/.cache/ms-playwright/chromium-1243/chrome-linux64/chrome node chk_porte_cas.mjs`.

### Suite backend complète
- **Avant** (`b56a100`, worktree détaché `/tmp/porteuc/ref`, `node_modules` installés) : `2 failed, 2592 passed,
  29 skipped, 7 xfailed` en 27 min 39 ; les 2 échecs sont les connus `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57]` et `[95]`.
- **Après** : voir § « Suite après » en fin de rapport.

## Formule du coût de la suite, ses sources et son erreur

**X(N) = Emma(N) + Marcus(N) + Juge + WBS(N) + Elena(N) + Autres experts(N)** (`backend/app/services/estimation_suite.py`)

- Emma(N), Marcus(N) : constantes par UC du consentement en deux temps (`JETONS_PAR_UC` : Emma réf. 198 / 95 UC,
  Marcus réf. 196 / 57 UC, au plus fort ratio demande/UC des exécutions 182–199), au tarif du modèle qui les servira
  (Opus si accepté ou encore à décider, le repli sinon). Sur Opus, Emma + Marcus + juge = le montant du second temps.
- Juge : `credits_estimes_appel` (même formule que la réserve du juge : 32 000 jetons de sortie), au modèle servi ;
  0 si la porte de qualité est coupée.
- WBS(N), Elena(N), Autres experts(N) : jetons mesurés sur le grand livre de la **201** (65 UC), `× N / 65` arrondi
  au supérieur, au tarif du modèle que le routage sert à chacun (Sonnet aujourd'hui). Mesure :
  `docs/missions/preuves-porte-uc/mesure_suite_par_uc.py` → `mesure_suite_par_uc_20261220.json`.

Mesures (grand livre `credit_transactions`, `dh_ui_db` en lecture seule, 20/12) :

| Exéc. | UC | Emma | Marcus | Juge | WBS | Elena | Autres | Suite réelle |
|---|---|---|---|---|---|---|---|---|
| 200 (dernière passe) | 67 | 922 (Opus) | 2 734 (Opus) | 751 | 2 102 | 3 952 | 973 | **11 434** |
| 201 | 65 | 1 091 (Opus) | 2 479 (Opus) | 814 | 2 109 | 3 855 | 994 | **11 342** |
| 202 (en cours) | 82 | 216 (Sonnet, 1 appel sur 2) | — | — | 437 (2 appels sur ~14) | — | — | non comparable |

La 200 a aussi payé une passe abandonnée (reprise au WBS du 16/12) : 5 798 crédits, hors suite normale.

**Erreur** (`docs/missions/preuves-porte-uc/erreur_formule.py` : la vraie fonction `estimer`, tarifs lus dans
`dh_ui_db.model_pricing` — Opus 2 / 10 / 0,1 / 2,5 / 4, Sonnet 1 / 5 / 0,05 / 1,25 / 2 crédits pour 1 000 jetons en
entrée / sortie / lecture du cache / écriture 5 min / écriture 1 h —, modèles réellement servis ; résultat
`erreur_formule_20261220.json`) :

| Exéc. | X(N) prédit | Réel | Écart | Emma | Marcus | Juge | WBS | Elena | Autres |
|---|---|---|---|---|---|---|---|---|---|
| 200 | 15 110 | 11 434 | **+32,1 %** | +150,2 % | +58,2 % | +76,0 % | +2,4 % | +0,6 % | +5,5 % |
| 201 | 14 697 | 11 342 | **+29,6 %** | +105,1 % | +69,2 % | +62,4 % | −0,9 % | +0,1 % | +0,2 % |
| 202 | 13 486 (Sonnet) | — | non mesurable | — | — | — | — | — | — |

Lecture : tout l'excès vient d'Emma, Marcus et du juge, comptés au **montant maximal** du consentement, comme la fiche
le demande (§0.2) et pour que la ligne d'en-tête et le second temps parlent du même montant. Les parts mesurées par UC
sont justes à ±6 % sur la 200, seule exécution hors étalon (la 201 sert d'étalon : son écart y est nul par
construction). Deux exécutions de 65 et 67 UC ne permettent pas de séparer une part fixe d'une part par UC pour les
« autres experts ». L'écran le dit (texte « Estimation prudente… », ci-dessous).

Erreur dans la mesure elle-même, à noter : `mesure_suite_par_uc.py` classe tout appel `architect` non Opus en
« wbs ». Sur la 202, après la bascule, Marcus (conception) est servi par Sonnet : ses appels y seraient comptés en
WBS. Sans effet sur 200 et 201 (Marcus sur Opus) ; à corriger avant de mesurer la 202 terminée.

## Textes FR exacts vus par le client

**En tête de l'écran (écran d'Olivia et atelier)**
- « REVUE DES CAS D’USAGE » (titre, capitales par style ; texte : « Revue des cas d’usage »)
- « {N} cas d’usage → environ {X} crédits pour la suite (Emma, Marcus, Elena, juge) » — sans « , juge » si la part
  du juge est nulle ; estimation indisponible : « {N} cas d’usage → coût de la suite indisponible : {motif} »
- Second temps à décider : « Avec Sonnet pour Emma, Marcus et le juge : environ {Y} crédits. »
- « Estimation prudente : Emma, Marcus et le juge sont comptés au montant maximal du consentement, le reste d’après
  les exécutions mesurées. Sur nos exécutions de référence, la suite a coûté environ 30 % de moins. Seuls les appels
  réellement faits sont facturés. »
- « Olivia a rédigé les cas d’usage. Emma, Marcus et la suite ne partent qu’après votre validation : retirez,
  fusionnez ou commentez les cas, le coût de la suite est recalculé à chaque geste. »
- « {n} retenus sur les {m} rédigés par Olivia. »

**Fusion en attente** : « Olivia propose ce cas fusionné. Rien n’est appliqué avant votre réponse. » ; « Remplace :
{UC} + {UC} » ; boutons « Accepter la fusion », « Refuser », « Voir une source ».

**Exigences sans cas** : « Ces exigences n’ont plus aucun cas d’usage retenu : la suite ne les analysera pas. » ;
case « Je confirme : continuer sans cas d’usage pour ces exigences. »

**Second temps à la porte** : titre « La suite sur Opus ou sur Sonnet » ; « Pour les {N} cas d’usage retenus : Emma
et Marcus sur Opus, {A} crédits au plus (Emma {e}, Marcus {m}), et {J} crédits réservés à la relecture du SDS par le
juge de qualité. Total : {T} crédits. Sinon, Emma, Marcus et le juge de qualité passent sur Sonnet, sans supplément
Opus. » ; choix « Suite sur Opus ({T} crédits) », « Suite sur Sonnet » ; illisible : « Second temps Opus illisible :
{motif} ».

**Boutons** : « Valider les cas d’usage », « Revoir les cas un par un ».

**Refus avant envoi ou du serveur (409)** :
- « Une fusion rédigée par Olivia attend votre réponse : acceptez-la ou refusez-la d’abord. »
- « Aucun cas d’usage retenu : la suite n’aurait rien à analyser. »
- « {k} exigence(s) n’ont plus aucun cas d’usage retenu : {BR, …}. Cochez la confirmation pour continuer sans elles. »
  (serveur : « Des exigences n’ont plus aucun cas d’usage retenu : confirmez pour continuer sans elles. »)
- « Choisissez la suite sur Opus ou sur Sonnet avant de valider. »
- « Le montant a changé depuis l’affichage (la liste a bougé) : relisez-le, puis validez à nouveau. »

**Atelier « cas » en mode décision**
- Bandeau : « Revue des cas d’usage : vos gestes modifient la liste que lira la suite. « Retirer » est immédiat et
  gratuit ; « Fusionner avec… » demande à Olivia de rédiger le cas fusionné, que vous acceptez ou refusez ;
  « Commenter » laisse une remarque qu’Olivia lira si elle reprend ce cas. »
- Conversation : « Pour une demande large (« regroupe tous les cas de facturation »), écrivez-moi : je réponds par
  une proposition que vous acceptez ou refusez. Mon message seul ne change pas la liste. »
- Boutons de ligne : « Retirer », « Fusionner avec… », « Commenter », « Rétablir », « Détail ».
- États : « retenu », « retiré », « fusionné → {UC} » ; compte « {a} retenus · {b} retirés · {c} fusionnés ».
- Fusion : case « à fusionner » ; « {n} cas choisis pour la fusion. Cochez les autres cas à fusionner, puis demandez
  la fusion à Olivia. » ; champ « Consigne pour Olivia (facultative) » ; « Demander la fusion à Olivia » (pendant
  l'appel : « Olivia rédige… ») ; « Annuler la sélection ».
- Commentaire : « Votre commentaire sur {UC} (Olivia le lira si elle reprend ce cas) : » ; « Enregistrer »,
  « Annuler » ; vide : « Écrivez votre commentaire avant de l’enregistrer. »

**Proposition d'Olivia dans le fil** : « Proposition d’Olivia sur la liste des cas d’usage » ; « Retirer · {UC}
{titre} — {motif} » ; « Fusionner · {UC} + {UC} → « {titre} » » ; « {avant} → {après} cas d’usage : environ {g}
crédits de moins pour la suite. » ; « Écarté : … » ; boutons « Accepter la proposition », « Refuser » ; après :
« Acceptée : la liste a changé. » / « Refusée : la liste n’a pas changé. » ; indisponible : « Proposition sur les cas
d'usage indisponible : {motif}. »

**Carte de bascule (premier temps)** : « Si vous passez sur Sonnet : Olivia, puis Emma, Marcus et le juge de qualité
passeront sur Sonnet. » (un seul agent : « Emma passera sur Sonnet. » ; aucun : « Aucun agent restant n’est servi
par Opus : rien ne change. » ; illisible : « Les agents qui passeraient sur Sonnet ne peuvent pas être lus : {motif}. »)

**Après la porte** (écran d'Olivia) : « Cas d’usage validés : Emma a la main. {n} retenus sur {m}. »

**Annonce du refus du second temps** (fil, marque du repli) : « Second temps refusé à la revue des cas d'usage :
Emma, Marcus et le juge de qualité passent sur {modèle}. »

Les textes anglais sont dans `frontend/src/studio/logique/revueCas.ts` (`TEXTES_PORTE`) et dans les composants.

## Décisions prises seul

1. **Exigence sans UC** : confirmation explicite (case à cocher, tracée), pas de blocage absolu — un client peut
   vouloir écarter une exigence.
2. **Rétablir** : seulement un cas retiré ; un cas fondu ne se rétablit pas (il faudrait défaire la fusion, ce qui
   n'est pas demandé).
3. **Une porte par exécution** : après l'approbation, pas de nouvelle porte même si Olivia refait ses UC.
4. **Portée** : la porte s'applique à toute exécution où Olivia rédige avec le nouveau code ; une exécution déjà au-delà
   d'Olivia (la 202) ne s'arrête pas.
5. **Second temps** : décidé à la porte quand elle est active ; si la porte est coupée pour un projet, l'ancien
   mécanisme (pause du second temps) reste.
6. **Chat pendant la revue** : pas de détection de demande de changement (CR) — il n'y a pas encore de SDS à changer.
7. **Formule** : constantes du consentement gardées pour Emma, Marcus et le juge (fiche §0.2, même montant que le
   second temps), malgré +30 % mesuré ; la note de l'écran le dit. À trancher par Sam (§ « Ouvert »).
8. **Hors porte, l'atelier « cas »** montre seulement les cas retenus (les lecteurs ne voient que ceux-là).

## Infirmé

- « Le juge reste sur Opus après une bascule de la carte » : faux, il juge sur Sonnet (`bascule_client`).
- « La formule de coût est juste à quelques pour cent » : faux pour le total (+30 %) ; juste pour les parts mesurées
  par UC (±6 % sur la 200).

## Ouvert

- **+30 % sur le total** : l'en-tête dit « environ » un montant proche d'une borne haute. Option : afficher Emma et
  Marcus au ratio moyen mesuré (200/201) et garder les constantes pour le seul montant du consentement — décision de Sam.
- **Texte générique du routeur** (`llm_router_service.py:1778`) : « Marcus et les agents concernes sont servis par… »
  est inexact quand c'est Olivia qui bascule (sans accent, aussi). Non modifié : hors du périmètre de la carte.
- **Mesure de la 202** : à refaire une fois terminée, avec le classement « Marcus Sonnet ≠ WBS » corrigé.
- **Fusion de cas de plusieurs exigences** : le cas fusionné porte toutes les exigences de ses sources
  (`parent_brs`, compté par `brs_sans_cas`) ; l'atelier le range sous la première (`parent_br`). Comment Emma, Marcus
  et le WBS lisent `parent_brs` : non vérifié (lu `_get_use_cases`, pas exécuté avec un cas fusionné multi-exigences).

## Non fait, et pourquoi

- **Page de suivi historique** (`ExecutionMonitoringPage`, route encore servie) : n'affiche pas la porte des UC
  (aucune action possible depuis cette page). Le studio est l'écran du parcours ; à décider si la page historique doit
  suivre.
- **Arrêt définitif à la porte** (parcours par étape, §0.7) : non construit, comme demandé.
- **Migration sur `dh_ui_db`** : interdite par la fiche ; à faire au déploiement.

## Procédure de déploiement au studio

1. Sauvegarde : `sudo -u postgres pg_dump -Fc -d dh_ui_db > /root/workspace/backups/dh_ui_db-avant-038-$(date -u +%Y%m%d-%H%M).dump`.
2. Attendre qu'aucune exécution ne soit entre Olivia et Emma (sinon elle continuerait sans porte : sans danger, mais
   sans revue).
3. Migration **avant le code** : `alembic upgrade 038_porte_cas_usage` sur `dh_ui_db` (même commande que ci-dessus,
   base `dh_ui_db`), puis vérifier `alembic current`, la colonne et la valeur d'enum.
4. Fusionner la branche dans `ui/interface-adaptative`, redémarrer le backend **et** le worker ARQ (l'orchestrateur
   y tourne : lu dans `execution_routes.py`, `enfiler_execution` → `execute_sds_task`), construire le frontend.
5. Contrôle : `GET /api/pm-orchestrator/execute/{id}/revue-cas-usage` sur une exécution ancienne → `revue_ouverte:
   false`, `porte_ouverte: false`.
6. Retour arrière : `alembic downgrade 037_revue_atelier` (retire la colonne ; la valeur d'enum reste) puis code
   précédent ; la sauvegarde du point 1 en dernier recours.

## À regarder au prochain bout en bout

- L'exécution s'arrête après Olivia sur « Revue des cas d'usage » ; Emma ne part qu'après « Valider ».
- L'écran de la porte vit dans l'écran du livrable `ba_use_cases` du fil : ce livrable est enregistré avant la pose
  de la porte (lu : `pm_orchestrator_service_v2.py` l. 1287 puis 1338 ; non exécuté dans le studio).
- Le coût en tête : noter N et X affichés, puis comparer à la suite réellement facturée (attendu : ~30 % de moins
  avec Opus accepté).
- « Fusionner avec… » : un appel `ba/revue_uc` au grand livre, modèle d'Olivia selon le consentement ; qualité du cas
  fusionné rédigé ; numéro attribué.
- Chat d'Olivia pendant la porte : une demande large donne une carte ; un message ordinaire n'en donne pas.
- Second temps proposé à la porte (consentement en deux temps accepté) : montant sur la liste finale ; choix Sonnet →
  annonce nommant Emma, Marcus et le juge.
- Carte de bascule pendant Olivia : texte « Olivia, puis Emma, Marcus et le juge de qualité passeront sur Sonnet. »
- Après validation : Emma, Marcus, Elena et le SDS ne citent aucun UC retiré ; le SDS cite les cas fusionnés.

## Suite après

Commande (dans `backend/` du worktree, seule suite en cours) :
`TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test <venv>/python3 -m pytest tests/ -q -p no:cacheprovider`.

- **Premier passage** (à `454e9d2`) : `9 failed, 2615 passed, 29 skipped, 7 xfailed` (23 min 58). Les 2 échecs connus,
  plus **7 de mes propres tests** (`test_porte_uc_2_revue` ×6, `test_porte_uc_3_routes` ×1 : `UnknownModelError:
  'nemotron'`), verts quand ils tournent seuls. Défaut des tests de la mission, pas du code livré : le palier mis en
  cache par `execution_id` (`llm_service._resolve_tier_for_execution`, `lru_cache`) survivait à la base recréée par
  `conftest` ; les identifiants réattribués héritaient du palier « free » d'un test précédent (routé vers nemotron).
  Reproduit (test temporaire qui met « free » en cache → les 7 mêmes échecs), corrigé dans `conftest.py`
  (`invalidate_tier_cache()` à côté du `reset_cache()` existant) → 23 passés ; `22b8b4f`.
- **Second passage** (à `22b8b4f`) : **`2 failed, 2622 passed, 29 skipped, 7 xfailed`** (23 min 05). Les 2 échecs
  sont les connus `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57]` et `[95]`, identiques à la
  référence. 2 622 = 2 592 (référence) + 30 tests de la mission (8 + 11 + 11).
