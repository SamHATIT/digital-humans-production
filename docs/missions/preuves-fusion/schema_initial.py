"""Schéma d'une base jetable comme la suite de tests le crée (create_all), avec deux retouches
pour que les migrations 027 à 031 aient du travail réel :
- enum executionstatus SANS les trois valeurs WAITING_EXPERT/SDS/BUILD (029s / 030 les ajoutent) ;
- table opus_consent_complements absente (030s la crée) ;
- ligne model_pricing 'nemotron-lightning' (migration 014 : 0,2 / 1,0, free,pro,team), source de 027.
Lancé depuis backend/ d'un worktree, DATABASE_URL = base jetable."""
import os, sys
sys.path.insert(0, ".")
from sqlalchemy import create_engine, text
import app.models  # noqa: F401 — enregistre tous les modèles
from app.database import Base
e = create_engine(os.environ["DATABASE_URL"])
with e.begin() as c:
    c.execute(text("CREATE TYPE executionstatus AS ENUM ('PENDING','RUNNING','COMPLETED','FAILED','CANCELLED',"
                   "'WAITING_BR_VALIDATION','WAITING_ARCHITECTURE_VALIDATION')"))
tables = [t for n, t in Base.metadata.tables.items() if n != "opus_consent_complements"]
Base.metadata.create_all(bind=e, tables=tables)
with e.begin() as c:
    c.execute(text("INSERT INTO model_pricing (model_name, credits_per_1k_input, credits_per_1k_output, "
                   "allowed_tiers, requires_opt_in, is_active, updated_at) VALUES "
                   "('nemotron-lightning', 0.2, 1.0, 'free,pro,team', false, true, now())"))
print("schéma créé :", len(tables), "tables (create_all), enum sans WAITING_EXPERT/SDS/BUILD, tarif Lightning posé")
