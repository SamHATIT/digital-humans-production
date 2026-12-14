"""Barème aligné (14/12/2026), point 3 : cache et réflexion dans le débit des crédits.

Défauts (lus dans le code de base `419a738`) :
  - `_credits_for_tokens` débitait le cache avec des multiplicateurs uniques du prix d'entrée
    (`CREDITS_CACHE_ECRITURE_X` = 1,25, `CREDITS_CACHE_LECTURE_X` = 0,10), quel que soit le modèle et
    la durée : une lecture Sonnet/Opus 5.5 (× 0,05 chez Anthropic) était débitée au double, une
    écriture 1 h (× 2) au prix d'une écriture 5 min ;
  - le grand livre n'avait qu'une colonne d'écriture : la répartition 5 min / 1 h, que le routeur
    reçoit d'Anthropic (`usage.cache_creation.ephemeral_1h_input_tokens`), était perdue.

Réflexion : `usage.output_tokens` d'Anthropic inclut les jetons de réflexion (ils sont facturés en
sortie) ; le routeur débite `output_tokens` en sortie. Le test le vérifie avec une réponse portant un
bloc de réflexion.

Aucun appel réseau : client Anthropic remplacé, routeur de production (profil cloud).
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from app.models.credit import CreditBalance, CreditTransaction, ModelPricing, TierConfig
from app.models.user import User
from app.services import llm_router_service as routeur_mod
from app.services.credit_service import CacheTarifError, CreditService, _credits_for_tokens
from app.services.llm_router_service import LLMRequest, LLMRouterService

_CONF = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "llm_routing.yaml").read_text())
SONNET = _CONF["providers"]["anthropic"]["models"]["claude-sonnet"]["model_id"]


def _sonnet(**kw):
    """Ligne Sonnet 5.5 au barème du §0 (migration 032)."""
    return ModelPricing(model_name=SONNET, credits_per_1k_input=1, credits_per_1k_output=5,
                        credits_per_1k_cache_read=0.05, credits_per_1k_cache_write_5m=1.25,
                        credits_per_1k_cache_write_1h=2, allowed_tiers="pro,team",
                        requires_opt_in=False, is_active=True, **kw)


@pytest.fixture
def socle(db_session):
    db_session.add_all([
        TierConfig(tier_name="pro", monthly_credits=15000, daily_credits_cap=None,
                   price_eur_monthly=79, description="pro"),
        _sonnet(),
        ModelPricing(model_name="nemotron-bolt", credits_per_1k_input=0.2, credits_per_1k_output=1,
                     allowed_tiers="free,pro,team", requires_opt_in=False, is_active=True),
    ])
    db_session.commit()


def _compte(db_session):
    s = uuid.uuid4().hex[:8]
    u = User(email=f"cache-{s}@exemple.test", hashed_password="x", name=f"C {s}",
             subscription_tier="pro")
    db_session.add(u)
    db_session.commit()
    db_session.add(CreditBalance(user_id=u.id, included_credits=15000, used_credits=0,
                                 overage_credits=0, last_reset_at=datetime.now(timezone.utc)))
    db_session.commit()
    return u


# ─────────────────────────────────────────────────────────────────────────────
# Calcul
# ─────────────────────────────────────────────────────────────────────────────


def test_le_cache_est_debite_au_bareme_du_modele():
    p = _sonnet()
    # 1 000 entrée (1) + 1 000 sortie (5) + 10 000 lus (0,5) + 5 000 écrits à 5 min (6,25)
    # + 3 000 écrits à 1 h (6) = 18,75 → 19 (arrondi supérieur par appel).
    assert _credits_for_tokens(p, 1000, 1000, cache_read=10_000, cache_creation=8_000,
                               cache_creation_1h=3_000) == 19


def test_controle_negatif_sans_cache_seuls_entree_et_sortie_comptent():
    assert _credits_for_tokens(_sonnet(), 1000, 1000) == 6


def test_cache_sur_un_modele_sans_tarif_de_cache_refuse():
    local = ModelPricing(model_name="nemotron-bolt", credits_per_1k_input=0.2,
                         credits_per_1k_output=1)
    with pytest.raises(CacheTarifError, match="nemotron-bolt"):
        _credits_for_tokens(local, 10, 10, cache_read=100)


def test_ecriture_du_cache_sans_repartition_refusee():
    """Les deux durées n'ont pas le même prix : sans la part à 1 h, on ne devine pas."""
    with pytest.raises(CacheTarifError, match="5 min / 1 h"):
        _credits_for_tokens(_sonnet(), 10, 10, cache_creation=1000)


# ─────────────────────────────────────────────────────────────────────────────
# Grand livre : règlement
# ─────────────────────────────────────────────────────────────────────────────


def test_le_reglement_enregistre_les_deux_durees_et_l_agent(db_session, socle):
    u = _compte(db_session)
    s = CreditService(db_session)
    resa = s.reserve(user_id=u.id, model=SONNET, max_tokens=2000, agent_type="architect")
    tx = s.settle(reservation_id=resa.id, tokens_in=1000, tokens_out=1000, model=SONNET,
                  cache_read_tokens=10_000, cache_creation_tokens=8_000, cache_creation_1h_tokens=3_000)
    db_session.expire_all()
    lu = db_session.get(CreditTransaction, tx.id)
    assert (lu.cache_creation_tokens, lu.cache_creation_5m_tokens, lu.cache_creation_1h_tokens) == (
        8_000, 5_000, 3_000)
    assert lu.cache_read_tokens == 10_000
    assert lu.agent_type == "architect"
    assert lu.credits_consumed == 19


# ─────────────────────────────────────────────────────────────────────────────
# Bout en bout : réponse Anthropic (cache détaillé, réflexion) → débit
# ─────────────────────────────────────────────────────────────────────────────


class _Flux:
    def __init__(self, usage, capture, kw):
        capture.append(kw)
        self.usage = usage

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def __aiter__(self):
        async def _gen():
            yield SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text="ok"))
        return _gen()

    async def get_final_message(self):
        return SimpleNamespace(
            content=[SimpleNamespace(type="thinking", thinking="je réfléchis…"),
                     SimpleNamespace(type="text", text="ok")],
            usage=self.usage, stop_reason="end_turn")


@pytest.fixture
def anthropic(monkeypatch):
    etat = {"usage": None, "appels": []}

    class _Client:
        messages = SimpleNamespace(stream=lambda **kw: _Flux(etat["usage"], etat["appels"], kw))

    monkeypatch.setattr(routeur_mod, "_router_instance", None, raising=False)
    monkeypatch.delenv("DH_DEPLOYMENT_PROFILE", raising=False)
    monkeypatch.setattr(LLMRouterService, "_client_async_par_boucle", lambda self, nom: _Client())
    ids = {f"anthropic/{n}": m["model_id"] for n, m in _CONF["providers"]["anthropic"]["models"].items()}
    monkeypatch.setattr(LLMRouterService, "_get_model_id", lambda self, p: ids.get(p, p.split("/", 1)[-1]))
    return etat


def _appel(u, agent="research_analyst"):
    routeur = LLMRouterService(profile="cloud")
    return asyncio.run(routeur.complete(LLMRequest(
        prompt="x", agent_type=agent, max_tokens=2000, user_id=u.id, subscription_tier="pro",
        force_provider="anthropic/claude-sonnet")))


def _derniere_charge(db_session, u):
    db_session.expire_all()
    return (db_session.query(CreditTransaction).filter_by(user_id=u.id, transaction_type="charge")
            .order_by(CreditTransaction.id.desc()).first())


def test_bout_en_bout_le_detail_du_cache_atteint_le_grand_livre(db_session, socle, anthropic):
    """Réponse Anthropic : 1 000 entrée, 1 000 sortie (réflexion comprise), 10 000 lus, 8 000 écrits
    dont 3 000 à 1 h → 19 crédits, 5 000 / 3 000 enregistrés, agent enregistré."""
    u = _compte(db_session)
    anthropic["usage"] = SimpleNamespace(
        input_tokens=1000, output_tokens=1000, cache_read_input_tokens=10_000,
        cache_creation_input_tokens=8_000,
        cache_creation=SimpleNamespace(ephemeral_1h_input_tokens=3_000, ephemeral_5m_input_tokens=5_000))
    r = _appel(u)
    assert r.success, r.error
    tx = _derniere_charge(db_session, u)
    assert tx is not None, "aucune charge réglée : le débit a échoué (réservation laissée en cours ?)"
    assert (tx.cache_creation_5m_tokens, tx.cache_creation_1h_tokens) == (5_000, 3_000)
    assert tx.credits_consumed == 19
    assert tx.agent_type == "research_analyst"


def test_bout_en_bout_sans_detail_l_ecriture_suit_la_duree_de_l_appel(db_session, socle, anthropic):
    """Contrôle négatif : sans détail d'Anthropic, l'écriture prend la durée de vie de l'appel
    (5 min pour le pipeline, llm_routing.yaml) — 8 000 × 1,25 / 1 000 = 10 crédits + 6."""
    u = _compte(db_session)
    anthropic["usage"] = SimpleNamespace(
        input_tokens=1000, output_tokens=1000, cache_read_input_tokens=0,
        cache_creation_input_tokens=8_000)
    r = _appel(u)
    assert r.success, r.error
    tx = _derniere_charge(db_session, u)
    assert tx is not None
    assert (tx.cache_creation_5m_tokens, tx.cache_creation_1h_tokens) == (8_000, 0)
    assert tx.credits_consumed == 16


def test_bout_en_bout_la_reflexion_est_debitee_en_sortie(db_session, socle, anthropic):
    """`output_tokens` (réflexion comprise) est débité au tarif de sortie : 0 entrée,
    2 000 sortie dont réflexion → 10 crédits ; la réponse ne garde que le texte."""
    u = _compte(db_session)
    anthropic["usage"] = SimpleNamespace(input_tokens=0, output_tokens=2000,
                                         cache_read_input_tokens=0, cache_creation_input_tokens=0)
    r = _appel(u)
    assert r.success and r.content == "ok"
    tx = _derniere_charge(db_session, u)
    assert (tx.tokens_output, tx.credits_consumed) == (2000, 10)
