"""Suite du 09/12 au soir, étape 1 (règle 4) : tailles réelles de la partie commune et de la partie
propre à chaque lot dans les prompts des lots de conception du WBS de 198 (rejeu Anthropic du 09/12,
copie dh_ui_parallele, lecture seule). Usage : python mesure_partie_commune.py [depuis-date]"""
import os, sys, subprocess, json, os.path

DEPUIS = sys.argv[1] if len(sys.argv) > 1 else "2026-12-09 15:00"
REQ = f"""SELECT json_agg(t ORDER BY t.id) FROM (
  SELECT l.id, l.agent_mode, l.prompt, l.tokens_input, l.provider, l.model, l.created_at
  FROM llm_interactions l WHERE l.execution_id=198 AND l.agent_mode ~ '^wbs_lot_[0-9]+$'
   AND l.created_at >= '{DEPUIS}' AND l.provider LIKE 'anthropic%') t"""
out = subprocess.run(["sudo", "-u", "postgres", "psql", "-d", "dh_ui_parallele", "-tAc",
                      "SET default_transaction_read_only=on; " + REQ], capture_output=True, text=True, check=True)
texte = out.stdout.strip()
if texte.startswith("SET"):
    texte = texte[3:]
lignes = json.loads(texte)
# garder le premier rejeu Anthropic complet (10 lots)
vus, lots = set(), []
for l in lignes:
    if l["agent_mode"] not in vus:
        vus.add(l["agent_mode"]); lots.append(l)
print(f"{len(lots)} lots ; ids {lots[0]['id']}..{lots[-1]['id']} ; {lots[0]['created_at']} ; {lots[0]['model']}")

TITRES = ["## GAP ANALYSIS", "## ARCHITECTURE REFERENCE", "## PROJECT CONSTRAINTS", "## OUTPUT FORMAT",
          "**Generate the WBS now", "## COMPONENT INDEX", "## SCOPE OF THIS CALL"]
def blocs(p):
    pos = [p.index(t) for t in TITRES]
    assert pos == sorted(pos) and all(p.count(t) == 1 for t in TITRES), "titres absents ou répétés"
    bornes = [0] + pos + [len(p)]
    noms = ["entete", "gaps", "architecture", "contraintes", "format_regles", "generer", "index", "lot"]
    return {n: p[a:b] for n, a, b in zip(noms, bornes, bornes[1:])}

B = [blocs(l["prompt"]) for l in lots]
communs = ["entete", "contraintes", "format_regles", "generer", "index"]
propres = ["gaps", "architecture", "lot"]
for n in communs:
    assert all(b[n] == B[0][n] for b in B), f"bloc {n} différent d'un lot à l'autre"
print("blocs identiques à l'octet entre les 10 lots :", communs)
c = sum(len(B[0][n]) for n in communs)
lcp = os.path.commonprefix([l["prompt"] for l in lots])
print(f"préfixe commun ACTUEL (ordre d'avant) : {len(lcp)} caractères")
print(f"partie commune après réordonnancement : {c} caractères "
      + str({n: len(B[0][n]) for n in communs}))
print("lot | caractères totaux | propre (car.) | jetons d'entrée facturés | car./jeton | commun en jetons (estimé) | propre en jetons (estimé)")
for l, b in zip(lots, B):
    tot = len(l["prompt"]); pr = sum(len(b[n]) for n in propres)
    r = tot / l["tokens_input"]
    print(f"{l['agent_mode']} | {tot} | {pr} | {l['tokens_input']} | {r:.2f} | {c / r:.0f} | {pr / r:.0f}")
