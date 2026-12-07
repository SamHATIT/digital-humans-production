# Mission — correctifs issus du test Vauclerc (exécution 198)

Rédigée le 07/12/2026 à 19 h 30 (heure de Paris), sur demande de Sam : « tu peux lancer les corrections, je
regarderai ton rapport demain matin ». Skill obligatoire : `dh-discipline-de-preuve`.
Rapport final : `docs/missions/RAPPORT_CORRECTIFS_VAUCLERC.md`, lu par Sam **demain matin avant de partir au
bureau** : il doit tenir en une lecture de 10 minutes en tête (synthèse), avec le détail et les preuves dessous.
Budget Anthropic : **0 $**. Aucun SDS ne sera relancé cette nuit (décision de Sam : « après on arrête »).

Branche : `correctifs/vauclerc-20261207`, partie de `ui/interface-adaptative` à `4f8f544` (studio + fusion atelier +
WBS par destinataire + plafonds relevés pendant le test). Worktree : `/root/workspace/wt-correctifs-vauclerc`.

## 0. Constat (mesuré par Claude le 07/12 — à remesurer, règle 4)

Compte rendu complet du test : livrables et journaux de l'exécution **198** dans `dh_ui_db` (lecture seule).
Livrables utiles : 1249 conception révisée (ARCHITECTURE en vigueur), 1250 couverture, 1251 écart, 1252 WBS
(356 tâches), 1253 Aisha, 1254 Lucas, 1255 Jordan, 1256 SDS assemblé, 1257 porte de qualité ; 95 UC dans
`deliverable_items` ; appels dans `llm_interactions` (execution_id = 198 ; référence de comparaison : 196).

Porte de qualité (1257) : **« à réviser », 5,25/10**, 2 erreurs bloquantes : stratégie de test vide (scène XI) et
sections 12.7 / 12.8 vides (stratégie de test DevOps, calendrier de MEP) ; règle de validation qui bloque toute
commande (défaut de conception, hors périmètre de cette mission).

Défauts à corriger, par priorité (décidée par Sam : **les entrées des experts d'abord, le coût ensuite**) :

**A. Livrables d'Aisha et de Jordan non analysés.** 1253 et 1255 sont rangés `{"raw_markdown": "```json …```"}` :
`agents/roles/salesforce_devops.py` (~l. 285) et `agents/roles/salesforce_data_migration.py` (~l. 377) gardent la
réponse brute ; Lucas, lui, l'analyse. Le JSON est **valide** une fois les balises retirées (vérifié par Claude).
Hypothèse non vérifiée : c'est la cause du vide de 12.7 / 12.8 dans le SDS — à confirmer en lisant le code de
rédaction (`build_sds` / assemblage d'Emma) et en le montrant sur 1255.

**B. Entrées des experts tronquées (défaut de qualité principal).** Les experts déclarent en `missing_inputs` ce qui
leur manque, et c'est exact. Lucas (1254) : liste des UC coupée après UC-030-01 sur 95, critères d'acceptation
absents (seul le scénario principal passe), WBS coupé après TASK-158 sur 356, écarts (86) et effectifs par rôle
absents. Jordan (1255) : champs par objet et règles de validation absents. Le bornage
(`app/services/entree_bornee.py` et l'appel des experts dans `pm_orchestrator_service_v2.py`) **coupe en fin de liste**
au lieu de donner à chaque expert ce dont il a besoin. Pourtant les entrées sont déjà grosses : 112 k (Jordan), 115 k
(Lucas), 160 k (Aisha), 197 k (Elena socle) jetons d'entrée par appel, contre ~11-15 k à l'exécution 196.

**C. Elena perdue au délai, tâche orpheline.** `timeout_seconds = 1200` pour les experts
(`pm_orchestrator_service_v2.py` ~l. 2338). Elena fait son socle (≈ 283 s) puis ~10 lots **en série** de 230-300 s :
impossible en 20 min. Journal : « Agent qa timed out after 1200s » → `expert_failed` « non-fatal » → SDS sans tests.
Et **la tâche n'est pas annulée** : les lots 4 à 9 ont continué d'appeler Sonnet jusqu'à 17:57 UTC, après la fin de
l'exécution (COMPLETED à 17:47), ≈ 0,6 $ par lot pour rien. Piste : `asyncio.wait_for` autour d'un travail exécuté
dans un thread (`run_in_executor`) ne l'arrête pas — à vérifier, règle 1.

**D. Fiche projet figée au lancement.** Le SDS final affiche en tête « Secteur : Autre / Produit Salesforce : Service
Cloud », alors que le projet 138 a été corrigé en base en « Manufacturing Cloud » pendant l'exécution (avant les
experts). **Décision de Sam (07/12, 19 h 09) : « on peut faire des change request à n'importe quelle étape, donc il
faut que chaque agent le lise en démarrant ou que le contenu soit mis à jour dans le cache si on utilise le
cache ».** Même famille : en greenfield, la section 5.1 « Organisation » du SDS affiche « edition : Developer Edition »
(référence `standard_greenfield` de Marcus, livrable `architect_as_is`) comme si c'était l'org du client ; elle doit
dire qu'il n'y a pas d'org existante. Et `_load_existing_artifacts` choisit la conception par sous-chaîne
(« solution_design » → ARCHITECTURE) **sans `order_by`** : la dernière ligne lue l'emporte (une conception invalidée a
failli remplacer la conception révisée) → même règle que `version_en_vigueur`, tri explicite.

**E. Repli Opus sans pause.** Quand le montant Opus accepté est atteint, le routeur pose l'alerte dans le fil puis
**continue aussitôt sur Sonnet** (`[CONSENTEMENT-OPUS] repli … avis_repli rendu à l'appelant, marque degraded posée`).
Vu deux fois : révision de Marcus (6 appels `patch` sur Sonnet sans attendre) et rédaction d'Emma (lots d'UC 1-2 Opus,
3-4 Sonnet, 5 Opus : SDS à modèles mélangés). Décision de Sam du 05/12 : pause en attendant la réponse du client,
relance s'il ne répond pas, Sonnet par défaut seulement en son absence ; le supplément proposé doit couvrir au moins
l'appel suivant estimé.

**Coût (pour le rapport, pas à corriger en bloc).** Reconstitué par Claude depuis `llm_interactions` au tarif du
routeur (Opus 4/20 $, Sonnet 2/10 $ par M jetons) : 196 ≈ 17,8 $ (entrée 1,6 / sortie 16,2), 198 ≈ 34,6 $
(entrée 7,5 / sortie 27,1). Par agent, 196 → 198 : Marcus 12,2 → 13,5 (stable) ; Elena 0,7 → 7,6 ; Emma 1,7 → 5,9 ;
Aisha 0,5 → 1,9 ; Jordan 0,3 → 1,6 ; Lucas 0,3 → 1,2 ; Olivia 1,6 → 2,7. Causes : lots d'Elena (10 × ~52 k jetons de
sortie, ~5 500 jetons de spécification de test par UC) ; rédaction des UC par Emma en 5 lots (152 k en sortie, absente
en 196) et `fix_instructions` d'Emma sur Opus avec 274 k en entrée ; entrées des experts ×10-15 ; experts et socle
d'Elena passés deux fois (premier passage coupé) ; taille de Vauclerc (95 UC contre 57). Le rapport doit dire, pour
chaque correctif fait, son effet attendu sur le coût (mesuré hors ligne quand c'est possible : taille des entrées en
jetons, nombre d'appels).

## 1. Objectif et ordre de travail

Traiter **A, B, C, D, puis E**, dans cet ordre ; chaque lot est commité à part, avec son test rouge d'abord.
S'arrêter proprement si le temps manque : un lot fini et prouvé vaut mieux que cinq lots entamés.

1. **A** — analyser le JSON entre balises pour Aisha et Jordan (même fonction que Lucas, ou une fonction commune) ;
   en cas d'échec d'analyse, le dire (pas de rangement silencieux en `raw_markdown`). Confirmer ou infirmer que
   12.7 / 12.8 se remplissent à partir du livrable analysé (rendu de la section depuis 1255 corrigé, hors ligne).
2. **B** — **extraits par expert, sans jamais couper une liste au milieu** :
   - Lucas : tous les UC (id, titre, acteur) et leurs critères d'acceptation, rôles et effectifs, tâches du WBS qui le
     concernent ou un résumé complet par phase ;
   - Jordan : inventaire des métadonnées (objets, champs par objet, règles de validation, flows, classes), phases du
     BUILD et ses tâches du WBS ;
   - Aisha : modèle de données, volumes, sources, règles de reprise ;
   - Elena : ce que son socle et ses lots utilisent déjà, sans régression.
   Une liste trop grosse se **résume en entier** (une ligne par élément) ou se **découpe en lots** ; elle ne se coupe
   pas. Objectif de taille : **pas plus gros qu'aujourd'hui** (mesurer en jetons, sur les données de 198, avant/après,
   pour chaque expert). Preuve principale, hors ligne sur 198 : chaque élément que l'expert déclarait manquant est
   présent dans la nouvelle entrée (95/95 UC, critères d'acceptation, 356/356 tâches ou leur résumé complet, écarts…),
   par script, avec contrôle négatif (une entrée coupée doit faire échouer le test).
3. **C** — Elena et les experts : délai adapté au travail réel (proportionnel au nombre de lots, ou lots en
   parallèle avec une concurrence bornée — choisir, motiver, mesurer la durée prévue sur 198) ; **annulation
   effective** au délai et à la fin d'exécution (test : aucun appel LLM émis après l'annulation, avec un faux agent
   lent) ; un expert en échec qui laisse une section du SDS vide est **visible** (fil, statut d'exécution, mention
   dans la section du SDS), jamais « non-fatal » en silence.
4. **D** — chaque agent relit la fiche projet au démarrage de son appel (ou cache invalidé à chaque modification —
   choisir, motiver) ; test : modifier la fiche entre deux agents, le second voit la nouvelle valeur, rédaction du
   SDS comprise. Greenfield : section existant « pas d'org existante » (et édition/licences cibles reprises de la
   fiche ou de la décision d'architecture). `_load_existing_artifacts` : version en vigueur explicite, tri par id,
   types invalidés exclus.
5. **E** (si le temps le permet) — pause réelle sur le consentement Opus : l'appel attend la réponse du client dans le
   fil ; sans réponse au bout d'un délai configurable, relance, puis Sonnet par défaut, le tout tracé ; supplément
   proposé ≥ appel suivant estimé. Si E est trop gros pour la nuit, livrer l'analyse et le plan précis dans le
   rapport, sans code à moitié fait.

## 2. Preuves exigées

Outils : depuis `backend/`, `/root/workspace/digital-humans-production/backend/venv/bin/python3`, `env -u GITHUB_TOKEN`
pour git. Base `dh_ui_db` **en lecture seule** (les identifiants sont dans `/root/workspace/wt-ui-adaptative/backend/.env` :
ne jamais les afficher ni les copier dans un fichier commité).

- Pour chaque lot : test rouge constaté avant le correctif (sortie collée dans le rapport), puis vert ; contrôle
  négatif quand le correctif discrimine deux cas.
- Mesure de référence de la suite de tests **avant** de commencer (nombre de passés/échecs), puis à la fin : aucun
  nouvel échec ; tout écart expliqué.
- Mesures hors ligne sur les données de 198 (tailles d'entrée en jetons par expert, avant/après ; présence des
  éléments déclarés manquants), scripts commités sous `docs/missions/preuves-correctifs-vauclerc/`.
- Aucune preuve par appel Anthropic. Si un rejeu réel d'**un seul** expert paraît indispensable, il se fait sur
  **Bolt** (`http://127.0.0.1:18084`, modèle `nemotron-bolt`, sur le Spark, libre cette nuit), un appel, et le rapport
  dit pourquoi.

## 3. Interdits

- Ne rien pousser. Ne pas toucher à `/root/workspace/wt-ui-adaptative` (le studio en service), à
  `/root/workspace/dh-atelier`, à `/root/workspace/digital-humans-production`, ni aux bases en écriture
  (`dh_ui_db` lecture seule ; `dh_atelier_db`, `digital_humans_db` interdites), ni aux unités `dh-ui-*`,
  `dh-atelier-*`, `digital-humans-*`, `cockpit*`, nginx, n8n.
- Aucun appel Anthropic, aucune écriture Salesforce, aucun lancement d'exécution SDS ou BUILD.
- Ne pas modifier les décisions de Sam déjà en config (routage, plafonds) sans le dire dans le rapport.
- Jamais de repli silencieux (règle 6).

## 4. Rapport (`docs/missions/RAPPORT_CORRECTIFS_VAUCLERC.md`)

En tête, en une page : ce qui est fait (avec commit et preuve en une ligne chacun), ce qui ne l'est pas et pourquoi,
**ce que Sam doit décider**, et l'effet attendu sur la qualité (erreurs bloquantes de la porte) et sur le coût d'un
SDS comme Vauclerc. Puis le détail par lot (constat remesuré, correctif, preuve exécutée, constats infirmés), et une
entrée au `CHANGELOG.md`. Commits en français : défaut, cause, correctif, preuve exécutée.
