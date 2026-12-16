"""§4 mission plateforme Fontanel (16/12/2026) — les gestes de l'atelier atteignent la révision.

Défaut (exécution 200, `dh_ui_db` en lecture) : `validation_history` de la porte d'architecture =
`{"approved": true, "annotations": null, "decided_at": "2026-12-16T14:17:21"}` ; les gestes de Sam
(« I validate AD-01 » … « AD-10 », `project_conversations` 147 à 175, 14:14:48 → 14:19:56) ne sont
que des messages au chat de Marcus. La révision (`retour_client`) ne lit que la décision de la porte.

Attendu : chaque geste de l'atelier sur AD-xx devient une `AnnotationStructuree` rangée pour la
porte ; `/resume` la porte dans la décision ; `retour_client` la relit au patch de `data_model`.
"""
from __future__ import annotations

import json

import pytest

from app.main import app
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.services import retour_client as rc
from app.utils.dependencies import get_current_user, get_current_user_from_token_or_header

RESUME_URL = "/api/pm-orchestrator/execute/{eid}/resume"
REVUE_URL = "/api/pm-orchestrator/execute/{eid}/revue-atelier"
DECISIONS = [f"AD-{i:02d}" for i in range(1, 11)]


# ───────────── retour_client : une décision AD-xx est un élément de data_model ─────────────

def _ann(element_id, statut="a_modifier", commentaire="Revoir"):
    return {"element_id": element_id, "type_livrable": "architecture", "statut": statut, "commentaire": commentaire}


def test_verifier_accepte_une_decision_d_architecture():
    sortie = rc.verifier_annotations("after_architecture", False, [_ann("AD-06")])
    assert sortie[0]["element_id"] == "AD-06"


def test_controle_negatif_un_identifiant_quelconque_reste_refuse():
    with pytest.raises(rc.AnnotationsRefusees):
        rc.verifier_annotations("after_architecture", False, [_ann("ZZ-06")])


def test_la_reprise_d_une_decision_va_au_patch_de_data_model():
    hist = [{"gate": "after_architecture", "approved": False,
             "annotations": [_ann("AD-06", commentaire="Un seul jeu de champs de retour atelier, sur WorkOrder.")]}]
    bloc = rc.retour_client_pour(hist, "architect", "patch", {"section_key": "data_model"})
    assert bloc and "[AD-06] Un seul jeu de champs de retour atelier, sur WorkOrder." in bloc
    # Contrôle négatif : le patch d'une autre section ne la reçoit pas.
    assert rc.retour_client_pour(hist, "architect", "patch", {"section_key": "security_model"}) is None
    assert "data_model" in rc.sections_a_reviser({}, hist)


def test_une_remarque_sur_une_decision_validee_est_relue():
    """Annoter = statut ok + commentaire : la remarque arrive à Marcus (elle était perdue)."""
    hist = [{"gate": "after_architecture", "approved": False, "annotations": [
        _ann("AD-01"), _ann("AD-03", statut="ok", commentaire="Garder Scheduler, mais vérifier la licence."),
        _ann("AD-04", statut="ok", commentaire=None)]}]
    bloc = rc.retour_client_pour(hist, "architect", "patch", {"section_key": "data_model"})
    assert "Garder Scheduler, mais vérifier la licence." in bloc
    assert "AD-04" in bloc


# ───────────── routes : l'atelier range les gestes, la porte les porte ─────────────

def _user(db):
    u = User(email="fontanel-atelier@example.test", hashed_password="x", name="Atelier", subscription_tier="team")
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _execution(db, user, status=ExecutionStatus.WAITING_ARCHITECTURE_VALIDATION):
    p = Project(user_id=user.id, name="Fontanel atelier")
    db.add(p)
    db.commit()
    db.refresh(p)
    e = Execution(project_id=p.id, user_id=user.id, selected_agents=["architect"], agent_execution_status={},
                  status=status, validation_history=[])
    db.add(e)
    db.commit()
    db.refresh(e)
    return e


@pytest.fixture
def connecte(db_session, monkeypatch):
    user = _user(db_session)

    async def _moi():
        return user
    app.dependency_overrides[get_current_user] = _moi
    app.dependency_overrides[get_current_user_from_token_or_header] = _moi

    class _Livrable:
        content = json.dumps({"content": {"data_model": {"architecture_decisions": [
            {"id": i, "topic": f"Sujet {i}", "decision": "…"} for i in DECISIONS]}}})
    from app.services import version_en_vigueur
    monkeypatch.setattr(version_en_vigueur, "conception_en_vigueur", lambda db, eid: _Livrable())
    yield user
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_current_user_from_token_or_header, None)


@pytest.fixture
def enfiles(monkeypatch):
    calls = []

    class _Job:
        job_id = "test-job"

    class _Pool:
        async def enqueue_job(self, name, *a, **kw):
            calls.append(name)
            return _Job()

    async def _pool():
        return _Pool()
    monkeypatch.setattr("app.api.routes.orchestrator.execution_routes.get_redis_pool", _pool, raising=False)
    return calls


def _geste(client, eid, element_id, statut, commentaire=None):
    return client.put(f"{REVUE_URL.format(eid=eid)}/{element_id}", json={"statut": statut, "commentaire": commentaire})


def test_les_gestes_sont_ranges_puis_relus(client, db_session, connecte):
    e = _execution(db_session, connecte)
    assert _geste(client, e.id, "AD-01", "ok").status_code == 200
    assert _geste(client, e.id, "AD-03", "ok", "Vérifier la licence Scheduler").status_code == 200
    assert _geste(client, e.id, "AD-06", "a_modifier", "Un seul jeu de champs").status_code == 200
    assert _geste(client, e.id, "AD-01", "a_modifier", "Finalement non").status_code == 200  # le dernier gagne
    r = client.get(REVUE_URL.format(eid=e.id))
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["porte_ouverte"] is True
    assert [a["element_id"] for a in corps["annotations"]] == ["AD-01", "AD-03", "AD-06"]
    assert corps["annotations"][0]["statut"] == "a_modifier"
    assert corps["compte"] == {"valide": 0, "annote": 1, "reprise": 2}


def test_une_reprise_sans_commentaire_est_refusee(client, db_session, connecte):
    e = _execution(db_session, connecte)
    assert _geste(client, e.id, "AD-06", "a_modifier").status_code == 422


def test_une_decision_inconnue_est_refusee(client, db_session, connecte):
    e = _execution(db_session, connecte)
    assert _geste(client, e.id, "AD-11", "ok").status_code == 404
    assert _geste(client, e.id, "UC-001-01", "ok").status_code == 404


def test_porte_fermee_le_geste_est_refuse(client, db_session, connecte):
    """Contrôle négatif : la 200 après 14:17:21 (porte approuvée, exécution repartie)."""
    e = _execution(db_session, connecte, status=ExecutionStatus.RUNNING)
    r = _geste(client, e.id, "AD-03", "ok")
    assert r.status_code == 409, r.text
    db_session.refresh(e)
    assert not e.revue_atelier
    assert client.get(REVUE_URL.format(eid=e.id)).json()["porte_ouverte"] is False


def test_la_revision_porte_les_gestes_de_l_atelier(client, db_session, connecte, enfiles):
    e = _execution(db_session, connecte)
    _geste(client, e.id, "AD-01", "ok")
    _geste(client, e.id, "AD-06", "a_modifier", "Un seul jeu de champs")
    r = client.post(RESUME_URL.format(eid=e.id), json={"action": "revise_architecture", "annotations": []})
    assert r.status_code == 202, r.text
    db_session.refresh(e)
    derniere = e.validation_history[-1]
    assert derniere["gate"] == "after_architecture" and derniere["approved"] is False
    assert {(a["element_id"], a["statut"]) for a in derniere["annotations"]} == {("AD-01", "ok"), ("AD-06", "a_modifier")}
    assert not e.revue_atelier  # consommée : une seule liste, dans la décision
    assert enfiles == ["resume_architecture_task"]
    bloc = rc.retour_client_pour(e.validation_history, "architect", "patch", {"section_key": "data_model"})
    assert "[AD-06] Un seul jeu de champs" in bloc


def test_l_approbation_porte_les_validations_de_l_atelier(client, db_session, connecte, enfiles):
    e = _execution(db_session, connecte)
    for i in DECISIONS:
        _geste(client, e.id, i, "ok")
    r = client.post(RESUME_URL.format(eid=e.id), json={"action": "approve_architecture"})
    assert r.status_code == 202, r.text
    db_session.refresh(e)
    derniere = e.validation_history[-1]
    assert derniere["approved"] is True
    assert [a["element_id"] for a in derniere["annotations"]] == DECISIONS


def test_approuver_avec_une_reprise_demandee_est_refuse(client, db_session, connecte, enfiles):
    e = _execution(db_session, connecte)
    _geste(client, e.id, "AD-06", "a_modifier", "Un seul jeu de champs")
    r = client.post(RESUME_URL.format(eid=e.id), json={"action": "approve_architecture"})
    assert r.status_code == 400 and "AD-06" in r.text
    assert enfiles == []
    db_session.refresh(e)
    assert e.revue_atelier and "AD-06" in e.revue_atelier  # rien de perdu


def test_controle_negatif_sans_geste_la_decision_est_inchangee(client, db_session, connecte, enfiles):
    e = _execution(db_session, connecte)
    r = client.post(RESUME_URL.format(eid=e.id), json={"action": "approve_architecture"})
    assert r.status_code == 202, r.text
    db_session.refresh(e)
    assert e.validation_history[-1]["annotations"] is None


def test_le_meme_element_des_deux_cotes_est_refuse(client, db_session, connecte, enfiles):
    e = _execution(db_session, connecte)
    _geste(client, e.id, "AD-06", "ok")
    r = client.post(RESUME_URL.format(eid=e.id),
                    json={"action": "revise_architecture", "annotations": [_ann("AD-06")]})
    assert r.status_code == 400 and "AD-06" in r.text
    assert enfiles == []
