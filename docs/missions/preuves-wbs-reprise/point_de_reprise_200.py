"""Mission WBS reprise (16/12/2026) — point de reprise de l'exécution 200 du studio, calculé par le code
de la branche sur dh_ui_db en session LECTURE SEULE (default_transaction_read_only=on, rollback final).

Lancement (depuis backend/) :
  DATABASE_URL=<celle de backend/.env> DH_ENV_FILE=.env python3 ../docs/missions/preuves-wbs-reprise/point_de_reprise_200.py
  (document_generator exige DATABASE_URL à l'import ; la session de ce script vise dh_ui_db en lecture seule)

Sortie constatée le 16/12/2026 (commit c4376ac) :
  lecture seule : on
  statut failed | checkpoint phase3_3_coverage_gate
  règle d'avant (point_de_reprise_exige) : phase3
  approbation de la porte : 2026-12-16 14:17:21.475316+00:00
  conception en vigueur : 1276
  reprise_wbs_possible : (True, 'conception 1276 et ecarts 1278 conserves, porte approuvee le 2026-12-16T14:17:21.475316+00:00')
  point_de_reprise_execution : phase3_5
  resolve_resume_point : phase3_5
"""
import os
import sys

sys.path.insert(0, ".")
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.config import settings  # noqa: E402

url = str(settings.DATABASE_URL).rsplit("/", 1)[0] + "/dh_ui_db"
moteur = create_engine(url, connect_args={"options": "-c default_transaction_read_only=on"})
db = sessionmaker(bind=moteur)()
try:
    print("lecture seule :", db.execute(text("show default_transaction_read_only")).scalar())
    from app.models.execution import Execution
    from app.services import pm_orchestrator_service_v2 as orch
    from app.services import version_en_vigueur as vev
    e = db.get(Execution, 200)
    print("statut", e.status.value, "| checkpoint", e.last_completed_phase)
    print("règle d'avant (point_de_reprise_exige) :", orch.point_de_reprise_exige(e.last_completed_phase))
    print("approbation de la porte :", orch.approbation_porte_architecture(e.validation_history))
    print("conception en vigueur :", vev.conception_en_vigueur(db, 200).id)
    print("reprise_wbs_possible :", orch.reprise_wbs_possible(db, e))
    print("point_de_reprise_execution :", orch.point_de_reprise_execution(db, e))
    print("resolve_resume_point :", orch.resolve_resume_point(orch.point_de_reprise_execution(db, e)))
finally:
    db.rollback()
    db.close()
