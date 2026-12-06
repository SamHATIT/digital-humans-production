"""G6 — exporte les libellés de rôle des agents (agents_registry.yaml, seule source) vers le front.

usage :
  python tools/exporter_roles_agents.py            # écrit frontend/src/lib/rolesAgents.generated.ts
  python tools/exporter_roles_agents.py --verifier # code 1 si le fichier du front n'est plus à jour
Les clés : l'identifiant canonique (sophie…) et chacun de ses alias (pm, ba…), comme le front
les emploie.
"""
import json
import sys
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parents[1]
REGISTRE = RACINE / "backend" / "config" / "agents_registry.yaml"
CIBLE = RACINE / "frontend" / "src" / "lib" / "rolesAgents.generated.ts"


def contenu() -> str:
    agents = yaml.safe_load(REGISTRE.read_text(encoding="utf-8"))["agents"]
    roles = {}
    for aid, a in agents.items():
        lib = a.get("libelle_role")
        if not (isinstance(lib, dict) and lib.get("fr") and lib.get("en")):
            raise SystemExit(f"{aid} : libelle_role {{en, fr}} absent de agents_registry.yaml")
        for cle in [aid, *(a.get("aliases") or [])]:
            roles[cle] = {"en": lib["en"], "fr": lib["fr"]}
    corps = json.dumps(roles, ensure_ascii=False, indent=2)
    return ("// Fichier GÉNÉRÉ par tools/exporter_roles_agents.py depuis\n"
            "// backend/config/agents_registry.yaml (seule source). Ne pas éditer à la main.\n"
            f"export const ROLES_AGENTS: Record<string, {{ en: string; fr: string }}> = {corps};\n")


if __name__ == "__main__":
    attendu = contenu()
    if "--verifier" in sys.argv:
        actuel = CIBLE.read_text(encoding="utf-8") if CIBLE.exists() else ""
        if actuel != attendu:
            print(f"{CIBLE} n'est pas à jour : relancer tools/exporter_roles_agents.py")
            sys.exit(1)
        print("rôles du front à jour")
    else:
        CIBLE.write_text(attendu, encoding="utf-8")
        print(f"écrit : {CIBLE}")
