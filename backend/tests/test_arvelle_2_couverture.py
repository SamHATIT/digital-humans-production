"""Correctifs Arvelle (14/12/2026), point 2 — faux négatifs du validateur de couverture.

Rapport 1263 (exécution 199) : 88 %, automatisations 39,6 %. Recalcul hors ligne sur les livrables
stockés : score programmatique 86,4 % (identique au rapport), 33 automatisations « manquantes ».
Causes trouvées dans `couverture_typee` (lues dans le code, reproduites sur la 199) :

1. sections jamais lues : `integration_points` (Named Credential Sage_API), `automation_design.
   prompt_templates`, `automation_design.agentforce_agents` (agents, sujets, actions) ;
2. un élément décrit dans le texte de la conception (« Règle de validation SIRET… », « Matching Rule
   et Duplicate Rule », « External Credential Sage_OAuth », « Messaging SMS », « Embedded Service »)
   n'est jamais vu : seul un élément rangé dans une section typée compte ;
3. préfixes de convention : la file `File_Conseillers_Litiges` ne couvre pas « Conseillers_Litiges »,
   le rapport `RPT_Entretiens_A_Echeance` ne couvre pas « Entretiens_a_echeance » ;
4. renommage dérivé d'une fusion d'objet déclarée : `Location__c` → `Contrat_Location__c` (AD-02)
   ne fait pas de `ContratLocationTrigger` le successeur de « LocationTrigger ».

Contrôles négatifs : une mention niée (« pas de Matching Rule ») ne couvre rien ; une file absente
(« Gestion_Parc ») reste un manque ; un nom sans fusion déclarée n'est pas rapproché.
"""
from __future__ import annotations

from app.services import couverture_typee as ct


def _uc(uc_id, *besoins, br="BR-001"):
    return {"id": uc_id, "parent_br": br, "sf_needs": [{"type": t, "name": n} for t, n in besoins]}


def _statuts(rapport):
    return {(b["type"], b["nom"]): (b["statut"], b["par"]) for b in rapport["besoins"]}


CONCEPTION = {
    "data_model": {
        "custom_objects": [{"api_name": "Contrat_Location__c", "label": "Contrat de location",
                            "fields": [{"api_name": "SIRET__c", "description":
                                        "Format contrôlé par une règle de validation (REGEX), doublons "
                                        "détectés par une Matching Rule et une Duplicate Rule."}]}],
        "architecture_decisions": [{"id": "AD-02", "decision": "Un seul objet contrat.",
                                    "remplace": {"Location__c": "Contrat_Location__c"}}],
    },
    "automation_design": {
        "apex_triggers": [{"name": "ContratLocationTrigger", "handler_class": "ContratLocationTriggerHandler"}],
        "prompt_templates": [{"api_name": "Resume_Agence", "type": "Flex"}],
        "agentforce_agents": [{
            "api_name": "Arvelle_Assistant_Client", "type": "Agentforce Service Agent",
            "channels": ["Messaging SMS : canal Arvelle_SMS",
                         "Messaging for In-App and Web : déploiement Embedded Service Arvelle_Web"],
            "topics": [{"name": "Verification_Identite", "actions": ["AF_Agent_Envoyer_Code"]}],
        }],
    },
    "integration_points": [{"name": "Sage", "named_credential": "Sage_API",
                            "auth": {"details": "External Credential Sage_OAuth (OAuth 2.0)."}},
                           {"name": "SMS", "named_credential": "N/A (canal natif)"}],
    "queues": [{"name": "File_Conseillers_Litiges"}],
    "reporting": {"reports": [{"name": "RPT_Entretiens_A_Echeance"}]},
}


def test_sections_integration_prompt_et_agents_sont_lues():
    r = ct.calculer(CONCEPTION, [_uc("UC-1", ("NamedCredential", None), ("GenAiPromptTemplate", None),
                                     ("GenAiPlannerBundle", None), ("GenAiPlugin", None),
                                     ("GenAiFunction", None), ("NamedCredential", "Sage_API"))])
    s = _statuts(r)
    for cle in [("NamedCredential", None), ("GenAiPromptTemplate", None), ("GenAiPlannerBundle", None),
                ("GenAiPlugin", None), ("GenAiFunction", None), ("NamedCredential", "Sage_API")]:
        assert s[cle][0] == "couvert", (cle, s[cle])
    assert "integration_points" not in r["sections_non_inventoriees"]
    assert "automation_design.prompt_templates" not in r["sections_non_inventoriees"]
    assert "automation_design.agentforce_agents" not in r["sections_non_inventoriees"]


def test_un_element_decrit_dans_le_texte_couvre_un_besoin_de_type():
    r = ct.calculer(CONCEPTION, [_uc("UC-1", ("ValidationRule", None), ("MatchingRule", None),
                                     ("DuplicateRule", None), ("ExternalCredential", None),
                                     ("MessagingChannel", None), ("EmbeddedServiceConfig", None))])
    s = _statuts(r)
    assert all(v == ("couvert", "mention") for v in s.values()), s
    # La mention retenue est dite (passage de la conception), pas seulement « couvert ».
    b = next(b for b in r["besoins"] if b["type"] == "ExternalCredential")
    assert "Sage_OAuth" in b["element"]


def test_controle_negatif_mention_niee_ou_absente():
    conception = {"data_model": {"custom_objects": [{"api_name": "Compte__c", "description":
                                                     "Pas de Matching Rule ni de duplicate rule : doublons tolérés."}]}}
    r = ct.calculer(conception, [_uc("UC-1", ("MatchingRule", None), ("DuplicateRule", None),
                                     ("ValidationRule", None))])
    assert {v[0] for v in _statuts(r).values()} == {"manquant"}


def test_controle_negatif_une_mention_ne_couvre_pas_un_besoin_nomme():
    r = ct.calculer(CONCEPTION, [_uc("UC-1", ("ValidationRule", "Contrat_Location__c.Dates_Coherentes"))])
    assert _statuts(r)[("ValidationRule", "Contrat_Location__c.Dates_Coherentes")][0] == "manquant"


def test_prefixe_de_convention_et_controle_negatif():
    r = ct.calculer(CONCEPTION, [_uc("UC-1", ("Queue", "Conseillers_Litiges"), ("Report", "Entretiens_a_echeance"),
                                     ("Queue", "Gestion_Parc"))])
    s = _statuts(r)
    assert s[("Queue", "Conseillers_Litiges")] == ("couvert", "prefixe_convention")
    assert s[("Report", "Entretiens_a_echeance")] == ("couvert", "prefixe_convention")
    assert s[("Queue", "Gestion_Parc")][0] == "manquant"


def test_renommage_derive_d_une_fusion_d_objet_et_controle_negatif():
    r = ct.calculer(CONCEPTION, [_uc("UC-1", ("ApexTrigger", "LocationTrigger"),
                                     ("ApexClass", "LocationTriggerHandler"),
                                     ("ApexTrigger", "ReservationTrigger"),
                                     ("ApexClass", "DisponibiliteVehiculeService"))])
    s = _statuts(r)
    assert s[("ApexTrigger", "LocationTrigger")] == ("couvert", "fusion_derivee")
    assert s[("ApexClass", "LocationTriggerHandler")] == ("couvert", "fusion_derivee")
    # Aucune fusion déclarée pour ces noms : ils restent des manques (rien n'est deviné).
    assert s[("ApexTrigger", "ReservationTrigger")][0] == "manquant"
    assert s[("ApexClass", "DisponibiliteVehiculeService")][0] == "manquant"


# ── Renommage déclaré par le modèle (F2.5) ───────────────────────────────────
# Avant : une citation devait contenir le nom MANQUANT. Un élément renommé par l'architecture
# (« DisponibiliteVehiculeService » devenu « AvailabilityService ») n'apparaît pas dans la conception :
# aucune citation ne pouvait le lever (199 : réponse d'Emma « manquant » + « n'est pas créé : centralisé
# dans AvailabilityService »). Désormais : statut « remplace », `remplace_par` = un élément du MÊME type
# présent dans l'inventaire, citation telle quelle qui le nomme.

CONCEPTION_R = {"automation_design": {"apex_classes": [
    {"name": "AvailabilityService", "description": "Contrôle de disponibilité unique (réservations, contrats, immobilisations)."}],
    "flows": [{"api_name": "SF_Prolonger_Contrat", "type": "Screen Flow"}]}}
ECART = {"id": "E-003", "element_type": "ApexClass", "element_value": "DisponibiliteVehiculeService",
         "uc_refs": ["UC-012-02"], "priorite_exigence": "MUST"}


def _rep(**k):
    return {"ecarts": [dict({"id": "E-003", "statut": "remplace"}, **k)]}


def test_remplacement_verifie_leve_l_ecart():
    v = ct.verifier_reponse_modele([dict(ECART)], _rep(
        remplace_par="AvailabilityService",
        citation='"name":"AvailabilityService","description":"Contrôle de disponibilité unique'), CONCEPTION_R)
    assert [l["remplace_par"] for l in v["leves"]] == ["AvailabilityService"]
    assert v["restants"] == []


def test_remplacement_controles_negatifs():
    # remplaçant absent de l'inventaire
    v1 = ct.verifier_reponse_modele([dict(ECART)], _rep(remplace_par="DispoService",
                                                        citation="Contrôle de disponibilité unique (réservations"), CONCEPTION_R)
    # remplaçant d'un autre type (un flow pour une classe Apex)
    v2 = ct.verifier_reponse_modele([dict(ECART)], _rep(remplace_par="SF_Prolonger_Contrat",
                                                        citation='"api_name":"SF_Prolonger_Contrat","type":"Screen Flow"'), CONCEPTION_R)
    # citation introuvable telle quelle
    v3 = ct.verifier_reponse_modele([dict(ECART)], _rep(remplace_par="AvailabilityService",
                                                        citation="AvailabilityService gère toute la disponibilité"), CONCEPTION_R)
    # citation qui ne nomme pas le remplaçant
    v4 = ct.verifier_reponse_modele([dict(ECART)], _rep(remplace_par="AvailabilityService",
                                                        citation="Contrôle de disponibilité unique (réservations"), CONCEPTION_R)
    for v in (v1, v2, v3, v4):
        assert v["leves"] == [] and [e["id"] for e in v["restants"]] == ["E-003"], v
        assert v["refuses"] and v["refuses"][0]["id"] == "E-003"


def test_les_prompts_d_emma_et_de_marcus_proposent_le_remplacement():
    from pathlib import Path
    racine = Path(__file__).resolve().parent.parent / "prompts" / "agents"
    for f in ("emma_research.yaml", "marcus_architect.yaml"):
        texte = (racine / f).read_text(encoding="utf-8")
        assert '"remplace_par"' in texte and "remplace" in texte, f
