#!/usr/bin/env python3
"""F3.3 — Inventaire minimal des composants de la conception et contrôle de complétude d'un WBS.

F2 (inventaire officiel construit par script) n'étant pas livrée au 05/12/2026,
cet inventaire MINIMAL est construit ici pour les besoins du contrôle, et signalé
comme tel dans le rapport. Il lit les sections de la conception de Marcus ; le
type et la catégorie sont déduits de la section (pas d'un modèle).

Catégories, dans l'ordre de construction imposé par la fiche F3 :
    donnees -> securite -> automatisations -> agentforce -> interface

Usage :
    python inventaire.py inventaire <conception.json> > inventaire.json
    python inventaire.py controle <inventaire.json> <wbs.json> [--detail]

Règle de couverture (identique pour tous les WBS comparés) : un composant est
couvert si son nom d'API apparaît, à la casse près, dans le texte d'au moins une
tâche (nom, implementation_spec, livrables, critères). C'est une règle de
présence nominale : elle ne juge pas la qualité de la tâche.
"""
from __future__ import annotations

import json
import re
import sys
from collections import OrderedDict

ORDRE = ["donnees", "securite", "automatisations", "agentforce", "interface"]


def _nom(d, *cles):
    for c in cles:
        v = d.get(c) if isinstance(d, dict) else None
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def construire(conception: dict) -> list[dict]:
    c = conception.get("content", conception)
    comps: "OrderedDict[str, dict]" = OrderedDict()

    def ajoute(cat, typ, nom, section):
        if not nom:
            return
        cle = (typ, nom.lower())
        if cle in comps:  # dédoublonnage entre sections, à type égal (ex. CustomPermission)
            comps[cle].setdefault("autres_sections", []).append(section)
            return
        comps[cle] = {"categorie": cat, "type": typ, "api_name": nom, "section": section}

    dm = c.get("data_model", {})
    for g in dm.get("global_value_sets", []):
        ajoute("donnees", "GlobalValueSet", _nom(g, "api_name"), "data_model.global_value_sets")
    for o in dm.get("custom_objects", []):
        n = _nom(o, "api_name")
        ajoute("donnees", "CustomMetadataType" if n and n.endswith("__mdt") else "CustomObject", n,
               "data_model.custom_objects")
    for o in dm.get("standard_objects", []):
        # Un objet standard n'est à construire que s'il porte des champs, types
        # d'enregistrement ou règles de validation propres au projet.
        if o.get("custom_fields") or o.get("record_types") or o.get("validation_rules"):
            ajoute("donnees", "StandardObjectExtension", _nom(o, "api_name"), "data_model.standard_objects")
        for vr in o.get("validation_rules") or []:
            ajoute("automatisations", "ValidationRule", _nom(vr, "rule_name", "name", "api_name"),
                   "data_model.standard_objects.validation_rules")

    sm = c.get("security_model", {})
    for r in sm.get("role_hierarchy", []):
        ajoute("securite", "Role", _nom(r, "role", "api_name", "name"), "security_model.role_hierarchy")
    for g in sm.get("public_groups", []):
        ajoute("securite", "PublicGroup", _nom(g, "api_name"), "security_model.public_groups")
    for p in sm.get("custom_permissions", []):
        ajoute("securite", "CustomPermission", _nom(p, "api_name"), "security_model.custom_permissions")
    for p in sm.get("permission_sets", []):
        ajoute("securite", "PermissionSet", _nom(p, "api_name"), "security_model.permission_sets")
    for p in sm.get("permission_set_groups", []):
        ajoute("securite", "PermissionSetGroup", _nom(p, "api_name"), "security_model.permission_set_groups")
    for r in sm.get("sharing_rules", []):
        ajoute("securite", "SharingRule", _nom(r, "name", "api_name"), "security_model.sharing_rules")
    for q in c.get("queues", []):
        ajoute("securite", "Queue", _nom(q, "name", "api_name") if isinstance(q, dict) else q, "queues")

    ad = c.get("automation_design", {})
    for f in ad.get("flows", []):
        ajoute("automatisations", "Flow", _nom(f, "api_name"), "automation_design.flows")
    for t in ad.get("apex_triggers", []):
        ajoute("automatisations", "ApexTrigger", _nom(t, "name"), "automation_design.apex_triggers")
    for k in ad.get("apex_classes", []):
        ajoute("automatisations", "ApexClass", _nom(k, "name"), "automation_design.apex_classes")
    for j in ad.get("scheduled_jobs", []):
        ajoute("automatisations", "ScheduledJob", _nom(j, "name"), "automation_design.scheduled_jobs")
    for e in ad.get("platform_events", []):
        ajoute("automatisations", "PlatformEvent", _nom(e, "api_name"), "automation_design.platform_events")
    for vr in ad.get("validation_rules", []):
        ajoute("automatisations", "ValidationRule", _nom(vr, "rule_name", "name"), "automation_design.validation_rules")
    for p in ad.get("custom_permissions", []):
        ajoute("securite", "CustomPermission", _nom(p, "api_name"), "automation_design.custom_permissions")
    for n in ad.get("custom_notification_types", []):
        ajoute("automatisations", "CustomNotificationType", _nom(n, "api_name"), "automation_design.custom_notification_types")
    for e in ad.get("email_services_addresses", []):
        ajoute("automatisations", "EmailServicesAddress", _nom(e, "api_name"), "automation_design.email_services_addresses")
    for p in (ad.get("entitlement_configuration") or {}).get("entitlement_processes", []):
        ajoute("automatisations", "EntitlementProcess", _nom(p, "name"), "automation_design.entitlement_configuration")

    am = ad.get("agentforce_metadata") or {}
    for cle, typ in [("gen_ai_prompt_templates", "GenAiPromptTemplate"), ("gen_ai_functions", "GenAiFunction"),
                     ("gen_ai_plugins", "GenAiPlugin")]:
        for x in am.get(cle, []) or []:
            ajoute("agentforce", typ, _nom(x, "developer_name", "api_name", "name"), f"automation_design.agentforce_metadata.{cle}")
    for cle, typ in [("gen_ai_planner_bundle", "GenAiPlannerBundle"), ("ai_authoring_bundle", "AiAuthoringBundle"),
                     ("ai_evaluation_definition", "AiEvaluationDefinition")]:
        x = am.get(cle)
        if isinstance(x, dict):
            ajoute("agentforce", typ, _nom(x, "developer_name", "api_name", "name"), f"automation_design.agentforce_metadata.{cle}")

    # data_model.platform_metadata_components n'est PAS lu : mesuré le 05/12 sur la
    # conception 1222, cette liste reprend des noms d'avant révision (ex.
    # DH_Support_EmailToCase contre DH_Support_Email_To_Case dans
    # automation_design, SLA_Warning_Notification contre DH_SLA_Alert,
    # DH_SLA_Warning_80_Action contre DH_SLA_Milestone_Warning_80). Les sections
    # automation_design.* et agentforce_metadata font foi.

    ui = c.get("ui_components", {})
    for a in ui.get("lightning_apps", []):
        ajoute("interface", "LightningApp", _nom(a, "name"), "ui_components.lightning_apps")
    for p in ui.get("lightning_pages", []):
        ajoute("interface", "FlexiPage", _nom(p, "name"), "ui_components.lightning_pages")
    for l in ui.get("lwc_components", []):
        ajoute("interface", "LWC", _nom(l, "name"), "ui_components.lwc_components")
    for q in ui.get("quick_actions", []):
        ajoute("interface", "QuickAction", _nom(q, "name"), "ui_components.quick_actions")
    rp = c.get("reporting", {})
    for t in rp.get("custom_report_types", []):
        ajoute("interface", "ReportType", _nom(t, "api_name"), "reporting.custom_report_types")
    for r in rp.get("reports", []):
        ajoute("interface", "Report", _nom(r, "name"), "reporting.reports")
    for d in rp.get("dashboards", []):
        ajoute("interface", "Dashboard", _nom(d, "name"), "reporting.dashboards")
    for v in rp.get("list_views", []):
        ajoute("interface", "ListView", _nom(v, "name"), "reporting.list_views")

    out = list(comps.values())
    out.sort(key=lambda x: ORDRE.index(x["categorie"]))
    for i, x in enumerate(out, 1):
        x["id"] = f"C{i:03d}"
    return out


def taches(wbs: dict) -> list[dict]:
    c = wbs.get("content", wbs)
    res = []
    for p in c.get("phases", []):
        for t in p.get("tasks", []):
            t = dict(t)
            t["_phase"] = p.get("id")
            res.append(t)
    return res


def texte_tache(t: dict) -> str:
    return json.dumps({k: v for k, v in t.items() if not k.startswith("_")}, ensure_ascii=False).lower()


def couvert(nom: str, texte: str) -> bool:
    # Bornes de mot pour éviter qu'un nom court (« DH_Offre ») ne soit vu dans un plus long
    # (« DH_Offre_Setting ») : le caractère suivant ne doit pas être [a-z0-9_].
    return re.search(r"(?<![a-z0-9_])" + re.escape(nom.lower()) + r"(?![a-z0-9_])", texte) is not None


# Mots du type exigés quand un même nom d'API désigne plusieurs composants
# (ex. DH_Support_Agent = ensemble d'autorisations, AiAuthoringBundle et GenAiPlannerBundle).
MOTS_TYPE = {
    "PermissionSet": r"permission",
    "AiAuthoringBundle": r"authoring|agent script|\.agent\b",
    "GenAiPlannerBundle": r"planner",
    "AiEvaluationDefinition": r"evaluation|évaluation",
    "GenAiPlugin": r"plugin|topic|sujet",
    "GenAiFunction": r"function|action",
    "CustomPermission": r"custom permission|custompermission|permission",
}


def controle(inventaire: list[dict], wbs: dict) -> dict:
    ts = taches(wbs)
    noms = {}
    for comp in inventaire:
        noms[comp["api_name"].lower()] = noms.get(comp["api_name"].lower(), 0) + 1
    textes = [(t.get("id"), texte_tache(t)) for t in ts]
    res = {"taches": len(ts), "phases": len(wbs.get("content", wbs).get("phases", [])),
           "composants": len(inventaire), "couverts": 0, "par_categorie": {}, "par_type": {}, "manquants": []}
    for comp in inventaire:
        ambigu = noms[comp["api_name"].lower()] > 1
        mot = MOTS_TYPE.get(comp["type"]) if ambigu else None
        ids = [tid for tid, tx in textes if couvert(comp["api_name"], tx)
               and (mot is None or re.search(mot, tx))]
        ok = bool(ids)
        res["couverts"] += ok
        for cle, val in (("par_categorie", comp["categorie"]), ("par_type", comp["type"])):
            b = res[cle].setdefault(val, [0, 0])
            b[0] += ok
            b[1] += 1
        if not ok:
            res["manquants"].append(f'{comp["id"]} {comp["type"]} {comp["api_name"]}')
    agents = {}
    for t in ts:
        a = t.get("assigned_agent") or "?"
        agents[a] = agents.get(a, 0) + 1
    res["agents"] = agents
    return res


def main(argv):
    if argv[1] == "inventaire":
        inv = construire(json.load(open(argv[2])))
        json.dump(inv, sys.stdout, ensure_ascii=False, indent=1)
        print()
    elif argv[1] == "controle":
        inv = json.load(open(argv[2]))
        r = controle(inv, json.load(open(argv[3])))
        print(f"tâches={r['taches']} phases={r['phases']} composants couverts={r['couverts']}/{r['composants']}")
        print("par catégorie : " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in r["par_categorie"].items()))
        print("par type : " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in r["par_type"].items()))
        print("agents : " + ", ".join(f"{k}={v}" for k, v in sorted(r["agents"].items())))
        if "--detail" in argv:
            print("manquants :")
            for m in r["manquants"]:
                print("  - " + m)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
