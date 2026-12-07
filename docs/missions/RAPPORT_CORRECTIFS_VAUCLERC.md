# Rapport — correctifs issus du test Vauclerc (exécution 198)

Nuit du 07 au 08/12/2026, session autonome, branche `correctifs/vauclerc-20261207` (rien de poussé).
Mission : `docs/missions/MISSION_CORRECTIFS_VAUCLERC.md`. Skill appliquée : `dh-discipline-de-preuve`.
**Rapport en cours : il est mis à jour à chaque lot.**

## Synthèse (à lire en premier)

### Fait

| Lot | Commit | Preuve en une ligne |
|---|---|---|
| A — livrables d'Aisha / Jordan analysés, 12.7 / 12.8 demandées | `3c7357f` | 10 tests rouges puis 13 verts ; réponses réelles de 196 : Aisha et Elena lues, Jordan et Lucas (coupées) refusées avec la cause |
| B — un extrait par expert, aucune liste coupée | `5e8fb66` | sur la doublure 196 : tous les manques reproduits avant, plus aucun après (57 et 95 UC) ; entrées −27 % (Jordan, Aisha), −4 % (Lucas), Elena identique à l'octet ; mutations 6/6 |

### Pas fait / en cours

- C, D, E : en cours (voir plus bas).

### Ce que Sam doit décider

1. **Accès en lecture à `dh_ui_db`** : refusé deux fois à cette session par le contrôle de
   permissions (lecture du `.env` du studio). Je ne l'ai pas contourné. Conséquence : aucune mesure
   n'a été faite sur l'exécution 198. Les mesures hors ligne sont faites sur l'exécution **196**, dont une
   extraction réelle est dans le dépôt (`backend/tests/fixtures/f1_exec196.json.gz`). Il faudra soit
   m'accorder la lecture, soit relancer les scripts de `preuves-correctifs-vauclerc/` sur 198.
2. **Prompt de Jordan** : j'ai ajouté deux clés obligatoires (`testing_strategy`, `release_schedule`).
   Coût attendu : environ 1 000 à 2 000 jetons de sortie de plus par appel de Jordan (estimation, non
   mesurée), soit 0,01 à 0,02 $ sur Sonnet.

### Effet attendu

- **Qualité** : l'erreur bloquante « sections 12.7 / 12.8 vides » de la porte (1257) a une cause
  corrigée : le prompt ne demandait pas ces clés. Ce n'est pas vérifié sur un vrai appel (aucun appel
  Anthropic cette nuit).
- **Qualité, lot B** : les entrées que Lucas, Jordan et Aisha déclaraient manquantes leur sont données en
  entier : 95/95 UC, critères d'acceptation, toutes les tâches du WBS (résumé par phase), écarts,
  effectifs, champs et règles de validation, volumes, règles de reprise. C'est mesuré hors ligne sur la
  doublure 196, pas sur 198.
- **Coût** : A est neutre, hors les quelques jetons de Jordan ci-dessus. B réduit l'entrée par appel
  d'environ 23 000 jetons pour Jordan, 32 000 pour Aisha et 4 000 pour Lucas (estimation sur 196).
  À l'échelle de 198 (×1,3 environ), c'est ≈ 75 000 jetons d'entrée Sonnet par SDS, soit **≈ 0,15 $**
  (le double si les experts passent deux fois). C'est faible : le coût de 198 vient surtout des sorties
  d'Elena et d'Emma (voir la mission).

---

## Mesure de référence

- Suite complète, sur une copie figée de `f711501` (`/tmp/ref-f711501`) : *en cours au moment de
  l'écriture, chiffre ajouté dès qu'il est connu*.

## Lot A — livrables d'Aisha et de Jordan

### Constat remesuré

- **Lu, dans le code** : `salesforce_devops.py` et `salesforce_data_migration.py` rangeaient
  `{"raw_markdown": content}` ; `salesforce_trainer.py` analysait, mais un échec devenait
  `{"raw_content", "parse_error": True}`, sans erreur.
- **Hypothèse de la mission infirmée** : le rangement brut n'est **pas** la cause du vide de 12.7 / 12.8.
  - `tools/lib/collect_sds.collect_devops` relisait déjà `raw_markdown` avec un parser tolérant ; les
    sections 12.1 à 12.6 se remplissaient d'ailleurs.
  - Le gabarit `docs/sds/templates/partials/cicd_deployment.html.j2` lit `devops.testing_strategy`
    (12.7) et `devops.release_schedule` (12.8).
  - Le prompt `backend/prompts/agents/jordan_devops.yaml` (mode `spec`) ne demandait **aucune** de ces
    deux clés. Le gabarit date d'avril (`e62a1c6`), il a été écrit sur une sortie qui les contenait
    spontanément.
  - **Non vérifié sur 1255** : je n'ai pas pu relire le livrable (accès refusé, voir plus haut).
    C'est une déduction appuyée sur le code, pas un constat sur 198.
- **Exécuté, sur la base de test** : avec un livrable de Jordan déjà analysé (forme nouvelle), l'ancien
  collecteur rendait 12.7 **vide** (`<tbody>\n</tbody>`, dans `a_tests_rouges.txt`). Changer les agents
  sans changer les collecteurs aurait vidé les sections 9 et 12.

### Correctif (`3c7357f`)

- `backend/app/services/sortie_json.py` : `lire_sortie_json(contenu, agent)`.
  - Prend l'objet du premier `{` au dernier `}`. Il ne découpe pas aux balises ``` : une valeur peut en
    contenir.
  - Ne tente que des réparations sans perte : virgules finales, échappements invalides.
  - Un JSON coupé n'est **pas refermé** : il lève `SortieIllisibleError`, qui nomme l'agent et la cause.
- Aisha, Jordan et Lucas l'emploient. Un échec donne `success: False` avec la cause, puis
  l'orchestrateur trace `expert_failed` (sa visibilité est renforcée au lot C).
- `tools/lib/collect_sds.py` : `_contenu_expert` lit les deux formes, l'objet analysé et l'ancien
  `raw_markdown`. Elena garde la forme ancienne : hors périmètre, aucune régression.
- `jordan_devops.yaml` : `testing_strategy` (unitaires, intégration, recette) et `release_schedule`
  (cadence, fenêtre, phases de MEP alignées sur le WBS, correctifs urgents) ajoutés au schéma, avec une
  règle « toutes les clés sont obligatoires ».

### Preuves exécutées

- Tests rouges d'abord : `tests/test_vauclerc_a_sorties_json.py`, **10 échecs, 3 passés** avant le
  correctif (`preuves-correctifs-vauclerc/a_tests_rouges.txt`).
  - Les 3 tests déjà verts étaient attendus : Lucas analysait déjà un JSON lisible, et l'ancien
    `raw_markdown` se rendait déjà.
- Après le correctif : **13 passés**.
  - Les assertions portent sur le contenu rendu dans `sub-12-7` / `sub-12-8`, avec une marque, et pas
    sur la seule présence du titre.
- Contrôles négatifs :
  - un JSON nu est accepté ;
  - un ancien livrable `raw_markdown` est encore rendu en 12.7 ;
  - un JSON tronqué est refusé.
- Réponses réelles de 196 (`a_lecture_livrables_196.py` → `.txt`) :
  - Aisha (1226) : analysée, 10 clés ;
  - Elena (1228) : analysée, 9 clés ;
  - Jordan (1229) et Lucas (1227) : **refusées avec la cause** (`Expecting ',' delimiter`, ligne 196
    / 446). Ce sont les deux réponses coupées à 16 000 jetons sur 196, déjà connues (F1.1).
- Suites voisines (SDS, agents, F1, G3, retour client, reprise) : **251 passés, 0 échec**.

### Non vérifié

- Que Jordan remplisse effectivement les deux nouvelles clés : aucun appel réel cette nuit.

## Lot B — entrées des experts

### Constat remesuré (hors ligne, doublure 196)

- **Données.** 198 étant illisible pour cette session, j'ai pris :
  - l'exécution 196 réelle (conception révisée 1222, 57 UC, 82 écarts) ;
  - le WBS du rejeu de 196 sur Bolt au format actuel, « par destinataire », **345 tâches** (198 en
    a 356).
  - Script : `preuves-correctifs-vauclerc/donnees_196.py`. Une variante agrandie à 95 UC, en dupliquant
    des UC, sert aux contrôles de non-coupure.
- **Méthode.** `b_mesure_entrees.py` exécute les **vrais agents** avec un faux `_call_llm` qui capture
  le prompt, puis cherche chaque élément attendu.
  - L'oracle a été écrit avant le correctif.
  - Les jetons sont estimés à car. / 2,3 (ratio des journaux de 196, F1.2) : il n'y a pas de tokenizer
    local, et aucun appel n'a été fait.
- **Avant** (`b_mesure_avant.txt`), les manques de 198 se retrouvent sur 196 :
  - **Lucas** : WBS coupé après TASK-168 (177 tâches sur 345 absentes ; sur 198 la coupe tombait après
    TASK-158) ; 82 écarts sur 82 absents ; 208 critères d'acceptation sur 208 absents ; 14 de ses 15
    tâches absentes ; effectifs absents. À 95 UC, 6 UC manquent en plus (coupe à 80 000 car.).
  - **Jordan** : 49 champs absents (les champs des objets standard ; modèle de données résumé aux noms)
    et 1 règle de validation.
  - **Aisha** : volumes par objet et 7 règles de reprise sur 7 absents (jamais transmis par
    l'orchestrateur).
- **Taille avant** (prompt complet) :
  - Jordan : 198 550 car. ≈ 86 300 jetons (198 : 112 k mesurés par Claude) ;
  - Aisha : 275 152 ≈ 119 600 (198 : 160 k) ;
  - Lucas : 201 176 ≈ 87 500 (198 : 115 k) ;
  - Elena, socle : 354 257 ≈ 154 000 (198 : 197 k).
  - Rapport 198 / 196 ≈ 1,3, constant d'un expert à l'autre.

### Correctif (`5e8fb66`)

`backend/app/services/extraits_experts.py`, une règle écrite par sujet :

- **Commun.** Le WBS est transmis **entier en résumé par phase** : identifiants de toutes les tâches,
  effort, agents, plus les jalons et les effectifs (`resource_allocation`). Les tâches de l'expert sont
  en détail. Avant, chaque expert recevait les 345 tâches avec 5 ou 6 champs : c'était le plus gros
  poste de son entrée.
- **Jordan** : inventaire des métadonnées. Chaque objet avec **tous ses champs** (`api_name:type`), ses
  types d'enregistrement et ses règles de validation ; chaque flow, trigger, classe, règle de
  validation, composant et élément de sécurité, par nom. Il reçoit aussi le chemin critique.
- **Aisha** : modèle de données entier, intégrations, volumes (`data_volume_estimates` de la synthèse
  d'Emma), `migration_considerations` et `risk_areas` de l'analyse d'écarts.
- **Lucas** : sécurité, composants, rapports et files en entier ; tous les UC avec acteur et **critères
  d'acceptation** ; tous les écarts ; volumes et effectifs.
  - Choix : le scénario principal (`main_flow`) cède sa place aux critères d'acceptation, comme le
    demande la mission, à taille égale.
  - Une section « Gaps » est ajoutée au gabarit `lucas_trainer.yaml`.
- **Jamais de coupe.** Au-delà de la limite, l'extrait passe en **résumé déclaré** (`[INPUT REDUCED …]`,
  une ligne par élément). S'il dépasse encore, il part entier avec un avertissement dans le journal.
- **Branchements.**
  - L'orchestrateur ajoute `complements_contexte(...)` au contexte commun.
  - `entree_bornee.pour_expert` délègue pour Jordan et Aisha.
  - Le chemin `sds_strategy` de Lucas n'appelle plus `borner`.
- **Elena** n'est pas touchée : l'empreinte de son socle et de ses lots est identique avant et après.

### Preuves exécutées

- **Tests rouges** : `tests/test_vauclerc_b_extraits_experts.py`, **11 échecs** avant
  (`b_tests_rouges.txt`).
  - Les 11 tests déjà verts avant le correctif sont des garde-fous, pas des preuves : taille ≤ avant,
    empreinte d'Elena, contrôle négatif. Ils étaient verts par construction.
- **Après** : **22 passés**.
  - Aucun manque, pour les trois experts, à 57 et à 95 UC.
  - Taille ≤ avant.
  - Elena identique.
  - Contrôle négatif : la même entrée coupée en son milieu fait apparaître des manques.
  - À une limite artificielle de 50 000 car., chaque UC, chaque tâche et chaque écart restent nommés,
    et la réduction est déclarée.
- **Mutations 6/6 détectées** (`b_mutations.txt`) :
  - dernière tâche de chaque phase retirée ;
  - critères d'acceptation retirés ;
  - champs retirés de l'inventaire ;
  - volumes non transmis ;
  - coupe au lieu du résumé ;
  - écarts de Lucas non rendus.
- **Après** (`b_mesure_apres.txt`), à 57 UC :
  - Jordan : 145 399 car. ≈ 63 200 jetons (**−27 %**) ;
  - Aisha : 201 286 ≈ 87 500 (**−27 %**) ;
  - Lucas : 192 587 ≈ 83 700 (**−4 %**) ;
  - Elena : inchangée.
  - À 95 UC : Jordan −26 %, Aisha −25 %, Lucas −3 %.
- `test_f1_2_entrees_declarees.py` a été mis à jour : il exigeait l'ancienne entrée de Jordan et
  d'Aisha. Suites voisines : 196 passés.
  - Le seul échec, `test_fusion_atelier_studio::test_delai_de_transport_suit_le_routage_par_tache`,
    **échoue aussi sur la référence `f711501`** (exécuté) : il est antérieur à cette mission.

### Choix et limites

- Jordan ne reçoit plus les dépendances des tâches des autres agents, seulement les siennes, plus les
  phases et le chemin critique. Je l'ai jugé suffisant pour une séquence de déploiement par phase. À
  surveiller au prochain SDS.
- **Non vérifié sur 198**, ni sur un vrai appel : je ne sais pas si les experts cessent de déclarer des
  `missing_inputs`. Les éléments qu'ils déclaraient manquants sur 198 sont reconstitués d'après la
  mission, pas relus en base.
- **Piste de coût non prise (Elena, à décider)** : le socle d'Elena reçoit lui aussi les 345 tâches du
  WBS avec leurs critères de validation (≈ 154 000 jetons sur 196, 197 000 sur 198). Le même résumé par
  phase le réduirait fortement. La mission demandait « sans régression » pour Elena : je n'y ai pas
  touché.
