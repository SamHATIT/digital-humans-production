"""Correctifs Arvelle (14/12/2026), point 7 — les UC du dernier lot sont rattachés à leur exigence.

Défaut (199) : l'index 3.1 s'arrêtait à UC-030-04 ; UC-031-01 à 05 n'apparaissaient qu'en annexe et
en 6.11, et le digest d'Emma (4.1) titrait BR-031 « BR non renseigné dans les UC-031, regroupement
inféré ». Cause (lue dans le code, constatée en base) : les BR partent par lots de 2 ; avec 31 BR, le
dernier lot n'a que BR-031 et part en mode « une exigence » (`business_requirement`), où le modèle
n'écrit pas `parent_br` dans chaque UC. `deliverable_items.parent_ref` vaut bien BR-031, mais
`build_sds` (index 3.1) et `_get_use_cases` (entrée d'Emma, de Marcus…) ne lisent que le contenu.

Correctif : à l'écriture, `parent_br` manquant = l'exigence du lot si elle est seule, ou celle que
désigne l'identifiant du UC (UC-031-xx → BR-031) si elle est dans le lot ; sinon rien n'est deviné
(erreur au journal). À la lecture (données déjà en base) : `parent_ref` seulement s'il est cohérent
avec l'identifiant du UC.
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest

from app.models.deliverable_item import DeliverableItem
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2


@pytest.fixture
def execution(db_session):
    s = uuid.uuid4().hex[:8]
    u = User(email=f"uc-{s}@exemple.test", hashed_password="x", name=f"UC {s}")
    db_session.add(u)
    db_session.commit()
    p = Project(user_id=u.id, name="Arvelle (test UC)")
    db_session.add(p)
    db_session.commit()
    e = Execution(project_id=p.id, user_id=u.id, status=ExecutionStatus.RUNNING)
    db_session.add(e)
    db_session.commit()
    return e


def _resultat(*ucs):
    return {"success": True, "output": {"content": {"use_cases": list(ucs)}}}


def _contenus(db_session, e):
    db_session.expire_all()
    return {i.item_id: (i.parent_ref, (i.content_parsed or {}).get("parent_br"))
            for i in db_session.query(DeliverableItem).filter_by(execution_id=e.id)}


def test_lot_d_une_seule_exigence_les_uc_portent_leur_br(db_session, execution):
    s = PMOrchestratorServiceV2(db_session)
    s._save_use_cases_from_result(execution.id, "BR-031", _resultat({"id": "UC-031-01", "title": "a"},
                                                                    {"id": "UC-031-02", "title": "b"}),
                                  brs_du_lot=["BR-031"])
    assert _contenus(db_session, execution) == {"UC-031-01": ("BR-031", "BR-031"),
                                                 "UC-031-02": ("BR-031", "BR-031")}


def test_lot_de_deux_le_br_vient_de_l_identifiant_du_uc(db_session, execution):
    s = PMOrchestratorServiceV2(db_session)
    s._save_use_cases_from_result(execution.id, "BR-029", _resultat({"id": "UC-030-01", "title": "a"},
                                                                    {"id": "UC-029-01", "title": "b",
                                                                     "parent_br": "BR-029"}),
                                  brs_du_lot=["BR-029", "BR-030"])
    assert _contenus(db_session, execution) == {"UC-030-01": ("BR-030", "BR-030"),
                                                 "UC-029-01": ("BR-029", "BR-029")}


def test_controle_negatif_rien_n_est_devine(db_session, execution):
    s = PMOrchestratorServiceV2(db_session)
    s._save_use_cases_from_result(execution.id, "BR-029", _resultat({"id": "UC-X1", "title": "a"}),
                                  brs_du_lot=["BR-029", "BR-030"])
    assert _contenus(db_session, execution)["UC-X1"][1] is None


def _uc_en_base(db_session, e, item_id, parent_ref, contenu):
    db_session.add(DeliverableItem(execution_id=e.id, agent_id="ba", parent_ref=parent_ref, item_id=item_id,
                                   item_type="use_case", content_parsed=contenu, parse_success=True))
    db_session.commit()


def test_lecture_des_uc_deja_en_base(db_session, execution):
    _uc_en_base(db_session, execution, "UC-031-01", "BR-031", {"id": "UC-031-01", "title": "a"})
    _uc_en_base(db_session, execution, "UC-030-01", "BR-029", {"id": "UC-030-01", "title": "b"})  # incohérent
    _uc_en_base(db_session, execution, "UC-029-01", "BR-029", {"id": "UC-029-01", "parent_br": "BR-029"})
    ucs = {u["id"]: u.get("parent_br") for u in PMOrchestratorServiceV2(db_session)._get_use_cases(execution.id)}
    assert ucs == {"UC-031-01": "BR-031", "UC-030-01": None, "UC-029-01": "BR-029"}

    outils = str(Path(__file__).resolve().parents[2] / "tools")
    if outils not in sys.path:
        sys.path.insert(0, outils)
    from lib.collect_sds import collect_use_cases
    r = collect_use_cases(execution.id)
    assert sorted(r["by_br"]) == ["BR-029", "BR-031"]
    assert [u["id"] for u in r["by_br"]["BR-031"]] == ["UC-031-01"]
