"""Correctifs Vauclerc — lot E : pause réelle sur le consentement Opus.

Constat (lu, rapport de nuit, section E) : au plafond du montant accepté, le routeur bascule
aussitôt sur Sonnet (`_appliquer_consentement_opus`) ; la carte du fil s'allume, mais quand le
client répond, l'appel est déjà parti sur Sonnet. Le module `studio_consentement` le disait :
« la mise en pause … préparée et décrite, non branchée ».

Décisions de Sam (08/12, 7 h 47) : attente de 15 min, relance PAR LE FIL SEUL, 15 min encore,
puis Sonnet par défaut avec le motif « sans réponse du client ». Option retenue (la plus légère
qui reste visible) : l'APPEL est mis en pause, pas l'exécution ; une carte dans le fil et une
marque sur l'exécution (`degraded`, motif `pause_consentement_opus`, lue par l'interface via
`consommation-opus`) disent la pause.

Délais réduits par variables d'environnement (`DH_OPUS_PAUSE_*`). Aucun appel réseau : le
transport du routeur est remplacé (fixtures du GL-22). L'appel « en agent » tourne dans un
thread avec un jeton d'annulation posé, comme l'orchestrateur le fait (`_run_agent_interne`).
"""
from __future__ import annotations

import asyncio
import contextvars
import logging
import threading
import time
from datetime import datetime, timezone

import pytest

from app.models.consentement_opus import ConsentementOpus
from app.models.credit import CreditTransaction
from app.models.execution import Execution
from app.models.project_conversation import ProjectConversation
from app.services import annulation
from app.services.llm_router_service import LLMRequest, LLMRouterService
from tests.test_vague2_c_gl22_consentement_opus import (  # noqa: F401 (fixtures)
    OPUS, _appel_marcus, _compte, _execution, socle, transport)

ATTENTE, RELANCE = 0.8, 0.8

#: Threads d'appel lancés par un test, avec leur jeton : annulés et attendus à la fin du test,
#: AVANT que `db_session` ne supprime les tables (sinon un appel encore en pause garde sa session
#: et la suppression des tables l'attend : un test en échec bloquait toute la suite).
_VIVANTS: list = []


@pytest.fixture(autouse=True)
def _menage(db_session):
    yield
    while _VIVANTS:
        jeton, t = _VIVANTS.pop()
        jeton.annuler("fin du test")
        t.join(10)


def _lancer(corps, jeton):
    t = threading.Thread(target=contextvars.copy_context().run, args=(corps,), daemon=True)
    _VIVANTS.append((jeton, t))
    t.start()
    return t


@pytest.fixture(autouse=True)
def _delais_reduits(monkeypatch):
    monkeypatch.setenv("DH_OPUS_PAUSE_ATTENTE_S", str(ATTENTE))
    monkeypatch.setenv("DH_OPUS_PAUSE_RELANCE_S", str(RELANCE))
    monkeypatch.setenv("DH_OPUS_PAUSE_SONDAGE_S", "0.02")


def _au_plafond(db, acceptes=1000, consommes=500):
    """Compte, exécution, consentement accepté, et une consommation telle que l'appel suivant
    (960 crédits estimés) ne tient plus : 500 + 960 > 1 000."""
    u = _compte(db)
    e = _execution(db, u)
    db.add(ConsentementOpus(user_id=u.id, execution_id=e.id, model_name=OPUS, decision="accepte",
                            credits_estimes=acceptes, credits_presentes=acceptes,
                            texte_version="test"))
    db.add(CreditTransaction(user_id=u.id, execution_id=e.id, project_id=e.project_id,
                             transaction_type="charge", model_used=OPUS, credits_consumed=consommes,
                             tokens_input=0, tokens_output=0))
    db.commit()
    return u, e


def _en_agent(u, e, jeton=None):
    """L'appel tel qu'un agent de l'orchestrateur l'émet : dans un thread, jeton posé."""
    jeton = jeton or annulation.Jeton()
    res = {"jeton": jeton}

    def corps():
        annulation.poser(jeton)
        try:
            res["r"] = _appel_marcus(u, e)
        except Exception as x:  # noqa: BLE001 — rendu au test
            res["x"] = x
    res["t"] = _lancer(corps, jeton)
    return res


def _decider(u, e, decision, credits):
    """La réponse du client, écrite par une AUTRE session (la route du studio)."""
    from app.database import SessionLocal
    from app.services.studio_consentement import enregistrer_complement
    db = SessionLocal()
    try:
        enregistrer_complement(db, u.id, e.id, decision, credits, "uis-s7-v1-20261205")
    finally:
        db.close()


def _attendre(cond, delai=5.0):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.01)
    return False


def _marques(db, e):
    db.expire_all()
    return list(db.get(Execution, e.id).degraded or [])


def _fil(db, e):
    db.expire_all()
    return (db.query(ProjectConversation).filter(ProjectConversation.execution_id == e.id)
            .order_by(ProjectConversation.id).all())


def _pause_en_cours(db, e):
    return any(m.get("motif") == "pause_consentement_opus" and m.get("etat") in ("en_attente", "relance")
               for m in _marques(db, e))


# ── Réponses du client ─────────────────────────────────────────────────────────

def test_supplement_pendant_la_pause_opus_est_servi(db_session, socle, transport):
    u, e = _au_plafond(db_session)
    res = _en_agent(u, e)
    assert _attendre(lambda: _pause_en_cours(db_session, e)), "la pause n'a pas commencé"
    time.sleep(0.2)
    assert res["t"].is_alive() and transport == [], "l'appel doit attendre la réponse du client"
    _decider(u, e, "supplement_accepte", 1920)
    res["t"].join(5)
    assert not res["t"].is_alive() and "x" not in res, res.get("x")
    assert transport == ["anthropic/claude-opus"]
    assert res["r"].avis_repli is None
    pause = [m for m in _marques(db_session, e) if m["motif"] == "pause_consentement_opus"][-1]
    assert (pause["etat"], pause["issue"]) == ("levee", "supplement")
    assert "opus_repli_sonnet" not in [m["motif"] for m in _marques(db_session, e)]


def test_bascule_pendant_la_pause_sonnet_avec_le_motif_du_client(db_session, socle, transport):
    u, e = _au_plafond(db_session)
    res = _en_agent(u, e)
    assert _attendre(lambda: _pause_en_cours(db_session, e))
    _decider(u, e, "bascule_sonnet", 0)
    res["t"].join(5)
    assert transport == ["anthropic/claude-sonnet"]
    replis = [m["detail"] for m in _marques(db_session, e) if m["motif"] == "opus_repli_sonnet"]
    assert replis and "bascule_client" in replis[-1], replis


def test_sans_reponse_relance_dans_le_fil_puis_sonnet_avec_le_motif(db_session, socle, transport):
    u, e = _au_plafond(db_session)
    t0 = time.monotonic()
    res = _en_agent(u, e)
    res["t"].join(10)
    duree = time.monotonic() - t0
    assert not res["t"].is_alive() and "x" not in res, res.get("x")
    assert duree >= ATTENTE + RELANCE, f"pause trop courte : {duree:.2f} s"
    assert transport == ["anthropic/claude-sonnet"]
    assert "sans réponse du client" in (res["r"].avis_repli or "")
    replis = [m["detail"] for m in _marques(db_session, e) if m["motif"] == "opus_repli_sonnet"]
    assert replis and "sans réponse du client" in replis[-1], replis
    # Le fil : la demande, la relance, puis l'annonce du passage sur Sonnet (aucun e-mail).
    etapes = [__import__("json").loads(m.context_summary).get("etape") for m in _fil(db_session, e)
              if m.role == "alerte_execution"]
    assert etapes == ["demande", "relance", "sans_reponse"], etapes


def test_apres_une_pause_sans_reponse_l_appel_suivant_ne_repause_pas(db_session, socle, transport):
    u, e = _au_plafond(db_session)
    _en_agent(u, e)["t"].join(10)
    t0 = time.monotonic()
    res = _en_agent(u, e)
    res["t"].join(5)
    assert time.monotonic() - t0 < ATTENTE, "le client a déjà été relancé sans répondre"
    assert transport == ["anthropic/claude-sonnet"] * 2
    assert "sans réponse du client" in (res["r"].avis_repli or "")


# ── Annulation pendant la pause ────────────────────────────────────────────────

def test_jeton_annule_pendant_la_pause_sortie_immediate(db_session, socle, transport):
    u, e = _au_plafond(db_session)
    res = _en_agent(u, e)
    assert _attendre(lambda: _pause_en_cours(db_session, e))
    t0 = time.monotonic()
    res["jeton"].annuler("job annulé pendant architect")
    res["t"].join(2)
    assert not res["t"].is_alive() and time.monotonic() - t0 < 0.5
    assert isinstance(res.get("x"), annulation.AppelAnnuleError), res
    assert transport == []


def test_execution_annulee_pendant_la_pause_sortie_immediate(db_session, socle, transport):
    u, e = _au_plafond(db_session)
    res = _en_agent(u, e)
    assert _attendre(lambda: _pause_en_cours(db_session, e))
    from app.database import SessionLocal
    autre = SessionLocal()
    autre.get(Execution, e.id).cancel_requested_at = datetime.now(timezone.utc)
    autre.commit()
    autre.close()
    res["t"].join(2)
    assert not res["t"].is_alive()
    assert isinstance(res.get("x"), annulation.AppelAnnuleError), res
    assert transport == []
    pause = [m for m in _marques(db_session, e) if m["motif"] == "pause_consentement_opus"][-1]
    assert pause["issue"] == "annulee"


# ── Hors agent : comportement actuel, journalisé (contrôle négatif) ────────────

def test_hors_agent_repli_immediat_et_journalise(db_session, socle, transport, caplog):
    u, e = _au_plafond(db_session)
    t0 = time.monotonic()
    with caplog.at_level(logging.INFO):
        r = _appel_marcus(u, e)          # thread principal, aucun jeton : route HTTP, script
    assert time.monotonic() - t0 < ATTENTE
    assert transport == ["anthropic/claude-sonnet"] and r.avis_repli
    assert not _pause_en_cours(db_session, e) and not _fil(db_session, e)
    assert any("hors agent" in rec.getMessage() for rec in caplog.records)


# ── La marque lue par l'interface et le supplément proposé ─────────────────────

def test_consommation_dit_la_pause_et_propose_de_quoi_couvrir_l_appel(db_session, socle, transport):
    from app.services.studio_consentement import lire_consommation
    # Gros appel (prompt de 600 000 car. → 300 000 jetons d'entrée estimés : 2 300 crédits),
    # au-delà de l'ancien supplément (2 × 1 000 par appel) : il manque 6 900 + 2 300 − 7 000 = 2 200.
    u, e = _au_plafond(db_session, acceptes=7000, consommes=6900)
    jeton = annulation.Jeton()
    res = {}

    def corps():
        annulation.poser(jeton)
        try:
            res["r"] = asyncio.run(LLMRouterService(profile="cloud").complete(LLMRequest(
                prompt="x" * 600_000, agent_type="architect", max_tokens=32000, user_id=u.id,
                execution_id=e.id, subscription_tier="pro")))
        except Exception as x:  # noqa: BLE001
            res["x"] = x
    t = _lancer(corps, jeton)
    assert _attendre(lambda: _pause_en_cours(db_session, e))
    db_session.expire_all()
    c = lire_consommation(db_session, e.id)
    assert c["pause"] and c["pause"]["etat"] == "en_attente" and c["alerte"]
    besoin = c["pause"]["estimation_appel"]
    assert besoin > 2 * c["credits_par_appel"], "contrôle : l'appel dépasse l'ancien supplément"
    assert c["consommes"] + besoin <= c["plafond"] + c["supplement_propose"], c
    _decider(u, e, "supplement_accepte", c["supplement_propose"])
    t.join(5)
    assert transport == ["anthropic/claude-opus"], res
    db_session.expire_all()
    assert lire_consommation(db_session, e.id)["pause"] is None


# ── Les délais qui ne doivent pas tuer un appel en pause ───────────────────────

def test_l_enveloppe_d_agent_recule_de_la_duree_de_pause():
    """Un agent en pause plus longtemps que son enveloppe n'est pas coupé ; sans pause, il l'est."""
    def agent(jeton, pause_s, travail_s):
        jeton.debut_pause()
        time.sleep(pause_s)
        jeton.fin_pause()
        time.sleep(travail_s)
        return {"success": True}

    async def lancer(pause_s, travail_s, delai_s):
        jeton = annulation.Jeton()
        tache = asyncio.ensure_future(asyncio.to_thread(agent, jeton, pause_s, travail_s))
        return await annulation.attendre_agent(tache, delai_s, jeton)

    assert asyncio.run(lancer(0.6, 0.1, 0.3)) == {"success": True}
    with pytest.raises(asyncio.TimeoutError):          # contrôle négatif : même durée, sans pause
        asyncio.run(lancer(0.0, 0.7, 0.3))


def test_complete_sync_ne_coupe_pas_un_appel_en_pause(db_session, socle, transport, monkeypatch):
    """Appel synchrone depuis une boucle active (thread d'agent) : l'attente couvre la pause.

    S10 (23/12/2026) : l'attente propre à l'appel valait 0,3 s, moins que le temps de l'appel hors
    pause (base, repli) : 9 échecs sur 12. Elle reste plus courte que la pause (3 s < 4 s), donc un
    code qui n'ajouterait pas la pause échoue toujours, et laisse 3 s à l'appel."""
    monkeypatch.setenv("DH_OPUS_PAUSE_ATTENTE_S", "2")
    monkeypatch.setenv("DH_OPUS_PAUSE_RELANCE_S", "2")
    u, e = _au_plafond(db_session)
    monkeypatch.setattr(LLMRouterService, "attente_synchrone_s", lambda self: 3.0)
    res = {}
    jeton = annulation.Jeton()

    def corps():
        annulation.poser(jeton)

        async def boucle():
            r = LLMRouterService(profile="cloud").complete_sync(LLMRequest(
                prompt="x", agent_type="architect", max_tokens=32000, user_id=u.id,
                execution_id=e.id, subscription_tier="pro"))
            return r
        try:
            res["r"] = asyncio.run(boucle())
        except Exception as x:  # noqa: BLE001
            res["x"] = x
    t = _lancer(corps, jeton)
    t.join(20)
    assert "x" not in res, repr(res.get("x"))
    assert transport == ["anthropic/claude-sonnet"]
    assert "sans réponse du client" in (res["r"].avis_repli or "")


def test_pause_qui_ne_tient_pas_dans_le_job_repli_immediat_et_dit(db_session, socle, transport):
    u, e = _au_plafond(db_session)
    jeton = annulation.Jeton()
    res = {}

    def corps():
        annulation.poser(jeton)
        annulation.poser_echeance_job(time.monotonic() + 0.5)   # le job SDS s'arrête dans 0,5 s
        try:
            res["r"] = _appel_marcus(u, e)
        except Exception as x:  # noqa: BLE001
            res["x"] = x
    t0 = time.monotonic()
    t = _lancer(corps, jeton)
    t.join(5)
    assert time.monotonic() - t0 < ATTENTE
    assert transport == ["anthropic/claude-sonnet"]
    assert "job" in (res["r"].avis_repli or ""), res["r"].avis_repli


@pytest.mark.parametrize("nom, valeur", [("DH_OPUS_PAUSE_ATTENTE_S", "quinze"),
                                         ("DH_OPUS_PAUSE_RELANCE_S", "-1"),
                                         ("DH_OPUS_PAUSE_SONDAGE_S", "0")])
def test_reglage_illisible_refuse(monkeypatch, nom, valeur):
    from app.services import pause_opus
    monkeypatch.setenv(nom, valeur)
    with pytest.raises(ValueError, match=nom):
        pause_opus.reglages()


def test_reglages_par_defaut_decision_de_sam(monkeypatch):
    from app.services import pause_opus
    for nom in ("DH_OPUS_PAUSE_ATTENTE_S", "DH_OPUS_PAUSE_RELANCE_S", "DH_OPUS_PAUSE_SONDAGE_S"):
        monkeypatch.delenv(nom, raising=False)
    r = pause_opus.reglages()
    assert (r.attente_s, r.relance_s) == (900, 900)


@pytest.mark.parametrize("tache, nom, args", [
    ("sds", "execute_sds_task", (1, 2)),
    ("architecture", "resume_architecture_task", (1, 2, "approve")),
])
def test_la_tache_arq_pose_l_echeance_du_job(db_session, monkeypatch, tache, nom, args):
    """L'échéance vue par l'orchestrateur (donc par la pause) est celle qu'ARQ applique au job."""
    from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
    from app.workers import tasks
    from app.workers.job_timeout import delai_tache
    vu = {}

    async def capture(self, *a, **k):
        vu["echeance"] = annulation.echeance_job()
        return {"success": True}
    monkeypatch.setattr(PMOrchestratorServiceV2, "execute_workflow", capture)
    monkeypatch.setattr(PMOrchestratorServiceV2, "resume_from_architecture_validation", capture)
    monkeypatch.setattr(tasks, "_est_un_fantome", lambda *a, **k: False)
    t0 = time.monotonic()
    asyncio.run(getattr(tasks, nom)({"job_id": None}, *args))
    assert vu["echeance"] is not None
    assert t0 + delai_tache(tache) - 1 <= vu["echeance"] <= time.monotonic() + delai_tache(tache)
    assert annulation.echeance_job() is None, "l'échéance ne fuit pas hors du job"


def test_deux_appels_au_plafond_une_seule_demande(db_session, socle, transport):
    """Deux agents (ou deux lots) de la même exécution au plafond : le second attend la pause du
    premier, puis suit la réponse du client ; le client n'est sollicité qu'une fois."""
    import json
    u, e = _au_plafond(db_session)
    a = _en_agent(u, e)
    assert _attendre(lambda: _pause_en_cours(db_session, e))
    b = _en_agent(u, e)
    time.sleep(0.2)
    assert b["t"].is_alive() and transport == [], "le second appel attend la fin de la pause"
    _decider(u, e, "bascule_sonnet", 0)
    a["t"].join(5)
    b["t"].join(5)
    assert transport == ["anthropic/claude-sonnet"] * 2
    demandes = [m for m in _fil(db_session, e) if m.role == "alerte_execution"
                and json.loads(m.context_summary).get("etape") == "demande"]
    assert len(demandes) == 1
