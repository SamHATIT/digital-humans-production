"""Mission « version d'une org connectée ; consignes PLATFORM STATE de Sophie, Olivia et Marcus »
(18/12/2026, décision de Sam à 18 h 21), §2.

Les portées de `config/platform_state.yaml` correspondent aux `agent_type` réellement passés à
`generate_llm_response`, par une seule table (les alias de `config/agents_registry.yaml`). Constat
de départ (relevé dans le code, et dans `credit_transactions` de dh_ui_db, exécution 200) : le
pipeline passe `pm`, `ba`, `architect`, `research_analyst`, `research` ; le YAML attendait
`pm_orchestrator`, `business_analyst`, `solution_architect` : aucun bloc pour Sophie, Olivia,
Marcus, Emma.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.services import platform_state
from app.services import version_salesforce as vs

BACKEND = Path(__file__).resolve().parents[1]


class _Projet:
    id = 77
    sf_connected = True
    sf_instance_url = "https://client--uat.sandbox.my.salesforce.com"
    sf_username = "admin@client.test"
    sf_org_id = None
    project_type = "existing"


@pytest.fixture(autouse=True)
def _propre():
    vs.oublier()
    yield
    vs.oublier()


# ── Portées PLATFORM STATE ────────────────────────────────────────────────────────────────

FONCTIONS_LLM = {"generate_llm_response", "generate_llm_response_async",
                 "generate_json_response", "generate_json_response_async"}


def _agent_types_du_code():
    """`agent_type` littéraux (ou constantes de module) passés aux fonctions LLM qui injectent
    PLATFORM STATE, dans `app/` et `agents/`. Les appels à valeur dynamique sont rendus à part."""
    trouves, dynamiques = {}, []
    for chemin in sorted([*(BACKEND / "app").rglob("*.py"), *(BACKEND / "agents").rglob("*.py")]):
        arbre = ast.parse(chemin.read_text(encoding="utf-8"))
        constantes = {n.targets[0].id: n.value.value for n in ast.walk(arbre)
                      if isinstance(n, ast.Assign) and len(n.targets) == 1
                      and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant)
                      and isinstance(n.value.value, str)}
        for n in ast.walk(arbre):
            if not isinstance(n, ast.Call):
                continue
            nom = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", None)
            if nom not in FONCTIONS_LLM:
                continue
            v = {k.arg: k.value for k in n.keywords}.get("agent_type")
            rel = str(chemin.relative_to(BACKEND))
            if isinstance(v, ast.Constant):
                trouves.setdefault(v.value, rel)
            elif isinstance(v, ast.Name) and v.id in constantes:
                trouves.setdefault(constantes[v.id], rel)
            elif v is not None:
                dynamiques.append(f"{rel}:{n.lineno}:{ast.unparse(v)}")
    return trouves, dynamiques


def _registre():
    import yaml
    return yaml.safe_load((BACKEND / "config/agents_registry.yaml").read_text(encoding="utf-8"))["agents"]


#: Les appels dynamiques connus, et d'où vient leur valeur.
DYNAMIQUES_CONNUS = {
    "app/services/llm_service.py": "relais de generate_json_response",
    "app/api/routes/hitl_routes.py": "profile['agent_type'] (agent_type du registre)",
    "app/api/routes/studio_chat.py": "profile['agent_type'] (agent_type du registre)",
}


def test_aucun_agent_type_du_pipeline_n_est_oublie():
    """Chaque `agent_type` passé au LLM est ramené à un agent du registre, et chaque agent du
    registre est dans exactement une portée (`aucune` comprise). Un oubli fait échouer ce test."""
    from app.services.agents_registry import try_resolve_agent_id
    portees = platform_state._load_state()["scope"]
    trouves, dynamiques = _agent_types_du_code()
    assert {d.split(":")[0] for d in dynamiques} <= set(DYNAMIQUES_CONNUS), dynamiques
    registre = _registre()
    types = dict(trouves)
    for ident, agent in registre.items():   # chat (profile['agent_type']) et BaseAgent.agent_type
        types.setdefault(agent["agent_type"], "config/agents_registry.yaml")
    oublies = {t: ou for t, ou in types.items() if try_resolve_agent_id(t) is None}
    assert not oublies, f"agent_type inconnus du registre : {oublies}"
    vus = [a for liste in portees.values() for a in liste]
    assert sorted(vus) == sorted(set(vus)), f"agent dans deux portées : {vus}"
    assert set(vus) == set(registre), (set(registre) - set(vus), set(vus) - set(registre))


def test_le_pipeline_du_sds_utilise_bien_ces_agent_types():
    """Le constat de départ, relevé dans le code (et dans `credit_transactions` de dh_ui_db)."""
    trouves, _ = _agent_types_du_code()
    for t in ("pm", "ba", "architect", "research_analyst", "research"):
        assert t in trouves, t


ATTENDU = {
    # agent_type passé par le code → (portée, marqueur du bloc)
    "pm": ("short", "Agentforce Sales"),
    "sophie": ("short", "Agentforce Sales"),
    "ba": ("design", "Architect security on the user-mode-by-default"),
    "architect": ("design", "Architect security on the user-mode-by-default"),
    "research_analyst": ("design", "Architect security on the user-mode-by-default"),
    "research": ("design", "Architect security on the user-mode-by-default"),
    "apex_developer": ("full", "Target API version for all generated metadata, Apex and LWC: 66.0"),
    "lwc_developer": ("full", "Target API version for all generated metadata, Apex and LWC: 66.0"),
    "admin": ("full", "Target API version for all generated metadata, Apex and LWC: 66.0"),
    "devops": ("full", "Target API version for all generated metadata, Apex and LWC: 66.0"),
    "data_migration": ("full", "Target API version for all generated metadata, Apex and LWC: 66.0"),
    "qa_tester": ("review", "below 66.0"),
}


@pytest.fixture
def execution_en_66(monkeypatch):
    monkeypatch.setattr(vs, "_projet_de_l_execution", lambda eid: _Projet() if eid else None)
    monkeypatch.setattr(vs, "lire_version_org", lambda p: "66.0")


@pytest.mark.parametrize("agent_type", sorted(ATTENDU))
def test_chaque_agent_du_sds_recoit_son_bloc_avec_la_version_de_l_execution(agent_type, execution_en_66):
    portee, marqueur = ATTENDU[agent_type]
    assert platform_state._scope_for(agent_type, platform_state._load_state()) == portee
    bloc = platform_state.apply_platform_state("SYS", agent_type, execution_id=200)
    assert "PLATFORM STATE (reference: Salesforce Spring '26, API 66.0)" in bloc, bloc[:300]
    assert marqueur in bloc


def test_sophie_olivia_marcus_par_generate_llm_response(execution_en_66, monkeypatch):
    """De bout en bout jusqu'au routeur (faux) : le prompt système reçu porte le bloc."""
    from app.services import llm_service
    recus = []

    class _Routeur:
        def get_active_profile(self):
            return "cloud"

        def generate(self, **k):
            recus.append(k)
            return {"content": "ok", "success": True}
    monkeypatch.setattr("app.services.llm_router_service.get_llm_router", lambda: _Routeur())
    monkeypatch.setattr(llm_service, "_resoudre_proprietaire", lambda *a, **k: None)
    monkeypatch.setattr(llm_service, "_apply_language_directive", lambda s, e: s)
    monkeypatch.setattr(llm_service, "_resolve_tier_for_execution", lambda e: None)
    monkeypatch.setattr("app.services.budget_service.BudgetService.check_budget", lambda self, e: None)
    for t in ("pm", "ba", "architect"):
        llm_service.generate_llm_response("x", agent_type=t, system_prompt="SYS", execution_id=200, db=object())
    assert len(recus) == 3
    for k in recus:
        assert "PLATFORM STATE (reference: Salesforce Spring '26, API 66.0)" in k["system_prompt"], k["agent_type"]


def test_controle_negatif_lucas_et_les_inconnus_ne_recoivent_rien(execution_en_66, caplog):
    assert platform_state.apply_platform_state("SYS", "trainer", execution_id=200) == "SYS"
    with caplog.at_level("WARNING", logger="app.services.platform_state"):
        assert platform_state.apply_platform_state("SYS", "agent_fantome", execution_id=200) == "SYS"
    assert any("agent_fantome" in r.getMessage() for r in caplog.records), "inconnu : signalé, pas ignoré"


def test_chat_meme_portee_que_l_agent_sans_directive_de_langue(execution_en_66, monkeypatch):
    """Ce qui est voulu pour le chat (G1, lot B2) : PLATFORM STATE oui, directive de langue non."""
    from app.services import llm_service
    monkeypatch.setattr(llm_service, "_apply_language_directive",
                        lambda s, e: pytest.fail("chat : pas de directive de langue"))
    sys_, kw = llm_service._directives_systeme("FIXE", {"tache": "chat", "system_prompt_variable": "VAR"},
                                               "architect", 200)
    assert sys_ == "FIXE"
    assert kw["system_prompt_variable"].startswith("VAR\n\nPLATFORM STATE (reference: Salesforce Spring '26, API 66.0)")
    sys_, kw = llm_service._directives_systeme("FIXE", {"tache": "chat"}, "trainer", 200)
    assert sys_ == "FIXE"
