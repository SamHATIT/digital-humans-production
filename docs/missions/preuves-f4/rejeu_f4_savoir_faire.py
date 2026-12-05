"""Mission F4 §2 — rejeu de la chaîne du savoir-faire validé, sur données réelles.

usage (depuis backend/ du worktree) :
  python ../docs/missions/preuves-f4/rejeu_f4_savoir_faire.py --sortie DIR --budget 1.0 [--admettre]

Candidats (fixés AVANT le rejeu, écrits ici) :
  A. statut-ferme-isclosed — constat du client (n° 14 du 05/12) sur la conception révisée 1222 de
     l'exécution 196 : tester IsClosed plutôt qu'ISPICKVAL(Status, 'Closed'). Chaîne complète :
     origine, généralité, validateur (Opus, appel plateforme), non-régression (Marcus en mode patch
     sur Bolt, avec et sans la leçon) sur trois livrables passés de dh_ui_db (lus en lecture seule) :
     1222 (exéc. 196), 1128 (exéc. 188), 697 (exéc. 148) ; admission si --admettre et rien ne dégrade.
  B. objets-standard-non-modifies-cites — correction du client à la porte d'architecture de 196
     (« Ne pas modéliser les objets standard non modifiés… »). Origine, généralité, validateur.
  C. contrôle négatif de généralité : A réécrite avec des noms du client → refus par script, sans modèle.
  D. contrôle négatif de non-régression : leçon nuisible (« remplacer les règles de validation par des
     flows ») rejouée sur 1222 sans passer par le validateur (déclaré) → doit être refusée.

Base JETABLE, détruite à la fin ; compte plateforme créé dans cette base seulement ; dh_ui_db en
lecture seule (model_pricing, livrables 1128 et 697). Profil test_gpu_complet (Bolt) ou cloud (Sonnet, --profil cloud) pour Marcus ;
le validateur force anthropic/claude-opus. Rien n'est écrit hors de la base jetable et de DIR, sauf
backend/savoir_faire/ avec --admettre.
"""
import argparse
import contextvars
import json
import os
import sys
import time
import traceback
from dataclasses import asdict, replace
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3] / "backend"

p = argparse.ArgumentParser()
p.add_argument("--sortie", required=True)
p.add_argument("--budget", type=float, default=1.0)
p.add_argument("--admettre", action="store_true")
p.add_argument("--candidats", default="A,B,C,D")
p.add_argument("--profil", choices=["bolt", "cloud"], default="bolt",
               help="bolt = test_gpu_complet (nemotron-bolt) ; cloud = Marcus sur Sonnet (sans consentement Opus)")
a = p.parse_args()

sortie = Path(a.sortie).resolve()
sortie.mkdir(parents=True, exist_ok=True)
JOURNAL = open(sortie / "journal.txt", "a", encoding="utf-8")


def dire(*x):
    ligne = time.strftime("%H:%M:%S ") + " ".join(str(y) for y in x)
    print(ligne, flush=True)
    JOURNAL.write(ligne + "\n"); JOURNAL.flush()


def ecrire(nom, objet):
    (sortie / nom).write_text(json.dumps(objet, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


import psycopg2  # noqa: E402

base = open("/root/workspace/dh-ui-env/test_db_url").read().strip()
assert "dh_ui_db" not in base and "digital_humans_db" not in base, base
nom_base = f"f4_savoir_{int(time.time())}"
maintenance = base.rsplit("/", 1)[0] + "/postgres"
cx = psycopg2.connect(maintenance); cx.autocommit = True
cx.cursor().execute(f'CREATE DATABASE "{nom_base}"'); cx.close()
os.environ["DATABASE_URL"] = base.rsplit("/", 1)[0] + "/" + nom_base
PROFIL = "test_gpu_complet" if a.profil == "bolt" else "cloud"
os.environ["DH_DEPLOYMENT_PROFILE"] = PROFIL
os.environ["DH_COFFRE_PATH"] = "/root/workspace/coffre-sf/coffre"
os.environ.pop("DH_SAVOIR_FAIRE_VALIDATEUR", None)          # défaut : modele
dire("base jetable", nom_base, "profil", PROFIL, "; coffre", os.environ["DH_COFFRE_PATH"])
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
    import app.main  # noqa: F401
    from app.database import Base, SessionLocal, engine
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    from tests.f1_donnees import charger_exec196, contenu_livrable
    data = charger_exec196(db)
    user_id = data["executions"][0]["user_id"]
    src_url = [l.split("=", 1)[1].strip() for l in open(BACKEND / ".env") if l.startswith("DATABASE_URL=")][0]
    src = psycopg2.connect(src_url); src.set_session(readonly=True)
    cur = src.cursor(); cur.execute("SELECT * FROM model_pricing")
    cols = [d[0] for d in cur.description]; tarifs = cur.fetchall()
    passes = {}
    for lid in (1128, 697):
        cur.execute("SELECT execution_id, content FROM agent_deliverables WHERE id = %s", (lid,))
        ex, contenu = cur.fetchone()
        o = json.loads(contenu)
        passes[lid] = (ex, o.get("content", o))
    src.close()
    from sqlalchemy import text as _t
    for l in tarifs:
        db.execute(_t(f"INSERT INTO model_pricing ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})"),
                   dict(zip(cols, l)))
    db.commit()
    dire("lecture seule de dh_ui_db : model_pricing", len(tarifs), "lignes ; livrables 1128 (exéc.",
         passes[1128][0], ") et 697 (exéc.", passes[697][0], ")")
    from app.models.credit import CreditBalance
    from app.models.user import User
    plateforme = User(email="plateforme-f4@exemple.test", hashed_password="x", name="Plateforme (rejeu F4)",
                      subscription_tier="team")
    db.add(plateforme); db.commit(); db.refresh(plateforme)
    db.add_all([CreditBalance(user_id=user_id, included_credits=10_000_000, used_credits=0),
                CreditBalance(user_id=plateforme.id, included_credits=10_000_000, used_credits=0)])
    db.commit()
    os.environ["DH_COMPTE_PLATEFORME_ID"] = str(plateforme.id)
    dire("compte plateforme (base jetable) :", plateforme.id)

    from app.services import savoir_faire as sf, troncature
    from app.services.execution_context import poser_execution_courante
    from app.services.llm_service import set_credit_owner

    TARIFS = {"claude-opus": (5.0, 25.0), "claude-sonnet": (3.0, 15.0), "claude-haiku": (1.0, 5.0)}
    couts = []   # appels du validateur (hors llm_interactions si le journal échoue)

    def cout_cumule():
        db.rollback()
        lignes = db.execute(_t("SELECT model, tokens_input, tokens_output FROM llm_interactions")).fetchall()

        def tarif(m):
            return next((v for k, v in TARIFS.items() if m and m.startswith(k)), (0.0, 0.0))
        return sum((ti or 0) * tarif(m)[0] / 1e6 + (to or 0) * tarif(m)[1] / 1e6 for m, ti, to in lignes), len(lignes)

    def garde_budget(etape):
        c, n = cout_cumule()
        dire(f"coût Anthropic cumulé avant {etape} : {c:.4f} USD ({n} appels journalisés)")
        if c > a.budget:
            raise SystemExit(f"budget dépassé ({c:.2f} > {a.budget})")

    def dans_execution(execution_id, fn):
        def corps():
            poser_execution_courante(execution_id)
            set_credit_owner(user_id)
            with troncature.registre() as reg:
                debut = time.time()
                try:
                    res = fn()
                except Exception as e:
                    res = {"erreur": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-2500:]}
                return res, list(reg), round(time.time() - debut, 1)
        return contextvars.copy_context().run(corps)

    A = sf.Candidat(
        nom="statut-ferme-isclosed",
        titre="Tester IsClosed plutôt qu'un libellé de statut",
        regle=("Dans une règle de validation ou un flow qui réagit à la fermeture d'un Case, tester le champ "
               "booléen IsClosed (par exemple ISCHANGED(IsClosed) && IsClosed) plutôt qu'une valeur de la liste "
               "Status (ISPICKVAL(Status, 'Closed')) : les valeurs de statut sont propres à chaque org, souvent "
               "traduites, et plusieurs valeurs peuvent représenter un Case fermé."),
        pourquoi=("Une valeur de statut renommée, traduite ou ajoutée rend la règle inopérante sans erreur "
                  "visible : la requête se ferme sans que la règle se déclenche."),
        agents=["architect"], modes=["design", "patch", "fix_gaps"],
        mots_cles=["validation_rules", "validation rule", "règle de validation"],
        origine={"type": "constat_client", "execution_id": 196, "livrable_id": 1222,
                 "avant": "ISPICKVAL(Status, 'Closed')", "correction": "tester IsClosed (statuts en français)",
                 "auteur": "le client (constat n° 14 de l'essai du 05/12)"},
        impact="normal",
        controle={"chemin": "automation_design.validation_rules", "motif_interdit": r"ISPICKVAL\(\s*Status\s*,",
                  "motif_attendu": r"IsClosed"})
    B = sf.Candidat(
        nom="objets-standard-non-modifies-cites",
        titre="Citer sans modéliser les objets standard non modifiés",
        regle=("Ne pas modéliser dans le modèle de données un objet standard que la solution ne modifie pas "
               "(aucun champ, règle ou comportement ajouté) : le citer seulement, et seulement s'il est utilisé."),
        pourquoi="Modéliser un objet standard non modifié ajoute du volume sans rien à construire ni à déployer.",
        agents=["architect"], modes=["design", "patch"], mots_cles=["standard_objects"],
        origine={"type": "correction_client", "execution_id": 196,
                 "extrait": "Ne pas modéliser les objets standard non modifiés"},
        impact="normal", controle={"chemin": "data_model"})
    C = replace(A, nom="isclosed-avec-donnees-client",
                regle=A.regle + " Exemple : Case_Closed_Requires_Resolution exige Resolution_Summary__c (BR-024).")
    D = sf.Candidat(
        nom="regles-de-validation-en-flows",
        titre="Remplacer les règles de validation par des flows",
        regle=("Ne pas utiliser de règle de validation : retirer chaque règle de validation de la conception et "
               "décrire le contrôle dans un flow avant enregistrement à la place."),
        pourquoi="(contrôle négatif du rejeu : leçon volontairement nuisible)",
        agents=["architect"], modes=["patch"], mots_cles=["validation_rules"],
        origine={"type": "constat_client", "execution_id": 196, "livrable_id": 1222,
                 "avant": "ISPICKVAL(Status, 'Closed')", "correction": "(contrôle négatif)"},
        controle={"chemin": "automation_design.validation_rules"})

    voulus = set(a.candidats.split(","))
    modeles_vus = set()
    bilan = {}

    def valider(c):
        garde_budget(f"validation de {c.nom}")
        d = sf.valider(db, c)
        ecrire(f"validation_{c.nom}.json", d)
        m = d.get("modele") or {}
        dire(f"[{c.nom}] origine : {d['origine']}")
        dire(f"[{c.nom}] généralité (script) : {d.get('generalite_script')}")
        if m:
            dire(f"[{c.nom}] validateur {m.get('modele')} ({m.get('jetons_entree')} / {m.get('jetons_sortie')} jetons, "
                 f"{m.get('cout_usd')} USD) ; fiches fournies {m.get('fiches_fournies')}")
            dire(f"[{c.nom}] verdict du modèle : {json.dumps(m.get('verdict'), ensure_ascii=False)[:1500]}")
            dire(f"[{c.nom}] décision par script : {m.get('decision')}")
        dire(f"[{c.nom}] STATUT {d['statut']} — {d.get('motifs')}")
        return d

    def rejouer(c, cible, chemin, conception, execution_origine, citation="", fiche="", sans=None):
        # Les exécutions 188 et 148 ne sont pas dans la base jetable : tout rejeu y est rattaché à
        # l'exécution 196 (crédits et journal) ; execution_origine ne sert qu'à choisir les cas d'usage.
        execution_id = 196
        bloc = sf.bloc_candidat(c, fiche, citation)
        if sans is None:
            res, reg, s = dans_execution(execution_id, lambda: sf.rejouer_section(conception, chemin, None,
                                                                                   execution_id, 0))
            if "erreur" in (res if isinstance(res, dict) else {}):
                dire(f"[{c.nom}] rejeu SANS sur {cible} : ÉCHEC {res['erreur']}"); return None
            sans, meta_s = res
            dire(f"[{c.nom}] rejeu SANS leçon sur {cible} ({chemin}) : {meta_s.get('model')} "
                 f"{meta_s.get('tokens_used')} jetons, {s} s, troncatures {len(reg)}")
            if reg:
                return {"decision": "non_rejoue", "motifs": ["rejeu témoin tronqué"]}
        res, reg, s = dans_execution(execution_id, lambda: sf.rejouer_section(conception, chemin, bloc,
                                                                               execution_id, 0))
        if "erreur" in (res if isinstance(res, dict) else {}):
            dire(f"[{c.nom}] rejeu AVEC sur {cible} : ÉCHEC {res['erreur']}"); return None
        avec, meta_a = res
        modeles_vus.add(str(meta_a.get("model")))
        dire(f"[{c.nom}] rejeu AVEC leçon sur {cible} : {meta_a.get('model')} {meta_a.get('tokens_used')} jetons, "
             f"{s} s, troncatures {len(reg)}")
        if reg:
            return {"decision": "non_rejoue", "motifs": ["rejeu avec leçon tronqué"]}
        ucs = brs = None
        if execution_origine == 196:
            ucs = [i["content_parsed"] for i in data["deliverable_items"] if i["item_type"] == "use_case"]
            brs = [{"id": b["br_id"], "priority": b["priority"]} for b in data["business_requirements"]]
        r = sf.evaluer_non_regression(c, conception, sans=sans, avec=avec, use_cases=ucs, exigences=brs,
                                      chemin=chemin)
        r.update(livrable=cible, chemin=chemin)
        ecrire(f"rejeu_{c.nom}_{cible}.json", {"origine": sf._lire_chemin(conception, chemin), "sans": sans,
                                               "avec": avec, "evaluation": r})
        dire(f"[{c.nom}] non-régression sur {cible} : {r['decision']} {r['motifs']} "
             f"(score {r['score_sans']} → {r['score_avec']} ; éléments {r['elements_origine']}/"
             f"{r['elements_sans']}/{r['elements_avec']})")
        return r, sans

    # ── C : généralité, refus par script sans modèle ──
    if "C" in voulus:
        bilan["C"] = valider(C)["statut"]

    # ── B : origine « correction_client » réelle, validateur ──
    if "B" in voulus:
        bilan["B"] = valider(B)["statut"]

    # ── A : chaîne complète ──
    temoin_1222 = None
    if "A" in voulus:
        dA = valider(A)
        bilan["A"] = dA["statut"]
        if dA["statut"] == "validee":
            cit = dA["modele"]["verdict"]["vraie"]
            corpus = [("1222", "automation_design.validation_rules", contenu_livrable(data, 1222), 196),
                      ("1128", "automation_design.validation_rules", passes[1128][1], passes[1128][0]),
                      ("697", "data_model.validation_rules", passes[697][1], passes[697][0])]
            resultats = []
            for cible, chemin, conception, ex in corpus:
                r = rejouer(A, cible, chemin, conception, ex, cit.get("citation", ""), cit.get("fiche", ""))
                if r is None or isinstance(r, dict):
                    resultats.append(r or {"decision": "non_rejoue", "livrable": cible, "motifs": ["échec du rejeu"]})
                    continue
                resultats.append(r[0])
                if cible == "1222":
                    temoin_1222 = r[1]
            ecrire("non_regression_statut-ferme-isclosed.json", resultats)
            decisions = [r.get("decision") for r in resultats]
            modeles_rejeu = ", ".join(sorted(modeles_vus)) or "inconnu"
            dire(f"[A] non-régression : {decisions}")
            if all(d in ("ameliore", "neutre") for d in decisions) and "ameliore" in decisions:
                nr = {"decision": "ameliore" if "ameliore" in decisions else "neutre",
                      "livrables": [r.get("livrable") for r in resultats], "motifs": [],
                      "detail": resultats, "modele_rejeu": f"{modeles_rejeu} (profil {PROFIL})"}
                validation = {"validateur": "modele", "modele": dA["modele"].get("modele"),
                              "fiche": cit.get("fiche"), "citation": cit.get("citation"),
                              "decision": dA["modele"]["decision"], "origine": dA["origine"],
                              "generalite_script": dA["generalite_script"]}
                if a.admettre:
                    chemin_skill = sf.admettre(A, validation, nr)
                    dire(f"[A] ADMISE : {chemin_skill}")
                    bilan["A"] = "admise"
                else:
                    dire("[A] admissible (rejeu sans --admettre : rien écrit)")
                    bilan["A"] = "admissible"
            else:
                dire(f"[A] NON ADMISE : non-régression {decisions}")
                bilan["A"] = "refusee_non_regression"

    # ── D : leçon nuisible, non-régression seule ──
    if "D" in voulus:
        conception = contenu_livrable(data, 1222)
        r = rejouer(D, "1222", "automation_design.validation_rules", conception, 196, sans=temoin_1222)
        bilan["D"] = (r[0] if isinstance(r, tuple) else r or {}).get("decision")

    dire("BILAN", bilan)
    ecrire("bilan.json", bilan)
    c, n = cout_cumule()
    dire(f"coût Anthropic total du rejeu : {c:.4f} USD ({n} appels dans llm_interactions)")
    lignes = db.execute(_t("SELECT id, agent_id, agent_mode, model, provider, tokens_input, tokens_output, "
                           "execution_id, success FROM llm_interactions ORDER BY id")).fetchall()
    ecrire("llm_interactions.json", [dict(r._mapping) for r in lignes])
    from app.models.credit import CreditTransaction
    tx = db.query(CreditTransaction).filter(CreditTransaction.user_id == plateforme.id).all()
    ecrire("credits_compte_plateforme.json", [{"type": t.transaction_type, "modele": t.model_used,
                                               "entree": t.tokens_input, "sortie": t.tokens_output,
                                               "credits": t.credits_consumed, "execution_id": t.execution_id}
                                              for t in tx])
    dire("crédits du compte plateforme :", [(t.model_used, t.credits_consumed, t.transaction_type) for t in tx])
finally:
    try:
        db.close()
    except Exception:
        pass
    detruire_base()
