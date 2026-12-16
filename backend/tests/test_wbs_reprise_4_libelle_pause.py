"""Mission WBS reprise (16/12/2026), §4 — le texte de la pause au plafond nomme l'agent par son prénom.

Constat (studio, exécution 200, fil du 16/12 à 13:42:36) : « l'appel suivant de ba est estimé à 192
crédits » — `pause_opus.attendre_decision` écrivait l'`agent_type` brut. Correctif : prénom via
`PRENOMS` (« d’Olivia »), dans la demande, la relance et le message sans réponse.
"""
from app.services import pause_opus


def test_textes_du_plafond_nomment_olivia():
    t = pause_opus.textes_plafond({"consommes": 1234, "plafond": 1403}, "ba", 192, 23, pause_opus.reglages())
    assert "l'appel suivant d’Olivia est estimé à 192 crédits" in t["demande"]
    assert "l'appel d’Olivia attend toujours" in t["relance"]
    assert "l'appel d’Olivia et la suite passent sur Sonnet" in t["sans_reponse"]
    assert not any(" ba " in v or "de ba" in v for v in t.values())


def test_controle_negatif_agent_inconnu_ou_absent_n_est_pas_devine():
    r = pause_opus.reglages()
    assert "l'appel suivant de Marcus" in pause_opus.textes_plafond(
        {"consommes": 1, "plafond": 2}, "architect", 5, 4, r)["demande"]
    assert "l'appel suivant de l’agent" in pause_opus.textes_plafond(
        {"consommes": 1, "plafond": 2}, None, 5, 4, r)["demande"]
    # un agent_type sans prénom reste tel quel (rien n'est inventé)
    assert "l'appel suivant de juge_qualite" in pause_opus.textes_plafond(
        {"consommes": 1, "plafond": 2}, "juge_qualite", 5, 4, r)["demande"]
