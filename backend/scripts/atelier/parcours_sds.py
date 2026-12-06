#!/usr/bin/env python3
"""Atelier de finition SDS — parcours de bout en bout, comme un utilisateur.

Inscription (demande + confirmation par le lien du courriel), connexion,
passage Free -> Pro par Stripe (mode test), assistant de création en 6 étapes,
lancement, validations intermédiaires (exigences, architecture, experts, SDS),
approbation et téléchargement du SDS. Chaque étape est consignée.

Tourne UNIQUEMENT contre une instance de test : l'atelier (port 8012, base
dh_atelier_db, défaut) ou, depuis la fusion du 06/12/2026, le studio (port 8022,
base dh_ui_db). Le script refuse de démarrer si la base lue dans le fichier
d'environnement n'est pas celle de l'instance choisie.

Usage : python parcours_sds.py <cle_projet> [--sans-stripe] [--reviser-archi]
                               [--instance atelier|studio] [--base-url URL]
                               [--env-file CHEMIN] [--service UNITE]
  cle_projet : une clé de briefs.json (logifleet, clinical_trial_watch, ...)
  --instance : atelier (défaut) ou studio ; fixe l'adresse, l'unité systemd
               (courriel de confirmation lu dans son journal) et la base attendue.
  --base-url, --env-file, --service : surcharges (défaut de --env-file :
               backend/.env à côté du script ; ATELIER_BASE_URL reste lue pour
               l'atelier).
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import psycopg2
from dotenv import dotenv_values

ICI = Path(__file__).resolve().parent
BACKEND = ICI.parent.parent
CGV_VERSION = "2026-08-30"
#: Mot de passe des comptes de test que ce script crée : jamais dans le dépôt (public).
#: Lu dans l'environnement, sinon dans le fichier d'environnement de l'instance
#: (DH_PARCOURS_MOT_DE_PASSE) ; absent : arrêt dit, jamais de valeur par défaut.
VAR_MOT_DE_PASSE = "DH_PARCOURS_MOT_DE_PASSE"


def mot_de_passe() -> str:
    valeur = os.environ.get(VAR_MOT_DE_PASSE) or ENV.get(VAR_MOT_DE_PASSE)
    if not valeur:
        sys.exit(f"REFUS : {VAR_MOT_DE_PASSE} absent (environnement ou fichier d'environnement "
                 f"de l'instance) : mot de passe des comptes de test requis.")
    return valeur
POLL_S = 30
DUREE_MAX_S = 6 * 3600

#: Instances de test que le script accepte de viser (fusion du 06/12/2026). Aucune autre :
#: la base de production (digital_humans_db) n'y figure pas.
INSTANCES = {
    "atelier": {"base_url": "http://127.0.0.1:8012", "service": "dh-atelier-backend",
                "base": "dh_atelier_db", "marqueur": "DH_ATELIER"},
    "studio": {"base_url": "http://127.0.0.1:8022", "service": "dh-ui-backend",
               "base": "dh_ui_db", "marqueur": None},
}

# Posés par configurer() avant le parcours.
ENV, BASE, SERVICE = {}, None, None


def configurer(instance="atelier", base_url=None, env_file=None, service=None):
    """Choisit l'instance visée ; refuse (sys.exit « REFUS ») si la base du fichier
    d'environnement n'est pas celle de l'instance."""
    global ENV, BASE, SERVICE
    if instance not in INSTANCES:
        sys.exit(f"REFUS : instance inconnue {instance!r} (attendu : {', '.join(INSTANCES)}).")
    conf = INSTANCES[instance]
    chemin = Path(env_file) if env_file else BACKEND / ".env"
    ENV = {k: v for k, v in dotenv_values(chemin).items() if v is not None}
    if not ENV.get("DATABASE_URL", "").endswith("/" + conf["base"]) or (
            conf["marqueur"] and ENV.get(conf["marqueur"]) != "1"):
        sys.exit(f"REFUS : ce script ne tourne que contre l'instance de test {instance} "
                 f"({conf['base']}) ; fichier lu : {chemin}.")
    defaut = os.environ.get("ATELIER_BASE_URL", conf["base_url"]) if instance == "atelier" else conf["base_url"]
    BASE = base_url or defaut
    SERVICE = service or conf["service"]


class Journal:
    """Consigne chaque étape : nom, succès, code HTTP, durée, détail."""

    def __init__(self, cle):
        horo = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.dossier = ICI / "runs" / f"{horo}_{cle}"
        self.dossier.mkdir(parents=True, exist_ok=True)
        self.fichier = open(self.dossier / "journal.jsonl", "a", encoding="utf-8")
        self.etapes = []
        self.ecarts = []

    def note(self, etape, ok, **detail):
        ligne = {"t": datetime.now(timezone.utc).isoformat(), "etape": etape, "ok": ok, **detail}
        self.fichier.write(json.dumps(ligne, ensure_ascii=False, default=str) + "\n")
        self.fichier.flush()
        self.etapes.append(ligne)
        print(("OK  " if ok else "ECHEC ") + etape + ("" if ok else f" — {str(detail)[:300]}"), flush=True)

    def ecart(self, texte):
        self.ecarts.append(texte)


class Client:
    def __init__(self, journal):
        self.j = journal
        self.http = httpx.Client(base_url=BASE, timeout=120)
        self.jeton = None

    def appel(self, etape, methode, chemin, attendu=(200,), **kw):
        entetes = kw.pop("headers", {})
        if self.jeton:
            entetes["Authorization"] = f"Bearer {self.jeton}"
        debut = time.time()
        try:
            r = self.http.request(methode, chemin, headers=entetes, **kw)
        except Exception as e:  # noqa: BLE001
            self.j.note(etape, False, erreur=f"{type(e).__name__}: {e}", chemin=chemin)
            return None
        duree = round(time.time() - debut, 2)
        ok = r.status_code in attendu
        try:
            corps = r.json()
        except Exception:  # noqa: BLE001
            corps = r.text[:500]
        self.j.note(etape, ok, http=r.status_code, duree_s=duree, chemin=chemin,
                    **({} if ok else {"reponse": corps if isinstance(corps, str) else json.dumps(corps)[:800]}))
        return (r, corps) if ok else None


def lien_de_verification(email, depuis):
    """Le courriel part dans les journaux (EMAIL_BACKEND=console) : on y lit le lien."""
    for _ in range(20):
        sortie = subprocess.run(["journalctl", "-u", SERVICE, "--since", depuis, "-o", "cat", "--no-pager"],
                                capture_output=True, text=True).stdout
        bloc = None
        for ligne in sortie.splitlines():
            if "[EMAIL/console]" in ligne and email in ligne:
                bloc = ligne
        if bloc:
            m = re.search(r"token=([A-Za-z0-9._\-]+)", bloc.replace("\\n", "\n"))
            if m:
                return m.group(1)
        time.sleep(1)
    return None


def base_atelier():
    return psycopg2.connect(ENV["DATABASE_URL"])


def stripe_passage_pro(cli, j, email):
    """Free -> Pro : session de paiement par l'API de la plateforme, puis abonnement
    payé avec la carte de test Stripe, puis les événements reçus de Stripe sont
    signés avec le secret du webhook et remis au webhook de l'instance de test
    (Stripe, lui, les envoie à l'adresse configurée, celle de la plateforme publique)."""
    import stripe
    stripe.api_key = ENV["STRIPE_SECRET_KEY"]
    if not stripe.api_key.startswith("sk_test_"):
        j.note("stripe.cle_test", False, erreur="la clé Stripe n'est pas une clé de test : arrêt")
        return False
    r = cli.appel("stripe.session_paiement", "POST", "/api/billing/checkout", json={"tier": "pro"})
    if not r:
        return False
    with base_atelier() as c, c.cursor() as cur:
        cur.execute("select id, stripe_customer_id from users where email=%s", (email,))
        uid, client_stripe = cur.fetchone()
    if not client_stripe:
        j.note("stripe.client", False, erreur="aucun client Stripe rattaché après la session de paiement")
        return False
    t0 = int(time.time()) - 5
    pm = stripe.PaymentMethod.attach("pm_card_visa", customer=client_stripe)
    stripe.Customer.modify(client_stripe, invoice_settings={"default_payment_method": pm.id})
    abo = stripe.Subscription.create(customer=client_stripe, items=[{"price": ENV["STRIPE_PRICE_ID_PRO"]}],
                                     metadata={"user_id": str(uid), "target_tier": "pro"})
    j.note("stripe.abonnement_test", abo.status in ("active", "trialing"), statut=abo.status, abonnement=abo.id)
    time.sleep(6)
    evenements = [e for e in stripe.Event.list(created={"gte": t0}, limit=50).auto_paging_iter()
                  if (e["data"]["object"].to_dict().get("customer") == client_stripe)]
    secret = ENV["STRIPE_WEBHOOK_SECRET"]
    for e in sorted(evenements, key=lambda x: x.created):
        charge = json.dumps(e.to_dict(), default=str)
        horo = str(int(time.time()))
        sig = hmac.new(secret.encode(), f"{horo}.{charge}".encode(), hashlib.sha256).hexdigest()
        cli.appel(f"stripe.webhook.{e.type}", "POST", "/api/billing/webhook", attendu=(200,),
                  content=charge, headers={"stripe-signature": f"t={horo},v1={sig}",
                                           "content-type": "application/json"})
    with base_atelier() as c, c.cursor() as cur:
        cur.execute("select subscription_tier from users where id=%s", (uid,))
        palier = cur.fetchone()[0]
    j.note("stripe.palier_pro", palier == "pro", palier=palier)
    return palier == "pro"


def score_couverture(execution_id):
    with base_atelier() as c, c.cursor() as cur:
        cur.execute("select content from agent_deliverables where execution_id=%s and deliverable_type ilike %s "
                    "order by id desc limit 1", (execution_id, "%coverage%"))
        r = cur.fetchone()
    if not r:
        return None
    try:
        d = json.loads(r[0]) if isinstance(r[0], str) else r[0]
    except Exception:  # noqa: BLE001
        m = re.search(r'"overall_coverage_score"\s*:\s*([0-9.]+)', str(r[0]))
        return float(m.group(1)) if m else None
    for cle in ("overall_coverage_score", "overall_score", "coverage_score"):
        if isinstance(d, dict) and cle in d:
            return float(d[cle])
        if isinstance(d, dict) and isinstance(d.get("content"), dict) and cle in d["content"]:
            return float(d["content"][cle])
    return None


def parcours(cle, sans_stripe=False, reviser_archi=False):
    brief = json.load(open(ICI / "briefs.json", encoding="utf-8"))[cle]
    j = Journal(cle)
    cli = Client(j)
    horo = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    email = f"atelier+{cle.replace('_', '-')}-{horo}@digital-humans.fr"
    depuis = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 1-2. Inscription
    if not cli.appel("inscription.demande", "POST", "/api/auth/signup-request", attendu=(202,),
                     json={"email": email, "name": f"Atelier {cle}", "password": mot_de_passe(),
                           "requested_tier": "pro", "lang": "fr", "consent_cgv": True,
                           "consent_version": CGV_VERSION}):
        return j
    jeton_lien = lien_de_verification(email, depuis)
    j.note("inscription.courriel_recu", bool(jeton_lien))
    if not jeton_lien:
        return j
    r = cli.appel("inscription.confirmation", "POST", "/api/auth/signup-confirm", attendu=(201,),
                  json={"token": jeton_lien})
    if not r:
        return j
    # 3. Connexion
    r = cli.appel("connexion", "POST", "/api/auth/login", json={"email": email, "password": mot_de_passe()})
    if not r:
        return j
    cli.jeton = r[1].get("access_token")
    # 4. Free -> Pro
    if sans_stripe:
        with base_atelier() as c, c.cursor() as cur:
            cur.execute("update users set subscription_tier='pro' where email=%s", (email,))
        j.ecart("Passage au Pro fait directement dans la base de test (--sans-stripe).")
        j.note("palier.pro_direct", True)
    elif not stripe_passage_pro(cli, j, email):
        return j
    cli.appel("credits.solde", "GET", "/api/billing/balance")
    # 5. Assistant de création
    r = cli.appel("assistant.etape1", "POST", "/api/wizard/create",
                  json={"name": f"{brief['name'].strip()} — atelier {horo}", "description": brief.get("description"),
                        "client_name": brief.get("client_name") or brief["name"].strip()})
    if not r:
        return j
    pid = r[1]["project_id"]
    etapes = {
        2: {"project_type": brief.get("project_type") or "greenfield", "salesforce_product": brief.get("salesforce_product")},
        3: {"target_objective": "sds_only"},
        4: {},
        5: {},
        6: {"business_requirements": brief["business_requirements"],
            "selected_sds_agents": ["qa", "devops", "data", "trainer"],
            "existing_systems": brief.get("existing_systems") or None,
            "compliance_requirements": brief.get("compliance_requirements") or None,
            "expected_users": int(brief["expected_users"]) if str(brief.get("expected_users") or "").isdigit() else None,
            "expected_data_volume": brief.get("expected_data_volume") or None},
    }
    for n, corps in etapes.items():
        if not cli.appel(f"assistant.etape{n}", "PUT", f"/api/wizard/{pid}/step/{n}", json=corps):
            return j
    # 6. Validations optionnelles activées
    cli.appel("portes.activation", "PUT", f"/api/pm-orchestrator/projects/{pid}/validation-gates",
              json={"after_expert_specs": True, "after_sds_generation": True})
    # 7. Lancement
    r = cli.appel("lancement.estimation_opus", "GET", "/api/pm-orchestrator/execute/opus-estimate")
    corps_lancement = {"project_id": pid, "selected_agents": ["pm", "ba", "research_analyst", "architect",
                                                              "qa", "devops", "data", "trainer"]}
    # GL-22 : quand Marcus serait servi par un modele a opt-in (profil cloud, Opus), le client
    # accepte le cout estime affiche par OpusConsentDialog (decision de Sam du 28/11 pour le test
    # final Anthropic). Sans modele a opt-in (profil local), rien n'est envoye.
    estimation = r[1] if r and isinstance(r[1], dict) else {}
    if estimation.get("requis"):
        corps_lancement.update(consentement_opus="accepte",
                               texte_version_opus=estimation.get("texte_version"),
                               credits_opus_acceptes=estimation.get("credits_estimes"))
        j.note("lancement.consentement_opus", True, modele=estimation.get("modele"),
               credits_acceptes=estimation.get("credits_estimes"))
    r = cli.appel("lancement", "POST", "/api/pm-orchestrator/execute", attendu=(202,), json=corps_lancement)
    if not r:
        return j
    eid = r[1]["execution_id"]
    j.note("lancement.execution", True, execution_id=eid, project_id=pid)
    # 8. Suivi et validations
    debut, deja = time.time(), set()
    statut = None
    while time.time() - debut < DUREE_MAX_S:
        r = cli.appel("suivi", "GET", f"/api/pm-orchestrator/execute/{eid}/progress")
        if not r:
            time.sleep(POLL_S)
            continue
        p = r[1]
        statut = p.get("status")
        if statut == "waiting_br_validation" and "br" not in deja:
            deja.add("br")
            r = cli.appel("exigences.liste", "GET", f"/api/br/{pid}")
            brs = (r[1].get("brs") or r[1].get("requirements") or r[1].get("items") or []) if r else []
            j.note("exigences.nombre", bool(brs), nombre=len(brs))
            if brs:
                premiere = brs[0]
                cli.appel("exigences.modification", "PUT", f"/api/br/item/{premiere['id']}",
                          json={"client_notes": "Précision ajoutée pendant la validation (atelier)."})
            cli.appel("exigences.ajout", "POST", f"/api/br/{pid}", attendu=(201,),
                      json={"category": "Reporting", "priority": "should",
                            "requirement": "Un tableau de bord mensuel présente les indicateurs clés à la direction."})
            r = cli.appel("exigences.liste_apres", "GET", f"/api/br/{pid}")
            brs2 = (r[1].get("brs") or r[1].get("requirements") or r[1].get("items") or []) if r else []
            if len(brs2) > 1:
                ordre = [b["id"] for b in brs2]
                ordre[0], ordre[1] = ordre[1], ordre[0]
                cli.appel("exigences.reordonner", "POST", f"/api/br/{pid}/reorder", json={"order": ordre})
            cli.appel("exigences.validation", "POST", f"/api/br/{pid}/validate-all", json={})
            cli.appel("exigences.reprise", "POST", f"/api/pm-orchestrator/execute/{eid}/resume",
                      attendu=(200, 202), json={})
        elif statut == "waiting_architecture_validation":
            sc = score_couverture(eid)
            if reviser_archi and "archi_rev" not in deja:
                deja.add("archi_rev")
                j.note("architecture.score_avant_revision", True, score=sc)
                cli.appel("architecture.revision", "POST", f"/api/pm-orchestrator/execute/{eid}/resume",
                          attendu=(200, 202), json={"action": "revise_architecture"})
            elif "archi" not in deja:
                deja.add("archi")
                j.note("architecture.score", True, score=sc)
                cli.appel("architecture.approbation", "POST", f"/api/pm-orchestrator/execute/{eid}/resume",
                          attendu=(200, 202), json={"action": "approve_architecture"})
        elif statut in ("waiting_expert_validation", "waiting_sds_validation") and statut not in deja:
            deja.add(statut)
            cli.appel(f"porte.{statut}.lecture", "GET", f"/api/pm-orchestrator/execute/{eid}/validation-gate")
            cli.appel(f"porte.{statut}.approbation", "POST",
                      f"/api/pm-orchestrator/execute/{eid}/validation-gate/submit", attendu=(200, 202),
                      json={"approved": True, "annotations": "Validé par le parcours de l'atelier."})
        elif statut in ("completed", "failed", "cancelled"):
            break
        time.sleep(POLL_S)
    j.note("execution.fin", statut == "completed", statut=statut,
           duree_min=round((time.time() - debut) / 60, 1),
           motif=(p.get("failure_reason") if statut != "completed" else None), degrade=p.get("degraded"))
    sc = score_couverture(eid)
    j.note("qualite.score_couverture", sc is not None and sc > 85, score=sc, seuil=85)
    if statut != "completed":
        return j
    # 9. Approbation et téléchargement
    cli.appel("sds.versions", "GET", f"/api/projects/{pid}/sds-versions")
    cli.appel("sds.approbation", "POST", f"/api/projects/{pid}/approve-sds")
    try:
        r = cli.http.get(f"/api/projects/{pid}/sds-versions/current/download",
                         headers={"Authorization": f"Bearer {cli.jeton}"})
        ok = r.status_code == 200 and len(r.content) > 10000
        if ok:
            (j.dossier / "sds_courant.pdf").write_bytes(r.content)
        j.note("sds.telechargement", ok, http=r.status_code, octets=len(r.content),
               type=r.headers.get("content-type"))
        # 28/11 : HTTP 200 ne prouvait rien (les exéc. 10-15 livraient 480 pages
        # de code HTML). Le document téléchargé doit être lisible.
        if ok:
            j.note("sds.lisibilite_pdf", **controle_pdf(r.content, r.headers.get("content-type")))
    except Exception as e:  # noqa: BLE001
        j.note("sds.telechargement", False, erreur=str(e))
    try:
        r = cli.http.get(f"/api/pm-orchestrator/execute/{eid}/sds-editable",
                         headers={"Authorization": f"Bearer {cli.jeton}"})
        ok = r.status_code == 200 and len(r.content) > 10000
        if ok:
            (j.dossier / "sds_editable.docx").write_bytes(r.content)
            j.note("sds.export_editable", **controle_docx(r.content))
        else:
            j.note("sds.export_editable", False, http=r.status_code, octets=len(r.content))
    except Exception as e:  # noqa: BLE001
        j.note("sds.export_editable", False, erreur=str(e))
    return j


#: Marques d'un document illisible : code HTML ou structure Python/JSON brute.
MARQUES_ILLISIBLES = ("<!DOCTYPE", "<html", "<head>", "<body", "{'", "parse_error", "Traceback")


def _marques(texte):
    return {m: texte.count(m) for m in MARQUES_ILLISIBLES if texte.count(m)}


def controle_pdf(contenu, type_annonce):
    """Le SDS livré est un vrai PDF, d'au moins 10 pages, sans code brut."""
    if not contenu.startswith(b"%PDF") or "pdf" not in (type_annonce or ""):
        return {"ok": False, "motif": "pas un PDF", "type": type_annonce}
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(contenu)
        f.flush()
        texte = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True,
                               timeout=120).stdout.decode("utf-8", "replace")
        info = subprocess.run(["pdfinfo", f.name], capture_output=True, timeout=60).stdout.decode()
    m = re.search(r"Pages:\s+(\d+)", info)
    pages = int(m.group(1)) if m else 0
    marques = _marques(texte)
    return {"ok": pages >= 10 and not marques, "pages": pages, "marques": marques}


def controle_docx(contenu):
    """Version éditable : avertissement présent, vrais titres et tableaux, sans code brut."""
    import io
    import zipfile
    try:
        xml = zipfile.ZipFile(io.BytesIO(contenu)).read("word/document.xml").decode("utf-8")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "motif": f"docx illisible : {e}"}
    texte = re.sub(r"<[^>]+>", "", xml)
    titres = len(re.findall(r'<w:pStyle w:val="Heading\d"', xml))
    tableaux = xml.count("<w:tbl>")
    avertissement = "erreurs de mise en forme" in texte
    marques = _marques(texte.replace("&lt;", "<").replace("&gt;", ">"))
    return {"ok": avertissement and titres >= 5 and tableaux >= 5 and not marques,
            "avertissement": avertissement, "titres": titres, "tableaux": tableaux, "marques": marques}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cle")
    ap.add_argument("--sans-stripe", action="store_true")
    ap.add_argument("--reviser-archi", action="store_true")
    ap.add_argument("--instance", default="atelier", choices=sorted(INSTANCES))
    ap.add_argument("--base-url")
    ap.add_argument("--env-file")
    ap.add_argument("--service")
    a = ap.parse_args()
    configurer(a.instance, a.base_url, a.env_file, a.service)
    print(f"Instance : {a.instance} — {BASE} — journal de {SERVICE}", flush=True)
    j = parcours(a.cle, a.sans_stripe, a.reviser_archi)
    echecs = [e for e in j.etapes if not e["ok"]]
    resume = {"projet": a.cle, "etapes": len(j.etapes), "echecs": len(echecs),
              "premier_echec": echecs[0] if echecs else None, "ecarts": j.ecarts,
              "score": next((e.get("score") for e in reversed(j.etapes) if e["etape"] == "qualite.score_couverture"), None),
              "parcours_ok": not echecs}
    json.dump(resume, open(j.dossier / "resume.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    print(json.dumps(resume, ensure_ascii=False, default=str)[:1500])


if __name__ == "__main__":
    main()
