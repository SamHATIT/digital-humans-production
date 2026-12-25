"""25/12/2026 — modèles de fichiers donnés à Raj en phase 5, chacun accepté par Salesforce à blanc (org d'essai).

Répétition du BUILD 205 : sans modèle, rapports, tableaux de bord, pages, actions et groupes étaient rendus avec des
balises inventées. Un modèle n'est joint qu'aux tâches qui en parlent : les joindre tous coûterait à chaque lot.
"""
import re
from pathlib import Path

DOSSIER = Path(__file__).resolve().parents[1] / "data" / "exemples_raj"
#: dossier -> (mots de la tâche, précision). Un tableau de bord s'appuie sur des rapports : il a son propre modèle.
MODELES = {
    "groups": (r"public group|groupe public|\bgroups?\b", ""),
    "sharingRules": (r"sharing rules?|r[èe]gles? de partage", ""),
    "quickActions": (r"quick actions?|action rapide", "The file name carries the object; the action lists its fields."),
    "flexipages": (r"record page|lightning page|flexipage|page d'enregistrement",
                   "A record page is a flexipage, never a layout. Fields go in Facet regions. "
                   "lst:dynamicRelatedList requires ALL of: parentFieldApiName, relatedListApiName, relatedListLabel, "
                   "relatedListDisplayType, relatedListFieldAliases, maxRecordsToDisplay, showActionBar, sortFieldAlias, "
                   "sortFieldOrder; no other property except actionNames. "
                   "force:relatedListSingleContainer requires parentFieldApiName and relatedListApiName. Column names of a "
                   "standard related list are not field names (NAME, not Name): for Contacts or Opportunities, prefer "
                   "force:relatedListContainer. flexipage:recentItems has no height property. "
                   "A page is used only once ACTIVATED: return also the object file with these <actionOverrides>, and "
                   "<compactLayoutAssignment> if you create a compact layout. That file holds nothing else: it completes the "
                   "existing object. When the task assigns the page to one application only, activate it in the application file "
                   "instead (<pageOrSobjectType>), never for the whole org."),
    "reports": (r"\breports?\b|\brapports?\b",
                "Custom object: reportType CustomEntity$Object__c, columns CUST_NAME, CUST_OWNER_NAME, CUST_CREATED_DATE and "
                "Object__c.Field__c. For the detail side of a Master-Detail, the type is "
                "CustomEntityCustomEntity$Master__c$Detail__c (CustomEntity$Detail__c is obsolete). In a report <chart>, leave legendPosition out. A summary report never repeats its grouping field in <columns>."),
    "dashboards": (r"dashboards?|tableaux? de bord",
                   "componentType: Metric, Bar, BarStacked, Column, ColumnStacked, Line, Donut, Gauge or FlexTable. "
                   "<report> is Folder/Report_Name of an existing report, with "
                   "its exact case; a FlexTable shows only columns of that report. "
                   "chartSummary and groupingColumn are allowed only with autoselectColumnsFromReport=false. The dashboard folder has the same "
                   "<folderShares> as the report folder: never leave a comment instead."),
}


def pour_la_tache(cible: str, description: str) -> str:
    """Les modèles utiles à cette tâche, ou une chaîne vide."""
    texte = f"{cible} {description}"
    parties = []
    for dossier, (mots, note) in MODELES.items():
        if not re.search(mots, texte, re.IGNORECASE):
            continue
        fichiers = sorted((DOSSIER / dossier).rglob("*.xml"))
        if not fichiers:
            raise RuntimeError(f"modèle de métadonnées absent : {dossier}")
        activation = DOSSIER / f"{dossier}_activation"
        blocs = "\n".join(f"```xml\n// FILE: force-app/main/default/{f.relative_to(activation if activation in f.parents else DOSSIER)}\n{f.read_text(encoding='utf-8').strip()}\n```"
                          for f in fichiers + sorted(activation.rglob("*.xml")))
        parties.append(f"#### {dossier}\n{note + chr(10) if note else ''}{blocs}")
    if not parties:
        return ""
    return ("\n\n### Valid files — structure to follow, with your own names (accepted by Salesforce as is)\n" + "\n".join(parties))
