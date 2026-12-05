# F3.1 — Étude par tâche, sortie brute du script

Lignes llm_interactions lues : 2365 (ids 1–2375)  
Vérification de la correction de comptage contre credit_transactions : 442 lignes jointes, 442 égales (sortie_llm = tokens_output − tokens_input), 0 écarts.

Valeurs brutes en jetons. « tronq. c » = certaine (facture), « tronq. p » = probable (sortie sur plafond rond, sans facture jointe). « non séparables » = lignes anciennes à tokens_input=0 où seul le total est connu : exclues des tailles et du coût. Coût = prix publics × jetons, sans cache (le cache mesuré sur credit_transactions est négligeable, voir rapport) ; « — » = modèle non tarifé (local ou ModelArk).

| agent/mode | classe | appels | échecs | entrée méd. | entrée p95 | entrée max | sortie méd. | sortie p95 | sortie max | durée méd. s | durée p95 s | tronq. c | tronq. p | non séparables | dont local | dont ModelArk | coût total $ | coût méd. $/appel |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| olivia/generate_uc | répétitif cadré | 1031 | 0 | 608 | 1 477 | 2 351 | 3 860 | 12 154 | 20 247 | 42 | 150 | 0 | 1 | 447 | 52 | 83 | 32.49 | 0.072 |
| raj/build_v2_phase1 | vérification | 324 | 118 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 76 | 0 | 0 | 307 | 25 | 0 | — | — |
| elena/test | répétitif cadré | 125 | 57 | 34 400 | 63 744 | 74 157 | 5 079 | 18 199 | 19 857 | 16 | 94 | 0 | 0 | 82 | 0 | 0 | 5.11 | 0.112 |
| marcus/design | raisonnement d'architecte | 109 | 0 | 13 733 | 30 001 | 41 459 | 22 338 | 84 364 | 106 825 | 244 | 561 | 1 | 0 | 14 | 18 | 12 | 39.18 | 0.515 |
| raj/build | vérification | 87 | 0 | — | — | — | — | — | — | 34 | 78 | 0 | 0 | 87 | 0 | 0 | — | — |
| sophie/extract_br | longue sortie structurée | 64 | 0 | 1 512 | 3 244 | 3 368 | 5 770 | 15 255 | 19 405 | 71 | 213 | 0 | 1 | 13 | 5 | 6 | 5.39 | 0.128 |
| diego/build | répétitif cadré | 63 | 4 | 3 281 | 3 492 | 3 511 | 15 974 | 24 871 | 32 000 | 106 | 157 | 12 | 1 | 17 | 0 | 0 | 7.25 | 0.165 |
| emma/analyze | longue sortie structurée | 56 | 0 | 20 101 | 31 834 | 37 088 | 15 129 | 55 942 | 64 082 | 220 | 422 | 0 | 2 | 17 | 5 | 6 | 12.92 | 0.400 |
| marcus/patch | longue sortie structurée | 48 | 0 | 10 400 | 37 357 | 44 250 | 10 554 | 49 607 | 61 104 | 129 | 434 | 0 | 2 | 0 | 15 | 15 | 4.62 | 0.174 |
| emma/fix_instructions | vérification | 47 | 0 | 2 455 | 3 791 | 4 347 | 9 236 | 44 099 | 81 558 | 124 | 428 | 0 | 0 | 0 | 12 | 11 | 5.95 | 0.187 |
| marcus/gap | raisonnement d'architecte | 43 | 0 | 46 062 | 112 253 | 167 786 | 23 952 | 51 274 | 70 792 | 205 | 455 | 0 | 0 | 13 | 6 | 4 | 15.22 | 0.745 |
| aisha/spec | longue sortie structurée | 39 | 0 | 9 410 | 35 074 | 35 255 | 16 290 | 43 807 | 45 728 | 158 | 373 | 0 | 3 | 11 | 4 | 3 | 5.54 | 0.219 |
| elena/spec | longue sortie structurée | 39 | 0 | 9 172 | 76 357 | 76 600 | 28 229 | 55 110 | 55 335 | 238 | 834 | 0 | 4 | 12 | 4 | 3 | 8.37 | 0.314 |
| jordan/spec | longue sortie structurée | 38 | 0 | 9 558 | 15 078 | 35 557 | 11 398 | 22 994 | 31 788 | 151 | 251 | 3 | 3 | 11 | 4 | 3 | 2.94 | 0.152 |
| lucas/sds_strategy | longue sortie structurée | 38 | 0 | 6 987 | 11 018 | 29 475 | 13 723 | 42 804 | 49 416 | 143 | 474 | 2 | 1 | 11 | 4 | 3 | 3.39 | 0.171 |
| emma/validate_batch | vérification | 37 | 0 | 24 466 | 27 691 | 28 445 | 45 826 | 99 656 | 99 954 | 0 | 0 | 0 | 0 | 9 | 0 | 0 | 22.70 | 0.761 |
| marcus/wbs | longue sortie structurée | 35 | 0 | 61 899 | 142 729 | 205 181 | 48 408 | 90 636 | 174 568 | 414 | 801 | 4 | 3 | 8 | 4 | 3 | 27.09 | 1.455 |
| emma/write_sds | mécanique | 34 | 0 | 0 | 9 979 | 43 782 | 0 | 93 063 | 106 710 | 1 | 879 | 0 | 1 | 9 | 19 | 0 | 5.15 | 0.845 |
| marcus/as_is | raisonnement d'architecte | 26 | 0 | 6 508 | 12 752 | 12 752 | 1 824 | 9 728 | 9 850 | 36 | 78 | 0 | 0 | 14 | 3 | 0 | 1.00 | 0.055 |
| emma/validate | vérification | 24 | 0 | 4 358 | 6 006 | 6 638 | 5 428 | 23 052 | 47 045 | 86 | 1 008 | 0 | 0 | 8 | 0 | 0 | 2.32 | 0.095 |
| sophie/chat_openui | conversation | 15 | 0 | 3 796 | 5 990 | 6 445 | 600 | 2 169 | 2 240 | 14 | 17 | 0 | 0 | 0 | 8 | 0 | 0.15 | 0.020 |
| zara/build | répétitif cadré | 11 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 95 | 105 | 0 | 0 | 10 | 0 | 0 | 0.00 | 0.000 |
| marcus/chat_openui | conversation | 8 | 0 | 3 444 | 4 238 | 4 260 | 665 | 2 851 | 4 000 | 19 | 35 | 0 | 0 | 0 | 8 | 0 | — | — |
| emma/analyze_cluster | répétitif cadré | 7 | 0 | 28 615 | 128 114 | 136 912 | 2 588 | 5 325 | 5 501 | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 1.09 | 0.125 |
| emma/analyze_digest | longue sortie structurée | 7 | 0 | 3 706 | 7 208 | 7 437 | 14 452 | 51 471 | 54 890 | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 1.85 | 0.228 |
| emma/write_sds_full | longue sortie structurée | 4 | 0 | 71 298 | 73 588 | 73 842 | 228 570 | 234 713 | 235 395 | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 7.28 | 3.642 |
| marcus/chat_openui_corr | conversation | 2 | 0 | 4 448 | 4 607 | 4 625 | 717 | 719 | 719 | 11 | 13 | 0 | 0 | 0 | 2 | 0 | — | — |
| marcus/fix_gaps | raisonnement d'architecte | 2 | 0 | 19 648 | 20 028 | 20 070 | 27 515 | 29 421 | 29 633 | 292 | 305 | 0 | 0 | 0 | 0 | 0 | 1.57 | 0.786 |
| emma/validate_report | vérification | 1 | 0 | — | — | — | — | — | — | 0 | 0 | 0 | 0 | 1 | 0 | 0 | — | — |
| test/build | non classé | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | — | — | 0 | 0 | 0 | 1 | 0 | — | — |

## Agrégat par classe de tâche

| classe | tâches (agent/mode) | appels | sortie méd. | sortie p95 | coût total $ |
|---|---|---|---|---|---|
| longue sortie structurée | aisha/spec, elena/spec, emma/analyze, emma/analyze_digest, emma/write_sds_full, jordan/spec, lucas/sds_strategy, marcus/patch, marcus/wbs, sophie/extract_br | 368 | 12 734 | 58 974 | 79.39 |
| raisonnement d'architecte | marcus/as_is, marcus/design, marcus/fix_gaps, marcus/gap | 180 | 20 739 | 77 869 | 56.97 |
| répétitif cadré | diego/build, elena/test, emma/analyze_cluster, olivia/generate_uc, zara/build | 1237 | 4 042 | 16 000 | 45.94 |
| vérification | emma/fix_instructions, emma/validate, emma/validate_batch, emma/validate_report, raj/build, raj/build_v2_phase1 | 520 | 8 677 | 88 209 | 30.97 |
| mécanique | emma/write_sds | 34 | 0 | 93 063 | 5.15 |
| conversation | marcus/chat_openui, marcus/chat_openui_corr, sophie/chat_openui | 25 | 704 | 2 220 | 0.15 |
| non classé | test/build | 1 | 0 | 0 | 0.00 |

## Coût par tâche des SDS complets sur Anthropic (modèles 5.5 : Opus 5.5 / Sonnet 5.5)

### Exécution 182 — total 5.64 $ (prix publics, sans cache)

| agent/mode | appels | entrée | sortie | modèle(s) | coût $ | part |
|---|---|---|---|---|---|---|
| marcus/wbs | 1 | 81 354 | 64 000 | claude-opus-5-5 | 1.61 | 28 % |
| marcus/design | 2 | 58 440 | 56 017 | claude-opus-5-5 | 1.35 | 24 % |
| marcus/gap | 1 | 64 714 | 26 302 | claude-opus-5-5 | 0.78 | 14 % |
| elena/spec | 1 | 14 465 | 43 518 | claude-sonnet-5-5 | 0.46 | 8 % |
| olivia/generate_uc | 10 | 14 358 | 28 834 | claude-sonnet-5-5 | 0.32 | 6 % |
| aisha/spec | 1 | 15 186 | 18 867 | claude-sonnet-5-5 | 0.22 | 4 % |
| marcus/as_is | 1 | 12 752 | 7 798 | claude-opus-5-5 | 0.21 | 4 % |
| jordan/spec | 1 | 15 146 | 16 000 | claude-sonnet-5-5 | 0.19 | 3 % |
| emma/analyze | 1 | 17 542 | 15 075 | claude-sonnet-5-5 | 0.19 | 3 % |
| lucas/sds_strategy | 1 | 10 650 | 14 027 | claude-sonnet-5-5 | 0.16 | 3 % |
| emma/fix_instructions | 1 | 2 027 | 7 258 | claude-sonnet-5-5 | 0.08 | 1 % |
| sophie/extract_br | 1 | 2 909 | 7 014 | claude-sonnet-5-5 | 0.08 | 1 % |
| emma/write_sds | 1 | 0 | 0 | build_sds (no LLM) | 0.00 | 0 % |

### Exécution 186 — total 9.49 $ (prix publics, sans cache)

| agent/mode | appels | entrée | sortie | modèle(s) | coût $ | part |
|---|---|---|---|---|---|---|
| marcus/design | 2 | 71 418 | 120 378 | claude-opus-5-5 | 2.69 | 28 % |
| marcus/wbs | 1 | 145 649 | 64 000 | claude-opus-5-5 | 1.86 | 20 % |
| marcus/gap | 1 | 120 417 | 36 646 | claude-opus-5-5 | 1.21 | 13 % |
| olivia/generate_uc | 15 | 22 451 | 47 994 | claude-opus-5-5 | 1.05 | 11 % |
| emma/analyze | 1 | 30 133 | 25 110 | claude-opus-5-5 | 0.62 | 7 % |
| elena/spec | 1 | 14 239 | 54 662 | claude-sonnet-5-5 | 0.58 | 6 % |
| aisha/spec | 1 | 14 961 | 32 015 | claude-sonnet-5-5 | 0.35 | 4 % |
| emma/fix_instructions | 1 | 2 403 | 13 851 | claude-opus-5-5 | 0.29 | 3 % |
| marcus/as_is | 1 | 12 752 | 9 850 | claude-opus-5-5 | 0.25 | 3 % |
| sophie/extract_br | 1 | 2 842 | 10 071 | claude-opus-5-5 | 0.21 | 2 % |
| jordan/spec | 1 | 14 921 | 16 000 | claude-sonnet-5-5 | 0.19 | 2 % |
| lucas/sds_strategy | 1 | 10 440 | 16 000 | claude-sonnet-5-5 | 0.18 | 2 % |
| emma/write_sds | 1 | 0 | 0 | build_sds (no LLM) | 0.00 | 0 % |

### Exécution 196 — total 9.95 $ (prix publics, sans cache)

| agent/mode | appels | entrée | sortie | modèle(s) | coût $ | part |
|---|---|---|---|---|---|---|
| marcus/design | 2 | 71 377 | 116 570 | claude-opus-5-5 | 2.62 | 26 % |
| marcus/patch | 4 | 97 299 | 139 256 | claude-sonnet-5-5 | 1.59 | 16 % |
| olivia/generate_uc | 14 | 20 462 | 55 195 | claude-opus-5-5 | 1.19 | 12 % |
| marcus/wbs | 1 | 205 181 | 64 000 | claude-sonnet-5-5 | 1.05 | 11 % |
| marcus/gap | 1 | 167 786 | 43 971 | claude-sonnet-5-5 | 0.78 | 8 % |
| emma/analyze | 1 | 33 062 | 26 111 | claude-opus-5-5 | 0.65 | 7 % |
| elena/spec | 1 | 14 073 | 55 302 | claude-sonnet-5-5 | 0.58 | 6 % |
| aisha/spec | 1 | 14 795 | 36 700 | claude-sonnet-5-5 | 0.40 | 4 % |
| emma/fix_instructions | 2 | 5 416 | 32 111 | claude-sonnet-5-5 | 0.33 | 3 % |
| sophie/extract_br | 1 | 3 146 | 11 479 | claude-opus-5-5 | 0.24 | 2 % |
| jordan/spec | 1 | 14 755 | 16 000 | claude-sonnet-5-5 | 0.19 | 2 % |
| lucas/sds_strategy | 1 | 10 758 | 16 000 | claude-sonnet-5-5 | 0.18 | 2 % |
| sophie/chat_openui | 7 | 25 779 | 10 298 | claude-sonnet-5-5 | 0.15 | 2 % |
| emma/write_sds | 1 | 0 | 0 | build_sds (no LLM) | 0.00 | 0 % |

