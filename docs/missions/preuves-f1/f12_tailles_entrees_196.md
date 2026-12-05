# F1.2 — Taille réelle des entrées par agent, exécution 196

## Avant : mesure en base (dh_ui_db, lecture seule)

Requête : `SELECT id, agent_id, agent_mode, tokens_input, tokens_output, length(prompt), model FROM llm_interactions WHERE execution_id=196 ORDER BY id`.
Connexion en `set_session(readonly=True)`.

Note : `length(prompt)` plafonne à 100 000 parce que le journal coupe le prompt
stocké (appels 2369 et 2370). Le chiffre fiable est `tokens_input`.
`tokens_output` est le total (entrée + sortie) avant F1.6, c'est-à-dire avant le commit `7949931`.

| id | agent | mode | tokens_input | car. du prompt | Entrée coupée sans le dire |
|---|---|---|---|---|---|
| 2360 | emma | analyze | 33 062 | 73 374 | — |
| 2361 | marcus | design | 30 098 | 69 459 | — |
| 2362 | marcus | design | 41 279 | 99 636 | — |
| 2363 | emma | fix_instructions | 2 665 | 5 664 | 15 UC non couvertes au plus |
| 2364–2367 | marcus | patch | 6 107 – 38 582 | 14 044 – 95 782 | — |
| 2369 | marcus | gap | 167 786 | (plafonné) | — |
| 2370 | marcus | wbs | 205 181 | (plafonné) | — (sortie tronquée : F1.1) |
| 2371 | aisha | spec | 14 795 | 33 463 | **oui : 25 000 car. sur 635 678** |
| 2372 | lucas | sds_strategy | 10 758 | 26 087 | **oui : conception 8 000, UC 5 000, WBS 3 000** |
| 2373 | elena | spec | 14 073 | 32 798 | **oui : 25 000 car. sur 635 678** |
| 2374 | jordan | spec | 14 755 | 33 994 | **oui : 25 000 car. sur 635 678** |

Les 635 678 caractères correspondent à `json.dumps(common_context, indent=2)`, avec 15 UC, comme le construisait l'orchestrateur.
Mesure : `f12_mesure_entrees.py`, sur le jeu de données versionné.
Pour mémoire, les 25 000 premiers caractères ne contiennent **aucun** flow : c'est le test
`test_controle_negatif_l_ancienne_coupe_ne_voyait_aucun_flow`.

## Après : la règle écrite (`app/services/entree_bornee.py`), mesurée sur les mêmes données

Sortie de `python docs/missions/preuves-f1/f12_mesure_entrees.py` (caractères, JSON compact) :

```
quality_assurance {'project': 5686, 'architecture': 161012, 'use_cases': 112616, 'wbs': 12481, 'gaps': 22821} total 315474
deployment_cicd   {'project': 5686, 'architecture': 69315,  'use_cases': 12414,  'wbs': 5228,  'gaps': 22821} total 116247
data_migration    {'project': 5686, 'architecture': 147205, 'use_cases': 21455,  'wbs': 6429,  'gaps': 22821} total 204370
training_adoption {'project': 5686, 'architecture': 77117,  'use_cases': 46231,  'wbs': 6429,  'gaps': 22821} total 159053
```

Toutes les entrées tiennent sous `LIMITE_EXPERT = 350 000`, donc aucune coupe. Ce qui est
résumé est **déclaré** dans `_input_notes` : les sections réduites à leur squelette, les champs
d'UC et de tâches retenus, et la consigne `missing_inputs` pour demander ce qui manque.

Ces mesures portent sur le WBS 1225 (23 tâches). Avec un WBS complet produit par F1.1(a),
la part `wbs` grandit (champs compacts : id, nom, type, agent, uc_refs).

Coût : environ 100 000 jetons d'entrée pour Elena, contre environ 14 000 avant. C'est la décision « aucune
perte » de la fiche, consignée dans le rapport.
