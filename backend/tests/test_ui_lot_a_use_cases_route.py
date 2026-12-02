"""
UI adaptative, lot A / A1 — les use cases d'Olivia sont lisibles par l'interface.

Constat (02/12/2026, requete sur dh_ui_db, copie de production) : le livrable
`ba_use_cases` ne contient qu'un pointeur
(`{"storage": "database-first", "table": "deliverable_items", "total_ucs": 53}`,
153 caracteres). Les UC eux-memes sont dans `deliverable_items`, et **aucune
route ne les expose** : le visualiseur ne pouvait afficher que le pointeur.

La route `GET /api/deliverables/executions/{id}/use-cases` les rend, avec le
meme cloisonnement que les autres routes du routeur (404 hors proprietaire).
"""
from app.main import app
from app.models.deliverable_item import DeliverableItem
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.utils.dependencies import get_current_user

URL = "/api/deliverables/executions/{eid}/use-cases"


def _user(db, email):
    u = User(email=email, hashed_password="x", name=email, subscription_tier="team")
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _execution(db, user):
    p = Project(user_id=user.id, name="UC")
    db.add(p)
    db.commit()
    db.refresh(p)
    e = Execution(project_id=p.id, user_id=user.id, selected_agents=["ba"], status=ExecutionStatus.COMPLETED)
    db.add(e)
    db.commit()
    db.refresh(e)
    return e


def _uc(db, execution, item_id, parent, parsed=True, item_type="use_case"):
    db.add(DeliverableItem(
        execution_id=execution.id,
        agent_id="ba",
        parent_ref=parent,
        item_id=item_id,
        item_type=item_type,
        content_parsed={"id": item_id, "title": f"Titre {item_id}", "actor": "Agent"} if parsed else None,
        content_raw="{brut}",
        parse_success=parsed,
    ))
    db.commit()


def _auth(user):
    async def _o():
        return user
    app.dependency_overrides[get_current_user] = _o


def test_la_route_rend_les_use_cases_de_l_execution(client, db_session):
    user = _user(db_session, "uc-a@example.test")
    execution = _execution(db_session, user)
    _uc(db_session, execution, "UC-002-01", "BR-002")
    _uc(db_session, execution, "UC-001-01", "BR-001")
    _uc(db_session, execution, "UC-001-02", "BR-001", parsed=False, item_type="use_case_raw")
    _auth(user)

    r = client.get(URL.format(eid=execution.id))
    assert r.status_code == 200, r.text
    corps = r.json()
    ids = [u["item_id"] for u in corps["use_cases"]]
    assert ids == ["UC-001-01", "UC-001-02", "UC-002-01"], "tri par identifiant"
    premier = corps["use_cases"][0]
    assert premier["parent_ref"] == "BR-001"
    assert premier["content"]["title"] == "Titre UC-001-01"
    # un UC dont le parsing a echoue n'est pas cache : il est signale
    brut = corps["use_cases"][1]
    assert brut["parse_success"] is False
    assert brut["content"] is None
    assert brut["content_raw"] == "{brut}"
    assert corps["total"] == 3


def test_la_route_est_cloisonnee(client, db_session):
    proprietaire = _user(db_session, "uc-b@example.test")
    intrus = _user(db_session, "uc-c@example.test")
    execution = _execution(db_session, proprietaire)
    _uc(db_session, execution, "UC-001-01", "BR-001")
    _auth(intrus)
    r = client.get(URL.format(eid=execution.id))
    assert r.status_code == 404, r.text
