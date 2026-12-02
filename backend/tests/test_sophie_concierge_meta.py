"""Sophie concierge (chat du site) : le bloc [META] ne doit jamais apparaître au visiteur.

25/11/2026 (retour de Sam) : avec max_tokens 500, les réponses étaient coupées et
le bloc META, écrit en dernier, arrivait tronqué ; l'ancienne regex exigeait un
bloc complet en fin de texte, ne le reconnaissait plus, et le visiteur voyait
« [META]{"intent":... » brut. Test écrit le 02/12 au moment du commit : il échoue
sur le code de ba84714 (cas 1 et 2) et passe sur le correctif.
"""
from app.services.sophie_concierge_service import _split_message_and_meta


def test_meta_tronque_invisible_et_champs_recuperes():
    brut = 'Bonjour, merci pour votre message.\n[META]{"intent":"enterprise","email":"dir@acme.fr","next_ac'
    texte, meta = _split_message_and_meta(brut)
    assert texte == "Bonjour, merci pour votre message."
    assert "[META" not in texte
    assert meta.get("intent") == "enterprise"
    assert meta.get("email") == "dir@acme.fr"


def test_marqueur_lui_meme_coupe():
    texte, meta = _split_message_and_meta("Bonjour.\n[MET")
    assert texte == "Bonjour."
    assert meta == {}


def test_meta_complet_inchange():
    # Contrôle négatif : le cas nominal se comporte comme avant le correctif.
    brut = 'Avec plaisir.\n[META]{"intent":"curious","email":"","next_action":"ask_more"}'
    texte, meta = _split_message_and_meta(brut)
    assert texte == "Avec plaisir."
    assert meta == {"intent": "curious", "email": "", "next_action": "ask_more"}


def test_sans_meta_texte_intact():
    texte, meta = _split_message_and_meta("Une réponse sans bloc.")
    assert texte == "Une réponse sans bloc."
    assert meta == {}
