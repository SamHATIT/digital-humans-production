"""K5 — copie fraîche de l'exécution 186 (script du lot A, /tmp/lotA_scripts/copie_186.py), puis
mise en état « échouée après Emma » pour que /retry reprenne à la phase 3 (Marcus).
Base dh_ui_db uniquement (vérifié). Usage : preparer_k5.py <libellé>
"""
import re
import subprocess
import sys
from dotenv import dotenv_values
import psycopg2

PY = "/root/workspace/digital-humans-production/backend/venv/bin/python"
sortie = subprocess.run([PY, "/tmp/lotA_scripts/copie_186.py", sys.argv[1]], capture_output=True, text=True,
                        check=True).stdout.strip()
print(sortie)
eid = int(re.search(r"execution=(\d+)", sortie).group(1))
url = dotenv_values("/root/workspace/wt-ui-adaptative/backend/.env")["DATABASE_URL"]
c = psycopg2.connect(url); cur = c.cursor()
cur.execute("select current_database()"); assert cur.fetchone()[0] == "dh_ui_db"
cur.execute("update executions set status='FAILED', last_completed_phase='phase2_5_emma' where id=%s "
            "returning id, status, last_completed_phase, project_id", (eid,))
print(cur.fetchone())
c.commit()
