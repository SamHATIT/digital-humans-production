"""Mission F5 — CAL-03/04/05 : une reprise part de `last_completed_phase` ; un checkpoint inconnu est
refusé, jamais rejoué depuis le début (règle 6).

Mesuré le 05/12 sur la branche (lu) :
- `/resume` d'une exécution FAILED avec un checkpoint connu reprend à la suite (vague 1 / file C,
  `test_vague1_c_prod05_reprise_checkpoint.py`) ;
- mais un checkpoint **inconnu** était seulement journalisé, puis `/resume` repartait des BR
  validées (phase 2 : Olivia, Emma et Marcus rejoués et refacturés) ;
- `/retry` déduisait alors la reprise du statut par agent, sinon de `phase1` (tout rejoué) ;
- `execute_workflow`, sans `resume_from`, ignorait un checkpoint inconnu et repartait de la phase 1.
"""
import pytest

from app.main import app
from app.models.business_requirement import BusinessRequirement, BRStatus
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
from app.utils.dependencies import get_current_user, get_current_user_from_token_or_header

RESUME_URL = "/api/pm-orchestrator/execute/{eid}/resume"
RETRY_URL = "/api/pm-orchestrator/execute/{eid}/retry"


def _montage(db, checkpoint):
    user = User(email=f"f5-cal03-{checkpoint}@example.test", hashed_password="x", name="F5",
                subscription_tier="team")
    db.add(user)
    db.commit()
    projet = Project(user_id=user.id, name="F5 CAL-03")
    db.add(projet)
    db.commit()
    ex = Execution(project_id=projet.id, user_id=user.id, selected_agents=["pm", "ba"],
                   agent_execution_status={"pm": {"state": "completed"}},
                   status=ExecutionStatus.FAILED, execution_state="failed",
                   last_completed_phase=checkpoint)
    db.add(ex)
    db.commit()
    db.add(BusinessRequirement(project_id=projet.id, execution_id=ex.id, br_id="BR-001",
                               requirement="Une exigence validée", order_index=0,
                               status=BRStatus.VALIDATED))
    db.commit()
    db.refresh(ex)

    async def _override():
        return user
    app.dependency_overrides[get_current_user] = _override
    app.dependency_overrides[get_current_user_from_token_or_header] = _override
    return ex


@pytest.fixture
def enfiles(monkeypatch):
    appels = []

    class _Job:
        def __init__(self, job_id):
            self.job_id = job_id

    class _Pool:
        async def enqueue_job(self, name, *a, **kw):
            appels.append({"name": name, "kwargs": kw})
            return _Job(kw.get("_job_id", "double"))

    async def _pool():
        return _Pool()

    for module in ("execution_routes", "retry_routes"):
        monkeypatch.setattr(f"app.api.routes.orchestrator.{module}.get_redis_pool", _pool)
    return appels


@pytest.mark.parametrize("url", [RESUME_URL, RETRY_URL])
def test_un_checkpoint_inconnu_est_refuse(client, db_session, enfiles, url):
    ex = _montage(db_session, "phase7_inventee")
    r = client.post(url.format(eid=ex.id))
    assert r.status_code == 409, f"{url} : {r.status_code} {r.text} — enfilé : {enfiles}"
    assert "phase7_inventee" in r.text
    assert enfiles == [], "un checkpoint inconnu a été rejoué"
    db_session.expire_all()
    assert db_session.query(Execution).get(ex.id).status == ExecutionStatus.FAILED


@pytest.mark.parametrize("url", [RESUME_URL, RETRY_URL])
def test_controle_un_checkpoint_connu_reprend_a_la_suite(client, db_session, enfiles, url):
    ex = _montage(db_session, "phase2_5_emma")
    r = client.post(url.format(eid=ex.id))
    assert r.status_code == 202, r.text
    assert enfiles[0]["kwargs"]["resume_from"] == "phase3"


@pytest.mark.asyncio
async def test_le_workflow_ne_rejoue_pas_un_checkpoint_inconnu(db_session, monkeypatch):
    """Sans `resume_from`, `execute_workflow` lit le checkpoint ; inconnu, il ne repart pas de la
    phase 1 : l'exécution échoue avec un motif, et aucun agent n'est appelé."""
    ex = _montage(db_session, "phase7_inventee")
    appels = []

    async def _agent(self, *a, **k):
        appels.append(k.get("agent_id"))
        return {"success": False, "error": "ne devrait pas être appelé"}

    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent", _agent)
    resultat = await PMOrchestratorServiceV2(db_session).execute_workflow(
        execution_id=ex.id, project_id=ex.project_id)
    assert appels == [], f"agents rejoués malgré un checkpoint inconnu : {appels}"
    assert resultat.get("success") is False
    assert "phase7_inventee" in str(resultat.get("error"))
