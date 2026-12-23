"""B3 d (23/12/2026) — écrire au journal un texte long sans qu'il soit coupé.

Constat (exécuté) : `journald` coupe toute ligne de plus de 49 152 octets (`LineMax`, 48 Kio par défaut)
en morceaux sans repère ; c'est l'origine du « journal du worker tronqué à 48 Ko » du BUILD du 15/11, dont
le résultat tenait sur une seule ligne. On découpe donc avant lui, en parties numérotées.
"""
import logging
from typing import List

#: En octets, sous la limite de journald, avec la place de l'horodatage et du niveau.
TAILLE_PARTIE = 40_000


def decouper(texte: str, taille: int = TAILLE_PARTIE) -> List[str]:
    """Parties d'au plus ``taille`` octets en UTF-8, sans couper un caractère. Recollées, elles redonnent
    le texte exact."""
    brut, parties, debut = texte.encode("utf-8"), [], 0
    while debut < len(brut):
        fin = min(debut + taille, len(brut))
        while fin < len(brut) and brut[fin] & 0xC0 == 0x80:  # au milieu d'un caractère
            fin -= 1
        parties.append(brut[debut:fin].decode("utf-8"))
        debut = fin
    return parties or [""]


def journaliser(logger: logging.Logger, niveau: int, titre: str, texte: str, taille: int = TAILLE_PARTIE) -> None:
    parties = decouper(texte, taille)
    for i, partie in enumerate(parties, 1):
        logger.log(niveau, "%s%s : %s", titre, f" [{i}/{len(parties)}]" if len(parties) > 1 else "", partie)
