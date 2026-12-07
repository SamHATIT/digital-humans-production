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
from tests.test_f1_1a_wbs_decoupe import _entree, _noms_demandes, architecte, donnees  # noqa: F401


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
        _t("S1", "setup_environment", "Jordan"),
        _t("S2", "setup_repository", "Jordan"),
        _t("P1", "deploy_prepare", "Jordan"),
        _t("E1", "deploy_execute", "Jordan", deps=["D1"]),
        _t("V1", "deploy_validate", "Jordan", deps=["E1"]),
        _t("E2", "deploy_execute", "Jordan", target_build_phase=2),
        _t("V2", "deploy_validate", "Jordan", target_build_phase="business_logic"),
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
    manque = wp.controle_transverse(_complet("E2", "V2"), CONCEPTION)
    assert manque == {"deploiement": ["2:business_logic (deploy_execute, deploy_validate)"]}


def test_regle_deploiement_un_deploiement_non_lie_ne_suffit_pas():
    # Contrôle négatif : un deploy_execute / deploy_validate sans phase cible ni dépendance
    # vers le développement de la phase 2 ne la couvre pas.
    wbs = _complet("E2", "V2", extra=[_t("E9", "deploy_execute", "Jordan"),
                                     _t("V9", "deploy_validate", "Jordan", deps=["E9"])])
    assert "deploiement" in wp.controle_transverse(wbs, CONCEPTION)


def test_regle_deploiement_validation_exigee():
    manque = wp.controle_transverse(_complet("V1"), CONCEPTION)
    assert manque == {"deploiement": ["1:data_model (deploy_validate)"]}


def test_regle_deploiement_ne_vise_que_les_phases_avec_developpement():
    # Aucune tâche de phase 3 (LWC) : aucun déploiement de phase 3 exigé ; les tâches Elena,
    # Jordan et Lucas ne créent pas de phase à déployer.
    att = wp.attendus_transverse(_complet(), CONCEPTION)
    assert att["deploiement"] == ["1:data_model", "2:business_logic"]


@pytest.mark.parametrize("retire,attendu", [("S1", ["setup_environment"]), ("S2", ["setup_repository"]),
                                            ("P1", ["deploy_prepare"])])
def test_regle_socle(retire, attendu):
    assert wp.controle_transverse(_complet(retire), CONCEPTION) == {"socle": attendu}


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

    def __init__(self, oublier=(), oublier_au_complement=False, tronquer_au=None):
        self.prompts, self.oublier, self.oublier_c = [], set(oublier), oublier_au_complement
        self.tronquer_au = tronquer_au

    def __call__(self, prompt, system_prompt="", max_tokens=0, temperature=0, execution_id=0, tache=None):
        self.prompts.append(prompt)
        if self.tronquer_au == len(self.prompts):
            troncature.signaler({"agent_type": "architect", "max_tokens": max_tokens,
                                 "stop_reason": "max_tokens", "model": "faux"})
        bloc = prompt.split(wd.MARQUEUR_ELEMENTS, 1)[1].split(wd.MARQUEUR_FIN, 1)[0]
        complement = wp.MARQUEUR_COMPLEMENT_TRANSVERSE in prompt
        if complement:
            ts = self._complement(bloc)
        elif wp.MARQUEUR_PASSE in prompt:
            ts = self._passe(prompt, bloc)
        else:
            ts = [_t("L-000", "dev_data_model", "Raj", "Objet du lot")]
            for i, (nom, lib) in enumerate(re.findall(r"- `([^`]+)` \(([^)]+)\)", bloc), 1):
                type_, agent = _TYPE_ELEMENT.get(lib, ("config_apps", "Raj"))
                ts.append(_t(f"L-{i:03d}", type_, agent, f"Construire {nom}"))
        if not (complement and not self.oublier_c):
            ts = [t for t in ts if t["task_type"] not in self.oublier]
        return json.dumps({"phases": [{"id": "PHASE-01", "name": "x", "tasks": ts}]}), 100, 50, "faux", "faux", 0.0

    def _passe(self, prompt, bloc):
        dest = re.search(re.escape(wp.MARQUEUR_PASSE) + r" \d+/\d+: (\w+)", prompt).group(1)
        if dest == "Jordan":
            ts = [_t("J-1", "setup_environment", dest), _t("J-2", "setup_repository", dest),
                  _t("J-3", "deploy_prepare", dest)]
            for k, (num, ids) in enumerate(re.findall(r"- `(\d+):\w+ — tasks ([^`]+)`", bloc)):
                ts += [_t(f"J-E{k}", "deploy_execute", dest, deps=[ids.split(", ")[0]], target_build_phase=int(num)),
                       _t(f"J-V{k}", "deploy_validate", dest, deps=[f"J-E{k}"])]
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
    faux = FauxLLMPasses(oublier={"doc_user", "setup_repository"})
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


def test_marcus_passe_tronquee_arrete_le_wbs(architecte, donnees, monkeypatch):
    n_lots, _ = _passes_attendues(donnees)
    faux = FauxLLMPasses(tronquer_au=n_lots + 2)
    with troncature.registre() as reg:
        res = _lancer(architecte, donnees, faux, monkeypatch)
    assert not res["success"] and "SortieTronqueeError" in res["error"]
    assert len(faux.prompts) == n_lots + 2, "aucune passe appelée après une troncature"
    assert len(reg) == 1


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
