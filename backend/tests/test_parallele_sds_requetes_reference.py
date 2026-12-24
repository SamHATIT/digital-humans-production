"""Mission parallélisme dans les phases du SDS (09/12/2026) — référence à l'octet des requêtes.

Capturée sur le code de `6b098e7` **avant toute modification** (même méthode que le lot B2,
`7626795`) : `PARALLELE_ECRIRE_REFERENCE=1 pytest tests/test_parallele_sds_requetes_reference.py`
écrit `tests/fixtures/parallele_sds_reference_requetes.json` et saute.

Recapture du 14/12/2026 (correctifs Arvelle, point 5) : seules les entrées `wbs` changent (ordre
des lots, titres de groupes, événements de plateforme, règle d'égalité des écarts) ; code de HEAD
avec l'ancien `wbs_decoupe.py` : référence d'avant verte (rapport RAPPORT_CORRECTIFS_SDS_ARVELLE).

Recapture du 24/12/2026 (essai 205) : seule l'entrée `wbs` change (écarts à couvrir et décisions de la
conception dans les lots) ; les entrées Olivia et section 3 sont identiques à l'octet.

Ce qui est capturé, pour les trois boucles parallélisées :
- Olivia (phase 2) : chaque appel `_run_agent("ba", input_data)` (l'agent construit son prompt
  depuis `input_data` seul), puis les `deliverable_items` en base, dans l'ordre des id ;
- Marcus, WBS (phase 3.5) : chaque appel `_call_llm` (prompt, système, plafond, température,
  tâche), puis le WBS assemblé ;
- Emma, section 3 (phase 5) : chaque appel `generate_llm_response_async`, puis la section.

Les faux répondent en fonction **de la requête seule** (jamais de l'ordre d'arrivée) et dorment
un temps qui **inverse l'ordre d'achèvement** : en parallèle, les réponses arrivent dans le
désordre, et la sortie doit pourtant rester identique.

Assertions :
- plafond 1 : la liste des requêtes est identique, dans l'ordre, à l'octet ; sortie identique ;
- plafond 4 : le même ensemble de requêtes (multiensemble), à l'octet ; sortie identique.
"""
import asyncio
import hashlib
import json
import os
import time
from pathlib import Path

import pytest

REFERENCE = Path(__file__).parent / "fixtures" / "parallele_sds_reference_requetes.json"
ECRIRE = os.environ.get("PARALLELE_ECRIRE_REFERENCE") == "1"


def _empreinte(obj) -> str:
    brut = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()


def _h(texte: str) -> int:
    return int(hashlib.sha256(texte.encode("utf-8")).hexdigest()[:8], 16)


# ── Olivia ──────────────────────────────────────────────────────────────────

N_BR = 7  # 4 lots : trois de 2 BR (`business_requirements`), un de 1 BR (`business_requirement`)


@pytest.fixture
def projet_olivia(db_session):
    from app.models.agent import Agent
    from app.models.business_requirement import BRStatus, BusinessRequirement
    from app.models.execution import Execution, ExecutionStatus
    from app.models.project import Project
    from app.models.user import User

    for nom in ("Sophie", "Olivia", "Emma", "Marcus"):
        db_session.add(Agent(name=nom, description=f"Agent {nom}"))
    user = User(email="parallele-sds@example.test", hashed_password="x", name="P", subscription_tier="team")
    db_session.add(user)
    db_session.commit()
    project = Project(user_id=user.id, name="Parallélisme SDS")
    db_session.add(project)
    db_session.commit()
    execution = Execution(project_id=project.id, user_id=user.id, selected_agents=["pm", "ba", "architect"],
                          agent_execution_status={}, status=ExecutionStatus.FAILED, execution_state="failed",
                          last_completed_phase="phase1_pm", logs="")
    db_session.add(execution)
    db_session.commit()
    for i in range(N_BR):
        db_session.add(BusinessRequirement(
            project_id=project.id, execution_id=execution.id, br_id=f"BR-{i + 1:03d}",
            requirement=f"Exigence {i + 1} : le client veut la fonction {i + 1}", order_index=i,
            status=BRStatus.VALIDATED))
    db_session.commit()
    return {"project": project, "execution": execution}


class _Arret(Exception):
    pass


async def _phase2_olivia(db_session, projet, monkeypatch):
    """Exécute la phase 2 réelle (`execute_workflow`, reprise en phase2) ; Emma (phase 2.5)
    arrête l'exécution. Rend (appels de Olivia dans l'ordre d'appel, UC en base)."""
    from app.models.deliverable_item import DeliverableItem
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2

    appels = []

    async def faux_run_agent(self, agent_id, input_data=None, execution_id=None, project_id=None,
                             mode=None, **kw):
        if agent_id != "ba":
            raise _Arret(f"arrêt contrôlé : {agent_id}")
        appels.append({"agent_id": agent_id, "mode": mode, "input_data": input_data})
        brs = input_data.get("business_requirements") or [input_data["business_requirement"]]
        # Ordre d'achèvement inversé : le premier lot finit le dernier.
        await asyncio.sleep(0.02 * (N_BR - int(brs[0]["id"][3:])))
        ucs = [{"id": f"UC-{br['id'][3:]}-{k:02d}", "parent_br": br["id"], "title": f"UC {k} de {br['id']}"}
               for br in brs for k in range(1, 2 + _h(br["id"]) % 3)]
        return {"success": True, "output": {"content": {"use_cases": ucs},
                                            "metadata": {"tokens_used": 10 * len(ucs), "model": "faux"}}}

    async def pas_de_metadata(self, execution_id, project=None):
        return {"success": False, "error": "test", "full_metadata": {}, "summary": {}}

    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent", faux_run_agent)
    monkeypatch.setattr(PMOrchestratorServiceV2, "_get_salesforce_metadata", pas_de_metadata)
    ex = projet["execution"]
    await PMOrchestratorServiceV2(db_session).execute_workflow(
        execution_id=ex.id, project_id=projet["project"].id, selected_agents=["pm", "ba", "architect"],
        resume_from="phase2")
    items = (db_session.query(DeliverableItem).filter(DeliverableItem.execution_id == ex.id,
                                                      DeliverableItem.agent_id == "ba")
             .order_by(DeliverableItem.id).all())
    return appels, [{"item_id": i.item_id, "parent_ref": i.parent_ref, "content": i.content_parsed} for i in items]


# ── Marcus, WBS ─────────────────────────────────────────────────────────────

def _wbs(monkeypatch):
    from tests.test_f1_1a_wbs_decoupe import _noms_demandes
    from app.services import wbs_decoupe as wd
    from app.services import wbs_par_destinataire as wp
    from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
    from tests.test_f1_1a_wbs_decoupe import FIXTURE
    import gzip

    d = json.load(gzip.open(FIXTURE))
    lignes = {r["id"]: r for r in d["agent_deliverables"]}

    def contenu(i):
        c = lignes[i]["content"]
        c = json.loads(c) if isinstance(c, str) else c
        return c.get("content", c)

    entree = json.dumps({"gaps": contenu(1224), "architecture": contenu(1222), "constraints": ""})
    agent = SolutionArchitectAgent()
    monkeypatch.setattr(agent, "_log_interaction", lambda **k: None)
    appels = []
    n_lots = sum(1 for l in wd.decouper(contenu(1222), contenu(1224)["gaps"]) if l["groupe"] != "transverse")

    def faux(prompt, system_prompt="", max_tokens=0, temperature=0, execution_id=0, tache=None):
        passe = wp.MARQUEUR_PASSE in prompt or wp.MARQUEUR_COMPLEMENT_TRANSVERSE in prompt
        # Suite du 09/12 au soir (décision de Sam) : le prompt d'un LOT a changé d'ordre (partie
        # commune en tête, MARQUEUR_CACHE, partie du lot). Il est remis dans l'ordre d'avant avant
        # empreinte : la référence reste comparée à l'octet (même contenu, aucune consigne
        # ajoutée ni retirée ; détail et contrôle négatif : test_wbs_lots_partie_commune.py).
        # Les passes, inchangées, sont comparées telles quelles.
        from tests.test_wbs_lots_partie_commune import ordre_avant
        appels.append({"prompt": prompt if passe else ordre_avant(prompt), "system_prompt": system_prompt,
                       "max_tokens": max_tokens, "temperature": temperature, "execution_id": execution_id,
                       "tache": tache})
        if passe:
            from tests.test_wbs_passes import FauxLLMPasses
            return FauxLLMPasses()(prompt)
        # Numéro du lot lu dans la requête (jamais l'ordre d'arrivée) ; achèvement inversé.
        import re
        m = re.search(r"LOT (\d+)/(\d+)", prompt)
        numero = int(m.group(1)) if m else 0
        time.sleep(0.02 * max(n_lots - numero, 0))
        taches = [{"id": f"L{numero}-{i:03d}", "name": f"Construire {x}", "assigned_agent": "Raj",
                   "dependencies": [f"L{numero}-{i - 1:03d}"] if i > 1 else []}
                  for i, x in enumerate(_noms_demandes(prompt), 1)]
        # Essai 205 (24/12/2026) : chaque écart du lot reçoit sa tâche, chez son agent.
        from tests.test_f1_1a_wbs_decoupe import _agent_ecart, _ecarts_demandes
        taches += [{"id": f"L{numero}-9{i:02d}", "name": f"Traiter {g}", "assigned_agent": _agent_ecart(prompt, g),
                    "gap_refs": [g], "dependencies": []} for i, g in enumerate(_ecarts_demandes(prompt), 1)]
        contenu_ = json.dumps({"phases": [{"id": "PHASE-01", "name": f"lot {numero}", "tasks": taches}]})
        return contenu_, 100 + numero, 50 + numero, "faux", "faux", 0.001 * numero

    monkeypatch.setattr(agent, "_call_llm", faux)
    res = agent.run({"mode": "wbs", "input_content": entree, "execution_id": 196, "project_id": 1})
    assert res["success"], res.get("error")
    md = {k: v for k, v in res["metadata"].items() if k not in ("generated_at", "execution_time_seconds")}
    return appels, {"content": res["content"], "metadata": md}


# ── Emma, section 3 ─────────────────────────────────────────────────────────

N_UC = 45  # 3 lots de 20, 20 et 5


def _section3(monkeypatch, project_context):
    from app.services import llm_service, sds_section_writer

    appels = []

    async def faux(**kw):
        appels.append(kw)
        import re
        m = re.search(r"batch (\d+)/(\d+)", kw["prompt"])
        numero, total = int(m.group(1)), int(m.group(2))
        await asyncio.sleep(0.02 * (total - numero))
        return {"success": True, "content": f"## Lot {numero} — {_empreinte(kw['prompt'])[:16]}", "tokens_used": 10 * numero,
                "input_tokens": 5, "output_tokens": 5, "model": "faux", "provider": "faux", "stop_reason": "end_turn"}

    monkeypatch.setattr(llm_service, "generate_llm_response_async", faux)
    monkeypatch.setattr(sds_section_writer, "log_llm_interaction", None, raising=False)
    progression = []
    ucs = [{"id": f"UC-{i:03d}", "title": f"Cas {i}"} for i in range(1, N_UC + 1)]
    res = asyncio.run(sds_section_writer.generate_uc_section_batched(
        all_ucs=ucs, project_name="P", project_context=project_context,
        progress_callback=lambda n, t: progression.append((n, t)), execution_id=198))
    return appels, {"resultat": res, "progression_finale": progression[-1] if progression else None,
                    "progression_n": len(progression)}


CONTEXTE_ORCHESTRATEUR = {"name": "P", "description": "d", "salesforce_product": "", "organization_type": "existing"}
CONTEXTE_AVEC_PROJET = {"project": {"name": "P", "description": "d"},
                        "business_requirements": [{"category": "Ventes"}, {"category": "Service"}]}


# ── Capture ─────────────────────────────────────────────────────────────────

def _capture(db_session, projet_olivia, monkeypatch):
    ol_appels, ol_items = asyncio.run(_phase2_olivia(db_session, projet_olivia, monkeypatch))
    wbs_appels, wbs_sortie = _wbs(monkeypatch)
    s3a, s3a_sortie = _section3(monkeypatch, CONTEXTE_ORCHESTRATEUR)
    s3b, s3b_sortie = _section3(monkeypatch, CONTEXTE_AVEC_PROJET)
    return {
        "olivia": {"requetes": [_empreinte(a) for a in ol_appels],
                   "sortie": _empreinte([{k: v for k, v in i.items()} for i in ol_items]),
                   "n_uc": len(ol_items)},
        "wbs": {"requetes": [_empreinte(a) for a in wbs_appels], "sortie": _empreinte(wbs_sortie),
                "n_appels": len(wbs_appels)},
        "section3_contexte_orchestrateur": {"requetes": [_empreinte(a) for a in s3a],
                                            "sortie": _empreinte(s3a_sortie)},
        "section3_contexte_projet": {"requetes": [_empreinte(a) for a in s3b], "sortie": _empreinte(s3b_sortie)},
    }


@pytest.mark.parametrize("plafond", ["1", "4"])
def test_requetes_identiques_a_la_reference(db_session, projet_olivia, monkeypatch, plafond):
    for var in ("DH_CONCURRENCE_UC", "DH_CONCURRENCE_WBS", "DH_CONCURRENCE_SECTIONS"):
        monkeypatch.setenv(var, plafond)
    capture = _capture(db_session, projet_olivia, monkeypatch)
    if ECRIRE:
        if plafond != "1":
            pytest.skip("la référence s'écrit au plafond 1")
        REFERENCE.write_text(json.dumps(capture, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        pytest.skip(f"référence écrite : {REFERENCE}")
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    assert capture.keys() == ref.keys()
    for boucle in ref:
        assert capture[boucle]["sortie"] == ref[boucle]["sortie"], f"{boucle} : sortie différente"
        if plafond == "1":
            assert capture[boucle]["requetes"] == ref[boucle]["requetes"], f"{boucle} : requêtes ou ordre différents"
        else:
            assert sorted(capture[boucle]["requetes"]) == sorted(ref[boucle]["requetes"]), \
                f"{boucle} : ensemble de requêtes différent"
