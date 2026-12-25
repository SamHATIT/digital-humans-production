"""B13 — validation à blanc, par Salesforce, des vraies réponses d'un BUILD. Aucun crédit, aucune écriture.

    cd backend && python scripts/rejeu_build_a_blanc.py <execution> <projet> <phase>

Les réponses viennent de `llm_interactions` (la dernière par tâche), passent par le code de cette branche, puis par
`sf project deploy start --dry-run` sur l'org du projet. Tout déploiement réel et toute écriture de données sont bloqués ici,
et la base est ouverte en lecture seule. À lancer avant toute fusion qui touche au BUILD, phase par phase : les phases
précédentes doivent déjà être dans l'org.
"""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
_run = subprocess.run


class ValidationReussie(RuntimeError):
    """La validation à blanc est passée ; le déploiement réel qui suit est arrêté ici."""


def _garde(cmd, *a, **k):
    c = list(cmd) if isinstance(cmd, (list, tuple)) else str(cmd).split()
    if c[:4] == ["sf", "project", "deploy", "start"]:
        if "--dry-run" not in c:
            raise ValidationReussie("VALIDATION A BLANC REUSSIE")
    elif c[:1] == ["sf"] and c[1:3] not in (["org", "display"], ["org", "list"], ["org", "login"], ["org", "logout"], ["data", "query"], ["project", "retrieve"], ["sobject", "describe"]):
        raise RuntimeError(f"commande non autorisee en rejeu : {c[:4]}")
    return _run(cmd, *a, **k)


def _lots(db, execution, phase):
    from sqlalchemy import text

    from agents.roles.salesforce_admin import _parse_build_v2_response
    from agents.roles.salesforce_developer_apex import _parse_code_files, sanitize_apex_code
    from agents.roles.salesforce_developer_lwc import parse_lwc_files_robust
    agent, mode = {2: ("diego", "build"), 3: ("zara", "build")}.get(phase, ("raj", f"build_v2_phase{phase}"))
    lignes = db.execute(text("""
        SELECT DISTINCT ON (task_id) id, response FROM llm_interactions
        WHERE execution_id = :e AND agent_id = :a AND agent_mode = :m AND success ORDER BY task_id, id DESC
    """), {"e": execution, "a": agent, "m": mode}).fetchall()
    for _, r in sorted(lignes):
        if phase == 2:
            yield {"files": {c: sanitize_apex_code(t) for c, t in _parse_code_files(r).items()}}
        elif phase == 3:
            yield {"files": parse_lwc_files_robust(r)}
        else:
            yield _parse_build_v2_response(r, phase)


async def main(execution: int, projet: int, phase: int) -> int:
    from sqlalchemy import text

    from app.database import SessionLocal
    from app.services.champs_metadonnees import partage_des_objets
    from app.services.jordan_deploy_service import JordanDeployService
    from app.services.phase_aggregator import PhaseAggregator
    from app.services.phased_build_executor import PhasedBuildExecutor
    db = SessionLocal()
    lots = list(_lots(db, execution, phase))
    if not lots:
        print(f"aucune reponse pour la phase {phase} de l'execution {execution}")
        return 2
    ag = PhaseAggregator().aggregate(phase, lots)
    if phase == 5:
        registre = db.execute(text("SELECT deploy_result->'registre' FROM build_phase_executions WHERE execution_id = :e "
                                   "AND phase_number = 1"), {"e": execution}).scalar() or {}
        partage_des_objets(ag, registre.get("operations") or [])
    refus = PhasedBuildExecutor(projet, execution, db)._controles_gratuits(phase, ag)
    print(f"{len(lots)} lots, {len(ag.get('operations') or [])} operations, {len(ag['files'])} fichiers")
    for i in (refus or {}).get("issues") or []:
        print("controle gratuit :", i.get("file"), ":", i.get("issue"))
    subprocess.run = _garde
    jordan = JordanDeployService(projet, db, execution)
    await jordan.initialize()
    async with jordan._acces():
        r = await asyncio.to_thread(jordan.sf_admin_service.execute_plan, {"operations": ag.get("operations") or [], "files": ag["files"]})
    ok = any("VALIDATION A BLANC REUSSIE" in e for e in r.errors)
    print("SALESFORCE :", "accepte a blanc" if ok else "refuse")
    for e in [] if ok else r.errors:
        print(" -", e)
    return 0 if ok and not refus else 1


if __name__ == "__main__":
    if len(sys.argv) != 4 or not all(x.isdigit() for x in sys.argv[1:]):
        sys.exit(__doc__)
    sys.exit(asyncio.run(main(*map(int, sys.argv[1:]))))
