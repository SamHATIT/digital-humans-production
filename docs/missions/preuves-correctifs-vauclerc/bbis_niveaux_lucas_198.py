"""B bis — taille de l'entrée de Lucas sur 198 à chaque niveau de réduction (prompt rendu complet).
usage (depuis backend/) : python ../docs/missions/preuves-correctifs-vauclerc/bbis_niveaux_lucas_198.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.path.insert(0, ".")
from donnees_196 import contexte_198
import b_mesure_entrees as b
from app.services import extraits_experts as ee
from agents.roles.salesforce_trainer import get_sds_strategy_prompt_extrait, LIMITE_LUCAS
ctx = contexte_198()
c = dict(b.entree_orchestrateur(ctx), focus="training_adoption")
print(f"limite de Lucas : {LIMITE_LUCAS:,} car. ; avant tout correctif (f711501) : 268,186 car. ≈ 116,603 jetons")
for n in ee.NIVEAUX:
    t = get_sds_strategy_prompt_extrait(*ee.parties(c, "training_adoption", niveau=n))
    ac = b.manquants(t, [a for u in ctx["use_cases"] for a in u.get("acceptance_criteria") or []])
    print(f"niveau {n} : {len(t):>8,} car. ≈ {len(t) / b.RATIO:>7,.0f} jetons ; critères manquants : {len(ac)} ; "
          f"{'tient dans la limite' if len(t) <= LIMITE_LUCAS else 'au-dessus de la limite'} (le premier qui tient est envoyé)")
