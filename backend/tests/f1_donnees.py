"""Mission F1 — rejeu des données réelles de l'exécution 196 (dh_ui_db, 05/12/2026).

`tests/fixtures/f1_exec196.json.gz` : extraction en lecture seule (script
`docs/missions/preuves-f1/extraire_exec196.py`), utilisateur anonymisé, livrable
`research_analyst_sds_document` exclu (c'est lui qu'on reconstruit).
"""
import gzip
import json
from datetime import datetime
from pathlib import Path

from app.database import Base

FIXTURE = Path(__file__).parent / "fixtures" / "f1_exec196.json.gz"
ORDRE = ["users", "agents", "projects", "executions", "business_requirements",
         "agent_deliverables", "deliverable_items"]


def _decoder(v):
    if isinstance(v, dict) and set(v) == {"__dt__"}:
        return datetime.fromisoformat(v["__dt__"])
    return v


def donnees_exec196() -> dict:
    with gzip.open(FIXTURE, "rt", encoding="utf-8") as f:
        return json.load(f)


def charger_exec196(db_session) -> dict:
    """Insère les lignes dans la base de test (tables créées par la fixture db_session)."""
    data = donnees_exec196()
    conn = db_session.connection()
    for nom in ORDRE:
        table = Base.metadata.tables[nom]
        colonnes = set(table.columns.keys())
        lignes = [{k: _decoder(v) for k, v in r.items() if k in colonnes} for r in data[nom]]
        if lignes:
            conn.execute(table.insert(), lignes)
            if "id" in colonnes:
                # les ids viennent de dh_ui_db : la séquence doit repartir après eux
                from sqlalchemy import text
                conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{nom}', 'id'), "
                                  f"(SELECT MAX(id) FROM {nom}))"))
    db_session.commit()
    return data


def contenu_livrable(data: dict, livrable_id: int) -> dict:
    d = next(x for x in data["agent_deliverables"] if x["id"] == livrable_id)
    c = d["content"]
    c = json.loads(c) if isinstance(c, str) else c
    return c.get("content", c) if isinstance(c, dict) else c
