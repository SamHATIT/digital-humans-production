"""Mission WBS (07/12/2026) — passes par destinataire dans le WBS par lots.

Constat (rejeu G2 de l'exécution 196) : tout le transverse tenait dans un seul lot, non
contrôlé — Elena 5 `test_unit` pour 15 classes/triggers Apex, Jordan 1 seul environnement et
pas de dépôt, Lucas 4, Aisha 2. Ces tests portent :
- chaque règle du contrôle transverse (§1.3), avec son contrôle négatif ;
- la fusion des passes (numérotation, dépendances vers les ids globaux, pas de doublon) ;
- le plan des passes (ordre du BUILD, Elena découpée) ;
- la boucle de Marcus : lots + passes, MARQUEUR_CACHE, un seul complément, arrêt nommé,
  troncature.
"""
import json
import re

import pytest

from app.services import troncature
from app.services import wbs_decoupe as wd
from app.services import wbs_par_destinataire as wp
from tests.test_f1_1a_wbs_decoupe import _agent_ecart, _ecarts_demandes, _entree, _noms_demandes, architecte, donnees  # noqa: F401


# ── Outils ──────────────────────────────────────────────────────────────────

def _t(id_, type_, agent, name="", deps=(), **kw):
    return {"id": id_, "task_type": type_, "assigned_agent": agent, "name": name or f"{type_} {id_}",
            "dependencies": list(deps), **kw}


def _wbs(*taches):
    return {"phases": [{"id": "PHASE-01", "name": "p", "tasks": list(taches)}]}


CONCEPTION = {"automation_design": {"apex_classes": [{"name": "OrderService"}, {"name": "OrderServiceTest"}],
                                    "apex_triggers": [{"name": "OrderTrigger"}]}}


def _complet(*retirer, extra=()):
    """WBS minimal qui satisfait toutes les règles pour CONCEPTION ; `retirer` ôte des ids."""
    ts = [
        _t("D1", "dev_data_model", "Raj", "Créer Order__c"),
        _t("D2", "dev_apex", "Diego", "Coder OrderService et OrderServiceTest"),
        _t("D3", "dev_apex", "Diego", "Coder OrderTrigger"),
        _t("U1", "test_unit", "Elena", "Tester OrderService"),
        _t("U2", "test_unit", "Elena", "Tester OrderServiceTest"),
        _t("U3", "test_unit", "Elena", "Tester OrderTrigger"),
        _t("S1", "setup_environment", "Jordan", "Vérifier la connexion de l'org cible"),
        _t("E1", "deploy_execute", "Jordan", "Déployer data_model", deps=["D1"]),
        _t("E2", "deploy_execute", "Jordan", "Déployer business_logic", target_build_phase=2),
        _t("O1", "doc_technical", "Lucas"),
        _t("O2", "doc_user", "Lucas"),
        _t("O3", "doc_training", "Lucas"),
    ]
    return _wbs(*[t for t in ts if t["id"] not in retirer], *extra)


# ── Contrôle transverse : chaque règle, avec son contrôle négatif ───────────

def test_wbs_complet_passe_le_controle():
    assert wp.controle_transverse(_complet(), CONCEPTION) == {}


def test_regle_test_unit_par_classe_et_trigger():
    assert wp.controle_transverse(_complet("U3"), CONCEPTION) == {"test_unit": ["OrderTrigger"]}


def test_regle_test_unit_ne_compte_que_les_taches_test_unit():
    # Contrôle négatif : OrderTrigger est nommé par une tâche dev_apex (D3) et par un test
    # d'intégration ; sans test_unit qui le nomme, il manque.
    wbs = _complet("U3", extra=[_t("I1", "test_integration", "Elena", "Tester OrderTrigger")])
    assert wp.controle_transverse(wbs, CONCEPTION)["test_unit"] == ["OrderTrigger"]


def test_regle_test_unit_en_mot_entier():
    # « OrderServiceTest » ne couvre pas « OrderService ».
    wbs = _complet("U1")
    assert wp.controle_transverse(wbs, CONCEPTION)["test_unit"] == ["OrderService"]


def test_regle_deploiement_par_phase_du_build():
    manque = wp.controle_transverse(_complet("E2"), CONCEPTION)
    assert manque == {"deploiement": ["2:business_logic"]}


def test_regle_deploiement_un_deploiement_non_lie_ne_suffit_pas():
    # Contrôle négatif : un deploy_execute / deploy_validate sans phase cible ni dépendance
    # vers le développement de la phase 2 ne la couvre pas.
    wbs = _complet("E2", extra=[_t("E9", "deploy_execute", "Jordan")])
    assert "deploiement" in wp.controle_transverse(wbs, CONCEPTION)


def test_complement_jordan_plus_de_trio_ni_de_depot_exiges():
    """Décision de Sam (07/12) : Jordan vérifie la connexion de l'org et déploie phase par phase.
    Contrôle négatif : ni deploy_prepare, ni deploy_validate, ni setup_repository ne sont exigés."""
    types = {t["task_type"] for t in wp.taches(_complet())}
    assert not types & {"deploy_prepare", "deploy_validate", "setup_repository"}
    assert wp.controle_transverse(_complet(), CONCEPTION) == {}


def test_regle_deploiement_ne_vise_que_les_phases_avec_developpement():
    # Aucune tâche de phase 3 (LWC) : aucun déploiement de phase 3 exigé ; les tâches Elena,
    # Jordan et Lucas ne créent pas de phase à déployer.
    att = wp.attendus_transverse(_complet(), CONCEPTION)
    assert att["deploiement"] == ["1:data_model", "2:business_logic"]


def test_regle_connexion_de_l_org():
    assert wp.controle_transverse(_complet("S1"), CONCEPTION) == {"socle": ["setup_environment"]}


def test_regle_plafond_jordan():
    # 2 phases du BUILD avec développement → plafond 1 + 2 + 1 = 4 tâches Jordan.
    assert wp.plafond_jordan(_complet()) == 4
    une = [_t("X1", "setup_environment", "Jordan", "Vérifier l'accès au dépôt")]
    assert wp.controle_transverse(_complet(extra=une), CONCEPTION) == {}
    deux = une + [_t("X2", "deploy_execute", "Jordan", "CI/CD inventée")]
    manque = wp.controle_transverse(_complet(extra=deux), CONCEPTION)
    assert list(manque) == ["plafond_jordan"] and "5" in manque["plafond_jordan"][0]


def test_plafond_ne_vise_que_jordan():
    # Contrôle négatif : beaucoup de tâches Elena ou Lucas ne déclenchent rien.
    extra = [_t(f"I{i}", "test_integration", "Elena") for i in range(20)]
    assert wp.controle_transverse(_complet(extra=extra), CONCEPTION) == {}


@pytest.mark.parametrize("retire", ["O1", "O2", "O3"])
def test_regle_documentation(retire):
    type_ = {"O1": "doc_technical", "O2": "doc_user", "O3": "doc_training"}[retire]
    assert wp.controle_transverse(_complet(retire), CONCEPTION) == {"documentation": [type_]}


def test_regle_reprise_de_donnees():
    avec_reprise = dict(CONCEPTION, data_migration_strategy={"objects": ["Account"]})
    assert "reprise_donnees" in wp.controle_transverse(_complet(), avec_reprise)
    wbs = _complet(extra=[_t("A1", "data_load", "Aisha", "Charger Account")])
    assert wp.controle_transverse(wbs, avec_reprise) == {}


def test_regle_reprise_non_exigee_sans_section():
    # Contrôle négatif : une mention en passant dans un texte n'est pas une reprise décrite.
    mention = dict(CONCEPTION, risks=[{"risk": "contournement réservé à la reprise de données"}])
    assert not wp.reprise_decrite(mention)
    assert not wp.reprise_decrite(dict(CONCEPTION, data_migration={}))
    assert wp.controle_transverse(_complet(), mention) == {}


def test_reprise_non_decrite_dans_la_conception_196(donnees):
    """Mesure : la conception 1222 n'a pas de section de reprise (deux mentions en passant)."""
    assert not wp.reprise_decrite(donnees["conception"])


# ── Fusion des passes ──────────────────────────────────────────────────────

def _partie(prefixe, taches):
    return {"phases": [{"id": "PHASE-01", "name": prefixe, "tasks": taches}]}


def test_fusion_dependances_vers_ids_globaux():
    lots = [_partie("L1", [_t("L1-001", "dev_apex", "Diego"), _t("L1-002", "dev_apex", "Diego")]),
            _partie("L2", [_t("L2-001", "dev_flow", "Raj")])]
    passe = _partie("JOR", [_t("JOR-001", "deploy_execute", "Jordan", deps=["TASK-002", "TASK-003"]),
                            _t("JOR-002", "deploy_validate", "Jordan", deps=["JOR-001", "TASK-099", "TASK-005"])])
    wbs = wd.assembler(lots + [passe], globales_depuis=2)
    ts = wp.taches(wbs)
    assert [t["id"] for t in ts] == [f"TASK-{i:03d}" for i in range(1, 6)], "numérotation globale"
    assert ts[3]["dependencies"] == ["TASK-002", "TASK-003"], "les ids globaux des lots sont gardés"
    assert ts[4]["dependencies"] == ["TASK-004"], "l'id local est renuméroté"
    # TASK-099 n'existe pas ; TASK-005 est la tâche elle-même (pas une partie précédente).
    assert ts[4]["prerequisites"] == ["TASK-099", "TASK-005"]
    toutes = {t["id"] for t in ts}
    assert all(d in toutes for t in ts for d in t["dependencies"]), "aucune dépendance pendante"


def test_fusion_les_lots_ne_citent_pas_d_ids_globaux():
    # Contrôle négatif : avant `globales_depuis`, un TASK-NNN étranger reste un prérequis
    # (comportement F1 inchangé pour les lots).
    lots = [_partie("L1", [_t("L1-001", "dev_apex", "Diego")]),
            _partie("L2", [_t("L2-001", "dev_flow", "Raj", deps=["TASK-001"])])]
    ts = wp.taches(wd.assembler(lots, globales_depuis=2))
    assert ts[1]["dependencies"] == [] and ts[1]["prerequisites"] == ["TASK-001"]
    ts = wp.taches(wd.assembler(lots))
    assert ts[1]["dependencies"] == []


def test_fusion_id_local_prioritaire_et_ids_stables():
    lots = [_partie("L1", [_t("L1-001", "dev_apex", "Diego")])]
    passe = _partie("X", [_t("TASK-001", "test_unit", "Elena"), _t("X-2", "test_unit", "Elena", deps=["TASK-001"])])
    avant = wp.taches(wd.assembler(lots, globales_depuis=1))
    apres = wp.taches(wd.assembler(lots + [passe], globales_depuis=1))
    assert [t["id"] for t in apres[:1]] == [t["id"] for t in avant], "ajouter une partie ne renumérote pas"
    assert apres[2]["dependencies"] == ["TASK-002"], "l'id local de la passe l'emporte"


# ── Plan des passes ────────────────────────────────────────────────────────

def test_plan_des_passes_196(donnees):
    inv = wd.inventaire(donnees["conception"])
    wbs_lots = _wbs(_t("TASK-001", "dev_data_model", "Raj"), _t("TASK-002", "dev_apex", "Diego"),
                    _t("TASK-003", "dev_lwc", "Zara"))
    plan = wp.plan_passes(donnees["conception"], wbs_lots)
    assert [p["destinataire"] for p in plan] == ["Jordan", "Aisha", "Elena", "Elena", "Elena", "Lucas", "Marcus"]
    unitaires = [p for p in plan if p["types"] == ["test_unit"]]
    assert len(unitaires) == 2 and all(len(p["elements"]) <= wd.MAX_ELEMENTS_PAR_LOT for p in unitaires)
    noms = [n for p in unitaires for _, n in p["elements"]]
    assert sorted(noms) == sorted(inv["apex"]) and len(noms) == len(set(noms)) == 15
    jordan = plan[0]["elements"]
    assert [n.split(" ")[0] for _, n in jordan] == ["1:data_model", "2:business_logic", "3:ui_components"]
    assert "TASK-002" in jordan[1][1]
    assert len({p["prefixe"] for p in plan}) == len(plan), "préfixes distincts"


def test_separer_transverse(donnees):
    lots = wd.decouper(donnees["conception"], donnees["gap"]["gaps"])
    conception, transverse = wp.separer_transverse(lots)
    assert transverse["groupe"] == "transverse" and len(conception) == len(lots) - 1
    assert sum(len(l["gaps"]) for l in conception) + len(transverse["gaps"]) == len(donnees["gap"]["gaps"])


# ── Boucle de Marcus : lots + passes ───────────────────────────────────────

_TYPE_ELEMENT = {"flow": ("dev_flow", "Raj"), "Apex class/trigger": ("dev_apex", "Diego"),
                 "LWC": ("dev_lwc", "Zara")}


class FauxLLMPasses:
    """Faux modèle qui répond comme il faut à chaque lot et à chaque passe, sauf les types de
    `oublier` (et, si `oublier_au_complement`, aussi au complément transverse)."""

    def __init__(self, oublier=(), oublier_au_complement=False, tronquer_au=None, jordan_en_trop=(),
                 jordan_dans_lot=()):
        self.prompts, self.oublier, self.oublier_c = [], set(oublier), oublier_au_complement
        self.tronquer_au = tronquer_au
        self.max_tokens = []
        self.jordan_en_trop = list(jordan_en_trop)    # tâches en trop, par appel de la passe Jordan
        self.jordan_dans_lot = set(jordan_dans_lot)   # rangs d'appel où un lot rend une tâche Jordan

    def __call__(self, prompt, system_prompt="", max_tokens=0, temperature=0, execution_id=0, tache=None):
        self.prompts.append(prompt)
        coupes = self.tronquer_au if isinstance(self.tronquer_au, (set, list, tuple)) else {self.tronquer_au}
        self.max_tokens.append(max_tokens)
        if len(self.prompts) in coupes:
            troncature.signaler({"agent_type": "architect", "max_tokens": max_tokens,
                                 "stop_reason": "max_tokens", "model": "faux"})
        bloc = prompt.split(wd.MARQUEUR_ELEMENTS, 1)[1].split(wd.MARQUEUR_FIN, 1)[0]
        complement = wp.MARQUEUR_COMPLEMENT_TRANSVERSE in prompt
        if complement:
            ts = self._complement(bloc)
        elif wp.MARQUEUR_PASSE in prompt:
            ts = self._passe(prompt, bloc)
            siens = re.search(r"^- Gaps assigned to \w+: ([^\n]+?)\. Put", prompt, re.M)
            if siens and ts:
                ts[0]["gap_refs"] = siens.group(1).split(", ")
        else:
            ts = [_t("L-000", "dev_data_model", "Raj", "Objet du lot")]
            if len(self.prompts) in self.jordan_dans_lot:
                ts.append(_t("L-D", "deploy_execute", "Jordan", "Déployer le lot"))
            ts += [_t(f"L-G{i}", "config_apps", _agent_ecart(prompt, g), f"Traiter {g}", gap_refs=[g])
                   for i, g in enumerate(_ecarts_demandes(prompt))]   # essai 205
            for i, (nom, lib) in enumerate(re.findall(r"- `([^`]+)` \(([^)]+)\)", bloc), 1):
                type_, agent = _TYPE_ELEMENT.get(lib, ("config_apps", "Raj"))
                ts.append(_t(f"L-{i:03d}", type_, agent, f"Construire {nom}"))
        if not (complement and not self.oublier_c):
            ts = [t for t in ts if t["task_type"] not in self.oublier]
        return json.dumps({"phases": [{"id": "PHASE-01", "name": "x", "tasks": ts}]}), 100, 50, "faux", "faux", 0.0

    def _passe(self, prompt, bloc):
        dest = re.search(re.escape(wp.MARQUEUR_PASSE) + r" \d+/\d+: (\w+)", prompt).group(1)
        if dest == "Jordan":
            ts = [_t("J-1", "setup_environment", dest, "Vérifier la connexion de l'org")]
            for k, (num, ids) in enumerate(re.findall(r"- `(\d+):\w+ — tasks ([^`]+)`", bloc)):
                ts.append(_t(f"J-E{k}", "deploy_execute", dest, deps=[ids.split(", ")[0]], target_build_phase=int(num)))
            n_trop = self.jordan_en_trop.pop(0) if self.jordan_en_trop else 0
            ts += [_t(f"J-X{i}", "deploy_validate", dest) for i in range(n_trop)]
            return ts
        if dest == "Elena":
            noms = _noms_demandes(prompt)
            if noms:
                return [_t(f"E-{i}", "test_unit", dest, f"Tester {n}") for i, n in enumerate(noms)]
            return [_t("E-I", "test_integration", dest)]
        if dest == "Lucas":
            return [_t(f"O-{k}", k, dest) for k in wp.TYPES_DOC]
        return [_t("X-1", "doc_technical" if dest == "Marcus" else "data_load", dest)]

    def _complement(self, bloc):
        ts = [_t(f"C-{k}", k, "Lucas") for k in wp.TYPES_DOC if k in bloc]
        ts += [_t(f"C-G{i}", "config_apps", _agent_ecart(self.prompts[-1], g), gap_refs=[g])
               for i, g in enumerate(re.findall(r"\bGAP-[\d-]+\d", bloc))]
        ts += [_t(f"C-{k}", k, "Jordan") for k in ("setup_environment", "setup_repository", "deploy_prepare") if k in bloc]
        return ts


def _passes_attendues(donnees):
    lots, _ = wp.separer_transverse(wd.decouper(donnees["conception"], donnees["gap"]["gaps"]))
    return len(lots), 7  # Jordan, Aisha, Elena ×3 (15 Apex → 2 sous-passes + intégration), Lucas, Marcus


def _lancer(architecte, donnees, faux, monkeypatch):
    monkeypatch.setattr(architecte, "_call_llm", faux)
    return architecte.run({"mode": "wbs", "input_content": _entree(donnees), "execution_id": 196,
                           "project_id": 1})


def test_marcus_lots_puis_passes_complet(architecte, donnees, monkeypatch):
    faux = FauxLLMPasses()
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert res["success"], res.get("error")
    n_lots, n_passes = _passes_attendues(donnees)
    assert len(faux.prompts) == n_lots + n_passes, "aucun complément quand tout est couvert"
    assert not any("LOT" in p and "Cross-cutting" in p.split(wd.MARQUEUR_ELEMENTS)[0][-3000:]
                   for p in faux.prompts), "plus de lot transverse"
    passes = faux.prompts[n_lots:]
    from app.services.llm_router_service import MARQUEUR_CACHE
    assert all(MARQUEUR_CACHE in p and wp.MARQUEUR_PASSE in p.split(MARQUEUR_CACHE, 1)[1] for p in passes)
    assert len({p.split(MARQUEUR_CACHE, 1)[0] for p in passes}) == 1, "partie commune identique (cache)"
    md = res["metadata"]
    assert md["controle_transverse"]["manquants"] == {} and md["controle_completude"]["manquants"] == {}
    assert md["complements"] == 0 and md["appels"] == n_lots + n_passes
    assert [p["destinataire"] for p in md["passes"]] == ["Jordan", "Aisha", "Elena", "Elena", "Elena", "Lucas", "Marcus"]
    wbs = res["content"]
    ts = wp.taches(wbs)
    ids = [t["id"] for t in ts]
    assert ids == [f"TASK-{i:03d}" for i in range(1, len(ids) + 1)], "numérotation globale sans doublon"
    assert all(d in set(ids) for t in ts for d in t["dependencies"]), "dépendances vérifiées"
    assert wp.controle_transverse(wbs, donnees["conception"]) == {}
    # Elena : un test_unit par classe/trigger Apex
    assert len([t for t in ts if t["task_type"] == "test_unit"]) == 15
    # Jordan : les déploiements citent des tâches des lots par leur id global
    dep = [t for t in ts if t["task_type"] == "deploy_execute"]
    assert dep and all(t["dependencies"] for t in dep)
    assert set(wbs) >= {"phases", "milestones", "resource_allocation", "critical_path", "risks_and_mitigations"}


def test_marcus_un_manque_transverse_est_complete_par_un_appel(architecte, donnees, monkeypatch):
    faux = FauxLLMPasses(oublier={"doc_user", "setup_environment"})
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert res["success"], res.get("error")
    n_lots, n_passes = _passes_attendues(donnees)
    assert len(faux.prompts) == n_lots + n_passes + 1
    assert wp.MARQUEUR_COMPLEMENT_TRANSVERSE in faux.prompts[-1]
    assert res["metadata"]["controle_transverse"]["complement"] is True
    assert res["metadata"]["complements"] == 1


def test_marcus_transverse_encore_incomplet_arret_nomme(architecte, donnees, monkeypatch):
    faux = FauxLLMPasses(oublier={"doc_user"}, oublier_au_complement=True)
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert not res["success"]
    assert "WbsIncompletError" in res["error"] and "doc_user" in res["error"]
    n_lots, n_passes = _passes_attendues(donnees)
    assert len(faux.prompts) == n_lots + n_passes + 1, "un seul complément, jamais de repli silencieux"


def test_marcus_test_unit_manquant_nomme_dans_l_erreur(architecte, donnees, monkeypatch):
    faux = FauxLLMPasses(oublier={"test_unit"}, oublier_au_complement=True)
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert not res["success"] and "test_unit" in res["error"] and "EmailMessageTrigger" in res["error"]


def test_marcus_passe_tronquee_deux_fois_arrete_le_wbs(architecte, donnees, monkeypatch):
    n_lots, _ = _passes_attendues(donnees)
    faux = FauxLLMPasses(tronquer_au={n_lots + 2, n_lots + 3})
    with troncature.registre() as reg:
        res = _lancer(architecte, donnees, faux, monkeypatch)
    assert not res["success"] and "WbsIncompletError" in res["error"]
    assert "p2" in res["error"] and "coupée" in res["error"], "l'appel coupé est nommé"
    assert len(faux.prompts) == n_lots + 3, "aucune passe appelée après la seconde coupure"
    assert len(reg) == 2


def test_modes_morts_retires():
    from agents.roles.salesforce_solution_architect import SolutionArchitectAgent
    assert "wbs_squelette" not in SolutionArchitectAgent.VALID_MODES
    assert "wbs_lot" not in SolutionArchitectAgent.VALID_MODES


# ── Enveloppe asyncio de l'orchestrateur autour du WBS ─────────────────────

def test_enveloppe_du_wbs_couvre_la_chaine_d_appels(monkeypatch):
    """Mesuré le 07/12 : `_delai_enveloppe("architect", "wbs")` = 2 520 s (transport Bolt 2 400 +
    120) pour TOUT le WBS, alors que le WBS est une chaîne d'appels (9 lots + 7 passes sur 196,
    chacun borné par le transport). G2 tenait (1 818 s) ; avec les passes, le WBS serait coupé.
    L'enveloppe du WBS est donc celle du job (délai de la tâche « architecture » du profil)."""
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    from app.workers.job_timeout import delai_tache
    monkeypatch.setenv("DH_DEPLOYMENT_PROFILE", "cloud")
    monkeypatch.delenv("DH_JOB_TIMEOUT_ARCHITECTURE_SECONDS", raising=False)
    monkeypatch.delenv("DH_JOB_TIMEOUT_SECONDS", raising=False)
    import app.services.llm_router_service as lrs
    monkeypatch.setattr(lrs, "_router_instance", None, raising=False)
    assert delai_tache("architecture") == 7200
    assert PMOrchestratorServiceV2._delai_enveloppe("architect", "wbs") == 7200
    # Contrôle négatif : les autres modes de l'architecte et les autres agents ne changent pas.
    assert PMOrchestratorServiceV2._delai_enveloppe("architect", "design") == 1800
    assert PMOrchestratorServiceV2._delai_enveloppe("architect", "gap") == 1800
    assert PMOrchestratorServiceV2._delai_enveloppe("qa", "spec") == 1200


# ── Rejeu du 07/12 : la passe Jordan a réécrit tout le WBS (64 000 jetons) ──

def test_prompt_de_passe_annonce_un_mode_qui_remplace_la_mission(donnees):
    wbs_lots = _wbs(_t("TASK-001", "dev_data_model", "Raj"))
    passe = wp.plan_passes(donnees["conception"], wbs_lots)[0]
    bloc = wp.bloc_passe(1, 7, passe, [])
    assert "OVERRIDES THE MISSION" in bloc and "Do NOT produce a whole WBS" in bloc
    assert "never an id starting with TASK-" in bloc and '"JOR-001"' in bloc
    assert "NEVER REPRODUCE" in wp.bloc_commun(wbs_lots)


def test_cause_hors_passe():
    assert wp.cause_hors_passe(_wbs(_t("J1", "deploy_execute", "Jordan")), "Jordan") is None
    cause = wp.cause_hors_passe(_wbs(_t("J1", "deploy_execute", "Jordan"), _t("TASK-001", "dev_data_model", "Raj")),
                                "Jordan")
    assert cause and "Raj" in cause


class FauxLLMRecopie(FauxLLMPasses):
    """La passe numéro `recopier` (rang global d'appel) recopie une tâche existante (Raj)."""

    def __init__(self, recopier=(), **kw):
        super().__init__(**kw)
        self.recopier = set(recopier)

    def __call__(self, prompt, *a, **k):
        contenu, *reste = super().__call__(prompt, *a, **k)
        if len(self.prompts) in self.recopier:
            d = json.loads(contenu)
            d["phases"][0]["tasks"].append(_t("TASK-001", "dev_data_model", "Raj", "Objet recopié"))
            contenu = json.dumps(d)
        return (contenu, *reste)


def test_passe_qui_recopie_est_redemandee_une_fois(architecte, donnees, monkeypatch):
    n_lots, n_passes = _passes_attendues(donnees)
    faux = FauxLLMRecopie(recopier={n_lots + 1})
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert res["success"], res.get("error")
    assert len(faux.prompts) == n_lots + n_passes + 1
    assert "Raj" in faux.prompts[n_lots + 1] and "Jordan" in res["metadata"]["reprises"][0]["cause"]
    assert all(str(t.get("name")) != "Objet recopié" for t in wp.taches(res["content"]))


def test_passe_qui_recopie_deux_fois_arret_nomme(architecte, donnees, monkeypatch):
    n_lots, _ = _passes_attendues(donnees)
    faux = FauxLLMRecopie(recopier={n_lots + 1, n_lots + 2})
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert not res["success"] and "WbsIncompletError" in res["error"]
    assert len(faux.prompts) == n_lots + 2, "aucune passe après l'arrêt"


# ── Rejeu du 07/12 : les appels des passes n'étaient pas journalisés ───────

def test_modes_journalises_tiennent_dans_la_colonne(architecte, donnees, monkeypatch):
    """`llm_interactions.agent_mode` est un String(20). Rejeu 196 : « wbs_lot_passe_1_Jordan »
    (22) → StringDataRightTruncation, interaction perdue (dont la réponse tronquée d'Aisha)."""
    from app.models.llm_interaction import LLMInteraction
    largeur = LLMInteraction.__table__.c.agent_mode.type.length
    modes = []
    monkeypatch.setattr(architecte, "_log_interaction", lambda **k: modes.append(k["mode"]))
    n_lots, _ = _passes_attendues(donnees)
    # recopie à la 1re passe (→ reprise) et manque transverse (→ complément) : tous les noms passent
    faux = FauxLLMRecopie(recopier={n_lots + 1}, oublier={"doc_user"})
    faux_illisible_lot1 = faux.__call__

    def appel(prompt, *a, **k):
        if len(faux.prompts) == 0:
            faux.prompts.append(prompt)
            return "{ illisible", 1, 1, "faux", "faux", 0.0
        return faux_illisible_lot1(prompt, *a, **k)
    res = _lancer(architecte, donnees, appel, monkeypatch)
    assert res["success"], res.get("error")
    assert any(m.endswith("_r") for m in modes) and len(modes) == len(set(modes))
    trop_longs = [m for m in modes if len(m) > largeur]
    assert not trop_longs, trop_longs


# ── Complément Jordan (décision de Sam, 07/12) ──────────────────────────────

def test_consigne_jordan_reduite(donnees):
    wbs_lots = _wbs(_t("TASK-001", "dev_data_model", "Raj"), _t("TASK-002", "dev_apex", "Diego"))
    jordan = wp.plan_passes(donnees["conception"], wbs_lots)[0]
    assert jordan["types"] == ["setup_environment", "deploy_execute"]
    c = jordan["consigne"]
    assert "EXACTLY one setup_environment" in c and "EXACTLY one deploy_execute" in c and "3 tasks" in c
    assert "deploy_validate" not in c and "deploy_prepare" not in c and "setup_repository" not in c


def test_les_lots_ne_creent_pas_de_taches_jordan(donnees):
    lot = wd.decouper(donnees["conception"], donnees["gap"]["gaps"])[0]
    assert "Do NOT create any Jordan task" in wd.bloc_lot(1, 9, lot)
    assert wp.cause_jordan_dans_lot(_wbs(_t("L1", "dev_data_model", "Raj"))) is None
    assert "Jordan" in wp.cause_jordan_dans_lot(_wbs(_t("L1", "deploy_execute", "Jordan")))


def test_marcus_passe_jordan_au_dela_du_plafond_redemandee_une_fois(architecte, donnees, monkeypatch):
    n_lots, n_passes = _passes_attendues(donnees)
    faux = FauxLLMPasses(jordan_en_trop=[5, 0])
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert res["success"], res.get("error")
    assert len(faux.prompts) == n_lots + n_passes + 1
    rep = res["metadata"]["reprises"]
    assert rep[0]["lot"] == "p1" and "plafond" in rep[0]["cause"]
    ts = wp.taches(res["content"])
    assert len([t for t in ts if t["assigned_agent"] == "Jordan"]) <= wp.plafond_jordan(res["content"])


def test_marcus_passe_jordan_deux_fois_au_dela_arret_nomme(architecte, donnees, monkeypatch):
    n_lots, _ = _passes_attendues(donnees)
    faux = FauxLLMPasses(jordan_en_trop=[5, 5])
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert not res["success"] and "WbsIncompletError" in res["error"] and "plafond" in res["error"]
    assert len(faux.prompts) == n_lots + 2


def test_marcus_lot_avec_tache_jordan_nettoye_sans_rappel(architecte, donnees, monkeypatch):
    # Le faux injecte la tâche Jordan selon le RANG d'arrivée de l'appel, défini seulement en série
    # (même raison que test_lot_coupe_puis_reussi_une_reprise_comptee) : S10, 23/12/2026.
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "1")
    n_lots, n_passes = _passes_attendues(donnees)
    faux = FauxLLMPasses(jordan_dans_lot={2})
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert res["success"], res.get("error")
    # 29/12 (206) : la tâche double celle de la passe Jordan ; le code la retire, sans appel payant de plus.
    assert len(faux.prompts) == n_lots + n_passes and res["metadata"]["reprises"] == []
    assert res["metadata"]["taches_jordan_retirees"] == [{"lot": "2", "taches": ["Déployer le lot"]}]
    ts = wp.taches(res["content"])
    assert all(t["name"] != "Déployer le lot" for t in ts)


#: GAP-001-47 de la 206, tel que Marcus l'a écrit (extrait) : un déploiement, qui cite un flow.
_ECART_JORDAN_206 = {"id": "GAP-001-47", "category": "OTHER", "assigned_agent": "Jordan",
                     "gap_description": "Valider puis déployer le lot, activer les Flows et la planification de Send_Course_Reminders."}


def test_206_un_ecart_de_jordan_ne_va_jamais_a_un_lot_qui_refuse_jordan(donnees):
    """206 : le flow cité envoyait l'écart au lot des automatisations. Sa tâche y était exigée ET refusée : arrêt certain."""
    conception = {**donnees["conception"], "automation_design": {"flows": [{"name": "Send_Course_Reminders"}]}}
    raj = {**_ECART_JORDAN_206, "id": "GAP-001-25", "assigned_agent": "Raj"}
    nom = next(n for v in wd.inventaire(conception).values() for n in v)
    lots, transverse = wp.separer_transverse(wd.decouper(conception, [
        {**_ECART_JORDAN_206, "target_state": nom}, {**raj, "target_state": nom}]))
    assert [g["id"] for g in transverse["gaps"]] == ["GAP-001-47"]
    assert [g["id"] for l in lots for g in l["gaps"]] == ["GAP-001-25"]  # contrôle négatif : Raj garde le sien


def test_206_les_taches_de_jordan_sont_retirees_avec_leurs_dependances():
    p = _wbs(_t("L-1", "deploy_execute", "Jordan", "Déployer"), _t("L-2", "dev_flow", "Raj", deps=["L-1", "L-3"]), _t("L-3", "dev_flow", "Raj"))
    assert wp.retirer_jordan(p) == ["Déployer"]
    assert [(t["id"], t["dependencies"]) for t in wp.taches(p)] == [("L-2", ["L-3"]), ("L-3", [])]
    seul = _wbs(_t("L-1", "deploy_execute", "Jordan", "Déployer"))
    assert wp.retirer_jordan(seul) == [] and wp.cause_jordan_dans_lot(seul)  # rien d'autre : redemandé, comme avant


def test_206_le_complement_interdit_aussi_jordan(donnees):
    lot = wd.lot_complement(donnees["conception"], donnees["gap"]["gaps"], {}, donnees["gap"]["gaps"][:1])
    assert "Do NOT create any Jordan task" in wd.bloc_complement(lot)


def test_marcus_plafond_depasse_en_fin_arret_sans_complement(architecte, donnees, monkeypatch):
    """Un complément ne peut pas retirer de tâches : un plafond dépassé à la fin arrête le WBS
    sans appel inutile (ici, le complément transverse ajoute des tâches Jordan)."""
    from app.services import wbs_par_destinataire as module
    n_lots, n_passes = _passes_attendues(donnees)
    monkeypatch.setattr(module, "plafond_jordan", lambda wbs: 1)
    faux = FauxLLMPasses()
    monkeypatch.setattr(module, "cause_hors_passe", lambda partie, d, plafond=None: None)
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert not res["success"] and "plafond_jordan" in res["error"]
    assert len(faux.prompts) == n_lots + n_passes, "aucun complément pour un plafond dépassé"


# ── Complément reprise (décision de Sam, 07/12) : une reprise unique d'un appel coupé ──

def test_lot_coupe_puis_reussi_une_reprise_comptee(architecte, donnees, monkeypatch):
    # Le faux coupe l'appel selon son RANG d'arrivée (« le 2ᵉ appel ») : rang défini seulement en
    # série. Au plafond > 1, le 2ᵉ appel est n'importe quel lot et la reprise peut arriver après un
    # autre lot : test intermittent (mesuré le 09/12 : 1 échec sur 10 sur c615c38, 2 sur 10 après).
    # La logique vérifiée (reprise d'un lot) ne dépend pas du parallélisme ; l'arrêt en parallèle est
    # couvert par test_parallele_sds_boucles.py::test_wbs_lot_tronque_deux_fois_arrete_les_lots_en_attente.
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "1")
    n_lots, n_passes = _passes_attendues(donnees)
    faux = FauxLLMPasses(tronquer_au={2})
    with troncature.registre() as reg:
        res = _lancer(architecte, donnees, faux, monkeypatch)
    assert res["success"], res.get("error")
    assert len(faux.prompts) == n_lots + n_passes + 1
    assert faux.prompts[2] == faux.prompts[1], "la reprise rejoue la même entrée"
    rep = res["metadata"]["reprises"]
    assert len(rep) == 1 and rep[0]["lot"] == "2" and "coupée" in rep[0]["cause"]
    assert res["metadata"]["appels"] == n_lots + n_passes + 1
    assert reg == [], "coupure rattrapée : rien ne remonte à l'orchestrateur (pas d'arrêt F1.1)"


def test_passe_coupee_puis_reussie(architecte, donnees, monkeypatch):
    n_lots, n_passes = _passes_attendues(donnees)
    faux = FauxLLMPasses(tronquer_au={n_lots + 1})
    with troncature.registre() as reg:
        res = _lancer(architecte, donnees, faux, monkeypatch)
    assert res["success"], res.get("error")
    assert res["metadata"]["reprises"][0]["lot"] == "p1" and reg == []


def test_une_seule_reprise_par_appel_toutes_causes(architecte, donnees, monkeypatch):
    """Coupé puis illisible : la reprise unique est consommée, arrêt nommé."""
    # Le faux coupe l'appel selon son RANG d'arrivée (« le 2ᵉ appel ») : rang défini seulement en
    # série. Au plafond > 1, le 2ᵉ appel est n'importe quel lot et la reprise peut arriver après un
    # autre lot : test intermittent (mesuré le 09/12 : 1 échec sur 10 sur c615c38, 2 sur 10 après).
    # La logique vérifiée (reprise d'un lot) ne dépend pas du parallélisme ; l'arrêt en parallèle est
    # couvert par test_parallele_sds_boucles.py::test_wbs_lot_tronque_deux_fois_arrete_les_lots_en_attente.
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "1")
    n_lots, _ = _passes_attendues(donnees)
    faux = FauxLLMPasses(tronquer_au={2})
    orig = faux.__call__

    def appel(prompt, *a, **k):
        r = orig(prompt, *a, **k)
        return ("{ illisible", *r[1:]) if len(faux.prompts) == 3 else r
    res = _lancer(architecte, donnees, appel, monkeypatch)
    assert not res["success"] and "WbsIncompletError" in res["error"]
    assert len(faux.prompts) == 3


def test_plafond_de_sortie_lu_dans_la_config(architecte, donnees, monkeypatch):
    from app.services.llm_router_service import get_llm_router
    plafonds = get_llm_router().config["routage_par_tache"]["marcus/wbs"]["plafond_sortie"]
    # Décision de Sam (07/12, durable le 08/12) : WBS sur Sonnet 5.5, lot à 128 000 (accepté par l'API).
    assert plafonds == {"lot": 128000, "passe": 40000}
    n_lots, n_passes = _passes_attendues(donnees)
    faux = FauxLLMPasses()
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert res["success"], res.get("error")
    assert faux.max_tokens[:n_lots] == [128000] * n_lots
    assert faux.max_tokens[n_lots:] == [40000] * n_passes
    # la valeur suit la config, sans toucher au code
    monkeypatch.setitem(get_llm_router().config["routage_par_tache"]["marcus/wbs"]["plafond_sortie"], "passe", 12345)
    faux2 = FauxLLMPasses()
    assert _lancer(architecte, donnees, faux2, monkeypatch)["success"]
    assert set(faux2.max_tokens[n_lots:]) == {12345}


@pytest.mark.parametrize("valeur", [{"lot": 64000, "passe": "beaucoup"}, {"lot": 0, "passe": 40000},
                                    {"lot": 64000}, {"lot": 64000, "passe": 40000, "autre": 1}, 40000,
                                    {"lot": True, "passe": 40000}])
def test_plafond_illisible_refuse_au_demarrage(valeur):
    import copy
    from app.services.llm_router_service import LLMRouterService
    r = LLMRouterService(profile="cloud")
    r.config = copy.deepcopy(r.config)
    r.config["routage_par_tache"]["marcus/wbs"]["plafond_sortie"] = valeur
    with pytest.raises(ValueError, match=r"\.plafond_sortie : "):
        r._valider_routage_par_tache()


def test_plafond_valide_accepte_au_demarrage():
    """Contrôle positif : sans lui, le test précédent passerait pour une option simplement inconnue."""
    import copy
    from app.services.llm_router_service import LLMRouterService
    r = LLMRouterService(profile="cloud")
    r.config = copy.deepcopy(r.config)
    r.config["routage_par_tache"]["marcus/wbs"]["plafond_sortie"] = {"lot": 50000, "passe": 30000}
    r._valider_routage_par_tache()
    assert r.plafond_sortie("marcus/wbs", "passe") == 30000


def test_plafond_absent_refuse_a_l_appel(architecte, donnees, monkeypatch):
    """Contrôle négatif : sans plafond déclaré, le WBS ne devine pas une valeur (règle 6)."""
    from app.services.llm_router_service import get_llm_router
    regle = get_llm_router().config["routage_par_tache"]["marcus/wbs"]
    monkeypatch.delitem(regle, "plafond_sortie")
    faux = FauxLLMPasses()
    res = _lancer(architecte, donnees, faux, monkeypatch)
    assert not res["success"] and "plafond_sortie" in res["error"] and faux.prompts == []
