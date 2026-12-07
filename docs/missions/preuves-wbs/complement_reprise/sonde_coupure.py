"""Complément reprise : coupure réelle sur Bolt, détectée par le chemin de prod (routeur → registre).
Appel de Marcus, tâche « wbs » (routée sur Bolt), max_tokens volontairement très bas (2 000, plancher
du routeur pour les fournisseurs GPU), prompt qui exige une longue sortie."""
import os, sys, time, json
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["DH_DEPLOYMENT_PROFILE"] = "cloud"
sys.path.insert(0, ".")
from app.services.llm_router_service import get_llm_router, LLMRequest
from app.services import troncature
rt = get_llm_router()
choix = rt._select_provider(LLMRequest(prompt="", agent_type="architect", tache="wbs"))
print("routage marcus/wbs ->", choix, "| anthropic enregistré :", "anthropic" in rt.providers)
assert choix == "gpu_nemotron/nemotron" and "anthropic" not in rt.providers
print("plafonds config :", {g: rt.plafond_sortie("marcus/wbs", g) for g in ("lot", "passe")})
t = time.time()
with troncature.registre() as reg:
    r = rt.generate(prompt="Write a JSON array of 400 distinct Salesforce test scenarios, each with id, title, 5 steps and expected result. Output ONLY JSON.",
                    agent_type="architect", max_tokens=int(sys.argv[1]), temperature=0.4, tache="wbs", sans_compte=True)
print(f"durée {time.time()-t:.0f}s ; succès={r.get('success')} ; jetons sortie={r.get('tokens_out') or r.get('output_tokens')} ; contenu={len(r.get('content') or '')} car. ; erreur={r.get('error')}")
print("registre de troncatures :", json.dumps(reg, ensure_ascii=False))
