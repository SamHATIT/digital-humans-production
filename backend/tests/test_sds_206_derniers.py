"""29/12/2026 — ce que le SDS de la 206 montrait encore : chargement des données avant la recette, tâches sans dépendance, règles
absentes de l'inventaire de déploiement, « None » affiché, Developer Edition prise pour la production, verdict trompeur."""
import asyncio
import copy
import json
import sys
from pathlib import Path

import pytest

from app.services import inventaire_deploiement as ide, inventaire_org as io, mise_en_production as mp, wbs_dependances as wd

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "tools"))
FIX = Path(__file__).parent / "fixtures" / "exec206"


@pytest.fixture
def wbs():
    return json.loads((FIX / "wbs.json").read_text(encoding="utf-8"))


def _t(w):
    return {t["id"]: t for p in w["phases"] for t in p["tasks"]}


# ── Dépendances ─────────────────────────────────────────────────────────────────────────────────────
def test_plus_aucune_tache_de_construction_isolee(wbs):
    assert sum(wd.construit(t) and not t["dependencies"] for t in _t(wbs).values()) == 15  # l'état de la 206
    assert wd.completer(wbs) > 0
    ts = _t(wbs)
    assert not [i for i, t in ts.items() if wd.construit(t) and not t["dependencies"]]
    assert "TASK-006" in ts["TASK-020"]["dependencies"]  # la règle de capacité attend le champ cumulé
    assert {"TASK-004", "TASK-005"} <= set(ts["TASK-031"]["dependencies"])  # le rappel attend ses champs
    assert ts["TASK-007"]["dependencies"] == ["TASK-054"]  # rien de nommé : au moins l'org vérifiée
    assert not mp.cycle({i: t["dependencies"] for i, t in ts.items()})


def test_jamais_d_attente_d_une_phase_livree_plus_tard(wbs):
    wd.completer(wbs)
    assert "Atelier_Instructor_Access" in str(_t(wbs)["TASK-024"]["prerequisites"])
    assert "TASK-010" not in _t(wbs)["TASK-024"]["dependencies"]  # flow en phase 4, droits en phase 5


def test_une_seconde_passe_n_ajoute_rien(wbs):
    wd.completer(wbs)
    avant = copy.deepcopy(wbs)
    assert wd.completer(wbs) == 0 and wbs == avant


# ── Données réelles après la mise en production ─────────────────────────────────────────────────────
def test_le_chargement_attendu_par_la_recette_devient_un_essai(wbs):
    mp.completer(wbs)
    ts = _t(wbs)
    promotion = next(i for i, t in ts.items() if mp.est_mise_en_production(t))
    assert ts["TASK-017"]["name"].startswith("Essai sur données fictives, avant la recette : charger les foyers")
    reel = [t for t in ts.values() if "données réelles" in t["name"]]
    assert len(reel) == 1 and reel[0]["dependencies"] == [promotion] and reel[0]["assigned_agent"] == "Aisha"
    assert reel[0]["id"] != promotion and "TASK-075" in mp.ancetres(list(ts.values()), [reel[0]["id"]])
    assert not mp.cycle({i: t["dependencies"] for i, t in ts.items()})
    mp.completer(wbs)
    assert len([t for t in _t(wbs).values() if "données réelles" in t["name"]]) == 1
    assert _t(wbs)["TASK-017"]["name"].count("Essai sur") == 1


def _petit(nom, attendue=True):
    return {"phases": [{"id": "P1", "tasks": [
        {"id": "TASK-001", "name": "Créer l'objet", "task_type": "dev_data_model", "assigned_agent": "Raj", "dependencies": []},
        {"id": "TASK-002", "name": nom, "task_type": "dev_data_model", "assigned_agent": "Aisha", "dependencies": ["TASK-001"]},
        {"id": "TASK-003", "name": "Recette", "task_type": "test_uat", "assigned_agent": "Elena", "dependencies": ["TASK-002"] if attendue else []}]}]}


@pytest.mark.parametrize("nom", ["Préparer les fichiers CSV à charger", "Essai de chargement sur dix lignes", "Analyser le tableur"])
def test_preparer_ou_essayer_n_est_pas_charger(nom):
    w = mp.completer(_petit(nom))
    assert _t(w)["TASK-002"]["name"] == nom and not [t for t in _t(w).values() if "données réelles" in t["name"]]


def test_un_chargement_que_la_recette_n_attend_pas_passe_apres_la_production():
    w = mp.completer(_petit("Charger les clients", attendue=False))
    ts = _t(w)
    assert ts["TASK-002"]["name"] == "Charger les clients" and "TASK-004" in ts["TASK-002"]["dependencies"] and len(ts) == 4


# ── Inventaire de déploiement ───────────────────────────────────────────────────────────────────────
def test_les_sept_regles_sont_dans_l_inventaire(wbs):
    inv = json.loads((FIX / "inventaire_jordan.json").read_text(encoding="utf-8"))
    avant = copy.deepcopy(inv)
    neuf = ide.completer(inv, {"automation_design": {"flows": [{"api_name": "Enroll_Participant"}]}}, wbs)
    regles = next(x for x in neuf if x["component_type"] == "ValidationRule")["components"]
    assert len([r for r in regles if r.startswith("Enrollment__c.")]) == 7 and len(set(regles)) == len(regles) == 14
    assert inv == avant and len(neuf) == len(inv)  # rien d'autre ne bouge : le flow y était déjà


def test_un_type_absent_gagne_sa_ligne_et_un_inventaire_vide_reste_vide():
    c = {"ui_components": {"lwc_components": [{"name": "maFeuille"}]}, "security_model": {"permission_sets": [{"name": "Droit lisible"}]}}
    neuf = ide.completer([{"component_type": "Flow", "components": ["A"], "deploy_order": 1}], c, {})
    assert [x["component_type"] for x in neuf] == ["Flow", "LightningComponentBundle"]  # un libellé n'est pas un nom d'API
    assert ide.completer([], c, {}) == []


# ── Org qui n'est pas une production ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("org, cas", [({"edition": "Developer Edition"}, "developer"), ({"edition": "Enterprise Edition", "sandbox": True}, "sandbox"),
                                      ({"edition": "Enterprise Edition", "sandbox": False}, None), ({}, None), (None, None)])
def test_org_hors_production(org, cas):
    assert io.hors_production(org) == cas and bool(io.avertissement(org)) == bool(cas)


def test_marcus_connait_l_edition_et_la_limite():
    inv = {"objets": [], "non_lu": {}}
    t = io.section_conception({"inventaire": inv, "organization": {"edition": "Developer Edition", "sandbox": False}})
    assert "Edition: Developer Edition" in t and "never present this org as the client's production" in t and "EXISTING ORG" not in t
    entreprise = io.section_conception({"inventaire": inv, "organization": {"edition": "Enterprise Edition", "sandbox": False}})
    assert "Enterprise Edition" in entreprise and "never present" not in entreprise
    assert io.section_conception({"organization": {"edition": "Enterprise"}}) == ""  # sans lecture, l'édition vient du modèle


class _Rep:
    def __init__(self, corps, code=200):
        self.corps, self.code = corps, code

    def json(self):
        return self.corps

    def raise_for_status(self):
        if self.code != 200:
            raise RuntimeError("refus")


class _Client:
    def __init__(self, code=200, edition="Developer Edition"):
        self.code, self.edition = code, edition

    async def get(self, url, **k):
        if url.endswith("/data/"):
            return _Rep([{"version": "9.0"}, {"version": "68.0"}])
        assert "/v68.0/query/" in url
        return _Rep({"records": [{"OrganizationType": self.edition, "IsSandbox": False}]}, self.code)


def test_le_test_de_connexion_avertit_sans_jamais_echouer():
    from app.api.routes.projects import _avertir_sur_l_org as f
    assert "Developer Edition" in asyncio.run(f(_Client(), "https://x", "j", "fr"))
    assert asyncio.run(f(_Client(edition="Enterprise Edition"), "https://x", "j", "fr")) == ""
    assert asyncio.run(f(_Client(code=403), "https://x", "j", "fr")) == ""


# ── Document ────────────────────────────────────────────────────────────────────────────────────────
def _rendu(partiel, **ctx):
    from jinja2 import FileSystemLoader
    import build_sds as b
    capture = {}

    class Env(b.Environment):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            capture["env"] = self
    vrai, b.Environment = b.Environment, Env
    ctx_vrai, b.build_render_context = b.build_render_context, lambda *a, **k: (_ for _ in ()).throw(StopIteration())
    try:
        b.build_sds(0)
    except StopIteration:
        pass
    finally:
        b.Environment, b.build_render_context = vrai, ctx_vrai
    env = capture["env"]  # l'environnement réel du document, avec ses réglages
    b.installer_i18n(env, "fr")
    assert isinstance(env.loader, FileSystemLoader)
    return env.get_template(f"partials/{partiel}").render(**ctx)


def test_none_n_est_plus_jamais_ecrit():
    h = _rendu("test_strategy.html.j2", qa={"behaviours_not_in_design": [{"uc_id": "UC-1", "behaviour": "Trier", "acceptance_criteria_ref": None, "reason": None}]})
    assert "None" not in h and "<td>—</td>" in h and "Trier" in h


def _couverture(**k):
    return _rendu("coverage_report.html.j2", coverage={"score": 97.3, "verdict": k.pop("verdict", "APPROVED"), "by_category": {}, "critical_gaps": []}, qa={}, **k)


def test_la_couverture_ne_se_lit_plus_comme_un_accord():
    q = [{"sujet": "S", "question": "Q", "hypothese": "H"}]
    h = _couverture(incoherences=[], a_confirmer=q)
    assert "APPROUVÉ" not in h and "COUVERTURE SUFFISANTE" in h and "1 point(s) encore à trancher" in h and "(1)</em>" in h
    propre = _couverture(incoherences=[], a_confirmer=[])
    assert "encore à trancher" not in propre and "(0)</em>" in propre
    assert "RÉVISION MINEURE" in _couverture(verdict="NEEDS_MINOR_REVISION", incoherences=[], a_confirmer=[])


def test_la_section_5_avertit():
    base = {"greenfield": False, "existant": False, "organization": {}, "standard_objects": [], "cible": {}, "inventaire": {}}
    assert "À trancher avant la construction" in _rendu("as_is_analysis.html.j2", as_is={**base, "avertissement": "Developer"})
    assert "À trancher" not in _rendu("as_is_analysis.html.j2", as_is={**base, "avertissement": None})
