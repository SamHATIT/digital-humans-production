"""Correctifs du 11/12/2026 — A : contexte du projet de la section 3 d'Emma (rapport §8.1).

Défaut (constaté sur 198, `dh_ui_parallele`, lecture seule) : les 25 prompts `sds_uc_batch_*`
commencent par « Generate Use Case Specifications for batch k/5 », sans `PROJECT CONTEXT` ni
`MARQUEUR_CACHE`. Cause : l'orchestrateur passe `project_context={"name", "description", …}` alors
que `generate_uc_section_batched` lit `project_context["project"]` et
`project_context["business_requirements"]` : `context_block` est toujours vide.

Depuis le 14/12/2026 (correctifs Arvelle, point 3), la phase 5 n'appelle plus la section 3 : seuls
restent les tests de `generate_uc_section_batched` appelé directement (voir la note plus bas).
"""
import asyncio

from app.services.llm_router_service import MARQUEUR_CACHE

N_UC = 45  # 3 lots (20, 20, 5)
DESCRIPTION = "Réseau d'installateurs de pompes à chaleur : visites, devis, garanties."


# Correctifs Arvelle (14/12/2026), point 3 : la phase 5 n'appelle plus `generate_uc_section_batched`
# (annexe A retirée, voir tests/test_arvelle_3_annexe_a.py). Les cinq tests qui exécutaient la phase 5
# jusqu'à la section 3 sont retirés : quatre échouaient (aucun lot appelé), et
# `test_le_reste_du_prompt_est_inchange` restait vert À VIDE (boucle sur une liste de requêtes vide).
# Restent les tests de `generate_uc_section_batched` appelé directement : la fonction existe toujours.


def test_controle_negatif_sans_partie_commune_pas_d_amorce(monkeypatch):
    """Sans contexte (appel direct, aucune partie commune marquée) : pas d'amorce, comme avant."""
    from app.services import llm_service, parallele, sds_section_writer
    appels = []
    vrai = parallele.executer

    async def espion(taches, plafond, **kw):
        appels.append(kw)
        return await vrai(taches, plafond, **kw)

    async def faux(**kw):
        assert MARQUEUR_CACHE not in kw["prompt"]
        return {"success": True, "content": "x", "tokens_used": 1, "stop_reason": "end_turn"}

    monkeypatch.setattr(parallele, "executer", espion)
    monkeypatch.setattr(llm_service, "generate_llm_response_async", faux)
    monkeypatch.setattr(sds_section_writer, "log_llm_interaction", None, raising=False)
    asyncio.run(sds_section_writer.generate_uc_section_batched(
        [{"id": f"UC-{i}"} for i in range(45)], project_name="P", project_context=None))
    assert len(appels) == 1 and appels[0].get("amorce") is None


def test_avec_partie_commune_les_lots_partent_au_debut_de_la_reponse_du_lot_1(monkeypatch):
    """Comportement (et non seulement l'argument) : le lot 1 met 0,15 s à « commencer sa réponse »
    (signal du routeur), puis 0,25 s à finir. Avec l'amorce, les lots 2-3 partent APRÈS le signal et
    AVANT la fin du lot 1 ; sans amorce (code d'avant), ils partaient avec le lot 1, avant le signal."""
    import re
    import time
    from app.services import llm_service, parallele, sds_section_writer
    monkeypatch.setenv("DH_CONCURRENCE_SECTIONS", "4")
    t = {}

    async def faux(**kw):
        n = int(re.search(r"batch (\d+)/", kw["prompt"]).group(1))
        t[f"debut{n}"] = time.monotonic()
        if n == 1:
            await asyncio.sleep(0.15)
            t["signal"] = time.monotonic()
            parallele.signaler_debut_reponse()
            await asyncio.sleep(0.25)
        t[f"fin{n}"] = time.monotonic()
        return {"success": True, "content": f"lot {n}", "tokens_used": 1, "stop_reason": "end_turn"}

    monkeypatch.setattr(llm_service, "generate_llm_response_async", faux)
    monkeypatch.setattr(sds_section_writer, "log_llm_interaction", None, raising=False)
    contexte = {"project": {"name": "P", "description": DESCRIPTION}, "business_requirements": []}
    res = asyncio.run(sds_section_writer.generate_uc_section_batched(
        [{"id": f"UC-{i}"} for i in range(N_UC)], project_name="P", project_context=contexte))
    assert res["content"] == "lot 1\n\nlot 2\n\nlot 3"
    for n in (2, 3):
        assert t["signal"] <= t[f"debut{n}"] < t["fin1"], (n, t)
