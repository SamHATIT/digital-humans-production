"""K5 — /retry de l'exécution donnée, par l'API du backend de test (8022), utilisateur 26. Usage : relancer_k5.py <eid>"""
import sys
import httpx
B = "http://127.0.0.1:8022"
pwd = open("/tmp/lotA_scripts/mdp").read().strip()
tok = httpx.post(f"{B}/api/auth/login", json={"email": "lot-a-ui@example.com", "password": pwd}, timeout=30).json()["access_token"]
h = {"Authorization": f"Bearer {tok}"}
eid = sys.argv[1]
if len(sys.argv) > 2 and sys.argv[2] == "annuler":
    r = httpx.post(f"{B}/api/pm-orchestrator/execute/{eid}/cancel", headers=h, timeout=30)
else:
    r = httpx.post(f"{B}/api/pm-orchestrator/execute/{eid}/retry", headers=h, timeout=60)
print(r.status_code, r.text[:500])
