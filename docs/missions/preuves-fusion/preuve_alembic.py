"""Preuve Alembic de la fusion : bases jetables créées puis détruites (rôle de test, jamais dh_ui_db).
Usage : python preuve_alembic.py <worktree_fusion> <worktree_studio_22f7510>"""
import os, subprocess, sys, uuid
import psycopg2
from urllib.parse import urlsplit, urlunsplit

FUSION, STUDIO = sys.argv[1], sys.argv[2]
PY = "/root/workspace/digital-humans-production/backend/venv/bin/python3"
gabarit = open("/root/workspace/dh-ui-env/test_db_url").read().strip()
u = urlsplit(gabarit)
assert u.path.lstrip("/").startswith("digital_humans_test"), "gabarit inattendu"

def url_base(nom):
    return urlunsplit((u.scheme, u.netloc, "/" + nom, u.query, u.fragment))

def admin(sql):
    c = psycopg2.connect(url_base("postgres")); c.autocommit = True
    with c.cursor() as cur: cur.execute(sql)
    c.close()

def requete(nom, sql):
    c = psycopg2.connect(url_base(nom))
    with c.cursor() as cur:
        cur.execute(sql); r = cur.fetchall()
    c.close(); return r

def alembic(worktree, nom, *args):
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY")}
    env.update(DH_ENV_FILE=".env.test", DATABASE_URL=url_base(nom))
    p = subprocess.run([PY, "-m", "alembic", *args], cwd=f"{worktree}/backend", env=env,
                       capture_output=True, text=True)
    sortie = (p.stdout + p.stderr).replace(url_base(nom), "<base jetable>")
    lignes = [l for l in sortie.splitlines() if "Running upgrade" in l or "head" in l or "ERROR" in l
              or "Error" in l or "Traceback" in l or l.strip().endswith(")")]
    print(f"$ alembic {' '.join(args)}   [{'fusion' if worktree == FUSION else 'studio 22f7510'}]  rc={p.returncode}")
    for l in (lignes if p.returncode == 0 else sortie.splitlines()[-25:]):
        print("   ", l)
    if p.returncode:
        raise SystemExit(f"échec alembic {args}")

def etat(nom):
    print("    alembic_version :", requete(nom, "select version_num from alembic_version order by 1"))
    print("    executionstatus WAITING_* :", requete(nom,
        "select enumlabel from pg_enum e join pg_type t on t.oid=e.enumtypid "
        "where t.typname='executionstatus' and enumlabel like 'WAITING_%' order by 1"))
    print("    doublons d'enum :", requete(nom,
        "select enumlabel, count(*) from pg_enum e join pg_type t on t.oid=e.enumtypid "
        "where t.typname='executionstatus' group by 1 having count(*)>1"))
    print("    model_pricing inkling2-mini :", requete(nom,
        "select model_name, credits_per_1k_input, credits_per_1k_output from model_pricing where model_name in ('inkling2-mini','nemotron-bolt') order by 1"))
    print("    table opus_consent_complements :", requete(nom,
        "select count(*) from information_schema.tables where table_name='opus_consent_complements'"))

def schema(worktree, nom):
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY")}
    env.update(DH_ENV_FILE=".env.test", DATABASE_URL=url_base(nom))
    p = subprocess.run([PY, "/tmp/fusion_scripts/schema_initial.py"], cwd=f"{worktree}/backend", env=env,
                       capture_output=True, text=True)
    print(f"$ schema_initial.py [{'fusion' if worktree == FUSION else 'studio 22f7510'}] rc={p.returncode}")
    print("   ", (p.stdout + p.stderr).strip().splitlines()[-1].replace(url_base(nom), "<base jetable>"))
    if p.returncode:
        raise SystemExit("échec du schéma initial")

def nouvelle(lettre):
    n = f"digital_humans_test_fusion_{lettre}_{uuid.uuid4().hex[:6]}"
    admin(f'create database "{n}"'); bases.append(n); return n

bases = []
try:
    for wt, lettre in ((STUDIO, "r1"), (FUSION, "r2")):
        print(f"== REF. base VIDE -> upgrade head [{'studio 22f7510' if wt == STUDIO else 'fusion'}] (mesure, échec attendu préexistant ?)")
        try:
            alembic(wt, nouvelle(lettre), "upgrade", "head")
        except SystemExit as e:
            print("    =>", e)

    print("\n== A. schéma create_all (code fusionné) + stamp 026 -> upgrade head (fusion)")
    a = nouvelle("a"); schema(FUSION, a); alembic(FUSION, a, "stamp", "026_cache_tokens")
    alembic(FUSION, a, "upgrade", "head"); etat(a); alembic(FUSION, a, "current")

    print("\n== B. schéma create_all (studio 22f7510) + stamp 026 -> upgrade head (STUDIO) = état de dh_ui_db -> upgrade head (fusion)")
    b = nouvelle("b"); schema(STUDIO, b); alembic(STUDIO, b, "stamp", "026_cache_tokens")
    alembic(STUDIO, b, "upgrade", "head"); alembic(STUDIO, b, "current"); etat(b)
    alembic(FUSION, b, "upgrade", "head"); etat(b); alembic(FUSION, b, "current")

    print("\n== C. schéma create_all (fusion) + stamp 026 -> upgrade 030_executionstatus_portes (état de dh_atelier_db) -> upgrade head")
    c = nouvelle("c"); schema(FUSION, c); alembic(FUSION, c, "stamp", "026_cache_tokens")
    alembic(FUSION, c, "upgrade", "030_executionstatus_portes"); etat(c)
    alembic(FUSION, c, "upgrade", "head"); etat(c); alembic(FUSION, c, "current")

    print("\n== D. heads (code fusionné)")
    alembic(FUSION, a, "heads")
finally:
    for n in bases:
        admin(f'drop database if exists "{n}"')
    print("\nbases jetables détruites :", bases)
    print("restantes :", requete("postgres", "select datname from pg_database where datname like 'digital_humans_test_fusion_%'"))
