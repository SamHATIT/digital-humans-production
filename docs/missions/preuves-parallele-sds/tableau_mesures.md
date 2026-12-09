| phase | fournisseur | plafond | durée murale (s) | appels | jetons entrée | jetons sortie | débit agrégé (j/s) | coût ($) | cache lu / écrit | qualité |
|---|---|---|---|---|---|---|---|---|---|---|
| wbs | anthropic | 4 | 1435.7 | 16 | 292554 | 479549 | 334.0 | 5.58 (contrôle 5.52) | 195715 / 39143 | 10 lots, 350 tâches, reprises 0, compléments 0, manquants {} |
| wbs | spark | 1 | 2869.2 | 10 | 220195 | 204829 | 71.4 | 0 (local) | préfixe vLLM : 219648 jetons trouvés sur 220195 demandés | 10 lots, 125 tâches, reprises 0, compléments 0, manquants {} |
| wbs | spark | 4 | 1735.7 | 10 | 220195 | 196951 | 113.5 | 0 (local) | préfixe vLLM : 1024 jetons trouvés sur 220195 demandés | 10 lots, 120 tâches, reprises 0, compléments 0, manquants {} |
| wbs | spark | 4 sans amorce | 1543.1 | 10 | 220195 | 193903 | 125.7 | 0 (local) | préfixe vLLM : 1152 jetons trouvés sur 220195 demandés | 10 lots, 121 tâches, reprises 0, compléments 0, manquants {} |
| sections | spark | 1 | 1740.7 | 5 | 99550 | 80727 | 46.4 | 0 (local) | préfixe vLLM : 768 jetons trouvés sur 99550 demandés | 5 lots, 264047 caractères, 95 UC distincts cités sur 95 |
| sections | spark | 4 | 898.5 | 5 | 99550 | 70356 | 78.3 | 0 (local) | préfixe vLLM : 99328 jetons trouvés sur 99550 demandés | 5 lots, 226285 caractères, 95 UC distincts cités sur 95 |
| sections | spark | 8 | 1024.6 | 5 | 99550 | 71779 | 70.1 | 0 (local) | préfixe vLLM : 768 jetons trouvés sur 99550 demandés | 5 lots, 235456 caractères, 95 UC distincts cités sur 95 |
| sections | spark | 4 sans amorce | 920.4 | 5 | 99550 | 74929 | 81.4 | 0 (local) | préfixe vLLM : 99328 jetons trouvés sur 99550 demandés | 5 lots, 237351 caractères, 95 UC distincts cités sur 95 |
| uc | spark | 1 | 2737.9 | 15 | 30014 | 99515 | 36.3 | 0 (local) | préfixe vLLM : 28928 jetons trouvés sur 30014 demandés | 15 lots, 79 UC, lots sans UC : aucun |
| uc | spark | 4 | 1349.9 | 15 | 30014 | 102144 | 75.7 | 0 (local) | préfixe vLLM : 1664 jetons trouvés sur 30014 demandés | 15 lots, 78 UC, lots sans UC : aucun |
| uc | spark | 8 | 1209.4 | 15 | 30014 | 101395 | 83.8 | 0 (local) | préfixe vLLM : 28928 jetons trouvés sur 30014 demandés | 15 lots, 81 UC, lots sans UC : aucun |
