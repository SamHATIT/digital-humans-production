"""Mission F2 (05/12/2026) — un calcul de couverture qui dit vrai.

Constats de l'exécution 196 (rapports 1218 et 1223, 73 % puis 74,8 % ; recalcul à la main 97 %) :
objets cherchés dans `data_model` seulement, métadonnées Agentforce décrites dans
`automation_design` déclarées manquantes, automatisations comparées mot à mot (phrase d'Olivia
contre nom de flow → 0 %), fusion AD-06 lue comme deux manques.

Ce module remplace la comparaison par une comparaison TYPÉE et déterministe :

- **F2.2 inventaire** : chaque élément de la conception reçoit un type officiel déduit de la
  section où Marcus l'a écrit (`flows` → Flow, `prompt_templates` → GenAiPromptTemplate, sujets
  de l'agent → GenAiPlugin, `custom_objects` → CustomObject…) ; un `metadata_type` explicite
  l'emporte. Fusions et renommages : champ `remplace` des décisions d'architecture
  (`{"ancien": "nouveau"}`), à défaut la lecture du texte des décisions (registre F1.4). Les
  objets standard cités sans modification sont listés à part.
- **F2.3 besoins** : `sf_needs` d'Olivia (`{"type": <type officiel>, "name": ...}`). Pour les
  cas d'usage d'avant F2 (sans `sf_needs`), le type est DÉDUIT de `sf_objects` / `sf_automation`
  par le référentiel ; l'origine est dite (`deduit`).
- **F2.4 comparaison** : type à type, nom à nom, après normalisation sur le référentiel. Une
  fusion déclarée vaut correspondance. Un nom absent du référentiel est une ERREUR signalée,
  jamais un manque. Même entrée → même score.
- **F2.5 citations** : :func:`verifier_reponse_modele`. Le modèle ne peut qu'enlever un écart en
  citant un passage retrouvé TEL QUEL dans la conception (vérifié ici) ; il ne peut ni ajouter
  d'écart, ni changer une priorité, ni noter.

Priorité d'un écart = la plus haute priorité des exigences d'origine (MUST → high).
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from app.services import referentiel_sf
from app.services.rapprochement_objets import _mots_bruts, _singulier, est_metadonnee, rapprocher

# ── Inventaire : section de Marcus → type officiel ──────────────────────────
#: (chemin dans la conception, type officiel). None = `metadata_type` obligatoire dans l'élément.
SECTIONS: Tuple[Tuple[Tuple[str, ...], Optional[str]], ...] = (
    (("data_model", "standard_objects"), "CustomObject"),
    (("data_model", "custom_objects"), "CustomObject"),
    (("data_model", "global_value_sets"), "GlobalValueSet"),
    (("data_model", "platform_metadata_components"), None),
    (("automation_design", "flows"), "Flow"),
    (("automation_design", "apex_triggers"), "ApexTrigger"),
    (("automation_design", "apex_classes"), "ApexClass"),
    (("automation_design", "scheduled_jobs"), "ApexClass"),
    (("automation_design", "platform_events"), "CustomObject"),
    (("automation_design", "validation_rules"), "ValidationRule"),
    (("automation_design", "custom_permissions"), "CustomPermission"),
    (("automation_design", "custom_notification_types"), "CustomNotificationType"),
    (("automation_design", "email_services_addresses"), "EmailServicesFunction"),
    (("automation_design", "entitlement_configuration", "milestone_types"), "MilestoneType"),
    (("automation_design", "entitlement_configuration", "entitlement_processes"), "EntitlementProcess"),
    (("automation_design", "agentforce_design", "agent"), "GenAiPlannerBundle"),
    (("automation_design", "agentforce_design", "agent", "topics"), "GenAiPlugin"),
    (("automation_design", "agentforce_design", "prompt_templates"), "GenAiPromptTemplate"),
    (("automation_design", "agentforce_design", "testing"), "AiEvaluationDefinition"),
    (("automation_design", "agentforce_metadata", "gen_ai_prompt_templates"), "GenAiPromptTemplate"),
    (("automation_design", "agentforce_metadata", "gen_ai_functions"), "GenAiFunction"),
    (("automation_design", "agentforce_metadata", "gen_ai_plugins"), "GenAiPlugin"),
    (("automation_design", "agentforce_metadata", "gen_ai_planner_bundle"), "GenAiPlannerBundle"),
    (("automation_design", "agentforce_metadata", "ai_authoring_bundle"), "AiAuthoringBundle"),
    (("automation_design", "agentforce_metadata", "ai_evaluation_definition"), "AiEvaluationDefinition"),
    # Correctifs Arvelle (14/12/2026), point 2 : formes rendues par Marcus sur la 199, jamais lues.
    (("automation_design", "prompt_templates"), "GenAiPromptTemplate"),
    (("automation_design", "agentforce_agents"), "GenAiPlannerBundle"),
    (("security_model", "profiles"), "Profile"),
    (("security_model", "permission_sets"), "PermissionSet"),
    (("security_model", "permission_set_groups"), "PermissionSetGroup"),
    (("security_model", "custom_permissions"), "CustomPermission"),
    (("security_model", "public_groups"), "Group"),
    (("security_model", "role_hierarchy"), "Role"),
    (("security_model", "sharing_rules"), "SharingRules"),
    (("queues",), "Queue"),
    (("reporting", "reports"), "Report"),
    (("reporting", "dashboards"), "Dashboard"),
    (("reporting", "custom_report_types"), "ReportType"),
    (("reporting", "list_views"), "ListView"),
    (("reporting", "report_folders"), "ReportFolder"),
    (("ui_components", "lightning_apps"), "CustomApplication"),
    (("ui_components", "lightning_pages"), "FlexiPage"),
    (("ui_components", "lwc_components"), "LightningComponentBundle"),
    (("ui_components", "quick_actions"), "QuickAction"),
)
#: Enfants d'un objet (standard ou personnalisé) : clé → type.
ENFANTS_OBJET = {"validation_rules": "ValidationRule", "record_types": "RecordType",
                 "custom_fields": "CustomField", "fields": "CustomField"}
#: Objets dont les enregistrements sont produits par un type de métadonnée de la conception
#: (Salesforce : une hiérarchie de rôles crée des UserRole, une file des QueueSobject…).
PRODUIT_PAR = {"UserRole": "Role", "QueueSobject": "Queue", "GroupMember": "Group",
               "EmailServicesAddress": "EmailServicesFunction"}
#: Champ d'un élément qui désigne un autre élément, et son type.
REFERENCES_TYPEES = {"handler_class": "ApexClass", "named_credential": "NamedCredential"}
#: Clés qui désignent un objet utilisé par un élément (référence structurelle).
CLES_OBJET = frozenset({"object", "sobject", "primary_object", "secondary_object", "target_object",
                        "parent_object", "from", "to", "objects"})
CLES_NOM = ("api_name", "developer_name", "name", "rule_name", "role")
#: Sections dont le contenu est textuel : jamais inventoriées (pas d'élément déployable).
SECTIONS_TEXTE = frozenset({"artifact_id", "title", "technical_considerations", "risks", "uc_traceability"})
#: Correctifs Arvelle, point 2 : sections dont les éléments ne sont pas des métadonnées, mais qui en
#: DÉSIGNENT (clés de REFERENCES_TYPEES : `named_credential` d'un point d'intégration).
SECTIONS_REFERENCES = (("integration_points",),)
#: Sous-sections textuelles (principes, OWD, protection des données) : lues pour les mentions typées
#: seulement (ci-dessous), jamais comptées comme sections non inventoriées.
SOUS_SECTIONS_TEXTE = frozenset({("automation_design", "principes"), ("automation_design", "principles"),
                                 ("security_model", "principles"), ("security_model", "principes"),
                                 ("security_model", "owd"), ("security_model", "data_protection")})

#: Correctifs Arvelle, point 2 : un élément DÉCRIT dans le texte de la conception (« Règle de
#: validation SIRET… », « Matching Rule et Duplicate Rule », « External Credential Sage_OAuth »)
#: couvre un besoin de TYPE SEUL (« une ValidationRule »), jamais un besoin nommé. Libellés par type,
#: comparés sans casse, en mot entier. Une mention niée (« pas de », « aucune », « sans », « no »,
#: « without ») dans les quatre mots qui précèdent ne compte pas.
LIBELLES_MENTION = {
    "ValidationRule": ("validation rule", "règle de validation", "règles de validation"),
    "MatchingRule": ("matching rule",),
    "DuplicateRule": ("duplicate rule", "règle de doublon", "règles de doublon"),
    "NamedCredential": ("named credential",),
    "ExternalCredential": ("external credential",),
    "EmbeddedServiceConfig": ("embedded service",),
    "MessagingChannel": ("messaging channel", "messaging sms", "messaging for in-app and web"),
    "GenAiPromptTemplate": ("prompt template",),
    # Essai 205 (24/12/2026) : vues nommées dans la traçabilité (« All_Pieces, Plinths (List Views) »).
    "ListView": ("list view", "list views", "vue de liste", "vues de liste"),
}
_NEGATION = re.compile(r"\b(?:pas|aucune?|sans|ni|no|not|without|never|jamais)\b", re.I)
#: Correctifs Arvelle, point 2 : préfixes de convention de nommage par type (une file
#: « File_Conseillers_Litiges » est la file « Conseillers_Litiges »). Comparaison sans casse.
PREFIXES_CONVENTION = {
    "Queue": ("file_", "queue_", "q_"), "Report": ("rpt_", "rapport_"), "Dashboard": ("db_", "dsh_"),
    "Group": ("grp_",), "PermissionSet": ("ps_",), "PermissionSetGroup": ("psg_",),
}

TYPES_INVENTAIRE = frozenset(t for _, t in SECTIONS if t) | frozenset(REFERENCES_TYPEES.values())
TYPES_UI = frozenset({"LightningComponentBundle", "FlexiPage", "CustomApplication", "QuickAction",
                      "AuraDefinitionBundle", "Layout", "CustomTab"})
TYPES_SECURITE = frozenset({"Profile", "PermissionSet", "PermissionSetGroup", "CustomPermission",
                            "Role", "Group", "SharingRules", "SharingCriteriaRule"})
TYPES_RAPPORTS = frozenset({"Report", "Dashboard", "ReportType", "ListView", "ReportFolder", "DashboardFolder"})

#: Objets de plateforme présents dans toute org, jamais un manque (repris du calcul d'avant F2,
#: reprise D2), moins les types que la conception construit (Report, Dashboard, ListView, Queue,
#: NamedCredential, MilestoneType : ceux-là deviennent des besoins typés).
OBJETS_PLATEFORME = frozenset({
    "user", "group", "queuesobject", "emailtemplate", "attachment", "businesshours",
    "processinstance", "processinstanceworkitem", "pendingservicerouting", "agentwork",
    "servicechannel", "externalserviceregistration", "datacategoryselection", "personaccount",
    "individual", "slaprocess", "milestone",
})

#: Phrases d'automatisation d'Olivia (avant F2) → type officiel. Ordre : la plus longue d'abord.
PHRASES_AUTOMATISATION = (
    ("record-triggered flow", "Flow"), ("record triggered flow", "Flow"), ("screen flow", "Flow"),
    ("autolaunched flow", "Flow"), ("scheduled flow", "Flow"), ("platform event-triggered flow", "Flow"),
    ("process builder", "Flow"), ("flow", "Flow"),
    ("apex trigger", "ApexTrigger"), ("trigger", "ApexTrigger"),
    ("batch apex", "ApexClass"), ("scheduled apex", "ApexClass"), ("schedulable apex", "ApexClass"),
    ("queueable apex", "ApexClass"), ("invocable apex", "ApexClass"), ("apex class", "ApexClass"),
    ("apex", "ApexClass"),
    ("validation rule", "ValidationRule"), ("approval process", "ApprovalProcess"),
    ("workflow rule", "WorkflowRule"), ("workflow", "WorkflowRule"),
    ("assignment rule", "AssignmentRules"), ("escalation rule", "EscalationRules"),
    ("auto-response rule", "AutoResponseRules"), ("auto response rule", "AutoResponseRules"),
)
#: Suffixes de métadonnée de `rapprochement_objets` (CAL-08) → type officiel.
SUFFIXES_TYPE = (
    (("auto", "response", "rule"), "AutoResponseRules"), (("assignment", "rule"), "AssignmentRules"),
    (("escalation", "rule"), "EscalationRules"), (("validation", "rule"), "ValidationRule"),
    (("workflow", "rule"), "WorkflowRule"), (("approval", "process"), "ApprovalProcess"),
    (("permission", "set"), "PermissionSet"), (("page", "layout"), "Layout"),
    (("record", "type"), "RecordType"), (("report", "type"), "ReportType"),
    (("email", "template"), "EmailTemplate"), (("list", "view"), "ListView"),
    (("flow",), "Flow"), (("report",), "Report"), (("dashboard",), "Dashboard"), (("queue",), "Queue"),
    (("process", "builder"), "Flow"), (("workflow",), "WorkflowRule"), (("trigger",), "ApexTrigger"),
    (("lwc",), "LightningComponentBundle"), (("lightning", "web", "component"), "LightningComponentBundle"),
    (("lightning", "page"), "FlexiPage"), (("lightning", "record", "page"), "FlexiPage"),
    (("apex", "class"), "ApexClass"), (("profile",), "Profile"), (("custom", "setting"), "CustomObject"),
    (("custom", "metadata", "type"), "CustomObject"), (("platform", "event"), "CustomObject"),
    (("named", "credential"), "NamedCredential"), (("routing", "configuration"), "QueueRoutingConfig"),
    (("service", "channel"), "ServiceChannel"), (("presence", "status"), "ServicePresenceStatus"),
    (("omni", "channel", "routing"), "QueueRoutingConfig"),
)

PRIORITES = {"MUST": 4, "SHOULD": 3, "COULD": 2, "WONT": 1, "WON'T": 1}
GRAVITE = {"MUST": "high", "SHOULD": "medium", "COULD": "low", "WONT": "low", "WON'T": "low"}
IDENT = re.compile(r"^[A-Za-z][A-Za-z0-9_.]*$")
_TETE_IDENT = re.compile(r"^([A-Za-z][A-Za-z0-9_.]*)")
CITATION_MIN = 10


# ── Structures ──────────────────────────────────────────────────────────────

@dataclass
class Element:
    type: str
    nom: str
    section: str
    libelle: Optional[str] = None


@dataclass
class Fusion:
    ad: str
    sources: List[str]
    cible: str
    origine: str          # "champ_remplace" | "texte_decision"
    cibles: List[str] = field(default_factory=list)


@dataclass
class Inventaire:
    elements: List[Element] = field(default_factory=list)
    standard_cites: List[str] = field(default_factory=list)
    references_objets: List[str] = field(default_factory=list)
    fusions: List[Fusion] = field(default_factory=list)
    mentions: Dict[str, str] = field(default_factory=dict)      # type → premier passage qui le décrit
    objets_partages: List[str] = field(default_factory=list)   # objet d'une règle de partage
    erreurs: List[str] = field(default_factory=list)
    sections_non_inventoriees: List[str] = field(default_factory=list)

    def par_type(self) -> Dict[str, List[str]]:
        out: Dict[str, List[str]] = {}
        for e in self.elements:
            out.setdefault(e.type, [])
            if e.nom not in out[e.type]:
                out[e.type].append(e.nom)
        return out

    def a(self, type_: str, nom: str) -> bool:
        n = nom.lower()
        return any(e.type == type_ and e.nom.lower() == n for e in self.elements)

    def types(self) -> set:
        return {e.type for e in self.elements}


@dataclass
class Besoin:
    type: Optional[str]                     # None : nom d'automatisation sans type (cas d'avant F2)
    nom: Optional[str]                      # None : besoin de type seul (« un Flow »)
    categorie: str                          # data_model | automation | ui_components
    origine: str                            # type_olivia | deduit
    uc_refs: List[str] = field(default_factory=list)
    exigences: List[str] = field(default_factory=list)
    priorite: Optional[str] = None
    textes: List[str] = field(default_factory=list)

    @property
    def cle(self) -> Tuple[Optional[str], Optional[str]]:
        return (self.type, self.nom.lower() if self.nom else None)


# ── F2.2 Inventaire ─────────────────────────────────────────────────────────

def _obtenir(conception: dict, chemin: Sequence[str]):
    o: Any = conception
    for k in chemin:
        if not isinstance(o, dict):
            return None
        o = o.get(k)
    return o


def _nom(item: Any) -> Optional[str]:
    if isinstance(item, str):
        return item.strip() or None
    if isinstance(item, dict):
        for k in CLES_NOM:
            v = item.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return None


def _type_explicite(item: Any, ref, erreurs: List[str], ou: str) -> Optional[str]:
    if not (isinstance(item, dict) and isinstance(item.get("metadata_type"), str)):
        return None
    brut = item["metadata_type"].strip()
    officiel = ref.officiel(brut)
    if officiel is None:
        erreurs.append(f"{ou} : metadata_type « {brut} » absent du référentiel")
    return officiel


def _fusions(conception: dict, ref, erreurs: List[str]) -> List[Fusion]:
    from app.services import registre_projet
    dm = conception.get("data_model") if isinstance(conception, dict) else None
    ads = [a for a in ((dm or {}).get("architecture_decisions") or []) if isinstance(a, dict)] \
        if isinstance(dm, dict) else []
    sortie: List[Fusion] = []
    vues = set()
    for ad in ads:
        if "remplace" not in ad:
            continue
        r = ad["remplace"]
        ident = str(ad.get("id") or "?")
        if not isinstance(r, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in r.items()):
            erreurs.append(f"décision {ident} : champ remplace illisible (attendu {{\"ancien\": \"nouveau\"}}) : {r!r}"[:300])
            continue
        par_cible: Dict[str, List[str]] = {}
        for ancien, nouveau in r.items():
            if ancien.strip() and nouveau.strip():
                par_cible.setdefault(nouveau.strip(), []).append(ancien.strip())
        for cible, sources in par_cible.items():
            sortie.append(Fusion(ident, sources, cible, "champ_remplace", [cible]))
            vues.update((s.lower(), ident) for s in sources)
    for f in registre_projet.fusions_declarees(conception, 0):
        sources = [s for s in f.sources if (s.lower(), f.ad) not in vues]
        if sources and f.cibles:
            sortie.append(Fusion(f.ad, sources, f.cibles[0], "texte_decision", list(f.cibles)))
    return sortie


def _references_objets(o: Any, ref, sortie: set, cle: Optional[str] = None) -> None:
    if isinstance(o, dict):
        if isinstance(o.get("trigger"), dict):
            _references_objets(o["trigger"], ref, sortie)
        for k, v in o.items():
            _references_objets(v, ref, sortie, k)
    elif isinstance(o, list):
        for x in o:
            _references_objets(x, ref, sortie, cle)
    elif isinstance(o, str) and cle in CLES_OBJET:
        tete = _TETE_IDENT.match(o.strip())
        if tete:
            nom = tete.group(1).split(".")[0]
            if ref.est_objet(nom) or ref.nature(nom) in ("personnalise", "org"):
                sortie.add(ref.officiel(nom) or nom)


def inventaire(conception: Dict[str, Any], referentiel=None) -> Inventaire:
    ref = referentiel or referentiel_sf.charger()
    inv = Inventaire()
    if not isinstance(conception, dict):
        return inv
    vus = set()

    def ajouter(type_: str, nom: Optional[str], section: str, libelle=None):
        if not nom:
            return
        cle = (type_, nom.lower())
        if cle not in vus:
            vus.add(cle)
            inv.elements.append(Element(type_, nom, section, libelle))

    def _actions(sujet: dict, ou: str):
        for cle in ("allowed_actions", "actions"):
            for action in sujet.get(cle) or [] if isinstance(sujet.get(cle), list) else []:
                tete = _TETE_IDENT.match(action.strip()) if isinstance(action, str) else None
                if tete:
                    ajouter("GenAiFunction", tete.group(1), f"{ou}.{cle}")

    for chemin, type_section in SECTIONS:
        contenu = _obtenir(conception, chemin)
        if contenu is None:
            continue
        ou = ".".join(chemin)
        items = [contenu] if isinstance(contenu, dict) else contenu if isinstance(contenu, list) else []
        for item in items:
            type_ = _type_explicite(item, ref, inv.erreurs, ou) or type_section
            if type_ is None:
                inv.erreurs.append(f"{ou} : élément sans metadata_type : {_nom(item)!r}")
                continue
            libelle = item.get("label") if isinstance(item, dict) and isinstance(item.get("label"), str) else None
            ajouter(type_, _nom(item), ou, libelle)
            if isinstance(item, dict) and type_ == "CustomObject":
                objet = _nom(item)
                for cle, type_enfant in ENFANTS_OBJET.items():
                    for enfant in item.get(cle) or [] if isinstance(item.get(cle), list) else []:
                        n = _nom(enfant)
                        if n and objet:
                            ajouter(type_enfant, n if type_enfant != "CustomField" else f"{objet}.{n}",
                                    f"{ou}.{cle}")
            if isinstance(item, dict):
                for cle, type_ref in REFERENCES_TYPEES.items():
                    v = item.get(cle)
                    if isinstance(v, str) and IDENT.match(v.strip()):
                        ajouter(type_ref, v.strip(), f"{ou}.{cle}")
                if type_ == "CustomApplication" and isinstance(item.get("tabs"), list):
                    # Essai 205 : l'onglet d'un objet personnalisé vit dans l'application. Un onglet
                    # standard (Account, Report) existe déjà : ce n'est pas un CustomTab.
                    for onglet in item["tabs"]:
                        n = onglet if isinstance(onglet, str) else _nom(onglet)
                        if n and n.strip().lower().endswith("__c"):
                            ajouter("CustomTab", n.strip(), f"{ou}.tabs")
                if chemin[-1] == "topics":   # actions d'un sujet de l'agent → GenAiFunction
                    _actions(item, ou)
                if type_ == "GenAiPlannerBundle" and isinstance(item.get("topics"), list):
                    # Correctifs Arvelle, point 2 : sujets et actions d'un agent rangé en liste
                    # (`agentforce_agents`), que le chemin fixe `agent.topics` ne lit pas.
                    for sujet in item["topics"]:
                        ajouter("GenAiPlugin", _nom(sujet), f"{ou}.topics")
                        if isinstance(sujet, dict):
                            _actions(sujet, f"{ou}.topics")

    for chemin in SECTIONS_REFERENCES:
        contenu = _obtenir(conception, chemin)
        ou = ".".join(chemin)
        for item in contenu if isinstance(contenu, list) else [contenu] if isinstance(contenu, dict) else []:
            if isinstance(item, dict):
                for cle, type_ref in REFERENCES_TYPEES.items():
                    v = item.get(cle)
                    if isinstance(v, str) and IDENT.match(v.strip()):
                        ajouter(type_ref, v.strip(), f"{ou}.{cle}")

    # Tout élément porteur d'un metadata_type, où qu'il soit (section non prévue ci-dessus).
    def balayer(o: Any, chemin: str):
        if isinstance(o, dict):
            if isinstance(o.get("metadata_type"), str) and _nom(o):
                t = ref.officiel(o["metadata_type"].strip())
                if t:
                    ajouter(t, _nom(o), chemin)
            for k, v in o.items():
                balayer(v, f"{chemin}.{k}" if chemin else k)
        elif isinstance(o, list):
            for x in o:
                balayer(x, chemin)
    balayer(conception, "")

    dm = conception.get("data_model") if isinstance(conception.get("data_model"), dict) else {}
    for o in dm.get("unmodified_standard_objects_cited") or []:
        n = _nom(o)
        if n:
            inv.standard_cites.append(ref.officiel(n) or n)
    sm = conception.get("security_model") if isinstance(conception.get("security_model"), dict) else {}
    inv.objets_partages = sorted({r["object"].strip() for r in sm.get("sharing_rules") or []
                                  if isinstance(r, dict) and isinstance(r.get("object"), str) and r["object"].strip()})
    refs: set = set()
    _references_objets(conception, ref, refs)
    inv.references_objets = sorted(refs)
    inv.fusions = _fusions(conception, ref, inv.erreurs)

    inv.mentions = mentions_typees(conception)
    connues = {c[0] for c, _ in SECTIONS} | SECTIONS_TEXTE | {c[0] for c in SECTIONS_REFERENCES}
    inv.sections_non_inventoriees = sorted(k for k in conception if k not in connues)
    prevus = {c[:2] for c, _ in SECTIONS if len(c) >= 2} | SOUS_SECTIONS_TEXTE
    for haut in ("data_model", "automation_design", "security_model", "reporting", "ui_components"):
        sous = conception.get(haut)
        if isinstance(sous, dict):
            for k, v in sous.items():
                if (haut, k) not in prevus and isinstance(v, (list, dict)) and k not in (
                        "architecture_decisions", "unmodified_standard_objects_cited", "relationships"):
                    inv.sections_non_inventoriees.append(f"{haut}.{k}")
    return inv


def mentions_typees(conception: Dict[str, Any]) -> Dict[str, str]:
    """Correctifs Arvelle, point 2 : {type: passage} des éléments décrits dans le texte de la
    conception (voir LIBELLES_MENTION). Sections de risques et considérations exclues."""
    textes: List[str] = []
    for k, v in (conception or {}).items():
        if k not in ("risks", "technical_considerations", "artifact_id", "title"):
            _chaines(v, textes)
    sortie: Dict[str, str] = {}
    for type_, libelles in LIBELLES_MENTION.items():
        motif = re.compile(r"(?<![\w])(?:" + "|".join(re.escape(l) for l in libelles) + r")(?![\w])", re.I)
        for t in textes:
            for m in motif.finditer(t):
                avant = " ".join(t[:m.start()].split()[-4:])
                if _NEGATION.search(avant):
                    continue
                sortie[type_] = t[max(0, m.start() - 60):m.end() + 80].strip()
                break
            if type_ in sortie:
                break
    return sortie


def _sans_prefixe(type_: str, nom: str) -> str:
    n = nom.lower()
    for p in PREFIXES_CONVENTION.get(type_, ()):
        if n.startswith(p) and len(n) > len(p):
            return n[len(p):]
    return n


def _successeur_par_fusion(b: "Besoin", inv: "Inventaire") -> Optional[str]:
    """Correctifs Arvelle, point 2 : nom d'un élément dérivé d'un objet fusionné par une décision
    déclarée (`Location__c` → `Contrat_Location__c` : « LocationTrigger » → « ContratLocationTrigger »,
    « Entretien_Planifie__c.Regle » → « Intervention__c.Regle »). Rend le nom trouvé dans
    l'inventaire, du même type ; rien n'est deviné hors d'une fusion d'objet déclarée."""
    nom = b.nom or ""
    for f in inv.fusions:
        if not f.cibles or "." in f.cible:
            continue
        cible = f.cible
        for source in f.sources:
            if "." in source:
                continue
            if nom.lower().startswith(source.lower() + "."):            # Objet.Element
                candidat = cible + nom[len(source):]
            else:                                                        # TigeSuffixe
                tige = source.removesuffix("__c").replace("_", "")
                if not (tige and nom.lower().startswith(tige.lower())):
                    continue
                reste = nom[len(tige):]
                if not reste or not (reste[0].isupper() or reste[0] == "_"):
                    continue
                candidat = cible.removesuffix("__c").replace("_", "") + reste
            if inv.a(b.type, candidat):
                return next(e.nom for e in inv.elements if e.type == b.type and e.nom.lower() == candidat.lower())
    return None


# ── F2.3 Besoins ────────────────────────────────────────────────────────────

def _categorie(type_: Optional[str], defaut: str = "automation") -> str:
    if type_ == "CustomObject":
        return "data_model"
    if type_ in TYPES_UI:
        return "ui_components"
    return defaut if type_ is None else "automation"


def _type_de_phrase(phrase: str) -> Optional[str]:
    p = phrase.strip().lower()
    for debut, type_ in PHRASES_AUTOMATISATION:
        if p.startswith(debut) and (len(p) == len(debut) or not p[len(debut)].isalnum()):
            return type_
    return None


def _type_de_suffixe(nom: str) -> Optional[str]:
    mots = tuple(_singulier(m) for m in _mots_bruts(nom))
    for suffixe, type_ in SUFFIXES_TYPE:
        if len(mots) >= len(suffixe) and mots[-len(suffixe):] == suffixe:
            return type_
    return None


def _typer_reference(r: str, ref) -> Tuple[str, Any]:
    """Une référence d'objet d'un cas d'usage d'avant F2 → ("besoin", (type, nom)) |
    ("plateforme", nom) | ("erreur", motif)."""
    if r.lower() in OBJETS_PLATEFORME:
        return "plateforme", r
    nature = ref.nature(r)
    if nature in ("personnalise", "org"):
        return "besoin", ("CustomObject", ref.officiel(r) or r)
    officiel = ref.officiel(r)
    if officiel:
        if ref.est_type(officiel) and (officiel in TYPES_INVENTAIRE or not ref.est_objet(officiel)):
            return "besoin", (officiel, None)
        return "besoin", ("CustomObject", officiel)
    if est_metadonnee(r):
        t = _type_de_suffixe(r)
        if t and ref.officiel(t) == t:
            nom = r.strip() if IDENT.match(r.strip()) and r.strip().lower() != t.lower() else None
            return "besoin", (t, nom)
    return "erreur", "nom absent du référentiel"


def besoins(use_cases: Iterable[dict], business_requirements: Optional[Iterable[dict]] = None,
            referentiel=None) -> Tuple[List[Besoin], List[Dict[str, Any]]]:
    """Besoins typés des cas d'usage, fusionnés par (type, nom). Erreurs de référentiel à part."""
    ref = referentiel or referentiel_sf.charger()
    prio = {}
    for br in business_requirements or []:
        if isinstance(br, dict):
            ident = br.get("id") or br.get("br_id")
            p = br.get("priority")
            p = getattr(p, "value", p)
            if ident:
                prio[str(ident)] = str(p).upper() if p else None
    par_cle: Dict[Tuple, Besoin] = {}
    erreurs: Dict[str, Dict[str, Any]] = {}

    def noter_erreur(nom: str, uc_id: str, motif: str):
        e = erreurs.setdefault(nom, {"nom": nom, "motif": motif, "uc_refs": []})
        if uc_id and uc_id not in e["uc_refs"]:
            e["uc_refs"].append(uc_id)

    def ajouter(type_, nom, categorie, origine, uc, texte):
        b = Besoin(type_, nom, categorie, origine)
        b = par_cle.setdefault(b.cle, b)
        uc_id = uc.get("id") or ""
        br = uc.get("parent_br") or ""
        if uc_id and uc_id not in b.uc_refs:
            b.uc_refs.append(uc_id)
        if br and br not in b.exigences:
            b.exigences.append(br)
        if texte and texte not in b.textes:
            b.textes.append(texte)

    for uc in use_cases or []:
        if not isinstance(uc, dict):
            continue
        uc_id = uc.get("id") or ""
        needs = uc.get("sf_needs")
        if isinstance(needs, list) and needs:
            for n in needs:
                if not isinstance(n, dict):
                    noter_erreur(str(n), uc_id, "besoin illisible (attendu {type, name})")
                    continue
                t_brut = str(n.get("type") or "").strip()
                t = ref.type_officiel(t_brut)
                if not t:
                    noter_erreur(t_brut or "(vide)", uc_id, "type absent du référentiel des métadonnées")
                    continue
                nom = str(n.get("name") or "").strip() or None
                if nom and t == "CustomObject":
                    nature = ref.nature(nom)
                    if nature is None:
                        noter_erreur(nom, uc_id, "objet absent du référentiel")
                        continue
                    nom = ref.officiel(nom) or nom
                elif n.get("proposed"):
                    # S4 : nom choisi par Olivia, pas par le client. Marcus peut en choisir un autre :
                    # on compare le type seul, comme lorsque le nom était vide.
                    nom = None
                ajouter(t, nom, _categorie(t), "type_olivia", uc, None)
            continue
        # Cas d'usage d'avant F2 : type déduit par le référentiel.
        sf = uc.get("salesforce_components") or {}
        objets = sf.get("objects") or uc.get("sf_objects") or []
        for o in objets:
            r = o if isinstance(o, str) else _nom(o) if isinstance(o, dict) else None
            if not r or not r.strip():
                continue
            r = r.strip()
            verdict, valeur = _typer_reference(r, ref)
            if verdict == "besoin":
                ajouter(valeur[0], valeur[1], _categorie(valeur[0]), "deduit", uc, r)
            elif verdict == "erreur":
                noter_erreur(r, uc_id, valeur)
        autos = sf.get("automation") or uc.get("sf_automation") or []
        if isinstance(autos, str):
            autos = [autos]
        for a in autos:
            if not isinstance(a, str) or a.strip().lower() in ("", "none", "n/a", "aucune", "aucun"):
                continue
            for morceau in re.split(r"\s+/\s+|\s*\|\s*", a.strip()):
                if not morceau or morceau.lower() in ("none", "n/a"):
                    continue
                t = _type_de_phrase(morceau)
                if t:
                    ajouter(t, None, "automation", "deduit", uc, morceau)
                elif IDENT.match(morceau):
                    ajouter(None, morceau, "automation", "deduit", uc, morceau)
                else:
                    noter_erreur(morceau, uc_id, "automatisation non typable")
        ui = sf.get("ui_components") or sf.get("components") or uc.get("sf_ui_components") \
            or uc.get("ui_components") or []
        for c in ui if isinstance(ui, list) else []:
            if isinstance(c, str) and c.strip():
                ajouter(None, c.strip(), "ui_components", "deduit", uc, c.strip())

    sortie = list(par_cle.values())
    for b in sortie:
        connues = [prio.get(e) for e in b.exigences if prio.get(e)]
        b.priorite = max(connues, key=lambda p: PRIORITES.get(p, 0)) if connues else None
    return sortie, sorted(erreurs.values(), key=lambda e: e["nom"].lower())


# ── F2.4 Comparaison ────────────────────────────────────────────────────────

def _comparer(b: Besoin, inv: Inventaire, objets_avec_libelle) -> Tuple[Optional[str], Optional[str]]:
    """(par, élément) si le besoin est couvert ; (None, None) sinon."""
    if b.nom is None:                                   # besoin de type seul
        noms = inv.par_type().get(b.type or "", [])
        if noms:
            return "type", noms[0]
        if b.type and b.type.lower() in {c.lower() for c in inv.standard_cites}:
            return "cite", b.type
        if b.type and b.type.lower() in {r.lower() for r in inv.references_objets}:
            return "reference", b.type
        if b.type and b.type in inv.mentions:          # Correctifs Arvelle, point 2
            return "mention", inv.mentions[b.type]
        return None, None
    n = b.nom.lower()
    if b.type is None:                                  # nom sans type (avant F2)
        types = TYPES_UI if b.categorie == "ui_components" else None
        for e in inv.elements:
            if e.nom.lower() == n and (types is None or e.type in types):
                return "identique", f"{e.nom} ({e.type})"
        return None, None
    if inv.a(b.type, b.nom):
        return "identique", b.nom
    noms = {e.nom.lower() for e in inv.elements}
    for f in inv.fusions:
        if n in {s.lower() for s in f.sources} and any(c.lower() in noms for c in f.cibles):
            return "fusion", f.cible
    # Correctifs Arvelle, point 2 : préfixe de convention, puis successeur d'un objet fusionné.
    if b.type in PREFIXES_CONVENTION:
        for e in inv.elements:
            if e.type == b.type and _sans_prefixe(b.type, e.nom) == _sans_prefixe(b.type, b.nom):
                return "prefixe_convention", e.nom
    successeur = _successeur_par_fusion(b, inv)
    if successeur:
        return "fusion_derivee", successeur
    if b.type == "CustomObject":
        if n in {c.lower() for c in inv.standard_cites}:
            return "cite", b.nom
        if any(e.type.lower() == n for e in inv.elements):
            return "type_present", b.nom
        if n in {r.lower() for r in inv.references_objets}:
            return "reference", b.nom
        producteur = PRODUIT_PAR.get(b.nom)
        if producteur and inv.par_type().get(producteur):
            return "produit_par", f"{producteur} {inv.par_type()[producteur][0]}"
        for objet in inv.objets_partages:            # famille Share : XShare ← règle de partage sur X
            if n == f"{objet}share".lower() or n == f"{objet.removesuffix('__c')}__share".lower():
                return "partage", f"SharingRules sur {objet}"
        trouve = rapprocher(b.nom, objets_avec_libelle)
        if trouve and trouve[1] != "identite":
            return "renomme", trouve[0]
    return None, None


def _type_affiche(b: Besoin) -> str:
    return b.type or ("composant d'interface (type non précisé)" if b.categorie == "ui_components"
                      else "automatisation (type non précisé)")


def _gravite(priorite: Optional[str]) -> str:
    return GRAVITE.get(priorite or "", "high")


def _categorie_ecart(type_: Optional[str], categorie: str) -> str:
    if type_ == "CustomObject":
        return "DATA_MODEL"
    if type_ in TYPES_UI or categorie == "ui_components":
        return "UI"
    if type_ in TYPES_SECURITE:
        return "security"
    if type_ in TYPES_RAPPORTS:
        return "reporting"
    if type_ == "Queue":
        return "queues"
    if type_ == "NamedCredential":
        return "integration"
    return "AUTOMATION"


def calculer(conception: Dict[str, Any], use_cases: List[dict],
             business_requirements: Optional[List[dict]] = None,
             objets_org: Iterable[str] = (),
             levees: Optional[Dict[Tuple[str, str], str]] = None) -> Dict[str, Any]:
    """Rapport de couverture typé et déterministe (F2.4).

    `levees` : {(element_type, element_value): citation} des écarts levés par une citation
    VÉRIFIÉE (F2.5, :func:`verifier_reponse_modele`) ; ils comptent couverts (`par` = citation).
    """
    levees = levees or {}
    ref = referentiel_sf.charger(objets_org)
    inv = inventaire(conception, ref)
    bs, erreurs = besoins(use_cases, business_requirements, ref)
    objets_avec_libelle = [(e.nom, e.libelle) for e in inv.elements if e.type == "CustomObject"]

    lignes = []
    for b in sorted(bs, key=lambda x: (x.categorie, x.type or "", (x.nom or "").lower())):
        par, element = _comparer(b, inv, objets_avec_libelle)
        if not par and (_type_affiche(b), b.nom or b.type) in levees:
            par, element = "citation", levees[(_type_affiche(b), b.nom or b.type)]
        lignes.append((b, par, element))

    def score(cat: str) -> Tuple[float, int, int]:
        tot = [x for x in lignes if x[0].categorie == cat]
        ok = [x for x in tot if x[1]]
        return (len(ok) / len(tot) * 100 if tot else 100.0), len(ok), len(tot)

    s_dm, s_auto, s_ui = score("data_model"), score("automation"), score("ui_components")
    tracabilite = conception.get("uc_traceability") if isinstance(conception.get("uc_traceability"), dict) else {}
    objets_couverts_par_uc: Dict[str, bool] = {}
    for b, par, _ in lignes:
        if b.categorie == "data_model" and par:
            for u in b.uc_refs:
                objets_couverts_par_uc[u] = True
    total_uc = len(use_cases)
    uc_non_couverts = [uc.get("id", "") for uc in use_cases if isinstance(uc, dict) and not (
        uc.get("id", "") in tracabilite or objets_couverts_par_uc.get(uc.get("id", "")))]
    couverts_uc = sum(1 for uc in use_cases if isinstance(uc, dict)) - len(uc_non_couverts)
    s_trace = couverts_uc / max(total_uc, 1) * 100
    overall = s_dm[0] * 0.20 + s_auto[0] * 0.15 + s_ui[0] * 0.10 + s_trace * 0.55

    ecarts = []
    for b, par, _ in lignes:
        if par:
            continue
        valeur = b.nom or b.type
        type_aff = _type_affiche(b)
        ecarts.append({
            "id": f"E-{len(ecarts) + 1:03d}",
            "category": _categorie_ecart(b.type, b.categorie),
            "element_type": type_aff,
            "element_value": valeur,
            "type_seul": b.nom is None,
            "severity": _gravite(b.priorite),
            "priorite_exigence": b.priorite,
            "exigences": b.exigences,
            "uc_refs": b.uc_refs,
            "origine_besoin": b.origine,
            "what_is_missing": (f"{type_aff} attendu par {', '.join(b.uc_refs) or '?'} : aucun élément de ce type dans la conception"
                                if b.nom is None else
                                f"{type_aff} « {b.nom} » attendu par {', '.join(b.uc_refs) or '?'} : absent de la conception"),
        })

    def manquants(cat):
        return sorted({(b.nom or b.type or "").lower() for b, par, _ in lignes if b.categorie == cat and not par})

    renommes = [{"reference": b.nom.lower(), "objet": el, "methode": "rapprochement"}
                for b, par, el in lignes if par == "renomme"]
    non_objets = sorted({t.lower() for b, _, _ in lignes if b.origine == "deduit" and b.categorie != "data_model"
                         for t in b.textes if b.type is not None})
    besoins_rapport = [{"type": b.type, "nom": b.nom, "categorie": b.categorie, "statut": "couvert" if par else "manquant",
                        "par": par, "element": el, "uc_refs": b.uc_refs, "exigences": b.exigences,
                        "priorite": b.priorite, "origine": b.origine, "textes": b.textes}
                       for b, par, el in lignes]
    par_type = inv.par_type()
    return {
        "overall_score": round(overall, 1),
        "by_category": {
            "data_model": {
                "score": round(s_dm[0], 1), "couverts": s_dm[1], "total": s_dm[2],
                "sd_objects": sorted(n.lower() for n in par_type.get("CustomObject", [])),
                "uc_objects": sorted({(b.nom or "").lower() for b, _, _ in lignes if b.categorie == "data_model"}),
                "missing": manquants("data_model"),
                "renamed": renommes,
                "non_objects": non_objets,
            },
            "automation": {
                "score": round(s_auto[0], 1), "couverts": s_auto[1], "total": s_auto[2],
                "sd_automations": sorted({e.nom.lower() for e in inv.elements
                                          if e.type not in TYPES_UI and e.type != "CustomObject"}),
                "uc_automations": sorted({(b.nom or b.type or "").lower() for b, _, _ in lignes
                                          if b.categorie == "automation"}),
                "missing": manquants("automation"),
            },
            "ui_components": {
                "score": round(s_ui[0], 1), "couverts": s_ui[1], "total": s_ui[2],
                "sd_ui": sorted({e.nom.lower() for e in inv.elements if e.type in TYPES_UI}),
                "uc_ui": sorted({(b.nom or b.type or "").lower() for b, _, _ in lignes if b.categorie == "ui_components"}),
                "missing": manquants("ui_components"),
            },
            "uc_traceability": {
                "score": round(s_trace, 1), "covered": couverts_uc, "total": total_uc,
                "coverage_pct": round(s_trace, 1),
            },
        },
        "verdict": ("APPROVED" if overall >= 95 else "NEEDS_MINOR_REVISION" if overall >= 80
                    else "NEEDS_REVISION" if overall >= 60 else "REJECTED"),
        "critical_gaps": ecarts,
        "total_gaps": len(ecarts),
        "uc_non_couverts": uc_non_couverts,
        "besoins": besoins_rapport,
        "erreurs_referentiel": erreurs,
        "erreurs_conception": inv.erreurs,
        "fusions": [asdict(f) for f in inv.fusions],
        "standard_cites": inv.standard_cites,
        "inventaire": {t: len(v) for t, v in sorted(par_type.items())},
        "sections_non_inventoriees": inv.sections_non_inventoriees,
        "referentiel": {"empreinte_sha256": ref.version.get("empreinte_sha256"),
                        "releases": ref.version.get("releases"), "objets_org": len(list(objets_org or []))},
        "methode": "typee_deterministe_f2",
    }


# ── F2.5 Citations vérifiées ────────────────────────────────────────────────

def _chaines(o: Any, sortie: List[str]) -> None:
    if isinstance(o, dict):
        for k, v in o.items():
            sortie.append(str(k))
            _chaines(v, sortie)
    elif isinstance(o, list):
        for x in o:
            _chaines(x, sortie)
    elif isinstance(o, str):
        sortie.append(o)


def texte_conception(conception: Dict[str, Any]) -> str:
    """Texte donné au modèle, et contre lequel la citation est vérifiée (JSON compact)."""
    return json.dumps(conception, ensure_ascii=False, separators=(",", ":"))


def citation_retrouvee(citation: str, conception: Dict[str, Any]) -> bool:
    if not isinstance(citation, str) or len(citation.strip()) < CITATION_MIN:
        return False
    if citation in texte_conception(conception):
        return True
    chaines: List[str] = []
    _chaines(conception, chaines)
    return any(citation in s for s in chaines)


#: Caractères alphanumériques exigés dans la citation EN PLUS du nom de l'élément (F4).
CONTEXTE_MIN = 6


def _contexte_hors_nom(citation: str, nom: str) -> int:
    reste = re.sub(re.escape(nom), "", citation, flags=re.I) if nom else citation
    return len(re.findall(r"[0-9A-Za-zÀ-ÿ]", reste))


def verifier_reponse_modele(ecarts: List[Dict[str, Any]], reponse: Any,
                            conception: Dict[str, Any]) -> Dict[str, Any]:
    """Applique la réponse du modèle aux écarts du programme, sous contrôle.

    - « present » n'enlève l'écart que si la citation est retrouvée TELLE QUELLE dans la
      conception ET contient le nom de l'élément manquant (ou du type, pour un besoin de type seul) ;
    - « remplace » (correctifs Arvelle, 14/12) n'enlève l'écart que si `remplace_par` est un élément
      du même type de l'inventaire et que la citation, retrouvée telle quelle, le nomme avec son contexte ;
    - « manquant » confirme l'écart ; sa `fix_instruction` est rattachée ;
    - un identifiant inconnu (écart inventé) est refusé ; un écart sans réponse reste ;
    - la gravité reste celle de l'exigence d'origine, quoi que dise le modèle.
    """
    par_id = {e["id"]: dict(e) for e in ecarts}
    inv_local: Optional[Inventaire] = None       # calculé au premier « remplace » seulement
    items = reponse.get("ecarts") if isinstance(reponse, dict) else None
    leves, refuses, vus = [], [], set()
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        ident = str(it.get("id") or "")
        if ident not in par_id:
            refuses.append({"id": ident, "motif": "identifiant inconnu : le modèle ne peut pas ajouter d'écart"})
            continue
        if ident in vus:
            continue
        vus.add(ident)
        e = par_id[ident]
        statut = str(it.get("statut") or it.get("status") or "").lower()
        if statut in ("present", "présent", "covered", "couvert"):
            citation = it.get("citation") or ""
            nom = str(e.get("element_value") or "")
            if not citation_retrouvee(citation, conception):
                refuses.append({"id": ident, "motif": "citation introuvable telle quelle dans la conception",
                                "citation": citation})
            elif nom.lower() not in citation.lower():
                refuses.append({"id": ident, "motif": f"la citation ne nomme pas « {nom} »", "citation": citation})
            elif _contexte_hors_nom(citation, nom) < CONTEXTE_MIN:
                # F4 (rejeu Bolt du 05/12) : le nom seul prouve qu'il apparaît, pas qu'il est couvert.
                refuses.append({"id": ident, "motif": f"citation réduite au nom « {nom} » : il faut le passage "
                                                      "qui le définit ou l'utilise", "citation": citation})
            else:
                leves.append({"id": ident, "element_type": e.get("element_type"), "element_value": nom,
                              "uc_refs": e.get("uc_refs"), "citation": citation})
                par_id.pop(ident)
                continue
        elif statut in ("remplace", "remplacé", "replaced"):
            # Correctifs Arvelle (14/12/2026), point 2 : élément renommé ou absorbé par
            # l'architecture. Levé seulement si le remplaçant est un élément DU MÊME TYPE de
            # l'inventaire et si la citation, retrouvée telle quelle, le nomme avec son contexte.
            citation = it.get("citation") or ""
            par = str(it.get("remplace_par") or "").strip()
            type_e = str(e.get("element_type") or "")
            if inv_local is None:
                inv_local = inventaire(conception)
            candidats = [x for x in inv_local.elements if x.nom.lower() == par.lower()]
            if type_e in TYPES_INVENTAIRE or referentiel_sf.charger().officiel(type_e) == type_e:
                candidats = [x for x in candidats if x.type == type_e]
            else:   # « automatisation (type non précisé) » : tout élément hors objets et interface
                candidats = [x for x in candidats if x.type != "CustomObject" and x.type not in TYPES_UI]
            if not par or not candidats:
                refuses.append({"id": ident, "motif": f"remplaçant « {par} » absent de l'inventaire pour le type "
                                                      f"{type_e}", "citation": citation})
            elif not citation_retrouvee(citation, conception):
                refuses.append({"id": ident, "motif": "citation introuvable telle quelle dans la conception",
                                "citation": citation})
            elif par.lower() not in citation.lower() or _contexte_hors_nom(citation, par) < CONTEXTE_MIN:
                refuses.append({"id": ident, "motif": f"la citation ne nomme pas le remplaçant « {par} » avec son "
                                                      "contexte", "citation": citation})
            else:
                leves.append({"id": ident, "element_type": e.get("element_type"),
                              "element_value": e.get("element_value"), "uc_refs": e.get("uc_refs"),
                              "citation": citation, "remplace_par": candidats[0].nom})
                par_id.pop(ident)
                continue
        elif statut in ("manquant", "missing", "absent"):
            pass
        else:
            refuses.append({"id": ident, "motif": f"statut inconnu « {statut} »"})
        if isinstance(it.get("fix_instruction"), dict):
            e["fix_instruction"] = it["fix_instruction"]
        e["severity"] = _gravite(e.get("priorite_exigence"))
    restants = [par_id[e["id"]] for e in ecarts if e["id"] in par_id]
    for e in restants:
        e["severity"] = _gravite(e.get("priorite_exigence"))
        if e["id"] not in vus:
            e.setdefault("sans_reponse_modele", True)
    return {"leves": leves, "refuses": refuses, "restants": restants}


def compte_besoins(rapport: Any) -> Dict[str, int]:
    """Essai 205 : {besoins_couverts, besoins_total} pour la porte d'architecture ; {} si le rapport ne
    porte pas de besoins typés (ancien format) : l'écran garde alors le score seul, sans rien deviner."""
    besoins_ = rapport.get("besoins") if isinstance(rapport, dict) else None
    if not isinstance(besoins_, list) or not besoins_:
        return {}
    # Un besoin manquant = un écart ; un écart levé par une citation vérifiée sort de `critical_gaps`.
    ecarts = len(rapport.get("critical_gaps") or [])
    return {"besoins_couverts": max(0, len(besoins_) - ecarts), "besoins_total": len(besoins_)}
