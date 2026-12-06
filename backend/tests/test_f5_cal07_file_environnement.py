"""Mission F5 — CAL-07 : les reprises et le BUILD enfilent sur une file servie.

Mesuré le 05/12 :
- `file_de_reprise` (vague 1 / file C) rendait la file mémorisée sur l'exécution, servie ou non.
  `dh_ui_db` compte 7 exécutions portant `arq_queue_name = 'digital-humans'` (copiées de la
  production) : reprises dans le studio de test (Redis base 4, file `dh-ui`), elles partaient sur
  une file qu'aucun worker de cet environnement ne sert, et attendaient pour toujours ;
- `POST /projects/{id}/start-build` enfilait en dur sur `"digital-humans"`, sans `_job_id` ni
  `arq_job_id` : en test, le BUILD partait sur la file de production, et aucune réconciliation
  ne pouvait juger son job.

Règle retenue : la file mémorisée si un worker vivant la sert (clé `<file>:health-check` d'ARQ),
sinon la file de l'environnement, et le journal le dit. La file mémorisée garde ainsi son rôle
(l'exécution 174 reprise sur un autre profil de modèle, vague 1 / file C).
"""
import logging

import pytest
from arq.constants import health_check_key_suffix

from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.workers.arq_config import ARQ_QUEUE_NAME, get_redis_pool
from app.workers.enqueue import file_de_reprise


def _execution(file):
    return Execution(id=1, project_id=1, arq_queue_name=file)


@pytest.mark.asyncio
async def test_une_file_memorisee_sans_worker_cede_a_celle_de_l_environnement(caplog):
    pool = await get_redis_pool()
    await pool.delete("digital-humans-f5" + health_check_key_suffix)
    with caplog.at_level(logging.WARNING):
        file = await file_de_reprise(pool, _execution("digital-humans-f5"))
    assert file == ARQ_QUEUE_NAME
    assert any("digital-humans-f5" in r.getMessage() for r in caplog.records), "repli muet"


@pytest.mark.asyncio
async def test_controle_une_file_memorisee_servie_est_gardee():
    pool = await get_redis_pool()
    cle = "file-du-profil-gpu-f5" + health_check_key_suffix
    await pool.set(cle, b"worker vivant", ex=30)
    try:
        assert await file_de_reprise(pool, _execution("file-du-profil-gpu-f5")) == \
            "file-du-profil-gpu-f5"
    finally:
        await pool.delete(cle)


@pytest.mark.asyncio
async def test_sans_file_memorisee_la_file_de_l_environnement():
    pool = await get_redis_pool()
    assert await file_de_reprise(pool, _execution(None)) == ARQ_QUEUE_NAME


def test_start_build_enfile_sur_la_file_de_l_environnement_avec_un_job_identifie(
        client, db_session, monkeypatch):
    from app.main import app
    from app.utils.dependencies import get_current_user, get_current_user_from_token_or_header

    user = User(email="f5-cal07-build@example.test", hashed_password="x", name="F5",
                subscription_tier="team")
    db_session.add(user)
    db_session.commit()
    projet = Project(user_id=user.id, name="F5 CAL-07 build")
    db_session.add(projet)
    db_session.commit()
    ex = Execution(project_id=projet.id, user_id=user.id, selected_agents=[],
                   agent_execution_status={}, status=ExecutionStatus.COMPLETED,
                   execution_state="sds_complete")
    db_session.add(ex)
    db_session.commit()

    from app.services.pm_orchestrator_service_v2 import BuildPhaseService
    monkeypatch.setattr(BuildPhaseService, "prepare_build_phase",
                        lambda self, pid, uid: {"success": True, "execution_id": ex.id,
                                                "tasks_created": 3})
    enfiles = []

    class _Job:
        def __init__(self, job_id):
            self.job_id = job_id

    class _Pool:
        async def enqueue_job(self, name, *a, **kw):
            enfiles.append(kw)
            return _Job(kw.get("_job_id"))

    async def _pool():
        return _Pool()

    monkeypatch.setattr("app.api.routes.orchestrator.build_routes.get_redis_pool", _pool)

    async def _override():
        return user
    app.dependency_overrides[get_current_user] = _override
    app.dependency_overrides[get_current_user_from_token_or_header] = _override

    r = client.post(f"/api/pm-orchestrator/projects/{projet.id}/start-build")
    assert r.status_code == 200, r.text
    assert enfiles and enfiles[0]["_queue_name"] == ARQ_QUEUE_NAME, enfiles
    assert enfiles[0].get("_job_id"), "BUILD enfilé sans identifiant de job"
    db_session.expire_all()
    relue = db_session.query(Execution).get(ex.id)
    assert relue.arq_job_id == enfiles[0]["_job_id"]
    assert relue.arq_queue_name == ARQ_QUEUE_NAME
