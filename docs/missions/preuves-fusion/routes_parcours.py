"""Chaque appel HTTP du script de parcours a-t-il une route dans l'application (import, sans serveur) ?"""
import re, sys
sys.path.insert(0, ".")
from app.main import app
def toutes(routes, prefixe=""):
    """Déplie les routeurs inclus (fastapi 0.16x : _IncludedRouter, cf. tests/routes_montees.py)."""
    for r in routes:
        contexte = getattr(r, "include_context", None)
        if contexte is not None:
            yield from toutes(contexte.included_router.routes, prefixe + (contexte.prefix or ""))
        elif getattr(r, "methods", None):
            for m in r.methods:
                yield m, prefixe + r.path
connues = set(toutes(app.routes))
print(len(connues), "couples (méthode, chemin) montés")
src = open("scripts/atelier/parcours_sds.py", encoding="utf-8").read()
appels = re.findall(r'"(GET|POST|PUT|DELETE)",\s*f?"(/api/[^"]+)"', src)
appels += [("GET", c) for c in re.findall(r'cli\.http\.get\(f"(/api/[^"]+)"', src)]
def motif(chemin):
    return re.compile("^" + re.sub(r"\{[^}]+\}", "[^/]+", chemin) + "$")
manquants = 0
for methode, chemin in appels:
    gabarit = re.sub(r"\{[^}]+\}", "X", chemin)
    ok = any(m == methode and motif(p).match(gabarit) for m, p in connues)
    manquants += not ok
    print(("OK      " if ok else "ABSENTE ") + f"{methode} {chemin}")
print(f"{len(appels)} appels, {manquants} sans route")
