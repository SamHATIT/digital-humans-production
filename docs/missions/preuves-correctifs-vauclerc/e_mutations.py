"""Lot E — mutations du correctif : chacune doit faire échouer tests/test_vauclerc_e_pause_opus.py.
usage (depuis backend/) : python ../docs/missions/preuves-correctifs-vauclerc/e_mutations.py"""
import subprocess
from pathlib import Path
PYT = str(Path(__file__).parent / "pyt.sh")
R, P, A, S, T = ("app/services/llm_router_service.py", "app/services/pause_opus.py",
                 "app/services/annulation.py", "app/services/studio_consentement.py", "app/workers/tasks.py")
MUTATIONS = [
    ("routeur : pas de pause au plafond", R, "                if pause_opus.pause_possible():\n                    issue, detail",
     "                if False:\n                    issue, detail"),
    ("pause permise hors agent", P, "    return (annulation.courant() is not None\n            and threading.current_thread() is not threading.main_thread())",
     "    return True"),
    ("pas de relance", P, 'for etape, duree in (("attente", r.attente_s), ("relance", r.relance_s)):',
     'for etape, duree in (("attente", r.attente_s + r.relance_s),):'),
    ("annulation non vérifiée pendant la pause", P, "                        motif_annulation = _annulee(db, execution_id)",
     "                        motif_annulation = None"),
    ("demande d'annulation de l'exécution ignorée", P, "    if e is not None and e.cancel_requested_at is not None:",
     "    if False:"),
    ("pause sans réponse oubliée : nouvelle pause", P, "            if precedente and precedente.get(\"issue\") == ISSUE_SANS_REPONSE \\",
     "            if False and precedente \\"),
    ("échéance du job ignorée", P, "            echeance = annulation.echeance_job()", "            echeance = None"),
    ("pas d'attente de la pause en cours", R, "            pause_opus.attendre_pause_en_cours(request.execution_id)\n", ""),
    ("motif « sans réponse » perdu", R, '                        code, motif = "sans_reponse_client", detail',
     '                        pass'),
    ("supplément proposé sans l'appel en attente", S,
     '        supplement = max(supplement, consommes + int(pause.get("estimation_appel") or 0) - plafond)', "        pass"),
    ("pause non exposée à l'interface", S, "    pause = _pause_en_cours(db, execution_id)\n", "    pause = None\n"),
    ("enveloppe sans la durée de pause", A, "            reste = debut + delai_s + jeton.en_pause_s - time.monotonic()",
     "            reste = debut + delai_s - time.monotonic()"),
    ("complete_sync : attente sans la pause", R, "                attente += pause_opus.reglages().duree_max_s", "                pass"),
    ("complete_sync : contexte de l'agent non transmis", R,
     "future = pool.submit(contextvars.copy_context().run, asyncio.run, self.complete(request))",
     "future = pool.submit(asyncio.run, self.complete(request))"),
    ("tâche ARQ : échéance non posée", T, '    _poser_echeance_job("sds", debut)\n', ""),
]
for nom, f, avant, apres in MUTATIONS:
    p = Path(f); src = p.read_text()
    assert src.count(avant) == 1, (nom, avant)
    try:
        p.write_text(src.replace(avant, apres))
        r = subprocess.run(["timeout", "300", PYT, "-q", "-p", "no:warnings", "-x", "tests/test_vauclerc_e_pause_opus.py"],
                           capture_output=True, text=True)
        derniere = (r.stdout.strip().splitlines() or ["?"])[-1]
        print(f"{'DÉTECTÉE' if r.returncode else 'NON DÉTECTÉE'} — {nom} : {derniere}", flush=True)
    finally:
        p.write_text(src)
