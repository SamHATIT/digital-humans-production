"""Correctifs Vauclerc — lot D : la fiche projet en vigueur, partout.

Constat (exécution 198) :
- le SDS final affiche « Produit Salesforce : Service Cloud » alors que le projet 138 a été corrigé
  en « Manufacturing Cloud » pendant l'exécution. Cause (lue) : la ligne vient du texte
  `projects.business_requirements` écrit À LA CRÉATION par l'assistant (frontend
  `wizardPayload.ts`), que la section 1 du SDS recopie ; la colonne `salesforce_product` n'est
  lue ni par le SDS ni de façon garantie par les agents ;
- en greenfield, la section 5.1 présente la référence standard (« Developer Edition ») comme
  l'org du client ;
- `_load_existing_artifacts` itère sans `order_by` et range un patch de section en ARCHITECTURE
  quand aucune conception complète n'existe.

Décision de Sam (07/12, 19 h 09) : « chaque agent [lit la fiche] en démarrant ».
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]


# ── Chaque agent relit la fiche au démarrage de son appel ─────────────────────

class _AgentQuiCapture:
    vus: list = []

    def run(self, task_data):
        _AgentQuiCapture.vus.append(task_data.get("retour_client") or "")
        return {"success": True, "content": {}, "metadata": {}}


@pytest.fixture
def projet(db_session):
    from app.models.execution import Execution, ExecutionStatus
    from app.models.project import Project
    from app.models.user import User
    user = User(email="vauclerc-d@example.test", hashed_password="x", name="D", subscription_tier="team")
    db_session.add(user); db_session.commit()
    p = Project(user_id=user.id, name="Vauclerc D", salesforce_product="Service Cloud",
                project_type="greenfield", business_requirements="Brief.\n- Produit Salesforce : Service Cloud")
    db_session.add(p); db_session.commit()
    ex = Execution(project_id=p.id, user_id=user.id, selected_agents=[], agent_execution_status={},
                   status=ExecutionStatus.RUNNING)
    db_session.add(ex); db_session.commit()
    return p, ex


def test_le_second_agent_voit_la_fiche_modifiee_entre_deux_agents(db_session, projet, monkeypatch):
    import asyncio
    from app.services import agent_executor
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    from tests.conftest import TestingSessionLocal
    p, ex = projet
    monkeypatch.setitem(agent_executor.MIGRATED_AGENTS, "faux_expert", _AgentQuiCapture)
    _AgentQuiCapture.vus = []
    service = PMOrchestratorServiceV2(db_session)
    monkeypatch.setattr(service, "_proprietaire_credits", lambda eid: None)
    assert db_session.get(type(p), p.id).salesforce_product == "Service Cloud"   # chargé en session

    asyncio.run(service._run_agent("faux_expert", {"x": 1}, ex.id, p.id, mode="spec"))
    # demande de changement acceptée pendant l'exécution : la fiche est modifiée par une AUTRE session
    autre = TestingSessionLocal()
    autre.get(type(p), p.id).salesforce_product = "Manufacturing Cloud"
    autre.commit(); autre.close()
    asyncio.run(service._run_agent("faux_expert", {"x": 1}, ex.id, p.id, mode="spec"))

    premier, second = _AgentQuiCapture.vus
    assert "Service Cloud" in premier
    assert "Manufacturing Cloud" in second and "Service Cloud" not in second, second
    assert "greenfield" in second.lower() and "no existing salesforce org" in second.lower()


def test_controle_la_fiche_ne_depend_pas_du_cache_de_session(db_session, projet):
    """La fiche est relue en base : un objet Project périmé dans la session ne la fausse pas."""
    from app.services import fiche_projet
    from tests.conftest import TestingSessionLocal
    p, ex = projet
    db_session.get(type(p), p.id)                       # objet en cache
    autre = TestingSessionLocal()
    autre.get(type(p), p.id).salesforce_product = "Manufacturing Cloud"
    autre.commit(); autre.close()
    assert db_session.get(type(p), p.id).salesforce_product == "Service Cloud", "contrôle : le cache est bien périmé"
    assert fiche_projet.lire(db_session, p.id)["salesforce_product"] == "Manufacturing Cloud"


# ── SDS : en-tête et existant ─────────────────────────────────────────────────

@pytest.fixture
def exec196(db_session):
    from tests.f1_donnees import charger_exec196
    return charger_exec196(db_session)


def _sds():
    outils = str(RACINE / "tools")
    if outils not in sys.path:
        sys.path.insert(0, outils)
    from build_sds import build_sds
    return build_sds(196)


def _section(html, ident):
    debut = html.index(f"<section id='{ident}'")
    fin = html.find("<section", debut + 10)
    return html[debut:fin if fin != -1 else len(html)]


def _projet196(db_session):
    from app.models.execution import Execution
    from app.models.project import Project
    return db_session.get(Project, db_session.get(Execution, 196).project_id)


def test_le_sds_affiche_le_produit_de_la_fiche_pas_celui_du_brief_initial(exec196, db_session):
    """Le brief de 196 contient déjà « - Produit Salesforce : Service Cloud » (bloc Contexte écrit
    par l'assistant). La prose libre du client (« gérer tout le support dans Service Cloud ») n'est
    pas réécrite : seule la ligne structurée est remplacée."""
    p = _projet196(db_session)
    assert "- Produit Salesforce : Service Cloud" in p.business_requirements, "contrôle des données"
    p.salesforce_product = "Manufacturing Cloud"
    db_session.commit()
    sec1 = _section(_sds(), "sec-1")
    assert "Produit Salesforce : Manufacturing Cloud" in sec1
    assert "Produit Salesforce : Service Cloud" not in sec1, "la valeur du brief initial ne doit plus apparaître"
    assert "Secteur : Agentforce" in sec1, "contrôle : les autres lignes du brief restent"


def test_greenfield_la_section_existant_dit_qu_il_n_y_a_pas_d_org(exec196, db_session):
    p = _projet196(db_session)
    p.project_type = "greenfield"
    p.business_requirements = p.business_requirements.replace("- Édition Salesforce : Unlimited",
                                                              "- Édition Salesforce : Enterprise Edition")
    p.salesforce_product = "Manufacturing Cloud"
    db_session.commit()
    sec5 = _section(_sds(), "sec-5")
    assert "pas d'org salesforce existante" in sec5.lower(), sec5[:1500]
    assert "Enterprise Edition" in sec5 and "Manufacturing Cloud" in sec5, "édition et produit cibles"
    assert "<th>Developer Edition</th>" not in sec5, "la référence standard n'est plus présentée comme l'org"


def test_controle_projet_existant_la_section_existant_garde_la_table(exec196, db_session):
    p = _projet196(db_session)
    p.project_type = "existing"
    db_session.commit()
    sec5 = _section(_sds(), "sec-5")
    assert "pas d'org salesforce existante" not in sec5.lower()
    assert "Developer Edition" in sec5


# ── _load_existing_artifacts : version en vigueur explicite ───────────────────

def _livrable(db, eid, type_, contenu):
    from app.models.agent import Agent
    from app.models.agent_deliverable import AgentDeliverable
    agent = db.query(Agent).filter_by(name="vauclerc-d-architecte").first()
    if agent is None:
        agent = Agent(name="vauclerc-d-architecte", description="test")
        db.add(agent); db.commit()
    d = AgentDeliverable(execution_id=eid, agent_id=agent.id, deliverable_type=type_,
                         content=json.dumps({"content": contenu}))
    db.add(d); db.commit()
    return d


def test_un_patch_de_section_n_est_jamais_la_conception(db_session, projet):
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    p, ex = projet
    _livrable(db_session, ex.id, "architect_solution_design_rev2_patch_ui_components", {"lwc": []})
    art = PMOrchestratorServiceV2(db_session)._load_existing_artifacts(ex.id)
    assert "ARCHITECTURE" not in art, f"un patch est devenu la conception : {art.get('ARCHITECTURE')}"


def test_le_plus_recent_l_emporte_meme_apres_mise_a_jour(db_session, projet):
    """Tri par id explicite : une ligne ancienne mise à jour (nouvelle version physique en fin de
    page) ne passe pas devant la plus récente.

    Mesuré : sur une table de test presque vide, PostgreSQL choisit un parcours d'index et la mise
    à jour HOT conserve l'ordre d'insertion — le test passait AVANT le correctif. Sans ORDER BY,
    l'ordre dépend du plan ; on force donc un parcours séquentiel (ordre physique), plan que le
    planificateur peut choisir en production."""
    from sqlalchemy import text
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    p, ex = projet
    ancien = _livrable(db_session, ex.id, "architect_gap_analysis", {"marque": "ancien"})
    _livrable(db_session, ex.id, "architect_gap_analysis", {"marque": "recent"})
    ancien.content = json.dumps({"content": {"marque": "ancien-modifie"}})
    db_session.commit()
    db_session.execute(text("SET LOCAL enable_indexscan = off"))
    db_session.execute(text("SET LOCAL enable_bitmapscan = off"))
    art = PMOrchestratorServiceV2(db_session)._load_existing_artifacts(ex.id)
    assert art["GAP"]["content"]["marque"] == "recent"


def test_un_patch_de_gap_ne_remplace_pas_l_analyse_des_ecarts(db_session, projet):
    """Le filtre `_patch_` n'est pas redondant avec la règle version_en_vigueur : un correctif
    partiel de l'analyse des écarts serait sinon rangé en GAP (la boucle garde le dernier)."""
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    p, ex = projet
    _livrable(db_session, ex.id, "architect_gap_analysis", {"marque": "complete"})
    _livrable(db_session, ex.id, "architect_gap_analysis_patch_risk_areas", {"risk_areas": []})
    art = PMOrchestratorServiceV2(db_session)._load_existing_artifacts(ex.id)
    assert art["GAP"]["content"]["marque"] == "complete", art["GAP"]
