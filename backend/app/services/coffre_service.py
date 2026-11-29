"""Coffre de connaissances Salesforce (fiches Obsidian) comme source de contexte des agents.

29/11/2026 (Sam) : le test final de l'atelier se fait avec le coffre complet. Comparaison du 29/11
sur 40 questions d'architecte : coffre 28 victoires, RAG 10 (journal comparaison_rag/rapport.md).
Le RAG garde ce que le coffre n'a pas (patterns communautaires : TriggerHandler, fflib…), d'où le
mode mixte par défaut.

Recherche BM25 (titre ×3, noms d'API ×2, corps) sur un index inversé en mémoire. L'index est
reconstruit en arrière-plan quand le coffre a changé (l'ingestion y écrit en continu), au plus
toutes les DH_COFFRE_RAFRAICHISSEMENT_S secondes ; on sert l'index précédent pendant ce temps.
Exclues : fiches rejetées par le vérificateur, fiches « obsolete », dossier _archives.
"""
import collections
import json
import logging
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

DOSSIER = Path(os.getenv("DH_COFFRE_DIR", "/root/workspace/coffre-sf/coffre"))
RAFRAICHISSEMENT_S = int(os.getenv("DH_COFFRE_RAFRAICHISSEMENT_S", "1800"))
_MOT = re.compile(r"[a-z0-9_]{2,}")
_K1, _B = 1.4, 0.75


def _mots(t: str) -> List[str]:
    return _MOT.findall(t.lower())


def _lire(f: Path) -> Optional[Dict]:
    t = f.read_text(errors="ignore")
    fm, corps = {}, t
    if t.startswith("---\n"):
        bloc, _, corps = t[4:].partition("\n---\n")
        for ligne in bloc.splitlines():
            k, _, v = ligne.partition(": ")
            try:
                fm[k] = json.loads(v)
            except Exception:
                fm[k] = v
    if fm.get("verification") == "rejet" or fm.get("statut") == "obsolete":
        return None
    return {"slug": f.stem, "titre": fm.get("titre") or f.stem, "source": (fm.get("sources") or [""])[0],
            "release": fm.get("release"), "verification": fm.get("verification"), "corps": corps,
            "pond": ((str(fm.get("titre") or "") + " ") * 3) + ((" ".join(fm.get("noms_api") or []) + " ") * 2) + corps}


class _Index:
    def __init__(self, fiches: List[Dict]):
        self.fiches = fiches
        self.postings: Dict[str, List[tuple]] = collections.defaultdict(list)
        self.longueurs = []
        for i, x in enumerate(fiches):
            m = _mots(x.pop("pond"))
            self.longueurs.append(max(1, len(m)))
            for mot, tf in collections.Counter(m).items():
                self.postings[mot].append((i, tf))
        self.n = len(fiches)
        self.moy = (sum(self.longueurs) / self.n) if self.n else 1.0

    def chercher(self, requete: str, k: int) -> List[Dict]:
        scores = collections.defaultdict(float)
        for mot in set(_mots(requete)):
            p = self.postings.get(mot)
            if not p:
                continue
            idf = math.log(1 + (self.n - len(p) + 0.5) / (len(p) + 0.5))
            for i, tf in p:
                scores[i] += idf * tf * (_K1 + 1) / (tf + _K1 * (1 - _B + _B * self.longueurs[i] / self.moy))
        meilleurs = sorted(scores.items(), key=lambda z: -z[1])[:k]
        return [self.fiches[i] for i, _ in meilleurs]


_index: Optional[_Index] = None
_signature = None
_dernier_controle = 0.0
_verrou = threading.Lock()


def _signature_coffre():
    try:
        return (DOSSIER.stat().st_mtime, sum(1 for _ in DOSSIER.glob("*.md")))
    except FileNotFoundError:
        return None


def _construire():
    global _index, _signature
    debut = time.time()
    sig = _signature_coffre()
    fiches = []
    for f in DOSSIER.glob("*.md"):
        if f.name.startswith("_"):
            continue
        try:
            x = _lire(f)
        except Exception as e:  # une fiche illisible ne doit pas priver les agents du coffre
            logger.warning("[coffre] fiche illisible %s : %s", f.name, e)
            continue
        if x:
            fiches.append(x)
    _index, _signature = _Index(fiches), sig
    logger.info("[coffre] index construit : %d fiches en %.1f s", len(fiches), time.time() - debut)


def _index_a_jour() -> Optional[_Index]:
    global _dernier_controle
    if _index is None:
        with _verrou:
            if _index is None:
                _construire()
        return _index
    if time.time() - _dernier_controle > RAFRAICHISSEMENT_S and _verrou.acquire(blocking=False):
        _dernier_controle = time.time()

        def _maj():
            try:
                if _signature_coffre() != _signature:
                    _construire()
            finally:
                _verrou.release()
        threading.Thread(target=_maj, daemon=True, name="coffre-reindex").start()
    return _index


def _extrait(corps: str, limite: int) -> str:
    # Essentials + Facts en priorité ; « Related » (liens) et « Source » retirés (la source est citée à part).
    corps = re.sub(r"(?s)\n## (Related|Source)\n.*?(?=\n## |\Z)", "", corps).strip()
    return corps if len(corps) <= limite else corps[:limite].rsplit("\n", 1)[0] + "\n[…]"


def get_coffre_context(requete: str, n_results: int = 6, limite_par_fiche: int = 3000) -> str:
    """Bloc de contexte prêt à insérer dans un prompt ; chaîne vide si le coffre est absent ou vide."""
    if not DOSSIER.exists():
        logger.warning("[coffre] dossier absent : %s", DOSSIER)
        return ""
    idx = _index_a_jour()
    if not idx or not idx.n:
        return ""
    trouvees = idx.chercher(requete, n_results)
    if not trouvees:
        return ""
    blocs = []
    for x in trouvees:
        entete = f"### {x['titre']}"
        meta = " · ".join(v for v in (x.get("release"), x.get("source")) if v)
        blocs.append(f"{entete}\n({meta})\n{_extrait(x['corps'], limite_par_fiche)}")
    return ("\n=== COFFRE SALESFORCE (documentation officielle, fiches vérifiées) ===\n"
            f"Fiches : {len(trouvees)}\n\n" + "\n\n".join(blocs) + "\n\n=== FIN COFFRE ===\n")


def stats() -> Dict:
    idx = _index_a_jour() if DOSSIER.exists() else None
    return {"dossier": str(DOSSIER), "fiches": idx.n if idx else 0}
