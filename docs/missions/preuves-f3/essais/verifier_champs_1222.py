#!/usr/bin/env python3
"""F3.4 — Vérifie les trois « incomplet » / « absent » du témoin Sonnet dans la conception révisée 1222 :
un nom est-il DÉFINI (valeur d'une clé api_name ou name) ou seulement cité dans le texte ?
Usage : python verifier_champs_1222.py [chemin conception_revisee_1222.json]"""
import json
import sys

CHEMIN = sys.argv[1] if len(sys.argv) > 1 else "/root/workspace/essai-anthropic-20261205/apres-revision/conception_revisee_1222.json"
NOMS = ["Create_Task_On_Warning__c", "Resolved__c", "Warning_Threshold_Pct__c", "Warning_Threshold_Percent__c", "BotVersion"]

texte = open(CHEMIN).read()
d = json.loads(texte)
definis = {}


def parcourir(o, chemin):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("api_name", "name") and v in NOMS:
                definis.setdefault(v, []).append(chemin)
            parcourir(v, f"{chemin}/{k}")
    elif isinstance(o, list):
        for i, x in enumerate(o):
            parcourir(x, f"{chemin}[{i}]")


parcourir(d, "")
for n in NOMS:
    print(f"{n} : cité {texte.count(n)} fois ; défini comme api_name/name : {definis.get(n, 'jamais')}")
