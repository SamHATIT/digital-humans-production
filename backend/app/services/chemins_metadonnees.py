"""23/12/2026 — le chemin d'un fichier de métadonnées, contrôlé avant la revue payée et le déploiement.

Essai réel (Bolt, WBS de la 204) : `lightningPages/X-lightningPage-meta.xml` au lieu de
`flexipages/X.flexipage-meta.xml`. Salesforce refuse, ou ignore le fichier sans le dire. La table vient du
registre du CLI (`app/data/dossiers_metadonnees.json`), rien n'y est deviné.
"""
import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

RACINE = "force-app/main/default/"

#: Rappel donné à Raj dans son prompt et à l'auteur d'un chemin refusé.
AIDE = ("flows/X.flow-meta.xml, roles/X.role-meta.xml, groups/X.group-meta.xml, queues/X.queue-meta.xml, "
        "pathAssistants/X.pathAssistant-meta.xml, flexipages/X.flexipage-meta.xml (Lightning pages), "
        "applications/X.app-meta.xml (Lightning apps), layouts/Object-Name.layout-meta.xml, tabs/X.tab-meta.xml, "
        "reports/Sales_Folder/X.report-meta.xml with reports/Sales_Folder.reportFolder-meta.xml, "
        "dashboards/Sales_Folder/X.dashboard-meta.xml with dashboards/Sales_Folder.dashboardFolder-meta.xml, "
        "objects/Object/listViews/X.listView-meta.xml, objects/Object/Object.object-meta.xml (sharingModel and "
        "externalSharingModel carry the org-wide defaults), sharingRules/Object.sharingRules-meta.xml, "
        "duplicateRules/Object.X.duplicateRule-meta.xml, matchingRules/Object.matchingRule-meta.xml, "
        "quickActions/Object.X.quickAction-meta.xml, customPermissions/X.customPermission-meta.xml, "
        "permissionsets/X.permissionset-meta.xml, settings/X.settings-meta.xml")


@lru_cache(maxsize=1)
def _dossiers() -> Dict[str, List[str]]:
    chemin = Path(__file__).resolve().parents[1] / "data" / "dossiers_metadonnees.json"
    return json.loads(chemin.read_text(encoding="utf-8"))["dossiers"]


def completer_suffixe(chemin: str) -> str:
    """`quickActions/Loan__c.Retour-meta.xml` : le dossier n'admet qu'un suffixe et il manque, on l'écrit. Un suffixe
    présent mais faux est laissé au refus de `defauts`. Répétition 205 : une phase entière refaite pour ce nom."""
    if not chemin.startswith(RACINE) or not chemin.endswith("-meta.xml"):
        return chemin
    dossier, _, reste = chemin[len(RACINE):].partition("/")
    suffixes, base = _dossiers().get(dossier) or [], reste[:-len("-meta.xml")]
    points = 1 if dossier == "quickActions" and "__c." in base else 0  # Objet.Action
    if len(suffixes) != 1 or "/" in base or base.count(".") != points:
        return chemin
    return f"{RACINE}{dossier}/{base}.{suffixes[0]}-meta.xml"


def defauts(files: Dict[str, str]) -> List[Dict[str, str]]:
    """Défauts `{file, severity, issue}` des chemins que Salesforce ne reconnaîtra pas."""
    sortie = []
    for chemin in files or {}:
        cause = ""
        if not chemin.startswith(RACINE):
            cause = f"path must start with {RACINE}"
        else:
            dossier, _, reste = chemin[len(RACINE):].partition("/")
            suffixes = _dossiers().get(dossier)
            if suffixes is None or not reste:
                cause = f"unknown metadata folder '{dossier}'"
            elif suffixes and chemin.endswith("-meta.xml") and not any(
                    chemin.endswith(f".{s}-meta.xml") for s in suffixes):
                cause = f"file name in '{dossier}' must end with " + " or ".join(f".{s}-meta.xml" for s in suffixes)
        if cause:
            sortie.append({"file": chemin, "severity": "critical", "issue": cause})
    return sortie
