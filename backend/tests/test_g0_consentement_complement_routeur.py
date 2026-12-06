"""
Mission G / G0 — la carte de consentement du fil agit pour de vrai sur le routeur.

UI-S avait branché la carte sur `opus_consent_complements`, mais le routeur ne lisait que
`opus_consents.credits_estimes` (`consentement_opus_service.verifier_pour_appel`) : un
supplément accepté dans le fil s'affichait sans relever le plafond réel, et une bascule
choisie par le client n'empêchait pas Opus de partir. Dispositif déclaré, inopérant.
"""
from __future__ import annotations

from app.services import consentement_opus_service as cos
from tests.test_ui_studio_chat_serveur import (  # noqa: F401 (fixture)
    OPUS, _charge, _compte, _consentement, _execution, connecte)


def _poster(client, e, decision, credits):
    r = client.post(f"/api/studio/executions/{e.id}/consentement-complementaire",
                    json={"decision": decision, "credits_supplementaires": credits,
                          "texte_version": "uis-s7-v1-20261205"})
    assert r.status_code == 201, r.text


def test_supplement_accepte_releve_le_plafond_du_routeur(client, db_session, connecte):
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentement(db_session, u, e)            # 6 720 acceptés
    _charge(db_session, u, e, 5884)
    ok, code, _ = cos.verifier_pour_appel(db_session, u.id, e.id, OPUS, 960)
    assert (ok, code) == (False, "plafond")    # contrôle : sans supplément, repli
    connecte(u)
    _poster(client, e, "supplement_accepte", 1920)
    db_session.expire_all()
    ok, code, motif = cos.verifier_pour_appel(db_session, u.id, e.id, OPUS, 960)
    assert (ok, code) == (True, "accepte"), motif
    # Au-delà du supplément, le plafond tient toujours.
    ok, code, _ = cos.verifier_pour_appel(db_session, u.id, e.id, OPUS, 2757)
    assert (ok, code) == (False, "plafond")


def test_bascule_choisie_dans_le_fil_coupe_opus(client, db_session, connecte):
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentement(db_session, u, e)
    ok, _, _ = cos.verifier_pour_appel(db_session, u.id, e.id, OPUS, 960)
    assert ok                                  # contrôle : loin du plafond, Opus part
    connecte(u)
    _poster(client, e, "bascule_sonnet", 0)
    db_session.expire_all()
    ok, code, motif = cos.verifier_pour_appel(db_session, u.id, e.id, OPUS, 960)
    assert (ok, code) == (False, "bascule_client"), motif
