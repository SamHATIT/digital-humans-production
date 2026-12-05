# F3.4 — olivia/generate_uc : Bolt contre Opus 5.5 (exécution 196), sortie brute de evaluer.py

| appel | modèle | JSON | fin | UC | champs complets | main_flow ≤ 6 | critères G/W/T ≤ 4 | auto. multiples | durée s | sortie (jetons) | Jaccard objets |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2339 | opus | oui | — | 2 | 2 | 2 | 2 | 0 | 107 | 2329 |  |
| 2339 | bolt | oui | stop | 2 | 2 | 2 | 0 | 0 | 26 | 738 | 0.70 |
| 2340 | opus | oui | — | 4 | 4 | 4 | 4 | 0 | 68 | 3449 |  |
| 2340 | bolt | oui | stop | 2 | 2 | 1 | 0 | 0 | 26 | 732 | 0.25 |
| 2342 | opus | oui | — | 3 | 3 | 3 | 3 | 0 | 64 | 2878 |  |
| 2342 | bolt | oui | stop | 2 | 2 | 2 | 0 | 0 | 16 | 494 | 0.29 |
| 2344 | opus | oui | — | 4 | 4 | 4 | 4 | 0 | 72 | 4078 |  |
| 2344 | bolt | oui | stop | 2 | 2 | 2 | 0 | 0 | 23 | 674 | 0.30 |
| 2345 | opus | oui | — | 7 | 7 | 7 | 7 | 0 | 104 | 7636 |  |
| 2345 | bolt | oui | stop | 6 | 6 | 6 | 0 | 0 | 57 | 1842 | 0.08 |
| 2346 | opus | oui | — | 3 | 3 | 3 | 3 | 3 | 63 | 3178 |  |
| 2346 | bolt | oui | stop | 2 | 2 | 2 | 0 | 0 | 27 | 861 | 0.17 |
| 2347 | opus | oui | — | 3 | 3 | 3 | 3 | 0 | 59 | 2392 |  |
| 2347 | bolt | NON Invalid \escape: line 83 column 40 (char 4230) | stop | — | — | — | — | — | 54 | 2209 | — |
| 2349 | opus | oui | — | 4 | 4 | 4 | 4 | 0 | 74 | 4441 |  |
| 2349 | bolt | oui | stop | 2 | 2 | 2 | 0 | 0 | 22 | 691 | 0.42 |
| 2351 | opus | oui | — | 6 | 6 | 6 | 6 | 0 | 98 | 7015 |  |
| 2351 | bolt | oui | stop | 3 | 3 | 3 | 0 | 0 | 30 | 825 | 0.05 |
| 2352 | opus | oui | — | 4 | 4 | 4 | 4 | 0 | 71 | 3412 |  |
| 2352 | bolt | oui | stop | 4 | 4 | 4 | 0 | 0 | 32 | 1080 | 0.27 |
| 2355 | opus | oui | — | 5 | 5 | 5 | 5 | 0 | 80 | 4910 |  |
| 2355 | bolt | oui | stop | 5 | 5 | 5 | 0 | 0 | 41 | 1368 | 0.00 |
| 2357 | opus | oui | — | 5 | 5 | 5 | 5 | 0 | 78 | 3288 |  |
| 2357 | bolt | oui | stop | 8 | 8 | 8 | 0 | 0 | 49 | 1937 | 0.32 |
| 2358 | opus | oui | — | 4 | 4 | 4 | 4 | 0 | 71 | 3414 |  |
| 2358 | bolt | oui | stop | 4 | 4 | 4 | 0 | 0 | 34 | 1110 | 0.00 |
| 2359 | opus | oui | — | 3 | 3 | 3 | 3 | 0 | 62 | 2775 |  |
| 2359 | bolt | oui | stop | 5 | 5 | 5 | 0 | 0 | 52 | 1796 | 0.33 |

## Totaux

- opus : JSON valides 14/14, UC 57, UC aux champs complets 57, durée médiane 72 s, somme 1070 s
- bolt : JSON valides 13/14, UC 47, UC aux champs complets 47, durée médiane 31 s, somme 489 s
- Jaccard moyen des objets Salesforce cités par BR (Opus / Bolt) : 0.25
opus titres en français 57 / 57  critères par UC (moy.) 3.65
bolt titres en français 0 / 47  critères par UC (moy.) 2.06
