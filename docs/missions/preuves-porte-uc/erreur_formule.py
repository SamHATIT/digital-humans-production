"""Mission porte des cas d'usage (20/12/2026) — erreur de la formule X(N) sur 200, 201 et 202.

Exécute la VRAIE fonction ``estimation_suite.estimer`` (arithmétique du code livré), avec :
- les tarifs lus dans ``dh_ui_db.model_pricing`` (psql, ``default_transaction_read_only=on``) ;
- les modèles réellement servis à chaque composante, lus dans la mesure
  (``mesure_suite_par_uc_20261220.json``) : Emma, Marcus et le juge sur Opus pour 200 et 201
  (variante « opus »), le WBS, Elena et les autres experts sur Sonnet.
Le routeur n'est pas consulté (``_modele`` / ``_modele_servi`` remplacés par le modèle servi) : on
mesure l'erreur de la formule, pas celle du routage.

Usage (dans backend/, venv du dépôt, environnement de test) :
    DH_ENV_FILE=.env.test python3 ../docs/missions/preuves-porte-uc/erreur_formule.py
"""
import json
import subprocess
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parents[2] / "backend"))

from app.models.credit import ModelPricing  # noqa: E402
from app.services import estimation_suite as es  # noqa: E402


def tarifs():
    sql = ("select model_name, credits_per_1k_input, credits_per_1k_output, credits_per_1k_cache_read, "
           "credits_per_1k_cache_write_5m, credits_per_1k_cache_write_1h, requires_opt_in from model_pricing "
           "where model_name in ('claude-opus-5-5','claude-sonnet-5-5')")
    sortie = subprocess.run(["sudo", "-u", "postgres", "env", "PGOPTIONS=-c default_transaction_read_only=on",
                             "psql", "-d", "dh_ui_db", "-At", "-F", "\t", "-c", sql],
                            check=True, capture_output=True, text=True).stdout
    t = {}
    for ligne in sortie.splitlines():
        nom, e, s, lu, e5, e1, opt = ligne.split("\t")
        t[nom] = ModelPricing(model_name=nom, credits_per_1k_input=e, credits_per_1k_output=s,
                              credits_per_1k_cache_read=lu, credits_per_1k_cache_write_5m=e5,
                              credits_per_1k_cache_write_1h=e1, requires_opt_in=(opt == "t"), is_active=True)
    return t


TARIFS = tarifs()
OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"
SERVI = {"research_analyst": OPUS, "architect": OPUS}
es._tarif = lambda db, modele: TARIFS[modele]
es._modele = lambda router, agent_type, palier, tache=None: SONNET if tache == "wbs" else SERVI.get(agent_type, SONNET)
es._modele_servi = lambda db, router, modele, choix: modele


class _Routeur:  # seul le juge le consulte (fournisseur_du_juge) : Opus, comme en 200 et 201
    config = {}

    juge = OPUS

    def _get_model_id(self, cle):
        return self.juge


from app.services import porte_qualite_sds  # noqa: E402
porte_qualite_sds.fournisseur_du_juge = lambda router: "anthropic/opus"

mesure = json.loads((ICI / "mesure_suite_par_uc_20261220.json").read_text())
CORRESPONDANCE = {"emma": "emma", "marcus": "marcus", "juge": "juge", "wbs": "wbs", "elena": "elena",
                  "autres_experts": "autres_experts"}
resultat = {}
for ex in ("200", "201", "202"):
    m = mesure[ex]
    # 202 : bascule choisie à la carte pendant Olivia → Emma, Marcus et le juge sur Sonnet (variante
    # « repli ») ; seules Emma (1 appel) et 2 appels du WBS (sur ~14) sont faits le 20/12.
    SERVI.update({"research_analyst": SONNET, "architect": SONNET} if ex == "202" else {"research_analyst": OPUS, "architect": OPUS})
    _Routeur.juge = SONNET if ex == "202" else OPUS
    est = es.estimer(None, "pro", m["uc"], opus=(ex != "202"), router=_Routeur())
    parts = {}
    for k, v in est.parts.items():
        mesure_k = (m["composantes"].get(CORRESPONDANCE[k]) or {}).get("credits")
        parts[k] = {"predit": v, "mesure": mesure_k,
                    "ecart_pct": round(100 * (v - mesure_k) / mesure_k, 1) if mesure_k else None}
    complet = ex != "202" and all(p["mesure"] is not None for p in parts.values())
    if ex == "202":
        parts["wbs"]["note"] = "2 appels sur ~14 : passe en cours, pas comparable"
        parts["emma"]["note"] = "1 appel sur 2 (la couverture vient après Marcus) : pas comparable"
    resultat[ex] = {
        "uc": m["uc"], "predit": est.credits, "mesure": m["suite_credits"] if complet else None,
        "ecart_pct": round(100 * (est.credits - m["suite_credits"]) / m["suite_credits"], 1) if complet else None,
        "complet": complet, "parts": parts,
    }
print(json.dumps({"tarifs": {k: {"entree": str(v.credits_per_1k_input), "sortie": str(v.credits_per_1k_output),
                                 "lus": str(v.credits_per_1k_cache_read), "ecrits_5m": str(v.credits_per_1k_cache_write_5m)}
                             for k, v in TARIFS.items()},
                  "executions": resultat}, ensure_ascii=False, indent=1))
