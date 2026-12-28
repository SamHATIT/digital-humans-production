"""B14 — le contrôle de fin de BUILD, sur un BUILD déjà déployé : tests Apex dans l'org, couverture, automatisations.

    cd backend && python scripts/controler_build.py <execution> <projet> [--corriger]

Sans option : aucun crédit, aucun déploiement, base en lecture seule. `--corriger` : Diego refait les tests en échec
(crédits débités, déploiement dans l'org du projet) ; à lancer avec l'accord de Sam.
"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def main(execution: int, projet: int, corriger: bool) -> int:
    from app.database import SessionLocal
    from app.models.task_execution import TaskExecution
    from app.services.phased_build_executor import PhasedBuildExecutor
    db = SessionLocal()
    ex = PhasedBuildExecutor(projet, execution, db)
    if not corriger:
        ex.MAX_ESSAIS_TESTS = 1
    ex._registres = ex._charger_phases_deployees()
    if not ex._registres:
        print(f"aucune phase deployee pour l'execution {execution}")
        return 2
    for n, registre in sorted(ex._registres.items()):
        ex.context_registry.register_batch_output(n, registre)
    ex._taches_du_build = [{"task_id": t.task_id, "name": t.task_name, "task_type": t.task_type, "description": t.description}
                           for t in db.query(TaskExecution).filter(TaskExecution.execution_id == execution)]
    await ex.initialize()
    try:
        r = await ex._controler_l_org()
    finally:
        await ex.close()
    print(f"{'OK' if r['ok'] else 'ECHEC'} : {r['lances']} tests, {len(r['echecs'])} echec(s), couverture {r['couverture']} %")
    for e in r["echecs"]:
        print(f" - {e['classe']}.{e['methode']} : {e['message'][:200]}")
    if r["erreur"]:
        print(r["erreur"][:1500])
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--corriger"]
    if len(args) != 2 or not all(a.isdigit() for a in args):
        sys.exit(__doc__)
    if "--corriger" not in sys.argv:
        os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
    sys.exit(asyncio.run(main(int(args[0]), int(args[1]), "--corriger" in sys.argv)))
