"""Mutations du correctif de la sonde RAG : chacune doit faire echouer au moins un test."""
import pathlib, subprocess
F = pathlib.Path("/root/workspace/wt-sonde-rag/backend/app/services/sonde_rag.py")
orig = F.read_text()
MUT = {
    "toujours stale apres vetuste (ancien comportement)":
        ("if not en_cours or en_vol > self.blocage_s:", "if True:"),
    "jamais stale (vert servi indefiniment)":
        ("if not en_cours or en_vol > self.blocage_s:", "if False:"),
    "heure de lancement non mise a jour":
        ("            if self.lancer():\n                lance_a = maintenant\n", "            self.lancer()\n"),
}
for nom, (a, b) in MUT.items():
    assert orig.count(a) == 1, nom
    F.write_text(orig.replace(a, b))
    try:
        r = subprocess.run(["/root/workspace/dh-ui-env/pyt_sonde.sh", "-q", "tests/test_vague2_b_ops01_sonde_rag.py",
                            "-k", "bloque or inactivite or echec_apres"], capture_output=True, text=True, timeout=300)
        fin = [l for l in r.stdout.splitlines() if "passed" in l or "failed" in l][-1]
        print(f"{'DÉTECTÉE' if 'failed' in fin else 'NON DÉTECTÉE'} — {nom} : {fin}")
    finally:
        F.write_text(orig)
