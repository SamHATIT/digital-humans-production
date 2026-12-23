"""S4 et S7 (23/12/2026) : un nom par objet, besoins nommés, nombre de cas choisi par le client."""
import copy
import json

import pytest

from agents.roles import salesforce_business_analyst as ba
from app.services import noms_cas_usage as ncu


def uc(ident, objet, **k):
    return {"id": ident, "parent_br": "BR-" + ident.split("-")[1], "sf_objects": [objet, "Case"],
            "sf_fields": [f"{objet}.Montant__c"], "main_flow": [f"1. Creer {objet} via {objet[:-1]}r.Id"],
            "sf_needs": [{"type": "CustomObject", "name": objet}, {"type": "CustomObject", "name": "Case"}], **k}


GROUPES = [{"keep": "Commercial_Gesture__c", "same": ["Geste_Commercial__c"]}]


# ── Registre ────────────────────────────────────────────────────────────────

def test_deux_lots_un_seul_nom_par_regroupement():
    ucs = [uc("UC-001-01", "Geste_Commercial__c"), uc("UC-003-01", "Commercial_Gesture__c")]
    r = ncu.RegistreNoms()
    assert r.observer(ucs) == ["Geste_Commercial__c", "Commercial_Gesture__c"]  # « geste » n'est pas au lexique
    r.reunir(GROUPES)
    a, b = map(r.appliquer, ucs)
    assert {o for u in (a, b) for o in ncu.objets_personnalises(u)} == {"Commercial_Gesture__c"}
    assert a["sf_fields"] == ["Commercial_Gesture__c.Montant__c"]
    assert a["main_flow"] == ["1. Creer Commercial_Gesture__c via Commercial_Gesture__r.Id"]
    assert "Geste_Commercial" not in json.dumps(a)
    assert r.renommes == {"Geste_Commercial__c": "Commercial_Gesture__c"}


def test_regroupement_suit_les_noms_deja_reunis():
    r = ncu.RegistreNoms()
    r.observer([uc("UC-1-01", "Vehicle__c"), uc("UC-2-01", "Vehicule__c"), uc("UC-3-01", "Automobile__c")])
    r.reunir([{"keep": "Automobile__c", "same": ["Vehicle__c"]}])
    assert r.nom("Vehicule__c") == r.nom("Vehicle__c") == "Automobile__c"
    assert r.renommes == {"Vehicule__c": "Automobile__c", "Vehicle__c": "Automobile__c"}


def test_un_seul_nom_sans_modele_quand_les_mots_se_traduisent():
    r = ncu.RegistreNoms()
    for x, y in (("Vehicle__c", "Vehicule__c"), ("Visit__c", "Visite__c"), ("Insurance_Claim__c", "Insurance_Claims__c")):
        assert r.nom(x) == x and r.nom(y) == x


@pytest.mark.parametrize("a,b", [
    ("Order_Item__c", "Order__c"), ("Order_Line_Item__c", "Order_Line__c"), ("Maintenance__c", "Maintenance_Plan__c"), ("Claim__c", "Insurance_Claim__c"),
    ("Discount_Grid__c", "Discount_Grid_Tier__c"), ("Sinistre__c", "Reclamation__c"),
    ("Alert__c", "Alert__mdt"), ("Contrat__c", "Contact__c"),
])
def test_objets_proches_restent_distincts(a, b):
    r = ncu.RegistreNoms()
    assert (r.nom(a), r.nom(b)) == (a, b)


def test_un_nom_commun_ne_reunit_pas_deux_objets_distincts():
    r = ncu.RegistreNoms()
    assert r.nom("Claim__c") == "Claim__c"
    assert r.nom("Sinistre__c") == "Claim__c"
    assert r.nom("Reclamation__c") == "Reclamation__c"


def test_objet_standard_et_champ_jamais_renommes():
    r = ncu.RegistreNoms()
    r.nom("Vehicle__c")
    u = {"id": "UC-1-01", "sf_objects": ["Case", "Account", "Vehicule__c"],
         "sf_fields": ["Case.Vehicule__c", "Vehicule__c.Vehicule__c"]}
    s = r.appliquer(u)
    assert s["sf_objects"] == ["Case", "Account", "Vehicle__c"]
    assert s["sf_fields"] == ["Case.Vehicule__c", "Vehicle__c.Vehicule__c"]


def test_groupes_du_modele_controles():
    noms = ["Rental_Contract__c", "Contrat_Location__c", "Contract__c", "Alerte__mdt"]
    with pytest.raises(ValueError):
        ncu.lire_groupes({"use_cases": []}, noms)
    assert ncu.lire_groupes({"groups": [
        {"keep": "Contrat__c", "same": ["Contract__c"]},   # nom jamais employé : pas d'objet nouveau
        {"keep": "Contract", "same": ["Contract__c"]},     # objet standard
        {"keep": "Rental_Contract__c", "same": ["Contrat_Location__c", "Contract", "Alerte__mdt", "Contrat_Loue__c"]},
        {"keep": "Contract__c", "same": ["Contrat_Location__c"]},   # déjà pris
    ]}, noms) == [{"keep": "Rental_Contract__c", "same": ["Contrat_Location__c"]}]


@pytest.mark.parametrize("a,b", [("Driver_Report__c", "Driver__c"), ("Discount_Grid__c", "Discount_Grid_Tier__c"),
                                 ("Maintenance__c", "Maintenance_Operation__c"),
                                 ("Maintenance_Operation__c", "Driver_Report__c")])
def test_groupe_refuse_quand_un_nom_precise_l_autre_ou_sans_mot_commun(a, b):
    """Réponses réelles de Bolt sur la 201 et la 203 (23/12/2026)."""
    assert ncu.lire_groupes({"groups": [{"keep": a, "same": [b]}]}, [a, b]) == []


def test_groupe_refuse_quand_un_meme_lot_distingue_les_deux():
    """204 : Bolt réunissait la réservation et le créneau, employés ensemble par le même lot."""
    ucs = [dict(uc("UC-001-01", "Reservation__c"), parent_br="BR-001"), dict(uc("UC-002-01", "Creneau__c"), parent_br="BR-002"),
           dict(uc("UC-009-01", "Visit_Reservation__c"), parent_br="BR-009"),
           dict(uc("UC-010-01", "Visite_Reservee__c"), parent_br="BR-010"), dict(uc("UC-011-01", "Visit_Slot__c"), parent_br="BR-009")]
    r = ncu.RegistreNoms(); noms = r.observer(ucs)
    d = ncu.noms_distincts(ucs, r, {"BR-001": 0, "BR-002": 0, "BR-009": 4, "BR-010": 4})
    assert frozenset(("Reservation__c", "Creneau__c")) in d and frozenset(("Creneau__c", "Visit_Slot__c")) not in d
    paires = [("Visit_Reservation__c", "Visite_Reservee__c")]
    for a, b in paires:
        rep = {"groups": [{"keep": a, "same": [b]}]}
        assert ncu.lire_groupes(rep, noms) == [{"keep": a, "same": [b]}]  # sans l'information du lot : accepté
        assert ncu.lire_groupes(rep, noms, d) == []


# ── Agent ───────────────────────────────────────────────────────────────────

@pytest.fixture
def agent(monkeypatch):
    a = ba.BusinessAnalystAgent()
    a.prompts, a.reponses = [], []
    monkeypatch.setattr(ba, "RAG_AVAILABLE", False)
    monkeypatch.setattr(ba, "LLM_LOGGER_AVAILABLE", False)

    def faux(prompt, system_prompt, execution_id=0):
        a.prompts.append(prompt)
        return json.dumps(a.reponses.pop(0)), 100, 50, "faux", "faux", 0.0
    monkeypatch.setattr(a, "_call_llm", faux)
    return a


BRS = [{"id": "BR-001", "title": "t", "description": "d"}, {"id": "BR-002", "title": "t", "description": "d"}]


def lancer(a, **k):
    return a.run({"mode": k.pop("mode", "generate_uc"), "input_content": json.dumps({"business_requirements": BRS, **k})})


def reponse(besoins):
    return {"results": [{"parent_br": "BR-001", "use_cases": [
        {"id": "UC-001-01", "title": "Router", "sf_objects": ["Case"], "sf_needs": besoins}]}]}


def test_besoin_sans_nom_est_redemande_une_fois(agent):
    agent.reponses = [reponse([{"type": "CustomObject", "name": "Case"}, {"type": "Flow", "name": ""}]),
                      {"names": [{"uc": "UC-001-01", "i": "1", "name": "Case_Routing"}]}]
    r = lancer(agent)
    assert r["success"] and len(agent.prompts) == 2
    assert r["content"]["use_cases"][0]["sf_needs"] == [
        {"type": "CustomObject", "name": "Case"}, {"type": "Flow", "name": "Case_Routing", "proposed": True}]
    assert r["metadata"]["besoins_sans_nom"] == 0
    assert r["metadata"]["tokens_used"] == 200


def test_besoins_nommes_pas_de_second_appel(agent):
    agent.reponses = [reponse([{"type": "Flow", "name": "Case_Routing"}])]
    assert lancer(agent)["metadata"]["besoins_sans_nom"] == 0 and len(agent.prompts) == 1


@pytest.mark.parametrize("nom", ["", "Flow", "nom avec espace"])
def test_nom_toujours_absent_est_signale_pas_invente(agent, nom):
    agent.reponses = [reponse([{"type": "Flow", "name": ""}]), {"names": [{"uc": "UC-001-01", "i": 0, "name": nom}]}]
    r = lancer(agent)
    assert r["metadata"]["besoins_sans_nom"] == 1 and len(agent.prompts) == 2
    assert not r["content"]["use_cases"][0]["sf_needs"][0]["name"]


def test_mode_noms_objets(agent):
    agent.reponses = [{"groups": GROUPES + [{"keep": "Invente__c", "same": ["Order__c"]}]}]
    noms = {"Geste_Commercial__c": ["Accorder un geste"], "Commercial_Gesture__c": ["Valider un geste"], "Order__c": ["x"]}
    r = agent.run({"mode": "noms_objets", "input_content": json.dumps({"noms": noms})})
    assert r["content"] == {"groups": GROUPES} and "Accorder un geste" in agent.prompts[0]


@pytest.mark.parametrize("n", [1, 2, 3])
@pytest.mark.parametrize("lot", [1, 2])
def test_maximum_choisi_transmis(agent, n, lot):
    agent.reponses = [reponse([])]
    entree = {"business_requirements": BRS} if lot == 2 else {"business_requirement": BRS[0]}
    r = agent.run({"input_content": json.dumps({**entree, "max_cas_par_exigence": n})})
    assert r["success"], r
    p = agent.prompts[0]
    assert f"AT MOST {n} USE CASE{'S' if n > 1 else ''} PER BR" in p
    assert "$" not in p and "1-5" not in p and "3-5" not in p


def test_sans_choix_le_defaut_est_deux(agent):
    agent.reponses = [reponse([])]
    lancer(agent)
    assert "AT MOST 2 USE CASES PER BR" in agent.prompts[0]


@pytest.mark.parametrize("n", [0, 4, "2", True, 2.0])
def test_maximum_hors_bornes_refuse(agent, n):
    r = lancer(agent, max_cas_par_exigence=n)
    assert not r["success"] and "refusé" in r["error"] and not agent.prompts


# ── Choix tracé ─────────────────────────────────────────────────────────────

def test_choix_lu_dans_la_derniere_validation():
    h = [{"gate": "after_br_extraction", "cas_par_exigence": 3}, {"gate": "after_architecture"}]
    assert ncu.cas_par_exigence_de(h) == 3
    assert ncu.cas_par_exigence_de(h + [{"gate": "after_br_extraction", "cas_par_exigence": 1}]) == 1
    assert ncu.cas_par_exigence_de(None) == ncu.cas_par_exigence_de([{"gate": "after_br_extraction"}]) == 2


def test_depassement_signale():
    ucs = [uc("UC-001-01", "A__c"), uc("UC-001-02", "A__c"), uc("UC-002-01", "A__c")]
    assert ncu.exigences_au_dessus(ucs, 1) == {"BR-001": 2}
    assert ncu.exigences_au_dessus(ucs, 2) == {}


def test_nom_propose_ne_cree_pas_de_faux_manque():
    """Un nom choisi par Olivia n'oblige pas Marcus : la couverture compare le type, comme avant."""
    from app.services import couverture_typee as ct
    cas = [{"id": "UC-001-01", "parent_br": "BR-001", "sf_needs": [{"type": "Flow", "name": "Case_Routing", "proposed": True}]}]
    b, _ = ct.besoins(cas)
    assert [(x.type, x.nom) for x in b] == [("Flow", None)]
    cas2 = copy.deepcopy(cas); cas2[0]["sf_needs"][0].pop("proposed")
    assert [(x.type, x.nom) for x in ct.besoins(cas2)[0]] == [("Flow", "Case_Routing")]


# ── Parcours : orchestrateur, base, route ───────────────────────────────────

def _executer(db_session, projet, monkeypatch, groupes=None, historique=None, objets=None, sans_nom=0):
    import asyncio

    from app.models.deliverable_item import DeliverableItem
    from app.models.execution import Execution
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    ex = projet["execution"]
    ex.validation_history = historique or []
    db_session.commit()
    recus = []

    async def faux(self, agent_id, input_data=None, execution_id=None, project_id=None, mode=None, **kw):
        if agent_id != "ba":
            raise RuntimeError("arrêt contrôlé")
        recus.append((mode, copy.deepcopy(input_data)))
        if mode == "noms_objets":
            return ({"success": False, "error": "coupé"} if groupes is None else
                    {"success": True, "output": {"content": {"groups": groupes}, "metadata": {"tokens_used": 7}}})
        brs = input_data.get("business_requirements") or [input_data["business_requirement"]]
        ucs = [uc(f"UC-{b['id'][3:]}-0{k}", objets[(int(b["id"][3:]) - 1) // 2 % len(objets)])
               for b in brs for k in (1, 2, 3)]
        return {"success": True, "output": {"content": {"use_cases": ucs},
                                            "metadata": {"tokens_used": 1, "besoins_sans_nom": sans_nom}}}

    async def pas_de_metadata(self, execution_id, project=None):
        return {"success": False, "error": "test", "full_metadata": {}, "summary": {}}
    monkeypatch.setattr(PMOrchestratorServiceV2, "_run_agent", faux)
    monkeypatch.setattr(PMOrchestratorServiceV2, "_get_salesforce_metadata", pas_de_metadata)
    asyncio.run(PMOrchestratorServiceV2(db_session).execute_workflow(
        execution_id=ex.id, project_id=projet["project"].id, selected_agents=["pm", "ba", "architect"],
        resume_from="phase2"))
    db_session.expire_all()
    items = db_session.query(DeliverableItem).filter(DeliverableItem.execution_id == ex.id).all()
    noms = {o for i in items for o in ncu.objets_personnalises(i.content_parsed)}
    return recus, noms, db_session.get(Execution, ex.id)


from tests.test_parallele_sds_boucles import projet  # noqa: E402,F401


def test_parcours_un_seul_nom_en_base(db_session, projet, monkeypatch):  # noqa: F811
    recus, noms, ex = _executer(db_session, projet, monkeypatch, groupes=GROUPES,
                                objets=["Geste_Commercial__c", "Commercial_Gesture__c", "Order__c"])
    assert noms == {"Commercial_Gesture__c", "Order__c"}
    assert [m for m, _ in recus].count("noms_objets") == 1 and recus[-1][0] == "noms_objets"
    assert all(e["max_cas_par_exigence"] == 2 for m, e in recus if m is None)
    # 3 cas rendus pour un maximum de 2 : gardés, et dits.
    assert "cas_au_dessus_du_maximum" in {d["motif"] for d in ex.degraded or []}


def test_parcours_choix_transmis_et_rien_a_signaler(db_session, projet, monkeypatch):  # noqa: F811
    recus, _, ex = _executer(db_session, projet, monkeypatch, groupes=[], objets=["Order__c"],
                             historique=[{"gate": "after_br_extraction", "approved": True, "cas_par_exigence": 3}])
    assert {e["max_cas_par_exigence"] for m, e in recus} == {3}  # un seul objet : aucun appel de regroupement
    assert not {"cas_au_dessus_du_maximum", "besoins_sans_nom", "noms_objets_non_regroupes"} & {
        d["motif"] for d in ex.degraded or []}


def test_parcours_regroupement_en_echec_trace_et_olivia_continue(db_session, projet, monkeypatch):  # noqa: F811
    _, noms, ex = _executer(db_session, projet, monkeypatch, groupes=None, objets=["Vehicle__c", "Vehicule__c", "Order__c"], sans_nom=1)
    assert noms == {"Vehicle__c", "Order__c"}
    assert {"noms_objets_non_regroupes", "besoins_sans_nom"} <= {d["motif"] for d in ex.degraded or []}


@pytest.fixture
def porte(client, db_session, monkeypatch):
    from app.models.business_requirement import BRStatus, BusinessRequirement
    from app.models.execution import ExecutionStatus
    from tests import test_ui_lot_a_retour_client as lot_a
    user = lot_a._user(db_session)
    ex = lot_a._execution(db_session, user, status=ExecutionStatus.WAITING_BR_VALIDATION)
    for i in range(10):
        db_session.add(BusinessRequirement(project_id=ex.project_id, execution_id=ex.id, br_id=f"BR-{i:03d}",
                                           requirement="x", order_index=i,
                                           status=BRStatus.DELETED if i == 9 else BRStatus.VALIDATED))
    db_session.commit()
    lot_a._auth(user)
    return client, ex, db_session


from tests.test_ui_lot_a_retour_client import enfiles  # noqa: E402,F401


def _reprise(porte, **corps):
    client, ex, db = porte
    r = client.post(f"/api/pm-orchestrator/execute/{ex.id}/resume", json=corps)
    db.expire_all()
    return r, ncu.cas_par_exigence_de(ex.validation_history), ex


@pytest.mark.parametrize("corps,attendu", [({}, 2), ({"cas_par_exigence": 1}, 1), ({"cas_par_exigence": 3}, 3)])
def test_route_trace_le_choix(porte, enfiles, corps, attendu):  # noqa: F811
    r, choix, ex = _reprise(porte, **corps)
    assert r.status_code == 202, r.text
    assert choix == attendu and ex.validation_history[-1]["cas_par_exigence"] == attendu


@pytest.mark.parametrize("n", [0, 4, "2", True])
def test_route_refuse_hors_bornes(porte, enfiles, n):  # noqa: F811
    r, _, ex = _reprise(porte, cas_par_exigence=n)
    assert r.status_code == 422 and not ex.validation_history and enfiles == []


from tests.test_porte_uc_2_revue import bareme  # noqa: E402,F401


def test_route_cout_sans_tarif_le_dit(porte):
    client, ex, _ = porte
    d = client.get(f"/api/pm-orchestrator/execute/{ex.id}/choix-cas-usage").json()
    assert d["indisponible"] and [o["credits"] for o in d["options"]] == [None] * 3
    assert [o["uc_max"] for o in d["options"]] == [9, 18, 27] and d["defaut"] == 2


def test_route_cout_selon_le_choix(porte, bareme):  # noqa: F811
    client, ex, _ = porte
    d = client.get(f"/api/pm-orchestrator/execute/{ex.id}/choix-cas-usage").json()
    assert d["indisponible"] is None, d
    assert (d["exigences"], d["defaut"]) == (9, 2)  # l'exigence supprimée ne compte pas
    assert [o["uc_max"] for o in d["options"]] == [9, 18, 27]
    c = [o["credits"] for o in d["options"]]
    assert 0 < c[0] < c[1] < c[2]
    assert all(o["credits"] == o["credits_olivia"] + o["credits_suite"] and o["credits_olivia"] > 0 for o in d["options"])


# ── S16, reste : lignes du sommaire sans section ────────────────────────────

@pytest.mark.parametrize("champs,taches", [([], []), ([{"fields": []}], []), ([], [{"task": "x"}]), ([{"fields": []}], [{"task": "x"}])])
def test_sommaire_ne_cite_que_les_sections_presentes(champs, taches):
    """204 : les lignes 9.9 et 9.10 menaient à des sections absentes du document."""
    import re
    from pathlib import Path

    from jinja2 import Environment
    modele = (Path(__file__).resolve().parents[2] / "docs/sds/templates/sds_shell.html.j2").read_text(encoding="utf-8")
    bloc = re.search(r"<li class='toc-side-item' data-sec='sec-9'>.*?</ol>", modele, re.S).group(0)
    html = Environment().from_string(bloc).render(
        _=lambda t: t, data_mig={"custom_migration_fields": champs, "post_migration_tasks": taches})
    assert ("#sub-9-9'" in html, "#sub-9-10'" in html) == (bool(champs), bool(taches))
    assert "#sub-9-8'" in html
