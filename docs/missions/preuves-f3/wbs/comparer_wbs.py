#!/usr/bin/env python3
"""F3.3 — Comparaison de WBS : complétude, cohérence des dépendances, attribution aux agents du BUILD.

Usage : python comparer_wbs.py nom1=wbs1.json nom2=wbs2.json ...  > comparaison.md

Mêmes règles pour tous les WBS :
  - complétude : inventaire.controle (présence nominale, mot du type si nom partagé) ;
  - phase BUILD d'une tâche : TASK_TYPE_TO_PHASE lu dans backend/app/services/phased_build_executor.py
    (analyse syntaxique, pas d'import), repli par agent recopié de group_tasks_by_phase ;
  - dépendances : identifiants inconnus, auto-dépendances, cycles (composantes fortement connexes),
    violations de l'ordre du BUILD (T dépend de U alors que la phase BUILD de U est postérieure
    à celle de T : le BUILD exécute les phases 1 à 6 dans l'ordre, U n'existera pas encore) ;
  - dépendances implicites : T nomme un composant C de l'inventaire construit par une autre tâche U
    (U cite C et son task_type est un type de construction de C) ; la référence est « satisfaite »
    si une telle U est un prédécesseur transitif de T ;
  - attribution : agent attendu pour le task_type selon la table TASK TYPES du prompt de production
    (marcus_architect.yaml) ; types inconnus du BUILD.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

ICI = Path(__file__).resolve().parent
DEPOT = ICI.parents[3]
sys.path.insert(0, str(ICI))
from inventaire import controle, couvert, taches, texte_tache  # noqa: E402


def table_phases():
    src = (DEPOT / "backend/app/services/phased_build_executor.py").read_text()
    for n in ast.parse(src).body:
        if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "TASK_TYPE_TO_PHASE" for t in n.targets):
            return ast.literal_eval(n.value)
    raise SystemExit("TASK_TYPE_TO_PHASE introuvable")


def table_agents():
    p = yaml.safe_load(open(DEPOT / "backend/prompts/agents/marcus_architect.yaml"))["modes"]["wbs"]["prompt"]
    bloc = p[p.index("## TASK TYPES"):p.index("## TASK ASSIGNMENT RULES")]
    res = {}
    for ligne in bloc.splitlines():
        m = re.match(r"\|\s*([a-z_]+)\s*\|\s*([A-Za-z]+)\s*\|", ligne)
        if m and m.group(1) != "type":
            res[m.group(1)] = m.group(2)
    return res


PHASES = table_phases()
AGENT_ATTENDU = table_agents()


def phase_build(t):
    """Recopie de PhasedBuildExecutor.group_tasks_by_phase (sans la reclassification des règles de validation)."""
    tt = (t.get("task_type") or "").lower()
    ag = (t.get("assigned_agent") or "").lower()
    p = PHASES.get(tt)
    if p:
        return p
    if ag in ("raj", "admin"):
        if any(k in tt for k in ["object", "field", "record"]):
            return 1
        if any(k in tt for k in ["flow", "valid", "approval"]):
            return 4
        return 5
    return {"diego": 2, "apex": 2, "zara": 3, "lwc": 3, "aisha": 6, "data": 6, "jordan": 6, "devops": 6,
            "lucas": 6, "trainer": 6, "elena": 2, "qa": 2, "qa_tester": 2}.get(ag, 6)


TYPES_CONSTRUCTION = {
    "GlobalValueSet": {"dev_data_model"}, "CustomObject": {"dev_data_model"},
    "CustomMetadataType": {"dev_data_model"}, "StandardObjectExtension": {"dev_data_model"},
    "Role": {"config_sharing", "setup_permissions", "config_profiles"},
    "PublicGroup": {"config_sharing", "setup_permissions", "config_profiles"},
    "Queue": {"config_sharing", "config_apps", "setup_permissions"},
    "SharingRule": {"config_sharing"},
    "CustomPermission": {"config_profiles", "setup_permissions"},
    "PermissionSet": {"config_profiles", "setup_permissions"},
    "PermissionSetGroup": {"config_profiles", "setup_permissions"},
    "ValidationRule": {"dev_validation"}, "Flow": {"dev_flow"},
    "ApexTrigger": {"dev_apex"}, "ApexClass": {"dev_apex"}, "ScheduledJob": {"dev_apex"},
    "PlatformEvent": {"dev_data_model", "dev_apex"},
    "CustomNotificationType": {"config_apps", "dev_flow", "dev_data_model"},
    "EmailServicesAddress": {"config_apps"}, "EntitlementProcess": {"config_apps", "dev_flow"},
    "LightningApp": {"config_apps"}, "FlexiPage": {"config_layouts", "config_apps"},
    "LWC": {"dev_lwc"}, "QuickAction": {"config_layouts", "config_apps"},
    "ReportType": {"config_reports"}, "Report": {"config_reports"}, "Dashboard": {"config_reports"},
    "ListView": {"config_layouts", "config_reports", "config_apps"},
}
NON_CONSTRUCTION = {"test_unit", "test_integration", "test_uat", "deploy_prepare", "deploy_execute",
                    "deploy_validate", "doc_technical", "doc_user", "doc_training"}


def types_construction(comp):
    if comp["categorie"] == "agentforce":
        return None  # aucun type dédié dans la table : toute tâche de construction compte
    return TYPES_CONSTRUCTION.get(comp["type"], set())


def analyser(nom, wbs, inventaire):
    ts = taches(wbs)
    ids = [t.get("id") for t in ts]
    par_id = {t.get("id"): t for t in ts}
    r = {"nom": nom}
    c = controle(inventaire, wbs)
    r["controle"] = c
    # dépendances
    inconnues, auto, violations = [], 0, []
    graphe = defaultdict(set)
    for t in ts:
        for d in t.get("dependencies") or []:
            if d == t.get("id"):
                auto += 1
            elif d not in par_id:
                inconnues.append(f"{t.get('id')}->{d}")
            else:
                graphe[t["id"]].add(d)
                if phase_build(par_id[d]) > phase_build(t):
                    violations.append(f"{t['id']} (BUILD {phase_build(t)}, {t.get('task_type')}) -> "
                                      f"{d} (BUILD {phase_build(par_id[d])}, {par_id[d].get('task_type')})")
    r["dep_total"] = sum(len(t.get("dependencies") or []) for t in ts)
    r["dep_inconnues"] = inconnues
    r["dep_auto"] = auto
    r["violations_ordre_build"] = violations
    # cycles : Tarjan
    index, low, pile, sur, scc, cpt = {}, {}, [], set(), [], [0]

    def strong(v):
        index[v] = low[v] = cpt[0]
        cpt[0] += 1
        pile.append(v)
        sur.add(v)
        for w in graphe[v]:
            if w not in index:
                strong(w)
                low[v] = min(low[v], low[w])
            elif w in sur:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = pile.pop()
                sur.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                scc.append(sorted(comp))
    sys.setrecursionlimit(10000)
    for v in ids:
        if v and v not in index:
            strong(v)
    r["cycles"] = scc
    # prédécesseurs transitifs
    memo = {}

    def preds(v, vus=None):
        if v in memo:
            return memo[v]
        vus = vus or set()
        res = set()
        for d in graphe[v]:
            if d in vus:
                continue
            res.add(d)
            res |= preds(d, vus | {v})
        memo[v] = res
        return res
    textes = {t.get("id"): texte_tache(t) for t in ts}
    porteurs = {}
    for comp in inventaire:
        tc = types_construction(comp)
        porteurs[comp["api_name"]] = [t["id"] for t in ts if couvert(comp["api_name"], textes[t["id"]])
                                      and (t.get("task_type") or "") not in NON_CONSTRUCTION
                                      and (tc is None or (t.get("task_type") or "") in tc)]
    refs, ok, exemples = 0, 0, []
    for t in ts:
        if (t.get("task_type") or "") in NON_CONSTRUCTION:
            continue
        p = preds(t["id"])
        for comp in inventaire:
            us = porteurs[comp["api_name"]]
            if not us or t["id"] in us or not couvert(comp["api_name"], textes[t["id"]]):
                continue
            refs += 1
            if any(u in p for u in us):
                ok += 1
            elif len(exemples) < 12:
                exemples.append(f"{t['id']} nomme {comp['api_name']} (construit par {', '.join(us[:3])}) sans en dépendre")
    r["refs_implicites"] = refs
    r["refs_satisfaites"] = ok
    r["refs_exemples_non_satisfaites"] = exemples
    # attribution
    mauvais, inconnus = [], []
    for t in ts:
        tt = t.get("task_type") or ""
        ag = (t.get("assigned_agent") or "")
        att = AGENT_ATTENDU.get(tt)
        if tt not in PHASES:
            inconnus.append(f"{t.get('id')} type={tt!r} agent={ag}")
        if att and att != "MANUAL" and att.lower() != ag.lower():
            mauvais.append(f"{t.get('id')} {tt} -> {ag} (attendu {att})")
    r["attribution_non_conforme"] = mauvais
    r["types_inconnus_build"] = inconnus
    r["phases_build"] = dict(sorted(Counter(phase_build(t) for t in ts).items()))
    # Agentforce : où le BUILD les enverrait
    af = [comp for comp in inventaire if comp["categorie"] == "agentforce"]
    af_taches = {t["id"] for t in ts for comp in af if couvert(comp["api_name"], textes[t["id"]])
                 and (t.get("task_type") or "") not in NON_CONSTRUCTION}
    r["agentforce_taches"] = sorted(f"{i} {par_id[i].get('task_type')} {par_id[i].get('assigned_agent')} -> BUILD {phase_build(par_id[i])}"
                                    for i in af_taches)
    return r


def main(args):
    inventaire = json.load(open(ICI / "inventaire_196.json"))
    res = []
    for a in args:
        nom, chemin = a.split("=", 1)
        res.append(analyser(nom, json.load(open(chemin)), inventaire))
    print("# Comparaison des WBS — sortie brute de comparer_wbs.py\n")
    print("| critère | " + " | ".join(r["nom"] for r in res) + " |")
    print("|---|" + "---|" * len(res))

    def ligne(lib, f):
        print(f"| {lib} | " + " | ".join(str(f(r)) for r in res) + " |")
    ligne("tâches", lambda r: r["controle"]["taches"])
    ligne("phases", lambda r: r["controle"]["phases"])
    ligne("composants couverts / 172", lambda r: f'{r["controle"]["couverts"]} ({100 * r["controle"]["couverts"] / r["controle"]["composants"]:.0f} %)')
    for cat in ["donnees", "securite", "automatisations", "agentforce", "interface"]:
        ligne(f"— {cat}", lambda r, cat=cat: "{}/{}".format(*r["controle"]["par_categorie"].get(cat, [0, 0])))
    for typ in ["Flow", "ApexClass", "ApexTrigger", "PermissionSet", "GenAiPromptTemplate", "LWC", "FlexiPage", "Report"]:
        ligne(f"— {typ}", lambda r, typ=typ: "{}/{}".format(*r["controle"]["par_type"].get(typ, [0, 0])))
    ligne("dépendances déclarées", lambda r: r["dep_total"])
    ligne("dépendances vers un id inconnu", lambda r: len(r["dep_inconnues"]))
    ligne("auto-dépendances", lambda r: r["dep_auto"])
    ligne("cycles (composantes)", lambda r: len(r["cycles"]))
    ligne("violations de l'ordre du BUILD", lambda r: len(r["violations_ordre_build"]))
    ligne("références implicites satisfaites", lambda r: f'{r["refs_satisfaites"]}/{r["refs_implicites"]}'
          + (f' ({100 * r["refs_satisfaites"] / r["refs_implicites"]:.0f} %)' if r["refs_implicites"] else ""))
    ligne("attribution non conforme à la table", lambda r: len(r["attribution_non_conforme"]))
    ligne("types inconnus du BUILD", lambda r: len(r["types_inconnus_build"]))
    ligne("agents", lambda r: ", ".join(f"{k}={v}" for k, v in sorted(r["controle"]["agents"].items())))
    ligne("tâches par phase BUILD (1..6)", lambda r: r["phases_build"])
    for r in res:
        print(f"\n## {r['nom']} — détails\n")
        print("Composants manquants : " + (", ".join(r["controle"]["manquants"]) or "aucun") + "\n")
        print("Violations de l'ordre du BUILD : " + ("; ".join(r["violations_ordre_build"][:25]) or "aucune")
              + (f" … (+{len(r['violations_ordre_build']) - 25})" if len(r["violations_ordre_build"]) > 25 else "") + "\n")
        print("Cycles : " + (str(r["cycles"]) if r["cycles"] else "aucun") + "\n")
        print("Dépendances inconnues : " + (", ".join(r["dep_inconnues"][:20]) or "aucune") + "\n")
        print("Références implicites non satisfaites (exemples) : " + ("; ".join(r["refs_exemples_non_satisfaites"]) or "aucune") + "\n")
        print("Attribution non conforme : " + ("; ".join(r["attribution_non_conforme"][:20]) or "aucune") + "\n")
        print("Types inconnus du BUILD : " + ("; ".join(r["types_inconnus_build"][:20]) or "aucun") + "\n")
        print("Tâches Agentforce (type, agent, phase BUILD) : " + ("; ".join(r["agentforce_taches"]) or "aucune") + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
