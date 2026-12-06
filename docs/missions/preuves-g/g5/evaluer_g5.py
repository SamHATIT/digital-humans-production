#!/usr/bin/env python3
"""G5 — Évaluation des jeux olivia/generate_uc contre la référence Opus 5.5 (exécution 196).

Provenance : copie adaptée de docs/missions/preuves-f3/essais/evaluer.py (branche
f3/routeur-par-tache, commit b9b639df5c26490a232e6565ff5650c7a8042eb8). charger_json(), ucs(),
CHAMPS_UC et le cœur de stats_uc() (JSON, UC, champs complets, main_flow <= 6, critères G/W/T <= 4,
automatisations multiples, objets cités, Jaccard par BR) sont repris À L'IDENTIQUE.

Adaptations (dites au rapport) :
  1. quatre jeux au lieu de deux : Opus (référence), Bolt brut (F3), Bolt ajusté, Sonnet ajusté ;
  2. ajout de « titres en français » : le script F3 ne le calcule pas (la ligne figure à la fin de
     evaluation.md sans script versionné). Règle ici : titre en français si
     (mots outils français) > (mots outils anglais), ou s'il contient une lettre accentuée française
     et aucun mot outil anglais. Contrôle : doit redonner 57/57 (Opus) et 0/47 (Bolt brut) ;
  3. ajout de « critères par UC (moy.) » (longueur de la liste ; un objet {GIVEN, WHEN, THEN} compte 1) ;
  4. ajout de « acteur administrateur » : UC dont l'acteur contient admin / administrat — indice
     (pas une preuve) d'une procédure de paramétrage plutôt que d'un cas d'usage métier ;
  5. coût par appel : Opus = jetons du 05/12 × 4 $ / 20 $ par million ; Sonnet = usage mesuré ;
     Bolt = 0 $.

Usage : python evaluer_g5.py   (markdown sur stdout)
"""
from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

ICI = Path(__file__).resolve().parent
CHAMPS_UC = ["id", "title", "actor", "trigger", "main_flow", "alt_flows", "acceptance_criteria",
             "sf_objects", "sf_fields", "sf_automation"]

FR = {"de", "du", "des", "la", "le", "les", "une", "un", "et", "pour", "avec", "au", "aux", "sur",
      "par", "dans", "à", "en", "d", "l", "son", "sa", "ses", "lors", "depuis"}
EN = {"the", "of", "and", "for", "with", "to", "from", "on", "by", "in", "a", "an", "when", "into"}
ACCENTS = re.compile(r"[àâçéèêëîïôûùüÿœ]", re.I)


def charger_json(texte):
    t = (texte or "").strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1].rsplit("```", 1)[0]
    a, b = t.find("{"), t.rfind("}")
    if a < 0:
        raise ValueError("aucun objet JSON")
    return json.loads(t[a:b + 1])


def ucs(d):
    res = []
    for r in d.get("results", []):
        for u in r.get("use_cases", []):
            res.append((r.get("parent_br"), u))
    return res


def titre_fr(t):
    mots = re.findall(r"[a-zàâçéèêëîïôûùüÿœ]+", str(t).lower())
    nf, ne = sum(m in FR for m in mots), sum(m in EN for m in mots)
    return nf > ne or (bool(ACCENTS.search(str(t))) and ne == 0)


def stats_uc(texte):
    try:
        d = charger_json(texte)
    except Exception as e:  # noqa: BLE001
        return {"json": False, "erreur": str(e)[:80]}
    us = ucs(d)
    champs_ok = sum(all(k in u and u[k] not in (None, "", []) for k in CHAMPS_UC if k != "alt_flows") for _, u in us)
    mf_ok = sum(isinstance(u.get("main_flow"), list) and len(u["main_flow"]) <= 6 for _, u in us)
    ac = [u.get("acceptance_criteria") or [] for _, u in us]
    ac_ok = sum(isinstance(a, list) and 0 < len(a) <= 4 and all(
        re.search(r"given|étant donné", json.dumps(x, ensure_ascii=False), re.I)
        and re.search(r"then|alors", json.dumps(x, ensure_ascii=False), re.I) for x in a) for a in ac)
    objets = {}
    for br, u in us:
        objets.setdefault(br, set()).update(str(o).strip() for o in (u.get("sf_objects") or []))
    return {"json": True, "uc": len(us), "brs": len({b for b, _ in us}), "champs_complets": champs_ok,
            "main_flow_<=6": mf_ok, "criteres_ok": ac_ok, "objets": objets,
            "auto_multiples": sum(1 for _, u in us if len(re.findall(r"\b(flow|apex|validation rule)\b",
                                                                     str(u.get("sf_automation", "")), re.I)) > 1),
            # ajouts G5
            "titres_fr": sum(titre_fr(u.get("title", "")) for _, u in us),
            "nb_criteres": [len(a) if isinstance(a, list) else 1 for a in ac],  # objet {GIVEN,WHEN,THEN} = 1 critère
            "acteur_admin": sum(bool(re.search(r"admin", str(u.get("actor", "")), re.I)) for _, u in us),
            "titres": [str(u.get("title", "")) for _, u in us]}


def jaccard(so, sb):
    if not (so.get("json") and sb.get("json")):
        return None
    vals = []
    for br in set(so["objets"]) | set(sb["objets"]):
        a = {x.lower() for x in so["objets"].get(br, set())}
        b = {x.lower() for x in sb["objets"].get(br, set())}
        if a | b:
            vals.append(len(a & b) / len(a | b))
    return statistics.mean(vals) if vals else None


def main():
    orig = {x["id"]: x for x in json.load(open(ICI / "entrees" / "interactions_196_olivia.json"))["appels"]}
    ids = sorted(orig)
    ref = ICI / "sorties" / "reference"

    def jeu_opus(i):
        o = orig[i]
        return ((ref / f"{i}.opus.txt").read_text(), "—", o["duree_s"], o["sortie_reelle"],
                (o["tokens_input"] * 4 + o["sortie_reelle"] * 20) / 1e6)

    def jeu_bolt_brut(i):
        m = json.load(open(ref / f"{i}.bolt.meta.json"))
        return ((ref / f"{i}.bolt.txt").read_text(), m["finish_reason"], m["duree_s"], m["completion_tokens"], 0.0)

    def jeu_dossier(nom):
        def f(i):
            p = ICI / "sorties" / nom / f"{i}.txt"
            if not p.exists():
                return None
            m = json.load(open(ICI / "sorties" / nom / f"{i}.meta.json"))
            fin = m.get("finish_reason") or m.get("stop_reason")
            sortie = m.get("completion_tokens") or m.get("usage", {}).get("output_tokens")
            return (p.read_text(), fin, m["duree_s"], sortie, m.get("cout_usd", 0.0))
        return f

    jeux = {"Opus 5.5 (réf., 05/12)": jeu_opus, "Bolt brut (F3)": jeu_bolt_brut,
            "Bolt ajusté (G5)": jeu_dossier("bolt_ajuste"), "Sonnet ajusté (G5)": jeu_dossier("sonnet_ajuste")}
    print("# G5 — olivia/generate_uc : quatre jeux contre la référence Opus 5.5 (exécution 196), sortie brute de evaluer_g5.py\n")
    print("| appel | jeu | JSON | fin | UC | champs complets | main_flow ≤ 6 | critères G/W/T ≤ 4 | titres FR | acteur admin | durée s | sortie (jetons) | coût $ | Jaccard objets / Opus |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    tot = {n: {"json": 0, "n": 0, "uc": 0, "champs": 0, "gwt": 0, "fr": 0, "admin": 0, "crit": [], "duree": [],
               "sortie": 0, "cout": 0.0, "jacc": []} for n in jeux}
    titres = {n: {} for n in jeux}
    for i in ids:
        so = stats_uc(jeu_opus(i)[0])
        for nom, f in jeux.items():
            r = f(i)
            if r is None:
                print(f"| {i} | {nom} | (absent) |||||||||||")
                continue
            texte, fin, duree, sortie, cout = r
            s = stats_uc(texte)
            j = None if nom.startswith("Opus") else jaccard(so, s)
            t = tot[nom]
            t["n"] += 1
            t["json"] += bool(s.get("json"))
            t["uc"] += s.get("uc", 0)
            t["champs"] += s.get("champs_complets", 0)
            t["gwt"] += s.get("criteres_ok", 0)
            t["fr"] += s.get("titres_fr", 0)
            t["admin"] += s.get("acteur_admin", 0)
            t["crit"] += s.get("nb_criteres", [])
            t["duree"].append(duree)
            t["sortie"] += sortie or 0
            t["cout"] += cout
            if j is not None:
                t["jacc"].append(j)
            titres[nom][i] = s.get("titres", [])
            print(f"| {i} | {nom} | {'oui' if s.get('json') else 'NON ' + s.get('erreur', '')} | {fin} | {s.get('uc', '—')} | "
                  f"{s.get('champs_complets', '—')} | {s.get('main_flow_<=6', '—')} | {s.get('criteres_ok', '—')} | "
                  f"{s.get('titres_fr', '—')} | {s.get('acteur_admin', '—')} | {duree:.0f} | {sortie} | {cout:.4f} | "
                  f"{'' if j is None else f'{j:.2f}'} |")
    print("\n## Totaux\n")
    print("| jeu | JSON valides | UC | champs complets | critères G/W/T conformes (UC) | titres en français | critères / UC (moy.) | acteur admin | durée somme / médiane s | sortie (jetons) | coût $ (14 appels) | Jaccard moyen / Opus |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for nom, t in tot.items():
        jm = f"{statistics.mean(t['jacc']):.2f}" if t["jacc"] else "—"
        cm = f"{statistics.mean(t['crit']):.2f}" if t["crit"] else "—"
        print(f"| {nom} | {t['json']}/{t['n']} | {t['uc']} | {t['champs']} | {t['gwt']}/{t['uc']} | {t['fr']}/{t['uc']} | {cm} | "
              f"{t['admin']} | {sum(t['duree']):.0f} / {statistics.median(t['duree']):.0f} | {t['sortie']} | {t['cout']:.4f} | {jm} |")
    print("\n## Titres (pour la lecture humaine)\n")
    for nom in jeux:
        print(f"\n### {nom}\n")
        for i in ids:
            for tt in titres[nom].get(i, []):
                print(f"- {i} : {tt}")


if __name__ == "__main__":
    main()
