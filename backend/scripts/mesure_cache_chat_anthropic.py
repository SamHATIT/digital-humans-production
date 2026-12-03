"""Mesure du cache des prompts Anthropic sur le chat d'exécution (lot B2 UI adaptative, F4).

PRÉPARÉ LE 03/12/2026, NON LANCÉ : la mesure réelle se fait avec Sam le 04/12.

Deux tours successifs de Sophie (ou Marcus), construits EXACTEMENT comme la route
(``openui_chat.parties_systeme`` + ``contexte_projet_chat.construire``), envoyés au
modèle Anthropic par ``LLMRouterService._call_anthropic``. On lit, pour chaque tour,
``cache_creation_input_tokens`` et ``cache_read_input_tokens`` :

- tour 1 attendu : ``cache_creation`` ≈ jetons de la partie fixe, ``cache_read`` = 0 ;
- tour 2 (dans les 5 min) attendu : ``cache_read`` ≈ même nombre, ``cache_creation`` = 0.
Si les deux valent 0, la partie fixe n'a pas été mise en cache (Anthropic ne renvoie pas
d'erreur sous le seuil minimal) : le script le dit et sort en code 2.

Ce script appelle ``_call_anthropic`` directement : il ne passe NI par la réservation de
crédits, NI par le journal ``llm_interactions``. Deux appels au plus, ``max_tokens`` 400.

Usage (depuis backend/, avec le .env du worktree) :
    python scripts/mesure_cache_chat_anthropic.py --execution 189 --agent sophie            # à blanc : tailles seulement
    python scripts/mesure_cache_chat_anthropic.py --execution 189 --agent sophie --appeler  # 2 appels Anthropic
Options : --modele claude-opus|claude-sonnet (défaut claude-opus, profil cloud) ;
          --pause 5 (secondes entre les deux tours) ;
          --execution-2 N : second tour sur une AUTRE exécution (autre projet) — la partie
          fixe étant identique, il doit lire le cache écrit par le premier.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MESSAGES = {
    "sophie": ("Pose-moi tes questions de cadrage pour préciser le périmètre.",
               "Merci. Et pour les files d'attente, que proposes-tu ?"),
    "marcus": ("Présente-moi l'arbitrage pour l'anonymisation des requêtes clôturées.",
               "Et côté sécurité, quel modèle de partage recommandes-tu ?"),
}


def construire(execution_id: int, agent: str, execution_2: int | None = None):
    from app.database import SessionLocal
    from app.models.execution import Execution
    from app.models.project import Project
    from app.services import contexte_projet_chat, openui_chat
    from app.services.agents_registry import get_chat_profile

    db = SessionLocal()
    try:
        execution = db.query(Execution).filter(Execution.id == execution_id).one()
        project = db.query(Project).filter(Project.id == execution.project_id).one()
        profil = get_chat_profile(agent)
        contexte = contexte_projet_chat.construire(db, project, execution_id, agent)
        tours = []
        for i, message in enumerate(MESSAGES[agent]):
            projet, ctx = project, contexte
            if i == 1 and execution_2:
                execution2 = db.query(Execution).filter(Execution.id == execution_2).one()
                projet = db.query(Project).filter(Project.id == execution2.project_id).one()
                ctx = contexte_projet_chat.construire(db, projet, execution_2, agent)
            fixe, variable = openui_chat.parties_systeme(profil["system_prompt"], projet.name, message, ctx.texte)
            tours.append((fixe, variable, f"\nClient: {message}\n\n{profil['name']}:"))
        return profil, tours, contexte
    finally:
        db.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--execution", type=int, required=True)
    ap.add_argument("--agent", choices=sorted(MESSAGES), default="sophie")
    ap.add_argument("--modele", choices=["claude-opus", "claude-sonnet"], default="claude-opus")
    ap.add_argument("--pause", type=float, default=5.0)
    ap.add_argument("--execution-2", type=int, default=None)
    ap.add_argument("--appeler", action="store_true", help="faire les 2 appels Anthropic (sinon : à blanc)")
    args = ap.parse_args()

    profil, tours, contexte = construire(args.execution, args.agent, args.execution_2)
    fixe0 = tours[0][0]
    assert all(t[0] == fixe0 for t in tours), "la partie fixe doit être identique d'un tour à l'autre"
    print(json.dumps({
        "agent": args.agent, "execution": args.execution,
        "partie_fixe_caracteres": len(fixe0), "partie_fixe_jetons_estimes": -(-len(fixe0) // 4),
        "partie_variable_caracteres": [len(t[1]) for t in tours],
        "contexte_projet": {"caracteres": contexte.caracteres, "jetons_estimes": contexte.jetons_estimes,
                            "troncatures": contexte.troncatures},
    }, ensure_ascii=False, indent=1))
    if not args.appeler:
        print("À blanc : aucun appel. Ajouter --appeler pour la mesure réelle (2 appels Anthropic).")
        return 0

    from app.services.llm_router_service import LLMRequest, get_llm_router

    routeur = get_llm_router()
    model_id = routeur._get_model_id(f"anthropic/{args.modele}")
    resultats = []
    for i, (fixe, variable, prompt) in enumerate(tours, 1):
        req = LLMRequest(prompt=prompt, agent_type=profil["agent_type"], system_prompt=fixe,
                         system_prompt_variable=variable, max_tokens=400, temperature=0.7,
                         user_id=0, cache_system=True)
        rep = asyncio.run(routeur._call_anthropic(req, model_id, f"anthropic/{args.modele}"))
        resultats.append({"tour": i, "succes": rep.success, "erreur": rep.error,
                          "input_tokens": rep.tokens_in, "output_tokens": rep.tokens_out,
                          "cache_creation_input_tokens": rep.cache_creation_input_tokens,
                          "cache_read_input_tokens": rep.cache_read_input_tokens,
                          "latence_ms": rep.latency_ms, "cout_usd_routeur": rep.cost_usd})
        if i < len(tours):
            time.sleep(args.pause)
    print(json.dumps(resultats, ensure_ascii=False, indent=1))
    if all(r["cache_creation_input_tokens"] == 0 and r["cache_read_input_tokens"] == 0 for r in resultats):
        print("AUCUN CACHE : les deux tours ont 0 jeton écrit et 0 lu (partie fixe sous le seuil, ou cache non demandé).")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
