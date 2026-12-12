"""Mission Qwen4 sur le Spark (12/12/2026) — copie de preuves-parallele-sds/rejeu_198.py (09/12), mêmes chemins
réels, mêmes plafonds, servie par Qwen4-35B-A3B au lieu d'Inkling 2 Mini. Différences avec l'original (et rien d'autre) :
  1. lancé depuis backend/ d'un worktree DÉTACHÉ au commit ddad62c (code applicatif identique à celui des mesures
     Inkling du 09/12 : `git diff e59a8af ddad62c -- backend/` vide), chemin passé par QWEN4_RACINE ;
  2. model_id du modèle « inkling » du fournisseur gpu_inkling remplacé EN MÉMOIRE par qwen4-35b-a3b (même tunnel
     18085 -> Spark 8003), après vérification que /v1/models ne sert que qwen4-35b-a3b ;
  3. ANTHROPIC_API_KEY remplacée par une clé INVALIDE avant tout chargement : le routeur exige le fournisseur
     anthropic (routage_par_tache[marcus/wbs]) mais tout appel serait refusé (401) ; la sonde de route de
     l'original (assert gpu_inkling sur tous les paliers) reste le garde-fou ; ANTHROPIC_BASE_URL sur un port local
     fermé et DH_MOD40_CAPABILITY_RESOLVER=off (pas de /v1/models Anthropic au démarrage) ;
  4. chaque réponse brute du serveur est capturée (usage, finish_reason, longueurs, texte de la réflexion) ;
  5. sortie : ../preuves-qwen4-spark/mesure_<phase>_qwen4_<niveau>_p<plafond>.json (QWEN4_NIVEAU = étiquette du
     niveau de réflexion par défaut du serveur, vérifié à part sur la ligne de commande du conteneur) ;
  6. QWEN4_EFFORT_INJECTE=<niveau> (passage « high » seulement) : ajoute chat_template_kwargs {"reasoning_effort":
     <niveau>} à chaque requête ; rendu du gabarit identique à un serveur réglé sur ce niveau
     (controle_niveau_reflexion.txt). Sans cette variable, la requête part telle que le routeur la construit.
  7. QWEN4_SORTIE_MIN=<n> (VARIANTE DE DIAGNOSTIC, UC d'Olivia seulement) : max_tokens porté à n dans la requête HTTP
     quand il est plus bas (Olivia a 16 000 codé dans l'agent). La détection de troncature (F1.1) lit le
     finish_reason de la réponse : elle reste active. Résultat NON comparable à la mesure aux mêmes plafonds.

Original :
Mission parallélisme SDS (09/12/2026) — rejeu d'UNE boucle de l'exécution 198, hors parcours complet.

Usage (depuis backend/ du worktree wt-parallele-sds) :
    python ../docs/missions/preuves-parallele-sds/rejeu_198.py <wbs|sections|uc> <plafond> <spark|anthropic>

- Base : celle de backend/.env du worktree, qui DOIT être dh_ui_parallele (copie) ; sinon arrêt.
- spark : profil atelier_inkling (Inkling 2 Mini, tunnel 18085). Pour le WBS, la règle
  routage_par_tache[marcus/wbs] est remplacée EN MÉMOIRE (aucun fichier modifié) par
  gpu_inkling/inkling, plafonds lot 64 000 / passe 40 000 (le contexte servi est 131 072 :
  128 000 de sortie + le prompt ne tiennent pas).
- anthropic : profil cloud (anthropic.env), WBS sur Sonnet (règle committée inchangée).
- Chemins réels : WBS = _run_agent(architect, wbs) comme rejeu_wbs_198.py ; section 3 =
  generate_uc_section_batched avec le contexte que passe l'orchestrateur ; UC = _run_agent(ba) sur
  les lots de BR de 198, sous parallele.executer, comme la phase 2 (sans sauvegarde).
- N'ENREGISTRE AUCUN livrable ni checkpoint. Les appels sont journalisés sur l'exécution 198 de
  la copie (llm_interactions, credit_transactions) : c'est la source des jetons.
- Sortie : mesure_<phase>_<fournisseur>_p<plafond>.json dans ce répertoire.
"""
import asyncio
import json
import os
import sys
import time
import urllib.request

PHASE, PLAFOND, FOURNISSEUR = sys.argv[1], int(sys.argv[2]), sys.argv[3]
assert PHASE in ("wbs", "sections", "uc") and FOURNISSEUR == "spark" and PLAFOND >= 1
NIVEAU = os.environ["QWEN4_NIVEAU"]
RACINE = os.environ.get("QWEN4_RACINE", "/tmp/qwen4/ref/backend")
ICI = os.path.dirname(os.path.abspath(__file__))
assert os.getcwd() == RACINE, "lancer depuis backend/ du worktree détaché"
os.environ["ANTHROPIC_API_KEY"] = "sk-ant-invalide-mission-qwen4"  # (3) load_dotenv ne remplace pas une variable posée
os.environ["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:9"  # (3) port fermé : aucune requête ne quitte le VPS
os.environ["DH_MOD40_CAPABILITY_RESOLVER"] = "off"  # (3) défaut documenté : aucun appel /v1/models au démarrage
sys.path.insert(0, os.getcwd())
EXEC, PROJET = 198, 138

if FOURNISSEUR == "spark":
    os.environ["DH_DEPLOYMENT_PROFILE"] = "atelier_inkling"
os.environ["DH_CONCURRENCE_" + {"wbs": "WBS", "sections": "SECTIONS", "uc": "UC"}[PHASE]] = str(PLAFOND)
os.environ.setdefault("DH_CHROMA_PATH", "/opt/digital-humans/rag/chromadb_v2")
from dotenv import load_dotenv  # noqa: E402
load_dotenv(".env")
if FOURNISSEUR == "anthropic":
    load_dotenv("/root/workspace/dh-ui-env/anthropic.env", override=True)
assert os.environ["DATABASE_URL"].rsplit("/", 1)[1] == "dh_ui_parallele", "base autre que la copie : arrêt"
assert os.environ["DH_DEPLOYMENT_PROFILE"] == ("atelier_inkling" if FOURNISSEUR == "spark" else "cloud")

import app  # noqa: E402
assert app.__file__.startswith(RACINE + "/"), app.__file__
from app.services.llm_router_service import get_llm_router  # noqa: E402
routeur = get_llm_router()
# (2) Qwen4 servi sur le même tunnel qu'Inkling : vérifier le serveur, puis changer l'identifiant EN MÉMOIRE.
_servis = [m["id"] for m in json.load(urllib.request.urlopen("http://127.0.0.1:18085/v1/models", timeout=10))["data"]]
assert _servis == ["qwen4-35b-a3b"], f"18085 sert {_servis}"
_mi = routeur.providers["gpu_inkling"]["models"]["inkling"]
assert _mi["model_id"] == "inkling2-mini", _mi
_mi["model_id"] = "qwen4-35b-a3b"
# (4) Capture des réponses brutes du serveur (le routeur ne garde ni la réflexion ni le finish_reason).
import httpx  # noqa: E402
APPELS_BRUTS = []
_post_orig = httpx.AsyncClient.post


EFFORT_INJECTE = os.environ.get("QWEN4_EFFORT_INJECTE")
if EFFORT_INJECTE:
    assert EFFORT_INJECTE == NIVEAU, "l'étiquette QWEN4_NIVEAU doit nommer le niveau injecté"


SORTIE_MIN = int(os.environ.get("QWEN4_SORTIE_MIN") or 0)
if SORTIE_MIN:
    assert PHASE == "uc" and "sortie" in NIVEAU, "variante réservée aux UC, et l'étiquette doit la nommer"


async def _post_capture(self, url, *a, **k):
    if SORTIE_MIN and str(url).endswith("/chat/completions") and k["json"].get("max_tokens", 0) < SORTIE_MIN:
        k["json"] = {**k["json"], "max_tokens": SORTIE_MIN}
    if EFFORT_INJECTE and str(url).endswith("/chat/completions"):
        assert "chat_template_kwargs" not in k["json"], k["json"].get("chat_template_kwargs")
        k["json"] = {**k["json"], "chat_template_kwargs": {"reasoning_effort": EFFORT_INJECTE}}
    t = time.time()
    r = await _post_orig(self, url, *a, **k)
    if str(url).endswith("/chat/completions"):
        try:
            d = r.json()
            ch = (d.get("choices") or [{}])[0]
            msg = ch.get("message") or {}
            refl = msg.get("reasoning_content") or msg.get("reasoning") or ""
            corps = k.get("json") or {}
            APPELS_BRUTS.append({"debut": t, "duree_s": round(time.time() - t, 1), "statut": r.status_code,
                                 "modele": d.get("model"), "max_tokens": corps.get("max_tokens"),
                                 "temperature": corps.get("temperature"),
                                 "chat_template_kwargs": corps.get("chat_template_kwargs"),
                                 "usage": d.get("usage"), "finish_reason": ch.get("finish_reason"),
                                 "contenu_car": len(msg.get("content") or ""), "reflexion_car": len(refl),
                                 "reflexion": refl})
        except Exception as e:  # la capture ne doit jamais changer le comportement mesuré
            APPELS_BRUTS.append({"debut": t, "statut": r.status_code, "erreur_capture": repr(e)})
    return r
httpx.AsyncClient.post = _post_capture
if FOURNISSEUR == "spark" and PHASE == "wbs":
    routeur.config["routage_par_tache"]["marcus/wbs"] = {
        "fournisseur": "gpu_inkling/inkling", "motif": "mesure parallélisme 09/12 (en mémoire)",
        "plafond_sortie": {"lot": 64000, "passe": 40000}}
    # Lots de conception seuls (la partie parallélisée) : les passes par destinataire, inchangées et
    # en série aux deux plafonds, sont neutralisées EN MÉMOIRE (aucun plan de passe, contrôle
    # transverse vide). Le WBS rendu n'est donc pas complet : il ne sert qu'à la mesure.
    from app.services import wbs_par_destinataire as _wp
    _wp.plan_passes = lambda *a, **k: []
    _wp.controle_transverse = lambda *a, **k: {}
    _wp.attendus_transverse = lambda *a, **k: {}

# Sonde de route AVANT tout appel : une mesure Spark qui partirait sur l'API coûterait de l'argent.
from app.services.llm_router_service import LLMRequest  # noqa: E402
_agent, _tache = {"wbs": ("architect", "wbs"), "sections": ("research", None), "uc": ("ba", None)}[PHASE]
ROUTES = {}
for _st in (None, "free", "pro", "team", "enterprise"):
    ROUTES[str(_st)] = routeur._select_provider(LLMRequest(prompt="x", agent_type=_agent, tache=_tache,
                                                             subscription_tier=_st))
_attendu = "gpu_inkling/" if FOURNISSEUR == "spark" else "anthropic/claude-sonnet"
assert all(r.startswith(_attendu) for r in ROUTES.values()), f"route inattendue : {ROUTES}"
if FOURNISSEUR == "anthropic":
    assert PHASE == "wbs", "Anthropic : seul le rejeu WBS est autorisé par la fiche"

# REJEU_SANS_AMORCE=1 : variante de MESURE seulement — quantifie ce que l'amorce coûte en durée.
# (Suite du 09/12 au soir : seules les boucles à partie commune marquée ont une amorce, le WBS.)
SANS_AMORCE = os.environ.get("REJEU_SANS_AMORCE") == "1"
if SANS_AMORCE:
    import functools
    from app.services import parallele as _p
    _p.executer = functools.partial(_p.executer, amorce=None)
    _p.executer_fils = functools.partial(_p.executer_fils, amorce=None)

# Suite du 09/12 au soir : traces de l'amorce (libération) et du cache Anthropic par appel.
import logging  # noqa: E402
logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")
for _nom in ("app.services.parallele", "app.services.llm_router_service"):
    logging.getLogger(_nom).setLevel(logging.INFO)

from sqlalchemy import text  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models.project import Project  # noqa: E402
from app.services import parallele  # noqa: E402
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2  # noqa: E402
from app.services.llm_service import credit_owner  # noqa: E402
from app.services.execution_context import poser_execution_courante  # noqa: E402

METRIQUES = ("vllm:prompt_tokens_total", "vllm:generation_tokens_total", "vllm:prefix_cache_queries_total",
             "vllm:prefix_cache_hits_total")


def metriques_vllm():
    if FOURNISSEUR != "spark":
        return {}
    brut = urllib.request.urlopen("http://127.0.0.1:18085/metrics", timeout=10).read().decode()
    return {m: sum(float(l.split()[-1]) for l in brut.splitlines() if l.startswith(m + "{")) for m in METRIQUES}


def lignes_depuis(db, debut_utc):
    li = db.execute(text(
        "select agent_id, agent_mode, tokens_input, tokens_output, model, provider, execution_time_seconds, "
        "success, created_at from llm_interactions where execution_id=:e and created_at >= :d order by id"),
        {"e": EXEC, "d": debut_utc}).mappings().all()
    ct = db.execute(text(
        "select model_used, tokens_input, tokens_output, cache_read_tokens, cache_creation_tokens, credits_consumed, "
        "created_at from credit_transactions where execution_id=:e and created_at >= :d order by id"),
        {"e": EXEC, "d": debut_utc}).mappings().all()
    return [dict(r, created_at=str(r["created_at"])) for r in li], [dict(r, created_at=str(r["created_at"])) for r in ct]


async def main():
    db = SessionLocal()
    o = PMOrchestratorServiceV2(db)
    pr = db.get(Project, PROJET)
    route = ROUTES
    print(time.strftime("%H:%M:%S"), f"phase={PHASE} plafond={parallele.plafond({'wbs': 'wbs', 'sections': 'sections', 'uc': 'uc'}[PHASE])} "
          f"fournisseur={FOURNISSEUR} profil={os.environ['DH_DEPLOYMENT_PROFILE']} routes={route}", flush=True)
    debut_utc = db.execute(text("select now()")).scalar()
    m0 = metriques_vllm()
    t0 = time.time()
    sortie = {}
    jeton = poser_execution_courante(EXEC)
    if PHASE == "wbs":
        a = o._load_existing_artifacts(EXEC)
        r = await o._run_agent(agent_id="architect", mode="wbs", input_data={
            "gaps": a.get("GAP", {}).get("content", {}),
            "architecture": a.get("ARCHITECTURE", {}).get("content", {}),
            "constraints": pr.compliance_requirements or pr.architecture_notes or "",
        }, execution_id=EXEC, project_id=PROJET)
        sortie = {"success": r.get("success"), "error": r.get("error"),
                  "content": (r.get("output") or {}).get("content"),
                  "metadata": (r.get("output") or {}).get("metadata")}
    elif PHASE == "sections":
        ucs = o._get_use_cases(EXEC, limit=None)
        with credit_owner(o._proprietaire_credits(EXEC)):
            from app.services.sds_section_writer import generate_uc_section_batched
            try:
                r = await generate_uc_section_batched(
                    all_ucs=ucs, project_name=pr.name,
                    project_context={"name": pr.name, "description": pr.description or "",
                                     "salesforce_product": getattr(pr, "salesforce_product", "") or "",
                                     "organization_type": getattr(pr, "project_type", "existing") or "existing"},
                    execution_id=EXEC)
                sortie = {"success": True, "n_ucs": len(ucs), **r}
            except Exception as e:
                sortie = {"success": False, "error": f"{type(e).__name__}: {e}", "n_ucs": len(ucs)}
    else:
        brs = o._get_validated_brs(PROJET, execution_id=EXEC)
        lots = [brs[i:i + 2] for i in range(0, len(brs), 2)]

        def tache(b):
            async def t():
                entree = {"business_requirements": b} if len(b) > 1 else {"business_requirement": b[0]}
                return await o._run_agent(agent_id="ba", input_data=entree, execution_id=EXEC, project_id=PROJET)
            return t
        issues = await parallele.executer([tache(b) for b in lots], parallele.plafond("uc"), nom="uc",
                                          arreter_sur=(Exception,))
        sortie = {"success": all(i.ok and i.valeur.get("success") for i in issues), "n_brs": len(brs),
                  "lots": [{"brs": [x.get("id") for x in b], "ok": i.ok,
                            "erreur": repr(i.erreur) if i.erreur else (i.valeur or {}).get("error"),
                            "use_cases": (((i.valeur or {}).get("output") or {}).get("content") or {}).get("use_cases")}
                           for b, i in zip(lots, issues)]}
    duree = time.time() - t0
    m1 = metriques_vllm()
    li, ct = lignes_depuis(db, debut_utc)
    res = {"phase": PHASE, "plafond": PLAFOND, "sans_amorce": SANS_AMORCE, "fournisseur": FOURNISSEUR, "debut_utc": str(debut_utc),
           "duree_murale_s": round(duree, 1), "vllm_delta": {k: m1[k] - m0[k] for k in m0},
           "modele": "qwen4-35b-a3b", "niveau_reflexion": NIVEAU, "effort_injecte": EFFORT_INJECTE, "sortie_min": SORTIE_MIN, "racine": RACINE,
           "llm_interactions": li, "credit_transactions": ct, "appels_bruts": APPELS_BRUTS, "sortie": sortie}
    chemin = os.path.join(ICI, f"mesure_{PHASE}_qwen4_{NIVEAU}_p{PLAFOND}{'_sans_amorce' if SANS_AMORCE else ''}.json")
    assert not os.path.exists(chemin) and not os.path.exists(chemin + ".gz"), f"{chemin} existe déjà : pas d'écrasement"
    json.dump(res, open(chemin, "w"), ensure_ascii=False, indent=1, default=str)
    tin = sum(x["tokens_input"] or 0 for x in li)
    tout = sum(x["tokens_output"] or 0 for x in li)
    print(time.strftime("%H:%M:%S"), f"terminé en {duree:.0f} s ; succès={sortie.get('success')} ; "
          f"{len(li)} appels ; entrée {tin} ; sortie {tout} ; {tout / duree:.1f} jetons/s agrégés ; "
          f"vllm {res['vllm_delta']} -> {chemin}", flush=True)


asyncio.run(main())
