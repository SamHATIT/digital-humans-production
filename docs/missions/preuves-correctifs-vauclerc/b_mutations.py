"""Lot B — mutations du correctif : chacune doit faire échouer tests/test_vauclerc_b_extraits_experts.py.
usage (depuis backend/) : python ../docs/missions/preuves-correctifs-vauclerc/b_mutations.py"""
import subprocess, sys
from pathlib import Path
PYT = str(Path(__file__).parent / "pyt.sh")
MUTATIONS = [
    ("résumé du WBS sans la dernière tâche de chaque phase", "app/services/extraits_experts.py",
     '"task_ids": [t.get("id") for t in taches]', '"task_ids": [t.get("id") for t in taches][:-1]'),
    ("critères d'acceptation retirés des UC de Lucas", "app/services/extraits_experts.py",
     '"champs_uc": ("id", "title", "actor", "parent_br", "acceptance_criteria")',
     '"champs_uc": ("id", "title", "actor", "parent_br")'),
    ("champs retirés de l'inventaire de Jordan", "app/services/extraits_experts.py",
     'e["fields"] = [x for x in map(_champ, champs) if x]', 'e["fields"] = []'),
    ("volumes non transmis", "app/services/extraits_experts.py",
     '"data_volume_estimates": digest.get("data_volume_estimates") or {},', '"data_volume_estimates": {},'),
    ("coupe en fin de liste au lieu du résumé", "app/services/extraits_experts.py",
     "    return resume\n", "    return texte[:limite]\n"),
    ("Lucas : écarts non rendus", "agents/roles/salesforce_trainer.py",
     '"gaps": j(parties.get("gaps") or []),', '"gaps": "",'),
]
for nom, f, avant, apres in MUTATIONS:
    p = Path(f); src = p.read_text()
    assert src.count(avant) == 1, (nom, avant)
    try:
        p.write_text(src.replace(avant, apres))
        r = subprocess.run([PYT, "-q", "-p", "no:warnings", "-x", "tests/test_vauclerc_b_extraits_experts.py"],
                           capture_output=True, text=True)
        derniere = r.stdout.strip().splitlines()[-1]
        print(f"{'DÉTECTÉE' if r.returncode else 'NON DÉTECTÉE'} — {nom} : {derniere}")
    finally:
        p.write_text(src)
