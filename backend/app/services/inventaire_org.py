"""29/12/2026 — ce qui a déjà été construit dans l'org du client.

Exécution 206, org qui porte déjà une application complète : l'état des lieux ne lisait que le nom des objets personnalisés et les
champs de cinq objets standard. Ni automatisation, ni code, ni règle, ni droit ; et la conception ne recevait rien de tout cela.

Lecture seule, par requêtes. Une lecture en échec est notée, jamais confondue avec « rien ». Ce qui vient de Salesforce ou d'un
paquet installé est écarté : on décrit ce que le client a ajouté.
"""
from __future__ import annotations

import re
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

#: rubrique → (requête, API d'outillage)
REQUETES: Dict[str, Tuple[str, bool]] = {
    "objets": ("SELECT QualifiedApiName, Label, InternalSharingModel, NamespacePrefix FROM EntityDefinition "
               "WHERE QualifiedApiName LIKE '%__c' AND IsCustomizable = true", False),
    "automatisations": ("SELECT ApiName, Label, ProcessType, TriggerType, TriggerObjectOrEvent.QualifiedApiName, IsActive "
                        "FROM FlowDefinitionView WHERE NamespacePrefix = null AND ManageableState = 'unmanaged'", False),
    "declencheurs": ("SELECT Name, TableEnumOrId, Status FROM ApexTrigger WHERE NamespacePrefix = null", False),
    "classes_apex": ("SELECT Name FROM ApexClass WHERE NamespacePrefix = null", False),
    "regles_validation": ("SELECT ValidationName, EntityDefinition.QualifiedApiName, Active, ErrorMessage FROM ValidationRule "
                          "WHERE NamespacePrefix = null", True),
    "ensembles_autorisations": ("SELECT Name, Label FROM PermissionSet WHERE IsOwnedByProfile = false AND NamespacePrefix = null "
                                "AND Type = 'Regular'", False),
    "applications": ("SELECT DeveloperName, Label FROM AppDefinition WHERE NamespacePrefix = null", False),
    "pages": ("SELECT DeveloperName, Type, EntityDefinition.QualifiedApiName FROM FlexiPage WHERE NamespacePrefix = null", True),
    "composants_lwc": ("SELECT DeveloperName FROM LightningComponentBundle WHERE NamespacePrefix = null", True),
    "rapports": ("SELECT DeveloperName, FolderName FROM Report WHERE NamespacePrefix = null", False),
    "groupes": ("SELECT DeveloperName, Type FROM Group WHERE Type IN ('Regular', 'Queue') AND DeveloperName != null", False),
    "notifications": ("SELECT DeveloperName FROM CustomNotificationType WHERE NamespacePrefix = null", True),
    "identifiants_nommes": ("SELECT DeveloperName FROM NamedCredential WHERE NamespacePrefix = null", False),
    "partage_standard": ("SELECT DefaultAccountAccess, DefaultContactAccess, DefaultOpportunityAccess, DefaultCaseAccess, "
                         "DefaultLeadAccess, TimeZoneSidKey FROM Organization", False),
}
STANDARDS = ("Account", "Contact", "Lead", "Opportunity", "Case", "User")
OBJETS_PAR_REQUETE, MAX_TEXTE = 15, 45_000
#: Livré par Salesforce dans toute org neuve, sans préfixe pour le reconnaître.
_LIVRE = re.compile(r"sfdcSES|^flow_screen_prebuilt|^flow_orchestration_|^Experience_Profile_Manager$|^enablement_|^MC_0Z|_UtilityBar$|^sfdc", re.I)
_NOM = re.compile(r"^[A-Za-z]\w*__c$")

Lire = Callable[[str, bool], Awaitable[Tuple[Optional[List[dict]], Optional[str]]]]


def _requete_champs(objets: List[str]) -> str:
    noms = ", ".join(f"'{o}'" for o in objets)
    return ("SELECT QualifiedApiName, DataType, Label, EntityDefinition.QualifiedApiName FROM FieldDefinition "
            f"WHERE EntityDefinition.QualifiedApiName IN ({noms}) AND QualifiedApiName LIKE '%__c'")


def _objet(ligne: dict, cle: str = "EntityDefinition") -> Optional[str]:
    v = ligne.get(cle)
    return v.get("QualifiedApiName") if isinstance(v, dict) else None


def _nom(ligne: dict) -> str:
    return str(ligne.get("ApiName") or ligne.get("DeveloperName") or ligne.get("Name") or ligne.get("ValidationName") or "")


async def lire(executer: Lire) -> Dict[str, Any]:
    """L'inventaire ; `non_lu` nomme les rubriques en échec avec leur cause."""
    brut: Dict[str, List[dict]] = {}
    non_lu: Dict[str, str] = {}
    for rubrique, (soql, outillage) in REQUETES.items():
        lignes, cause = await executer(soql, outillage)
        if lignes is None:
            non_lu[rubrique] = cause or "sans cause"
        else:
            brut[rubrique] = [x for x in lignes if isinstance(x, dict) and not _LIVRE.search(_nom(x))]
    objets = [x for x in brut.get("objets", []) if _NOM.match(str(x.get("QualifiedApiName"))) and not x.get("NamespacePrefix")]
    noms = [x["QualifiedApiName"] for x in objets] + list(STANDARDS)
    champs: Dict[str, List[dict]] = {}
    for i in range(0, len(noms), OBJETS_PAR_REQUETE):
        lignes, cause = await executer(_requete_champs(noms[i:i + OBJETS_PAR_REQUETE]), False)
        if lignes is None:
            non_lu["champs"] = cause or "sans cause"
            continue
        for x in lignes:
            if _NOM.match(str(x.get("QualifiedApiName"))) and _objet(x):  # `_` est un joker de LIKE : « Sic » passait
                champs.setdefault(_objet(x), []).append({"api_name": x["QualifiedApiName"], "type": x.get("DataType"), "label": x.get("Label")})
    inv = {
        "objets": [{"api_name": x["QualifiedApiName"], "label": x.get("Label"), "partage": x.get("InternalSharingModel"),
                    "champs": champs.get(x["QualifiedApiName"], [])} for x in objets],
        "champs_ajoutes_aux_objets_standard": {o: champs[o] for o in STANDARDS if champs.get(o)},
        "automatisations": [{"api_name": x.get("ApiName"), "label": x.get("Label"), "declenchement": x.get("TriggerType") or x.get("ProcessType"),
                             "objet": _objet(x, "TriggerObjectOrEvent"), "active": bool(x.get("IsActive"))} for x in brut.get("automatisations", [])],
        "declencheurs": [{"api_name": x.get("Name"), "objet": x.get("TableEnumOrId"), "actif": x.get("Status") == "Active"}
                         for x in brut.get("declencheurs", [])],
        "regles_validation": [{"api_name": x.get("ValidationName"), "objet": _objet(x), "active": bool(x.get("Active")),
                               "message": x.get("ErrorMessage")} for x in brut.get("regles_validation", [])],
        "pages": [{"api_name": x.get("DeveloperName"), "type": x.get("Type"), "objet": _objet(x)} for x in brut.get("pages", [])],
        "partage_standard": {k: v for x in brut.get("partage_standard", [])[:1] for k, v in x.items() if k != "attributes" and v},
        "non_lu": non_lu,
    }
    for r in ("classes_apex", "ensembles_autorisations", "applications", "composants_lwc", "rapports", "groupes", "notifications",
              "identifiants_nommes"):
        inv[r] = [_nom(x) for x in brut.get(r, [])]
    return inv


_HORS_PRODUCTION = re.compile(r"developer edition|trial|playground|scratch|partner developer", re.I)


def hors_production(organisation: Optional[Dict[str, Any]]) -> Optional[str]:
    """Pourquoi cette org ne peut pas servir à l'exploitation (« developer », « sandbox »), sinon None. 206 : une Developer
    Edition a été traitée comme l'org de production du client, sans que rien ne le dise."""
    o = organisation or {}
    if _HORS_PRODUCTION.search(str(o.get("edition") or "")):
        return "developer"
    return "sandbox" if (o.get("sandbox") is True or o.get("isSandbox") is True) else None


AVERTISSEMENTS = {
    "developer": {"fr": "Cette org est une {edition}, réservée au développement et aux essais : peu de licences, très peu de stockage, pas de sandbox. "
                        "Elle convient pour préparer et essayer la solution, pas pour l'exploiter. L'org de production reste à préciser.",
                  "en": "This org is a {edition}, meant for development and trials: few licences, very little storage, no sandbox. "
                        "It is suitable to prepare and try the solution, not to run it. The production org remains to be specified."},
    "sandbox": {"fr": "Cette org est une sandbox. L'analyse décrit donc une copie, qui peut différer de votre production.",
                "en": "This org is a sandbox. The analysis therefore describes a copy, which may differ from your production."}}


def avertissement(organisation: Optional[Dict[str, Any]], langue: str = "fr") -> Optional[str]:
    cas = hors_production(organisation)
    return AVERTISSEMENTS[cas]["fr" if langue == "fr" else "en"].format(edition=organisation.get("edition")) if cas else None


CONSTRUIT = ("objets", "automatisations", "declencheurs", "classes_apex", "regles_validation")
#: Champs d'exemple présents dans toute Developer Edition neuve (constatés le 29/12) : dits, mais ils ne prouvent rien.
CHAMPS_D_EXEMPLE = {
    "Account": {"CustomerPriority__c", "SLA__c", "Active__c", "NumberofLocations__c", "UpsellOpportunity__c", "SLASerialNumber__c", "SLAExpirationDate__c"},
    "Contact": {"Level__c", "Languages__c"},
    "Lead": {"SICCode__c", "ProductInterest__c", "Primary__c", "CurrentGenerators__c", "NumberofLocations__c"},
    "Opportunity": {"DeliveryInstallationStatus__c", "TrackingNumber__c", "OrderNumber__c", "CurrentGenerators__c", "MainCompetitors__c"},
    "Case": {"EngineeringReqNumber__c", "SLAViolation__c", "Product__c", "PotentialLiability__c"}}


def deja_construite(inv: Optional[Dict[str, Any]]) -> bool:
    """L'org porte-t-elle du travail du client ? (une org neuve n'a rien de tout cela)"""
    if not inv:
        return False
    ajoutes = inv.get("champs_ajoutes_aux_objets_standard") or {}
    return any(inv.get(r) for r in CONSTRUIT) or any(
        c["api_name"] not in CHAMPS_D_EXEMPLE.get(o, ()) for o, champs in ajoutes.items() for c in champs)


def ajouter_valeurs(inv: Dict[str, Any], champs_decrits: Dict[str, List[dict]]) -> None:
    """Valeurs des listes partagées des objets standard (Account.Type…), lues par `sobject describe`."""
    suivies = {"Type", "Status", "StageName", "LeadSource", "Industry"}
    inv["valeurs_de_listes"] = {
        f"{objet}.{c['name']}": c["valeurs"] for objet, champs in champs_decrits.items() for c in champs
        if c.get("valeurs") and (c["name"] in suivies or str(c["name"]).endswith("__c"))}
    for champs in champs_decrits.values():
        for c in champs:
            c.pop("valeurs", None)  # dites une fois, dans l'inventaire


def texte(inv: Dict[str, Any]) -> str:
    """L'inventaire pour un prompt : une ligne par composant, borné, la coupure dite."""
    from app.services import entree_bornee
    lignes: List[str] = []
    for o in inv.get("objets") or []:
        champs = ", ".join(f"{c['api_name']} [{c['type']}]" for c in o["champs"])
        lignes.append(f"- Object {o['api_name']} « {o['label']} » (sharing: {o['partage']}): {champs or 'fields not read'}")
    for o, champs in (inv.get("champs_ajoutes_aux_objets_standard") or {}).items():
        lignes.append(f"- Custom fields on {o}: " + ", ".join(f"{c['api_name']} [{c['type']}]" for c in champs))
    for f in inv.get("automatisations") or []:
        lignes.append(f"- Flow {f['api_name']} « {f['label']} »: {f['declenchement']} on {f['objet'] or '-'}, {'active' if f['active'] else 'INACTIVE'}")
    for t in inv.get("declencheurs") or []:
        lignes.append(f"- Apex trigger {t['api_name']} on {t['objet']}, {'active' if t['actif'] else 'INACTIVE'}")
    for v in inv.get("regles_validation") or []:
        lignes.append(f"- Validation rule {v['objet']}.{v['api_name']}{'' if v['active'] else ' (INACTIVE)'}: « {v['message']} »")
    for p in inv.get("pages") or []:
        lignes.append(f"- Lightning page {p['api_name']} ({p['type']}{', ' + p['objet'] if p.get('objet') else ''})")
    for cle, libelle in (("classes_apex", "Apex classes"), ("composants_lwc", "LWC"), ("ensembles_autorisations", "Permission sets"),
                         ("applications", "Lightning apps"), ("groupes", "Public groups and queues"), ("rapports", "Reports"),
                         ("notifications", "Notification types"), ("identifiants_nommes", "Named credentials")):
        if inv.get(cle):
            lignes.append(f"- {libelle}: {', '.join(inv[cle])}")
    for champ, valeurs in (inv.get("valeurs_de_listes") or {}).items():
        lignes.append(f"- Picklist {champ}: {', '.join(valeurs)}")
    if inv.get("partage_standard"):
        lignes.append("- Org settings: " + ", ".join(f"{k}={v}" for k, v in inv["partage_standard"].items()))
    for r, cause in (inv.get("non_lu") or {}).items():
        lignes.append(f"- NOT READ: {r} ({cause}). Say so; never conclude that there is none.")
    return entree_bornee.borner("\n".join(lignes), MAX_TEXTE, "inventory of the existing org")


def section_conception(as_is: Any) -> str:
    """Ce que la conception doit savoir de l'existant ; vide pour une org neuve."""
    inv = (as_is or {}).get("inventaire") if isinstance(as_is, dict) else None
    org = ((as_is or {}).get("organization") or {}) if isinstance(as_is, dict) else {}
    org = org if inv else {}  # sans lecture de l'org, « organization » vient du modèle
    limite = avertissement(org, "en")
    identite = (f"\n## CONNECTED ORG (read from the org)\nEdition: {org['edition']}; sandbox: {org.get('sandbox')}. Do not write that the edition is unknown.\n"
                + (f"{limite} Say it in `technical_considerations` and in the risks; never present this org as the client's production.\n" if limite else "")
                + "---\n") if org.get("edition") else ""
    if not deja_construite(inv) and not (inv or {}).get("non_lu"):
        return identite
    return (identite + "\n## EXISTING ORG OF THE CLIENT (read from the org, exact names)\n" + texte(inv) + "\n\n"
            "This org is in use. Rules:\n"
            "- PRESERVE everything above. Never rename, retype, redefine, deactivate or delete an existing component unless the brief asks.\n"
            "- REUSE an existing component when it truly serves a need, and say so in its `purpose` (\"existing, reused\" or \"existing, extended\"). "
            "Do not force a reuse: an application built for another activity stays separate.\n"
            "- A new component never takes a name already used above.\n"
            "- Shared settings belong to every application of the org: standard picklist values (add, never replace), organization-wide defaults, "
            "record pages and automations of standard objects, time zone. If your design needs a change there, record it as an architecture "
            "decision that names the existing components affected.\n"
            "- Put in `technical_considerations` one entry with topic \"Existing org\": what was found, what is reused, what is left untouched, "
            "and which risks of conflict remain.\n---\n")
