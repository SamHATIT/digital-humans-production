"""Mission UI-S — réponses de l'API pour l'exécution 196, produites par le CODE DES ROUTES.

L'exécution 196 (projet 135) appartient à l'utilisateur 2 ; le compte de test est
l'utilisateur 26. Plutôt que de fabriquer un jeton ou de copier des données, on
appelle les routes réelles de ce worktree (TestClient, sans démarrage) avec :

- une base `dh_ui_db` ouverte en LECTURE SEULE forcée côté serveur
  (`default_transaction_read_only=on` sur chaque connexion : toute écriture échoue) ;
- l'utilisateur propriétaire (2) injecté à la place de l'authentification.

Les réponses sont écrites dans un répertoire (une par URL) et servies ensuite au
navigateur par interception Playwright (`page.route`), comme au lot C (décision 8).

Usage (depuis backend/, avec l'environnement de dh-ui-backend) :
    python ../docs/missions/preuves-studio/rejeu_196.py /tmp/uis_rejeu196
"""
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote

SORTIE = Path(sys.argv[1])
SORTIE.mkdir(parents=True, exist_ok=True)

url = os.environ["DATABASE_URL"]
sep = "&" if "?" in url else "?"
os.environ["DATABASE_URL"] = f"{url}{sep}options={quote('-c default_transaction_read_only=on')}"
os.environ.setdefault("DH_SONDE_FOURNISSEURS_S", "0")
os.environ["DH_MOD40_CAPABILITY_RESOLVER"] = "off"

sys.path.insert(0, str(Path.cwd()))
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User  # noqa: E402
from app.utils.dependencies import get_current_user, get_current_user_from_token_or_header  # noqa: E402

EXEC, PROJET, PROPRIETAIRE = 196, 135, 2

db = SessionLocal()
ro = db.execute(text("SHOW default_transaction_read_only")).scalar()
assert ro == "on", f"la session n'est pas en lecture seule : {ro}"
user = db.get(User, PROPRIETAIRE)
assert user is not None
db.expunge(user)
db.close()
app.dependency_overrides[get_current_user] = lambda: user
app.dependency_overrides[get_current_user_from_token_or_header] = lambda: user
client = TestClient(app, raise_server_exceptions=False)

AGENTS = ["pm", "ba", "research_analyst", "architect", "apex", "lwc", "admin", "qa", "devops", "data", "trainer"]
urls = [
    f"/api/pm-orchestrator/execute/{EXEC}/progress",
    f"/api/pm-orchestrator/execute/{EXEC}/budget",
    f"/api/deliverables/executions/{EXEC}/previews",
    f"/api/deliverables/executions/{EXEC}/use-cases",
    f"/api/projects/{PROJET}",
    f"/api/br/{PROJET}",
    f"/api/pm-orchestrator/executions/{EXEC}/metrics",
    f"/api/pm-orchestrator/executions/{EXEC}/agents",
    f"/api/studio/executions/{EXEC}/activite",
    f"/api/studio/executions/{EXEC}/consommation-opus",
] + [f"/api/pm-orchestrator/executions/{EXEC}/chat/history?agent_id={a}" for a in AGENTS]

index = {}
def capturer(u):
    r = client.get(u)
    nom = f"{len(index):03d}.json"
    (SORTIE / nom).write_bytes(r.content)
    index[u] = {"fichier": nom, "statut": r.status_code, "type": r.headers.get("content-type", "")}
    print(r.status_code, len(r.content), u)
    return r

for u in urls:
    capturer(u)
previews = json.loads((SORTIE / index[f"/api/deliverables/executions/{EXEC}/previews"]["fichier"]).read_text())
for p in previews if isinstance(previews, list) else previews.get("deliverables", []):
    capturer(f"/api/deliverables/{p['id']}")
    capturer(f"/api/deliverables/{p['id']}/full")

(SORTIE / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False))
mauvais = {u: v["statut"] for u, v in index.items() if v["statut"] != 200}
print("non-200 :", mauvais or "aucun")
