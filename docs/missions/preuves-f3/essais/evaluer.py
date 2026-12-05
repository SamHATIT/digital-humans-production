#!/usr/bin/env python3
"""F3.4 — Évaluation sur pièces des essais Bolt contre les sorties Opus / Sonnet du 05/12.

Usage : python evaluer.py olivia | emma      (sortie markdown sur stdout)

olivia : par appel, JSON valide, fin de génération, nombre d'UC, respect du format demandé par le
         prompt (11 champs, main_flow <= 6, acceptance_criteria <= 4 au format GIVEN/WHEN/THEN,
         une automatisation par UC), recouvrement des objets Salesforce cités (Jaccard) Opus / Bolt.
emma   : par sortie, JSON valide, nombre d'écarts ;
         « recréations » = écart ADD_* (hors ADD_FIELD / ADD_TRACEABILITY) dont content.api_name est
         DÉJÀ défini dans la conception en vigueur (recherche à bornes de mot dans le JSON compact) ;
         « faux sans-définition » = un nom d'API défini dans la conception, cité dans what_is_missing
         d'un écart qui dit « sans définition / non défini / not defined / missing » ;
         variante citation : statut déclaré, citations vérifiées à l'identique dans la conception,
         statut comparé à la présence réelle du nom dans la conception (script).
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
A = Path("/root/workspace/essai-anthropic-20261205/apres-revision")
CHAMPS_UC = ["id", "title", "actor", "trigger", "main_flow", "alt_flows", "acceptance_criteria",
             "sf_objects", "sf_fields", "sf_automation"]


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
                                                                     str(u.get("sf_automation", "")), re.I)) > 1)}


def olivia():
    d = ICI / "sorties" / "olivia"
    ids = sorted({p.name.split(".")[0] for p in d.glob("*.bolt.txt")})
    print("# F3.4 — olivia/generate_uc : Bolt contre Opus 5.5 (exécution 196), sortie brute de evaluer.py\n")
    print("| appel | modèle | JSON | fin | UC | champs complets | main_flow ≤ 6 | critères G/W/T ≤ 4 | auto. multiples | durée s | sortie (jetons) | Jaccard objets |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    orig = {x["id"]: x for x in json.load(open(ICI / "entrees" / "interactions_196_uc_fix.json"))}
    tot = {"opus": {"uc": 0, "champs": 0, "duree": [], "json": 0}, "bolt": {"uc": 0, "champs": 0, "duree": [], "json": 0}}
    jacc = []
    for i in ids:
        so = stats_uc((d / f"{i}.opus.txt").read_text())
        sb = stats_uc((d / f"{i}.bolt.txt").read_text())
        mb = json.load(open(d / f"{i}.bolt.meta.json"))
        o = orig[int(i)]
        j = None
        if so.get("json") and sb.get("json"):
            vals = []
            for br in set(so["objets"]) | set(sb["objets"]):
                a, b = {x.lower() for x in so["objets"].get(br, set())}, {x.lower() for x in sb["objets"].get(br, set())}
                if a | b:
                    vals.append(len(a & b) / len(a | b))
            j = statistics.mean(vals) if vals else None
            if j is not None:
                jacc.append(j)
        for nom, s, fin, duree, sortie in (("opus", so, "—", o["duree_s"], o["sortie_reelle"]),
                                          ("bolt", sb, mb["finish_reason"], mb["duree_s"], mb["completion_tokens"])):
            tot[nom]["json"] += bool(s.get("json"))
            tot[nom]["uc"] += s.get("uc", 0)
            tot[nom]["champs"] += s.get("champs_complets", 0)
            tot[nom]["duree"].append(duree)
            print(f"| {i} | {nom} | {'oui' if s.get('json') else 'NON ' + s.get('erreur', '')} | {fin} | {s.get('uc', '—')} | "
                  f"{s.get('champs_complets', '—')} | {s.get('main_flow_<=6', '—')} | {s.get('criteres_ok', '—')} | "
                  f"{s.get('auto_multiples', '—')} | {duree:.0f} | {sortie} | {'' if nom == 'opus' else (f'{j:.2f}' if j is not None else '—')} |")
    print("\n## Totaux\n")
    for nom, t in tot.items():
        print(f"- {nom} : JSON valides {t['json']}/{len(ids)}, UC {t['uc']}, UC aux champs complets {t['champs']}, "
              f"durée médiane {statistics.median(t['duree']):.0f} s, somme {sum(t['duree']):.0f} s")
    if jacc:
        print(f"- Jaccard moyen des objets Salesforce cités par BR (Opus / Bolt) : {statistics.mean(jacc):.2f}")


MOTS_ABSENCE = re.compile(r"sans d[ée]finition|non d[ée]fini|n'est pas d[ée]fini|pas de d[ée]finition|not defined|"
                          r"no definition|undefined|absent|manquant|missing|n'existe pas", re.I)


def defini(nom, texte_conception):
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(nom) + r"(?![A-Za-z0-9_])", texte_conception, re.I) is not None


def champ(x, k):
    """statut / citation : au premier niveau de l'écart ou dans fix_instruction (Bolt les y a mis)."""
    if x.get(k) is not None:
        return x.get(k)
    fi = x.get("fix_instruction")
    return fi.get(k) if isinstance(fi, dict) else None


def normaliser(s):
    return re.sub(r"\s+", " ", s).strip().lower()


def emma():
    d = ICI / "sorties" / "emma"
    concs = {"2368": json.dumps(json.load(open(A / "conception_revisee_1222.json"))["content"], ensure_ascii=False),
             "2363": json.dumps(json.load(open(A / "architect_solution_design.json"))["content"], ensure_ascii=False)}
    sorties = [("2363", "Sonnet 5.5 (05/12)", "2363.sonnet.txt"), ("2363", "Bolt identique", "2363_identique.bolt.txt"),
               ("2368", "Sonnet 5.5 (05/12)", "2368.sonnet.txt"), ("2368", "Bolt identique", "2368_identique.bolt.txt"),
               ("2368", "Bolt citation", "2368_citation.bolt.txt"),
               ("2368", "Sonnet 5.5 citation (témoin)", "2368_citation.sonnet.txt")]
    print("# F3.4 — emma/fix_instructions : Bolt contre Sonnet 5.5 (exécution 196), sortie brute de evaluer.py\n")
    print("Conception de référence : 2363 -> conception 1217 (avant révision) ; 2368 -> conception révisée 1222.\n")
    print("| appel | sortie | JSON | écarts | recréations d'un composant déjà défini | faux « sans définition » | meta |")
    print("|---|---|---|---|---|---|---|")
    details = []
    for appel, nom, fichier in sorties:
        p = d / fichier
        if not p.exists():
            print(f"| {appel} | {nom} | (absent) | | | | |")
            continue
        conc = concs[appel]
        meta = ""
        mp = d / fichier.replace(".bolt.txt", ".bolt.meta.json")
        mp = d / fichier.replace(".txt", ".meta.json")
        if "citation" in fichier or fichier.endswith(".bolt.txt"):
          if mp.exists():
            m = json.load(open(mp))
            meta = f"fin={m['finish_reason']}, entrée {m['prompt_tokens']}, sortie {m['completion_tokens']}, {m['duree_s']} s"
        try:
            g = charger_json(p.read_text()).get("gaps", [])
        except Exception as e:  # noqa: BLE001
            print(f"| {appel} | {nom} | NON ({str(e)[:60]}) | | | | {meta} |")
            continue
        recre, faux = [], []
        for x in g:
            fi = x.get("fix_instruction") or {}
            act = (fi.get("action") or "") if isinstance(fi, dict) else ""
            c = fi.get("content") if isinstance(fi, dict) else None
            api = c.get("api_name") if isinstance(c, dict) else None
            if act.startswith("ADD_") and act not in ("ADD_FIELD", "ADD_TRACEABILITY") and api and defini(api, conc):
                recre.append(f"{x.get('id')} {act} {api}")
            wm = str(x.get("what_is_missing", ""))
            if MOTS_ABSENCE.search(wm) and (champ(x, "statut") in (None, "absent", "incomplet")):
                for tok in set(re.findall(r"\b[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+\b", wm)):
                    if defini(tok, conc) and re.search(r"sans d[ée]finition|non d[ée]fini|n'est pas d[ée]fini|not defined|no definition", wm, re.I):
                        faux.append(f"{x.get('id')} : {tok}")
        print(f"| {appel} | {nom} | oui | {len(g)} | {len(recre)} | {len(faux)} | {meta} |")
        details.append((appel, nom, g, recre, faux, conc))
    for appel, nom, g, recre, faux, conc in details:
        print(f"\n## {appel} — {nom}\n")
        print("Recréations : " + ("; ".join(recre) or "aucune"))
        print("\nFaux « sans définition » : " + ("; ".join(faux) or "aucun"))
        if any(champ(x, "statut") is not None or champ(x, "citation") is not None for x in g):
            cn = normaliser(conc)
            ok_cit, ko_cit, juste, faux_statut, contradictions = 0, [], 0, [], []
            for x in g:
                cit = str(champ(x, "citation") or "")
                if len(cit.strip()) >= 20 and normaliser(cit) in cn:
                    ok_cit += 1
                else:
                    ko_cit.append(f"{x.get('id')} « {cit[:70]} »")
                # le nom visé : api_name du contenu, sinon premier nom à soulignés du what_is_missing
                fi = x.get("fix_instruction") or {}
                c = fi.get("content") if isinstance(fi, dict) else None
                cible = (c.get("api_name") if isinstance(c, dict) else None) or x.get("element") or x.get("name")
                if not cible:
                    m = re.findall(r"\b[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+\b|\b[a-z]{6,}\b", str(x.get("what_is_missing", "")))
                    cible = m[0] if m else None
                st = champ(x, "statut")
                if cible and st == "absent" and defini(cible, cit):
                    contradictions.append(f"{x.get('id')} {cible}")
                if cible and st in ("absent", "present", "incomplet"):
                    reel = defini(cible, conc)
                    if (st == "absent") == (not reel):
                        juste += 1
                    else:
                        faux_statut.append(f"{x.get('id')} {cible} déclaré {st}, présent dans la conception={reel}")
            print(f"\nStatuts déclarés : " + ", ".join(f"{s}={sum(1 for x in g if champ(x, 'statut') == s)}" for s in ("absent", "present", "incomplet")))
            print(f"\nContradictions (statut « absent » alors que la citation fournie contient le nom visé) : {len(contradictions)} — " + "; ".join(contradictions))
            print(f"\nCitations vérifiées à l'identique : {ok_cit}/{len(g)}")
            if ko_cit:
                print("\nCitations non retrouvées : " + "; ".join(ko_cit[:30]))
            print(f"\nStatut cohérent avec la présence du nom visé dans la conception : {juste}/{len(g)}")
            if faux_statut:
                print("\nStatuts incohérents : " + "; ".join(faux_statut[:30]))


if __name__ == "__main__":
    {"olivia": olivia, "emma": emma}[sys.argv[1]]()
