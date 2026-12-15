# Rapport — Consentement Opus en deux temps, et packs perdus à la résiliation (15/12/2026)

Session Claude Code autonome, worktree `/root/workspace/wt-consentement`, branche
`credits/consentement-deux-temps-20261215` (base `be4f202`, fiche de mission). Skill dh-discipline-de-preuve appliquée.
**Rien n'est poussé ni fusionné.** Aucun appel Anthropic, aucun appel au Spark, **aucun appel Stripe** (événements
signés avec un secret factice, postés sur la vraie route webhook), aucune écriture Salesforce, aucune exécution SDS
ou BUILD, aucune unité redémarrée. Site public non touché.

Bases : `dh_ui_correctifs` lue en lecture seule (`default_transaction_read_only=on`) pour la mesure, puis **écrite une
seule fois** par `alembic upgrade head` (migration 036, §1.6), après sauvegarde. `dh_ui_db` : **lue** en lecture seule
une fois (compter les achats de packs : 0 ligne). Autres bases : non touchées. Tests sur la base de test hermétique.
Frontend : `node_modules` du studio emprunté **en lecture** par un lien symbolique non suivi (`frontend/node_modules`,
ignoré par git), `vite build` écrit dans `/tmp/consent/dist`.

Convention : **exécuté** = commande lancée et sortie constatée ; **lu** = lu dans le code ou les données, non
exécuté ; **calculé** = calcul exécuté hors application.

Commits : `20606c3` (§2, packs perdus à la résiliation), `42f38d3` (§1, deux temps), `73ccde1` (textes du second
temps), puis ce rapport et le CHANGELOG. Preuves : `docs/missions/preuves-consentement/`.

---

## 0. Suite complète : référence mesurée et suite après

Commande (exécutée, sans `-x`, dans des copies détachées propres, une session à la fois) :
`TEST_DATABASE_URL=… DH_ENV_FILE=.env.test python -m pytest tests/ -q -p no:cacheprovider`.

| Mesure | Code | Résultat |
|---|---|---|
| Référence (règle 4) | `be4f202`, `/tmp/consent/ref` | **4 failed, 2297 passed**, 57 skipped, 7 xfailed (46 min 30 s) |
| Après | `73ccde1`, `/tmp/consent/apres` | **4 failed, 2320 passed**, 57 skipped, 7 xfailed (38 min 42 s) |

- Référence : les 4 échecs connus (`test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage[sophie|marcus]`,
  `test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57|95]`), identiques aux rapports précédents.
  Le chiffre du rapport précédent (2 296 passés après son lot, puis un correctif) n'est pas repris : 2 297 est mesuré.
- Pendant la référence, j'ai lancé des tests ciblés dans le worktree de travail (chaque session pytest a sa base
  propre). La suite « après » a attendu la fin d'une suite d'une **autre session** (`/tmp/stax/ref`, worktree
  `wt-stripe-tax`, PID 1472296), puis a tourné seule.
- Frontend (`node --experimental-strip-types --test tests/*.test.ts`) : **156/156 verts** ; `tsc --noEmit -p
  tsconfig.app.json` : sortie vide, code 0 ; contrôle négatif (référence à `estimation.execution_de_reference`) →
  `TS2339` ; `vite build` : code 0.

Suite « après » (`suite_apres_73ccde1.txt`) : **les 4 mêmes échecs connus**, aucun nouveau. +23 passés = 29 tests
ajoutés (10 résiliation + 19 deux temps) − 6 retirés (`test_free_ne_consomme_pas_ses_packs`, 5 de
`test_packs_2_estimation_opus`). Les tests de la pause Opus (délais courts) sont passés sans relance.

---

## 1. Consentement en deux temps (§1 de la fiche) — commits `42f38d3`, `73ccde1`

### 1.1 Ce qui existait, et ce qui sert tel quel (lu)

- **Sert tel quel** : la pause du lot E (`pause_opus.attendre_decision` : attente, relance par le fil, repli, verrou
  par exécution, annulation, marge du job ARQ) ; la carte du fil et sa route (`POST /api/studio/executions/{id}/
  consentement-complementaire`, table `opus_consent_complements`) ; `annoncer_repli` (marque `opus_repli_sonnet`) ;
  `credits_estimes_appel` (estimation d'un appel) ; `reserve_juge` (réserve du juge, mêmes 1 322 crédits au barème
  032) ; les contrôles 409 de `POST /execute` (décision requise, version du texte, montant) ; la réserve du juge dans
  `verifier_pour_appel` (les autres appels n'entament pas la réserve).
- **Adapté** : `estimer` (premier temps, l'ancienne logique de routage devient `_routage_opt_in`, partagée avec le
  second temps) ; `verifier_pour_appel` (portail du second temps ; réserve prise au second temps ; une réponse au
  second temps ne compte pas comme « bascule » de la carte) ; `lire_consommation` et `enregistrer_complement`
  (statut et réponse du second temps) ; `attendre_decision` (objet `second_temps`, textes, règle « pas de nouvelle
  pause après une pause sans réponse » par objet) ; le routeur (pause aussi sur le code `second_temps`).

### 1.2 Mesure de la constante par UC (exécuté, lecture seule)

`preuves-packs/mesure_opus.py` rejoué sur `dh_ui_correctifs` pour 182, 185, 196, 198, 199 :
`mesure_opus_20261215.json`, **identique** (`diff` vide après tri des clés) à la sortie du 14/12.

Calcul hors application (`constantes_deux_temps.py` → `constantes_deux_temps.txt`, Decimal, barème 032) :

| Agent | Demande par UC sur 182 / 185 / 196 / 198 / 199 | Retenu |
|---|---|---|
| Emma | 8,2 / 15,1 / 11,6 / **34,4** / 31,0 | jetons de la 198 rapportés à ses 95 UC (≈ 34,4 / UC) |
| Marcus | 36,7 / 46,4 / **64,5** / 58,7 / 46,4 | jetons de la 196 rapportés à ses 57 UC (≈ 64,5 / UC) |
| Sophie (fixe) | 76 / 112 / 122 / **127** / 110 crédits | jetons de la 198 → 128 |
| Olivia (fixe) | 323 / 414 / 598 / **1 269** / 1 082 crédits | jetons de la 198 → 1 275 |

- **≈ 98,9 crédits par UC** pour Emma + Marcus (Team), ≈ 64,5 pour Marcus seul (Pro). Les « environ 95 » de la
  proposition du 14/12 venaient du maximum de la **somme** Emma + Marcus par UC (93, la 198) ; la constante est prise
  **par agent** (le Pro ne sert que Marcus, et chaque agent doit être couvert seul), d'où 98,9. **Non repris sans
  vérification**, comme demandé.
- **Arrondi** : la demande mesurée est la somme des débits, chacun arrondi au crédit supérieur. Sur les jetons
  cumulés, la part passait de 2 à 9 crédits **sous** la demande (196 Marcus −3, 198 Olivia −9, Emma −2 : calculé).
  Chaque part compte donc un crédit par appel mesuré (au prorata des UC au second temps). Après : aucun écart négatif.
- Les parts sont gardées **en jetons** (tarifées par `model_pricing`) : elles suivent le barème s'il change, et
  donnent l'estimation Sonnet sans règle à part.

### 1.3 Premier temps (lancement)

`estimer` rend : `agents_premier_temps` (Sophie et Olivia servis par Opus selon le routage du palier), leurs parts,
`credits_estimes` = leur somme (**sans** la réserve du juge, qui vient au second temps), le repli Sonnet sur les mêmes
jetons ; et l'annonce du second temps : `agents_second_temps`, `credits_par_uc`, `credits_repli_par_uc`,
`reserve_juge_second_temps`. Au barème 032 (exécuté, tests) :

- **Team** : Sophie 128 + Olivia 1 275 = **1 403 crédits** maintenant ; suite ≈ 99 / UC + 1 322 pour le juge.
- **Pro** (Marcus seul sur Opus) : **0** maintenant ; le consentement reste **requis** (accord de principe), le
  client envoie `credits_opus_acceptes = 0`, le serveur l'exige égal. Suite ≈ 65 / UC + 1 322.
- Le consentement enregistré porte `deux_temps = true` (colonne de la migration 036) ; ceux d'avant gardent `false`.

Présentation : voir §4 (textes exacts). Le bouton dit « Accepter le principe — montant proposé après les cas
d'usage » en Pro, « Accepter Opus — 1 403 crédits au plus maintenant » en Team.

### 1.4 Second temps (après Olivia)

- **Quand** : au premier appel d'Emma ou de Marcus routé sur Opus. `verifier_pour_appel` rend `second_temps` pour
  `research_analyst`, `architect` (et alias), et le juge, tant que le second temps n'est pas accepté ; le routeur met
  l'appel en pause (même mécanisme que le plafond) et **aucun appel Opus d'Emma, de Marcus ni du juge ne part**.
  Olivia a fini à ce moment : la phase 2.5 (Emma) suit la porte des UC (lu, `pm_orchestrator_service_v2`). L'ordre du
  parcours ne change pas.
- **Montant** (`proposer_second_temps`) : UC = `deliverable_items` de l'exécution, `agent_id='ba'`,
  `item_type='use_case'` (ce que la mesure compte) ; pour chaque agent servi par Opus parmi Emma et Marcus, ses jetons
  de référence × UC / UC de référence ; plus la réserve du juge. Le routage est relu au moment de la proposition ; un
  autre modèle à opt-in que celui du consentement est refusé (erreur, pas de devinette).
- **Présentation** : message de Sophie dans le fil (étape `demande`, objet `second_temps`), marque `pause_consentement
  _opus` portant la proposition ; `consommation-opus` sert `second_temps.statut = 'propose'`, `supplement_propose` =
  le montant, `texte_version = gl22-v4-t2-20261215` ; la carte existante l'affiche (texte, tuiles « Cas d'usage »,
  « Juge de qualité (réservé) », « Proposé »), mêmes deux boutons.
- **Réponse** : quand le second temps est proposé, la réponse à la carte **est** la réponse au second temps : ligne
  `objet = 'second_temps'` (une seule par consentement, index unique partiel), avec la réserve du juge et le nombre
  d'UC. Un montant différent du proposé, ou une autre version du texte, est refusé (409). Avant la proposition (plafond
  du premier temps atteint par Olivia), la carte reste un supplément ordinaire.
- **Refus** : Emma, Marcus et le juge passent sur Sonnet (code `second_temps_refuse`), annoncé sur l'exécution
  (« … Emma, Marcus et le juge de qualité sont servis par claude-sonnet-5-5. Motif : … »). Sophie et Olivia gardent le
  premier temps (testé).
- **Sans réponse** : attente, relance dans le fil, puis Sonnet, annoncé (« sans réponse du client »). L'appel suivant
  ne repropose pas. La carte **garde** la proposition : le client peut encore l'accepter pour les appels suivants.
  La règle « pas de nouvelle pause après une pause sans réponse » vaut désormais **par objet** : une pause au plafond
  restée sans réponse (Olivia) n'empêche pas de proposer le second temps.
- **Lots d'Emma en parallèle** : un seul message de demande ; un appel qui obtient le verrou après la réponse la
  reprend au lieu de reproposer (testé : une demande, trois appels servis par Opus).

### 1.5 Erreur sur les exécutions mesurées (calculé, `constantes_deux_temps.txt`)

Hors réserve du juge (identique dans toutes les formules). « Demande » = Opus servi + appels repliés sur Sonnet au
plafond, au tarif Opus.

| Exé. | UC | Routage | 1er temps | 2nd temps | Total | Demande | Écart | Formule du 14/12 (écart) |
|---|---|---|---|---|---|---|---|---|
| 182 | 32 | Team | 1 403 | 3 167 | 4 570 | 1 837 | +2 733 (+149 %) | 7 062 (+284 %) |
| 182 | 32 | Pro | 0 | 2 065 | 2 065 | 1 175 | +890 (+76 %) | 3 521 (+200 %) |
| 185 | 39 | Team | 1 403 | 3 860 | 5 263 | 2 927 | +2 336 (+80 %) | 7 062 (+141 %) |
| 185 | 39 | Pro | 0 | 2 517 | 2 517 | 1 811 | +706 (+39 %) | 3 521 (+94 %) |
| 196 | 57 | Team | 1 403 | 5 640 | 7 043 | 5 056 | +1 987 (+39 %) | 7 062 (+40 %) |
| 196 | 57 | Pro | 0 | 3 678 | 3 678 | 3 675 | +3 (+0 %) | 3 521 (**−4 %**) |
| 198 | 95 | Team | 1 403 | 9 401 | 10 804 | 10 242 | +562 (+5 %) | 7 062 (**−31 %**) |
| 198 | 95 | Pro | 0 | 6 131 | 6 131 | 5 581 | +550 (+10 %) | 3 521 (**−37 %**) |
| 199 | 76 | Team | 1 403 | 7 522 | 8 925 | 7 074 | +1 851 (+26 %) | 7 062 (−0 %) |
| 199 | 76 | Pro | 0 | 4 905 | 4 905 | 3 523 | +1 382 (+39 %) | 3 521 (−0 %) |

- **Jamais sous la demande**, ni au total ni **agent par agent** (testé sur les cinq exécutions, Team et Pro).
- Sur-estimation la plus faible possible **pour une formule linéaire en UC qui ne passe jamais sous la demande** :
  chaque constante est le maximum mesuré (au-dessous, une exécution au moins serait sous la demande). Elle reste forte
  sur les petits SDS (182 : +149 %) parce que la part fixe d'Olivia (1 275) est calée sur la 198, et parce qu'Emma a
  demandé 8 crédits par UC sur la 182 contre 34 sur la 198. C'est un **plafond**, non débité tant qu'il n'est pas
  consommé.
- Ce que je ne confirme pas : le rapport du 14/12 annonçait pour sa proposition « +2 % (198) à +111 % (182) ». Sa
  formule (≈ 95 / UC sur la somme, part fixe ≈ 1 200) n'est pas celle-ci ; la mienne, contrainte agent par agent,
  donne +5 % à +149 %.
- Cas de la **199** : 8 925 au total (1 403 + 7 522) pour une demande de 7 074 et 6 479 servis ; plus la réserve du
  juge, 10 247 proposés en deux fois, contre 8 384 en une fois le 14/12 — qui couvrait la 199 à 12 crédits près, et
  laissait la 198 à −31 %.

### 1.6 Migration 036 (exécuté)

Nécessaire : la réponse au second temps porte une réserve du juge et un nombre d'UC, et la table des compléments ne
les admettait pas (contraintes `CHECK`) ; un consentement doit dire sa forme pour que les anciens se poursuivent.

- `036_consentement_deux_temps` : `opus_consents.deux_temps` (défaut faux) ; `opus_consent_complements.objet`
  (`supplement` | `second_temps`, défaut `supplement`), `credits_reserve_juge` (0..montant), `uc`, index unique partiel
  `uq_opus_complements_second_temps`.
- Base visée vérifiée (`settings.DATABASE_URL` → `127.0.0.1:5432/dh_ui_correctifs`), version `035_packs_credits`.
- Sauvegarde : `pg_dump -Fc -t opus_consents -t opus_consent_complements -t alembic_version` →
  `/tmp/consent/sauvegarde/avant_036.dump` (hors dépôt ; 10 consentements, 12 compléments).
- `alembic upgrade head` → `035_packs_credits -> 036_consentement_deux_temps`. Relu : version 036 ; 10 consentements
  `deux_temps = f` ; 12 compléments `objet = supplement`, réserve 0, `uc` vide ; index et deux contraintes présents.
  Test de tête Alembic unique : vert.

### 1.7 Compatibilité

Un consentement de l'ancienne forme (`deux_temps` faux : v1 à v3, et toutes les lignes existantes) se poursuit comme
avant : Emma et Marcus servis dans le montant accepté, réserve du juge du lancement, pas de second temps, carte
ordinaire (testé). Versions de texte : écran `gl22-v4-20261215` (serveur et frontend, égalité vérifiée par le test
existant), carte du second temps `gl22-v4-t2-20261215` (servie par le serveur, renvoyée par la carte, vérifiée). Un
frontend resté en v3 reçoit 409 `consentement_opus_texte_perime` au lancement (comportement R3 existant).

### 1.8 Tests rouges puis verts (exécuté)

| Fichier | Avant le code (`20606c3`) | Après |
|---|---|---|
| `tests/test_deux_temps_1_consentement.py` | **18 rouges, 1 vert** (`rouge_1_deux_temps.txt`) | **19 verts** (deux passages) |
| `frontend/tests/opusConsent.test.ts` + `studioChat.test.ts` | 5 rouges | 10 + 29 verts |

- Couvert : premier temps Team et Pro (et Free) ; consentement marqué deux temps ; second temps calculé sur les UC (UC
  bruts et éléments d'un autre agent non comptés ; montant qui suit les UC) ; Pro Marcus seul ; **aucun appel Opus
  d'Emma ni de Marcus avant l'accord, avec le faux transport qui compte les appels** (Sophie servie aussitôt, Emma et
  Marcus en attente, transport inchangé, puis trois appels Opus après l'accord) ; hors agent : repli immédiat annoncé ;
  le juge attend aussi ; refus (Sonnet, annoncé, juge compris, Sophie intacte) ; pause sans réponse (relance, Sonnet,
  pas de nouvelle pause, acceptation tardive possible) ; pause au plafond sans réponse qui n'empêche pas le second
  temps ; montant ou texte faux refusés ; supplément ordinaire avant la proposition ; consentement ancien ; cas de la
  199 ; jamais sous la demande sur les cinq exécutions ; migration 035 → 036.
- **Rouges pour la bonne raison** (sorties lues) : sur la base, l'appel d'Emma partait sur Opus sans second accord
  (« la pause du second temps n'a pas commencé », transport `['anthropic/claude-opus']` au lieu de Sonnet hors agent,
  `verifier_pour_appel` rendait `accepte` pour le juge). Les autres rouges sont de construction (attributs absents) ;
  le test « consentement ancien » échouait sur la base pour cette seule raison (`KeyError: 'second_temps'`) : sa
  partie comportementale (Opus servi aussitôt) était déjà vraie, c'est un contrôle de non-régression.
- **Mutations** (`mutations_deux_temps.txt`, code restauré, vérifié par `grep`) : portail du second temps retiré → 3
  échecs ; tout consentement traité en deux temps → 1 (consentement ancien) ; règle « sans réponse » non séparée par
  objet → 1 ; refus du second temps compté comme bascule → 1.
- **Tests existants mis à jour** (la décision de Sam remplace ce qu'ils affirmaient) : `test_vague2_c_gl22_
  consentement_opus.py` (montant Pro > 0 au lancement → premier temps 0 et suite annoncée ; 3 tests),
  `test_bareme_4_reserve_juge.py` (réserve au lancement → réserve annoncée au second temps ; 3 tests, dont un qui
  serait devenu trivialement vert), `test_packs_2_estimation_opus.py` (formule forfaitaire du 14/12 : 5 tests retirés,
  remplacés par le nouveau fichier ; Free et refus du WBS gardés). Les fichiers du consentement, de la pause, du juge,
  du routage, du studio et du savoir-faire : **165 verts** (`vert_1_deux_temps.txt`).
- Mes propres erreurs en route (corrigées dans les tests, pas dans le code) : borne d'arrondi trop serrée (2 au lieu
  de 4 crédits sur deux agents), assertion sur le code `second_temps` au lieu du motif lisible, comptage de la relance
  comme une seconde demande (la relance tombe à 0,8 s sous charge), contrôle négatif Pro qui interdisait de nommer
  Olivia comme autrice des UC.

---

## 2. Packs perdus à la résiliation (§2 de la fiche) — commit `20606c3`

- `packs_credits_service.retirer_sur_resiliation` : sous le verrou du solde (`_lock_balance`, puis les achats
  `FOR UPDATE`, même ordre que la consommation), chaque pack **valide** (non expiré, crédits restants) perd ses
  crédits restants : `credits_retires += restants`, `retire_le`, `motif_retrait = 'resiliation'`, une ligne
  `topup_retrait` (`credits_credites` négatif, `credits_consumed = 0`). Pack expiré ou vide : non touché.
- Appelée par `stripe_service.reconcilier_palier` **quand le palier dérivé des abonnements est Free** — le chemin
  existant de `customer.subscription.deleted`, d'un abonnement passé en `canceled`, et d'une grâce d'impayé échue.
  Une résiliation **programmée** (`cancel_at_period_end`, abonnement encore `active`) n'y arrive pas.
- **Idempotent** : rejouer l'événement est déjà bloqué par `stripe_events` ; un second événement de fin ne trouve plus
  de crédits restants et n'écrit rien.
- **Réservation en cours** : la règle de `_desimputer` (achat avec `retire_le` → la part rejoint les retirés) s'applique
  sans changement, au règlement comme à la libération (testé : 1 400 puis 1 500 retirés, `verify_ledger` ok).
- **Réabonnement** : ne rend rien (testé).
- **Chemin « gelé » retiré** : condition de `_imputer` (Free ne consommait pas ses packs), champ `packs_utilisables`
  du solde, méthode `_tier_cfg_du_compte` devenue sans appelant, mention « gelés » du compteur. Vérifié avant : **aucun
  achat de pack** dans `dh_ui_db` ni `dh_ui_correctifs` (0 ligne, lecture seule) : aucun compte n'est concerné.
- Page Tarifs : la règle est dite avec les autres règles des packs (« Lorsque la résiliation de l'abonnement prend
  effet, les crédits non utilisés des packs sont perdus, sans remboursement. »), phrase des CGV.

Tests (exécuté) : `tests/test_deux_temps_2_resiliation_packs.py` **8 rouges, 2 verts** sur la base (les deux contrôles
négatifs : résiliation programmée, pack expiré ou vide) → **10 verts** ; `test_free_ne_consomme_pas_ses_packs`
**retiré** (il affirmait le gel) ; crédit, packs, Stripe, barème : **233 verts** (`vert_2_resiliation.txt`).
Frontend : `compteurCredits` 2 rouges → 8 verts ; `packsCredits` 1 rouge → 6 verts.
Mon erreur en route : le premier contrôle négatif créait un nouvel abonnement (identifiant mal découpé) dont
l'allocation initiale absorbait le débit ; corrigée dans le test.

---

## 3. Ce qui ne s'est pas confirmé

- « Environ 95 crédits par UC » : 98,9 mesuré, contrainte agent par agent (§1.2).
- « De +2 % à +111 % » pour la proposition du 14/12 : +5 % à +149 % pour la formule retenue (§1.5).

## 4. Ce que voit le client à chaque temps (textes FR exacts, générés par le code)

Générés par `opusConsentText`, `texteSecondTemps` (frontend) et `_textes_second_temps` (serveur), cas de la 199
(76 UC), barème 032, attentes de 15 min.

**Lancement — Team** (écran `gl22-v4-20261215`)

> **Opus pour ce SDS ?**
> Sur votre abonnement, Sophie, Olivia, Emma et Marcus peuvent être servis par Opus, notre modèle le plus avancé.
> Votre accord se donne en deux temps. Maintenant : Sophie et Olivia, 1 403 crédits au plus (Sophie 128, Olivia
> 1 275). Ensuite, quand Olivia aura rédigé les cas d'usage, je vous proposerai dans le fil le montant pour Emma et
> Marcus — environ 99 crédits par cas d'usage — plus 1 322 crédits réservés à la relecture du SDS par le juge de
> qualité, qui juge toujours avec Opus. Emma et Marcus attendront votre réponse ; sans réponse, ils passeront sur
> Sonnet. Ces montants reprennent la consommation mesurée sur cinq SDS réels. Ce sont des plafonds : s'ils sont
> atteints, la suite passe sur Sonnet et l'exécution l'indique. Votre accord ne vaut que pour cette exécution.
> [Accepter Opus — 1 403 crédits au plus maintenant] [Refuser — Sophie, Olivia, Emma et Marcus utiliseront Sonnet]
> Avec Sonnet : 702 crédits au plus pour Sophie et Olivia, puis environ 50 crédits par cas d'usage. Le choix sera
> indiqué sur l'exécution.

**Lancement — Pro**

> Sur votre abonnement, Marcus peut être servi par Opus, notre modèle le plus avancé. Rien n'est consommé sur Opus
> avant Marcus : vous acceptez maintenant le principe. Quand Olivia aura rédigé les cas d'usage, je vous proposerai
> dans le fil le montant pour Marcus — environ 65 crédits par cas d'usage — plus 1 322 crédits réservés à la relecture
> du SDS par le juge de qualité, qui juge toujours avec Opus. Marcus attendra votre réponse ; sans réponse, il passera
> sur Sonnet. Ces montants reprennent la consommation mesurée sur cinq SDS réels. […]
> [Accepter le principe — montant proposé après les cas d'usage] [Refuser — Marcus utilisera Sonnet]
> Avec Sonnet : environ 32 crédits par cas d'usage. Le choix sera indiqué sur l'exécution.

La page de cadrage du studio affiche ce même texte sous trois tuiles (« Maintenant », « Après les cas d'usage »,
« Tout en Sonnet ») : avant, elle traçait la version du texte de l'écran sans l'afficher.

**Après Olivia — message de Sophie dans le fil (Team)**

> Olivia a rédigé 76 cas d'usage. Voici la suite, que vous avez acceptée dans son principe au lancement : Emma et
> Marcus seraient servis par Opus pour 7 522 crédits au plus (Emma 2 617, Marcus 4 905, environ 99 crédits par cas
> d'usage) ; 1 322 crédits sont réservés à la relecture du SDS par le juge de qualité, qui juge toujours avec Opus.
> Total : 8 844 crédits au plus, pour cette exécution. L'appel d'Emma attend votre réponse : Opus pour la suite, ou
> Sonnet (3 770 crédits au plus pour Emma et Marcus). Sans réponse dans 15 min, je vous relance ici ; puis, 15 min plus
> tard, la suite passe sur Sonnet.

**Carte du second temps (Team)** — boutons « Continuer sur Opus (8 844 crédits) » / « Passer sur Sonnet »

> Olivia a rédigé 76 cas d'usage. Voici la suite, que vous avez acceptée dans son principe au lancement : Emma et
> Marcus sur Opus : 7 522 crédits au plus (Emma 2 617, Marcus 4 905), et 1 322 crédits réservés à la relecture du SDS
> par le juge de qualité. Total : 8 844 crédits, pour cette exécution. Avec Sonnet : 3 770 crédits au plus pour Emma et
> Marcus.

**Pro** : « … Marcus serait servi par Opus pour 4 905 crédits au plus (environ 65 crédits par cas d'usage) ; 1 322
crédits sont réservés … Total : 6 227 crédits au plus … L'appel de Marcus attend votre réponse … »

**Relance** : « Relance : l'appel d'Emma attend toujours votre réponse sur la suite (8 844 crédits sur Opus, ou
Sonnet). Sans réponse dans 15 min, la suite passe sur Sonnet. »

**Sans réponse** : « Sans réponse de votre part, Emma, Marcus et le juge de qualité passent sur Sonnet. Vous pouvez
encore accepter la suite sur Opus dans le fil pour les appels suivants. »

**Refus** (marque de l'exécution, page de suivi) : « claude-opus-5-5 non servi (second_temps_refuse) : Emma, Marcus et
le juge de qualité sont servis par claude-sonnet-5-5. Motif : second temps refusé par le client : Emma, Marcus et le
juge passent sur Sonnet. »

**Packs** (page Tarifs) : « … Réservés aux abonnements Pro et Team. Lorsque la résiliation de l'abonnement prend effet,
les crédits non utilisés des packs sont perdus, sans remboursement. » Le compteur n'affiche plus « gelés ».

## 5. Ouvert

- **Pause impossible** (job ARQ trop près de sa fin, table des compléments absente) : le second temps n'est pas
  proposé, Emma et Marcus passent aussitôt sur Sonnet, annoncé ; la carte reste « attendu » (aucune proposition
  enregistrée), le client ne peut pas l'accepter ensuite. Même comportement qu'au plafond aujourd'hui.
- **Petits SDS** : le contrôle d'un appel compare l'estimation de **cet appel** (bornée par `max_tokens`) au reste du
  montant. Avec peu d'UC, le premier appel de Marcus peut dépasser le second temps accepté : une pause au plafond suit
  aussitôt (seconde carte). Non mesuré.
- **Juge sans Emma ni Marcus sur Opus** (aucun palier actuel) : le second temps ne serait proposé par aucune pause
  d'agent ; l'appel du juge, hors agent, passerait sur Sonnet, annoncé.
- Constantes calées sur **cinq** exécutions, aucune sous le routage Pro actuel ; à recaler (le script le fait en une
  commande, `constantes_deux_temps.py` en une autre).
- Carte du fil : « crédits d'un appel » = montant présenté (premier temps + second temps accepté) hors juge / 7
  (heuristique gardée) ; avant le second temps en Pro, elle vaut 0.
- Textes du fil côté serveur : français seulement (comme les textes existants de la pause).

## 6. Décisions prises seul (à confirmer par Sam)

1. Constantes **par agent**, au maximum mesuré (et non sur la somme) ; part fixe de Sophie et d'Olivia au maximum
   mesuré ; un crédit par appel mesuré pour l'arrondi.
2. Le **juge** est dans le second temps : il attend le second accord, et le refus le fait passer sur Sonnet.
3. Le refus du second temps **ne touche pas** le premier : Sophie et Olivia restent sur Opus dans leur montant.
4. Sans réponse, la carte **garde** la proposition ; une acceptation tardive vaut pour les appels suivants.
5. UC comptés au moment du premier appel Opus d'Emma ou de Marcus (`deliverable_items`, `ba`, `use_case`).
6. La proposition est enregistrée sur la marque de la pause ; la réponse doit porter exactement ce montant et cette
   version de texte.
7. Colonne `deux_temps` plutôt qu'une liste de versions de texte pour distinguer les consentements.
8. Page de cadrage : affiche le texte de l'écran (elle en traçait la version sans l'afficher).
9. Résiliation : retrait dès que le palier dérivé est Free, y compris à la fin d'une grâce d'impayé.
10. Page Tarifs : la phrase de résiliation des CGV ajoutée aux règles des packs.

## 7. Ce qu'il faudra regarder au prochain test de bout en bout

1. **Team** : écran de lancement à 1 403 crédits ; Sophie et Olivia sur Opus ; à la fin d'Olivia, **une** carte et
   **un** message de Sophie avec le bon nombre d'UC (comparer à `deliverable_items`) ; aucune ligne `credit_transactions`
   Opus d'Emma ou de Marcus avant la réponse ; lots d'Emma en parallèle tous en attente.
2. Accepter : `opus_consent_complements` a une ligne `second_temps` (montant, réserve, UC) ; Emma, Marcus, puis le
   juge sur Opus ; le juge consomme sur la réserve du second temps.
3. Refuser (une autre exécution) : marque `second_temps_refuse`, Emma et Marcus sur Sonnet, Sophie toujours sur Opus.
4. Ne pas répondre : relance à 15 min, Sonnet à 30 min, puis accepter tardivement → appels suivants sur Opus.
5. **Pro** : écran « Accepter le principe » (0) ; Sophie, Olivia et Emma sur Sonnet ; Marcus attend.
6. Durée du job ARQ : la pause tient-elle dans la marge (sinon « pause impossible », §5) ?
7. Petit SDS : une seconde carte (plafond) après l'acceptation du second temps ?
8. Exécution lancée avant le déploiement (consentement v3) : se poursuit sans second temps.
9. **Stripe (mode test)** : résiliation immédiate → packs à 0, `motif_retrait = 'resiliation'`, une ligne
   `topup_retrait` par pack ; `cancel_at_period_end` → rien ; réabonnement → rien ; `verify_ledger` ok.
10. Compteur de l'en-tête : plus de « gelés » ; page Tarifs : la règle de résiliation.

## 8. Non fait, et pourquoi

- Aucun test de bout en bout réel (SDS, Stripe) : interdit par la fiche (§4).
- Pas de texte anglais pour les messages du fil côté serveur : les textes existants de la pause sont en français seul.
- Écart du compte 19 (smoke) signalé le 14/12 : non touché (hors périmètre).
- La migration 036 n'est pas appliquée à `dh_ui_db` (lecture seule) : à faire au déploiement.
