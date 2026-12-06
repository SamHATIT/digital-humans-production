"""Mission F5 — scénarios réels sur le studio de test (backend 8022, worker dh-ui-worker, dh_ui_db, Bolt).

usage (depuis backend/ du worktree, avec l'environnement de backend/.env) :
  python f5_studio.py preparer                 # utilisateur et projet dédiés F5 (une fois)
  python f5_studio.py lancer                   # nouvelle exécution SDS sur le projet F5
  python f5_studio.py reprendre <id>           # POST /execute/<id>/resume
  python f5_studio.py etat <id>                # /progress + exécution + derniers appels LLM

Écritures : uniquement les lignes du compte dédié `f5-essai@example.com` et de son projet, et ce
que le pipeline écrit pour ses exécutions. Aucune autre exécution de dh_ui_db n'est touchée.
"""
import json
import os
import sys
import urllib.request
from datetime import timedelta

sys.path.insert(0, os.getcwd())
import psycopg2  # noqa: E402

API = "http://127.0.0.1:8022/api"
EMAIL = "f5-essai@example.com"
BRIEF = """# Brief — Suivi des demandes de formation (essai F5)

## Contexte
Un organisme de formation gère ses demandes d'inscription par email. Il veut les suivre dans Salesforce.

## Objectifs
1. Chaque demande d'inscription reçue crée une requête (Case) rattachée au contact et au compte.
2. Un champ indique la session de formation demandée ; une règle de validation interdit de clore une
   requête sans session renseignée.
3. Un tableau de bord montre le nombre de demandes ouvertes par session.
"""


def bdd():
    url = [l.split("=", 1)[1].strip() for l in open(".env") if l.startswith("DATABASE_URL=")][0]
    assert "dh_ui_db" in url, url
    return psycopg2.connect(url)


def jeton(user_id: int) -> str:
    from app.utils.auth import create_access_token
    return create_access_token({"sub": str(user_id)}, expires_delta=timedelta(hours=6))


def appel(methode, chemin, user_id, corps=None):
    req = urllib.request.Request(API + chemin, method=methode,
                                 data=json.dumps(corps).encode() if corps is not None else None,
                                 headers={"Authorization": f"Bearer {jeton(user_id)}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:2000]


def ids():
    c = bdd(); cur = c.cursor()
    cur.execute("SELECT id FROM users WHERE email=%s", (EMAIL,))
    u = cur.fetchone()
    cur.execute("SELECT id FROM projects WHERE user_id=%s ORDER BY id DESC LIMIT 1", (u[0],)) if u else None
    p = cur.fetchone() if u else None
    c.close()
    return (u[0] if u else None), (p[0] if p else None)


def preparer():
    u, p = ids()
    if u and p:
        print("déjà préparé : user", u, "projet", p); return
    c = bdd(); cur = c.cursor()
    cur.execute("INSERT INTO users (email, hashed_password, name, is_active, subscription_tier) "
                "VALUES (%s, 'non-utilisable', 'Essai F5 (mission worker)', true, 'pro') RETURNING id", (EMAIL,))
    u = cur.fetchone()[0]
    cur.execute("INSERT INTO credit_balances (user_id, included_credits, used_credits, overage_credits) "
                "VALUES (%s, 15000, 0, 0)", (u,))
    cur.execute("INSERT INTO projects (user_id, name, status, language, business_requirements, salesforce_product) "
                "VALUES (%s, '[F5 essai worker] Demandes de formation', 'ACTIVE', 'fr', %s, 'Service Cloud') "
                "RETURNING id", (u, BRIEF))
    p = cur.fetchone()[0]
    c.commit(); c.close()
    print("préparé : user", u, "projet", p)


def lancer():
    u, p = ids()
    print(appel("POST", "/pm-orchestrator/execute", u,
                {"project_id": p, "selected_agents": ["pm", "ba", "research_analyst", "architect",
                                                      "qa", "devops", "data", "trainer"]}))


def reprendre(eid):
    u, _ = ids()
    print(appel("POST", f"/pm-orchestrator/execute/{eid}/resume", u, {}))


def etat(eid):
    u, _ = ids()
    code, prog = appel("GET", f"/pm-orchestrator/execute/{eid}/progress", u)
    if isinstance(prog, dict):
        print("progress", code, {k: prog.get(k) for k in ("status", "execution_state", "current_phase",
                                                          "failure_reason", "degraded")})
    else:
        print("progress", code, prog)
    c = bdd(); cur = c.cursor()
    cur.execute("SELECT status, execution_state, last_completed_phase, arq_job_id, arq_queue_name, logs "
                "FROM executions WHERE id=%s", (eid,))
    s, es, lcp, job, file, logs = cur.fetchone()
    print("execution", eid, s, es, "checkpoint", lcp, "job", job, "file", file)
    try:
        for e in json.loads(logs or "[]")[-3:]:
            print("   journal :", json.dumps(e, ensure_ascii=False)[:400])
    except ValueError:
        print("   journal ILLISIBLE (pas du JSON) :", (logs or "")[-300:])
    cur.execute("SELECT id, agent_id, agent_mode, created_at::time(0), success FROM llm_interactions "
                "WHERE execution_id=%s ORDER BY id", (eid,))
    for r in cur.fetchall():
        print("   appel LLM", r)
    c.close()


if __name__ == "__main__":
    cmd = sys.argv[1]
    {"preparer": preparer, "lancer": lancer}.get(cmd, lambda: None)()
    if cmd == "reprendre":
        reprendre(int(sys.argv[2]))
    if cmd == "etat":
        etat(int(sys.argv[2]))
