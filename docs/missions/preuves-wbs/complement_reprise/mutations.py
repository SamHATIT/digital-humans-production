import subprocess, os, pathlib
B = pathlib.Path("/tmp/wbsp/mut3/backend")
M = B / "agents/roles/salesforce_solution_architect.py"
R = B / "app/services/llm_router_service.py"
orig = {M: M.read_text(), R: R.read_text()}
MUT = [
 ("pas de reprise sur coupure", M, "        if cause is None:\n            return partie\n        logger.warning(f\"[WBS] appel", "        if cause is None or coupures:\n            if coupures: raise wbs_decoupe.WbsIncompletError('coupé')\n            return partie\n        logger.warning(f\"[WBS] appel", "test_lot_coupe_puis_reussi_une_reprise_comptee"),
 ("coupure acceptée", M, "        if reg:\n            coupures.extend(reg)", "        if False:\n            coupures.extend(reg)", "test_marcus_passe_tronquee_deux_fois_arrete_le_wbs"),
 ("registre partagé (arrêt F1.1 malgré reprise)", M, "        with troncature.registre() as reg:\n            content = self._appel_lot_wbs(", "        reg = []\n        if True:\n            content = self._appel_lot_wbs(", "test_lot_coupe_puis_reussi_une_reprise_comptee"),
 ("coupures non remontées", M, "            for info in coupures:   # coupure", "            for info in []:   # coupure", "test_wbs_s_arrete_au_premier_lot_tronque_deux_fois"),
 ("plafond en dur", M, "max_tokens=self._plafonds_wbs[genre], temperature=0.4,", "max_tokens=64000, temperature=0.4,", "test_plafond_de_sortie_lu_dans_la_config"),
 ("validation du plafond absente", R, "            if \"plafond_sortie\" in regle:\n                self._valider_plafond_sortie(cle, regle[\"plafond_sortie\"])", "            pass", "test_plafond_illisible_refuse_au_demarrage"),
 ("plafond absent deviné", R, "        if \"plafond_sortie\" not in regle:\n            raise", "        if \"plafond_sortie\" not in regle:\n            return 64000\n            raise", "test_plafond_absent_refuse_a_l_appel"),
]
env = dict(os.environ, TEST_DATABASE_URL=open("/root/workspace/dh-ui-env/test_db_url").read().strip(), DH_ENV_FILE=".env.test")
env.pop("GITHUB_TOKEN", None)
for nom, f, avant, apres, test in MUT:
    src = f.read_text(); assert avant in src, nom
    f.write_text(src.replace(avant, apres, 1))
    tf = "tests/test_f1_1a_wbs_decoupe.py" if "premier_lot" in test else "tests/test_wbs_passes.py"
    r = subprocess.run(["/root/workspace/digital-humans-production/backend/venv/bin/python3", "-m", "pytest", "-p", "no:cacheprovider",
                        "-W", "ignore", "-q", tf, "-k", test], cwd=B, env=env, capture_output=True, text=True)
    last = [l for l in r.stdout.splitlines() if "passed" in l or "failed" in l][-1:]
    print(f"{nom:44s} -k {test:52s} -> {'ROUGE' if r.returncode else 'VERT (non détectée)'} {last}")
    for g, o in orig.items(): g.write_text(o)
