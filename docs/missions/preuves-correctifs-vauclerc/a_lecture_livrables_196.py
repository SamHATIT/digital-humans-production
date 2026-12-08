"""Lot A — la fonction commune appliquée aux réponses réelles des experts de l'exécution 196
(fixture tests/fixtures/f1_exec196.json.gz, extraction en lecture seule de dh_ui_db).
usage (depuis backend/) : python ../docs/missions/preuves-correctifs-vauclerc/a_lecture_livrables_196.py"""
import gzip, json, sys
sys.path.insert(0, ".")
from app.services.sortie_json import lire_sortie_json, SortieIllisibleError
d = json.load(gzip.open("tests/fixtures/f1_exec196.json.gz"))
R = {r["id"]: r for r in d["agent_deliverables"]}
def contenu(i):
    c = R[i]["content"]; c = json.loads(c) if isinstance(c, str) else c
    return c.get("content", c)
for i, agent, cle in ((1226, "aisha", "raw_markdown"), (1228, "elena", "raw_markdown"),
                      (1229, "jordan", "raw_markdown"), (1227, "lucas", "raw_content")):
    brut = contenu(i)[cle]
    try:
        obj = lire_sortie_json(brut, agent)
        print(f"{i} {agent:6} : analysé, {len(obj)} clés : {', '.join(list(obj)[:12])}")
    except SortieIllisibleError as e:
        print(f"{i} {agent:6} : ÉCHEC DIT — {e}")
