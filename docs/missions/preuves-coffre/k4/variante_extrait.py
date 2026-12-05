"""K4 — variante : mêmes fiches du coffre, extraits de 6 000 caractères au lieu de 1 500 (40 questions Apex du 02/12).

Pourquoi : au premier dépouillement, plusieurs défaites du coffre tiennent à des « Facts » coupés par la borne de
1 500 caractères (APEX-02, AX-05 : limites chiffrées absentes). Le 02/12 donnait jusqu'à 6 000 caractères par fiche.
Seule la taille de l'extrait change : même sélection (domaines de Diego, seuil 0,5, 5 fiches), même consigne
« potentiel », même générateur (Bolt), même réponse RAG en face, juge Inkling à l'aveugle (indicatif).

Phases : recuperation | generation | jugement | resume. Sorties : variante_6000_*.json.
"""
import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ICI = Path(__file__).parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, "/root/workspace/wt-ui-adaptative/backend")
import comparer_k4 as c  # noqa: E402

TAILLE = 6000
F_REC, F_GEN, F_JUG = "variante_6000_recuperation.json", "variante_6000_generation.json", "variante_6000_jugement.json"


def questions():
    return [q for q in json.load(open(ICI / "questions_k4.json"))["questions"]
            if q["agent"] == "diego" and q["vues"] == ["potentiel"]]


def recuperation():
    from app.services import coffre_service
    coffre_service.EXTRAIT_MAX = TAILLE
    coffre_service._index = coffre_service.IndexCoffre.construire(Path(os.environ["DH_COFFRE_PATH"]))
    out = {}
    for q in questions():
        res = coffre_service.rechercher(q["question"], 5, "apex_developer")
        retenues = [f for f in res if f.couverture >= coffre_service.seuil_couverture()]
        out[q["id"]] = {"sources": [f"coffre:{f.nom}" for f in retenues],
                        "contexte": "\n\n---\n\n".join(f.extrait for f in retenues)[:40000]}
        out[q["id"]]["taille"] = len(out[q["id"]]["contexte"])
    c.ecrire(F_REC, out)
    print(len(out), "questions ; taille médiane", sorted(x["taille"] for x in out.values())[len(out) // 2])


def generation():
    rec = json.load(open(ICI / F_REC))
    gen = c.charger(F_GEN, {})
    taches = [(q, c.REPONSE_POTENTIEL.format(q=q["question"], c=rec[q["id"]]["contexte"] or "(none)"))
              for q in questions() if q["id"] not in gen]

    def faire(t):
        return t[0]["id"], c.appeler(c.BOLT, t[1], 1200)
    with ThreadPoolExecutor(4) as ex:
        for qid, r in ex.map(faire, taches):
            gen[qid] = r
    c.ecrire(F_GEN, gen)
    print(len(gen), "réponses")


def jugement():
    gen6 = json.load(open(ICI / F_GEN))
    gen = json.load(open(ICI / "generation_k4.json"))
    jug = c.charger(F_JUG, {})
    rnd = random.Random(20261205)
    paires = []
    for q in questions():
        a_rag = gen.get(f"{q['id']}|potentiel|rag", {}).get("texte")
        a_cof = gen6.get(q["id"], {}).get("texte")
        a_est_coffre = rnd.random() < 0.5
        if not a_rag or not a_cof or "prefere" in jug.get(q["id"], {}):
            continue
        a, b = (a_cof, a_rag) if a_est_coffre else (a_rag, a_cof)
        paires.append({"cle": q["id"], "A": "coffre" if a_est_coffre else "rag",
                       "prompt": c.JUGE.format(q=q["question"], a=a, b=b)})

    def faire(p):
        essais = []
        for temperature in (0.2, 0.2, 0.6):   # même règle que comparer_k4.jugement (4e passage)
            r = c.appeler(c.INKLING, p["prompt"], 12000, raisonner=True, temperature=temperature)
            try:
                v = c.traduire(c.lire_verdict(r.get("texte")), p["A"])
                v["essais_rates"] = essais
                v["temperature"] = temperature
                return p["cle"], v
            except Exception as e:  # noqa: BLE001
                essais.append(f"{e} fin={r.get('fin')}")
        return p["cle"], {"erreur": " | ".join(essais)}
    with ThreadPoolExecutor(4) as ex:
        for cle, v in ex.map(faire, paires):
            jug[cle] = v
            c.ecrire(F_JUG, jug)
            print(cle, v.get("prefere"), flush=True)


def resume():
    import collections
    jug = json.load(open(ICI / F_JUG))
    base = json.load(open(ICI / "jugement_inkling_k4.json"))
    ids = [q["id"] for q in questions()]
    v6 = collections.Counter(jug[i]["prefere"] for i in ids if "prefere" in jug.get(i, {}))
    v15 = collections.Counter(base[f"{i}|potentiel"]["prefere"] for i in ids if "prefere" in base.get(f"{i}|potentiel", {}))
    print("extraits 1 500 :", dict(v15), "| extraits 6 000 :", dict(v6), "| erreurs juge 6 000 :",
          sum(1 for i in ids if "erreur" in jug.get(i, {})))


if __name__ == "__main__":
    {"recuperation": recuperation, "generation": generation, "jugement": jugement, "resume": resume}[sys.argv[1]]()
