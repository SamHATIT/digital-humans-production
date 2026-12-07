"""Mission WBS (07/12) — rejeu du WBS de 196 sur Bolt, copie de preuves-g/rejeu_g.py (G2).

Différences avec rejeu_g.py, et seulement celles-ci :
- BACKEND = ce worktree (wt-wbs-passes) : c'est le code de la mission qui est rejoué ;
- réglages : lancer avec DH_ENV_FILE=.env.test (réglages hermétiques du banc de test de ce
  worktree) ; AUCUNE lecture du .env du studio ni de dh_ui_db ;
- model_pricing : au lieu d'une copie de dh_ui_db, les deux lignes que les migrations du dépôt
  posent pour Bolt (alembic 014 : nemotron-lightning 0,2 / 1,0 crédit pour 1 000 jetons,
  free,pro,team ; 027 : nemotron-bolt, mêmes valeurs) ;
- après le WBS : contrôle transverse (wbs_par_destinataire.controle_transverse) et répartition
  par destinataire et par type, écrits dans le journal.

---- docstring d'origine ----
Mission G — rejeu sur les entrées réelles de l'exécution 196 (dérivé de preuves-f1/rejeu_f1.py).

G2 : WBS en profil CLOUD ; le routage par tâche (marcus/wbs) doit l'envoyer sur Bolt. Garde-fou :
     ANTHROPIC_API_KEY vidée dans CE processus (aucun appel Anthropic possible) et sonde préalable
     qui vérifie le fournisseur ; WBS assemblé ET enregistré dans la base jetable, puis
     tools/controle_wbs.py sur cette base.
G3 : experts (Elena) sur Bolt (profil test_gpu_complet).

Usage d'origine (F1) :

usage (depuis backend/ du worktree) :
  python rejeu_f1.py --profil bolt      [--etapes wbs,experts,sds] [--sortie DIR]
  python rejeu_f1.py --profil anthropic --lots 7,8 --experts devops --budget 2.5 --sonde

- Base : une base JETABLE créée à partir de la base de test (TEST_DATABASE_URL du
  banc), chargée avec le jeu versionné de 196 (tests/fixtures/f1_exec196.json.gz),
  puis détruite à la fin. dh_ui_db n'est ouverte qu'en lecture seule
  (set_session(readonly=True)), pour copier la table model_pricing.
- Contexte du pipeline reproduit : exécution courante = 196, propriétaire des
  crédits = l'utilisateur (anonymisé) de 196, registre de troncatures par appel.
- Profil : variables posées dans CE processus seulement (aucune unité, aucun
  env.sh modifié).
- --lots / --experts : passage limité. Le découpage et l'inventaire sont restreints
  aux lots choisis (harnais de rejeu, déclaré) ; le code de production n'est pas
  modifié.
"""
import argparse
import concurrent.futures as cf
import contextvars
import gzip
import json
import os
import sys
import time
import traceback
from pathlib import Path

BACKEND = Path("/root/workspace/wt-wbs-passes/backend")
RACINE = BACKEND.parent

p = argparse.ArgumentParser()
p.add_argument("--profil", choices=["bolt", "anthropic", "cloud_sans_anthropic"], required=True)
p.add_argument("--etapes", default="wbs,experts,sds")
p.add_argument("--lots", default="")
p.add_argument("--experts", default="qa,devops,data,trainer")
p.add_argument("--budget", type=float, default=0.0, help="arrêt si le coût cumulé dépasse (USD)")
p.add_argument("--sonde", action="store_true")
p.add_argument("--sortie", default="")
a = p.parse_args()

sortie = Path(a.sortie or f"/tmp/f1sess/rejeu/{a.profil}_{time.strftime('%H%M%S')}")
sortie.mkdir(parents=True, exist_ok=True)
JOURNAL = open(sortie / "journal.txt", "a", encoding="utf-8")


def dire(*x):
    ligne = time.strftime("%H:%M:%S ") + " ".join(str(y) for y in x)
    print(ligne, flush=True)
    JOURNAL.write(ligne + "\n"); JOURNAL.flush()


# ── Base jetable ────────────────────────────────────────────────────────────
import psycopg2  # noqa: E402

base = open("/root/workspace/dh-ui-env/test_db_url").read().strip()
assert "dh_ui_db" not in base and "digital_humans_db" not in base, base
nom_base = f"wbs_rejeu_{a.profil}_{int(time.time())}"
maintenance = base.rsplit("/", 1)[0] + "/postgres"
cx = psycopg2.connect(maintenance); cx.autocommit = True
cx.cursor().execute(f'CREATE DATABASE "{nom_base}"'); cx.close()
url = base.rsplit("/", 1)[0] + "/" + nom_base
os.environ["DATABASE_URL"] = url
os.environ["DH_DEPLOYMENT_PROFILE"] = "test_gpu_complet" if a.profil == "bolt" else "cloud"
if a.profil in ("cloud_sans_anthropic", "bolt"):
    # G2/G3 : aucun appel Anthropic ne peut partir de ce processus (le routeur lit os.environ).
    os.environ["ANTHROPIC_API_KEY"] = ""
dire("base jetable", nom_base, "profil", os.environ["DH_DEPLOYMENT_PROFILE"])

sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)


def detruire_base():
    try:
        from app.database import engine
        engine.dispose()
    except Exception:
        pass
    c = psycopg2.connect(maintenance); c.autocommit = True
    c.cursor().execute(f'DROP DATABASE IF EXISTS "{nom_base}" WITH (FORCE)'); c.close()
    dire("base jetable détruite", nom_base)


try:
    import app.main  # noqa: F401  (tous les modèles enregistrés)
    from app.database import Base, SessionLocal, engine
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    from tests.f1_donnees import charger_exec196, contenu_livrable
    data = charger_exec196(db)
    user_id = data["executions"][0]["user_id"]
    project_id = data["executions"][0]["project_id"]
    # Tarifs : les lignes Bolt des migrations 014 et 027 du dépôt (aucune lecture de dh_ui_db).
    from sqlalchemy import text as _t
    for modele in ("nemotron-lightning", "nemotron-bolt"):
        db.execute(_t("INSERT INTO model_pricing (model_name, credits_per_1k_input, credits_per_1k_output, "
                      "allowed_tiers, requires_opt_in, is_active, updated_at) "
                      "VALUES (:m, 0.200, 1.000, 'free,pro,team', false, true, now())"), {"m": modele})
    db.commit()
    dire("model_pricing : lignes nemotron-lightning et nemotron-bolt des migrations 014/027")
    # Crédits de la base jetable seulement (la facturation interne n'est pas l'objet du rejeu).
    from app.models.credit import CreditBalance
    db.add(CreditBalance(user_id=user_id, included_credits=10_000_000, used_credits=0)); db.commit()

    from app.services import troncature, wbs_decoupe
    from app.services.execution_context import poser_execution_courante
    from app.services.llm_service import set_credit_owner
    from app.models.agent_deliverable import AgentDeliverable

    TARIFS = {"claude-opus": (5.0, 25.0), "claude-sonnet": (3.0, 15.0), "claude-haiku": (1.0, 5.0)}

    def _tarif(modele):
        for k, v in TARIFS.items():
            if modele and modele.startswith(k):
                return v
        return (0.0, 0.0)

    def cout_cumule():
        """Coût calculé depuis llm_interactions (jetons exacts depuis F1.6) et les tarifs du dépôt."""
        from sqlalchemy import text
        db.rollback()
        lignes = db.execute(text("SELECT model, tokens_input, tokens_output FROM llm_interactions")).fetchall()
        c = sum((ti or 0) * _tarif(m)[0] / 1e6 + (to or 0) * _tarif(m)[1] / 1e6 for m, ti, to in lignes)
        return c, len(lignes)

    def garde_budget(etape):
        if a.budget:
            c, n = cout_cumule()
            dire(f"coût cumulé avant {etape} : {c:.4f} USD ({n} appels)")
            if c > a.budget:
                raise SystemExit(f"budget dépassé ({c:.2f} > {a.budget}) : arrêt avant {etape}")

    def dans_pipeline(fn, *args):
        """Exécute fn dans un contexte propre : exécution 196, crédits, registre."""
        def corps():
            poser_execution_courante(196)
            set_credit_owner(user_id)
            with troncature.registre() as reg:
                debut = time.time()
                try:
                    res = fn(*args)
                except Exception as e:
                    res = {"success": False, "error": f"{type(e).__name__}: {e}",
                           "trace": traceback.format_exc()[-2000:]}
                return res, list(reg), round(time.time() - debut, 1)
        return contextvars.copy_context().run(corps)

    def enregistrer(type_, contenu):
        d = AgentDeliverable(execution_id=196, agent_id=2, deliverable_type=type_,
                             content=json.dumps(contenu, ensure_ascii=False))
        db.add(d); db.commit()
        return d.id

    if a.profil == "cloud_sans_anthropic":
        from app.services.llm_router_service import LLMRequest, get_llm_router
        rt = get_llm_router()
        choix = rt._select_provider(LLMRequest(prompt="", agent_type="architect", tache="wbs",
                                                subscription_tier="team"))
        dire("ROUTAGE marcus/wbs en profil", rt.profile, "->", choix,
             "| anthropic enregistré :", "anthropic" in rt.providers)
        if choix != "gpu_nemotron/nemotron" or "anthropic" in rt.providers:
            raise SystemExit("garde-fou : le WBS ne partirait pas sur Bolt, ou Anthropic est joignable")

    if a.sonde:
        from app.services.llm_service import generate_llm_response
        r, reg, s = dans_pipeline(lambda: generate_llm_response(
            prompt="Réponds par OK.", agent_type="architect", system_prompt="", max_tokens=16,
            temperature=0, execution_id=196))
        dire("SONDE architect :", {k: r.get(k) for k in ("success", "model", "provider", "cost_usd", "error")}, s, "s")
        r, reg, s = dans_pipeline(lambda: generate_llm_response(
            prompt="Réponds par OK.", agent_type="devops", system_prompt="", max_tokens=16,
            temperature=0, execution_id=196))
        dire("SONDE devops :", {k: r.get(k) for k in ("success", "model", "provider", "cost_usd", "error")}, s, "s")

    etapes = a.etapes.split(",")
    conception = contenu_livrable(data, 1222)
    gap = contenu_livrable(data, 1224)
    wbs_final = contenu_livrable(data, 1225)

    # ── WBS ────────────────────────────────────────────────────────────────
    if "wbs" in etapes:
        garde_budget("wbs")
        if a.lots:
            choisis = {int(x) for x in a.lots.split(",")}
            vrai_decouper, vrai_inventaire = wbs_decoupe.decouper, wbs_decoupe.inventaire
            lots_tous = vrai_decouper(conception, gap["gaps"])
            retenus = [l for i, l in enumerate(lots_tous, 1) if i in choisis]
            noms = {(c, n) for l in retenus for c, n in l["elements"]}
            wbs_decoupe.decouper = lambda c, g: retenus
            wbs_decoupe.inventaire = lambda c: {cat: [n for n in v if (cat, n) in noms]
                                               for cat, v in vrai_inventaire(c).items()}
            dire("passage limité aux lots", sorted(choisis), [l["titre"] for l in retenus])
        from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
        entree = {"gaps": gap, "architecture": conception, "constraints": ""}
        res, reg, s = dans_pipeline(lambda: SolutionArchitectAgent().run(
            {"mode": "wbs", "input_content": json.dumps(entree, ensure_ascii=False),
             "execution_id": 196, "project_id": project_id}))
        (sortie / "wbs_resultat.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        dire("WBS :", "succès" if res.get("success") else f"ÉCHEC {res.get('error')}", f"{s} s",
             "troncatures", len(reg))
        if reg:
            dire("  troncature :", reg[0])
        if res.get("success"):
            md = res["metadata"]
            dire("  appels", md.get("appels"), "tâches", sum(len(p["tasks"]) for p in res["content"]["phases"]),
                 "contrôle", md.get("controle_completude"))
            dire("  contrôle transverse", md.get("controle_transverse"))
            dire("  passes", md.get("passes"), "compléments", md.get("complements"), "reprises", md.get("reprises"))
            import collections
            from app.services import wbs_par_destinataire as _wp
            _ts = _wp.taches(res["content"])
            dire("  par destinataire", dict(collections.Counter(t.get("assigned_agent") for t in _ts).most_common()))
            dire("  par type", dict(sorted(collections.Counter((t.get("assigned_agent"), t.get("task_type")) for t in _ts).items(), key=str)))
            dire("  contrôle transverse recalculé (script) :", _wp.controle_transverse(res["content"], conception))
            if not a.lots:
                ident = enregistrer("architect_wbs", res)
                wbs_final = res["content"]
                dire("  WBS enregistré, livrable", ident)
                import subprocess
                r = subprocess.run([sys.executable, str(RACINE / "tools/controle_wbs.py"), "196"],
                                   capture_output=True, text=True, env=dict(os.environ))
                (sortie / "controle_wbs.txt").write_text(r.stdout + r.stderr)
                dire(f"contrôle WBS (en vigueur, base jetable) — code {r.returncode} :\n" + r.stdout.strip()
                     + ("\n" + r.stderr.strip() if r.stderr.strip() else ""))

    # ── Experts ────────────────────────────────────────────────────────────
    if "experts" in etapes:
        garde_budget("experts")
        from app.models.deliverable_item import DeliverableItem
        ucs = [i.content_parsed for i in db.query(DeliverableItem).filter(
            DeliverableItem.execution_id == 196, DeliverableItem.agent_id == "ba",
            DeliverableItem.item_type == "use_case", DeliverableItem.parse_success == True  # noqa: E712
        ).order_by(DeliverableItem.id).all()]
        pr = data["projects"][0]
        commun = {"project": {"name": pr["name"], "description": pr.get("description") or "",
                              "requirements": pr.get("business_requirements") or pr.get("requirements_text") or "",
                              "product": pr.get("salesforce_product"), "compliance": pr.get("compliance_requirements") or ""},
                  "architecture": conception, "use_cases": ucs, "gaps": gap["gaps"], "wbs": wbs_final}
        from app.services.agent_executor import MIGRATED_AGENTS
        focus = {"data": "data_migration", "trainer": "training_adoption", "qa": "quality_assurance",
                 "devops": "deployment_cicd"}
        modes = {"trainer": "sds_strategy", "qa": "spec", "devops": "spec", "data": "spec"}

        def expert(aid):
            entree = dict(commun, focus=focus[aid])
            return dans_pipeline(lambda: MIGRATED_AGENTS[aid]().run(
                {"mode": modes[aid], "input_content": json.dumps(entree, ensure_ascii=False),
                 "execution_id": 196, "project_id": project_id}))

        choisis = [x for x in a.experts.split(",") if x]
        with cf.ThreadPoolExecutor(max_workers=4) as ex:
            futurs = {aid: ex.submit(expert, aid) for aid in choisis}
        for aid in choisis:
            res, reg, s = futurs[aid].result()
            (sortie / f"expert_{aid}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
            contenu = res.get("content") if isinstance(res, dict) else None
            vides = []
            if isinstance(contenu, dict):
                for k, v in contenu.items():
                    if v in (None, "", [], {}, 0, "0"):
                        vides.append(k)
            dire(f"Expert {aid} :", "succès" if res.get("success") else f"ÉCHEC {str(res.get('error'))[:300]}",
                 f"{s} s", "troncatures", len(reg), "sections vides", vides,
                 "taille", len(json.dumps(contenu, ensure_ascii=False)) if contenu else 0)
            if reg:
                dire("  troncature :", reg[0])
            if res.get("success"):
                enregistrer(f"{aid}_{aid}_specifications", res)

    # ── SDS ────────────────────────────────────────────────────────────────
    if "sds" in etapes:
        sys.path.insert(0, str(RACINE / "tools"))
        from build_sds import build_sds  # noqa: E402
        html = build_sds(196)
        (sortie / "SDS_196_rejeu.html").write_text(html, encoding="utf-8")
        import subprocess
        r = subprocess.run([sys.executable, str(RACINE / "tools/controle_wbs.py"), "196"],
                           capture_output=True, text=True, env=dict(os.environ))
        (sortie / "controle_wbs.txt").write_text(r.stdout + r.stderr)
        dire("contrôle WBS (en vigueur) :\n" + r.stdout.strip())
        from app.services import export_sds
        export_sds.convertir_docx(html, str(sortie / "SDS_196_rejeu.docx"), "Exécution 196 (rejeu)")
        (sortie / "SDS_196_rejeu.pdf").write_bytes(export_sds.html_vers_pdf(html))
        dire("SDS : html", len(html), "car. ; docx et pdf écrits dans", sortie)

    # ── Chat (F1.5) : « pas de souci majeur ? » à Emma pendant l'architecture ─
    if "chat" in etapes:
        from app.models.execution import Execution
        from app.models.user import User
        ex = db.query(Execution).filter(Execution.id == 196).first()
        ex.execution_state = "sds_phase3_running"; ex.current_agent = "architect"; ex.progress = 74
        st = dict(ex.agent_execution_status or {})
        st["architect"] = {"state": "running", "progress": 74, "message": "Creating work breakdown..."}
        for k in ("data", "trainer", "qa", "devops", "pm"):
            st[k] = {"state": "waiting", "progress": 0, "message": ""}
        ex.agent_execution_status = st; ex.degraded = []
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(ex, "agent_execution_status"); db.commit()
        from fastapi.testclient import TestClient
        from app.main import app as appli
        from app.utils.dependencies import get_current_user, get_current_user_from_token_or_header
        moi = db.query(User).filter(User.id == user_id).first()

        async def _moi():
            return moi
        appli.dependency_overrides[get_current_user] = _moi
        appli.dependency_overrides[get_current_user_from_token_or_header] = _moi
        with TestClient(appli) as client:
            for question in ("pas de souci majeur ?", "Combien de tâches compte le WBS et est-il complet ?"):
                r = client.post("/api/pm-orchestrator/executions/196/chat",
                                json={"message": question, "agent_id": "emma"})
                dire(f"CHAT Emma « {question} » → HTTP {r.status_code}")
                corps = r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text
                (sortie / f"chat_emma_{len(question)}.json").write_text(json.dumps(corps, ensure_ascii=False, indent=1))
                dire("  réponse :", (corps.get("response") if isinstance(corps, dict) else str(corps))[:1500])

    # ── Coût et appels ─────────────────────────────────────────────────────
    from sqlalchemy import text
    lignes = db.execute(text(
        "SELECT id, agent_id, agent_mode, execution_id, tokens_input, tokens_output, model, success, error_message "
        "FROM llm_interactions ORDER BY id")).fetchall()
    (sortie / "llm_interactions.json").write_text(json.dumps(
        [dict(r._mapping) for r in lignes], ensure_ascii=False, indent=1, default=str))
    # Mission WBS : réponse brute de chaque appel (une troncature doit pouvoir se relire).
    (sortie / "reponses").mkdir(exist_ok=True)
    for r in db.execute(text("SELECT id, agent_mode, response FROM llm_interactions ORDER BY id")).fetchall():
        (sortie / "reponses" / f"{r.id:03d}_{r.agent_mode}.txt").write_text(r.response or "", encoding="utf-8")
    c, n = cout_cumule()
    dire(f"COÛT TOTAL du rejeu : {c:.4f} USD sur {n} appels ; sans execution_id :",
         sum(1 for r in lignes if r.execution_id is None))
finally:
    try:
        db.close()
    except Exception:
        pass
    detruire_base()
