"""Suite du parallélisme SDS (09/12/2026, soir) — lots de conception du WBS : partie commune en tête.

Décision de Sam (09/12, 18 h 20) : dans le prompt d'un lot, tout ce qui ne dépend pas du lot passe en
tête, suivi de `MARQUEUR_CACHE`, puis la partie propre au lot. Aucune consigne retirée ni ajoutée :
même contenu, ordre changé.

Référence capturée **avant toute modification** du code (`ecae56d`) :
`WBS_COMMUN_ECRIRE_REFERENCE=1 pytest tests/test_wbs_lots_partie_commune.py` écrit
`tests/fixtures/wbs_lots_reference_prompts.json` (empreinte de chaque prompt de lot, de complément et
de passe, au plafond 1, sur la fixture 196) et saute.

Recapture du 14/12/2026 (correctifs Arvelle, point 5) : l'ordre des lots (Apex avant les flows),
les titres de deux groupes, la place des événements de plateforme et la règle d'égalité des écarts
ont changé à dessein. Preuve que l'écart vient du seul `wbs_decoupe.py` (code de HEAD avec
l'ancien `wbs_decoupe.py` : références d'avant vertes) et blocs communs inchangés : rapport
`docs/missions/RAPPORT_CORRECTIFS_SDS_ARVELLE.md`.

Recapture du 24/12/2026 (essai 205) : la partie commune porte les décisions de la conception, chaque lot
liste ses écarts à couvrir, et les écarts Apex vont au lot Apex. Changements voulus, testés dans
`test_e2e205_wbs_ecarts.py`.

Recapture du 29/12/2026 (essai 206) : seule l'empreinte du complément change (il interdit aussi les tâches de
Jordan) ; lots et passes identiques à l'octet.

Blocs d'un prompt de lot (découpés aux titres du gabarit `marcus_architect.yaml/wbs`, de
`bloc_index` et de `bloc_lot`/`bloc_complement`) :
- communs à tous les lots : entête, contraintes, format et règles, consigne finale, index ;
- propres au lot : écarts (GAP ANALYSIS), contexte d'architecture, consigne du lot.
"""
import hashlib
import json
import os
from pathlib import Path

import pytest

from app.services.llm_router_service import MARQUEUR_CACHE
from app.services import wbs_decoupe as wd
from tests.test_f1_1a_wbs_decoupe import FauxLLM, _entree, _prompts_lots, donnees, architecte  # noqa: F401

REFERENCE = Path(__file__).parent / "fixtures" / "wbs_lots_reference_prompts.json"
ECRIRE = os.environ.get("WBS_COMMUN_ECRIRE_REFERENCE") == "1"

# Ordre d'AVANT (référence) : nom du bloc, titre qui l'ouvre (None : début du prompt).
BLOCS_AVANT = [
    ("entete", None),
    ("gaps", "## GAP ANALYSIS"),
    ("architecture", "## ARCHITECTURE REFERENCE"),
    ("contraintes", "## PROJECT CONSTRAINTS"),
    ("format_regles", "## OUTPUT FORMAT"),
    ("generer", "**Generate the WBS now"),
    ("index", "## COMPONENT INDEX"),
    ("lot", None),  # « ## SCOPE OF THIS CALL » (lot) ou MARQUEUR_COMPLEMENT (complément)
]
COMMUNS = ["entete", "contraintes", "format_regles", "generer", "index"]
PROPRES = ["gaps", "architecture", "lot"]


def _sha(texte: str) -> str:
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def _decouper(texte: str, noms: list) -> dict:
    """Découpe `texte` aux titres des blocs `noms` (dans cet ordre) ; chaque titre une seule fois."""
    titres = {n: t for n, t in BLOCS_AVANT}
    bornes = []
    for n in noms:
        t = titres[n]
        if n == "lot":
            t = "## SCOPE OF THIS CALL" if "## SCOPE OF THIS CALL" in texte else wd.MARQUEUR_COMPLEMENT
        if t is None:
            bornes.append(0)
            continue
        assert texte.count(t) == 1, f"titre {t!r} absent ou répété"
        bornes.append(texte.index(t))
    assert bornes == sorted(bornes), f"blocs dans le désordre : {list(zip(noms, bornes))}"
    bornes.append(len(texte))
    return {n: texte[a:b] for n, a, b in zip(noms, bornes, bornes[1:])}


def blocs(prompt: str) -> dict:
    """Blocs d'un prompt de lot, quel que soit l'ordre (avant : sans marqueur ; après : commun,
    MARQUEUR_CACHE, propre)."""
    if MARQUEUR_CACHE in prompt:
        assert prompt.count(MARQUEUR_CACHE) == 1
        commun, propre = prompt.split(MARQUEUR_CACHE)
        return {**_decouper(commun, COMMUNS), **_decouper(propre, PROPRES)}
    return _decouper(prompt, [n for n, _ in BLOCS_AVANT])


def ordre_avant(prompt: str) -> str:
    """Le prompt remis dans l'ordre d'avant, marqueur ôté : doit redonner l'ancien prompt à l'octet."""
    b = blocs(prompt)
    return "".join(b[n] for n, _ in BLOCS_AVANT)


def _passes(faux):
    lots = set(_prompts_lots(faux))
    return [p for p in faux.prompts if p not in lots]


def _executer(architecte, donnees, monkeypatch, faux):
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "1")  # ordre des appels défini : comparaison en liste
    monkeypatch.setattr(architecte, "_call_llm", faux)
    res = architecte.run({"mode": "wbs", "input_content": _entree(donnees), "execution_id": 196,
                          "project_id": 1})
    assert res["success"], res.get("error")
    return res


@pytest.fixture
def captures(architecte, donnees, monkeypatch):
    sans_oubli = FauxLLM()
    _executer(architecte, donnees, monkeypatch, sans_oubli)
    avec_oubli = FauxLLM(oublier={"DH_Draft_Reply", "dhAiAdoptionTile"})
    _executer(architecte, donnees, monkeypatch, avec_oubli)
    lots = _prompts_lots(sans_oubli)
    complement = _prompts_lots(avec_oubli)[-1]
    assert wd.MARQUEUR_COMPLEMENT in complement
    return {"lots": lots, "complement": complement, "passes": _passes(sans_oubli)}


def test_reference_ecrite_ou_relue(captures):
    """Écrit la référence (avant modification) ; sinon vérifie qu'elle couvre la même exécution."""
    if ECRIRE:
        ref = {
            # Empreinte du prompt remis dans l'ordre d'avant : identique à `_sha(p)` sur le code
            # d'avant (sans marqueur), et seule valeur que relit le test d'ordre sur le code d'après.
            "capturee_sur": os.environ.get("WBS_COMMUN_CAPTUREE_SUR",
                                           "ecae56d (code applicatif identique à c615c38)"),
            "lots": [{"sha": _sha(ordre_avant(p)), "longueur": len(ordre_avant(p)),
                      "blocs": {n: _sha(t) for n, t in blocs(p).items()}} for p in captures["lots"]],
            "complement": {"sha": _sha(ordre_avant(captures["complement"])),
                           "longueur": len(ordre_avant(captures["complement"]))},
            "passes": [_sha(p) for p in captures["passes"]],
        }
        REFERENCE.write_text(json.dumps(ref, indent=1) + "\n", encoding="utf-8")
        pytest.skip(f"référence écrite : {REFERENCE}")
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    assert len(captures["lots"]) == len(ref["lots"]) == 9
    assert len(captures["passes"]) == len(ref["passes"]) == 7


# ── Même contenu qu'avant, ordre changé ──────────────────────────────────────

def test_chaque_lot_remis_dans_l_ordre_d_avant_est_l_ancien_prompt_a_l_octet(captures):
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    for i, (p, r) in enumerate(zip(captures["lots"], ref["lots"]), 1):
        assert _sha(ordre_avant(p)) == r["sha"], f"lot {i} : contenu différent de la référence"
        # même multiensemble de blocs, à l'octet
        assert sorted(_sha(t) for t in blocs(p).values()) == sorted(r["blocs"].values()), f"lot {i}"
    assert _sha(ordre_avant(captures["complement"])) == ref["complement"]["sha"]


def test_les_passes_sont_inchangees_a_l_octet(captures):
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    assert [_sha(p) for p in captures["passes"]] == ref["passes"]


# ── Partie commune en tête, marqueur, partie propre ──────────────────────────

def test_marqueur_present_une_fois_dans_chaque_lot_et_le_complement(captures):
    for i, p in enumerate(captures["lots"] + [captures["complement"]], 1):
        assert p.count(MARQUEUR_CACHE) == 1, f"appel {i} : MARQUEUR_CACHE absent ou répété"


def test_partie_avant_le_marqueur_identique_a_l_octet_pour_tous_les_lots(captures):
    communs = {p.split(MARQUEUR_CACHE)[0] for p in captures["lots"] + [captures["complement"]]
               if MARQUEUR_CACHE in p}
    assert len(communs) == 1, f"{len(communs)} parties communes distinctes"
    commun = communs.pop()
    # la partie commune porte tout ce qui ne dépend pas du lot, et rien du lot
    for t in ("## PROJECT CONSTRAINTS", "## OUTPUT FORMAT", "**Generate the WBS now", "## COMPONENT INDEX"):
        assert t in commun, t
    for t in ("## GAP ANALYSIS", "## ARCHITECTURE REFERENCE", "## SCOPE OF THIS CALL", wd.MARQUEUR_COMPLEMENT,
              wd.MARQUEUR_ELEMENTS):
        assert t not in commun, t


def test_partie_apres_le_marqueur_ne_porte_que_le_lot(captures):
    for i, p in enumerate(captures["lots"], 1):
        propre = p.split(MARQUEUR_CACHE)[1]
        assert propre.startswith("## GAP ANALYSIS"), f"lot {i}"
        assert f"LOT {i}/" in propre and wd.MARQUEUR_ELEMENTS in propre
        for t in ("## OUTPUT FORMAT", "## COMPONENT INDEX", "## PROJECT CONSTRAINTS"):
            assert t not in propre, (i, t)


def test_controle_negatif_une_consigne_modifiee_est_detectee(captures):
    """Le test de contenu discrimine : une consigne retouchée (un mot) ne redonne pas l'ancien prompt."""
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    p = captures["lots"][0].replace("Max 10 tasks per phase", "Max 12 tasks per phase")
    assert p != captures["lots"][0]
    assert _sha(ordre_avant(p)) != ref["lots"][0]["sha"]
