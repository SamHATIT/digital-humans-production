"""Correctifs Vauclerc — lot B : chaque expert reçoit ce dont il a besoin, sans liste coupée.

Constat (exécution 198, `missing_inputs` des experts, confirmés sur la doublure 196 par
`preuves-correctifs-vauclerc/b_mesure_avant.txt`) :
- Lucas : UC coupés (80 000 car.), critères d'acceptation absents, WBS coupé (60 000 car.),
  écarts et effectifs absents ;
- Jordan : champs par objet et règles de validation absents (modèle de données résumé aux noms) ;
- Aisha : volumes et règles de reprise absents (jamais transmis).

Données : exécution 196 réelle + WBS du rejeu 196 au format actuel (345 tâches), voir
`preuves-correctifs-vauclerc/donnees_196.py`. L'oracle de présence est celui du script de mesure
(`b_mesure_entrees.controles`), écrit AVANT le correctif.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
PREUVES = RACINE / "docs" / "missions" / "preuves-correctifs-vauclerc"


def _module(nom):
    if str(PREUVES) not in sys.path:
        sys.path.insert(0, str(PREUVES))
    spec = importlib.util.spec_from_file_location(nom, PREUVES / f"{nom}.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def mesure():
    return _module("b_mesure_entrees")


@pytest.fixture(scope="module")
def ctx196():
    return _module("donnees_196").contexte_196()


@pytest.fixture(scope="module")
def ctx95(ctx196):
    return _module("donnees_196").agrandir(ctx196, 95)


#: Taille du prompt AVANT le correctif (b_mesure_avant.txt), en caractères.
AVANT = {57: {"devops": 198_550, "data": 275_152, "trainer": 201_176},
         95: {"devops": 207_011, "data": 290_189, "trainer": 230_525}}
#: Empreinte des entrées d'Elena (socle + lots) AVANT le correctif : elle ne doit pas changer.
EMPREINTE_ELENA = {57: "b901246a7f75a935", 95: "ad566d95fb9933fc"}


@pytest.fixture(autouse=True)
def _routeur(monkeypatch):
    # Les agents lisent leur plafond de sortie dans le routeur ; aucun appel n'est émis
    # (`_call_llm` est remplacé par la capture du prompt).
    from app.services.llm_router_service import get_llm_router
    monkeypatch.setattr(get_llm_router(), "get_max_tokens_for_agent", lambda *a, **k: 1000)


def _prompt(mesure, nom, ctx):
    return mesure.prompt_agent(nom, mesure.entree_orchestrateur(ctx))


@pytest.mark.parametrize("n", [57, 95])
@pytest.mark.parametrize("nom", ["devops", "data", "trainer"])
def test_rien_de_ce_que_l_expert_declarait_manquant_ne_manque(nom, n, mesure, ctx196, ctx95):
    ctx = ctx196 if n == 57 else ctx95
    texte = _prompt(mesure, nom, ctx)
    manques = {k: v[:3] for k, v in mesure.controles(nom, ctx, texte).items() if v}
    assert not manques, f"{nom} ({n} UC) : {manques}"


@pytest.mark.parametrize("n", [57, 95])
@pytest.mark.parametrize("nom", ["devops", "data", "trainer"])
def test_pas_plus_gros_qu_avant(nom, n, mesure, ctx196, ctx95):
    ctx = ctx196 if n == 57 else ctx95
    assert len(_prompt(mesure, nom, ctx)) <= AVANT[n][nom]


@pytest.mark.parametrize("n", [57, 95])
def test_entrees_d_elena_inchangees(n, mesure, ctx196, ctx95):
    from app.services import elena_decoupe as ed
    ctx = ctx196 if n == 57 else ctx95
    entree = dict(mesure.entree_orchestrateur(ctx), focus="quality_assurance")
    socle = ed.entree_socle(entree)
    lots = [ed.entree_lot(entree, l) for l in ed.decouper_ucs(ctx["use_cases"])]
    assert hashlib.sha256((socle + "".join(lots)).encode()).hexdigest()[:16] == EMPREINTE_ELENA[n]


@pytest.mark.parametrize("nom", ["devops", "data", "trainer"])
def test_controle_negatif_une_entree_coupee_echoue(nom, mesure, ctx196):
    """L'oracle discrimine : la même entrée coupée en son milieu fait apparaître des manques."""
    texte = _prompt(mesure, nom, ctx196)
    assert any(mesure.controles(nom, ctx196, texte[: len(texte) // 2]).values())


@pytest.mark.parametrize("focus", ["deployment_cicd", "data_migration", "training_adoption"])
def test_au_dela_de_la_limite_on_resume_on_ne_coupe_pas(focus, mesure, ctx196):
    """Limite artificiellement basse : l'entrée est réduite par résumé DÉCLARÉ, chaque UC,
    chaque tâche et chaque écart restent nommés."""
    from app.services import extraits_experts as ee
    contexte = dict(mesure.entree_orchestrateur(ctx196), focus=focus)
    texte = ee.texte_expert(contexte, focus, limite=50_000)
    for u in ctx196["use_cases"]:
        assert u["id"] in texte
    for t in mesure.taches(ctx196):
        assert t in texte
    for g in ctx196["gaps"]:
        assert g["id"] in texte
    assert "INPUT REDUCED" in texte or "summar" in texte.lower()


def test_le_contexte_commun_porte_volumes_et_regles_de_reprise(ctx196):
    from app.services import extraits_experts as ee
    comp = ee.complements_contexte(ctx196["uc_digest"], {"gaps": ctx196["gaps"], **ctx196["gap_analysis"]})
    assert comp["data_volume_estimates"] == ctx196["uc_digest"]["data_volume_estimates"]
    assert comp["migration_considerations"] == ctx196["gap_analysis"]["migration_considerations"]


def test_l_orchestrateur_ajoute_les_complements_au_contexte_commun():
    src = (RACINE / "backend/app/services/pm_orchestrator_service_v2.py").read_text()
    debut = src.index("common_context = {")
    assert "complements_contexte(" in src[debut:debut + 2500]
