"""Mission F4 §1 — rejeu : les écarts d'Emma du 05/12 posés à Marcus, par le médiateur.

usage (depuis backend/ du worktree) :
  python ../docs/missions/preuves-f4/rejeu_f4_questions.py --profil bolt --sortie DIR [--emma]
  python ../docs/missions/preuves-f4/rejeu_f4_questions.py --profil anthropic --budget 1.0 --sortie DIR

Deux rejeux, sur le jeu versionné de l'exécution 196 (tests/fixtures/f1_exec196.json.gz) :

1. « écarts du 05/12 » : les 29 écarts du rapport 1223 (Emma, Sonnet, 05/12 17:1x), posés à Marcus
   en UNE question par le vrai médiateur (questions_agents.Mediateur, réponse réelle de Marcus en
   mode answer_question) sur la conception qu'Emma validait, 1222. Chaque citation est vérifiée par
   le script F2.5 (couverture_typee.verifier_reponse_modele) contre 1222.
   Élément d'un écart : le type nommé par « Le metadata X n'est pas déclaré » s'il y en a un, sinon
   l'api_name du contenu proposé par Emma (règle fixée avant le rejeu, écrite ici).
2. --emma : le chemin intégré — Emma (validate) sur 1217, médiateur posé comme l'orchestrateur le
   pose ; elle pose sa question à Marcus pour les écarts qu'elle n'a pas levés.

Base JETABLE (gabarit TEST_DATABASE_URL), détruite à la fin. dh_ui_db n'est ouverte qu'en lecture
seule (model_pricing). Profil posé dans CE processus seulement.
"""
import argparse
import contextvars
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3] / "backend"

p = argparse.ArgumentParser()
p.add_argument("--profil", choices=["bolt", "anthropic"], required=True)
p.add_argument("--budget", type=float, default=0.0)
p.add_argument("--emma", action="store_true")
p.add_argument("--sans-ecarts-0512", action="store_true")
p.add_argument("--seuil", type=float, default=None, help="force SEUIL_COUVERTURE (harnais, déclaré)")
p.add_argument("--sortie", required=True)
a = p.parse_args()

sortie = Path(a.sortie).resolve()
sortie.mkdir(parents=True, exist_ok=True)
JOURNAL = open(sortie / "journal.txt", "a", encoding="utf-8")


def dire(*x):
    ligne = time.strftime("%H:%M:%S ") + " ".join(str(y) for y in x)
    print(ligne, flush=True)
    JOURNAL.write(ligne + "\n"); JOURNAL.flush()


import psycopg2  # noqa: E402

base = open("/root/workspace/dh-ui-env/test_db_url").read().strip()
assert "dh_ui_db" not in base and "digital_humans_db" not in base, base
nom_base = f"f4_questions_{a.profil}_{int(time.time())}"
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

    from app.services import couverture_typee, questions_agents, troncature
    from app.services.execution_context import poser_execution_courante
    from app.services.llm_service import set_credit_owner

    TARIFS = {"claude-opus": (5.0, 25.0), "claude-sonnet": (3.0, 15.0), "claude-haiku": (1.0, 5.0)}

    def cout_cumule():
        db.rollback()
        lignes = db.execute(_t("SELECT model, tokens_input, tokens_output FROM llm_interactions")).fetchall()

        def tarif(m):
            return next((v for k, v in TARIFS.items() if m and m.startswith(k)), (0.0, 0.0))
        return sum((ti or 0) * tarif(m)[0] / 1e6 + (to or 0) * tarif(m)[1] / 1e6 for m, ti, to in lignes), len(lignes)

    def garde_budget(etape):
        if a.budget:
            c, n = cout_cumule()
            dire(f"coût cumulé avant {etape} : {c:.4f} USD ({n} appels)")
            if c > a.budget:
                raise SystemExit(f"budget dépassé ({c:.2f} > {a.budget})")

    def dans_pipeline(fn):
        def corps():
            poser_execution_courante(196)
            set_credit_owner(user_id)
            with troncature.registre() as reg:
                debut = time.time()
                try:
                    res = fn()
                except Exception as e:
                    res = {"erreur": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-2000:]}
                return res, list(reg), round(time.time() - debut, 1)
        return contextvars.copy_context().run(corps)

    # ── 1. Les 29 écarts du 05/12 (rapport 1223) posés à Marcus sur 1222 ──
    if not a.sans_ecarts_0512:
        garde_budget("écarts du 05/12")
        rapport_0512 = contenu_livrable(data, 1223)
        conception = contenu_livrable(data, 1222)
        ecarts = []
        for g in rapport_0512["critical_gaps"]:
            fc = (g.get("fix_instruction") or {}).get("content") or {}
            m = re.search(r"Le metadata (\w+)", g.get("what_is_missing") or "")
            nom = m.group(1) if m else (fc.get("api_name") or fc.get("developer_name"))
            ecarts.append({"id": g["id"], "element_type": g.get("category"), "element_value": nom,
                           "uc_refs": g.get("uc_refs") or [], "what_is_missing": g.get("what_is_missing")})
        (sortie / "ecarts_0512_poses.json").write_text(json.dumps(ecarts, ensure_ascii=False, indent=1))
        med = questions_agents.Mediateur(execution_id=196, project_id=project_id, demandeur="research_analyst",
                                         mode="validate")
        question = (f"Le 05/12, j'ai déclaré ces {len(ecarts)} éléments manquants dans ta conception révisée. "
                    "Où chacun est-il couvert ? Cite le passage exact, ou dis qu'il manque.")
        r, reg, s = dans_pipeline(lambda: med.demander("architect", question, ecarts=ecarts, conception=conception))
        (sortie / "reponse_marcus_0512.json").write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str))
        dire(f"question groupée : statut={r.get('statut')} motif={r.get('motif')} tour={r.get('tour')} "
             f"crédits={r.get('credits')} modèle={r.get('modele')} {s} s ; troncatures {len(reg)}")
        if r.get("statut") == "repondu":
            v = couverture_typee.verifier_reponse_modele(ecarts, r.get("reponse") or {}, conception)
            (sortie / "verification_0512.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))
            dire(f"vérification par script : {len(v['leves'])} levés, {len(v['refuses'])} refusés, "
                 f"{len(v['restants'])} restants")
            for l in v["leves"]:
                dire("   LEVÉ ", l["id"], l["element_value"], "← «", l["citation"][:150], "»")
            for x in v["refuses"]:
                dire("   REFUS", x["id"], x["motif"], ("« " + str(x.get("citation"))[:120] + " »") if x.get("citation") else "")
            statuts = {it.get("id"): it for it in (r.get("reponse") or {}).get("ecarts") or [] if isinstance(it, dict)}
            for e in v["restants"]:
                it = statuts.get(e["id"]) or {}
                dire("   RESTE", e["id"], e["element_value"], "| Marcus :", it.get("statut"), "—",
                     str(it.get("explication") or "")[:150])

    # ── 2. Chemin intégré : Emma (validate) sur 1217, médiateur posé ──
    if a.emma:
        garde_budget("Emma sur 1217")
        from agents.roles import salesforce_research_analyst as emma
        if a.seuil is not None:
            emma.SEUIL_COUVERTURE = a.seuil
            dire("SEUIL_COUVERTURE forcé à", a.seuil, "(harnais, déclaré : la production s'arrête à 95)")
        from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
        orch = PMOrchestratorServiceV2(db)
        ucs = orch._get_use_cases(196, limit=None)
        entree = orch._entree_validation(196, contenu_livrable(data, 1217), ucs)

        def valider():
            jeton = questions_agents.poser_mediateur(questions_agents.Mediateur(
                execution_id=196, project_id=project_id, demandeur="research_analyst", mode="validate"))
            try:
                return emma.ResearchAnalystAgent().run({"mode": "validate", "execution_id": 196,
                                                        "project_id": project_id,
                                                        "input_content": json.dumps(entree, ensure_ascii=False)})
            finally:
                questions_agents.retirer_mediateur(jeton)
        res, reg, s = dans_pipeline(valider)
        (sortie / "validation_1217_avec_question.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
        if not res.get("success"):
            dire("Emma ÉCHEC", res.get("error") or res.get("erreur"))
        else:
            c = res["content"]
            dire(f"Emma 1217 : programme {c['score_programmatique']} % → final {c['overall_coverage_score']} % ; "
                 f"questions {c['questions']} ; {s} s ; troncatures {len(reg)}")
            for l in c["ecarts_leves"]:
                dire("   LEVÉ ", l["id"], l["element_value"], "source", l.get("source", "emma"), "← «", l["citation"][:150], "»")
            for x in c["citations_refusees"]:
                dire("   REFUS", x["id"], x.get("source", "emma"), x["motif"])
            for g in c["critical_gaps"]:
                dire("   RESTE", g["id"], g["element_type"], g["element_value"])

    from app.models.project_conversation import ProjectConversation
    db.rollback()
    fil = db.query(ProjectConversation).filter_by(execution_id=196).order_by(ProjectConversation.id).all()
    (sortie / "fil_project_conversations.json").write_text(json.dumps(
        [{"id": f.id, "project_id": f.project_id, "execution_id": f.execution_id, "agent_id": f.agent_id,
          "role": f.role, "message": f.message, "context_summary": f.context_summary} for f in fil],
        ensure_ascii=False, indent=1))
    dire("fil (project_conversations) : ", [(f.agent_id, f.role) for f in fil])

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
