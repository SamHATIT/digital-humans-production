#!/usr/bin/env python3
"""Récupère d'un JSON tronqué la plus longue tête valide : coupe après le dernier objet complet et
referme les crochets/accolades ouverts. Sert UNIQUEMENT à mesurer ce qu'une réponse coupée contenait ;
le résultat est marqué « tronqué_récupéré » et n'est jamais présenté comme un WBS valide.

Usage : python recuperer_tronque.py reponse_brute.txt sortie.json
"""
import json
import sys


def recuperer(t: str):
    t = t.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1]
    t = t[t.find("{"):]
    pile, dans_chaine, echap = [], False, False
    coupes = []  # positions juste après un objet/tableau fermé, avec la pile à cet instant
    for i, ch in enumerate(t):
        if dans_chaine:
            if echap:
                echap = False
            elif ch == "\\":
                echap = True
            elif ch == '"':
                dans_chaine = False
            continue
        if ch == '"':
            dans_chaine = True
        elif ch in "{[":
            pile.append(ch)
        elif ch in "}]":
            if not pile:  # fermeture orpheline (texte après un premier objet complet) : ignorée
                continue
            pile.pop()
            coupes.append((i + 1, list(pile)))
    for pos, p in reversed(coupes):
        tete = t[:pos].rstrip().rstrip(",")
        fin = "".join("}" if c == "{" else "]" for c in reversed(p))
        try:
            return json.loads(tete + fin), pos, len(t)
        except json.JSONDecodeError:
            continue
    raise ValueError("rien de récupérable")


if __name__ == "__main__":
    obj, pos, total = recuperer(open(sys.argv[1]).read())
    obj["_statut"] = f"tronqué_récupéré : {pos}/{total} caractères conservés"
    json.dump(obj, open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
    n = sum(len(p.get("tasks", [])) for p in obj.get("phases", []))
    print(f"conservé {pos}/{total} caractères ; phases {len(obj.get('phases', []))} ; tâches {n}")
