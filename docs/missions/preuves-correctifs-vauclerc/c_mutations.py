"""Lot C — mutations du correctif : chacune doit faire échouer tests/test_vauclerc_c_experts.py.
usage (depuis backend/) : python ../docs/missions/preuves-correctifs-vauclerc/c_mutations.py"""
import subprocess
from pathlib import Path
PYT = str(Path(__file__).parent / "pyt.sh")
O = "app/services/pm_orchestrator_service_v2.py"
MUTATIONS = [
    ("barrière du routeur retirée", "app/services/llm_router_service.py",
     "        annulation.verifier()\n        # B1", "        # B1"),
    ("annulation du finally seule retirée (mutant équivalent attendu)", O,
     '                jeton.annuler(f"appel de {agent_id} terminé")\n', "                pass\n"),
    ("annulation de la branche délai seule retirée (mutant équivalent attendu)", O,
     '                jeton.annuler(f"délai de {timeout_seconds} s dépassé pour {agent_id}")\n                raise\n',
     "                raise\n"),
    ("lots d'Elena en série", "agents/roles/salesforce_qa_tester.py",
     "max_workers=ed.concurrence_lots()", "max_workers=1"),
    ("lots en attente lancés malgré un échec", "agents/roles/salesforce_qa_tester.py",
     '            if arret.is_set():\n                raise _LotNonLance(f"lot_{i}")\n', ""),
    ("contexte non copié dans les lots", "agents/roles/salesforce_qa_tester.py",
     "pool.submit(contextvars.copy_context().run, lancer_lot,", "pool.submit(lancer_lot,"),
    ("délai d'Elena non proportionnel", "app/services/elena_decoupe.py",
     "    return (1 + vagues + 1) * DUREE_APPEL_S\n", "    return 0\n"),
    ("échec non écrit dans le fil", O,
     "            for fil in fils:\n                self.db.add(", "            for fil in []:\n                self.db.add("),
    ("couverture « intervenu » malgré l'échec", O,
     "                if agent in echecs:\n", "                if False:\n"),
    ("section du SDS muette", "../docs/sds/templates/partials/test_strategy.html.j2",
     "{% with etat = etat_experts.qa %}{% include 'partials/_etat_expert.html.j2' %}{% endwith %}", ""),
    ("vide non récursif", "../tools/lib/collect_sds.py",
     "    return not any(_a_du_contenu(v) for k, v in (donnees or {}).items() if not k.startswith(\"_\"))",
     "    return not any(v for k, v in (donnees or {}).items() if not k.startswith(\"_\"))"),
]
# Mutants équivalents attendus (non détectables, et c'est normal) : retirer l'annulation du
# finally seule, ou celle de la branche TimeoutError seule — l'autre la fait aussi.
MUTATIONS.insert(3, ("aucune annulation du jeton (toutes branches)", O, "jeton.annuler(", "(lambda *a: None)("))
for nom, f, avant, apres in MUTATIONS:
    p = Path(f); src = p.read_text()
    assert src.count(avant) >= 1, (nom, src.count(avant))
    try:
        p.write_text(src.replace(avant, apres))
        r = subprocess.run([PYT, "-q", "-p", "no:warnings", "tests/test_vauclerc_c_experts.py"],
                           capture_output=True, text=True, timeout=600)
        lignes = [l for l in r.stdout.splitlines() if " passed" in l or " failed" in l]
        print(f"{'DÉTECTÉE' if r.returncode else 'NON DÉTECTÉE'} — {nom} : {lignes[-1] if lignes else r.stdout[-200:]}")
    finally:
        p.write_text(src)
