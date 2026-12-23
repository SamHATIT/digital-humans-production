"""S4 / S7 (23/12/2026) — noms et nombre des cas d'usage d'Olivia.

Constat (exécutions 201, 202, 204, lecture seule) : les lots d'Olivia partent en parallèle sans se
lire. Chacun nommait donc les objets à sa façon (`Vehicle__c` / `Vehicule__c`, `Visit__c` /
`Visite__c`, `Geste_Commercial__c` / `Commercial_Gesture__c`), et une partie des `sf_needs`
n'avait pas de nom.

1. **Registre** (:class:`RegistreNoms`), sans modèle : une fois tous les lots enregistrés, deux noms
   dont les mots se traduisent l'un l'autre deviennent un seul, partout dans les cas.
2. **Regroupement** : les noms qui restent sont soumis en un appel court à Olivia, qui dit lesquels
   désignent le même objet. Elle ne peut que réunir des noms déjà employés (:func:`lire_groupes`) ;
   essayé d'abord en fixant les noms AVANT les lots, écarté : le modèle listait statuts et canaux
   comme des objets et aurait gonflé la conception (rejeu de la 202 sur Bolt, 23/12/2026).
3. **Besoins sans nom** : redemandés une fois par l'agent (:func:`besoins_sans_nom`) ; ceux qui
   restent sont signalés, jamais inventés ici.
4. **Nombre de cas** : maximum par exigence choisi par le client (1 à 3, 2 par défaut).

Prudence : renommer à tort confond deux objets. On ne touche qu'aux noms personnalisés
(`__c`, `__mdt`, `__e`), à suffixe égal, et deux noms sont égaux seulement si chaque mot différent
de l'un est la traduction DIRECTE d'un mot de l'autre : « sinistre » et « réclamation » se
traduisent tous deux « claim », ils restent distincts.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.services.rapprochement_objets import _LEXIQUE, _VIDES, _mots_bruts, _singulier, concepts

logger = logging.getLogger(__name__)

# ── S7 : nombre de cas par exigence ─────────────────────────────────────────

CAS_PAR_EXIGENCE_CHOIX = (1, 2, 3)
CAS_PAR_EXIGENCE_DEFAUT = 2      # Sam, 23/12/2026, 19 h 14
CLE_CHOIX = "cas_par_exigence"
PORTE_EXIGENCES = "after_br_extraction"


def valider_cas_par_exigence(valeur: Any) -> int:
    """Le choix du client, ou ``ValueError`` : hors de 1 à 3, rien n'est deviné."""
    if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur not in CAS_PAR_EXIGENCE_CHOIX:
        raise ValueError(f"nombre de cas par exigence refusé : {valeur!r} (attendu 1, 2 ou 3)")
    return valeur


def cas_par_exigence_de(historique: Optional[Iterable[dict]]) -> int:
    """Le choix tracé à la dernière validation des exigences ; le défaut s'il n'y en a pas."""
    for d in reversed(list(historique or [])):
        if isinstance(d, dict) and d.get("gate") == PORTE_EXIGENCES:
            return (valider_cas_par_exigence(d[CLE_CHOIX]) if d.get(CLE_CHOIX) is not None
                    else CAS_PAR_EXIGENCE_DEFAUT)
    return CAS_PAR_EXIGENCE_DEFAUT


# ── S4 : noms ───────────────────────────────────────────────────────────────

NOM_PERSONNALISE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*?__(c|mdt|e)$", re.IGNORECASE)
_DANS_TEXTE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*?)__(c|mdt|e|r)\b", re.IGNORECASE)


def _mots(nom: str) -> frozenset:
    return frozenset(_singulier(m) for m in _mots_bruts(nom) if m not in _VIDES)


def _traduction(mot: str) -> Tuple[str, ...]:
    return _LEXIQUE.get(mot, ())


def meme_concept(a: frozenset, b: frozenset) -> bool:
    """Deux ensembles de mots désignent-ils le même objet ? (voir « Prudence » en tête)."""
    if not a or not b:
        return False
    if a == b:
        return True

    def couvert(mot: str, seuls: frozenset, autre: frozenset) -> bool:
        trad = _traduction(mot)
        return bool(trad and set(trad) <= autre) or any(mot in _traduction(m) for m in seuls)

    seuls_a, seuls_b = a - b, b - a
    # Un mot en plus d'un seul côté change l'objet (Order / Order_Line).
    if not seuls_a or not seuls_b:
        return False
    return (all(couvert(m, seuls_b, b) for m in seuls_a)
            and all(couvert(m, seuls_a, a) for m in seuls_b))


class RegistreNoms:
    """Un nom par objet personnalisé, pour toute l'exécution : le premier rencontré l'emporte. Un nom
    rejoint un objet s'il est compatible avec TOUS les noms déjà réunis (sinon « claim » réunirait
    « sinistre » et « réclamation »)."""

    def __init__(self):
        #: (nom retenu, suffixe, noms réunis)
        self._groupes: List[Tuple[str, str, List[frozenset]]] = []
        self._connus: Dict[str, str] = {}
        self.renommes: Dict[str, str] = {}

    def nom(self, nom: str) -> str:
        """Le nom retenu pour ``nom`` ; ``nom`` lui-même s'il est standard ou nouveau."""
        n = (nom or "").strip()
        if not NOM_PERSONNALISE.match(n):
            return nom
        cle = n.lower()
        if cle not in self._connus:
            suffixe, mots = cle.rsplit("__", 1)[1], _mots(n)
            memes = [g for g in self._groupes if g[1] == suffixe]
            groupe = next((g for g in memes if all(meme_concept(mots, m) for m in g[2])), None)
            if groupe is None:
                groupe = (n, suffixe, [])
                self._groupes.append(groupe)
            groupe[2].append(mots)
            self._connus[cle] = groupe[0]
        retenu = self._connus[cle]
        if retenu != n:
            self.renommes[n] = retenu
        return retenu

    def observer(self, ucs: Iterable[dict]) -> List[str]:
        """Enregistre les objets des cas, dans l'ordre ; rend les noms retenus."""
        for uc in ucs or []:
            for nom in objets_personnalises(uc) if isinstance(uc, dict) else []:
                self.nom(nom)
        return list(dict.fromkeys(self._connus.values()))

    def reunir(self, groupes: Iterable[dict]) -> None:
        """Applique les regroupements validés par :func:`lire_groupes`."""
        for g in groupes or []:
            for ancien in g["same"]:
                for cle, retenu in list(self._connus.items()):
                    if retenu == ancien:
                        self._connus[cle] = g["keep"]
                for source, cible in list(self.renommes.items()):
                    if cible == ancien:
                        self.renommes[source] = g["keep"]
                self.renommes[ancien] = g["keep"]

    def _texte(self, texte: str) -> str:
        def remplacer(m: "re.Match") -> str:
            base, suffixe = m.group(1), m.group(2)
            relation = suffixe.lower() == "r"
            complet = f"{base}__{'c' if relation else suffixe}"
            retenu = self._connus.get(complet.lower())
            if not retenu or retenu == complet:
                return m.group(0)
            return retenu.rsplit("__", 1)[0] + "__r" if relation else retenu
        # Un champ (`Objet__c.Champ__c`) n'est pas un objet : le nom après un point est laissé.
        return _DANS_TEXTE.sub(
            lambda m: m.group(0) if m.start() and texte[m.start() - 1] == "." else remplacer(m), texte)

    def _parcourir(self, v: Any) -> Any:
        if isinstance(v, str):
            return self._texte(v)
        if isinstance(v, list):
            return [self._parcourir(x) for x in v]
        if isinstance(v, dict):
            return {k: self._parcourir(x) for k, x in v.items()}
        return v

    def appliquer(self, uc: dict) -> dict:
        """Le cas avec les noms retenus : objets, besoins, champs et textes. Seuls les noms déclarés
        comme OBJETS entrent au registre ; un nom vu seulement dans un texte n'en crée pas."""
        if not isinstance(uc, dict):
            return uc
        for nom in objets_personnalises(uc):
            self.nom(nom)
        uc = self._parcourir(uc)
        for cle in ("sf_objects", "sf_needs"):
            if isinstance(uc.get(cle), list):
                uniques: List[Any] = []
                for x in uc[cle]:
                    if x not in uniques or (isinstance(x, dict) and not x.get("name")):
                        uniques.append(x)
                uc[cle] = uniques
        return uc


def objets_personnalises(uc: dict) -> List[str]:
    noms = [o for o in uc.get("sf_objects") or [] if isinstance(o, str)]
    noms += [n["name"] for n in uc.get("sf_needs") or []
             if isinstance(n, dict) and n.get("type") == "CustomObject" and isinstance(n.get("name"), str)]
    return [n.strip() for n in noms if NOM_PERSONNALISE.match(n.strip())]


def contexte_des_noms(ucs: Iterable[dict], registre: RegistreNoms) -> Dict[str, List[str]]:
    """Nom retenu → titres des cas qui l'emploient : de quoi juger sans relire les cas."""
    sortie: Dict[str, List[str]] = {}
    for uc in ucs or []:
        if isinstance(uc, dict):
            for nom in dict.fromkeys(registre.nom(o) for o in objets_personnalises(uc)):
                sortie.setdefault(nom, []).append(str(uc.get("title") or uc.get("id") or ""))
    return sortie


def noms_distincts(ucs: Iterable[dict], registre: RegistreNoms, lot_de: Optional[Dict[str, Any]] = None) -> set:
    """Paires de noms employées dans un même lot : le même auteur, dans la même réponse, a distingué
    ces deux objets. ``lot_de`` : exigence → lot ; à défaut, l'exigence elle-même."""
    par_lot: Dict[Any, set] = {}
    for uc in ucs or []:
        if isinstance(uc, dict):
            br = uc.get("parent_br") or uc.get("id")
            par_lot.setdefault((lot_de or {}).get(br, br), set()).update(
                registre.nom(o) for o in objets_personnalises(uc))
    return {frozenset((a, b)) for noms in par_lot.values() for a in noms for b in noms if a != b}


def _precise(a: str, b: str) -> bool:
    """L'un des noms précise l'autre (`Driver` / `Driver_Report`, `Grid` / `Grid_Tier`) : une table et
    ses lignes, son journal ou son plan, pas un doublon."""
    ca, cb = concepts(a), concepts(b)
    return ca != cb and (ca <= cb or cb <= ca)


def _apparentes(a: str, b: str) -> bool:
    """Au moins un mot commun : le même, sa traduction, ou la même racine de quatre lettres
    (`Geste` / `Gesture`). Sans cela, rien dans les noms n'appuie la réponse du modèle."""
    if concepts(a) & concepts(b):
        return True
    return any(x[:4] == y[:4] for x in _mots(a) for y in _mots(b) if len(x) > 3 and len(y) > 3)


def lire_groupes(contenu: Any, noms: Iterable[str], distincts: Iterable[frozenset] = ()) -> List[Dict[str, Any]]:
    """Les regroupements acceptables de la réponse d'Olivia. ``ValueError`` si la forme n'est pas celle
    demandée. Un nom absent de la liste soumise, d'un autre suffixe ou déjà pris est écarté : le
    modèle réunit des objets existants, il n'en crée pas. Deux noms du même lot (``distincts``) ou
    dont l'un précise l'autre ou sans mot apparenté ne sont jamais réunis, quoi qu'il réponde :
    confondre deux objets est pire que laisser un doublon. Chaque refus est au journal."""
    brut = contenu.get("groups") if isinstance(contenu, dict) else None
    if not isinstance(brut, list):
        raise ValueError("regroupement illisible : liste `groups` absente")
    connus, pris, sortie, distincts = set(noms), set(), [], set(distincts)
    for g in brut:
        garde = g.get("keep") if isinstance(g, dict) else None
        if not isinstance(garde, str) or garde not in connus or garde in pris:
            logger.warning(f"[S4] regroupement écarté (nom à garder inconnu ou déjà pris) : {g!r}")
            continue
        suffixe = garde.lower().rsplit("__", 1)[1]
        memes = []
        for n in g.get("same") or []:
            if n == garde:
                continue
            if (isinstance(n, str) and n in connus and n not in pris and n not in memes
                    and n.lower().rsplit("__", 1)[1] == suffixe
                    and not any(frozenset((n, x)) in distincts or _precise(n, x) or not _apparentes(n, x)
                                for x in [garde, *memes])):
                memes.append(n)
            else:
                logger.warning(f"[S4] nom écarté du regroupement de {garde} : {n!r}")
        if memes:
            pris.update([garde, *memes])
            sortie.append({"keep": garde, "same": memes})
    return sortie


def besoins_sans_nom(ucs: Iterable[dict]) -> List[Tuple[dict, int]]:
    """(cas, rang) de chaque `sf_needs` sans nom."""
    return [(uc, i) for uc in ucs or [] if isinstance(uc, dict)
            for i, n in enumerate(uc.get("sf_needs") or [])
            if isinstance(n, dict) and not str(n.get("name") or "").strip()]


_NOM_API = re.compile(r"^[A-Za-z][A-Za-z0-9_]{1,79}$")


def completer_noms(ucs: Iterable[dict], reponse: Any) -> int:
    """Pose les noms redemandés, marqués ``proposed`` (choisis par Olivia, absents de l'exigence).
    Un nom invalide ou égal au type est refusé. Rend le nombre de besoins encore sans nom."""
    donnes = {}
    for x in (reponse.get("names") if isinstance(reponse, dict) else None) or []:
        if isinstance(x, dict) and str(x.get("i")).isdigit():
            donnes[(str(x.get("uc")), int(x["i"]))] = str(x.get("name") or "").strip()
    reste = 0
    for uc, i in besoins_sans_nom(list(ucs)):
        besoin = uc["sf_needs"][i]
        nom = donnes.get((str(uc.get("id")), i), "")
        if _NOM_API.match(nom) and nom.lower() != str(besoin.get("type") or "").lower():
            besoin.update(name=nom, proposed=True)
        else:
            reste += 1
    return reste


def exigences_au_dessus(ucs: Iterable[dict], maximum: int) -> Dict[str, int]:
    """Exigences qui ont reçu plus de cas que le maximum choisi."""
    comptes: Dict[str, int] = {}
    for uc in ucs or []:
        br = uc.get("parent_br") if isinstance(uc, dict) else None
        if br:
            comptes[br] = comptes.get(br, 0) + 1
    return {br: n for br, n in comptes.items() if n > maximum}
