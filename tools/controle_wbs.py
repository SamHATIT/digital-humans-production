#!/usr/bin/env python3
"""Mission F1 — F1.1(a) : contrôle par script de la complétude d'un WBS.

Usage :
    DATABASE_URL=... python tools/controle_wbs.py <execution_id>
    python tools/controle_wbs.py --fichiers conception.json wbs.json

La commande lit, en lecture seule (SELECT uniquement), la conception et le WBS en
vigueur de l'exécution (règle unique `version_en_vigueur`). Elle vérifie ensuite
que chaque flow, classe ou trigger Apex, modèle de prompt, LWC et métadonnée
Agentforce de la conception est nommé par au moins une tâche.

Code de sortie : 0 si le WBS est complet, 1 s'il manque des éléments, 2 en cas
d'erreur.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "tools"))


def _module(nom: str, chemin: Path):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


wd = _module("wbs_decoupe", RACINE / "backend/app/services/wbs_decoupe.py")


def _contenu(brut):
    c = json.loads(brut) if isinstance(brut, str) else brut
    return c.get("content", c) if isinstance(c, dict) else c


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("execution_id", nargs="?", type=int)
    p.add_argument("--fichiers", nargs=2, metavar=("CONCEPTION", "WBS"))
    a = p.parse_args()
    if a.fichiers:
        conception = _contenu(Path(a.fichiers[0]).read_text())
        wbs = _contenu(Path(a.fichiers[1]).read_text())
    elif a.execution_id is not None:
        from lib import collect_sds as cs
        vv = cs.VERSION_EN_VIGUEUR
        conception = _contenu(cs._load_en_vigueur(a.execution_id, vv.PREFIXE_CONCEPTION,
                                                  vv.choisir_conception_en_vigueur))
        wbs = _contenu(cs._load_en_vigueur(a.execution_id, vv.PREFIXE_WBS, vv.choisir_wbs_en_vigueur))
        if not conception or not wbs:
            print(f"Exécution {a.execution_id} : conception ou WBS absent", file=sys.stderr)
            return 2
    else:
        p.error("donner un execution_id ou --fichiers")
        return 2

    inv = wd.inventaire(conception)
    manque = wd.elements_manquants(wbs, inv)
    n_taches = sum(len(ph.get("tasks") or []) for ph in wbs.get("phases") or [])
    print(f"WBS : {n_taches} tâches, {len(wbs.get('phases') or [])} phases")
    for cat in wd.CATEGORIES:
        attendus = len(inv.get(cat, []))
        absents = manque.get(cat, [])
        print(f"  {wd.LIBELLES[cat]:<22} {attendus - len(absents):>3}/{attendus:<3}"
              + (f" manquants : {', '.join(absents)}" if absents else ""))
    print("COMPLET" if not manque else "INCOMPLET")
    return 0 if not manque else 1


if __name__ == "__main__":
    sys.exit(main())
