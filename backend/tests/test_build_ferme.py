"""29/12/2026 — le SDS ouvre avant le BUILD : `DH_BUILD_ENABLED=false` ferme tous les chemins, et eux seuls."""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.utils import build_ouvert as bo
from app.utils.build_guard import ensure_build_write_allowed
from app.utils.feature_access import ensure_feature

TEAM = SimpleNamespace(id=1, subscription_tier="team")


@pytest.mark.parametrize("valeur, ouvert", [(None, True), ("true", True), ("1", True), ("false", False), ("0", False), ("", False), ("non", False)])
def test_interrupteur(monkeypatch, valeur, ouvert):
    monkeypatch.delenv(bo.VARIABLE, raising=False)
    if valeur is not None:
        monkeypatch.setenv(bo.VARIABLE, valeur)
    assert bo.build_ouvert() is ouvert


def test_un_compte_team_est_refuse_mais_garde_le_sds(monkeypatch):
    ensure_build_write_allowed(TEAM)
    monkeypatch.setenv(bo.VARIABLE, "false")
    for appel in (lambda: ensure_build_write_allowed(TEAM), lambda: ensure_feature(TEAM, "build_phase")):
        with pytest.raises(HTTPException) as e:
            appel()
        assert e.value.status_code == 403 and e.value.detail["code"] == "build_disabled"
    ensure_feature(TEAM, "sds_document")


def test_le_routeur_et_l_interface_le_savent(monkeypatch):
    from app.api.routes.config import get_capabilities
    from app.services.llm_router_service import get_llm_router
    monkeypatch.setattr(get_llm_router(), "profile", "cloud")
    assert asyncio.run(get_capabilities())["build_enabled"] is True
    monkeypatch.setenv(bo.VARIABLE, "false")
    assert asyncio.run(get_capabilities())["build_enabled"] is False


def test_la_route_repond_que_le_build_n_est_pas_ouvert(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.middleware.build_enabled import BuildEnabledMiddleware
    monkeypatch.setenv(bo.VARIABLE, "false")
    app = FastAPI()
    app.add_middleware(BuildEnabledMiddleware)
    r = TestClient(app).post("/api/pm-orchestrator/projects/1/start-build")
    assert r.status_code == 403 and r.json()["message"] == bo.MESSAGE


def test_le_palier_team_ne_s_achete_pas_quand_le_build_est_ferme(monkeypatch):
    from app.api.routes import billing
    vendus = []
    monkeypatch.setattr(billing.stripe_service, "is_configured", lambda: True)
    monkeypatch.setattr(billing.stripe_service, "create_checkout_session", lambda **k: vendus.append(k["tier"]) or {"url": "x"})
    acheter = lambda t: asyncio.run(billing.create_checkout(billing.CheckoutRequest(tier=t), TEAM, None))  # noqa: E731
    monkeypatch.setenv(bo.VARIABLE, "false")
    with pytest.raises(HTTPException) as e:
        acheter("team")
    assert e.value.status_code == 409 and acheter("pro") and vendus == ["pro"]
    monkeypatch.delenv(bo.VARIABLE)
    acheter("team")
    assert vendus == ["pro", "team"]
