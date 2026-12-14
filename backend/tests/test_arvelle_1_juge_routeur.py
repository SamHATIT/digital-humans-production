"""Correctifs Arvelle (14/12/2026), point 1 — le juge de qualité passe par le routeur.

Défaut (exécution 199) : `porte_qualite_sds.evaluer_sds` appelait api.anthropic.com en direct
(`httpx.post`). Conséquences mesurées sur la 199 : aucune ligne `llm_interactions` du juge, aucun
débit `credit_transactions`, coût calculé à 5 $ / 25 $ le million (tarif 4.x) au lieu de 4 / 20
(Opus 5.5), et hors du montant Opus accepté de l'exécution.

Ces tests exigent :
  - un appel par le routeur (aucun `httpx.post`), portant `execution_id`, `project_id`, `user_id` ;
  - l'outil `evaluation_sds` transmis à Anthropic et l'appel d'outil relu dans la réponse ;
  - une ligne `llm_interactions` rattachée à l'exécution ;
  - un débit `credit_transactions` sur le compte, au modèle servi, rattaché à l'exécution
    (c'est ce cumul que le consentement Opus compare au montant accepté) ;
  - le coût en dollars au tarif du routeur (4 / 20 pour Opus 5.5) ;
  - au plafond du montant accepté : le mécanisme commun s'applique (repli annoncé), et la revue dit
    quel modèle a jugé (contrôle négatif : pas d'Opus servi hors consentement) ;
  - des outils demandés à un fournisseur qui ne les porte pas : échec franc, jamais ignorés.

Aucun appel réseau : le client Anthropic du routeur est remplacé.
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
from app.models.execution import Execution, ExecutionStatus
from app.models.llm_interaction import LLMInteraction
from app.models.project import Project
from app.models.user import User
from app.services import llm_router_service as routeur_mod
from app.services import porte_qualite_sds
from app.services.llm_router_service import LLMRequest, LLMRouterService

_CONF = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "llm_routing.yaml").read_text())
OPUS = _CONF["providers"]["anthropic"]["models"]["claude-opus"]["model_id"]
SONNET = _CONF["providers"]["anthropic"]["models"]["claude-sonnet"]["model_id"]

EVALUATION = {
    "notes": {k: {"note": 8, "justification": "ok"} for k in porte_qualite_sds.DIMENSIONS},
    "erreurs": [{"gravite": "mineure", "ou": "1.2", "description": "brief réduit"}],
    "points_forts": ["modèle consolidé"],
    "synthese": "bon",
}
SDS = "<html><body><h1>SDS Arvelle</h1><p>Contenu du SDS.</p></body></html>"


class _Flux:
    def __init__(self, capture, kwargs, jetons):
        capture.append(kwargs)
        self.jetons = jetons

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def __aiter__(self):
        async def _gen():
            yield SimpleNamespace(type="content_block_start", delta=None)
        return _gen()

    async def get_final_message(self):
        tin, tout = self.jetons
        return SimpleNamespace(
            content=[SimpleNamespace(type="tool_use", name="evaluation_sds", input=EVALUATION, id="t1")],
            usage=SimpleNamespace(input_tokens=tin, output_tokens=tout,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0),
            stop_reason="tool_use",
        )


class _ClientAnthropic:
    def __init__(self, jetons=(100_000, 10_000)):
        self.appels: list = []
        self.messages = SimpleNamespace(stream=lambda **kw: _Flux(self.appels, kw, jetons))


@pytest.fixture
def socle(db_session):
    db_session.add_all([
        TierConfig(tier_name="pro", monthly_credits=100000, daily_credits_cap=None,
                   price_eur_monthly=79, description="pro"),
        ModelPricing(model_name=OPUS, credits_per_1k_input=5.0, credits_per_1k_output=25.0,
                     allowed_tiers="pro,team", requires_opt_in=True, is_active=True),
        ModelPricing(model_name=SONNET, credits_per_1k_input=1.0, credits_per_1k_output=5.0,
                     allowed_tiers="pro,team", requires_opt_in=False, is_active=True),
    ])
    db_session.commit()


def _execution(db_session):
    s = uuid.uuid4().hex[:8]
    u = User(email=f"juge-{s}@exemple.test", hashed_password="x", name=f"Juge {s}",
             subscription_tier="pro")
    db_session.add(u)
    db_session.commit()
    db_session.add(CreditBalance(user_id=u.id, included_credits=100000, used_credits=0,
                                 overage_credits=0, last_reset_at=datetime.now(timezone.utc)))
    p = Project(user_id=u.id, name="Arvelle (test)")
    db_session.add(p)
    db_session.commit()
    e = Execution(project_id=p.id, user_id=u.id, status=ExecutionStatus.RUNNING)
    db_session.add(e)
    db_session.commit()
    db_session.refresh(e)
    return u, p, e


def _consentir(db_session, u, e, credits):
    from app.models.consentement_opus import ConsentementOpus
    db_session.add(ConsentementOpus(user_id=u.id, execution_id=e.id, model_name=OPUS,
                                    decision="accepte", credits_estimes=credits,
                                    credits_presentes=credits, texte_version="test"))
    db_session.commit()


@pytest.fixture
def client(monkeypatch):
    """Routeur de production (profil cloud), client Anthropic remplacé ; httpx.post interdit."""
    c = _ClientAnthropic()
    monkeypatch.setattr(routeur_mod, "_router_instance", None, raising=False)
    monkeypatch.delenv("DH_DEPLOYMENT_PROFILE", raising=False)
    monkeypatch.delenv("DH_PORTE_QUALITE_MODELE", raising=False)
    monkeypatch.setattr(LLMRouterService, "_client_async_par_boucle", lambda self, nom: c)
    ids = {f"anthropic/{n}": m["model_id"] for n, m in _CONF["providers"]["anthropic"]["models"].items()}
    monkeypatch.setattr(LLMRouterService, "_get_model_id",
                        lambda self, p: ids.get(p, p.split("/", 1)[-1]))

    def _interdit(*a, **k):
        raise AssertionError("appel HTTP direct au fournisseur : le juge doit passer par le routeur")
    import httpx
    monkeypatch.setattr(httpx, "post", _interdit)
    return c


def _evaluer(u, p, e):
    return porte_qualite_sds.evaluer_sds(SDS, execution_id=e.id, project_id=p.id, user_id=u.id)


def test_le_juge_passe_par_le_routeur_avec_l_outil(db_session, socle, client):
    u, p, e = _execution(db_session)
    _consentir(db_session, u, e, 100000)

    revue = _evaluer(u, p, e)

    assert len(client.appels) == 1
    kw = client.appels[0]
    assert kw["model"] == OPUS
    assert kw["tools"] == [porte_qualite_sds.OUTIL]
    assert kw["tool_choice"] == {"type": "auto"}
    assert kw["max_tokens"] == 32000
    assert revue["notes"] == EVALUATION["notes"]
    assert revue["moyenne"] == 8.0 and revue["verdict"] == "publiable"
    assert revue["modele"] == OPUS


def test_le_juge_est_journalise_et_debite_sur_l_execution(db_session, socle, client):
    u, p, e = _execution(db_session)
    _consentir(db_session, u, e, 100000)

    _evaluer(u, p, e)

    db_session.expire_all()
    lignes = db_session.query(LLMInteraction).filter_by(execution_id=e.id).all()
    assert [(l.agent_id, l.model, l.tokens_input, l.tokens_output) for l in lignes] == [
        ("juge_qualite", OPUS, 100_000, 10_000)]
    debits = db_session.query(CreditTransaction).filter_by(execution_id=e.id, transaction_type="charge").all()
    assert [(t.user_id, t.model_used, t.project_id) for t in debits] == [(u.id, OPUS, p.id)]
    # 100 k × 5 + 10 k × 25 crédits pour 1 000 jetons (model_pricing de la fixture)
    assert debits[0].credits_consumed == 750


def test_le_cout_du_juge_suit_le_tarif_du_routeur(db_session, socle, client):
    u, p, e = _execution(db_session)
    _consentir(db_session, u, e, 100000)

    revue = _evaluer(u, p, e)

    # Opus 5.5 : 4 $ / 20 $ le million (llm_routing.yaml) ; l'ancien calcul donnait 0,75 $ (5 / 25).
    assert revue["cout_usd"] == pytest.approx(0.6, abs=1e-6)
    assert revue["jetons"] == {"entree": 100_000, "sortie": 10_000}


def test_au_plafond_le_juge_suit_le_consentement_et_le_dit(db_session, socle, client):
    """Contrôle négatif : montant accepté trop court pour le juge → Opus n'est pas servi."""
    u, p, e = _execution(db_session)
    _consentir(db_session, u, e, 10)

    revue = _evaluer(u, p, e)

    assert client.appels[0]["model"] == SONNET
    assert revue["modele"] == SONNET
    assert revue["modele_demande"] == OPUS
    assert revue["avis_repli"] and "montant accepté atteint" in revue["avis_repli"]
    db_session.expire_all()
    ex = db_session.get(Execution, e.id)
    assert "opus_repli_sonnet" in [d.get("motif") for d in (ex.degraded or [])]


def test_le_debit_du_juge_compte_dans_le_montant_opus_de_l_execution(db_session, socle, client):
    from app.services import consentement_opus_service as consentement
    u, p, e = _execution(db_session)
    _consentir(db_session, u, e, 1000)
    assert consentement.verifier_pour_appel(db_session, u.id, e.id, OPUS, 500)[0] is True

    _evaluer(u, p, e)   # 750 crédits Opus

    db_session.expire_all()
    autorise, code, _ = consentement.verifier_pour_appel(db_session, u.id, e.id, OPUS, 500)
    assert (autorise, code) == (False, "plafond")


def test_modele_du_juge_inconnu_refuse(db_session, socle, client, monkeypatch):
    u, p, e = _execution(db_session)
    monkeypatch.setenv("DH_PORTE_QUALITE_MODELE", "claude-inconnu-9")
    with pytest.raises(RuntimeError, match="claude-inconnu-9"):
        _evaluer(u, p, e)
    assert client.appels == []


def test_des_outils_vers_un_fournisseur_sans_outils_echouent(monkeypatch):
    r = LLMRouterService.__new__(LLMRouterService)
    rep = asyncio.run(r._call_provider(
        LLMRequest(prompt="x", outils=[porte_qualite_sds.OUTIL], sans_compte=True), "local/mistral"))
    assert rep.success is False
    assert "outils" in (rep.error or "")


def test_aucun_appel_anthropic_direct_dans_app_hors_routeur():
    import re
    app = Path(__file__).resolve().parent.parent / "app"
    motif = re.compile(r"api\.anthropic\.com|anthropic\.Anthropic\(|AsyncAnthropic\(|^\s*import anthropic"
                       r"|^\s*from anthropic", re.M)
    fautifs = sorted(str(f.relative_to(app)) for f in app.rglob("*.py")
                     if f.name != "llm_router_service.py" and motif.search(f.read_text(encoding="utf-8")))
    assert fautifs == []
