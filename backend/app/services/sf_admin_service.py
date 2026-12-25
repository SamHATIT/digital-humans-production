"""
SF Admin Service - BUILD v2
Transforme les plans JSON Raj en fichiers XML et déploie via SFDX CLI.
"""
import logging
import json
import re
from xml.sax.saxutils import escape as xml_escape
import tempfile
import os
import subprocess
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from pathlib import Path

from app.config import settings
from app.services import champs_metadonnees

logger = logging.getLogger(__name__)


#: Operations JSON de Raj ecrites par `_generate_metadata_files`. Un autre type revient a Raj (B9).
OPERATIONS_PRISES_EN_CHARGE = frozenset({
    "create_object", "create_field", "create_validation_rule", "complex_validation_rule", "create_record_type",
    "create_list_view", "create_flow", "create_approval_process", "create_permission_set", "create_page_layout",
    "create_sharing_rule", "create_custom_metadata_record", "create_tab",
}) - frozenset(champs_metadonnees.XML_SEULEMENT)


@dataclass
class DeployResult:
    """Résultat d'un déploiement."""
    success: bool
    components_deployed: int = 0
    components_failed: int = 0
    errors: List[str] = field(default_factory=list)
    # FIX-PERSIST-001 : chemin ou les metadonnees generees ont ete conservees,
    # pour que Jordan puisse les versionner. None si la conservation a echoue.
    output_dir: Optional[str] = None
    created_components: List[Dict[str, str]] = field(default_factory=list)
    deploy_id: Optional[str] = None
    # B9 : composants refuses par Salesforce, `{file, issue}`, pour un retour cible au developpeur.
    component_failures: List[Dict[str, str]] = field(default_factory=list)


# ── FIX-SUFFIXE-002 (08/08/2026) ──────────────────────────────────────────
# Le code ajoutait `__c` a TOUT objet qui n'en avait pas, sans verifier s'il
# s'agissait d'un objet standard. Le WBS disait bien `Lead` ; le deploiement
# demandait `Lead__c`, et Salesforce repondait "Entity 'Lead__c' not found"
# pour chacun des 8 champs. Deux executions perdues le 08/08 avant de trouver.
#
# Les objets standard sont livres par la plateforme et ne portent JAMAIS le
# suffixe. Seuls les objets crees le portent — ainsi que tous les champs
# personnalises, y compris ceux poses sur un objet standard.
STANDARD_OBJECTS = {
    "account", "contact", "lead", "opportunity", "case", "user", "task",
    "event", "campaign", "campaignmember", "contract", "order", "orderitem",
    "product2", "pricebook2", "pricebookentry", "quote", "quotelineitem",
    "asset", "solution", "note", "attachment", "contentdocument",
    "contentversion", "group", "profile", "permissionset", "recordtype",
    "report", "dashboard", "opportunitylineitem", "opportunitycontactrole",
    "idea", "entitlement", "serviceappointment", "workorder", "individual",
}



# ══════════════════════════════════════════════════════════════════════════
# GARDE-PROD-001 (08/08/2026) — RÈGLE ABSOLUE, POSÉE PAR SAM
#
# Digital·Humans ne déploie JAMAIS en production. Jamais. La livraison
# s'arrête au sandbox ; c'est ensuite le client, ou un agent Agentforce chez
# lui, qui promeut vers la production. C'est une règle commerciale ET
# contractuelle : le tier Team s'arrête explicitement au sandbox.
#
# L'enjeu n'est pas théorique. Casser la production d'un grand compte, même
# une heure, coûterait infiniment plus que tout ce que la plateforme peut
# rapporter — et détruirait la confiance qui est notre seul actif.
#
# Ce garde-fou est une LISTE BLANCHE, pas une liste noire : on ne déploie que
# si l'org est identifiable comme non-productive. Dans le doute, on refuse.
# Une liste noire laisserait passer tout ce qu'on n'aurait pas prévu.
# ══════════════════════════════════════════════════════════════════════════

MARQUEURS_NON_PRODUCTION = (
    ".sandbox.my.salesforce.com",      # sandbox nommé
    "--",                              # suffixe de sandbox dans le nom d'utilisateur
    ".develop.my.salesforce.com",      # org de développement
    "-dev-ed.",                        # Developer Edition
    ".scratch.my.salesforce.com",      # org éphémère
    "test.salesforce.com",             # point d'entrée des sandbox
    "orgfarm-",                        # orgs de démonstration Salesforce
)


def org_est_productive(cible: str, instance_url: str = "") -> bool:
    """Vrai si la cible ressemble à une PRODUCTION.

    Liste blanche : tout ce qui ne porte aucun marqueur de non-production est
    traité comme une production, donc refusé. Dans le doute, on refuse.
    """
    empreinte = f"{cible or ''} {instance_url or ''}".lower()
    for marqueur in MARQUEURS_NON_PRODUCTION:
        if marqueur in empreinte:
            return False
    return True


# ── FIX-ACTIVITY-001 (08/08/2026) ─────────────────────────────────────────
# Task et Event partagent leurs champs personnalises via l'objet conteneur
# Activity : un champ deploye sur Activity apparait sur les deux. Le deployer
# directement sur Task echoue avec "Enumeration ou ID de l'entite : valeur
# incorrecte pour le champ de liste de selection restreinte : Task".
ACTIVITY_CONTAINER = {"task", "event", "activity"}

# FIX-SUFFIXES-001 (15/11/2026, BUILD exec 185) : un type de metadonnees
# personnalisees (`__mdt`), un evenement de plateforme (`__e`), un big object
# (`__b`) ou un objet externe (`__x`) a deja son suffixe. Lui ajouter `__c`
# donnait `Lead_Scoring_Rule__mdt__c`, refuse par Salesforce.
SUFFIXES_TYPES_SPECIAUX = ("__mdt", "__e", "__b", "__x")


def _composants_refuses(reponse: Dict[str, Any]) -> List[Dict[str, str]]:
    """Composants en echec d'une reponse de `sf project deploy start` (sf 2 : `result.details` ou, selon la
    version, `result.files` avec `state: Failed`)."""
    resultat = reponse.get("result") or {}
    echecs = (resultat.get("details") or {}).get("componentFailures") or []
    if isinstance(echecs, dict):  # un seul echec : objet au lieu d'une liste
        echecs = [echecs]
    if not echecs:
        echecs = [f for f in resultat.get("files") or [] if f.get("state") == "Failed"]
    if not echecs:
        # Fichier que le CLI ne sait pas convertir : il échoue avant Salesforce, et ne le nomme que dans son message.
        message = str(reponse.get("message") or "")
        return [{"file": f, "issue": message[:600]} for f in dict.fromkeys(re.findall(r"force-app/[^\s,;:'\"]+", message))]
    return [{"file": str(e.get("fullName") or ""),
             "issue": f"{e.get('problem') or e.get('error') or '?'}"
                      + (f" (ligne {e['lineNumber']})" if e.get("lineNumber") else "")} for e in echecs]


def _x(valeur) -> str:
    """Echappe une valeur texte pour l'inserer dans un element XML.

    FIX-XML-ECHAPPEMENT-001 (15/11/2026, BUILD exec 185) : la formule
    `OR(Score__c < 0, Score__c > 100)` etait inseree telle quelle ; le `<`
    rendait le fichier illisible (« The content of elements must consist of
    well-formed character data or markup »). Toute valeur venue du plan de Raj
    passe desormais par ici.
    """
    if valeur is None:
        return ""
    return xml_escape(str(valeur))


def normaliser_objet(nom: str) -> str:
    """Renvoie l'API name correct d'un objet Salesforce.

    Ajoute `__c` uniquement si l'objet est PERSONNALISE. Un objet standard
    perd le suffixe s'il l'a recu a tort en amont.
    """
    if not nom:
        return nom
    if nom.endswith(SUFFIXES_TYPES_SPECIAUX):
        return nom
    base = nom[:-3] if nom.endswith("__c") else nom
    if base.lower() in ACTIVITY_CONTAINER:
        return "Activity"   # les champs de Task/Event vivent sur Activity
    if base.lower() in STANDARD_OBJECTS:
        return base
    return base + "__c"


class SFAdminService:
    """
    Service d'administration Salesforce pour le BUILD v2.
    Transforme les plans JSON de Raj en métadonnées XML et déploie via SFDX.
    
    Workflow:
    1. Reçoit un plan JSON (liste d'opérations)
    2. Génère les fichiers XML dans la bonne structure SFDX
    3. Appelle `sf project deploy start`
    4. Retourne le résultat
    """
    
    # ── FIX-APIVERSION-001 (08/08/2026) ────────────────────────────────
    # Le code deployait en dur en 59.0 ; la version devait venir de platform_state.yaml, mais la
    # lecture cherchait `api_version` a la racine du YAML (sous `platform_state`) : elle rendait
    # toujours le repli 67.0, sans le dire. Mission plateforme Fontanel (§5) : la version est
    # celle de reference (`version_salesforce` : org du projet, sinon derniere release du coffre),
    # sans repli (une source illisible leve VersionDeReferenceIntrouvable).
    @staticmethod
    def _version_api(execution_id=None) -> str:
        from app.services.version_salesforce import version_de_l_execution
        return version_de_l_execution(execution_id).api_version

    
    def __init__(self, target_org: str, execution_id=None, persist_dir: str = None):
        """
        Args:
            target_org: Username ou alias de l'org cible SFDX
        """
        self.target_org = target_org
        self.env: Optional[Dict[str, str]] = None  # B2 : session `sf` temporaire d'une org OAuth
        self.created_components: List[Dict[str, str]] = []
        self.operations_ignorees: List[Dict[str, Any]] = []
        # FIX-PERSIST-001 : ou conserver les metadonnees generees, pour que
        # Jordan les versionne. Sans cela, tempfile les detruit apres le
        # deploiement et rien n'atteint jamais le depot git.
        self.execution_id = execution_id
        # P2 (LOT-E): no hardcoded absolute path. Defaults to
        # settings.DELIVERABLES_DIR (PROJECT_ROOT-relative, overridable with
        # DH_DELIVERABLES_DIR).
        self.persist_dir = str(persist_dir or settings.DELIVERABLES_DIR)
        logger.info(f"[SFAdmin] Initialized for org: {target_org}")
    
    def execute_plan(self, plan: Dict[str, Any]) -> DeployResult:
        """
        Exécute un plan JSON complet.
        
        Args:
            plan: Plan JSON avec liste d'operations
            
        Returns:
            DeployResult avec succès/échec
        """
        operations = plan.get("operations") or []
        files = plan.get("files") or {}
        # Le service sert toutes les phases : sans remise a zero, une phase declarait aussi les
        # composants des precedentes.
        self.created_components = []
        self.operations_ignorees = []
        
        if not operations and not files:
            logger.warning("[SFAdmin] Empty plan, nothing to deploy")
            return DeployResult(success=True, components_deployed=0)
        
        logger.info(f"[SFAdmin] Executing plan with {len(operations)} operations, {len(files)} files")
        
        # Créer répertoire temporaire avec structure SFDX
        with tempfile.TemporaryDirectory() as temp_dir:
            try:
                # 1. Générer les fichiers XML
                self._generate_metadata_files(operations, temp_dir)
                self._ecrire_fichiers(files, temp_dir)
                
                # 2. Créer sfdx-project.json
                self._create_sfdx_project(temp_dir)
                
                # 3. Déployer via SFDX
                result = self._deploy_via_sfdx(temp_dir)

                # FIX-PERSIST-001 (10/08/2026) — CONSERVER LES FICHIERS.
                # tempfile.TemporaryDirectory() efface tout en sortant du
                # bloc : les metadonnees etaient deployees dans Salesforce
                # puis DETRUITES. Rien n'atteignait jamais le depot git —
                # c'est pourquoi l'integration git n'avait jamais servi a
                # rien : il n'y avait rien a commiter.
                #
                # On copie donc l'arborescence produite dans un emplacement
                # durable, que Jordan versionnera ensuite.
                if result and result.success:
                    try:
                        import shutil, time as _t
                        dest = os.path.join(
                            self.persist_dir or str(settings.DELIVERABLES_DIR),
                            f"exec-{self.execution_id or 'sans-id'}-{int(_t.time())}",
                        )
                        os.makedirs(os.path.dirname(dest), exist_ok=True)
                        shutil.copytree(temp_dir, dest, dirs_exist_ok=True)
                        result.output_dir = dest
                        n = sum(len(f) for _, _, f in os.walk(dest))
                        logger.info(f"[SFAdmin] {n} fichier(s) conserves dans {dest}")
                    except Exception as e:
                        # Non bloquant : perdre l'archivage vaut mieux que
                        # perdre un deploiement reussi.
                        logger.error(f"[SFAdmin] Conservation impossible : {e}")

                return result
                
            except Exception as e:
                logger.error(f"[SFAdmin] Plan execution failed: {e}")
                return DeployResult(success=False, errors=[str(e)])
    
    def _ecrire_fichiers(self, files: Dict[str, str], temp_dir: str) -> None:
        """B9 : le code et les metadonnees XML des agents, dans le meme deploiement que les operations.
        Une classe ou un declencheur sans son `-meta.xml` en recoit un : Salesforce le refuserait."""
        from app.utils.path_guard import resoudre_sous_racine

        a_ecrire = dict(files)
        for chemin in files:
            racine = {".cls": "ApexClass", ".trigger": "ApexTrigger"}.get(os.path.splitext(chemin)[1])
            if racine and f"{chemin}-meta.xml" not in files:
                a_ecrire[f"{chemin}-meta.xml"] = (
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    f'<{racine} xmlns="http://soap.sforce.com/2006/04/metadata">\n'
                    f"    <apiVersion>{self._version_api(self.execution_id)}</apiVersion>\n"
                    f"    <status>Active</status>\n</{racine}>\n")
        for chemin, contenu in a_ecrire.items():
            cible = resoudre_sous_racine(temp_dir, chemin)  # SEC-03 : refus d'un chemin hors racine
            if str(chemin).endswith((".field-meta.xml", ".object-meta.xml")) and Path(cible).exists():
                contenu = champs_metadonnees.completer(Path(cible).read_text(encoding="utf-8"), contenu)
            Path(cible).parent.mkdir(parents=True, exist_ok=True)
            Path(cible).write_text(contenu, encoding="utf-8")
        self.created_components += [{"type": "SourceFile", "name": c} for c in files]

    def _generate_metadata_files(self, operations: List[Dict], temp_dir: str) -> None:
        """Génère les fichiers XML pour chaque opération."""
        
        # Trier par order
        sorted_ops = sorted(operations, key=lambda x: x.get("order", 0))
        
        # Regrouper par objet pour générer object + fields ensemble
        objects_data: Dict[str, Dict] = {}
        
        for op in sorted_ops:
            op_type = op.get("type", "")
            
            if op_type == "create_object":
                api_name = normaliser_objet(op.get("api_name", ""))
                objects_data.setdefault(api_name, {"object": None, "fields": []})
                objects_data[api_name]["object"] = op
                
            elif op_type == "create_field":
                obj_name = op.get("object", "")
                obj_name = normaliser_objet(obj_name)
                if obj_name not in objects_data:
                    objects_data[obj_name] = {"object": None, "fields": []}
                objects_data[obj_name]["fields"].append(op)
                
            elif op_type in ("create_validation_rule", "complex_validation_rule"):
                self._generate_validation_rule(op, temp_dir)
                
            elif op_type == "create_record_type":
                # Record types sont inclus dans l'objet
                obj_name = op.get("object", "")
                obj_name = normaliser_objet(obj_name)
                if obj_name not in objects_data:
                    objects_data[obj_name] = {"object": None, "fields": [], "record_types": []}
                if "record_types" not in objects_data[obj_name]:
                    objects_data[obj_name]["record_types"] = []
                objects_data[obj_name]["record_types"].append(op)
            
            # Phase 1: List Views
            elif op_type == "create_list_view":
                self._generate_list_view(op, temp_dir)
            
            # Phase 4: Automation
            elif op_type == "create_flow":
                self._generate_flow(op, temp_dir)
            
            elif op_type == "create_approval_process":
                self._generate_approval_process(op, temp_dir)
            
            # Phase 5: Security
            elif op_type == "create_permission_set":
                self._generate_permission_set(op, temp_dir)
            
            elif op_type == "create_page_layout":
                self._generate_page_layout(op, temp_dir)
            
            elif op_type == "create_sharing_rule":
                self._generate_sharing_rule(op, temp_dir)

            elif op_type == "create_custom_metadata_record":
                self._generate_custom_metadata_record(op, temp_dir)

            elif op_type == "create_tab":
                self._generate_tab(op, temp_dir)

            else:
                # FIX-OPS-IGNOREES-001 (15/11/2026) : une operation inconnue
                # etait abandonnee sans un mot. Elle est desormais tracee.
                logger.warning(f"[SFAdmin] Operation '{op_type}' non prise en charge — ignoree : {op.get('api_name') or op.get('developer_name')}")
                self.operations_ignorees.append({"type": op_type, "name": op.get("api_name") or op.get("developer_name")})
        
        # Générer les fichiers pour chaque objet
        for obj_name, data in objects_data.items():
            self._generate_object_metadata(obj_name, data, temp_dir)
    
    def _generate_object_metadata(self, obj_name: str, data: Dict, temp_dir: str) -> None:
        """Génère les fichiers metadata pour un objet et ses champs."""
        
        # Créer structure de répertoires
        obj_dir = Path(temp_dir) / "force-app" / "main" / "default" / "objects" / obj_name
        fields_dir = obj_dir / "fields"
        fields_dir.mkdir(parents=True, exist_ok=True)
        
        # Générer object-meta.xml si on a la définition de l'objet
        if data.get("object"):
            obj_op = data["object"]
            obj_xml = self._object_to_xml(obj_op, self._historique(data))
            obj_file = obj_dir / f"{obj_name}.object-meta.xml"
            obj_file.write_text(obj_xml, encoding="utf-8")
            logger.info(f"[SFAdmin] Generated: {obj_file.name}")
            self.created_components.append({"type": "CustomObject", "name": obj_name})
            for std in obj_op.get("history_tracked_standard_fields") or []:  # 205 : le proprietaire du pret
                nom_std = "OwnerId" if str(std).lower() in ("owner", "ownerid") else str(std)
                (fields_dir / f"{nom_std}.field-meta.xml").write_text(
                    '<?xml version="1.0" encoding="UTF-8"?>\n<CustomField xmlns="http://soap.sforce.com/2006/04/metadata">\n'
                    f"    <fullName>{_x(nom_std)}</fullName>\n    <trackHistory>true</trackHistory>\n</CustomField>",
                    encoding="utf-8")
        
        # Générer field-meta.xml pour chaque champ. Sans la définition de l'objet (objet déjà en place), on ne
        # sait pas s'il suit l'historique : on ne le demande pas.
        historique = self._historique(data)
        for field_op in data.get("fields", []):
            field_name = field_op.get("api_name", "")
            if not field_name.endswith("__c"):
                field_name = f"{field_name}__c"
            
            field_xml = self._field_to_xml(field_op, historique)
            # FIX-NONEXML-001 (08/08) : _field_to_xml renvoie None quand le champ
            # ne peut pas etre genere (liste de valeurs vide, par exemple).
            # write_text(None) levait alors une exception qui remontait
            # silencieusement et interrompait TOUTE la generation — aucun champ
            # deploye, aucun journal. On saute le champ et on continue.
            if not field_xml:
                logger.warning(
                    f"[SFAdmin] Champ {field_name} non genere (definition "
                    f"incomplete) — ignore, les autres champs continuent"
                )
                self.operations_ignorees.append({"type": "create_field", "name": f"{obj_name}.{field_name}"})
                continue
            field_file = fields_dir / f"{field_name}.field-meta.xml"
            field_file.write_text(field_xml, encoding="utf-8")
            logger.info(f"[SFAdmin] Generated: {field_file.name}")
            self.created_components.append({"type": "CustomField", "name": f"{obj_name}.{field_name}"})
    
    @staticmethod
    def _historique(data: Dict) -> bool:
        objet = data.get("object") or {}
        return objet.get("enable_history") in champs_metadonnees.VRAIS or (
            bool(objet) and any(f.get("track_history") in champs_metadonnees.VRAIS for f in data.get("fields", [])))

    def _object_to_xml(self, op: Dict, historique: bool = False) -> str:
        """Convertit une opération create_object en XML."""
        api_name = op.get("api_name", "")
        label = _x(op.get("label", api_name.replace("__c", "")))
        plural_label = _x(op.get("plural_label") or f"{op.get('label', api_name)}s")
        description = _x(op.get("description", ""))
        sharing_model = op.get("sharing_model", "ReadWrite")
        externe = op.get("external_sharing_model")
        externe = f"\n    <externalSharingModel>{_x(externe)}</externalSharingModel>" if externe else ""
        if api_name.endswith("__mdt"):
            # Type de metadonnees personnalisees : ni partage, ni champ Nom,
            # ni activites ; seulement libelles et visibilite.
            description_xml = f"\n    <description>{description}</description>" if description else ""
            return f"""<?xml version="1.0" encoding="UTF-8"?>
<CustomObject xmlns="http://soap.sforce.com/2006/04/metadata">{description_xml}
    <label>{label}</label>
    <pluralLabel>{plural_label}</pluralLabel>
    <visibility>{_x(op.get("visibility", "Public"))}</visibility>
</CustomObject>"""
        
        # Name field
        name_field_type = op.get("name_field_type", "Text")
        name_field_format = _x(op.get("name_field_format") or op.get("auto_number_format") or op.get("display_format"))
        
        depart = f"        <startingNumber>{op['starting_number']}</startingNumber>\n" if op.get("starting_number") is not None else ""
        if name_field_type == "AutoNumber":
            name_field_xml = f"""    <nameField>
        <displayFormat>{name_field_format or f'{api_name[:3].upper()}-{{0000}}'}</displayFormat>
        <label>{_x(op.get("name_field_label")) or f"{label} Name"}</label>
{depart}        <type>AutoNumber</type>
    </nameField>"""
        else:
            name_field_xml = f"""    <nameField>
        <label>{_x(op.get("name_field_label")) or f"{label} Name"}</label>
        <type>Text</type>
    </nameField>"""
        
        description_xml = f"\n    <description>{description}</description>" if description else ""

        def oui(cle: str) -> str:
            return str(op.get(cle, True) in champs_metadonnees.VRAIS).lower()

        xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<CustomObject xmlns="http://soap.sforce.com/2006/04/metadata">
    <deploymentStatus>Deployed</deploymentStatus>
    <label>{label}</label>
    <pluralLabel>{plural_label}</pluralLabel>{description_xml}
    <sharingModel>{sharing_model}</sharingModel>{externe}
{name_field_xml}
    <enableActivities>{oui("enable_activities")}</enableActivities>
    <enableHistory>{str(historique).lower()}</enableHistory>
    <enableReports>{oui("enable_reports")}</enableReports>
    <enableSearch>{oui("enable_search")}</enableSearch>
</CustomObject>"""
        
        return xml
    
    def _field_to_xml(self, op: Dict, historique: bool = False) -> Optional[str]:
        """Opération create_field → XML (`champs_metadonnees`, 24/12/2026). None : champ impossible à écrire."""
        return champs_metadonnees.champ_xml(op, historique)

    def _generate_validation_rule(self, op: Dict, temp_dir: str) -> None:
        """Génère un fichier validation rule."""
        obj_name = normaliser_objet(op.get("object", ""))
        
        rule_name = op.get("api_name", op.get("name", ""))
        
        # Créer répertoire
        vr_dir = Path(temp_dir) / "force-app" / "main" / "default" / "objects" / obj_name / "validationRules"
        vr_dir.mkdir(parents=True, exist_ok=True)
        
        active = op.get("active", True)
        error_condition = op.get("error_condition_formula", op.get("formula", "false"))
        error_message = op.get("error_message", "Validation error")
        error_field = op.get("error_field") or op.get("error_display_field")
        error_field_xml = f"\n    <errorDisplayField>{_x(error_field)}</errorDisplayField>" if error_field else ""
        active = active in (True, "true", "True", 1)
        
        xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<ValidationRule xmlns="http://soap.sforce.com/2006/04/metadata">
    <fullName>{rule_name}</fullName>
    <active>{str(active).lower()}</active>
    <errorConditionFormula>{_x(error_condition)}</errorConditionFormula>{error_field_xml}
    <errorMessage>{_x(error_message)}</errorMessage>
</ValidationRule>"""
        
        vr_file = vr_dir / f"{rule_name}.validationRule-meta.xml"
        vr_file.write_text(xml, encoding="utf-8")
        logger.info(f"[SFAdmin] Generated: {vr_file.name}")
        self.created_components.append({"type": "ValidationRule", "name": f"{obj_name}.{rule_name}"})
    
    def _create_sfdx_project(self, temp_dir: str) -> None:
        """Crée le fichier sfdx-project.json."""
        project_json = {
            "packageDirectories": [{"path": "force-app", "default": True}],
            "sourceApiVersion": self._version_api(self.execution_id)
        }
        
        project_file = Path(temp_dir) / "sfdx-project.json"
        project_file.write_text(json.dumps(project_json, indent=2), encoding="utf-8")
        # Les tests Jest restent au depot : Salesforce ne les accepte pas.
        (Path(temp_dir) / ".forceignore").write_text("**/__tests__/**\n**/jsconfig.json\n**/.eslintrc.json\n", encoding="utf-8")
        logger.info("[SFAdmin] Created sfdx-project.json")
    

    def _instance_de_l_org(self) -> str:
        """Demande a SFDX l'URL d'instance reelle de l'org cible.

        Le garde-fou anti-production a besoin de l'instance, pas seulement du
        nom d'utilisateur : c'est l'URL qui porte les marqueurs (sandbox,
        develop, scratch...). Sans elle, toute cible serait refusee.
        """
        try:
            r = subprocess.run(
                ["sf", "org", "display", "--target-org", self.target_org, "--json"],
                capture_output=True, text=True, timeout=60, env=self.env,
            )
            if r.returncode == 0 and r.stdout:
                return (json.loads(r.stdout).get("result", {})
                        .get("instanceUrl", "") or "")
        except Exception as e:
            logger.warning(f"[SFAdmin] Instance de l'org indeterminable : {e}")
        return ""

    def _completer_valeurs_standard(self, temp_dir: str) -> Optional[str]:
        """BUILD 205 : une liste de valeurs standard (`AccountType`…) se déploie en entier. Raj ne connaît que les
        valeurs à ajouter : celles de l'org sont relues et gardées. Lecture impossible → refus dit, rien n'est déployé."""
        for fichier in sorted(Path(temp_dir).glob("force-app/main/default/standardValueSets/*.standardValueSet-meta.xml")):
            nom = fichier.name.split(".")[0]
            with tempfile.TemporaryDirectory() as lecture:
                self._create_sfdx_project(lecture)
                (Path(lecture) / "force-app" / "main" / "default").mkdir(parents=True)
                try:
                    r = subprocess.run(
                        ["sf", "project", "retrieve", "start", "--metadata", f"StandardValueSet:{nom}",
                         "--target-org", self.target_org, "--json"],
                        cwd=lecture, capture_output=True, text=True, timeout=300, env=self.env)
                    lus = list(Path(lecture).rglob(fichier.name))
                    if r.returncode != 0 or not lus:
                        raise RuntimeError((r.stdout or r.stderr or "aucun fichier rendu")[:300])
                    fichier.write_text(champs_metadonnees.valeurs_standard(
                        fichier.read_text(encoding="utf-8"), lus[0].read_text(encoding="utf-8")), encoding="utf-8")
                except Exception as e:  # noqa: BLE001 — toute panne = refus
                    message = (f"Valeurs existantes de {nom} illisibles dans l'org : deploiement refuse, il les "
                               f"desactiverait ({e})")
                    logger.error(f"[SFAdmin] {message}")
                    return message
        return None

    def _deploy_via_sfdx(self, temp_dir: str) -> DeployResult:
        """Déploie les métadonnées via SFDX CLI."""

        # ── SEC-08 (vague 1 / file A) : garde commune AVANT la garde locale ──
        # GARDE-PROD-001 ci-dessous se contente d'une sous-chaine (`--` dans un
        # alias) comme preuve de non-production. Un alias vient de l'appelant :
        # ce n'est pas une preuve. La garde commune ferme d'abord toutes les
        # ecritures (ouverture Free + Pro), puis exigera un resultat d'org
        # authentifie le jour ou elles rouvriront.
        from app.utils.build_guard import (
            SalesforceOrgNonVerifiee,
            SalesforceWritesDisabled,
            ensure_salesforce_write_allowed,
        )

        try:
            ensure_salesforce_write_allowed(self.target_org, **({"env": self.env} if self.env else {}))
        except (SalesforceWritesDisabled, SalesforceOrgNonVerifiee) as refus:
            logger.error(f"[SFAdmin] {refus}")
            return DeployResult(success=False, errors=[str(refus)], components_deployed=0)

        # ── GARDE-PROD-001 : refus absolu de déployer en production ──
        instance = getattr(self, "instance_url", "") or self._instance_de_l_org()
        if org_est_productive(self.target_org, instance):
            message = (
                f"DÉPLOIEMENT REFUSÉ — la cible '{self.target_org}' n'est pas "
                f"identifiable comme un sandbox ou une org de développement. "
                f"Digital·Humans ne déploie jamais en production : la livraison "
                f"s'arrête au sandbox, le client promeut ensuite lui-même. "
                f"Si cette org est bien un sandbox, ajoutez son marqueur à "
                f"Instance interrogee : '{instance or 'indeterminable'}'. "
                f"Si cette org est bien un sandbox, ajoutez son marqueur a "
                f"MARQUEURS_NON_PRODUCTION plutôt que de contourner ce garde-fou."
            )
            logger.error(f"[SFAdmin] {message}")
            return DeployResult(
                success=False,
                errors=[message],
                components_deployed=0,
            )
        logger.info(
            f"[SFAdmin] Cible vérifiée non-productive : {self.target_org}"
        )
        refus_valeurs = self._completer_valeurs_standard(temp_dir)
        if refus_valeurs:
            return DeployResult(success=False, errors=[refus_valeurs], components_deployed=0)

        # ── VALIDATION-XML-001 (08/08/2026) ────────────────────────────────
        # Angle mort identifie par Sam : Elena relit le PLAN de Raj, mais le XML
        # est genere APRES sa revue. Les quatre echecs du 08/08 vivaient tous
        # dans cet interstice — trop tard pour Elena, trop tot pour Salesforce.
        # On valide donc le XML AVANT de deployer : "--dry-run" fait verifier
        # les metadonnees par Salesforce sans rien ecrire. Cout : un aller-retour
        # reseau, aucun appel de modele. Si la validation echoue, on renvoie
        # l'erreur telle quelle sans avoir touche a l'org.
        cmd_validation = [
            "sf", "project", "deploy", "start",
            "--source-dir", "force-app",
            "--target-org", self.target_org,
            "--dry-run",
            "--json",
        ]
        try:
            v = subprocess.run(
                cmd_validation, cwd=temp_dir, capture_output=True,
                text=True, timeout=600, env=self.env,
            )
            if v.returncode != 0:
                detail = json.loads(v.stdout or "{}") if v.stdout else {}
                erreurs = []
                for e in _composants_refuses(detail):
                    erreurs.append(f"{e['file'] or '?'}: {e['issue']}")
                if not erreurs:
                    erreurs = [(v.stderr or v.stdout or "validation echouee")[:400]]
                logger.error(f"[SFAdmin] Validation XML echouee : {erreurs[:5]}")
                return DeployResult(
                    success=False,
                    errors=["VALIDATION AVANT DEPLOIEMENT — rien n'a ete ecrit dans l'org."]
                           + erreurs,
                    components_deployed=0,
                    component_failures=_composants_refuses(detail),
                )
            logger.info("[SFAdmin] Validation XML reussie — deploiement autorise")
        except subprocess.TimeoutExpired:
            logger.warning("[SFAdmin] Validation XML expiree — on tente le deploiement")
        except Exception as e:
            logger.warning(f"[SFAdmin] Validation XML impossible ({e}) — on tente le deploiement")

        cmd = [
            "sf", "project", "deploy", "start",
            "--source-dir", "force-app",
            "--target-org", self.target_org,
            "--json"
        ]
        
        logger.info(f"[SFAdmin] Deploying from {temp_dir}")
        logger.info(f"[SFAdmin] Command: {' '.join(cmd)}")
        
        try:
            result = subprocess.run(
                cmd,
                cwd=temp_dir,
                capture_output=True,
                text=True,
                env=self.env,
                timeout=600  # B9 : du code aussi passe par ici, 120 s ne suffisaient qu'au modele de donnees
            )
            
            # Parse JSON response
            try:
                response = json.loads(result.stdout)
            except json.JSONDecodeError:
                logger.error(f"[SFAdmin] Invalid JSON response: {result.stdout[:500]}")
                return DeployResult(
                    success=False,
                    errors=[f"Invalid SFDX response: {result.stderr or result.stdout[:200]}"]
                )
            
            if response.get("status") == 0 and response.get("result", {}).get("success"):
                deploy_result = response["result"]
                
                return DeployResult(
                    success=True,
                    components_deployed=deploy_result.get("numberComponentsDeployed", 0),
                    components_failed=deploy_result.get("numberComponentErrors", 0),
                    created_components=self.created_components,
                    deploy_id=deploy_result.get("id")
                )
            else:
                # Extract errors
                errors = []
                deploy_result = response.get("result", {})
                
                for failure in deploy_result.get("details", {}).get("componentFailures", []):
                    errors.append(f"{failure.get('fullName')}: {failure.get('problem')}")
                
                if not errors:
                    errors = [response.get("message", "Unknown deployment error")]
                
                logger.error(f"[SFAdmin] Deployment failed: {errors}")
                
                return DeployResult(
                    success=False,
                    components_deployed=deploy_result.get("numberComponentsDeployed", 0),
                    components_failed=deploy_result.get("numberComponentErrors", 0),
                    errors=errors,
                    component_failures=_composants_refuses(response),
                )
                
        except subprocess.TimeoutExpired:
            return DeployResult(success=False, errors=["Deployment timeout (600s)"])
        except Exception as e:
            return DeployResult(success=False, errors=[str(e)])


    # ═══════════════════════════════════════════════════════════════
    # OPÉRATIONS PHASE 1 SUPPLÉMENTAIRES
    # ═══════════════════════════════════════════════════════════════
    
    def _generate_list_view(self, op: Dict, temp_dir: str) -> None:
        """Génère un ListView pour un objet."""
        obj_name = normaliser_objet(op.get("object", ""))
        
        api_name = op.get("api_name", "All")
        label = op.get("label", api_name)
        columns = op.get("columns", [])
        filter_scope = op.get("filter_scope", "Everything")
        
        # Filtrer "Name" - pour custom objects, utiliser OBJECT_NAME au lieu de Name
        # Le champ Name standard n'est pas accessible directement dans les ListViews custom
        # 205 : le nom disparaissait de la vue ; sur un objet personnalise, sa colonne s'ecrit NAME.
        perso = obj_name.endswith("__c")
        filtered_columns = [champs_metadonnees.colonne_de_vue(col) if perso else col for col in columns
                            if str(col).upper() != "NAME" or obj_name.endswith("__c")]
        
        list_views_dir = Path(temp_dir) / "force-app" / "main" / "default" / "objects" / obj_name / "listViews"
        list_views_dir.mkdir(parents=True, exist_ok=True)
        
        filtres_xml = "".join(
            f"\n    <filters>\n        <field>{_x(champs_metadonnees.colonne_de_vue(f.get('field')) if perso else f.get('field'))}</field>\n        "
            f"<operation>{_x(f.get('operation') or 'equals')}</operation>\n        <value>{_x(f.get('value'))}</value>\n    </filters>"
            for f in op.get("filters") or [])
        if op.get("boolean_filter"):
            filtres_xml = f"\n    <booleanFilter>{_x(op['boolean_filter'])}</booleanFilter>" + filtres_xml
        columns_xml = "\n".join([f"    <columns>{_x(col)}</columns>" for col in filtered_columns])
        
        xml_content = f'''<?xml version="1.0" encoding="UTF-8"?>
<ListView xmlns="http://soap.sforce.com/2006/04/metadata">
    <fullName>{api_name}</fullName>
    <label>{_x(label)}</label>
{columns_xml}
    <filterScope>{filter_scope}</filterScope>{filtres_xml}
</ListView>'''
        
        filepath = list_views_dir / f"{api_name}.listView-meta.xml"
        filepath.write_text(xml_content)
        self.created_components.append({"type": "ListView", "name": f"{obj_name}.{api_name}"})
        logger.info(f"[SFAdmin] Generated ListView: {obj_name}.{api_name}")

    # ═══════════════════════════════════════════════════════════════
    # OPÉRATIONS PHASE 4 (AUTOMATION)
    # ═══════════════════════════════════════════════════════════════
    
    def _generate_flow(self, op: Dict, temp_dir: str) -> None:
        """Génère un Flow (structure de base)."""
        api_name = op.get("api_name", "")
        flow_type = op.get("flow_type", "AutoLaunchedFlow")
        description = op.get("description", "")
        
        flows_dir = Path(temp_dir) / "force-app" / "main" / "default" / "flows"
        flows_dir.mkdir(parents=True, exist_ok=True)
        
        xml_content = f'''<?xml version="1.0" encoding="UTF-8"?>
<Flow xmlns="http://soap.sforce.com/2006/04/metadata">
    <apiVersion>{self._version_api(self.execution_id)}</apiVersion>
    <description>{_x(description)}</description>
    <interviewLabel>{_x(api_name)}</interviewLabel>
    <label>{_x(op.get("label", api_name))}</label>
    <processType>{flow_type}</processType>
    <status>Draft</status>
</Flow>'''
        
        filepath = flows_dir / f"{api_name}.flow-meta.xml"
        filepath.write_text(xml_content)
        self.created_components.append({"type": "Flow", "name": api_name})
        logger.info(f"[SFAdmin] Generated Flow: {api_name} ({flow_type})")

    def _generate_approval_process(self, op: Dict, temp_dir: str) -> None:
        """Génère un Approval Process."""
        obj_name = op.get("object", "")
        api_name = op.get("api_name", "")
        entry_criteria = op.get("entry_criteria", "true")
        
        approvals_dir = Path(temp_dir) / "force-app" / "main" / "default" / "approvalProcesses"
        approvals_dir.mkdir(parents=True, exist_ok=True)
        
        xml_content = f'''<?xml version="1.0" encoding="UTF-8"?>
<ApprovalProcess xmlns="http://soap.sforce.com/2006/04/metadata">
    <active>false</active>
    <allowRecall>true</allowRecall>
    <allowedSubmitters>
        <type>owner</type>
    </allowedSubmitters>
    <description>{_x(op.get("description", ""))}</description>
    <entryCriteria>
        <formula>{_x(entry_criteria)}</formula>
    </entryCriteria>
    <finalApprovalRecordLock>true</finalApprovalRecordLock>
    <finalRejectionRecordLock>false</finalRejectionRecordLock>
    <label>{_x(op.get("label", api_name))}</label>
    <showApprovalHistory>true</showApprovalHistory>
</ApprovalProcess>'''
        
        filepath = approvals_dir / f"{obj_name}.{api_name}.approvalProcess-meta.xml"
        filepath.write_text(xml_content)
        self.created_components.append({"type": "ApprovalProcess", "name": f"{obj_name}.{api_name}"})
        logger.info(f"[SFAdmin] Generated ApprovalProcess: {obj_name}.{api_name}")

    # ═══════════════════════════════════════════════════════════════
    # OPÉRATIONS PHASE 5 (SECURITY)
    # ═══════════════════════════════════════════════════════════════
    
    def _generate_permission_set(self, op: Dict, temp_dir: str) -> None:
        """Génère un Permission Set."""
        api_name = op.get("api_name", "")
        label = op.get("label", api_name)
        description = op.get("description", "")
        object_permissions = op.get("object_permissions", [])
        field_permissions = op.get("field_permissions", [])
        
        perm_sets_dir = Path(temp_dir) / "force-app" / "main" / "default" / "permissionsets"
        perm_sets_dir.mkdir(parents=True, exist_ok=True)
        
        # 23/12/2026 : seul `allowCreate` etait lu, avec « oui » par defaut, alors que le prompt de Raj
        # demande `allow_create`. Un ensemble en lecture seule recevait donc creation et modification.
        # Toutes les ecritures sont lues ; un droit qui n'est pas accorde explicitement est refuse.
        def accorde(perm: Dict, *cles: str) -> str:
            return "true" if any(perm.get(c) in (True, "true", "True") for c in cles) else "false"

        obj_perms_xml = ""
        for obj_perm in object_permissions:
            d = {
                "allowCreate": accorde(obj_perm, "allow_create", "allowCreate", "create"),
                "allowDelete": accorde(obj_perm, "allow_delete", "allowDelete", "delete"),
                "allowEdit": accorde(obj_perm, "allow_edit", "allowEdit", "edit"),
                "allowRead": accorde(obj_perm, "allow_read", "allowRead", "read"),
                "modifyAllRecords": accorde(obj_perm, "modify_all", "modifyAllRecords", "modify_all_records"),
                "viewAllRecords": accorde(obj_perm, "view_all", "viewAllRecords", "view_all_records"),
            }
            if "true" not in d.values():
                continue  # Salesforce refuse un objet sans aucun droit
            obj_perms_xml += f'''
    <objectPermissions>
        <allowCreate>{d["allowCreate"]}</allowCreate>
        <allowDelete>{d["allowDelete"]}</allowDelete>
        <allowEdit>{d["allowEdit"]}</allowEdit>
        <allowRead>{d["allowRead"]}</allowRead>
        <modifyAllRecords>{d["modifyAllRecords"]}</modifyAllRecords>
        <object>{obj_perm.get("object", "")}</object>
        <viewAllRecords>{d["viewAllRecords"]}</viewAllRecords>
    </objectPermissions>'''
        
        field_perms_xml = ""
        for field_perm in field_permissions:
            champ = str(field_perm.get("field", ""))
            if "." not in champ and field_perm.get("object"):
                champ = f"{field_perm['object']}.{champ}"
            modifiable = accorde(field_perm, "editable", "edit")
            lisible = "true" if modifiable == "true" else accorde(field_perm, "readable", "read")
            field_perms_xml += f'''
    <fieldPermissions>
        <editable>{modifiable}</editable>
        <field>{champ}</field>
        <readable>{lisible}</readable>
    </fieldPermissions>'''
        
        # 205 : acces aux classes, onglets, applications et droits generaux etaient perdus sans un mot.
        autres_xml = ""
        for c in op.get("class_accesses") or []:
            nom = c.get("class") or c.get("apex_class") or c.get("apexClass") if isinstance(c, dict) else c
            ouvert = c.get("enabled", True) in champs_metadonnees.VRAIS if isinstance(c, dict) else True
            autres_xml += (f"\n    <classAccesses>\n        <apexClass>{_x(nom)}</apexClass>\n        "
                           f"<enabled>{str(ouvert).lower()}</enabled>\n    </classAccesses>")
        for a in op.get("application_visibilities") or []:
            nom = a.get("application") if isinstance(a, dict) else a
            vis = a.get("visible", True) in champs_metadonnees.VRAIS if isinstance(a, dict) else True
            autres_xml += (f"\n    <applicationVisibilities>\n        <application>{_x(nom)}</application>\n        "
                           f"<visible>{str(vis).lower()}</visible>\n    </applicationVisibilities>")
        for t in op.get("tab_settings") or []:
            nom = t.get("tab") if isinstance(t, dict) else t
            vis = str(t.get("visibility") or "Visible") if isinstance(t, dict) else "Visible"
            autres_xml += (f"\n    <tabSettings>\n        <tab>{_x(nom)}</tab>\n        "
                           f"<visibility>{'None' if vis in ('None', 'Hidden') else 'Available' if vis == 'Available' else 'Visible'}"
                           "</visibility>\n    </tabSettings>")
        for c in op.get("custom_permissions") or []:
            nom = c.get("name") if isinstance(c, dict) else c
            autres_xml += ("\n    <customPermissions>\n        <enabled>true</enabled>\n        "
                           f"<name>{_x(nom)}</name>\n    </customPermissions>")
        for u in op.get("user_permissions") or []:
            nom = u.get("name") if isinstance(u, dict) else u
            ouvert = u.get("enabled", True) in champs_metadonnees.VRAIS if isinstance(u, dict) else True
            autres_xml += (f"\n    <userPermissions>\n        <enabled>{str(ouvert).lower()}</enabled>\n        "
                           f"<name>{_x(nom)}</name>\n    </userPermissions>")
        if op.get("license"):
            autres_xml += f"\n    <license>{_x(op['license'])}</license>"

        xml_content = f'''<?xml version="1.0" encoding="UTF-8"?>
<PermissionSet xmlns="http://soap.sforce.com/2006/04/metadata">
    <description>{_x(description)}</description>
    <hasActivationRequired>false</hasActivationRequired>
    <label>{_x(label)}</label>{obj_perms_xml}{field_perms_xml}{autres_xml}
</PermissionSet>'''
        
        filepath = perm_sets_dir / f"{api_name}.permissionset-meta.xml"
        filepath.write_text(xml_content)
        self.created_components.append({"type": "PermissionSet", "name": api_name})
        logger.info(f"[SFAdmin] Generated PermissionSet: {api_name}")

    def _generate_page_layout(self, op: Dict, temp_dir: str) -> None:
        """Génère un Page Layout."""
        obj_name = normaliser_objet(op.get("object", ""))
        
        api_name = op.get("api_name", f"{obj_name}-Layout")
        sections = op.get("sections", [])
        
        layouts_dir = Path(temp_dir) / "force-app" / "main" / "default" / "layouts"
        layouts_dir.mkdir(parents=True, exist_ok=True)
        
        sections_xml = ""
        for section in sections:
            section_label = section.get("label", "Information")
            fields = section.get("fields", [])
            
            items_xml = ""
            # Renamed loop var from `field` to `field_name` to avoid shadowing
            # `dataclasses.field` imported at top of module (ruff F402).
            for field_name in fields:
                # Name field doit être Readonly pour les custom objects
                behavior = "Readonly" if field_name.upper() == "NAME" else "Edit"
                items_xml += f'''
            <layoutItems>
                <behavior>{behavior}</behavior>
                <field>{field_name}</field>
            </layoutItems>'''
            
            sections_xml += f'''
    <layoutSections>
        <customLabel>true</customLabel>
        <detailHeading>true</detailHeading>
        <editHeading>true</editHeading>
        <label>{_x(section_label)}</label>
        <layoutColumns>{items_xml}
        </layoutColumns>
        <layoutColumns/>
        <style>TwoColumnsLeftToRight</style>
    </layoutSections>'''
        
        xml_content = f'''<?xml version="1.0" encoding="UTF-8"?>
<Layout xmlns="http://soap.sforce.com/2006/04/metadata">{sections_xml}
    <showEmailCheckbox>false</showEmailCheckbox>
    <showRunAssignmentRulesCheckbox>false</showRunAssignmentRulesCheckbox>
    <showSubmitAndAttachButton>false</showSubmitAndAttachButton>
</Layout>'''
        
        filepath = layouts_dir / f"{obj_name}-{api_name}.layout-meta.xml"
        filepath.write_text(xml_content)
        self.created_components.append({"type": "Layout", "name": f"{obj_name}-{api_name}"})
        logger.info(f"[SFAdmin] Generated Layout: {obj_name}-{api_name}")

    def _generate_sharing_rule(self, op: Dict, temp_dir: str) -> None:
        """Génère une Sharing Rule."""
        obj_name = normaliser_objet(op.get("object", ""))
        
        api_name = op.get("api_name", "")
        access_level = op.get("access_level", "Read")
        
        sharing_dir = Path(temp_dir) / "force-app" / "main" / "default" / "sharingRules"
        sharing_dir.mkdir(parents=True, exist_ok=True)
        
        xml_content = f'''<?xml version="1.0" encoding="UTF-8"?>
<SharingRules xmlns="http://soap.sforce.com/2006/04/metadata">
    <sharingCriteriaRules>
        <fullName>{api_name}</fullName>
        <accessLevel>{access_level}</accessLevel>
        <label>{_x(op.get("label", api_name))}</label>
        <sharedTo>
            <allInternalUsers></allInternalUsers>
        </sharedTo>
    </sharingCriteriaRules>
</SharingRules>'''
        
        filepath = sharing_dir / f"{obj_name}.sharingRules-meta.xml"
        filepath.write_text(xml_content)
        self.created_components.append({"type": "SharingRule", "name": f"{obj_name}.{api_name}"})
        logger.info(f"[SFAdmin] Generated SharingRule: {obj_name}.{api_name}")

    # ═══════════════════════════════════════════════════════════════
    # METADONNEES PERSONNALISEES ET ONGLETS (15/11/2026, BUILD exec 185)
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def _valeur_cmt_xml(valeur) -> str:
        if valeur is None:
            return '<value xsi:nil="true"/>'
        if isinstance(valeur, bool):
            return f'<value xsi:type="xsd:boolean">{str(valeur).lower()}</value>'
        if isinstance(valeur, (int, float)):
            return f'<value xsi:type="xsd:double">{valeur}</value>'
        return f'<value xsi:type="xsd:string">{_x(valeur)}</value>'

    def _generate_custom_metadata_record(self, op: Dict, temp_dir: str) -> None:
        """Genere un enregistrement de type de metadonnees personnalisees.

        Ces operations etaient abandonnees sans trace : les 10 regles de
        scoring du BUILD exec 185 n'auraient jamais atteint l'org.
        """
        type_name = op.get("object", "")
        developer_name = op.get("developer_name") or op.get("api_name") or ""
        if not type_name.endswith("__mdt") or not developer_name:
            logger.warning(f"[SFAdmin] Enregistrement de metadonnees incomplet — ignore : {type_name}.{developer_name}")
            self.operations_ignorees.append({"type": "create_custom_metadata_record", "name": f"{type_name}.{developer_name}"})
            return
        base = type_name[:-len("__mdt")]
        label = (op.get("label") or developer_name)[:40]
        values = op.get("values") or {}
        if isinstance(values, list):
            values = {v.get("field"): v.get("value") for v in values if isinstance(v, dict) and v.get("field")}
        lignes = "".join(
            f"\n    <values>\n        <field>{_x(champ)}</field>\n        {self._valeur_cmt_xml(valeur)}\n    </values>"
            for champ, valeur in values.items()
        )
        xml_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<CustomMetadata xmlns="http://soap.sforce.com/2006/04/metadata" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema">
    <label>{_x(label)}</label>
    <protected>false</protected>{lignes}
</CustomMetadata>"""
        cm_dir = Path(temp_dir) / "force-app" / "main" / "default" / "customMetadata"
        cm_dir.mkdir(parents=True, exist_ok=True)
        filepath = cm_dir / f"{base}.{developer_name}.md-meta.xml"
        filepath.write_text(xml_content, encoding="utf-8")
        self.created_components.append({"type": "CustomMetadata", "name": f"{base}.{developer_name}"})
        logger.info(f"[SFAdmin] Generated CustomMetadata: {base}.{developer_name}")

    def _generate_tab(self, op: Dict, temp_dir: str) -> None:
        """Genere l'onglet d'un objet personnalise."""
        obj_name = normaliser_objet(op.get("object") or op.get("api_name") or "")
        if not obj_name.endswith("__c"):
            logger.warning(f"[SFAdmin] Onglet sur un objet non personnalise — ignore : {obj_name}")
            self.operations_ignorees.append({"type": "create_tab", "name": obj_name})
            return
        motif = op.get("motif") or "Custom57: Building"
        if not re.match(r"^Custom\d+: [A-Za-z ]+$", str(motif)):
            motif = "Custom57: Building"
        xml_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<CustomTab xmlns="http://soap.sforce.com/2006/04/metadata">
    <customObject>true</customObject>
    <motif>{_x(motif)}</motif>
</CustomTab>"""
        tabs_dir = Path(temp_dir) / "force-app" / "main" / "default" / "tabs"
        tabs_dir.mkdir(parents=True, exist_ok=True)
        filepath = tabs_dir / f"{obj_name}.tab-meta.xml"
        filepath.write_text(xml_content, encoding="utf-8")
        self.created_components.append({"type": "CustomTab", "name": obj_name})
        logger.info(f"[SFAdmin] Generated CustomTab: {obj_name}")


# Factory function pour créer le service depuis un project_id
async def create_sf_admin_service(project_id: int, db,
                                  execution_id=None) -> Optional[SFAdminService]:
    """
    Crée un SFAdminService pour un projet.
    
    Args:
        project_id: ID du projet
        db: Session DB
        
    Returns:
        SFAdminService configuré ou None si pas de config SF
    """
    from sqlalchemy import text
    
    result = db.execute(
        text("SELECT sf_username FROM projects WHERE id = :id"),
        {"id": project_id}
    ).fetchone()
    
    if not result or not result.sf_username:
        logger.warning(f"[SFAdmin] No Salesforce config for project {project_id}")
        return None
    
    return SFAdminService(target_org=result.sf_username, execution_id=execution_id)
