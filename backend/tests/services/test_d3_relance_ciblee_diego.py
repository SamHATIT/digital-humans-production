"""D3 — relance ciblée Diego/Zara sur Elena FAIL.

Execution 184 (smoke) : pendant BUILD phase 2 (Apex), Elena (QA) envoie ses
issues. Au retry, Diego régénère TOUS les lots sans jamais voir le feedback —
trois FAILs à la suite, phase failed.

Attendu :
1. Diego et Zara reçoivent Elena's feedback (previous_feedback), comme Raj.
2. Au retry, seuls les lots dont un fichier est cité par les issues sont régénérés.
   Les autres lots conservent leur output byte-identique dans le résultat agrégé.
3. Issues sans fichier (problème global) ou fichier non produit par aucun lot
   → régénération de tout.
4. Premier essai et PASS : comportement inchangé (un generation par lot).
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.phased_build_executor import PhasedBuildExecutor

PHASE_CONFIG = {"phase": 2, "name": "business_logic", "agent": "diego"}

TASKS = [
    {"task_id": "T-1", "name": "FooService", "task_type": "apex_class", "description": "Foo"},
    {"task_id": "T-2", "name": "BarService", "task_type": "apex_class", "description": "Bar"},
    {"task_id": "T-3", "name": "BazService", "task_type": "apex_class", "description": "Baz"},
]

FEEDBACK = "Elena trouve un bug dans le test FooService"


def _fake_jordan():
    jordan = MagicMock()
    jordan.create_phase_branch = AsyncMock(return_value={"branch_name": "build/phase-2"})
    jordan.commit_files = AsyncMock(return_value=None)
    jordan.create_phase_pr = AsyncMock(return_value={"url": "https://example.test/pr/2"})
    jordan.deploy_phase = AsyncMock(
        return_value={"success": True, "deployed_components": ["FooService"]}
    )
    return jordan


def _fake_batch_files(task_name, version="v1"):
    return {
        "files": {
            f"force-app/main/default/classes/{task_name}.cls":
                f"// {task_name} {version}\npublic class {task_name} {{}}"
        }
    }


def _make_executor():
    ex = PhasedBuildExecutor(project_id=1, execution_id=1, db=MagicMock())
    ex.jordan_service = _fake_jordan()
    ex._update_phase_status = AsyncMock(return_value=None)
    ex._mark_tasks_completed = AsyncMock(return_value=None)
    return ex


def test_a_diego_recu_le_feedback_au_retry():
    """(a) Diego reçoit Elena's feedback (previous_feedback) sur retry."""
    ex = _make_executor()

    # Elena échoue toujours : on atteint le retry sans jamais passer Jordan
    ex._elena_review = AsyncMock(return_value={
        "verdict": "FAIL",
        "issues": [{"severity": "critical", "description": "bug", "file": "FooService.cls"}],
        "feedback_for_developer": FEEDBACK,
    })

    fake_build = MagicMock(return_value={
        "success": True,
        "content": {"files": {
            "force-app/main/default/classes/FooService.cls": "// FooService v2",
        }},
    })

    with patch("agents.roles.salesforce_developer_apex.generate_build", fake_build):
        result = asyncio.run(ex.execute_phase(PHASE_CONFIG, [TASKS[0]]))

    assert result["success"] is False  # toujours en FAIL après max retries
    calls = fake_build.call_args_list
    assert calls, "Diego jamais appelé"
    # Sur le retry au moins un appel a eu le feedback d'Elena
    feedbacks = [c.kwargs.get("previous_feedback") for c in calls]
    retour = [f for f in feedbacks if f and f.startswith(FEEDBACK)]
    assert retour, f"previous_feedback attendu mais trouve {feedbacks}"
    # 25/12/2026 : avec la version refusée, qu'il corrigeait sans la voir.
    assert all("YOUR PREVIOUS VERSION" in f for f in retour)


def test_b_tres_lots_un_fichier_cible_regenere_uniquement_le_lot_cible():
    """(b) Trois lots, Elena cite un fichier → seul ce lot est régénéré, les deux autres byte-identiques."""
    ex = _make_executor()

    # fake dépendant du feedback : un lot ne produit la v2 que lors du retry
    def fake_gen(agent, batch_tasks, phase, context, retry_feedback=""):
        name = batch_tasks[0]["name"]
        version = "v2" if retry_feedback else "v1"
        return _fake_batch_files(name, version)

    ex._generate_single_batch = AsyncMock(side_effect=fake_gen)

    ex._elena_review = AsyncMock(side_effect=[
        {"verdict": "FAIL", "issues": [{"severity": "critical", "description": "bug", "file": "BarService.cls"}],
         "feedback_for_developer": FEEDBACK},
        {"verdict": "PASS", "issues": [], "feedback_for_developer": ""},
    ])

    result = asyncio.run(ex.execute_phase(PHASE_CONFIG, TASKS))

    assert result["success"] is True
    agg = result["aggregated_snapshot"]
    files = agg["files"]
    assert files["force-app/main/default/classes/FooService.cls"].startswith("// FooService v1")
    assert files["force-app/main/default/classes/BarService.cls"].startswith("// BarService v2")
    assert files["force-app/main/default/classes/BazService.cls"].startswith("// BazService v1")

    # 1ère tentative : un appel par lot (3). Retry : 1 seul appel (BarService)
    assert ex._generate_single_batch.call_count == 4
    # Les deux lots conservés sont les fichiers attendus (byte-identiques)
    assert files["force-app/main/default/classes/FooService.cls"] == "// FooService v1\npublic class FooService {}"
    assert files["force-app/main/default/classes/BazService.cls"] == "// BazService v1\npublic class BazService {}"


def test_c_issues_sans_fichier_regenerent_tout():
    """(c) Issues sans fichier → tout régénère, comme aujourd'hui."""
    ex = _make_executor()

    ex._generate_single_batch = AsyncMock(
        side_effect=lambda agent, batch_tasks, phase, context, retry_feedback="":
            _fake_batch_files(batch_tasks[0]["name"], "v2" if retry_feedback else "v1")
    )

    ex._elena_review = AsyncMock(side_effect=[
        {"verdict": "FAIL", "issues": [{"severity": "critical", "description": "GLOBAL pb"}],
         "feedback_for_developer": FEEDBACK},
        {"verdict": "PASS", "issues": [], "feedback_for_developer": ""},
    ])

    result = asyncio.run(ex.execute_phase(PHASE_CONFIG, TASKS))

    assert result["success"] is True
    # 3 appels tentative 1 + 3 appels retry = 6
    assert ex._generate_single_batch.call_count == 6
    agg = result["aggregated_snapshot"]
    for name in ("FooService", "BarService", "BazService"):
        assert agg["files"][f"force-app/main/default/classes/{name}.cls"].startswith(f"// {name} v2")


def test_c_bis_fichier_non_produit_regenerent_tout():
    """(c') issues citant un fichier qu'aucun lot n'a produit → régénère tout."""
    ex = _make_executor()

    ex._generate_single_batch = AsyncMock(
        side_effect=lambda agent, batch_tasks, phase, context, retry_feedback="":
            _fake_batch_files(batch_tasks[0]["name"], "v2" if retry_feedback else "v1")
    )
    ex._elena_review = AsyncMock(side_effect=[
        {"verdict": "FAIL", "issues": [{"severity": "critical", "description": "bug", "file": "NonExistent.cls"}],
         "feedback_for_developer": FEEDBACK},
        {"verdict": "PASS", "issues": [], "feedback_for_developer": ""},
    ])

    result = asyncio.run(ex.execute_phase(PHASE_CONFIG, TASKS))

    assert result["success"] is True
    assert ex._generate_single_batch.call_count == 6  # 3 + 3


def test_d_pass_au_premier_essai_comportement_inchange():
    """(d) PASS au premier essai → un generation par lot, comme aujourd'hui."""
    ex = _make_executor()

    ex._generate_single_batch = AsyncMock(
        side_effect=lambda agent, batch_tasks, phase, context, retry_feedback="":
            _fake_batch_files(batch_tasks[0]["name"])
    )

    # Elena PASS au premier essai, pas de retry
    ex._elena_review = AsyncMock(return_value={
        "verdict": "PASS", "issues": [], "feedback_for_developer": "",
    })

    result = asyncio.run(ex.execute_phase(PHASE_CONFIG, TASKS))

    assert result["success"] is True
    assert ex._generate_single_batch.call_count == 3  # un appel par lot
    agg = result["aggregated_snapshot"]
    for name in ("FooService", "BarService", "BazService"):
        assert agg["files"][f"force-app/main/default/classes/{name}.cls"].startswith(f"// {name} v1")
