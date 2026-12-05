"""Mission F2 — rejeu de la validation de couverture d'Emma sur les conceptions de l'exécution 196.

usage (depuis backend/ du worktree) :
  python ../docs/missions/preuves-f2/rejeu_f2.py --profil bolt      --livrables 1217,1222 --sortie DIR
  python ../docs/missions/preuves-f2/rejeu_f2.py --profil anthropic --livrables 1217 --budget 1.0 --sortie DIR

- Base JETABLE (gabarit TEST_DATABASE_URL du banc), chargée avec le jeu versionné de 196
  (tests/fixtures/f1_exec196.json.gz), détruite à la fin. dh_ui_db n'est ouverte qu'en lecture
  seule (set_session(readonly=True)) pour copier model_pricing.
- Le vrai code : ResearchAnalystAgent().run({"mode": "validate"}) avec l'entrée que l'orchestrateur
  construit (PMOrchestratorServiceV2._entree_validation : exigences et objets de l'org).
- --controle-negatif : rejoue aussi 1222 sans DH_Draft_Reply (éléments retirés de l'inventaire) et
  avec un besoin typé qui le demande.
- Profil posé dans CE processus seulement (aucune unité, aucun env.sh modifié).
"""
import argparse
import contextvars
import copy
import json
import os
import sys
import time
import traceback
from pathlib import Path

BACKEND = Path("/root/workspace/wt-ui-adaptative/backend")

p = argparse.ArgumentParser()
p.add_argument("--profil", choices=["bolt", "anthropic"], required=True)
p.add_argument("--livrables", default="1217,1222")
p.add_argument("--budget", type=float, default=0.0)
p.add_argument("--seuil", type=float, default=None, help="force SEUIL_COUVERTURE (harnais, déclaré)")
p.add_argument("--controle-negatif", action="store_true")
p.add_argument("--sortie", required=True)
a = p.parse_args()

sortie = Path(a.sortie)
sortie.mkdir(parents=True, exist_ok=True)
JOURNAL = open(sortie / "journal.txt", "a", encoding="utf-8")


def dire(*x):
    ligne = time.strftime("%H:%M:%S ") + " ".join(str(y) for y in x)
    print(ligne, flush=True)
    JOURNAL.write(ligne + "\n"); JOURNAL.flush()


import psycopg2  # noqa: E402

base = open("/root/workspace/dh-ui-env/test_db_url").read().strip()
assert "dh_ui_db" not in base and "digital_humans_db" not in base, base
nom_base = f"f2_rejeu_{a.profil}_{int(time.time())}"
maintenance = base.rsplit("/", 1)[0] + "/postgres"
cx = psycopg2.connect(maintenance); cx.autocommit = True
cx.cursor().execute(f'CREATE DATABASE "{nom_base}"'); cx.close()
os.environ["DATABASE_URL"] = base.rsplit("/", 1)[0] + "/" + nom_base
os.environ["DH_DEPLOYMENT_PROFILE"] = "test_gpu_complet" if a.profil == "bolt" else "cloud"
dire("base jetable", nom_base, "profil", os.environ["DH_DEPLOYMENT_PROFILE"])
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
    user_id = data["executions"][0]["user_id"]
    project_id = data["executions"][0]["project_id"]
    src_url = [l.split("=", 1)[1].strip() for l in open(BACKEND / ".env") if l.startswith("DATABASE_URL=")][0]
    src = psycopg2.connect(src_url); src.set_session(readonly=True)
    cur = src.cursor(); cur.execute("SELECT * FROM model_pricing")
    cols = [d[0] for d in cur.description]; tarifs = cur.fetchall(); src.close()
    from sqlalchemy import text as _t
    for l in tarifs:
        db.execute(_t(f"INSERT INTO model_pricing ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})"),
                   dict(zip(cols, l)))
    db.commit()
    dire("model_pricing copié (lecture seule de dh_ui_db) :", len(tarifs), "lignes")
    from app.models.credit import CreditBalance
    db.add(CreditBalance(user_id=user_id, included_credits=10_000_000, used_credits=0)); db.commit()

    from app.services import troncature
    from app.services.execution_context import poser_execution_courante
    from app.services.llm_service import set_credit_owner
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    from agents.roles import salesforce_research_analyst as emma

    if a.seuil is not None:
        emma.SEUIL_COUVERTURE = a.seuil
        dire("SEUIL_COUVERTURE forcé à", a.seuil, "(harnais)")

    TARIFS = {"claude-opus": (5.0, 25.0), "claude-sonnet": (3.0, 15.0), "claude-haiku": (1.0, 5.0)}

    def cout_cumule():
        db.rollback()
        lignes = db.execute(_t("SELECT model, tokens_input, tokens_output FROM llm_interactions")).fetchall()
        def tarif(m):
            return next((v for k, v in TARIFS.items() if m and m.startswith(k)), (0.0, 0.0))
        return sum((ti or 0) * tarif(m)[0] / 1e6 + (to or 0) * tarif(m)[1] / 1e6 for m, ti, to in lignes), len(lignes)

    def dans_pipeline(fn):
        def corps():
            poser_execution_courante(196)
            set_credit_owner(user_id)
            with troncature.registre() as reg:
                debut = time.time()
                try:
                    res = fn()
                except Exception as e:
                    res = {"success": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-2000:]}
                return res, list(reg), round(time.time() - debut, 1)
        return contextvars.copy_context().run(corps)

    orch = PMOrchestratorServiceV2(db)
    ucs = orch._get_use_cases(196, limit=None)
    dire("cas d'usage", len(ucs))

    def valider(nom, conception, cas):
        if a.budget:
            c, n = cout_cumule()
            dire(f"coût cumulé avant {nom} : {c:.4f} USD ({n} appels)")
            if c > a.budget:
                raise SystemExit(f"budget dépassé ({c:.2f} > {a.budget})")
        entree = orch._entree_validation(196, conception, cas)
        res, reg, s = dans_pipeline(lambda: emma.ResearchAnalystAgent().run(
            {"mode": "validate", "input_content": json.dumps(entree, ensure_ascii=False),
             "execution_id": 196, "project_id": project_id}))
        (sortie / f"validation_{nom}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        if not res.get("success"):
            dire(nom, "ÉCHEC", res.get("error")); return res
        c = res["content"]; md = res["metadata"]
        dire(f"{nom} : programme {c['score_programmatique']} % → final {c['overall_coverage_score']} % ({c['verdict']}) ;",
             f"modèle appelé={md['llm_called']} {md.get('model')} ; écarts restants {len(c['critical_gaps'])},",
             f"levés {len(c['ecarts_leves'])}, citations refusées {len(c['citations_refusees'])} ; {s} s ; troncatures {len(reg)}")
        for l in c["ecarts_leves"]:
            dire("   LEVÉ", l["id"], l["element_type"], l["element_value"], "← «", l["citation"][:160], "»")
        for r in c["citations_refusees"]:
            dire("   REFUS", r["id"], r["motif"], ("« " + str(r.get("citation"))[:120] + " »") if r.get("citation") else "")
        for g in c["critical_gaps"]:
            fi = g.get("fix_instruction") or {}
            dire("   RESTE", g["id"], g["category"], g["element_type"], g["element_value"], g["severity"],
                 g.get("priorite_exigence"), ",".join(g["uc_refs"]), "| fix:", fi.get("action"), fi.get("target_path"),
                 "| sans réponse" if g.get("sans_reponse_modele") else "")
        return res

    for lid in [int(x) for x in a.livrables.split(",") if x]:
        valider(str(lid), contenu_livrable(data, lid), ucs)

    if a.controle_negatif:
        conception = copy.deepcopy(contenu_livrable(data, 1222))

        def retirer(o):
            if isinstance(o, dict):
                return {k: retirer(v) for k, v in o.items()}
            if isinstance(o, list):
                return [retirer(x) for x in o if not (isinstance(x, dict) and "DH_Draft_Reply" in
                                                      (x.get("api_name"), x.get("developer_name")))]
            return o
        cas = copy.deepcopy(ucs) + [{"id": "UC-999-01", "parent_br": "BR-018", "title": "contrôle négatif F2",
                                     "sf_needs": [{"type": "GenAiPromptTemplate", "name": "DH_Draft_Reply"}]}]
        valider("1222_avec_besoin_DH_Draft_Reply", conception, cas)
        valider("1222_sans_DH_Draft_Reply", retirer(conception), cas)

    c, n = cout_cumule()
    dire(f"coût total du rejeu : {c:.4f} USD ({n} appels dans llm_interactions)")
    lignes = db.execute(_t("SELECT id, agent_id, agent_mode, model, provider, tokens_input, tokens_output, execution_id, success "
                           "FROM llm_interactions ORDER BY id")).fetchall()
    (sortie / "llm_interactions.json").write_text(json.dumps([dict(r._mapping) for r in lignes], default=str, indent=1))
finally:
    try:
        db.close()
    except Exception:
        pass
    detruire_base()
