"""Source de connaissance Salesforce : le RAG (Chroma) ou le coffre (fiches Markdown).

Mission « coffre derrière un interrupteur » (04/12/2026).

Interrupteur ``DH_SOURCE_CONNAISSANCE`` :

- ``rag`` (défaut, variable absente) : comportement d'avant la mission, à l'octet.
  Le coffre n'est ni lu ni vérifié.
- ``coffre`` : la connaissance générale Salesforce vient du coffre (BM25 sur les
  fiches). Les documents propres au projet viennent toujours de Chroma, filtre
  « privé ET ce projet » seulement. Une requête que le coffre ne couvre pas
  (couverture < seuil) est dite — journal, métadonnées, prompt — et n'est pas
  comblée par le RAG.
- ``mixte`` : documents du projet, puis fiches du coffre au-dessus du seuil de
  couverture, puis le RAG public (Chroma, reranking) pour les places restantes.

Toute autre valeur arrête le démarrage. En ``coffre`` ou ``mixte``,
``DH_COFFRE_PATH`` absent, introuvable ou sans fiche arrête le démarrage :
jamais de repli silencieux sur le RAG.

L'index (BM25, listes inversées en tableaux numpy) est construit une fois par
processus, sous verrou. La recherche est du calcul synchrone : les agents
l'appellent depuis leur thread (``asyncio.to_thread`` dans l'orchestrateur), et
un appelant ``async`` passe par :func:`rechercher_async`. Pas de C qui garde le
GIL ici (leçon OPS-01 sur ``chromadb.count``) : un thread suffit, le test
``test_recherche_ne_bloque_pas_la_boucle`` le prouve.
"""
from __future__ import annotations

import asyncio
import collections
import logging
import math
import os
import re
import resource
import threading
import time
from array import array
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

logger = logging.getLogger(__name__)

VARIABLE = "DH_SOURCE_CONNAISSANCE"
VARIABLE_CHEMIN = "DH_COFFRE_PATH"
VARIABLE_SEUIL = "DH_COFFRE_SEUIL_COUVERTURE"
MODES = ("rag", "coffre", "mixte")

# Seuil de couverture (part du poids IDF de la requête présent dans la meilleure
# fiche). Calibré sur les mesures K4 : voir docs/missions/RAPPORT_COFFRE_INTERRUPTEUR.md.
SEUIL_COUVERTURE_DEFAUT = 0.5
# Taille maximale de l'extrait d'une fiche (caractères), troncature dite.
EXTRAIT_MAX = 1500
# Sections gardées dans l'extrait, dans cet ordre. « Related » et « Source »
# sont retirées : la source est citée dans l'en-tête de l'extrait.
SECTIONS_GARDEES = ("Essentials", "Facts", "Edge cases and pitfalls", "Example")
# Fiches non indexées : rejetées par la vérification, pages d'index (listes de liens).
VERIFICATIONS_IGNOREES = ("rejet",)
TYPES_IGNORES = ("index",)
DOSSIERS_IGNORES = ("_exclus", ".obsidian", ".git")

# Domaines du coffre consultés par agent (champ `domaine` des fiches, sans la
# casse), comme le RAG choisit ses collections par agent. Sans entrée : tout le
# coffre. Raison (mesure du 04/12, rapport §K2) : sur tout le coffre, le BM25
# rend à Marcus « Data Models » du SDK mobile iOS et à Jordan une fiche
# « CI/CD Integration (Retired) ». La comparaison du 02/12 (coffre préféré
# 28/10) ne cherchait que dans les fiches Apex.
DOMAINES_PAR_AGENT = {
    "apex": r"apex|soql|platform.?events|change.?data|secure.?coding|named.?credential|large.?data|object.?reference|field.?reference|limits",
    "lwc": r"lwc|lightning|graphql|slds|utam|secure.?coding|aura",
    "qa": r"apex|lwc|utam|code.?analyzer|testing",
    "devops": r"cli|sfdx|\bdx\b|devops|metadata|code.?builder|sfvscode|code.?analyzer|migration.?guide|deploy",
    "data": r"data.?loader|bulk|asynch|large.?data|big.?object|object.?reference|field.?reference|api-rest|rest api|soql|data 360|migration",
    "architect": r"object.?reference|field.?reference|record.?access|sharing|large.?data|limits|apex-dev|platform.?events|change.?data|^api|metadata|experience|knowledge|omni|data 360|pub-sub|named.?credential|revenue|commerce|billing|cpq|field service|order management|contracts|subscription|manufacturing|scoping|restriction",
    "admin": r"object.?reference|field.?reference|metadata|restriction|scoping|record.?access|sharing|field.?history|audit|custom.?address|limits|knowledge|experience|communities|omni",
}


def motif_domaines(agent_type: Optional[str]) -> Optional[str]:
    """Motif des domaines d'un agent (alias résolu), None = tout le coffre."""
    try:
        from app.services.agents_registry import get_agent
        canonique = get_agent(agent_type).get("agent_type") if agent_type else None
    except Exception:
        canonique = agent_type
    return DOMAINES_PAR_AGENT.get(canonique or "")


K1, B = 1.4, 0.75
_MOT = re.compile(r"[a-z0-9_]{2,}")


class SourceConnaissanceInvalide(RuntimeError):
    """Interrupteur mal réglé : le démarrage doit s'arrêter."""


def mots(texte: str) -> List[str]:
    return _MOT.findall((texte or "").lower())


# ───────────────────────────── interrupteur ─────────────────────────────

def mode_connaissance() -> str:
    """Mode courant. Variable absente : ``rag``. Valeur inconnue : levée."""
    valeur = os.environ.get(VARIABLE)
    if valeur is None:
        return "rag"
    if valeur not in MODES:
        raise SourceConnaissanceInvalide(
            f"{VARIABLE}={valeur!r} : valeur inconnue, refusée (attendu : {', '.join(MODES)})."
        )
    return valeur


def seuil_couverture() -> float:
    valeur = os.environ.get(VARIABLE_SEUIL)
    if valeur is None:
        return SEUIL_COUVERTURE_DEFAUT
    try:
        seuil = float(valeur)
    except ValueError:
        raise SourceConnaissanceInvalide(f"{VARIABLE_SEUIL}={valeur!r} : nombre attendu.") from None
    if not 0.0 <= seuil <= 1.0:
        raise SourceConnaissanceInvalide(f"{VARIABLE_SEUIL}={valeur!r} : attendu entre 0 et 1.")
    return seuil


def _fichiers_fiches(racine: Path):
    for chemin in sorted(racine.rglob("*.md")):
        rel = chemin.relative_to(racine)
        if any(p in DOSSIERS_IGNORES for p in rel.parts[:-1]):
            continue
        yield chemin


def chemin_coffre() -> Path:
    valeur = os.environ.get(VARIABLE_CHEMIN)
    if not valeur:
        raise SourceConnaissanceInvalide(
            f"{VARIABLE}={mode_connaissance()} mais {VARIABLE_CHEMIN} n'est pas renseigné : "
            "pas de coffre, pas de repli sur le RAG."
        )
    chemin = Path(valeur)
    if not chemin.is_dir():
        raise SourceConnaissanceInvalide(f"{VARIABLE_CHEMIN}={valeur} : dossier introuvable.")
    return chemin


def verifier_source_connaissance() -> Dict:
    """Appelée au démarrage du backend et du worker. Lève si mal réglé.

    Vérification bon marché (pas de lecture des fiches) : l'index est construit
    ensuite, hors du chemin du démarrage (:func:`prechauffer`).
    """
    mode = mode_connaissance()
    if mode == "rag":
        return {"mode": "rag"}
    seuil = seuil_couverture()
    racine = chemin_coffre()
    premiere = next(_fichiers_fiches(racine), None)
    if premiere is None:
        raise SourceConnaissanceInvalide(
            f"{VARIABLE_CHEMIN}={racine} : coffre vide (aucune fiche .md hors {', '.join(DOSSIERS_IGNORES)})."
        )
    logger.info("[CONNAISSANCE] source=%s coffre=%s seuil=%.2f", mode, racine, seuil)
    return {"mode": mode, "coffre": str(racine), "seuil": seuil}


# ───────────────────────────── index ─────────────────────────────

def _entete(texte: str) -> tuple[Dict[str, str], str]:
    if not texte.startswith("---"):
        return {}, texte
    fin = texte.find("\n---", 3)
    if fin < 0:
        return {}, texte
    meta = {}
    for ligne in texte[3:fin].splitlines():
        if ":" in ligne:
            k, v = ligne.split(":", 1)
            meta[k.strip()] = v.strip().strip('"')
    return meta, texte[fin + 4:].lstrip("\n")


def _sections(corps: str) -> Dict[str, str]:
    sections, courant, lignes = {}, None, []
    for ligne in corps.splitlines():
        if ligne.startswith("## "):
            if courant is not None:
                sections[courant] = "\n".join(lignes).strip()
            courant, lignes = ligne[3:].strip(), []
        elif courant is not None:
            lignes.append(ligne)
    if courant is not None:
        sections[courant] = "\n".join(lignes).strip()
    return sections


def construire_extrait(titre: str, corps: str, maximum: int) -> str:
    """Titre + sections utiles, borné à ``maximum`` caractères ; troncature dite."""
    sections = _sections(corps)
    morceaux = [f"# {titre}"]
    for nom in SECTIONS_GARDEES:
        contenu = sections.get(nom, "")
        if contenu and contenu.lower() not in ("none.", "none stated in source."):
            morceaux.append(f"## {nom}\n{contenu}")
    if len(morceaux) == 1:          # fiche sans les sections attendues : corps brut
        morceaux.append(corps.strip())
    texte = "\n\n".join(morceaux)
    if len(texte) <= maximum:
        return texte
    note = f"\n[… fiche tronquée : {len(texte) - maximum} caractères omis]"
    coupe = texte[: max(0, maximum - len(note) - 30)]
    coupe = coupe[: coupe.rfind("\n")] if "\n" in coupe else coupe
    note = f"\n[… fiche tronquée : {len(texte) - len(coupe)} caractères omis]"
    return coupe + note


@dataclass
class Resultat:
    nom: str
    titre: str
    domaine: str
    type: str
    verification: str
    score: float
    couverture: float
    extrait: str


@dataclass
class IndexCoffre:
    racine: Path
    fiches: List[Dict] = field(default_factory=list)       # nom, titre, domaine, type, verification, extrait
    postings: Dict[str, tuple] = field(default_factory=dict)  # mot -> (ids np.int32, tf np.float32)
    longueurs: Optional[np.ndarray] = None
    _stats: Dict = field(default_factory=dict)
    _masques: Dict = field(default_factory=dict)

    @classmethod
    def construire(cls, chemin: Path) -> "IndexCoffre":
        debut = time.perf_counter()
        rss_avant = _rss_octets()
        idx = cls(racine=Path(chemin))
        ignorees = collections.Counter()
        # Listes inversées en `array` pendant la lecture (peu de mémoire par
        # entrée), converties en numpy sans copie à la fin.
        brut_ids: Dict[str, array] = {}
        brut_tf: Dict[str, array] = {}
        longueurs = []
        for f in _fichiers_fiches(idx.racine):
            texte = f.read_text(errors="ignore")
            meta, corps = _entete(texte)
            if meta.get("verification") in VERIFICATIONS_IGNOREES:
                ignorees[meta["verification"]] += 1
                continue
            if meta.get("type") in TYPES_IGNORES:
                ignorees[meta["type"]] += 1
                continue
            titre = meta.get("titre") or f.stem
            # Pondération reprise de la comparaison du 02/12 : titre x3, noms d'API x2.
            pondere = f"{titre} " * 3 + f"{meta.get('noms_api', '')} " * 2 + corps
            compte = collections.Counter(mots(pondere))
            n = len(idx.fiches)
            for m, tf in compte.items():
                if m not in brut_ids:
                    brut_ids[m], brut_tf[m] = array("i"), array("f")
                brut_ids[m].append(n)
                brut_tf[m].append(tf)
            longueurs.append(max(1, sum(compte.values())))
            # Seul l'extrait borné est gardé en mémoire, pas le corps entier.
            idx.fiches.append({"nom": f.stem, "titre": titre, "domaine": meta.get("domaine", ""),
                               "type": meta.get("type", ""), "verification": meta.get("verification", ""),
                               "extrait": construire_extrait(titre, corps, EXTRAIT_MAX)})
        idx.longueurs = np.asarray(longueurs, dtype=np.float32)
        for m in brut_ids:
            idx.postings[m] = (np.frombuffer(brut_ids[m], dtype=np.int32),
                               np.frombuffer(brut_tf[m], dtype=np.float32))
        del brut_ids, brut_tf
        idx._stats = {
            "fiches": len(idx.fiches),
            "termes": len(idx.postings),
            "ignorees": {"rejet": ignorees.get("rejet", 0), "index": ignorees.get("index", 0)},
            "construction_s": round(time.perf_counter() - debut, 3),
            "memoire_octets": max(1, _rss_octets() - rss_avant),
        }
        logger.info("[CONNAISSANCE] index du coffre construit : %s", idx._stats)
        return idx

    def noms(self) -> List[str]:
        return [f["nom"] for f in self.fiches]

    def stats(self) -> Dict:
        return dict(self._stats)

    def _idf(self, m: str) -> float:
        n = len(self.fiches)
        df = len(self.postings[m][0]) if m in self.postings else 0
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def _masque(self, motif: Optional[str]) -> Optional[np.ndarray]:
        if not motif:
            return None
        if motif not in self._masques:
            rx = re.compile(motif, re.I)
            self._masques[motif] = np.fromiter((bool(rx.search(f["domaine"])) for f in self.fiches),
                                               dtype=bool, count=len(self.fiches))
        return self._masques[motif]

    def rechercher(self, requete: str, k: int, domaines: Optional[str] = None) -> List[Resultat]:
        if not self.fiches or k <= 0:
            return []
        termes = list(dict.fromkeys(mots(requete)))
        if not termes:
            return []
        n = len(self.fiches)
        moy = float(self.longueurs.mean())
        scores = np.zeros(n, dtype=np.float32)
        poids_total = 0.0
        presents = []
        for m in termes:
            idf = self._idf(m)
            poids_total += idf
            if m not in self.postings:
                continue
            ids, tfs = self.postings[m]
            denom = tfs + K1 * (1 - B + B * self.longueurs[ids] / moy)
            np.add.at(scores, ids, idf * tfs * (K1 + 1) / denom)
            presents.append((m, idf, ids))
        if not presents:
            return []
        masque = self._masque(domaines)
        if masque is not None:
            scores[~masque] = 0.0
        k = min(k, n)
        meilleurs = np.argpartition(-scores, k - 1)[:k]
        meilleurs = meilleurs[np.argsort(-scores[meilleurs], kind="stable")]
        resultats = []
        for i in meilleurs:
            s = float(scores[i])
            if s <= 0:
                break
            # Couverture : part du poids IDF de la requête que la fiche contient.
            couvre = sum(idf for _, idf, ids in presents if _contient(ids, int(i)))
            f = self.fiches[int(i)]
            resultats.append(Resultat(
                nom=f["nom"], titre=f["titre"], domaine=f["domaine"], type=f["type"],
                verification=f["verification"], score=round(s, 3),
                couverture=round(couvre / poids_total, 3) if poids_total else 0.0,
                extrait=f["extrait"],
            ))
        return resultats


def _contient(ids: np.ndarray, i: int) -> bool:
    # ids est trié (fiches indexées dans l'ordre) : recherche dichotomique.
    j = int(np.searchsorted(ids, i))
    return j < len(ids) and int(ids[j]) == i


def _rss_octets() -> int:
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except Exception:  # pragma: no cover - hors Linux
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


_index: Optional[IndexCoffre] = None
_verrou = threading.Lock()


def reinitialiser() -> None:
    """Oublie l'index (tests, changement de coffre)."""
    global _index
    with _verrou:
        _index = None


def obtenir_index() -> IndexCoffre:
    """L'index du coffre, construit une seule fois par processus (verrou)."""
    global _index
    if _index is not None:
        return _index
    with _verrou:
        if _index is None:
            _index = IndexCoffre.construire(chemin_coffre())
        return _index


def prechauffer() -> None:
    """Construit l'index si le mode le demande. Pour un thread de démarrage."""
    if mode_connaissance() != "rag":
        obtenir_index()


def rechercher(requete: str, k: int, agent_type: Optional[str] = None) -> List[Resultat]:
    """Recherche synchrone (calcul Python/numpy). Depuis un thread seulement."""
    return obtenir_index().rechercher(requete, k, motif_domaines(agent_type))


async def rechercher_async(requete: str, k: int, agent_type: Optional[str] = None) -> List[Resultat]:
    """Recherche pour un appelant ``async`` : hors de la boucle d'événements."""
    return await asyncio.to_thread(rechercher, requete, k, agent_type)
