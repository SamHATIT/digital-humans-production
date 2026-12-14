"""Correctifs Arvelle (14/12/2026), point 5 — l'Apex est construit avant les flows qui l'appellent.

Défaut (199, section 12.8) : la Release 4 (flows, dont SF_Prolonger_Contrat et AF_* qui appellent
AvailabilityInvocable et InvoiceInvocable) précédait la Release 5 (Apex), contre la séquence 12.3.
Jordan découpe ses releases sur les phases du WBS (« Fin de PHASE-22 ») ; le WBS est construit par lots
dans l'ordre de `wbs_decoupe.GROUPES`, où `automatisation` (flows) précédait `apex`.

Correctif par construction : groupe `apex` avant `automatisation` ; les événements de plateforme
(`automation_design.platform_events`, objets `__e` auxquels un trigger Apex s'abonne) passent au
groupe du modèle de données, pour ne pas créer l'inversion inverse.
"""
from __future__ import annotations

from app.services import wbs_decoupe


CONCEPTION = {
    "data_model": {"custom_objects": [{"api_name": "Contrat_Location__c"}]},
    "automation_design": {
        "flows": [{"api_name": f"SF_Flow_{i}", "elements": [{"action": "Apex: AvailabilityInvocable.verifier"}]}
                  for i in range(3)],
        "apex_classes": [{"name": "AvailabilityInvocable"}, {"name": "AvailabilityService"}],
        "apex_triggers": [{"name": "EvtStatutVehiculeTrigger", "object": "Evt_Statut_Vehicule__e"}],
        "platform_events": [{"api_name": "Evt_Statut_Vehicule__e"}],
        "validation_rules": [{"name": "Dates_Coherentes"}],
    },
}


def _groupes(lots):
    return [l["groupe"] for l in lots]


def test_les_lots_apex_precedent_les_lots_de_flows():
    lots = wbs_decoupe.decouper(CONCEPTION, [])
    g = _groupes(lots)
    assert g.index("apex") < g.index("automatisation"), g
    # tous les lots Apex avant le premier lot de flows (plusieurs lots par groupe possibles)
    assert max(i for i, x in enumerate(g) if x == "apex") < min(i for i, x in enumerate(g) if x == "automatisation")


def test_les_evenements_de_plateforme_vont_avec_le_modele_de_donnees():
    lots = wbs_decoupe.decouper(CONCEPTION, [])
    par_groupe = {l["groupe"]: l for l in lots}
    assert "platform_events" in par_groupe["modele_donnees"]["contexte"].get("automation_design", {})
    assert "platform_events" not in par_groupe["automatisation"]["contexte"].get("automation_design", {})
    g = _groupes(lots)
    assert g.index("modele_donnees") < g.index("apex")


def test_controle_negatif_les_flows_restent_dans_leur_groupe():
    lots = wbs_decoupe.decouper(CONCEPTION, [])
    flows = [n for l in lots if l["groupe"] == "automatisation" for c, n in l["elements"] if c == "flow"]
    assert flows == ["SF_Flow_0", "SF_Flow_1", "SF_Flow_2"]
    assert "validation_rules" in next(l for l in lots if l["groupe"] == "automatisation")["contexte"]["automation_design"]
