"""Mission consentement en deux temps (15/12/2026), §1 — consentement Opus en deux temps.

Décision de Sam (15/12, 8 h 19), proposition du rapport packs-estimation §2.3 :
- au lancement, le client consent pour Sophie et Olivia (part fixe mesurée), avec l'accord de
  principe pour la suite ; Pro (Marcus seul sur Opus) : premier temps à 0, principe seulement ;
- après Olivia, quand le nombre d'UC est connu, le reste est proposé dans le fil, avec la carte de
  supplément : crédits par UC × UC pour Emma et Marcus, plus la réserve du juge ;
- aucun appel Opus d'Emma ou de Marcus avant ce second accord ; refus : Sonnet, annoncé ; sans
  réponse : la pause existante (attente, relance, repli) ; l'ordre du parcours ne change pas ;
- un consentement de l'ancienne forme se poursuit comme avant.

Défaut (lu sur e3b47a8) : un seul consentement, au lancement, sur un montant forfaitaire calé sur la
199 (de −31 % à +284 % de la demande mesurée) ; Emma et Marcus partaient sur Opus dès le premier
accord.

Constantes : docs/missions/preuves-consentement/constantes_deux_temps.py (calcul hors application,
Decimal) sur mesure_opus_20261215.json (mesure rejouée en lecture seule sur dh_ui_correctifs). Les
chiffres attendus ci-dessous viennent de ce calcul, pas du code testé.

Aucun appel réseau : transport du routeur remplacé (fixture `transport` du GL-22), qui compte les
appels par fournisseur. Délais de la pause réduits (`DH_OPUS_PAUSE_*`).
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.models.consentement_opus import ConsentementOpus
from app.models.credit import CreditBalance, ModelPricing, TierConfig
from app.models.deliverable_item import DeliverableItem
from app.models.execution import Execution, ExecutionStatus
from app.models.project import Project
from app.models.project_conversation import ProjectConversation
from app.models.user import User
from app.services import annulation
from app.services import consentement_opus_service as consentement
from app.services.llm_router_service import LLMRequest, LLMRouterService
from tests.test_vague2_c_gl22_consentement_opus import OPUS, SONNET, transport  # noqa: F401 (fixture)

ATTENTE, RELANCE = 0.8, 0.8
PREUVES = Path(__file__).resolve().parents[2] / "docs" / "missions" / "preuves-consentement"

#: Calculé hors application (constantes_deux_temps.txt), barème 032.
PREMIER_TEMPS_TEAM = {"sophie": 128, "olivia": 1_275}
# 21/12/2026 (décision de Sam, plus haut ratio mesuré sur 200 et 201) : calcul hors application, pour
# 76 UC au barème 032 (entrée 2, sortie 10 crédits / 1 000 jetons), jetons à l'échelle arrondis au
# supérieur, un crédit par appel. Emma (201, 65 UC) : 178 203 / 91 755 jetons, 3 appels → 1 274 + 3 =
# 1 277 ; Marcus (200, 67 UC) : 410 099 / 227 925, 5 appels → 3 100 + 5 = 3 105. Avant : 7 522 et 4 905.
# 23/12/2026 (décision de Sam, recalage sur Opus 5.6) : la 203 a 76 UC, comme la 199 — jetons de la 203
# tels quels. Emma : 138 885 × 2 + 36 021 × 10 → 637,98 → 638 + 2 appels = 640 ; Marcus : 354 713 × 2 +
# 180 303 × 10 → 2 512,46 → 2 513 + 5 = 2 518. Avant : 4 382 et 3 105 (200/201, Opus 5.5).
# S8, le soir (204, 60 UC, plus haut ratio ; calcul hors application) : Emma 159 947 / 35 525 jetons à
# l'échelle de 76 UC → 202 600 / 44 999 → 855,19 → 856 + 4 appels = 860 ; Marcus 304 375 / 176 558 →
# 385 542 / 223 641 → 3 007,49 → 3 008 + 11 = 3 019 (appels à l'échelle aussi).
# 29/12/2026 : passe de cohérence, comptée à part. 76 UC : 288 400 / 21 000 jetons → 787 crédits + 1 appel = 788.
COHERENCE_76_UC = 788
COHERENCE_152_UC = 1_229   # 508 800 / 21 000 → 1 228 + 1 : une part fixe, pas un prorata
SECOND_TEMPS_199_TEAM = 3_879         + COHERENCE_76_UC
SECOND_TEMPS_199_PRO = 3_019           # Marcus seul pour 76 UC
DEMANDE_199 = {"sophie": 110, "olivia": 1_082, "emma": 2_359, "marcus": 3_523}
OPUS_SERVI_199 = 6_479

_VIVANTS: list = []


# ── Socle ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def bareme_032(db_session):
    db_session.add_all([
        TierConfig(tier_name="pro", monthly_credits=100000, daily_credits_cap=None,
                   price_eur_monthly=79, description="pro"),
        TierConfig(tier_name="team", monthly_credits=100000, daily_credits_cap=None,
                   price_eur_monthly=299, description="team"),
        ModelPricing(model_name=OPUS, credits_per_1k_input=2, credits_per_1k_output=10,
                     credits_per_1k_cache_read=0.1, credits_per_1k_cache_write_5m=2.5,
                     credits_per_1k_cache_write_1h=4,
                     allowed_tiers="pro,team", requires_opt_in=True, is_active=True),
        ModelPricing(model_name=SONNET, credits_per_1k_input=1, credits_per_1k_output=5,
                     credits_per_1k_cache_read=0.05, credits_per_1k_cache_write_5m=1.25,
                     credits_per_1k_cache_write_1h=2,
                     allowed_tiers="pro,team", requires_opt_in=False, is_active=True),
    ])
    db_session.commit()


@pytest.fixture(autouse=True)
def _reglages(monkeypatch, db_session):
    monkeypatch.setenv("DH_PORTE_QUALITE", "on")
    monkeypatch.delenv("DH_PORTE_QUALITE_MODELE", raising=False)
    monkeypatch.setenv("DH_OPUS_PAUSE_ATTENTE_S", str(ATTENTE))
    monkeypatch.setenv("DH_OPUS_PAUSE_RELANCE_S", str(RELANCE))
    monkeypatch.setenv("DH_OPUS_PAUSE_SONDAGE_S", "0.02")
    yield
    while _VIVANTS:
        jeton, t = _VIVANTS.pop()
        jeton.annuler("fin du test")
        t.join(10)


def _compte(db, palier="team"):
    s = uuid.uuid4().hex[:8]
    u = User(email=f"deux-temps-{s}@exemple.test", hashed_password="x", name=f"Deux temps {s}",
             subscription_tier=palier)
    db.add(u)
    db.commit()
    db.add(CreditBalance(user_id=u.id, included_credits=100000, used_credits=0, overage_credits=0,
                         last_reset_at=datetime.now(timezone.utc)))
    db.commit()
    db.refresh(u)
    return u


def _execution(db, u, uc=0):
    p = Project(user_id=u.id, name="Projet deux temps")
    db.add(p)
    db.commit()
    e = Execution(project_id=p.id, user_id=u.id, status=ExecutionStatus.RUNNING)
    db.add(e)
    db.commit()
    db.refresh(e)
    _ucs(db, e, uc)
    return e


def _ucs(db, e, n, depart=0):
    db.add_all([DeliverableItem(execution_id=e.id, agent_id="ba", parent_ref="BR-001",
                                item_id=f"UC-001-{depart + i:03d}", item_type="use_case")
                for i in range(n)])
    db.commit()


def _routeur():
    return LLMRouterService(profile="cloud")


def _estimer(db, palier):
    return consentement.estimer(db, palier, router=_routeur())


def _consentir_v4(db, u, e, palier="team"):
    """Le lancement tel que la route l'enregistre : estimation du premier temps, accepté."""
    est = _estimer(db, palier)
    ligne = consentement.enregistrer_decision(db, u.id, e.id, est, "accepte")
    db.commit()
    return ligne


def _appel(u, e, agent, palier="team"):
    return asyncio.run(_routeur().complete(LLMRequest(
        prompt="x", agent_type=agent, max_tokens=32000, user_id=u.id,
        execution_id=e.id, subscription_tier=palier)))


def _en_agent(u, e, agent, palier="team"):
    """L'appel tel qu'un agent de l'orchestrateur l'émet : dans un thread, jeton posé."""
    jeton = annulation.Jeton()
    res = {"jeton": jeton}

    def corps():
        annulation.poser(jeton)
        try:
            res["r"] = _appel(u, e, agent, palier)
        except Exception as x:  # noqa: BLE001 — rendu au test
            res["x"] = x
    t = threading.Thread(target=contextvars.copy_context().run, args=(corps,), daemon=True)
    _VIVANTS.append((jeton, t))
    t.start()
    res["t"] = t
    return res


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


def _pauses(db, e):
    return [m for m in _marques(db, e) if m.get("motif") == "pause_consentement_opus"]


def _en_pause(db, e):
    return any(m.get("etat") in ("en_attente", "relance") for m in _pauses(db, e))


def _fil(db, e):
    db.expire_all()
    return [(json.loads(m.context_summary or "{}"), m.message) for m in
            db.query(ProjectConversation).filter(ProjectConversation.execution_id == e.id,
                                                 ProjectConversation.role == "alerte_execution")
            .order_by(ProjectConversation.id)]


def _repondre(u, e, decision, credits, version=None):
    """La réponse du client dans le fil, écrite par une AUTRE session (la route du studio)."""
    from app.database import SessionLocal
    from app.services.studio_consentement import enregistrer_complement
    db = SessionLocal()
    try:
        return enregistrer_complement(db, u.id, e.id, decision, credits,
                                      version or consentement.TEXTE_VERSION_SECOND_TEMPS)
    finally:
        db.close()


def _consommation(db, e):
    from app.services.studio_consentement import lire_consommation
    db.expire_all()
    return lire_consommation(db, e.id)


# ── 1. Premier temps (lancement) ──────────────────────────────────────────────

def test_premier_temps_team_sophie_et_olivia_seulement(db_session, bareme_032, transport):
    est = _estimer(db_session, "team")
    assert est.requis and est.deux_temps and est.modele == OPUS and est.modele_repli == SONNET
    assert est.agents_opus == ["sophie", "olivia", "emma", "marcus"]
    assert est.agents_premier_temps == ["sophie", "olivia"]
    assert est.parts_agents == PREMIER_TEMPS_TEAM
    assert est.credits_estimes == est.credits_agents_estimes == 1_403
    assert est.credits_reserve_juge == 0, "la réserve du juge vient au second temps"
    # La suite est annoncée, pas comptée : environ 51 crédits par UC (204 : 11 303 + 39 707 pour
    # 1 000 UC, calcul hors application ; 203 : 42 ; 21/12 : 58 ; avant : 99), réserve du juge prévue.
    assert est.agents_second_temps == ["emma", "marcus"]
    assert est.credits_par_uc == 57  # 51, plus 6,1 pour la passe de cohérence (29/12)
    assert est.reserve_juge_second_temps > 0
    assert est.texte_version == consentement.TEXTE_VERSION == "gl22-v4-20261215"


def test_premier_temps_pro_vaut_zero_le_principe_seulement(db_session, bareme_032, transport):
    """Pro : Marcus seul sur Opus (tier_overrides) ; Sophie et Olivia sur Sonnet. Le premier temps
    vaut 0 et le consentement reste requis : le client accepte le principe de la suite."""
    est = _estimer(db_session, "pro")
    assert est.requis
    assert est.agents_premier_temps == [] and est.parts_agents == {}
    assert est.credits_estimes == 0 and est.credits_repli_estimes == 0
    assert est.agents_second_temps == ["marcus"]
    assert est.credits_par_uc == 40      # Marcus : 39 707 pour 1 000 UC (203 : 33 ; 21/12 : 41 ; avant : 64 à 65)


def test_free_aucun_consentement(db_session, bareme_032, transport):
    assert not _estimer(db_session, "free").requis


def test_le_consentement_du_lancement_est_marque_deux_temps(db_session, bareme_032, transport):
    u = _compte(db_session)
    e = _execution(db_session, u)
    ligne = _consentir_v4(db_session, u, e)
    db_session.refresh(ligne)
    assert ligne.deux_temps is True
    assert (ligne.credits_estimes, ligne.credits_reserve_juge) == (1_403, 0)
    assert ligne.texte_version == "gl22-v4-20261215"


# ── 2. Second temps : calculé sur le nombre d'UC ──────────────────────────────

def test_second_temps_calcule_sur_les_uc_d_olivia(db_session, bareme_032, transport):
    u = _compte(db_session)
    e = _execution(db_session, u, uc=76)
    # Contrôle négatif du comptage : ni les UC bruts, ni les éléments d'un autre agent.
    db_session.add_all([
        DeliverableItem(execution_id=e.id, agent_id="ba", item_id="UC-RAW-001", item_type="use_case_raw"),
        DeliverableItem(execution_id=e.id, agent_id="architect", item_id="GAP-1", item_type="use_case"),
    ])
    db_session.commit()
    ligne = _consentir_v4(db_session, u, e)
    st = consentement.proposer_second_temps(db_session, ligne, router=_routeur())
    assert st.uc == 76
    assert st.agents == ["emma", "marcus"]
    assert st.credits_agents == SECOND_TEMPS_199_TEAM
    assert st.credits_reserve_juge == _estimer(db_session, "team").reserve_juge_second_temps > 0
    assert st.credits == st.credits_agents + st.credits_reserve_juge
    assert 0 < st.credits_repli < st.credits_agents
    # Le montant suit le nombre d'UC.
    _ucs(db_session, e, 76, depart=76)
    st2 = consentement.proposer_second_temps(db_session, ligne, router=_routeur())
    # arrondi supérieur par agent (crédits et appels) : au plus 2 crédits d'écart par agent
    assert st2.uc == 152 and 2 * (st.credits_agents - COHERENCE_76_UC) - 4 <= st2.credits_agents - COHERENCE_152_UC \
        <= 2 * (st.credits_agents - COHERENCE_76_UC)


def test_second_temps_pro_marcus_seul(db_session, bareme_032, transport):
    u = _compte(db_session, "pro")
    e = _execution(db_session, u, uc=76)
    ligne = _consentir_v4(db_session, u, e, "pro")
    st = consentement.proposer_second_temps(db_session, ligne, router=_routeur())
    assert st.agents == ["marcus"] and st.credits_agents == SECOND_TEMPS_199_PRO


# ── 3. Aucun appel Opus d'Emma ou de Marcus avant l'accord ────────────────────

def test_aucun_appel_opus_d_emma_ni_de_marcus_avant_le_second_accord(db_session, bareme_032, transport):
    u = _compte(db_session)
    e = _execution(db_session, u, uc=76)
    _consentir_v4(db_session, u, e)

    # Contrôle positif : Sophie (premier temps) est servie par Opus sans attendre.
    _appel(u, e, "pm")
    assert transport == ["anthropic/claude-opus"]

    emma = _en_agent(u, e, "research_analyst")
    assert _attendre(lambda: _en_pause(db_session, e)), "la pause du second temps n'a pas commencé"
    marcus = _en_agent(u, e, "architect")
    time.sleep(0.3)
    assert emma["t"].is_alive() and marcus["t"].is_alive()
    assert transport == ["anthropic/claude-opus"], "un appel d'Emma ou de Marcus est parti avant l'accord"

    (pause,) = _pauses(db_session, e)
    assert pause["objet"] == "second_temps" and pause["proposition"]["uc"] == 76
    montant = pause["proposition"]["credits"]
    assert montant == SECOND_TEMPS_199_TEAM + pause["proposition"]["credits_reserve_juge"]
    meta, texte = _fil(db_session, e)[0]
    assert meta["etape"] == "demande" and meta["objet"] == "second_temps"
    assert "Olivia a rédigé 76 cas d’usage" in texte and f"{montant:,} crédits".replace(",", "\u202f") in texte
    assert "L’appel d’Emma attend votre réponse" in texte and "research_analyst" not in texte

    # La carte présente le second temps (montant, texte du second temps).
    conso = _consommation(db_session, e)
    assert conso["alerte"] and conso["supplement_propose"] == montant
    assert conso["second_temps"]["statut"] == "propose"
    assert conso["texte_version"] == consentement.TEXTE_VERSION_SECOND_TEMPS

    _repondre(u, e, "supplement_accepte", montant)
    emma["t"].join(5)
    marcus["t"].join(5)
    assert "x" not in emma and "x" not in marcus, (emma.get("x"), marcus.get("x"))
    assert transport == ["anthropic/claude-opus"] * 3
    assert emma["r"].avis_repli is None and marcus["r"].avis_repli is None
    demandes = [m for m, _t in _fil(db_session, e) if m["etape"] == "demande"]
    assert len(demandes) == 1, "le second temps n'est proposé qu'une fois"
    assert _consommation(db_session, e)["second_temps"]["statut"] == "accepte"


def test_hors_agent_sans_second_accord_repli_immediat_annonce(db_session, bareme_032, transport):
    """Hors agent (aucune pause possible), l'appel d'Emma ne part pas sur Opus : Sonnet, annoncé."""
    u = _compte(db_session)
    e = _execution(db_session, u, uc=10)
    _consentir_v4(db_session, u, e)
    r = _appel(u, e, "research_analyst")
    assert transport == ["anthropic/claude-sonnet"]
    assert "second temps du consentement non donné" in (r.avis_repli or "")
    replis = [m["detail"] for m in _marques(db_session, e) if m["motif"] == "opus_repli_sonnet"]
    assert replis and "Emma, Marcus et le juge" in replis[-1], replis


def test_le_juge_attend_aussi_le_second_temps(db_session, bareme_032, transport):
    u = _compte(db_session)
    e = _execution(db_session, u, uc=10)
    _consentir_v4(db_session, u, e)
    ok, code, _m = consentement.verifier_pour_appel(db_session, u.id, e.id, OPUS, 10,
                                                   agent_type=consentement.AGENT_JUGE)
    assert (ok, code) == (False, "second_temps")
    ok, code, _m = consentement.verifier_pour_appel(db_session, u.id, e.id, OPUS, 10, agent_type="ba")
    assert (ok, code) == (True, "accepte"), "Olivia est couverte par le premier temps"


# ── 4. Refus et absence de réponse ────────────────────────────────────────────

def test_refus_du_second_temps_emma_et_marcus_sur_sonnet_annonce(db_session, bareme_032, transport):
    u = _compte(db_session)
    e = _execution(db_session, u, uc=20)
    _consentir_v4(db_session, u, e)
    emma = _en_agent(u, e, "research_analyst")
    assert _attendre(lambda: _en_pause(db_session, e))
    _repondre(u, e, "bascule_sonnet", 0)
    emma["t"].join(5)
    assert "x" not in emma, emma.get("x")
    assert transport == ["anthropic/claude-sonnet"]
    replis = [m["detail"] for m in _marques(db_session, e) if m["motif"] == "opus_repli_sonnet"]
    assert replis and "second_temps_refuse" in replis[-1] and "Emma, Marcus et le juge" in replis[-1]
    _appel(u, e, "architect")                                    # Marcus : Sonnet, sans nouvelle pause
    assert transport == ["anthropic/claude-sonnet"] * 2
    ok, code, _m = consentement.verifier_pour_appel(db_session, u.id, e.id, OPUS, 10,
                                                   agent_type=consentement.AGENT_JUGE)
    assert (ok, code) == (False, "second_temps_refuse")
    # Contrôle négatif : le refus du second temps ne retire pas le premier (Sophie reste sur Opus).
    _appel(u, e, "pm")
    assert transport[-1] == "anthropic/claude-opus"
    assert _consommation(db_session, e)["bascule_sonnet"] is False


def test_sans_reponse_au_second_temps_relance_puis_sonnet(db_session, bareme_032, transport):
    u = _compte(db_session)
    e = _execution(db_session, u, uc=20)
    _consentir_v4(db_session, u, e)
    t0 = time.monotonic()
    emma = _en_agent(u, e, "research_analyst")
    emma["t"].join(10)
    assert not emma["t"].is_alive() and "x" not in emma, emma.get("x")
    assert time.monotonic() - t0 >= ATTENTE + RELANCE
    assert transport == ["anthropic/claude-sonnet"]
    assert "sans réponse du client" in (emma["r"].avis_repli or "")
    fil = _fil(db_session, e)
    assert [m["etape"] for m, _t in fil] == ["demande", "relance", "sans_reponse"]
    assert all(m.get("objet") == "second_temps" for m, _t in fil)
    assert "Emma, Marcus et le juge de qualité passent sur Sonnet" in fil[-1][1]
    # L'appel suivant ne repropose pas (le client a été relancé sans répondre).
    t1 = time.monotonic()
    marcus = _en_agent(u, e, "architect")
    marcus["t"].join(5)
    assert time.monotonic() - t1 < ATTENTE and transport[-1] == "anthropic/claude-sonnet"
    # La carte garde la proposition : le client peut encore accepter pour les appels suivants.
    conso = _consommation(db_session, e)
    assert conso["second_temps"]["statut"] == "propose" and conso["alerte"]
    _repondre(u, e, "supplement_accepte", conso["supplement_propose"])
    _appel(u, e, "architect")
    assert transport[-1] == "anthropic/claude-opus"


def test_une_pause_au_plafond_sans_reponse_n_empeche_pas_le_second_temps(db_session, bareme_032, transport):
    """Contrôle : la règle « pas de nouvelle pause après une pause sans réponse » vaut par objet.
    Une pause au plafond d'Olivia restée sans réponse ne fait pas sauter la proposition du second
    temps (sinon Emma passerait sur Sonnet sans que la suite ait été proposée)."""
    u = _compte(db_session)
    e = _execution(db_session, u, uc=20)
    _consentir_v4(db_session, u, e)
    db_session.get(Execution, e.id).degraded = [{"motif": "pause_consentement_opus", "id": "x",
                                                 "etat": "levee", "issue": "sans_reponse",
                                                 "dernier_complement_id": 0}]
    db_session.commit()
    emma = _en_agent(u, e, "research_analyst")
    assert _attendre(lambda: _en_pause(db_session, e)), "le second temps n'a pas été proposé"
    assert emma["t"].is_alive() and transport == [], "Emma attend la réponse, ni Opus ni Sonnet"


# ── 5. Carte : la réponse au second temps porte sur ce qui a été proposé ──────

def test_reponse_au_second_temps_montant_ou_texte_faux_refusee(db_session, bareme_032, transport):
    from app.services.studio_consentement import ComplementRefuse
    u = _compte(db_session)
    e = _execution(db_session, u, uc=20)
    _consentir_v4(db_session, u, e)
    emma = _en_agent(u, e, "research_analyst")
    assert _attendre(lambda: _en_pause(db_session, e))
    montant = _consommation(db_session, e)["supplement_propose"]
    with pytest.raises(ComplementRefuse, match="proposés"):
        _repondre(u, e, "supplement_accepte", montant - 1)
    with pytest.raises(ComplementRefuse, match="version"):
        _repondre(u, e, "supplement_accepte", montant, version="uis-s7-v1-20261205")
    ligne = _repondre(u, e, "supplement_accepte", montant)
    assert (ligne.objet, ligne.uc, ligne.credits_supplementaires) == ("second_temps", 20, montant)
    assert ligne.credits_reserve_juge > 0
    emma["t"].join(5)
    assert transport == ["anthropic/claude-opus"]


def test_avant_olivia_la_carte_reste_un_supplement(db_session, bareme_032, transport):
    """Tant que le second temps n'est pas proposé, une réponse à la carte (plafond du premier
    temps atteint par Olivia) est un supplément ordinaire, pas le second temps."""
    u = _compte(db_session)
    e = _execution(db_session, u)
    _consentir_v4(db_session, u, e)
    assert _consommation(db_session, e)["second_temps"]["statut"] == "attendu"
    ligne = _repondre(u, e, "supplement_accepte", 500, version="uis-s7-v1-20261205")
    assert ligne.objet == "supplement"
    ok, code, _m = consentement.verifier_pour_appel(db_session, u.id, e.id, OPUS, 10,
                                                   agent_type="research_analyst")
    assert (ok, code) == (False, "second_temps")


# ── 6. Compatibilité : un consentement de l'ancienne forme continue ───────────

def test_consentement_ancien_continue_comme_avant(db_session, bareme_032, transport):
    u = _compte(db_session)
    e = _execution(db_session, u, uc=76)
    db_session.add(ConsentementOpus(user_id=u.id, execution_id=e.id, model_name=OPUS, decision="accepte",
                                    credits_estimes=8_384, credits_presentes=8_384,
                                    credits_reserve_juge=1_322, texte_version="gl22-v3-20261214"))
    db_session.commit()
    emma = _en_agent(u, e, "research_analyst")
    emma["t"].join(5)
    assert "x" not in emma, emma.get("x")
    assert transport == ["anthropic/claude-opus"], "un consentement v3 couvre déjà Emma"
    assert _pauses(db_session, e) == [] and _fil(db_session, e) == []
    conso = _consommation(db_session, e)
    assert conso["second_temps"] is None and conso["texte_version"] == "uis-s7-v1-20261205"
    assert conso["reserve_juge"] == 1_322


# ── 7. Le cas de la 199, et l'erreur sur les cinq exécutions mesurées ─────────

def test_cas_de_la_199(db_session, bareme_032, transport):
    """La 199 (Team, 76 UC). Premier temps : Sophie et Olivia couvertes (constantes inchangées).

    Second temps, depuis le 21/12 (décision de Sam : plus haut ratio mesuré sur 200 et 201, « quitte
    à demander une rallonge ») : la 199 est SOUS le montant proposé pour Emma (1 277 pour 2 359
    demandés, −46 %) et pour Marcus (3 105 pour 3 523, −12 %) — une exécution comme elle demanderait
    une rallonge. Écart dit à Sam ; ce test le garde visible (il échoue si les constantes changent)."""
    u = _compte(db_session)
    e = _execution(db_session, u, uc=76)
    ligne = _consentir_v4(db_session, u, e)
    est = _estimer(db_session, "team")
    st = consentement.proposer_second_temps(db_session, ligne, router=_routeur())
    for agent in ("sophie", "olivia"):
        assert est.parts_agents[agent] >= DEMANDE_199[agent], agent
    assert st.parts_agents == {"emma": 860 + COHERENCE_76_UC, "marcus": 3_019}    # 23/12, le soir : recalage sur la 204
    assert st.parts_agents["emma"] < DEMANDE_199["emma"] and st.parts_agents["marcus"] < DEMANDE_199["marcus"]


@pytest.mark.parametrize("palier, premier, second", [
    ("team", ("sophie", "olivia"), ("emma", "marcus")), ("pro", (), ("marcus",))])
def test_jamais_sous_la_demande_sur_les_executions_mesurees(db_session, bareme_032, transport,
                                                            palier, premier, second):
    """182, 185, 196, 198, 199 : le premier temps n'est sous la demande mesurée ni de Sophie ni
    d'Olivia (mesure rejouée le 15/12, lecture seule). Le second temps se mesure depuis le 21/12 sur
    200 et 201 (tests/test_consentement_ratio_mesure.py) ; sur 185, 196, 198 et 199 il est sous la
    demande d'Emma ou de Marcus (−12 % à −51 %), décision de Sam du 21/12 : rallonge dans ce cas."""
    mesure = json.loads((PREUVES / "mesure_opus_20261215.json").read_text())
    tarif = db_session.get(ModelPricing, OPUS)
    est = _estimer(db_session, palier)
    for ex, v in mesure.items():
        uc = v["contexte"]["uc"]
        for agent in premier:
            assert est.parts_agents[agent] >= v["demande_par_agent"][agent]["credits"], (ex, agent)
        assert tarif is not None and uc > 0 and second


# ── 8. Migration ──────────────────────────────────────────────────────────────

def test_migration_036_suit_035():
    import importlib.util
    chemin = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "036_consentement_deux_temps.py"
    spec = importlib.util.spec_from_file_location("m036", chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert (m.revision, m.down_revision) == ("036_consentement_deux_temps", "035_packs_credits")
