"""Champs et objets du plan JSON de Raj, traduits en métadonnées Salesforce (BUILD de la 205, 24/12/2026).

Constat, phase 1 de la 205, plan correct de Raj refusé ou dénaturé par NOTRE traduction :
- `required` écrit sur un Master-Detail, `delete_constraint` ignoré sur un Lookup obligatoire → refus ;
- `Formula` traduit en `Text` : le champ serait parti en simple texte vide, sans aucune erreur ;
- unicité, identifiant externe, historique, aide, format d'auto-numéro, filtre de recherche : perdus sans un mot.

Règle : un type ou un attribut que ce module ne sait pas écrire est refusé avant Elena (`defauts`), avec la
demande d'un fichier XML. Rien n'est remplacé ni abandonné en silence. Module pur (aucun appel réseau).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape

NS = "http://soap.sforce.com/2006/04/metadata"
VRAIS = (True, "true", "True", 1)

TYPES = {"Text": "Text", "TextArea": "TextArea", "LongTextArea": "LongTextArea", "RichTextArea": "Html",
         "Html": "Html", "Number": "Number", "Currency": "Currency", "Percent": "Percent", "Date": "Date",
         "DateTime": "DateTime", "Time": "Time", "Checkbox": "Checkbox", "Email": "Email", "Phone": "Phone",
         "Url": "Url", "Picklist": "Picklist", "MultiselectPicklist": "MultiselectPicklist", "Lookup": "Lookup",
         "MasterDetail": "MasterDetail", "AutoNumber": "AutoNumber", "Formula": "Formula", "Summary": "Summary"}
TYPES_FORMULE = frozenset({"Text", "Number", "Currency", "Percent", "Date", "DateTime", "Checkbox", "Time"})
#: Autres écritures d'un même type (« Roll-Up Summary », « MultiPicklist »…), sans espace ni tiret, en minuscules.
_ALIAS = {"rollupsummary": "Summary", "rollup": "Summary", "multipicklist": "MultiselectPicklist",
          "multiselect": "MultiselectPicklist", "longtext": "LongTextArea", "richtext": "Html", "url": "Url"}

_COMMUNS_OP = {"order", "type", "api_name", "object", "description", "label"}
_CHAMP = _COMMUNS_OP | {
    "field_type", "required", "length", "precision", "scale", "values", "picklist_values", "restricted", "sorted",
    "default_value", "defaultValue", "visible_lines", "reference_to", "relationship_name", "relationship_label",
    "delete_constraint", "reparentable_master_detail", "write_requires_master_read", "unique", "external_id",
    "case_sensitive", "inline_help_text", "help_text", "track_history", "formula", "return_type", "blank_as",
    "display_format", "starting_number", "summary_operation", "summary_foreign_key", "summarized_field",
    "summary_filters", "lookup_filter"}
_OBJET = _COMMUNS_OP | {
    "plural_label", "sharing_model", "name_field_type", "name_field_label", "name_field_format", "auto_number_format",
    "display_format", "deployment_status", "enable_history", "enable_reports", "enable_search", "enable_activities",
    "visibility", "starting_number", "external_sharing_model", "history_tracked_standard_fields"}
_REGLE = _COMMUNS_OP | {"active", "formula", "error_condition_formula", "error_message", "error_field",
                        "error_display_field", "name"}
_VUE = _COMMUNS_OP | {"columns", "filter_scope", "filters", "boolean_filter"}
_ENSEMBLE = _COMMUNS_OP | {"object_permissions", "field_permissions", "class_accesses", "tab_settings",
                           "application_visibilities", "user_permissions", "custom_permissions", "license"}
ATTRIBUTS = {"create_object": _OBJET, "create_field": _CHAMP, "create_validation_rule": _REGLE,
             "complex_validation_rule": _REGLE, "create_list_view": _VUE, "create_permission_set": _ENSEMBLE}
#: Écrits jusqu'ici comme des coquilles vides (flow sans étape, partage sans critère, approbation sans étape) ou
#: jamais écrits (type d'enregistrement) : ces composants passent par un fichier XML.
XML_SEULEMENT = {"create_flow": "flows/<Name>.flow-meta.xml",
                 "create_approval_process": "approvalProcesses/<Object>.<Name>.approvalProcess-meta.xml",
                 "create_sharing_rule": "sharingRules/<Object>.sharingRules-meta.xml",
                 "create_record_type": "objects/<Object>/recordTypes/<Name>.recordType-meta.xml"}


#: Colonnes système d'une vue sur un objet personnalisé : leur nom n'est pas celui du champ (BUILD 205 : « Could not
#: resolve list view column: OwnerId »).
_COLONNES_VUE = {"OWNERID": "OWNER.ALIAS", "OWNER": "OWNER.ALIAS", "CREATEDDATE": "CREATED_DATE", "CREATEDBYID": "CREATEDBY_USER",
                 "LASTMODIFIEDDATE": "LAST_UPDATE", "LASTMODIFIEDBYID": "UPDATEDBY_USER", "NAME": "NAME"}


def colonne_de_vue(nom: Any) -> str:
    return _COLONNES_VUE.get(str(nom).strip().upper(), str(nom))


def _colonnes_des_vues(xml: str) -> str:
    if "<ListView" not in xml or "__c</columns>" not in xml:  # objet standard : ses colonnes ont d'autres noms
        return xml
    return re.sub(r"<(columns|field)>(\w+)</\1>", lambda m: f"<{m[1]}>{colonne_de_vue(m[2])}</{m[1]}>", xml)


def _x(v: Any) -> str:
    return "" if v is None else escape(str(v))


def _vrai(v: Any) -> bool:
    return v in VRAIS


def type_champ(op: Dict[str, Any]) -> Optional[str]:
    """Type connu de l'opération, ou None."""
    brut = str(op.get("field_type") or "Text").strip()
    if brut in TYPES:
        return brut
    cle = "".join(c for c in brut.lower() if c.isalpha())
    return next((t for t in TYPES if t.lower() == cle), _ALIAS.get(cle))


def _valeurs(op: Dict[str, Any]) -> List[Dict[str, Any]]:
    sortie = []
    defaut = op.get("default_value", op.get("defaultValue"))
    for v in op.get("values") or op.get("picklist_values") or []:
        d = v if isinstance(v, dict) else {"api_name": str(v)}
        plein = d.get("api_name") or d.get("fullName") or d.get("value") or ""
        if plein:
            sortie.append({"nom": plein, "label": d.get("label") or plein,
                           "defaut": _vrai(d.get("default")) or (defaut is not None and str(defaut) == str(plein))})
    return sortie


def defauts(operations: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Ce que la traduction ne saurait pas écrire fidèlement : `{file, issue}` par défaut."""
    sortie: List[Dict[str, str]] = []

    def noter(op, texte):
        nom = str(op.get("api_name") or op.get("developer_name") or op.get("label") or "")
        sortie.append({"severity": "critical", "file": f"{op['object']}.{nom}" if op.get("object") else nom,
                       "issue": texte})

    for op in operations or []:
        t = op.get("type")
        if t in XML_SEULEMENT:
            noter(op, f"{t} cannot be written from JSON: return the XML file force-app/main/default/{XML_SEULEMENT[t]}")
            continue
        inconnus = sorted(k for k, v in op.items() if k not in ATTRIBUTS.get(t, op) and v not in (None, "", [], {}, False))
        if inconnus:
            noter(op, f"attribute(s) not supported in the JSON plan: {', '.join(inconnus)}. Accepted names: "
                      f"{', '.join(sorted(ATTRIBUTS[t]))}. Otherwise return this component as an XML file")
        if t == "create_custom_metadata_record" and not str(op.get("object") or "").endswith("__mdt"):
            noter(op, "create_custom_metadata_record only writes a record of a custom metadata type (\"object\": "
                      "\"Rule__mdt\"). Return this component as an XML file, in a ```xml block whose first line is its path, "
                      "e.g. // FILE: force-app/main/default/quickActions/Object__c.Action.quickAction-meta.xml, "
                      "flexipages/Page.flexipage-meta.xml, notificationtypes/Alert.notiftype-meta.xml")
        if t != "create_field":
            continue
        type_ = type_champ(op)
        if type_ is None:
            noter(op, f"unknown field_type {op.get('field_type')!r}")
        elif type_ in ("Picklist", "MultiselectPicklist") and not _valeurs(op):
            noter(op, "a picklist needs its values")
        elif type_ == "Formula" and not op.get("formula"):
            noter(op, "a formula field needs `formula`")
        elif type_ == "Formula" and op.get("return_type") not in TYPES_FORMULE:
            noter(op, f"`return_type` must be one of {', '.join(sorted(TYPES_FORMULE))}")
        elif type_ in ("Lookup", "MasterDetail") and not op.get("reference_to"):
            noter(op, "`reference_to` is missing")
        elif type_ == "Summary" and not (op.get("summary_foreign_key") and op.get("summary_operation")
                                         and (op.get("summarized_field") or op.get("summary_operation") == "count")):
            noter(op, "a Summary field needs summary_operation (sum|count|min|max), summary_foreign_key "
                      "(Child__c.Parent__c) and summarized_field (Child__c.Amount__c, except for count)")
    return sortie


def _optionnel(f: Dict[str, Any]) -> Any:
    return next((f[c] for c in ("optional", "is_optional", "isOptional") if c in f), False)


def _filtre(f: Dict[str, Any]) -> str:
    items = f.get("filter_items") or f.get("filterItems") or []
    lignes = ["", "    <lookupFilter>", f"        <active>{str(_vrai(f.get('active', True))).lower()}</active>"]
    if f.get("boolean_filter"):
        lignes.append(f"        <booleanFilter>{_x(f['boolean_filter'])}</booleanFilter>")
    if f.get("error_message") and not _vrai(_optionnel(f)):
        lignes.append(f"        <errorMessage>{_x(f['error_message'])}</errorMessage>")
    for i in items:
        lignes += ["        <filterItems>", f"            <field>{_x(i.get('field'))}</field>",
                   f"            <operation>{_x(i.get('operation') or 'equals')}</operation>"]
        champ = i.get("value_field") or i.get("valueField")
        lignes.append(f"            <valueField>{_x(champ)}</valueField>" if champ
                      else f"            <value>{_x(i.get('value'))}</value>")
        lignes.append("        </filterItems>")
    if f.get("info_message") or f.get("infoMessage"):
        lignes.append(f"        <infoMessage>{_x(f.get('info_message') or f.get('infoMessage'))}</infoMessage>")
    lignes += [f"        <isOptional>{str(_vrai(_optionnel(f))).lower()}</isOptional>",
               "    </lookupFilter>"]
    return "\n".join(lignes)


def champ_xml(op: Dict[str, Any], historique: bool = False) -> Optional[str]:
    """XML d'un champ, ou None s'il ne peut pas être écrit (`defauts` en dit la raison).
    `historique` : l'objet suit l'historique ; sans cela, `trackHistory` serait refusé."""
    type_ = type_champ(op)
    if type_ is None:
        return None
    nom = str(op.get("api_name") or "")
    nom = nom if nom.endswith("__c") else f"{nom}__c"
    e: List[str] = [f"<fullName>{nom}</fullName>", f"<label>{_x(op.get('label') or nom[:-3])}</label>"]
    a = e.append
    if op.get("description"):
        a(f"<description>{_x(op['description'])}</description>")
    aide = op.get("inline_help_text") or op.get("help_text")
    if aide:
        a(f"<inlineHelpText>{_x(aide)}</inlineHelpText>")
    obligatoire, defaut, extra = _vrai(op.get("required")), op.get("default_value", op.get("defaultValue")), ""
    calcule = type_ in ("Formula", "Summary", "AutoNumber")
    sans_obligation = calcule or type_ in ("MasterDetail", "Checkbox", "LongTextArea", "Html")

    if type_ == "Formula":
        retour = op.get("return_type")
        if not op.get("formula") or retour not in TYPES_FORMULE:
            return None
        a(f"<type>{retour}</type>")
        a(f"<formula>{_x(op['formula'])}</formula>")
        a(f"<formulaTreatBlanksAs>{_x(op.get('blank_as') or 'BlankAsZero')}</formulaTreatBlanksAs>")
        if retour in ("Number", "Currency", "Percent"):
            a(f"<precision>{op.get('precision', 18)}</precision>")
            a(f"<scale>{op.get('scale', 2)}</scale>")
    else:
        a(f"<type>{TYPES[type_]}</type>")
    if type_ == "Text":
        a(f"<length>{op.get('length', 255)}</length>")
    elif type_ in ("LongTextArea", "Html"):
        a(f"<length>{op.get('length', 32768)}</length>")
        a(f"<visibleLines>{op.get('visible_lines', 5 if type_ == 'LongTextArea' else 10)}</visibleLines>")
    elif type_ in ("Number", "Currency", "Percent"):
        a(f"<precision>{op.get('precision', 18)}</precision>")
        a(f"<scale>{op.get('scale', 0 if type_ == 'Number' else 2)}</scale>")
    elif type_ in ("Picklist", "MultiselectPicklist"):
        valeurs = _valeurs(op)
        if not valeurs:
            return None
        if type_ == "MultiselectPicklist":
            a(f"<visibleLines>{op.get('visible_lines', 4)}</visibleLines>")
        extra = ("\n    <valueSet>\n        <restricted>" + str(_vrai(op.get("restricted", True))).lower()
                 + "</restricted>\n        <valueSetDefinition>\n            <sorted>"
                 + str(_vrai(op.get("sorted"))).lower() + "</sorted>\n" + "\n".join(
                     "            <value>\n"
                     f"                <fullName>{_x(v['nom'])}</fullName>\n"
                     f"                <default>{str(v['defaut']).lower()}</default>\n"
                     f"                <label>{_x(v['label'])}</label>\n"
                     "            </value>" for v in valeurs)
                 + "\n        </valueSetDefinition>\n    </valueSet>")
    elif type_ == "Checkbox":
        a(f"<defaultValue>{'true' if _vrai(defaut) else 'false'}</defaultValue>")
    elif type_ == "AutoNumber":
        a(f"<displayFormat>{_x(op.get('display_format') or 'A-{0000}')}</displayFormat>")
        if op.get("starting_number") is not None:
            a(f"<startingNumber>{op['starting_number']}</startingNumber>")
    elif type_ in ("Lookup", "MasterDetail"):
        a(f"<referenceTo>{_x(op.get('reference_to'))}</referenceTo>")
        if op.get("relationship_label"):
            a(f"<relationshipLabel>{_x(op['relationship_label'])}</relationshipLabel>")
        a(f"<relationshipName>{_x(op.get('relationship_name') or nom[:-3])}</relationshipName>")
        if type_ == "MasterDetail":
            a(f"<reparentableMasterDetail>{str(_vrai(op.get('reparentable_master_detail'))).lower()}</reparentableMasterDetail>")
            a(f"<writeRequiresMasterRead>{str(_vrai(op.get('write_requires_master_read'))).lower()}</writeRequiresMasterRead>")
        else:
            # Un Lookup obligatoire ne peut pas être vidé à la suppression : Salesforce exige Restrict ou Cascade.
            voulu = str(op.get("delete_constraint") or "SetNull")
            a(f"<deleteConstraint>{'Restrict' if obligatoire and voulu == 'SetNull' else _x(voulu)}</deleteConstraint>")
        if isinstance(op.get("lookup_filter"), dict):
            extra = _filtre(op["lookup_filter"])
    elif type_ == "Summary":
        if not op.get("summary_foreign_key") or not op.get("summary_operation"):
            return None
        a(f"<summaryForeignKey>{_x(op['summary_foreign_key'])}</summaryForeignKey>")
        a(f"<summaryOperation>{_x(str(op['summary_operation']).lower())}</summaryOperation>")
        if str(op["summary_operation"]).lower() != "count" and op.get("summarized_field"):
            a(f"<summarizedField>{_x(op['summarized_field'])}</summarizedField>")
        for f in op.get("summary_filters") or []:
            extra += ("\n    <summaryFilterItems>\n"
                      f"        <field>{_x(f.get('field'))}</field>\n        <operation>{_x(f.get('operation') or 'equals')}</operation>\n"
                      f"        <value>{_x(f.get('value'))}</value>\n    </summaryFilterItems>")
    if defaut is not None and not calcule and type_ not in ("Checkbox", "Picklist", "MultiselectPicklist", "Lookup", "MasterDetail"):
        texte = type_ in ("Text", "TextArea", "Email", "Phone", "Url") and not str(defaut).startswith(('"', "'"))
        a(f"<defaultValue>{_x(chr(34) + str(defaut) + chr(34) if texte else defaut)}</defaultValue>")
    if type_ in ("Text", "Number", "Email"):
        if _vrai(op.get("unique")):
            a("<unique>true</unique>")
            if type_ == "Text":
                a(f"<caseSensitive>{str(_vrai(op.get('case_sensitive'))).lower()}</caseSensitive>")
        if _vrai(op.get("external_id")):
            a("<externalId>true</externalId>")
    if historique and not calcule and "track_history" in op:
        a(f"<trackHistory>{str(_vrai(op['track_history'])).lower()}</trackHistory>")
    if not sans_obligation:
        a(f"<required>{str(obligatoire).lower()}</required>")
    if str(op.get("object", "")).endswith("__mdt"):
        a("<fieldManageability>DeveloperControlled</fieldManageability>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<CustomField xmlns="' + NS + '">\n    '
            + "\n    ".join(e) + extra + "\n</CustomField>")


def completer(xml_plan: str, xml_fichier: str) -> str:
    """Même champ décrit par le plan ET par un fichier (205 : la tâche « filtres de recherche » rendait le champ
    entier, non obligatoire, par-dessus celui du modèle). Le plan fait foi ; le fichier n'apporte que ce que le
    plan ne dit pas (`lookupFilter`…). Un fichier illisible lève : il serait refusé de toute façon."""
    def cle(n):
        return tuple(sorted((x.tag, (x.text or "").strip()) for x in n))

    ET.register_namespace("", NS)
    plan, fichier = ET.fromstring(xml_plan), ET.fromstring(xml_fichier)
    presents = {n.tag for n in plan}
    # `required` et `deleteConstraint` ont un défaut implicite : absents du plan, ils le sont à dessein.
    exclus = {f"{{{NS}}}{t}" for t in ("required", "deleteConstraint", "defaultValue", "trackHistory")}
    for n in fichier:
        if n.tag == f"{{{NS}}}actionOverrides":  # une activation par page : elles s'ajoutent
            if cle(n) not in {cle(x) for x in plan.iter(n.tag)}:
                plan.append(n)
        elif n.tag not in presents and n.tag not in exclus:
            plan.append(n)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(plan, encoding="unicode")


def normaliser(operations: List[Dict[str, Any]]) -> tuple:
    """Deux formes que Raj emploie à bon escient (205) et que rien n'écrivait : `update_field` complète le champ
    créé dans la même phase ; `update_standard_value_set` devient un fichier. Rend (opérations, fichiers). Un
    `update_field` sans son champ reste tel quel : il sera refusé avec sa raison."""
    fichiers: Dict[str, str] = {}
    champs = {(o.get("object"), o.get("api_name")): dict(o) for o in operations if o.get("type") == "create_field"}
    sortie: List[Dict[str, Any]] = []
    for op in operations:
        cle = (op.get("object"), op.get("api_name"))
        if op.get("type") == "update_field" and cle in champs:
            for k, v in op.items():
                if k not in ("type", "order") and v not in (None, "", [], {}):
                    champs[cle].setdefault(k, v)
        elif op.get("type") == "update_standard_value_set" and op.get("api_name"):
            valeurs = op.get("values_to_add") or op.get("values") or []
            corps = "".join(
                f"\n    <standardValue>\n        <fullName>{_x(v['nom'])}</fullName>\n        <default>false</default>\n"
                f"        <label>{_x(v['label'])}</label>\n    </standardValue>" for v in _valeurs({"values": valeurs}))
            fichiers[f"force-app/main/default/standardValueSets/{op['api_name']}.standardValueSet-meta.xml"] = (
                f'<?xml version="1.0" encoding="UTF-8"?>\n<StandardValueSet xmlns="{NS}">\n    <sorted>false</sorted>'
                f"{corps}\n</StandardValueSet>")
        else:
            sortie.append(op)
    return [champs[(o.get("object"), o.get("api_name"))] if o.get("type") == "create_field" else o for o in sortie], fichiers


_PARTAGES = {"publicreadwrite": "ReadWrite", "publicreadonly": "Read", "private": "Private",
             "controlledbyparent": "ControlledByParent", "publicreadwritetransfer": "ReadWriteTransfer"}
_OBJET_PERSO = re.compile(r"(?:^|/)objects/(\w+)/\1\.object-meta\.xml$")


def _partage(valeur: Any) -> str:
    """« Public Read/Write » (libellé de l'écran) -> `ReadWrite`. Une autre valeur est rendue telle quelle."""
    return _PARTAGES.get(re.sub(r"[^a-z]", "", str(valeur).lower()), str(valeur).strip())


def partage_des_objets(agrege: Dict[str, Any], registre: List[Dict[str, Any]]) -> None:
    """Réglage du partage d'un objet créé par une phase précédente. Salesforce refuse un objet sans libellé : on
    reprend sa définition complète. Un objet inconnu du registre n'est pas touché."""
    connus = {o.get("api_name"): o for o in registre or [] if o.get("type") == "create_object"}
    suivis = {o.get("object") for o in registre or [] if o.get("type") == "create_field" and _vrai(o.get("track_history"))}

    def complet(nom: str, interne: Any, externe: Any) -> Dict[str, Any]:
        op = {**connus[nom], **({"sharing_model": _partage(interne)} if interne else {}),
              **({"external_sharing_model": _partage(externe)} if externe else {})}
        return {**op, "enable_history": True} if nom in suivis else op

    ops: List[Dict[str, Any]] = []
    fichiers: Dict[str, str] = {}
    redefinis = set()
    for op in agrege.get("operations") or []:
        nom = op.get("api_name") or op.get("object")
        if op.get("type") == "create_object" and nom in connus:
            redefinis.add(nom)
            op = {**complet(nom, op.get("sharing_model") or op.get("sharingModel"),
                            op.get("external_sharing_model") or op.get("externalSharingModel")), "order": op.get("order")}
        interne = op.get("sharing_model") or op.get("sharingModel")
        externe = op.get("external_sharing_model") or op.get("externalSharingModel")
        if op.get("type") == "create_object" and nom and "__" not in nom and (interne or externe):
            # Objet standard : il existe déjà, seul son partage se règle, par un fichier.
            fichiers[f"force-app/main/default/objects/{nom}/{nom}.object-meta.xml"] = (
                f'<?xml version="1.0" encoding="UTF-8"?>\n<CustomObject xmlns="{NS}">\n'
                + (f"    <externalSharingModel>{_x(_partage(externe))}</externalSharingModel>\n" if externe else "")
                + (f"    <sharingModel>{_x(_partage(interne))}</sharingModel>\n" if interne else "") + "</CustomObject>\n")
            continue
        ops.append(op)
    for chemin, xml in (agrege.get("files") or {}).items():
        m = _OBJET_PERSO.search(chemin)
        if m:
            xml = re.sub(r"<((?:external)?[sS]haringModel)>([^<]+)</\1>", lambda x: f"<{x[1]}>{_partage(x[2])}</{x[1]}>", xml)
            try:
                valeurs = {n.tag.split("}")[-1]: n.text for n in ET.fromstring(xml.encode("utf-8"))}
            except ET.ParseError:
                valeurs = {}
            if valeurs and m[1] in connus:
                # La définition de la phase 1 fait foi. L'agent, qui ne la voit pas en entier, supposait le reste :
                # libellés, et un numéro automatique devenu du texte (BUILD 205). Le fichier n'apporte que ce qu'elle
                # ne dit pas (`completer`, à l'écriture).
                if m[1] not in redefinis:
                    redefinis.add(m[1])
                    ops.append({**complet(m[1], valeurs.get("sharingModel"), valeurs.get("externalSharingModel")),
                                "order": len(ops) + 1})
                if set(valeurs) <= {"fullName", "sharingModel", "externalSharingModel"}:
                    continue
        fichiers[chemin] = completer(fichiers[chemin], xml) if chemin in fichiers else xml
    agrege["operations"], agrege["files"] = ops, fichiers


def decrire(op: Dict[str, Any]) -> str:
    """Champ en une ligne pour les agents suivants : nom, type, et ce qui change la façon de l'écrire. Avec les noms
    seuls, un test remplissait des champs formule (« Field is not writeable », répétition 205)."""
    t, nom = type_champ(op), str(op.get("api_name") or "")
    if t in ("Formula", "Summary"):
        return f"{nom} ({'formula ' + str(op.get('return_type')) if t == 'Formula' else 'roll-up'}, read-only)"
    if t in ("Lookup", "MasterDetail"):
        detail = f"{t} to {op.get('reference_to')}"
    elif t in ("Picklist", "MultiselectPicklist"):
        detail = f"{t}: " + " | ".join(str(v["nom"]) for v in _valeurs(op)[:30])
    else:
        detail = str(t or op.get("field_type"))
    return f"{nom} ({detail}{', required' if _vrai(op.get('required')) and t != 'MasterDetail' else ''})"


_LIGNE = re.compile(r"^(\s*)<(\w+)>(.*)</\2>\s*$")


#: Composants d'un tableau de bord qui ne sont pas des graphiques ; tous les autres, anneau compris, veulent un axe.
_SANS_AXE = {"Metric", "Gauge", "Table", "FlexTable", "Scontrol", "VisualforcePage"}


def _axes(xml: str) -> str:
    """« Chart dashboard components require the chartAxisRange attribute » (BUILD 205) : l'axe automatique est écrit."""
    def composant(m):
        t = re.search(r"<componentType>(\w+)</componentType>", m[0])
        if not t or t[1] in _SANS_AXE or "<chartAxisRange>" in m[0]:
            return m[0]
        return m[0].replace(t[0], f"<chartAxisRange>Auto</chartAxisRange>{t[0]}", 1)
    return re.sub(r"<dashboardComponent>.*?</dashboardComponent>", composant, xml, flags=re.DOTALL) if "<Dashboard" in xml else xml


def _tri_des_listes(xml: str) -> str:
    """Page Lightning : une liste associée dynamique exige son tri. Absent, le tri par défaut de la liste est écrit."""
    def instance(m):
        if "<componentName>lst:dynamicRelatedList</componentName>" not in m[0]:
            return m[0]
        bloc = m[0]
        if re.search(r"<name>relatedListApiName</name>\s*<value>\w+__r</value>", bloc):
            bloc = re.sub(r"<value>Name</value>", "<value>NAME</value>", bloc)  # objet personnalisé : la colonne du nom
        ajout = "".join(f"<componentInstanceProperties><name>{n}</name><value>{v}</value></componentInstanceProperties>"
                        for n, v in (("sortFieldAlias", "__DEFAULT__"), ("sortFieldOrder", "Default")) if f"<name>{n}</name>" not in m[0])
        return bloc.replace("<componentInstance>", f"<componentInstance>{ajout}", 1)
    return re.sub(r"<componentInstance>.*?</componentInstance>", instance, xml, flags=re.DOTALL)


def _regrouper_flow(xml: str) -> str:
    """Flow : Salesforce veut les éléments de même type à la suite (« Element assignments is duplicated »). L'ordre
    des étapes est porté par les connecteurs, pas par le fichier : les regrouper ne change pas le flow."""
    racine = ET.fromstring(xml.encode("utf-8"))
    if racine.tag != f"{{{NS}}}Flow":
        return xml
    rang: Dict[str, int] = {}
    for e in racine:
        rang.setdefault(e.tag, len(rang))
    if [e.tag for e in racine] == [e.tag for e in sorted(racine, key=lambda e: rang[e.tag])]:
        return xml
    racine[:] = sorted(racine, key=lambda e: rang[e.tag])
    ET.register_namespace("", NS)
    ET.register_namespace("xsi", "http://www.w3.org/2001/XMLSchema-instance")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(racine, encoding="unicode") + "\n"


def reparer_texte_xml(xml: str) -> str:
    """Échappe `&`, `<` et `>` nus dans le texte d'un élément (formule d'un flow : `A < TODAY()`) si le fichier est
    illisible, et regroupe les éléments d'un flow. Un fichier correct, ou encore illisible après coup, est rendu tel
    quel."""
    if re.search(r"<Flow\s", xml):
        # Le BUILD n'a pas d'étape d'activation : un flow en brouillon ne s'exécuterait jamais (BUILD 205).
        xml = re.sub(r"<status>\s*Draft\s*</status>", "<status>Active</status>", xml)
    xml = _tri_des_listes(_colonnes_des_vues(_axes(xml)))
    try:
        return _regrouper_flow(xml)
    except ET.ParseError:
        pass
    lignes = []
    for ligne in xml.split("\n"):
        m = _LIGNE.match(ligne)
        if m and not re.search(r"</?[A-Za-z]\w*/?>", m.group(3)):
            texte = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9A-Fa-f]+);)", "&amp;", m.group(3))
            ligne = f"{m.group(1)}<{m.group(2)}>{texte.replace('<', '&lt;').replace('>', '&gt;')}</{m.group(2)}>"
        lignes.append(ligne)
    try:
        return _regrouper_flow("\n".join(lignes))
    except ET.ParseError:
        return xml


def valeurs_standard(xml_nouveau: str, xml_org: str) -> str:
    """Valeurs de l'org d'abord, inchangées, puis les nouvelles. Déployer la seule nouveauté désactiverait les
    valeurs existantes du client."""
    ET.register_namespace("", NS)
    org, nouveau = ET.fromstring(xml_org), ET.fromstring(xml_nouveau)
    v, n = f"{{{NS}}}standardValue", f"{{{NS}}}fullName"
    presents = {x.findtext(n) for x in org.findall(v)}
    for x in nouveau.findall(v):
        if x.findtext(n) not in presents:
            org.append(x)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(org, encoding="unicode")
