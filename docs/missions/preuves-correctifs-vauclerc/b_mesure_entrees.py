"""Lot B — ce que chaque expert reçoit vraiment, et ce qui y manque (hors ligne, sans appel LLM).

Les agents réels (Jordan, Aisha, Lucas) sont exécutés avec un faux `_call_llm` qui capture le
prompt ; Elena est mesurée par ses fonctions d'entrée (socle + lots), dont on compare aussi
l'empreinte (aucune régression attendue). Jetons ESTIMÉS : caractères / 2,3 (ratio mesuré sur
les journaux de 196, preuves-f1/f12_tailles_entrees_196.md : 33 463 car. → 14 795 jetons).

usage (depuis backend/) : python ../docs/missions/preuves-correctifs-vauclerc/b_mesure_entrees.py [n_uc | 198]
(198 = exécution 198 réelle, fixture vauclerc_ctx198.json.gz ; un autre nombre agrandit 196)
"""
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.path.insert(0, ".")
from donnees_196 import contexte_196, contexte_198, agrandir, FOCUS

RATIO = 2.3
CLES_AVANT = ("project", "architecture", "use_cases", "gaps", "wbs")


def _nom(o):
    if isinstance(o, dict):
        for k in ("api_name", "rule_name", "name", "developer_name", "id"):
            if isinstance(o.get(k), str) and o[k]:
                return o[k]
    return None


def inventaire(ctx):
    a = ctx["architecture"]; dm = a.get("data_model") or {}; ad = a.get("automation_design") or {}
    objets, champs, regles = [], [], []
    for liste in ("standard_objects", "custom_objects"):
        for o in dm.get(liste) or []:
            objets.append(_nom(o))
            for cle in ("fields", "custom_fields", "new_fields"):
                for f in o.get(cle) or []:
                    if _nom(f):
                        champs.append((_nom(o), _nom(f)))
            for r in o.get("validation_rules") or []:
                if _nom(r):
                    regles.append(_nom(r))
    regles += [_nom(r) for r in ad.get("validation_rules") or [] if _nom(r)]
    # Suite du 08/12 : chez Vauclerc (198), Marcus range aussi des champs dans automation_design.
    champs += [(c.get("object"), _nom(c)) for c in ad.get("custom_fields") or [] if _nom(c)]
    formules = [r["formula"] for o in [x for l in ("standard_objects", "custom_objects") for x in dm.get(l) or []]
                for r in o.get("validation_rules") or [] if isinstance(r, dict) and r.get("formula")]
    formules += [r["formula"] for r in ad.get("validation_rules") or [] if isinstance(r, dict) and r.get("formula")]
    noms = lambda xs: [_nom(x) for x in xs or [] if _nom(x)]
    return {"objets": objets, "champs": champs, "regles_validation": regles, "formules_validation": formules,
            "flows": noms(ad.get("flows")), "classes_apex": noms(ad.get("apex_classes")),
            "triggers": noms(ad.get("apex_triggers"))}


def taches(ctx, agent=None):
    return [t["id"] for p in ctx["wbs"]["phases"] for t in p["tasks"]
            if agent is None or t.get("assigned_agent") == agent]


def present(texte, s):
    s = str(s)
    return s in texte or json.dumps(s, ensure_ascii=False)[1:-1] in texte


def manquants(texte, elements):
    return [e for e in elements if not present(texte, e if not isinstance(e, tuple) else e[1])]


def controles(nom, ctx, texte):
    inv = inventaire(ctx)
    ucs = ctx["use_cases"]
    c = {"uc": manquants(texte, [u["id"] for u in ucs]),
         "taches_wbs": manquants(texte, taches(ctx)),
         "ecarts": manquants(texte, [g["id"] for g in ctx["gaps"]])}
    if nom == "trainer":
        c["criteres_acceptation"] = manquants(texte, [ac for u in ucs for ac in u.get("acceptance_criteria") or []])
        c["acteurs"] = manquants(texte, sorted({u.get("actor") for u in ucs if u.get("actor")}))
        c["effectifs_wbs"] = manquants(texte, list(ctx["wbs"].get("resource_allocation") or {}))
        c["taches_lucas"] = manquants(texte, taches(ctx, "Lucas"))
        # Ligne propre à 196 (sans objet sur 198) : contrôlée seulement si le contexte la contient.
        if "2 agents + 1 responsable" in json.dumps(ctx, ensure_ascii=False):
            c["volumes_utilisateurs"] = manquants(texte, ["2 agents + 1 responsable"])
    if nom == "devops":
        for k in ("objets", "champs", "regles_validation", "flows", "classes_apex", "triggers"):
            c[k] = manquants(texte, inv[k])
        c["phases_wbs"] = manquants(texte, [p["id"] for p in ctx["wbs"]["phases"]])
        c["taches_jordan"] = manquants(texte, taches(ctx, "Jordan"))
    if nom == "data":
        for k in ("objets", "champs", "regles_validation"):
            c[k] = manquants(texte, inv[k])
        # Suite du 08/12 : Aisha a besoin de la formule (une règle bloque un chargement), pas du seul nom.
        c["formules_validation"] = manquants(texte, inv["formules_validation"])
        c["volumes"] = manquants(texte, list((ctx["uc_digest"].get("data_volume_estimates") or {})))
        c["migration_considerations"] = manquants(texte, ctx["gap_analysis"].get("migration_considerations") or [])
        c["integrations"] = manquants(texte, [_nom(i) for i in ctx["architecture"].get("integration_points") or [] if _nom(i)])
        c["taches_aisha"] = manquants(texte, taches(ctx, "Aisha"))
    return c


def prompt_agent(nom, ctx_entree):
    import importlib
    mod, cls, mode = {"devops": ("agents.roles.salesforce_devops", "DevOpsAgent", "spec"),
                      "data": ("agents.roles.salesforce_data_migration", "DataMigrationAgent", "spec"),
                      "trainer": ("agents.roles.salesforce_trainer", "TrainerAgent", "sds_strategy")}[nom]
    agent = getattr(importlib.import_module(mod), cls)()
    vus = []
    agent._call_llm = lambda prompt, *a, **k: (vus.append(prompt), ('{"ok": true}', 1, 1, "faux", "faux"))[1]
    agent._get_rag_context = lambda *a, **k: ""
    agent._log_interaction = lambda *a, **k: None
    sortie = agent.run({"mode": mode, "input_content": json.dumps(dict(ctx_entree, focus=FOCUS[nom]), ensure_ascii=False),
                        "execution_id": 0, "project_id": 0})
    assert sortie.get("success"), sortie
    return vus[0]


def entree_orchestrateur(ctx):
    """Le contexte commun tel que l'orchestrateur le bâtit (_execute_from_phase4) : les cinq clés
    d'avant, plus, après le lot B, les compléments de extraits_experts.complements_contexte."""
    base = {k: ctx[k] for k in CLES_AVANT}
    try:
        from app.services.extraits_experts import complements_contexte
    except ImportError:
        return base
    base.update(complements_contexte(ctx["uc_digest"], {"gaps": ctx["gaps"], **ctx["gap_analysis"]}))
    return base


def main(n_uc=None):
    ctx = contexte_198() if n_uc == 198 else contexte_196()
    if n_uc and n_uc != 198:
        ctx = agrandir(ctx, n_uc)
    print(f"Jeu : {'198' if n_uc == 198 else '196'} réel{f' agrandi à {n_uc} UC' if n_uc and n_uc != 198 else ''} — {len(ctx['use_cases'])} UC, "
          f"{len(taches(ctx))} tâches, {len(ctx['gaps'])} écarts\n")
    entree = entree_orchestrateur(ctx)
    for nom in ("devops", "data", "trainer"):
        texte = prompt_agent(nom, entree)
        c = controles(nom, ctx, texte)
        print(f"## {nom} : {len(texte):,} car. ≈ {len(texte) / RATIO:,.0f} jetons")
        for k, v in c.items():
            total = {"uc": len(ctx["use_cases"]), "taches_wbs": len(taches(ctx)), "ecarts": len(ctx["gaps"])}.get(k)
            etat = "OK" if not v else f"MANQUE {len(v)}" + (f" — ex. {v[:3]}" if v else "")
            print(f"  {k:26} {etat}")
        print()
    from app.services import elena_decoupe as ed
    socle = ed.entree_socle(dict(entree, focus="quality_assurance"))
    lots = [ed.entree_lot(dict(entree, focus="quality_assurance"), l) for l in ed.decouper_ucs(ctx["use_cases"])]
    h = hashlib.sha256((socle + "".join(lots)).encode()).hexdigest()[:16]
    print(f"## qa (Elena) : socle {len(socle):,} car. ≈ {len(socle) / RATIO:,.0f} jetons ; "
          f"{len(lots)} lots, le plus gros {max(map(len, lots)):,} car. ; empreinte {h}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
