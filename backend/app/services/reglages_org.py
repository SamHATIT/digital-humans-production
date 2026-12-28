"""28/12/2026 — réglages de l'org que le BUILD fait lui-même, avant d'y activer quoi que ce soit.

BUILD 205 : la tâche « terminée » laissait l'org à l'heure de Los Angeles (alertes de 7 h envoyées à 16 h), les erreurs
d'automatisation sans destinataire et le groupe des administrateurs vide. Règles (Sam, 28/12, 18 h 46) :

1. Fuseau : celui de la conception, sinon celui de l'administrateur connecté. **Avant** les automatisations : une automatisation
   planifiée garde l'heure du jour de son activation.
2. Erreurs d'automatisation et d'Apex : envoyées à l'adresse fournie par le client. Il la changera dans Salesforce s'il le veut.
3. Un groupe créé par le BUILD et resté vide reçoit l'administrateur connecté.

Une org déjà en service (projet « existing ») n'est jamais modifiée : l'écart est dit, à faire par le client.
"""
import re
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape
from zoneinfo import available_timezones

NS = 'xmlns="http://soap.sforce.com/2006/04/metadata"'
FAIT, DEJA, A_FAIRE, ECHEC = "fait", "deja_fait", "a_faire_par_le_client", "echec"


def fuseau_prevu(taches: List[Dict[str, Any]]) -> Optional[str]:
    """Le fuseau nommé par la conception. Aucun, ou plusieurs différents : None, on ne devine pas."""
    connus = {z for z in available_timezones() if "/" in z}
    vus = {m for t in taches or [] for m in re.findall(r"\b[A-Z][A-Za-z]+/[A-Z][A-Za-z_]+(?:/[A-Z][A-Za-z_]+)?\b", str(t.get("description") or ""))}
    trouves = vus & connus
    return trouves.pop() if len(trouves) == 1 else None


def fichiers_alertes(email: str) -> Dict[str, str]:
    """Adresse des erreurs Apex, et les flows réglés pour l'utiliser aussi."""
    tete = '<?xml version="1.0" encoding="UTF-8"?>\n'
    return {
        "force-app/main/default/apexEmailNotifications/apexEmailNotifications.notifications-meta.xml":
            f"{tete}<ApexEmailNotifications {NS}>\n    <apexEmailNotification>\n        <email>{escape(email)}</email>\n"
            "    </apexEmailNotification>\n</ApexEmailNotifications>\n",
        "force-app/main/default/settings/Flow.settings-meta.xml":
            f"{tete}<FlowSettings {NS}>\n    <enableFlowUseApexExceptionEmail>true</enableFlowUseApexExceptionEmail>\n</FlowSettings>\n",
    }


def _note(reglage: str, statut: str, detail: str) -> Dict[str, str]:
    return {"reglage": reglage, "statut": statut, "detail": detail}


async def regler(sfdx, deployer, prevu: Optional[str], email: Optional[str], org_en_service: bool) -> List[Dict[str, str]]:
    """Fuseau puis alertes. `deployer(fichiers)` rend un résultat de déploiement. L'accès à l'org est déjà ouvert."""
    notes = []
    org = await sfdx.requete("SELECT Id, TimeZoneSidKey FROM Organization")
    if not org["success"] or not org["records"]:
        return [_note("fuseau", ECHEC, f"org illisible : {org['error']}")]
    org = org["records"][0]
    admin = await administrateur(sfdx)
    voulu = prevu or (admin or {}).get("TimeZoneSidKey")
    if not voulu:
        notes.append(_note("fuseau", ECHEC, "ni fuseau dans la conception, ni administrateur connecté lisible"))
    elif org["TimeZoneSidKey"] == voulu:
        notes.append(_note("fuseau", DEJA, voulu))
    elif org_en_service:
        notes.append(_note("fuseau", A_FAIRE, f"org à l'heure de {org['TimeZoneSidKey']}, conception à celle de {voulu}"))
    else:
        r = await sfdx.modifier("Organization", org["Id"], {"TimeZoneSidKey": voulu})
        notes.append(_note("fuseau", FAIT if r["success"] else ECHEC, voulu if r["success"] else str(r["error"])))

    if org_en_service:
        notes.append(_note("alertes_erreurs", A_FAIRE, "vérifier qui reçoit les erreurs d'automatisation"))
    elif not email:
        notes.append(_note("alertes_erreurs", ECHEC, "aucune adresse fournie par le client"))
    else:
        r = await deployer(fichiers_alertes(email))
        notes.append(_note("alertes_erreurs", FAIT if r.get("success") else ECHEC,
                           "adresse du client" if r.get("success") else str(r.get("error"))[:400]))
    return notes


async def administrateur(sfdx) -> Optional[Dict[str, Any]]:
    qui = (await sfdx.check_connection()).get("username")
    if not qui:
        return None
    lu = await sfdx.requete("SELECT Id, TimeZoneSidKey FROM User WHERE Username = '" + str(qui).replace("'", "\\'") + "'")
    return lu["records"][0] if lu["success"] and lu["records"] else None


async def peupler_groupes(sfdx, noms: List[str]) -> List[Dict[str, str]]:
    """Groupes livrés par ce BUILD : celui qui n'a personne reçoit l'administrateur connecté."""
    noms = [n for n in noms if re.fullmatch(r"\w+", n)]
    if not noms:
        return []
    liste = ", ".join(f"'{n}'" for n in noms)
    groupes = await sfdx.requete(f"SELECT Id, DeveloperName FROM Group WHERE Type = 'Regular' AND DeveloperName IN ({liste})")
    membres = await sfdx.requete(f"SELECT GroupId FROM GroupMember WHERE Group.DeveloperName IN ({liste})")
    if not groupes["success"] or not membres["success"]:
        return [_note("groupes", ECHEC, f"groupes illisibles : {groupes['error'] or membres['error']}")]
    peuples = {m["GroupId"] for m in membres["records"]}
    vides = [g for g in groupes["records"] if g["Id"] not in peuples]
    admin = await administrateur(sfdx) if vides else None
    notes = []
    for g in vides:
        r = await sfdx.creer("GroupMember", {"GroupId": g["Id"], "UserOrGroupId": admin["Id"]}) if admin else {
            "success": False, "error": "administrateur connecté illisible"}
        notes.append(_note(f"groupe {g['DeveloperName']}", FAIT if r["success"] else ECHEC,
                           "administrateur connecté ajouté" if r["success"] else str(r["error"])))
    return notes
