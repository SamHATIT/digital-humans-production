# Rapport — correctifs issus du test Vauclerc (exécution 198)

Nuit du 07 au 08/12/2026, session autonome, branche `correctifs/vauclerc-20261207` (rien de poussé).
Mission : `docs/missions/MISSION_CORRECTIFS_VAUCLERC.md`. Skill appliquée : `dh-discipline-de-preuve`.
**Rapport en cours : il est mis à jour à chaque lot.**

## Synthèse (à lire en premier)

### Fait

| Lot | Commit | Preuve en une ligne |
|---|---|---|
| A — livrables d'Aisha / Jordan analysés, 12.7 / 12.8 demandées | `3c7357f` | 10 tests rouges puis 13 verts ; réponses réelles de 196 : Aisha et Elena lues, Jordan et Lucas (coupées) refusées avec la cause |

### Pas fait / en cours

- B, C, D, E : en cours (voir plus bas).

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
- **Coût** : A est neutre, hors les quelques jetons de Jordan ci-dessus.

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
