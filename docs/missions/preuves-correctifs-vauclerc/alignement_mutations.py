"""Alignement des tests WBS-Sonnet — mutations : chacune doit faire échouer au moins un des tests alignés.
usage (depuis backend/) : python ../docs/missions/preuves-correctifs-vauclerc/alignement_mutations.py"""
import subprocess
from pathlib import Path
PYT = str(Path(__file__).parent / "pyt.sh")
TESTS = ["tests/test_g2_routage_par_tache.py", "tests/test_wbs_passes.py::test_plafond_de_sortie_lu_dans_la_config",
         "tests/test_fusion_atelier_studio.py"]
R = "app/services/llm_router_service.py"
C = "config/llm_routing.yaml"
MUTATIONS = [
    ("la règle de tâche ignorée au choix du fournisseur", R,
     '        if regle is not None:\n            return regle["fournisseur"]', '        if False:\n            return regle["fournisseur"]'),
    ("une tâche routée en échec suit la chaîne du profil", R,
     "        if regle is not None and not response.success:", "        if False and not response.success:"),
    ("config : WBS remis sur Bolt", C,
     'fournisseur: "anthropic/claude-sonnet"   # Sonnet', 'fournisseur: "gpu_nemotron/nemotron"   # Sonnet'),
    ("config : plafond du lot remis à 64 000", C, "      lot: 128000 ", "      lot: 64000 "),
    ("délai de transport sans la tâche", R,
     'provider_str = self._select_provider(LLMRequest(prompt="", agent_type=agent_type, tache=tache))',
     'provider_str = self._select_provider(LLMRequest(prompt="", agent_type=agent_type))'),
]
for nom, f, avant, apres in MUTATIONS:
    p = Path(f); src = p.read_text()
    assert src.count(avant) == 1, (nom, avant)
    try:
        p.write_text(src.replace(avant, apres))
        r = subprocess.run([PYT, "-q", "-p", "no:warnings", *TESTS], capture_output=True, text=True)
        derniere = r.stdout.strip().splitlines()[-1]
        print(f"{'DÉTECTÉE' if r.returncode else 'NON DÉTECTÉE'} — {nom} : {derniere}")
    finally:
        p.write_text(src)
