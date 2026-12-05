"""Extraction en LECTURE SEULE des lignes de l'exécution 196 (dh_ui_db) pour les tests F1.
usage : python extraire_exec196.py <DATABASE_URL> <sortie.json.gz>
Utilisateur anonymisé ; le livrable sds_document (1230, 939 K, produit À REFAIRE) est exclu."""
import gzip, json, sys, datetime, decimal, uuid
import psycopg2, psycopg2.extras
url, sortie = sys.argv[1], sys.argv[2]
cx = psycopg2.connect(url); cx.set_session(readonly=True)
cur = cx.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
def q(sql, *a):
    cur.execute(sql, a); return [dict(r) for r in cur.fetchall()]
data = {}
data["executions"] = q("select * from executions where id=196")
data["projects"] = q("select * from projects where id=%s", data["executions"][0]["project_id"])
uid = data["executions"][0]["user_id"]
data["users"] = q("select * from users where id=%s", uid)
for u in data["users"]:
    u["email"] = "f1-exec196@example.com"; u["name"] = "Compte de test F1"
    if "hashed_password" in u: u["hashed_password"] = "x"
data["agent_deliverables"] = q("select * from agent_deliverables where execution_id=196 and deliverable_type <> 'research_analyst_sds_document' order by id")
ids_agents = sorted({d["agent_id"] for d in data["agent_deliverables"] if d.get("agent_id")})
data["agents"] = q("select * from agents where id = any(%s)", ids_agents)
data["deliverable_items"] = q("select * from deliverable_items where execution_id=196 order by id")
data["business_requirements"] = q("select * from business_requirements where execution_id=196 order by id")
def enc(o):
    if isinstance(o, (datetime.datetime, datetime.date)): return {"__dt__": o.isoformat()}
    if isinstance(o, decimal.Decimal): return float(o)
    if isinstance(o, uuid.UUID): return str(o)
    if isinstance(o, (bytes, memoryview)): return None
    raise TypeError(type(o))
with gzip.open(sortie, "wt", encoding="utf-8") as f:
    json.dump(data, f, default=enc, ensure_ascii=False)
print({k: len(v) for k, v in data.items()})
