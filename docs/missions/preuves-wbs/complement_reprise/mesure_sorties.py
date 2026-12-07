"""Jetons de sortie par appel des rejeux de 196 sur Bolt, comparés aux plafonds de llm_routing.yaml."""
import json, re, sys, pathlib
import yaml
racine = pathlib.Path(__file__).resolve().parents[4]
pl = yaml.safe_load((racine / "backend/config/llm_routing.yaml").read_text())["routage_par_tache"]["marcus/wbs"]["plafond_sortie"]
print("plafonds :", pl)
for essai in ("rejeu_196_bolt_essai1", "rejeu_196_bolt_essai2", "rejeu_196_bolt"):
    f = racine / "docs/missions/preuves-wbs" / essai / "llm_interactions.json"
    print(f"\n== {essai} ({'essai 3' if essai == 'rejeu_196_bolt' else essai[-6:]})")
    for r in json.loads(f.read_text()):
        mode = r["agent_mode"]
        genre = "passe" if re.match(r"wbs_lot_(p\d|ct)", mode) else "lot"
        out = int(r["tokens_output"])
        print(f"  {mode:16s} {genre:5s} sortie={out:6d} succès={str(r['success']):5s} "
              f"{'> PLAFOND' if out > pl[genre] else ''}")
