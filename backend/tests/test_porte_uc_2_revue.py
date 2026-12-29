"""Mission porte des cas d'usage (20/12/2026), §0.2 à §0.4 — la revue des UC pendant la porte.

- retirer un cas : le coût estimé de la suite baisse du bon montant (calculé ici, hors application,
  depuis les jetons mesurés et le barème) ; Emma, Marcus, Elena, WBS et SDS (tous par
  `_get_use_cases`) ne le voient plus ; les identifiants des autres ne changent pas ;
- fusionner : Olivia rédige le cas fusionné (appel au VRAI routeur, transport factice qui compte,
  facturé au grand livre), montré avant application ; accepté → sources tracées ; refusé → rien ;
- proposition du chat : rien ne change avant l'acceptation ; acceptée → la liste change ; refusée
  → rien ; un message ordinaire ne propose rien ;
- une exigence sans UC retenu est signalée ; l'état survit à une nouvelle session (redémarrage).
"""
from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.models.business_requirement import BusinessRequirement
from app.models.credit import CreditBalance, CreditTransaction, ModelPricing, TierConfig
from app.models.deliverable_item import DeliverableItem
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.user import User
from app.services import estimation_suite as es
from app.services import llm_router_service as routeur_mod
from app.services import revue_cas_usage as rcu
from app.services.llm_router_service import LLMResponse, LLMRouterService
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
from tests.test_vague2_c_gl22_consentement_opus import OPUS, SONNET, _model_ids_du_yaml

UCS = {"BR-001": 3, "BR-002": 2, "BR-003": 1}


# ── Socle ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def bareme(db_session):
    db_session.add_all([
        TierConfig(tier_name="team", monthly_credits=100000, daily_credits_cap=None,
                   price_eur_monthly=299, description="team"),
        ModelPricing(model_name=OPUS, credits_per_1k_input=2, credits_per_1k_output=10,
                     credits_per_1k_cache_read=0.1, credits_per_1k_cache_write_5m=2.5,
                     credits_per_1k_cache_write_1h=4, allowed_tiers="pro,team", requires_opt_in=True, is_active=True),
        ModelPricing(model_name=SONNET, credits_per_1k_input=1, credits_per_1k_output=5,
                     credits_per_1k_cache_read=0.05, credits_per_1k_cache_write_5m=1.25,
                     credits_per_1k_cache_write_1h=2, allowed_tiers="pro,team", requires_opt_in=False, is_active=True),
    ])
    db_session.commit()


@pytest.fixture
def olivia(monkeypatch):
    """Transport du routeur remplacé : rend la réponse JSON préparée, compte les appels par agent."""
    ids = _model_ids_du_yaml()
    etat = {"reponse": {"operations": False}, "appels": [], "prompts": []}

    async def _faux(self, request, provider_str):
        etat["appels"].append((request.agent_type, request.tache, provider_str))
        etat["prompts"].append(request.prompt)
        return LLMResponse(content=json.dumps(etat["reponse"], ensure_ascii=False), provider=provider_str,
                           model_id=ids.get(provider_str, provider_str), tokens_in=3000, tokens_out=1500,
                           cost_usd=0.0, latency_ms=1, success=True)

    monkeypatch.setattr(LLMRouterService, "_call_provider", _faux)
    monkeypatch.setattr(LLMRouterService, "_get_model_id", lambda self, p: ids.get(p, p.split("/", 1)[-1]))
    monkeypatch.setattr(routeur_mod, "_router_instance", LLMRouterService(profile="cloud"), raising=False)
    monkeypatch.setenv("DH_PORTE_QUALITE", "on")
    monkeypatch.delenv("DH_PORTE_QUALITE_MODELE", raising=False)
    return etat


def _monter(db, statut=ExecutionStatus.WAITING_USE_CASE_VALIDATION):
    s = uuid.uuid4().hex[:8]
    u = User(email=f"revue-uc-{s}@exemple.test", hashed_password="x", name="Revue", subscription_tier="team")
    db.add(u)
    db.commit()
    db.add(CreditBalance(user_id=u.id, included_credits=100000, used_credits=0, overage_credits=0,
                         last_reset_at=datetime.now(timezone.utc)))
    p = Project(user_id=u.id, name="Projet revue UC")
    db.add(p)
    db.commit()
    e = Execution(project_id=p.id, user_id=u.id, status=statut, validation_history=[],
                  execution_state="waiting_use_case_validation")
    db.add(e)
    db.commit()
    for k, (br, n) in enumerate(UCS.items()):
        db.add(BusinessRequirement(project_id=p.id, execution_id=e.id, br_id=br, requirement=f"Exigence {br}",
                                   order_index=k))
        for i in range(1, n + 1):
            uid = f"UC-{br[3:]}-{i:02d}"
            db.add(DeliverableItem(execution_id=e.id, agent_id="ba", parent_ref=br, item_id=uid, item_type="use_case",
                                   content_parsed={"id": uid, "parent_br": br, "title": f"Cas {uid}", "actor": "A"},
                                   content_raw="{}", parse_success=True))
    db.commit()
    rcu.ouvrir(db, e, 6)
    db.commit()
    db.refresh(e)
    return e


def _ids_lus(db, e):
    return [u["id"] for u in PMOrchestratorServiceV2(db)._get_use_cases(e.id)]


# ── Coût attendu, calculé ici (Decimal, hors application) ─────────────────────

SONNET_T = {"in": Decimal(1), "out": Decimal(5), "lus": Decimal("0.05"), "ecrits": Decimal("1.25"),
            "ecrits_1h": Decimal(2)}
REF = {  # jetons (entrée, sortie, lus, écrits, appels), UC de référence
    # 23/12/2026 : exécutions 203 (76 UC) et 204 (60 UC, première passe) cumulées (S8) ; 6e valeur : écritures
    # du cache à 1 h (tarif propre).
    "emma": ((298_832, 71_546, 0, 0, 5, 0), 136),
    "marcus": ((659_088, 356_861, 0, 0, 13, 0), 136),
    "wbs": ((239_183, 405_585, 383_348, 0, 30, 58_494), 136),
    "elena": ((752_140, 587_333, 17_457, 0, 25, 15_060), 136),
    "autres_experts": ((406_134, 137_814, 0, 0, 6, 0), 136),
}


def _part(n, composante, t=SONNET_T):
    (ent, sor, lus, ecr, app, ecr1h), ref = REF[composante]
    ech = [-(-x * n // ref) for x in (ent, sor, lus, ecr, app, ecr1h)]
    brut = (Decimal(ech[0]) * t["in"] + Decimal(ech[1]) * t["out"] + Decimal(ech[2]) * t["lus"]
            + Decimal(ech[3]) * t["ecrits"] + Decimal(ech[5]) * t["ecrits_1h"]) / 1000
    return (math.ceil(brut) if brut > 0 else 0) + ech[4]


def _juge_sonnet():
    # 23/12/2026 : moyenne du juge sur la 203 et la 204 (245 797 / 8 810 et 194 810 / 7 212), au tarif Sonnet.
    return math.ceil(Decimal(220_304) / 1000 + Decimal(8_011) * 5 / 1000) + 1


def attendu_sonnet(n):
    # 29/12/2026 : passe de cohérence, un appel, entrée 68 000 + 2 900 par UC, sortie 21 000.
    coherence = math.ceil(Decimal(68_000 + 2_900 * n) / 1000 + 105) + 1
    return sum(_part(n, c) for c in REF) + _juge_sonnet() + coherence


# ── Retirer ────────────────────────────────────────────────────────────────────

def test_retirer_baisse_le_cout_du_bon_montant(db_session, bareme, olivia):
    e = _monter(db_session)
    avant = es.estimer_pour_execution(db_session, e, 6)
    assert avant["choix"] == es.CHOIX_REPLI  # aucun consentement : la suite sur Sonnet
    assert avant["retenue"]["credits"] == attendu_sonnet(6)
    rcu.retirer(db_session, e, ["UC-002-02"], e.user_id)
    n = len(rcu.retenus(db_session, e))
    assert n == 5
    apres = es.estimer_pour_execution(db_session, e, n)
    assert apres["retenue"]["credits"] == attendu_sonnet(5)
    assert avant["retenue"]["credits"] - apres["retenue"]["credits"] == attendu_sonnet(6) - attendu_sonnet(5) > 0
    assert apres["retenue"]["parts"]["juge"] == avant["retenue"]["parts"]["juge"]  # part fixe


def test_un_cas_retire_n_est_plus_lu_et_les_autres_gardent_leur_identifiant(db_session, bareme, olivia):
    from app.services.consentement_opus_service import compter_uc
    e = _monter(db_session)
    avant = _ids_lus(db_session, e)
    rcu.retirer(db_session, e, ["UC-001-02"], e.user_id)
    apres = _ids_lus(db_session, e)
    assert "UC-001-02" not in apres
    assert apres == [i for i in avant if i != "UC-001-02"]   # aucun renumérotage
    assert compter_uc(db_session, e.id) == 5
    assert PMOrchestratorServiceV2(db_session)._get_use_case_count(e.id)["parsed"] == 5
    assert db_session.query(DeliverableItem).filter_by(execution_id=e.id, item_id="UC-001-02").count() == 1  # marqué, pas effacé
    rcu.retablir(db_session, e, "UC-001-02", e.user_id)
    assert _ids_lus(db_session, e) == avant
    gestes = [j["geste"] for j in e.revue_cas_usage["journal"]]
    assert gestes == ["ouverture", "retrait", "retablissement"]


def test_controle_negatif_hors_porte_aucun_geste(db_session, bareme, olivia):
    e = _monter(db_session)
    e.status = ExecutionStatus.RUNNING
    db_session.commit()
    with pytest.raises(rcu.PorteFermee):
        rcu.retirer(db_session, e, ["UC-001-01"], e.user_id)
    with pytest.raises(rcu.CasInconnu):
        e.status = ExecutionStatus.WAITING_USE_CASE_VALIDATION
        db_session.commit()
        rcu.retirer(db_session, e, ["UC-999-01"], e.user_id)


def test_une_exigence_sans_cas_retenu_est_signalee(db_session, bareme, olivia):
    e = _monter(db_session)
    assert rcu.brs_sans_cas(db_session, e) == []
    rcu.retirer(db_session, e, ["UC-003-01"], e.user_id)
    assert [b["id"] for b in rcu.brs_sans_cas(db_session, e)] == ["BR-003"]


def test_l_etat_survit_a_une_nouvelle_session(db_session, bareme, olivia):
    """Redémarrage du worker : l'état est en base (executions.revue_cas_usage, deliverable_items)."""
    from tests.conftest import TestingSessionLocal
    e = _monter(db_session)
    rcu.retirer(db_session, e, ["UC-002-01"], e.user_id)
    autre = TestingSessionLocal()
    try:
        e2 = autre.get(Execution, e.id)
        assert [c["id"] for c in rcu.retenus(autre, e2)] == [
            "UC-001-01", "UC-001-02", "UC-001-03", "UC-002-02", "UC-003-01"]
        assert "UC-002-01" not in _ids_lus(autre, e2)
    finally:
        autre.close()


# ── Fusion par Olivia ──────────────────────────────────────────────────────────

CAS_FUSIONNE = {"title": "Gérer la fiche véhicule (création et mise à jour)", "actor": "Gestionnaire",
                "main_flow": ["…"], "acceptance_criteria": ["GIVEN … WHEN … THEN …"]}


def test_fusion_acceptee_sources_tracees_et_facturee(db_session, bareme, olivia):
    e = _monter(db_session)
    rcu.commenter(db_session, e, "UC-001-02", "Le kilométrage ne baisse jamais.", e.user_id)
    olivia["reponse"] = {"cas": CAS_FUSIONNE, "explication": "Les deux cas partagent la fiche."}
    attente = rcu.proposer_fusion(db_session, e, ["UC-001-01", "UC-001-02"], e.user_id)
    assert olivia["appels"] and olivia["appels"][0][:2] == ("ba", "revue_uc")
    assert "Le kilométrage ne baisse jamais." in olivia["prompts"][0]   # commentaire relu par Olivia
    assert attente["id_prevu"] == "UC-001-04"
    assert len(rcu.retenus(db_session, e)) == 6                          # montré avant application
    charges = db_session.query(CreditTransaction).filter_by(execution_id=e.id, agent_type="ba",
                                                             transaction_type="charge").all()
    assert len(charges) == 1 and charges[0].credits_consumed > 0        # grand livre
    rcu.decider_fusion(db_session, e, True, e.user_id)
    par_id = {c["id"]: c for c in rcu.cas(db_session, e)}
    assert par_id["UC-001-04"]["statut"] == "retenu"
    assert par_id["UC-001-04"]["fusion_de"] == ["UC-001-01", "UC-001-02"]
    assert par_id["UC-001-01"]["statut"] == "fondu" and par_id["UC-001-01"]["fusion"] == "UC-001-04"
    lus = _ids_lus(db_session, e)
    assert lus == ["UC-001-03", "UC-002-01", "UC-002-02", "UC-003-01", "UC-001-04"]
    nouvel = db_session.query(DeliverableItem).filter_by(execution_id=e.id, item_id="UC-001-04").one()
    assert nouvel.content_parsed["title"] == CAS_FUSIONNE["title"] and nouvel.agent_id == "ba"
    with pytest.raises(rcu.GesteRefuse):   # un cas fondu ne se rétablit pas seul
        rcu.retablir(db_session, e, "UC-001-01", e.user_id)


def test_fusion_refusee_rien_ne_change(db_session, bareme, olivia):
    e = _monter(db_session)
    olivia["reponse"] = {"cas": CAS_FUSIONNE}
    avant = _ids_lus(db_session, e)
    rcu.proposer_fusion(db_session, e, ["UC-001-01", "UC-001-02"], e.user_id)
    rcu.decider_fusion(db_session, e, False, e.user_id)
    assert _ids_lus(db_session, e) == avant
    assert db_session.query(DeliverableItem).filter_by(execution_id=e.id).count() == 6
    assert e.revue_cas_usage["journal"][-1]["geste"] == "fusion_refusee"
    assert e.revue_cas_usage["fusion_en_attente"] is None


def test_controle_negatif_fusion_d_un_seul_cas_ou_reponse_illisible(db_session, bareme, olivia):
    e = _monter(db_session)
    with pytest.raises(rcu.GesteRefuse):
        rcu.proposer_fusion(db_session, e, ["UC-001-01"], e.user_id)
    olivia["reponse"] = {"pas_de_cas": True}
    with pytest.raises(rcu.OliviaIndisponible):
        rcu.proposer_fusion(db_session, e, ["UC-001-01", "UC-001-02"], e.user_id)
    assert _ids_lus(db_session, e) == [f"UC-{b[3:]}-{i:02d}" for b, n in UCS.items() for i in range(1, n + 1)]


# ── Propositions du chat ───────────────────────────────────────────────────────

def _proposition_olivia():
    return {"operations": True, "explication": "Regrouper la fiche véhicule ; retirer un doublon.",
            "retraits": [{"id": "UC-002-02", "motif": "doublon de UC-002-01"}, {"id": "UC-777-01", "motif": "?"}],
            "fusions": [{"sources": ["UC-001-01", "UC-001-03"], "cas": CAS_FUSIONNE}]}


def test_proposition_acceptee_la_liste_change(db_session, bareme, olivia):
    e = _monter(db_session)
    olivia["reponse"] = _proposition_olivia()
    p = rcu.proposer_depuis_chat(db_session, e, "Regroupe les cas de la fiche véhicule")
    assert [r["id"] for r in p["retraits"]] == ["UC-002-02"]
    assert p["ecartees"] and "UC-777-01" in p["ecartees"][0]           # inconnu : écarté et dit
    assert p["gain"]["uc_avant"] == 6 and p["gain"]["uc_apres"] == 4
    assert p["gain"]["credits_economises"] == attendu_sonnet(6) - attendu_sonnet(4)
    assert len(rcu.retenus(db_session, e)) == 6                          # rien avant l'acceptation
    rcu.appliquer_proposition(db_session, e, p, message_id=42, user_id=e.user_id)
    assert _ids_lus(db_session, e) == ["UC-001-02", "UC-002-01", "UC-003-01", "UC-001-04"]
    assert e.revue_cas_usage["journal"][-1]["geste"] == "proposition_acceptee"
    with pytest.raises(rcu.CasInconnu):  # la même proposition, rejouée : la liste a changé
        rcu.appliquer_proposition(db_session, e, p, message_id=42, user_id=e.user_id)


def test_proposition_refusee_rien_ne_change(db_session, bareme, olivia):
    e = _monter(db_session)
    olivia["reponse"] = _proposition_olivia()
    p = rcu.proposer_depuis_chat(db_session, e, "Regroupe les cas de la fiche véhicule")
    avant = _ids_lus(db_session, e)
    rcu.tracer_refus_proposition(db_session, e, p, message_id=43, user_id=e.user_id)
    assert _ids_lus(db_session, e) == avant
    assert e.revue_cas_usage["journal"][-1]["geste"] == "proposition_refusee"


def test_controle_negatif_un_message_ordinaire_ne_propose_rien(db_session, bareme, olivia):
    e = _monter(db_session)
    olivia["reponse"] = {"operations": False}
    assert rcu.proposer_depuis_chat(db_session, e, "Merci Olivia, c'est clair.") is None
    assert len(rcu.retenus(db_session, e)) == 6
