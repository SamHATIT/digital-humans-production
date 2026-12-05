"""Mission F1 (05/12/2026) — F1.3 : la conception en vigueur, partout.

Constat (essai du 05/12, n° 17 et 20) : après la révision (livrable 1222,
`architect_solution_design_revised`), le SDS reprend la conception d'avant
(1217 : « 9 objets », « 23 relations ») et le WBS n'y figure pas.
Cause (lue puis vérifiée ici) : `tools/lib/collect_sds.collect_solution_design`
lit `deliverable_type = 'architect_solution_design'` exactement, sans ordre.
"""
import sys
from pathlib import Path

import pytest

from tests.f1_donnees import charger_exec196, contenu_livrable

RACINE = Path(__file__).resolve().parents[2]


@pytest.fixture
def exec196(db_session):
    return charger_exec196(db_session)


def _build_sds(execution_id):
    outils = str(RACINE / "tools")
    if outils not in sys.path:
        sys.path.insert(0, outils)
    from build_sds import build_sds
    return build_sds(execution_id)


def _section(html: str, ident: str) -> str:
    debut = html.index(f"<section id='{ident}'")
    fin = html.find("<section", debut + 10)
    return html[debut:fin if fin != -1 else len(html)]


def test_sds_196_reconstruit_sur_la_conception_revisee(exec196):
    revisee = contenu_livrable(exec196, 1222)
    assert len(revisee["data_model"]["custom_objects"]) == 11
    assert len(revisee["data_model"]["relationships"]) == 26
    sec6 = _section(_build_sds(196), "sec-6")
    for obj in revisee["data_model"]["custom_objects"]:
        assert obj["api_name"] in sec6, obj["api_name"]
    # Section 6 seule : les sections 7 (écarts) et 9-12 (experts) sont déjà calculées
    # sur la révisée et citent ces noms — un test sur tout le HTML passait à tort
    # (constaté à la première écriture de ce test, règle 2).
    assert "(26)" in sec6 and "(23)" not in sec6          # 6.4 Relationships (N)
    # Les noms des deux objets ajoutés figurent AUSSI dans 1217 (texte de la décision
    # AD-06) : seuls le compte et la règle de validation discriminent.
    assert "Case_Closed_Requires_Resolution" in sec6       # absente du texte de 1217
    # la phrase du rendu de l'essai disait « 9 nouveaux objets personnalisés et 23 relations »
    assert "11 nouveaux objets personnalisés et 26 relations" in sec6


def test_sds_196_contient_le_wbs(exec196):
    wbs = contenu_livrable(exec196, 1225)
    html = _build_sds(196)
    taches = [t for p in wbs.get("phases", []) for t in p.get("tasks", [])]
    assert taches, "le WBS sauvegardé n'a pas de tâches lisibles"
    manquantes = [t["id"] for t in taches if t["id"] not in html]
    assert manquantes == [], manquantes[:10]


def test_une_seule_regle_choisit_la_conception_en_vigueur():
    from app.services.version_en_vigueur import choisir_conception_en_vigueur
    lignes = [(1217, "architect_solution_design"),
              (1219, "architect_solution_design_revised_patch_data_model"),
              (1221, "architect_solution_design_revised_patch_automation_design"),
              (1222, "architect_solution_design_revised"),
              (1224, "architect_gap_analysis")]
    assert choisir_conception_en_vigueur(lignes) == 1222
    # contrôle négatif : sans révision, l'originale ; un patch seul n'est jamais « la conception »
    assert choisir_conception_en_vigueur(lignes[:3]) == 1217
    assert choisir_conception_en_vigueur([(5, "architect_solution_design_rev1_patch_ui_components")]) is None
    # boucle automatique : rev2 l'emporte sur rev1 et sur l'originale
    assert choisir_conception_en_vigueur([(1, "architect_solution_design"),
                                          (3, "architect_solution_design_rev1"),
                                          (6, "architect_solution_design_rev2")]) == 6


def test_chat_de_marcus_lit_la_conception_revisee(exec196, db_session):
    from app.services.contexte_projet_chat import _conception
    texte = _conception(db_session, 196, [])
    ligne = next(l for l in texte.splitlines() if l.startswith("Objets personnalisés"))
    assert "Parametre_SLA__mdt" in ligne and "Offer_Priority__mdt" in ligne  # 11 objets (1222)


def test_export_docx_de_secours_lit_la_conception_revisee(exec196):
    from app.services.document_generator import get_deliverables_from_db
    d = get_deliverables_from_db(196)
    sol = d["architect_solution"]
    sol = sol.get("content", sol) if isinstance(sol, dict) else sol
    assert len(sol["data_model"]["custom_objects"]) == 11


def _livrable(db, eid, type_, contenu):
    import json as _j
    from app.models.agent_deliverable import AgentDeliverable
    d = AgentDeliverable(execution_id=eid, agent_id=2, deliverable_type=type_,
                         content=_j.dumps({"content": contenu}))
    db.add(d); db.commit()
    return d.id


def test_reprise_les_artefacts_rechargés_prennent_la_conception_en_vigueur(exec196, db_session):
    """Boucle automatique : rev1 complète, puis les patchs de rev2 enregistrés, puis rev2
    en échec (pas de ligne complète rev2). La « dernière ligne itérée » était un PATCH :
    ARCHITECTURE devenait une seule section."""
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    rev1 = _livrable(db_session, 196, "architect_solution_design_rev1", {"marque": "rev1-complete"})
    _livrable(db_session, 196, "architect_solution_design_rev2_patch_ui_components", {"lwc": []})
    art = PMOrchestratorServiceV2(db_session)._load_existing_artifacts(196)
    assert art["ARCHITECTURE"]["content"] == {"marque": "rev1-complete"}, rev1
    assert art["COVERAGE"]["content"]["overall_coverage_score"] is not None


def test_build_prend_le_dernier_wbs(exec196, db_session):
    from app.services.version_en_vigueur import wbs_en_vigueur
    assert wbs_en_vigueur(db_session, 196).id == 1225
    nouveau = _livrable(db_session, 196, "architect_wbs", {"phases": []})
    assert wbs_en_vigueur(db_session, 196).id == nouveau


def test_build_ne_lit_plus_le_wbs_par_first():
    """prepare_build_phase prenait `.first()` sans ordre sur architect_wbs."""
    src = (RACINE / "backend" / "app" / "services" / "pm_orchestrator_service_v2.py").read_text()
    debut = src.index("# 3. Récupérer le WBS de Marcus")
    assert "wbs_en_vigueur(" in src[debut:debut + 600]
