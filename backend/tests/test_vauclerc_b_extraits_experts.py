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
#: Empreinte des entrées d'Elena (socle + lots) : un changement d'extrait destiné à un AUTRE expert
#: ne doit pas la déplacer. Une mission qui change volontairement l'entrée d'Elena la recale ici.
#: Recalée le 23/12/2026 (S10). Suite des valeurs, recalculée en rejouant `elena_decoupe.py` de
#: chaque commit : b901246a / ad566d95 (lot B, 08/12) → c0343e99 / 92410579 (7f7a19c, lots de 6 UC
#: au lieu de 10) → 1078371a / 822260e5 (ad54ed1, tables de renommage et détail des automatisations).
EMPREINTE_ELENA = {57: "1078371a0fda125d", 95: "822260e553170d50"}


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


def test_l_orchestrateur_ajoute_les_complements_au_contexte_commun(ctx196, monkeypatch):
    """23/12/2026 (S17) : exécute la fonction au lieu de chercher son texte ; la phase 4 et les
    demandes de changement la partagent."""
    import inspect
    from types import SimpleNamespace

    from app.services import pm_orchestrator_service_v2 as orch
    monkeypatch.setattr(orch, "brief_du_projet", lambda *a, **k: SimpleNamespace(texte="brief"))
    service = object.__new__(orch.PMOrchestratorServiceV2)
    projet = SimpleNamespace(name="p", description="", salesforce_product="", compliance_requirements="")
    digest, gap = ctx196["uc_digest"], ctx196["gap_analysis"]
    contexte = service._contexte_experts(projet, 196, {"UC_DIGEST": {"content": digest}, "GAP": {"content": gap}}, [])
    attendu = orch.complements_contexte(digest, gap)
    assert attendu and {k: contexte[k] for k in attendu} == attendu
    assert "self._contexte_experts(" in inspect.getsource(orch.PMOrchestratorServiceV2._execute_from_phase4)


# ── Suite du 08/12 (B bis) : exécution 198 réelle ──────────────────────────────
# Constat de Claude (mesure_b_198.txt, sur le contexte extrait de dh_ui_db) : après le lot B,
# Aisha ne reçoit pas les 18 règles de validation rangées par Marcus dans
# `automation_design.validation_rules` (0 sur les objets), et Lucas, dont l'extrait détaillé
# dépasse sa limite à 95 UC, passe en résumé déclaré qui supprime les 362 critères d'acceptation.

#: Taille du prompt de Lucas AVANT tout correctif sur 198 (mesure_b_198.txt, f711501), en caractères
#: (≈ 116 600 jetons) : la mission fixe ce plafond (≤ 117 k jetons).
AVANT_LUCAS_198 = 268_186


@pytest.fixture(scope="module")
def ctx198():
    return _module("donnees_196").contexte_198()


@pytest.mark.parametrize("nom", ["devops", "data", "trainer"])
def test_198_rien_ne_manque(nom, mesure, ctx198):
    texte = _prompt(mesure, nom, ctx198)
    manques = {k: v[:3] for k, v in mesure.controles(nom, ctx198, texte).items() if v}
    assert not manques, f"{nom} (198) : {manques}"


@pytest.mark.parametrize("nom", ["devops", "data", "trainer"])
def test_198_controle_negatif_une_entree_coupee_echoue(nom, mesure, ctx198):
    texte = _prompt(mesure, nom, ctx198)
    assert any(mesure.controles(nom, ctx198, texte[: len(texte) // 2]).values())


def test_198_aisha_recoit_les_regles_de_automation_design_en_detail(mesure, ctx198):
    """Nom, objet, formule et message : une règle de validation bloque un chargement."""
    texte = _prompt(mesure, "data", ctx198)
    regles = ctx198["architecture"]["automation_design"]["validation_rules"]
    assert len(regles) == 18
    for r in regles:
        for cle in ("rule_name", "object", "formula", "error_message"):
            assert mesure.present(texte, r[cle]), (r["rule_name"], cle)
    # Champs et types d'enregistrement rangés au même endroit : leur description (le nom seul
    # figure déjà dans les sf_fields des UC, il ne prouverait rien).
    ad = ctx198["architecture"]["automation_design"]
    for e in ad["custom_fields"] + ad["record_types"]:
        assert mesure.present(texte, e["description"]), mesure._nom(e)


def test_198_lucas_sous_sa_taille_d_avant(mesure, ctx198):
    assert len(_prompt(mesure, "trainer", ctx198)) <= AVANT_LUCAS_198


@pytest.mark.parametrize("ctx_nom", ["ctx198", "ctx95"])
def test_lucas_les_criteres_survivent_au_resume_le_plus_fort(ctx_nom, mesure, request):
    """Limite artificiellement basse (le résumé le plus fort) : aucun critère d'acceptation n'est
    supprimé, chacun reste rattaché à son UC ; la réduction des autres parties est déclarée."""
    from app.services import extraits_experts as ee
    ctx = request.getfixturevalue(ctx_nom)
    contexte = dict(mesure.entree_orchestrateur(ctx), focus="training_adoption")
    texte = ee.texte_expert(contexte, "training_adoption", limite=50_000)
    assert "INPUT REDUCED" in texte
    for u in ctx["use_cases"]:
        for ac in u.get("acceptance_criteria") or []:
            assert mesure.present(texte, ac), (u["id"], ac[:60])
    # Rattachement : chaque UC est suivi de son premier critère avant l'UC suivant.
    # (Recherche bornée à la liste des UC : leurs identifiants figurent aussi dans la conception.)
    debut = texte.index('"use_cases":[')
    ucs = [u for u in ctx["use_cases"] if u.get("acceptance_criteria")]
    for u, suivant in zip(ucs, ucs[1:]):
        i = texte.index(f'"id":"{u["id"]}"', debut)
        j = texte.index(f'"id":"{suivant["id"]}"', debut)
        premier = json.dumps(u["acceptance_criteria"][0], ensure_ascii=False)[1:-1]
        assert i < texte.index(premier, i) < j, u["id"]


def test_198_lucas_reduit_au_minimum(mesure, ctx198):
    """Sur 198, seule la conception passe en résumé : écarts et tâches de Lucas restent détaillés
    (le résumé le plus fort n'est pris que si l'intermédiaire ne tient pas)."""
    texte = _prompt(mesure, "trainer", ctx198)
    assert "INPUT REDUCED — architecture" in texte
    assert "INPUT REDUCED — gaps" not in texte and "INPUT REDUCED — use_cases" not in texte
    g = next(g for g in ctx198["gaps"] if g.get("gap_description"))
    assert mesure.present(texte, g["gap_description"])
