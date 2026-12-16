"""Exécution 200 (16/12/2026) : le lot 5 d'Elena a été coupé à 64 000 jetons de sortie sur Sonnet 5.5
(lots de 6 UC produisant 42 000 à 64 000 jetons). Même cas que le WBS le 07/12 (Vauclerc, lot 2) :
la limite passe à 128 000, valeur acceptée par l'API Sonnet 5.5 (vérifiée le 07/12 pour `marcus/wbs`)."""
from app.services.llm_router_service import get_llm_router


def test_limite_de_sortie_d_un_lot_d_elena_est_128000():
    assert get_llm_router().get_max_tokens_for_agent("qa_spec_lot") == 128000
