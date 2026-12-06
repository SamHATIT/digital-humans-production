# Coût d'un SDS du Free — sortie brute de cout_par_sds_free.py

Routage du Free lu dans llm_routing.yaml (profil cloud) : {'orchestrator_default': 'gpu_nemotron/nemotron', 'worker_default': 'gpu_nemotron/nemotron'}
routage_par_tache (prime sur le palier, tous paliers) : ['marcus/wbs']

Olivia, 14 appels, Bolt ajusté (mesuré) : entrée 15976, sortie 15151 jetons (tokenizer Bolt), 0 $ API
Olivia, 14 appels, Sonnet ajusté (mesuré) : entrée 25474, sortie 49621 jetons, 0.5472 $

## A. Périmètre Free tel que décrit par Sam (Sophie + Olivia ; Emma hors Free)

| tâche | Olivia sur Bolt ajusté | Olivia sur Sonnet ajusté | source |
|---|---|---|---|
| sophie/extract_br (Bolt, routage Free) | 0 $ | 0 $ | routage lu ; jetons non mesurés sur Bolt |
| olivia/generate_uc (14 appels) | 0 $ | 0.5472 $ | mesuré G5 |
| **total API** | **0 $** | **0.5472 $** | |
| crédits débités pour Olivia (tarifs des migrations) | 18.3 | 273.6 | plafond Free : 50/jour |

## B. Si le Free déroulait tout le SDS de l'exécution 196 (hypothèse : aujourd'hui uc_generation=False au Free)

Tous les agents suivent orchestrator_default / worker_default du Free (Bolt) ; seule Olivia change.

| tâche | 05/12 (Pro/Team, réf.) | Free, Olivia Bolt | Free, Olivia Sonnet |
|---|---|---|---|
| marcus/design | 2.62 $ (opus) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| marcus/patch | 1.59 $ (sonnet) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| olivia/generate_uc | 1.19 $ (opus) | 0.00 $ (bolt) | 0.55 $ (sonnet, mesuré) |
| marcus/wbs | 1.05 $ (sonnet) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| marcus/gap | 0.78 $ (sonnet) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| emma/analyze | 0.65 $ (opus) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| elena/spec | 0.58 $ (sonnet) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| aisha/spec | 0.40 $ (sonnet) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| emma/fix_instructions | 0.33 $ (sonnet) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| sophie/extract_br | 0.24 $ (opus) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| jordan/spec | 0.19 $ (sonnet) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| lucas/sds_strategy | 0.18 $ (sonnet) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| sophie/chat_openui | 0.15 $ (sonnet) | 0.00 $ (bolt) | 0.00 $ (bolt) |
| emma/write_sds | 0.00 $ (script) | 0.00 $ (script) | 0.00 $ (script) |
| **total** | **9.95 $** | **0.00 $** | **0.55 $** |

Pour mémoire, estimation F3 d'Olivia sur Sonnet (jetons d'Opus × prix Sonnet) : 0.5929 $ ; mesuré G5 : 0.5472 $.
