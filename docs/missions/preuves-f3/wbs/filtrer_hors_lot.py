#!/usr/bin/env python3
"""F3.3 (a) — Retire du WBS Bolt assemblé les tâches « hors lot » (décision 9 du rapport).

Bolt reçoit la liste de tous les noms du projet (pour les dépendances) et produit parfois des tâches
pour des composants d'autres lots. Règle : dans les phases 1 à 5 (une par catégorie), une tâche qui
a au moins un composant de l'inventaire et AUCUN de la catégorie de sa phase
est retirée ; une tâche sans composant inventorié est gardée et comptée à part. Les dépendances vers une tâche
retirée sont reportées sur la tâche restante qui porte le même composant (jamais vers une
catégorie postérieure, même règle que l'assembleur), sinon supprimées.
Tout est journalisé ; rien n'est retiré de la phase transverse.

Usage : python filtrer_hors_lot.py sorties/bolt/wbs_bolt.json sorties/bolt/wbs_bolt_filtre.json
"""
import json
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ORDRE = ["donnees", "securite", "automatisations", "agentforce", "interface"]


def main(entree, sortie):
    wbs = json.load(open(entree))
    inv = json.load(open(ICI / "inventaire_196.json"))
    cat_de = {}
    for c in inv:
        cat_de.setdefault(c["api_name"].lower(), set()).add(c["categorie"])
    retirees, journal, inconnus = {}, [], []
    for k, ph in enumerate(wbs["phases"][:len(ORDRE)]):
        cat = ORDRE[k]
        garde = []
        for t in ph["tasks"]:
            comps = [str(n).lower() for n in t.get("components", [])]
            connus = [n for n in comps if n in cat_de]
            if not connus:
                inconnus.append(t["id"])  # aucun composant de l'inventaire : on ne juge pas, on garde
            if connus and not any(cat in cat_de[n] for n in connus):
                retirees[t["id"]] = t
                journal.append(f"{t['id']} retirée de {cat} : composants {t.get('components')} "
                               f"(catégories {sorted(set().union(*[cat_de.get(n, {'hors inventaire'}) for n in comps]))})"
                               f" — « {t.get('name')} »")
            else:
                garde.append(t)
        ph["tasks"] = garde
    restantes = [t for ph in wbs["phases"] for t in ph["tasks"]]
    rang = {t["id"]: k for k, ph in enumerate(wbs["phases"]) for t in ph["tasks"]}
    porteur = {}
    for t in restantes:
        for n in t.get("components", []):
            porteur.setdefault(str(n).lower(), t["id"])
    reportees = supprimees = 0
    for t in restantes:
        nouv = set()
        for d in t.get("dependencies", []):
            if d not in retirees:
                nouv.add(d)
                continue
            propres = {str(n).lower() for n in t.get("components", [])}
            comps_d = {str(n).lower() for n in retirees[d].get("components", [])}
            if propres & comps_d:
                # la tâche retirée était un doublon de celle-ci (elle porte un même composant) : pas de
                # report, sinon les tâches sœurs dépendraient l'une de l'autre (cycles)
                supprimees += 1
                journal.append(f"{t['id']} : dépendance {d} supprimée (doublon hors lot de cette tâche)")
                continue
            cibles = {porteur[n] for n in comps_d if n in porteur} - {t["id"]}
            # même règle que l'assembleur : pas de dépendance vers une catégorie postérieure
            tardives = {c for c in cibles if rang[c] > rang[t["id"]]}
            if tardives:
                journal.append(f"{t['id']} : report de {d} vers {sorted(tardives)} écarté (catégorie postérieure)")
            cibles -= tardives
            if cibles:
                nouv |= cibles
                reportees += 1
                journal.append(f"{t['id']} : dépendance {d} reportée sur {sorted(cibles)}")
            else:
                supprimees += 1
                journal.append(f"{t['id']} : dépendance {d} supprimée (aucun porteur restant)")
        t["dependencies"] = sorted(nouv)
    wbs["_filtre_hors_lot"] = {"taches_retirees": len(retirees), "dependances_reportees": reportees,
                               "dependances_supprimees": supprimees,
                               "taches_gardees_sans_composant_inventorie": len(inconnus)}
    json.dump(wbs, open(sortie, "w"), ensure_ascii=False, indent=1)
    Path(sortie).with_suffix(".journal.txt").write_text("\n".join(journal) + "\n")
    print(json.dumps(wbs["_filtre_hors_lot"], ensure_ascii=False),
          f"; tâches restantes {len(restantes)}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
