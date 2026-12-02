#!/usr/bin/env python3
"""Prospects du site : emails recueillis par Sophie -> Salesforce, alerte
d'urgence, recapitulatif quotidien sur Telegram.

Decision de Sam (25/11/2026) : chaque email laisse au chat du site devient un
lead dans l'org Salesforce « Production » (Source_DH__c = « Concierge Sophie »),
l'echange y est joint en tache. Pas d'alerte par prospect — un seul message
Telegram par jour, et une carte dans la console — SAUF urgence : demande
Enterprise (intent=enterprise) ou rendez-vous demande (next_action=book_call).

Usage :
  prospects_site.py sync     # cron toutes les 15 min
  prospects_site.py recap    # cron une fois par jour (fin de journee)
  prospects_site.py etat     # lecture seule : ce que la console affiche

Regle de Sam (10/08) : un contact qui n'est pas dans Salesforce n'existe pas.
Les appels Salesforce passent par le jeton de la CLI `sf` (org « Production »),
puis l'API REST : les --values de la CLI cassent sur les guillemets et les
retours a la ligne d'une conversation.
"""
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2
import psycopg2.extras

BACKEND = Path(__file__).resolve().parent.parent
API = "v60.0"
ORG = os.environ.get("SF_ORG", "Production")
CONSOLE_URL = "https://console.digital-humans.fr/"
DOMAINES_GENERIQUES = {
    "gmail.com", "googlemail.com", "outlook.com", "outlook.fr", "hotmail.com",
    "hotmail.fr", "live.com", "live.fr", "yahoo.com", "yahoo.fr", "icloud.com",
    "me.com", "free.fr", "orange.fr", "wanadoo.fr", "laposte.net", "sfr.fr",
    "proton.me", "protonmail.com", "gmx.fr", "gmx.com", "aol.com",
}
TIER = {"enterprise": "Enterprise", "small_business": "A qualifier"}
INTENTIONS_FR = {
    "curious": "curiosité", "small_business": "petite structure",
    "enterprise": "entreprise", "newsletter_only": "lettre d'information",
    "not_qualified": "hors cible", "exploring": "exploration", None: "non classée",
}


def charger_env() -> dict:
    env = {}
    for ligne in (BACKEND / ".env").read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, val = ligne.split("=", 1)
        env[cle.strip()] = val.strip().strip('"').strip("'")
    return env


ENV = charger_env()
# Les conversations anterieures a la mise en service (tests d'avril-mai) ne
# deviennent pas des leads.
DEPUIS = ENV.get("PROSPECTS_DEPUIS", "2026-11-25")
EXCLUS = {e.strip().lower() for e in ENV.get("PROSPECTS_EXCLUS", "").split(",") if e.strip()}


def connexion():
    url = re.sub(r"^postgresql\+\w+://", "postgresql://", ENV["DATABASE_URL"])
    return psycopg2.connect(url, cursor_factory=psycopg2.extras.RealDictCursor)


# ── Salesforce ──────────────────────────────────────────────────────────────
_SESSION = {}


def sf_session():
    if not _SESSION:
        sortie = subprocess.run(
            ["sf", "org", "display", "--target-org", ORG, "--json"],
            capture_output=True, text=True, timeout=180)
        d = json.loads(sortie.stdout or "{}")
        if d.get("status") != 0:
            raise RuntimeError(f"sf org display a echoue (org {ORG})")
        _SESSION["url"] = d["result"]["instanceUrl"]
        _SESSION["jeton"] = d["result"]["accessToken"]
    return _SESSION["url"], _SESSION["jeton"]


def rest(methode: str, chemin: str, corps=None):
    url, jeton = sf_session()
    req = urllib.request.Request(
        f"{url}/services/data/{API}/{chemin}", method=methode,
        data=json.dumps(corps).encode() if corps is not None else None,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            brut = r.read()
            return json.loads(brut) if brut else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Salesforce {methode} {chemin.split('?')[0]} : HTTP {e.code} {e.read()[:300]!r}")


def soql(requete: str):
    from urllib.parse import quote
    return rest("GET", "query?q=" + quote(requete)).get("records", [])


def echapper_soql(v: str) -> str:
    return v.replace("\\", "\\\\").replace("'", "\\'")


# ── Telegram ────────────────────────────────────────────────────────────────
def telegram(texte: str) -> bool:
    if os.environ.get("PROSPECTS_SANS_TELEGRAM"):   # essais : on affiche, on n'envoie pas
        print("[telegram non envoye]", texte)
        return True
    jeton, chat = ENV.get("TELEGRAM_BOT_TOKEN"), ENV.get("TELEGRAM_CHAT_ID")
    if not jeton or not chat:
        print("Telegram non configure : message non envoye", file=sys.stderr)
        return False
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{jeton}/sendMessage",
        data=json.dumps({"chat_id": chat, "text": texte[:4000],
                         "disable_web_page_preview": True}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read()).get("ok", False)


# ── Collecte ────────────────────────────────────────────────────────────────
REQ_SESSIONS = """
SELECT session_uuid,
       (array_agg(email_collected ORDER BY created_at DESC)
          FILTER (WHERE email_collected IS NOT NULL))[1] AS email,
       (array_agg(intent ORDER BY created_at DESC) FILTER (WHERE intent IS NOT NULL))[1] AS intent,
       (array_agg(next_action ORDER BY created_at DESC) FILTER (WHERE next_action IS NOT NULL))[1] AS next_action,
       min(created_at) AS premier, max(created_at) AS dernier, count(*) AS nb
FROM chat_logs
GROUP BY session_uuid
HAVING bool_or(email_collected IS NOT NULL) AND max(created_at) >= %s
"""


def recenser(cur):
    cur.execute(REQ_SESSIONS, (DEPUIS,))
    for s in cur.fetchall():
        email = (s["email"] or "").strip().lower()
        if not email or email in EXCLUS or email.split("@")[-1] in EXCLUS:
            continue
        cur.execute("""
            INSERT INTO prospects_site (session_uuid, email, intent, next_action,
                                        premier_tour, dernier_tour, nb_messages)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (session_uuid, email) DO UPDATE SET
              intent = EXCLUDED.intent, next_action = EXCLUDED.next_action,
              dernier_tour = EXCLUDED.dernier_tour, nb_messages = EXCLUDED.nb_messages
        """, (s["session_uuid"], email, s["intent"], s["next_action"],
              s["premier"], s["dernier"], s["nb"]))


def transcription(cur, session_uuid: str) -> tuple[str, str]:
    cur.execute("SELECT role, message, created_at FROM chat_logs WHERE session_uuid = %s "
                "ORDER BY created_at", (session_uuid,))
    tours = cur.fetchall()
    lignes, candidats = [], []
    for t in tours:
        qui = "Visiteur" if t["role"] == "user" else "Sophie"
        heure = t["created_at"].astimezone(timezone.utc).strftime("%d/%m %H:%M UTC")
        lignes.append(f"[{heure}] {qui} : {t['message']}")
        # La demande = le plus long message du visiteur, hors salutations et
        # hors message qui ne fait que donner l'email.
        if (t["role"] == "user" and "@" not in t["message"]
                and not t["message"].startswith("Describe your Salesforce need")):
            candidats.append(t["message"])
    premiere_demande = max(candidats, key=len) if candidats else ""
    texte = "\n\n".join(lignes)
    if len(texte) > 30000:
        texte = texte[:30000] + "\n\n[… tronqué]"
    return texte, premiere_demande


def lead_pour(p, premiere_demande: str) -> tuple[str, bool]:
    trouves = soql(f"SELECT Id FROM Lead WHERE Email = '{echapper_soql(p['email'])}' "
                   f"AND IsConverted = false ORDER BY CreatedDate LIMIT 1")
    if trouves:
        return trouves[0]["Id"], False
    local, domaine = p["email"].split("@", 1)
    societe = domaine if domaine not in DOMAINES_GENERIQUES else "À qualifier (site)"
    corps = {
        "LastName": local[:80], "Company": societe[:255], "Email": p["email"],
        "LeadSource": "Web", "Source_DH__c": "Concierge Sophie",
        "Tier_Vise__c": TIER.get(p["intent"], "A qualifier"),
        "Status": "Open - Not Contacted",
        "Description": (f"Email laissé au chat du site (Sophie) le "
                        f"{p['premier_tour'].strftime('%d/%m/%Y')}. "
                        f"Intention : {INTENTIONS_FR.get(p['intent'], p['intent'])}. "
                        f"Demande : {premiere_demande[:800]}"),
    }
    return rest("POST", "sobjects/Lead", corps)["id"], True


def synchroniser(cur, p):
    texte, premiere_demande = transcription(cur, p["session_uuid"])
    lead_id, cree = (p["sf_lead_id"], p["sf_lead_cree"]) if p["sf_lead_id"] else lead_pour(p, premiere_demande)
    sujet = f"Échange avec Sophie (site) — {p['premier_tour'].strftime('%d/%m/%Y')}"
    if p["sf_task_id"]:
        rest("PATCH", f"sobjects/Task/{p['sf_task_id']}", {"Description": texte})
        task_id = p["sf_task_id"]
    else:
        task_id = rest("POST", "sobjects/Task", {
            "WhoId": lead_id, "Subject": sujet, "Status": "Completed",
            "Priority": "High" if p["intent"] == "enterprise" else "Normal",
            "ActivityDate": p["premier_tour"].strftime("%Y-%m-%d"),
            "Description": texte,
        })["id"]
    cur.execute("""UPDATE prospects_site SET sf_lead_id = %s, sf_lead_cree = %s, sf_task_id = %s,
                   synchronise_le = now(), tours_synchronises = nb_messages, erreur = NULL
                   WHERE id = %s""", (lead_id, cree, task_id, p["id"]))


def urgence(p) -> bool:
    return p["intent"] == "enterprise" or p["next_action"] == "book_call"


def sync():
    con = connexion()
    con.autocommit = True
    cur = con.cursor()
    recenser(cur)
    cur.execute("""SELECT * FROM prospects_site
                   WHERE synchronise_le IS NULL OR tours_synchronises < nb_messages
                   ORDER BY dernier_tour""")
    a_faire = cur.fetchall()
    ok = ko = 0
    for p in a_faire:
        try:
            synchroniser(cur, p)
            ok += 1
        except Exception as e:  # une erreur sur un prospect n'arrete pas les autres
            ko += 1
            cur.execute("UPDATE prospects_site SET erreur = %s WHERE id = %s", (str(e)[:1000], p["id"]))
    # Urgences : une seule alerte par prospect, et jamais pour une conversation ancienne.
    cur.execute("""SELECT * FROM prospects_site WHERE urgence_envoyee_le IS NULL
                   AND (intent = 'enterprise' OR next_action = 'book_call')
                   AND dernier_tour > now() - interval '1 day'""")
    for p in cur.fetchall():
        _, demande = transcription(cur, p["session_uuid"])
        motif = "demande Enterprise" if p["intent"] == "enterprise" else "rendez-vous demandé"
        lien = ""
        if p["sf_lead_id"]:
            lien = f"\nSalesforce : {sf_session()[0]}/lightning/r/Lead/{p['sf_lead_id']}/view"
        if telegram(f"🔔 Prospect du site — {motif}\n{p['email']}\n« {demande[:300]} »{lien}"):
            cur.execute("UPDATE prospects_site SET urgence_envoyee_le = now() WHERE id = %s", (p["id"],))
    print(json.dumps({"synchronises": ok, "erreurs": ko}))


def etat(depuis: datetime) -> dict:
    con = connexion()
    cur = con.cursor()
    cur.execute("""SELECT count(DISTINCT session_uuid) AS conversations,
                          count(*) FILTER (WHERE role = 'user') AS messages,
                          coalesce(sum(cost_usd), 0) AS cout_micro
                   FROM chat_logs WHERE created_at >= %s""", (depuis,))
    chat = cur.fetchone()
    cur.execute("""SELECT * FROM prospects_site WHERE cree_le >= %s OR dernier_tour >= %s
                   ORDER BY dernier_tour DESC""", (depuis, depuis))
    prospects = cur.fetchall()
    cur.execute("SELECT count(*) AS n FROM prospects_site WHERE erreur IS NOT NULL")
    erreurs = cur.fetchone()["n"]
    intentions = {}
    for p in prospects:
        cle = INTENTIONS_FR.get(p["intent"], p["intent"])
        intentions[cle] = intentions.get(cle, 0) + 1
    lignes = []
    for p in prospects:
        _, demande = transcription(cur, p["session_uuid"])
        lignes.append({"email": p["email"], "intention": INTENTIONS_FR.get(p["intent"], p["intent"]),
                       "demande": demande[:200], "dernier_tour": p["dernier_tour"].isoformat(),
                       "nouveau_lead": p["sf_lead_cree"], "sf_lead_id": p["sf_lead_id"],
                       "urgence": urgence(p), "erreur": p["erreur"]})
    return {"depuis": depuis.isoformat(), "conversations": chat["conversations"],
            "messages_visiteurs": chat["messages"], "cout_usd": round(chat["cout_micro"] / 1e6, 2),
            "emails": len(prospects), "nouveaux_leads": sum(1 for p in prospects if p["sf_lead_cree"]),
            "intentions": intentions, "erreurs_synchro": erreurs, "prospects": lignes}


def recap():
    depuis = datetime.now(timezone.utc) - timedelta(days=1)
    e = etat(depuis)
    if e["conversations"] == 0 and e["emails"] == 0:
        texte = "Prospects du site — dernières 24 h : aucune conversation."
    else:
        intents = ", ".join(f"{k} {v}" for k, v in sorted(e["intentions"].items(), key=lambda x: -x[1])) or "—"
        texte = (f"Prospects du site — dernières 24 h\n"
                 f"{e['conversations']} conversations avec Sophie, {e['messages_visiteurs']} messages de visiteurs\n"
                 f"{e['emails']} emails laissés, dont {e['nouveaux_leads']} nouveaux leads Salesforce\n"
                 f"Intentions : {intents}\n"
                 f"Coût du chat : {e['cout_usd']} $")
        if e["erreurs_synchro"]:
            texte += f"\n⚠️ {e['erreurs_synchro']} prospect(s) non synchronisé(s) avec Salesforce"
        for p in e["prospects"][:8]:
            texte += f"\n• {p['email']} ({p['intention']}) : {p['demande'][:90]}"
        if len(e["prospects"]) > 8:
            texte += f"\n… et {len(e['prospects']) - 8} autres"
        texte += f"\n\nDétail : {CONSOLE_URL}"
    print(texte)
    telegram(texte)


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "sync"
    if action == "sync":
        sync()
    elif action == "recap":
        recap()
    elif action == "etat":
        heures = int(sys.argv[2]) if len(sys.argv) > 2 else 24
        print(json.dumps(etat(datetime.now(timezone.utc) - timedelta(hours=heures)),
                         ensure_ascii=False, indent=1, default=str))
    else:
        sys.exit("usage : prospects_site.py sync|recap|etat [heures]")
