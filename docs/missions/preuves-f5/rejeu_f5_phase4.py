"""Mission F5 — CAL-10 et GL-12 : rejeu de la phase 4 et du SDS sur les données de l'exécution 196.

usage (depuis backend/ du worktree) :
  python ../docs/missions/preuves-f5/rejeu_f5_phase4.py --concurrences 1,4 --sortie DIR
  python ../docs/missions/preuves-f5/rejeu_f5_phase4.py --concurrences "" --sds   # SDS seul

Même cadre que `preuves-f1/rejeu_f1.py` :
- base JETABLE créée sur le serveur de la base de test, chargée avec le jeu versionné de 196
  (`tests/fixtures/f1_exec196.json.gz`), détruite à la fin ;
- dh_ui_db ouverte en lecture seule pour copier `model_pricing` ;
- profil `test_gpu_complet` (Bolt) posé dans CE processus seulement.

Phase 4 : c'est le code de production qui tourne (`PMOrchestratorServiceV2._execute_from_phase4`),
avec les vrais agents et le vrai routeur. Seul l'arrêt est ajouté : le checkpoint `phase4_experts`
lève une exception pour ne pas enchaîner sur la phase 5. Un passage par plafond
(`DH_EXPERTS_CONCURRENCE`), la durée est mesurée autour de l'appel.
"""
import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

BACKEND = Path("/root/workspace/wt-ui-adaptative/backend")
RACINE = BACKEND.parent

p = argparse.ArgumentParser()
p.add_argument("--concurrences", default="1,4")
p.add_argument("--sds", action="store_true")
p.add_argument("--sortie", default="")
a = p.parse_args()

sortie = Path(a.sortie or f"/tmp/f5sess/rejeu_{time.strftime('%H%M%S')}")
sortie.mkdir(parents=True, exist_ok=True)
JOURNAL = open(sortie / "journal.txt", "a", encoding="utf-8")


def dire(*x):
    ligne = time.strftime("%H:%M:%S ") + " ".join(str(y) for y in x)
    print(ligne, flush=True)
    JOURNAL.write(ligne + "\n"); JOURNAL.flush()


import psycopg2  # noqa: E402

base = open("/root/workspace/dh-ui-env/test_db_url").read().strip()
assert "dh_ui_db" not in base and "digital_humans_db" not in base, base
nom_base = f"f5_rejeu_{int(time.time())}"
maintenance = base.rsplit("/", 1)[0] + "/postgres"
cx = psycopg2.connect(maintenance); cx.autocommit = True
cx.cursor().execute(f'CREATE DATABASE "{nom_base}"'); cx.close()
os.environ["DATABASE_URL"] = base.rsplit("/", 1)[0] + "/" + nom_base
os.environ["DH_DEPLOYMENT_PROFILE"] = "test_gpu_complet"
dire("base jetable", nom_base, "profil test_gpu_complet (Bolt)")
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)


def detruire_base():
    try:
        from app.database import engine
        engine.dispose()
    except Exception:
        pass
    c = psycopg2.connect(maintenance); c.autocommit = True
    c.cursor().execute(f'DROP DATABASE IF EXISTS "{nom_base}" WITH (FORCE)'); c.close()
    dire("base jetable détruite", nom_base)


try:
    import app.main  # noqa: F401
    from app.database import Base, SessionLocal, engine
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    from tests.f1_donnees import charger_exec196, contenu_livrable
    data = charger_exec196(db)
    db.commit()
    user_id = data["executions"][0]["user_id"]
    project_id = data["executions"][0]["project_id"]
    src_url = [l.split("=", 1)[1].strip() for l in open(BACKEND / ".env") if l.startswith("DATABASE_URL=")][0]
    src = psycopg2.connect(src_url); src.set_session(readonly=True)
    cur = src.cursor(); cur.execute("SELECT * FROM model_pricing")
    cols = [d[0] for d in cur.description]; lignes = cur.fetchall(); src.close()
    from sqlalchemy import text as _t
    for l in lignes:
        db.execute(_t(f"INSERT INTO model_pricing ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})"),
                   dict(zip(cols, l)))
    db.commit()
    from app.models.credit import CreditBalance
    db.add(CreditBalance(user_id=user_id, included_credits=10_000_000, used_credits=0)); db.commit()
    dire("jeu 196 chargé ; model_pricing copié (lecture seule de dh_ui_db) :", len(lignes), "lignes")

    from app.models.execution import Execution
    from app.models.project import Project
    from app.services import pm_orchestrator_service_v2 as orch
    from app.services.execution_context import poser_execution_courante
    from app.services.llm_service import set_credit_owner

    class _ArretApresPhase4(Exception):
        pass

    for brut in [x for x in a.concurrences.split(",") if x]:
        os.environ["DH_EXPERTS_CONCURRENCE"] = brut
        execution = db.query(Execution).get(196)
        projet = db.query(Project).get(project_id)
        service = orch.PMOrchestratorServiceV2(db)

        def _checkpoint(ex, phase, _vrai=service._save_checkpoint):
            if phase == "phase4_experts":
                raise _ArretApresPhase4()
            return _vrai(ex, phase)
        service._save_checkpoint = _checkpoint

        resultats = {"execution_id": 196, "project_id": project_id, "agent_outputs": {},
                     "metrics": {"total_tokens": 0, "tokens_by_agent": {}, "execution_times": {}},
                     "artifacts": {"ARCHITECTURE": {"content": contenu_livrable(data, 1222)},
                                   "GAP": {"content": contenu_livrable(data, 1224)},
                                   "WBS": {"content": contenu_livrable(data, 1225)}}}
        poser_execution_courante(196)
        set_credit_owner(user_id)
        avant = db.execute(_t("SELECT count(*) FROM llm_interactions")).scalar()
        debut = time.monotonic()
        try:
            asyncio.run(service._execute_from_phase4(projet, execution, 196, project_id, resultats,
                                                     execution.selected_agents))
            issue = "fin sans arrêt (inattendu)"
        except _ArretApresPhase4:
            issue = "arrêt après la phase 4"
        except Exception as e:
            issue = f"ÉCHEC {type(e).__name__}: {e}"
        duree = time.monotonic() - debut
        db.rollback()
        appels = db.execute(_t(
            "SELECT agent_id, agent_mode, model, tokens_output, created_at, success FROM llm_interactions "
            "ORDER BY id OFFSET :n"), {"n": avant}).fetchall()
        ex = db.query(Execution).get(196)
        dire(f"PLAFOND {brut} : {issue} — phase 4 en {duree:.1f} s ; {len(appels)} appels LLM")
        for ap in appels:
            dire("   ", ap.agent_id, ap.agent_mode, ap.model, "sortie", ap.tokens_output,
                 ap.created_at.strftime("%H:%M:%S"), "ok" if ap.success else "ÉCHEC")
        etats = {k: v.get("state") for k, v in (ex.agent_execution_status or {}).items()
                 if k in ("qa", "devops", "data", "trainer")}
        dire("    états des experts :", etats, "; dégradations :",
             [d.get("motif") + " " + str(d.get("detail"))[:160] for d in (ex.degraded or [])])
        (sortie / f"phase4_plafond_{brut}.json").write_text(json.dumps(
            {"plafond": brut, "duree_s": round(duree, 1), "issue": issue, "etats": etats,
             "appels": [[ap.agent_id, ap.agent_mode, ap.model, ap.tokens_output,
                         ap.created_at.isoformat(), ap.success] for ap in appels]},
            ensure_ascii=False, indent=1))

    if a.sds:
        sys.path.insert(0, str(RACINE / "tools"))
        from build_sds import build_sds
        html = build_sds(196)
        (sortie / "SDS_196_rejeu_f5.html").write_text(html, encoding="utf-8")
        dire("SDS 196 régénéré :", len(html), "caractères")
finally:
    try:
        db.close()
    except Exception:
        pass
    detruire_base()
