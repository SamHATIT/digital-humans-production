# Complément n° 2 à la mission WBS — reprise unique d'un appel emballé (décision de Sam, 07/12/2026, 13 h 57)

Constat : rejeu n° 2 de 196 sur Bolt, passe Aisha coupée à 64 000 jetons après une quarantaine de minutes ; rejouée
seule, elle finit en 50-75 s avec 10-11 tâches (`preuves-wbs/diagnostic_passes/aisha*.txt`). Bolt s'emballe parfois
(répétition jusqu'à la limite). Avec la règle actuelle, une seule sortie emballée fait échouer tout le WBS — donc
l'exécution du client.

Décision de Sam : « oui » à la proposition de Claude : rejouer une seule fois un appel coupé, avec un plafond de
sortie plus bas, pour qu'une boucle soit coupée en quelques minutes au lieu de 40 (comme le faisait l'atelier).

Autres décisions de Sam du même moment, pour mémoire (rien à coder ici) : le délai du job d'architecture passe à
10 800 s dans le profil de test du studio (Claude le pose à la bascule) ; les 56 tests d'intégration d'Elena sont
gardés pour Vauclerc, Sam jugera sur pièces.

## À faire

1. **Plafond de sortie par appel du WBS** (passes, sous-passes, et lots de conception : même risque) : fixe-le à
   partir des jetons de sortie réellement mesurés sur l'essai 3 (`settled … tokens=(entrée, sortie)` dans la console,
   ou `llm_interactions`) : par exemple ~2 × le plus gros appel légitime, motivé dans le rapport. Il doit rester
   **réglable par la config** (`llm_routing.yaml` ou équivalent du routage par tâche), pas en dur. Vérifier qu'aucun
   appel légitime de l'essai 3 ne l'aurait dépassé.
2. **Une reprise, une seule** : si un appel est coupé (`SortieTronqueeError` / fin de sortie sur la limite), il est
   rejoué une fois, avec la même entrée ; la reprise est journalisée (mode avec suffixe `_r`, ≤ 20 caractères) et
   comptée dans `metadata`. Seconde coupure → `WbsIncompletError` qui nomme l'appel. Jamais de sortie coupée acceptée.
3. **Tests rouges d'abord** : coupure puis succès → WBS produit, 1 reprise comptée ; double coupure → erreur nommée ;
   plafond lu dans la config (contrôle négatif : valeur illisible refusée, pas de repli silencieux).
4. **Vérification proportionnée** : pas de rejeu complet. Un appel réel à Bolt avec un plafond volontairement très bas
   doit montrer que la coupure est bien détectée sur Bolt (fin de sortie « length ») ; le reste par les tests.
5. Suites WBS et fusion vertes ; rapport `RAPPORT_WBS_PASSES.md` mis à jour (section « Complément reprise », et les
   5 lignes pour Sam : y dire aussi le résultat du complément Jordan) ; commits.

Interdits et règles : ceux de `MISSION_WBS_PASSES.md` §3.
