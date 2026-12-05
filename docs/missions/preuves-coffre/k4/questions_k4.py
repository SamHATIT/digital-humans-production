"""K4 — construit questions_k4.json depuis dh_ui_db (lecture seule) et la comparaison du 02/12.

- Diego : les 40 questions du 02/12 (vue « potentiel » seulement) + 6 tâches réelles.
- Raj, Zara, Elena, Jordan, Aisha, Lucas : 6 tâches réelles chacune (task_executions.assigned_agent).
- Olivia : 6 BR réelles de 6 projets différents (business_requirements).
- Marcus : 6 exécutions réelles ayant une conception (brief du projet + use cases).
Tirage déterministe (md5), relançable.
"""
import json
from pathlib import Path
from dotenv import dotenv_values
import psycopg2

ICI = Path(__file__).parent
url = dotenv_values("/root/workspace/wt-ui-adaptative/backend/.env")["DATABASE_URL"]
assert url.rsplit("/", 1)[-1] == "dh_ui_db"
c = psycopg2.connect(url); c.set_session(readonly=True); cur = c.cursor()

def q(sql, *a):
    cur.execute(sql, a); return cur.fetchall()

questions = []
for x in json.load(open("/root/workspace/coffre-sf/comparaison_rag/questions.json"))["questions"]:
    questions.append({"id": x["id"], "agent": "diego", "vues": ["potentiel"], "question": x["question"],
                      "situation": {"source": "comparaison du 02/12 (" + x.get("source", "") + ")"}})

TACHES = {"apex": "diego", "admin": "raj", "lwc": "zara", "qa": "elena", "devops": "jordan",
          "data": "aisha", "trainer": "lucas"}
for code, agent in TACHES.items():
    lignes = q("""select execution_id, task_id, task_name from (
                    select distinct on (lower(task_name)) execution_id, task_id, task_name
                    from task_executions where assigned_agent=%s order by lower(task_name), execution_id) t
                  order by md5(task_name) limit 6""", code)
    for i, (ex, tid, nom) in enumerate(lignes, 1):
        questions.append({"id": f"{agent.upper()}-{i:02d}", "agent": agent, "vues": ["realiste", "potentiel"],
                          "question": nom, "situation": {"source": "task_executions", "execution_id": ex,
                                                         "task_id": tid}})

brs = q("""select * from (select distinct on (project_id) execution_id, project_id, br_id, requirement
           from business_requirements where length(requirement) > 60
           order by project_id, md5(br_id || execution_id::text)) t order by md5(requirement) limit 6""")
for i, (ex, pid, br_id, req) in enumerate(brs, 1):
    questions.append({"id": f"OLIVIA-{i:02d}", "agent": "olivia", "vues": ["realiste", "potentiel"],
                      "question": f"Which Salesforce features and standard objects implement this business "
                                  f"requirement, with the key configuration points and limits? Requirement: {req}",
                      "requete_potentiel": req[:500],
                      "situation": {"source": "business_requirements", "execution_id": ex, "project_id": pid,
                                    "br": {"id": br_id, "title": req[:100], "description": req}}})

for i, ex in enumerate([186, 184, 179, 175, 174, 178], 1):
    (pid, brief), = q("select p.id, coalesce(p.requirements_text, p.description, '') from executions e join projects p on p.id=e.project_id where e.id=%s", ex)
    ucs = [r[0] for r in q("select content_parsed from deliverable_items where execution_id=%s and item_type='use_case' order by id limit 50", ex)]
    questions.append({"id": f"MARCUS-{i:02d}", "agent": "marcus", "vues": ["realiste", "potentiel"],
                      "question": "Design the Salesforce solution for this project: data model (standard vs custom "
                                  "objects, relationships), security and sharing, automation. Brief: " + brief[:900],
                      "requete_potentiel": brief[:500],
                      "situation": {"source": "executions + deliverable_items", "execution_id": ex, "project_id": pid,
                                    "input_data": {"use_cases": ucs, "project_summary": brief[:3000]}}})

json.dump({"questions": questions}, open(ICI / "questions_k4.json", "w"), ensure_ascii=False, indent=1)
import collections
print(len(questions), collections.Counter(x["agent"] for x in questions))
