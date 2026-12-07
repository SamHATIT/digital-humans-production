import subprocess, os, pathlib
B = pathlib.Path("/tmp/wbsp/mut2/backend")
F = B / "app/services/wbs_par_destinataire.py"
M = B / "agents/roles/salesforce_solution_architect.py"
orig = {F: F.read_text(), M: M.read_text()}
MUT = [
 ("plafond désactivé", F, "    if n_jordan > att[\"plafond_jordan\"]:", "    if False:", "test_regle_plafond_jordan"),
 ("plafond compte tout le monde", F, "    n_jordan = len(_taches_jordan(ts))", "    n_jordan = len(ts)", "test_plafond_ne_vise_que_jordan"),
 ("connexion non exigée", F, '        "socle": ["setup_environment"],', '        "socle": [],', "test_regle_connexion_de_l_org"),
 ("plafond passe Jordan ignoré", F, "    if plafond is not None and isinstance(partie, dict) and len(taches(partie)) > plafond:", "    if False:", "test_marcus_passe_jordan_au_dela_du_plafond_redemandee_une_fois"),
 ("lot Jordan toléré", F, "    n = len(_taches_jordan(taches(partie)))\n    if n:", "    n = 0\n    if n:", "test_marcus_lot_avec_tache_jordan_redemande_une_fois"),
 ("complément sur plafond seul", M, 'if manque_t and set(manque_t) != {"plafond_jordan"}:', "if manque_t:", "test_marcus_plafond_depasse_en_fin_arret_sans_complement"),
 ("déploiement non lié accepté", F, "if not any(_lie_a_phase(t, n, noms[n], set(dev[n])) for t in executes)]", "if not executes]", "test_regle_deploiement_un_deploiement_non_lie_ne_suffit_pas"),
]
env = dict(os.environ, TEST_DATABASE_URL=open("/root/workspace/dh-ui-env/test_db_url").read().strip(), DH_ENV_FILE=".env.test")
env.pop("GITHUB_TOKEN", None)
for nom, f, avant, apres, test in MUT:
    src = f.read_text(); assert avant in src, nom
    f.write_text(src.replace(avant, apres, 1))
    r = subprocess.run(["/root/workspace/digital-humans-production/backend/venv/bin/python3", "-m", "pytest", "-p", "no:cacheprovider",
                        "-W", "ignore", "-q", "tests/test_wbs_passes.py", "-k", test], cwd=B, env=env, capture_output=True, text=True)
    last = [l for l in r.stdout.splitlines() if "passed" in l or "failed" in l][-1:]
    print(f"{nom:32s} -k {test:62s} -> {'ROUGE' if r.returncode else 'VERT (non détectée)'} {last}")
    for g, o in orig.items(): g.write_text(o)
