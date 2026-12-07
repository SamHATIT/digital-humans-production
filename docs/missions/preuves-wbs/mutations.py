"""Chaque mutation désactive une règle ; le test qui la porte doit passer au rouge."""
import subprocess, os, pathlib
B = pathlib.Path("/tmp/wbsp/mut/backend")
F = B / "app/services/wbs_par_destinataire.py"
D = B / "app/services/wbs_decoupe.py"
orig_f, orig_d = F.read_text(), D.read_text()
MUT = [
 ("test_unit", F, "    if sans_test:\n        manque[\"test_unit\"] = sans_test", "    pass", "test_regle_test_unit"),
 ("test_unit compte tout type", F, 'for t in ts if _type(t) == "test_unit"]}]})', 'for t in ts]}]})', "test_regle_test_unit_ne_compte_que_les_taches_test_unit"),
 ("deploiement", F, "    if sans_deploiement:\n        manque[\"deploiement\"] = sans_deploiement", "    pass", "test_regle_deploiement"),
 ("deploiement sans lien", F, "        ex = [t for t in executes if _lie_a_phase(t, numero, noms[numero], ids)]", "        ex = executes", "test_regle_deploiement_un_deploiement_non_lie_ne_suffit_pas"),
 ("socle", F, "    if socle:\n        manque[\"socle\"] = socle", "    pass", "test_regle_socle"),
 ("reprise", F, '    if att["reprise_donnees"] and', '    if False and', "test_regle_reprise_de_donnees"),
 ("documentation", F, "    if docs:\n        manque[\"documentation\"] = docs", "    pass", "test_regle_documentation"),
 ("fusion ids globaux", D, "                    elif str(d) in anterieurs:\n                        deps.append(str(d))\n", "", "test_fusion_dependances_vers_ids_globaux"),
 ("fusion lots ouverts", D, "if globales_depuis is not None and i - 1 >= globales_depuis", "if True", "test_fusion_les_lots_ne_citent_pas_d_ids_globaux"),
 ("elena non decoupee", F, "    n = max(1, math.ceil(len(elements) / wbs_decoupe.MAX_ELEMENTS_PAR_LOT))", "    n = 1", "test_plan_des_passes_196"),
]
env = dict(os.environ, TEST_DATABASE_URL=open("/root/workspace/dh-ui-env/test_db_url").read().strip(), DH_ENV_FILE=".env.test")
env.pop("GITHUB_TOKEN", None)
for nom, f, avant, apres, test in MUT:
    src = f.read_text(); assert avant in src, nom
    f.write_text(src.replace(avant, apres, 1))
    r = subprocess.run(["/root/workspace/digital-humans-production/backend/venv/bin/python3", "-m", "pytest", "-p", "no:cacheprovider",
                        "-W", "ignore", "-q", "tests/test_wbs_passes.py", "-k", test], cwd=B, env=env, capture_output=True, text=True)
    last = [l for l in r.stdout.splitlines() if "passed" in l or "failed" in l][-1:]
    print(f"{nom:30s} -k {test:60s} -> {'ROUGE' if r.returncode else 'VERT (mutation non détectée)'} {last}")
    F.write_text(orig_f); D.write_text(orig_d)
