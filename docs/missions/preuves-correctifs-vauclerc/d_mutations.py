"""Lot D — mutations du correctif : chacune doit faire échouer tests/test_vauclerc_d_fiche_projet.py.
usage (depuis backend/) : python ../docs/missions/preuves-correctifs-vauclerc/d_mutations.py"""
import subprocess
from pathlib import Path
PYT = str(Path(__file__).parent / "pyt.sh")
O = "app/services/pm_orchestrator_service_v2.py"
C = "../tools/lib/collect_sds.py"
MUTATIONS = [
    ("fiche non injectée dans le prompt", O,
     "x for x in (fiche, faits,", "x for x in (faits,"),
    ("fiche lue par l'objet de session (cache)", "app/services/fiche_projet.py",
     "    ligne = db.execute(select(*colonnes).where(Project.id == project_id)).first()\n",
     "    _p = db.get(Project, project_id)\n    ligne = None if _p is None else tuple(getattr(_p, c) for c in CHAMPS)\n"),
    ("ligne greenfield retirée du bloc", "app/services/fiche_projet.py",
     "    if est_greenfield(fiche):\n", "    if False:\n"),
    ("SDS : produit du brief conservé", C,
     "    initial_needs = besoins_selon_fiche(besoins_bruts, meta[\"project\"][\"salesforce_product\"])\n",
     "    initial_needs = besoins_bruts\n"),
    ("SDS : greenfield jamais détecté", C,
     "    as_is[\"greenfield\"] = meta[\"project\"][\"project_type\"] == \"greenfield\"\n",
     "    as_is[\"greenfield\"] = False\n"),
    ("SDS : greenfield toujours vrai (contrôle projet existant)", C,
     "    as_is[\"greenfield\"] = meta[\"project\"][\"project_type\"] == \"greenfield\"\n",
     "    as_is[\"greenfield\"] = True\n"),
    ("SDS : édition cible non lue", C,
     "    as_is[\"cible\"] = {\"edition\": edition_cible(besoins_bruts),",
     "    as_is[\"cible\"] = {\"edition\": \"\","),
    ("patch accepté comme artefact", O,
     "            if \"_patch_\" in (d.deliverable_type or \"\"):\n                continue\n", ""),
    ("conception reprise de la boucle", O,
     "                elif \"solution_design\" in d.deliverable_type or \"architecture\" in d.deliverable_type:\n                    continue",
     "                elif \"solution_design\" in d.deliverable_type or \"architecture\" in d.deliverable_type:\n                    artifacts[\"ARCHITECTURE\"] = content"),
    ("patch ET conception acceptés depuis la boucle (les deux filtres retirés)", O,
     "            if \"_patch_\" in (d.deliverable_type or \"\"):\n                continue\n            if d.content:\n",
     "            if d.content:\n"),
    ("tri par id retiré", O,
     "        ).order_by(AgentDeliverable.id).all()\n        \n        for d in deliverables:\n            if \"_patch_\"",
     "        ).all()\n        \n        for d in deliverables:\n            if \"_patch_\""),
]
CONCEPTION = ("                elif \"solution_design\" in d.deliverable_type or \"architecture\" in d.deliverable_type:\n                    continue",
              "                elif \"solution_design\" in d.deliverable_type or \"architecture\" in d.deliverable_type:\n                    artifacts[\"ARCHITECTURE\"] = content")
for nom, f, avant, apres in MUTATIONS:
    p = Path(f); src = p.read_text()
    assert src.count(avant) == 1, (nom, src.count(avant))
    try:
        muté = src.replace(avant, apres)
        if "les deux filtres" in nom:
            muté = muté.replace(*CONCEPTION)
        p.write_text(muté)
        r = subprocess.run([PYT, "-q", "-p", "no:warnings", "tests/test_vauclerc_d_fiche_projet.py"],
                           capture_output=True, text=True, timeout=600)
        lignes = [l for l in r.stdout.splitlines() if " passed" in l or " failed" in l]
        print(f"{'DÉTECTÉE' if r.returncode else 'NON DÉTECTÉE'} — {nom} : {lignes[-1] if lignes else r.stdout[-200:]}")
    finally:
        p.write_text(src)
