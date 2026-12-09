"""Suite du parallélisme SDS (09/12/2026, soir) — amorce jusqu'au DÉBUT de la réponse.

Décision de Sam (09/12, 18 h 20) : l'amorce n'a de sens que s'il existe une partie commune marquée
pour le cache, et elle n'attend que le début de la réponse du premier appel, pas sa fin (doc
Anthropic, prompt caching : « a cache entry only becomes available after the first response
begins »). Sans partie commune marquée, pas d'amorce.

- mécanisme (`parallele`) : `amorce="debut"` libère les autres tâches au signal de début
  (`signaler_debut_reponse`, émis par le routeur), ou à la fin de la première tâche si aucun signal
  n'arrive ; défaut : aucune amorce ; valeur inconnue refusée ;
- routeur : signal au premier bloc de contenu produit du flux Anthropic quand une partie commune marquée part
  en cache ; signal AVANT l'appel quand aucune partie marquée n'atteint le fournisseur (marqueur
  absent, ou ôté hors Anthropic) : il n'y a alors rien à attendre ;
- boucles : WBS avec amorce au début ; Olivia et section 3 sans amorce.
"""
import asyncio
import threading
import time
from types import SimpleNamespace

import pytest

from app.services import parallele
from tests.test_parallele_mecanisme import MODES, Sonde, _executer, _taches

ATTENTE_FIN = 0.4  # la première tâche signale son début puis tarde à finir


def _taches_signal(mode, sonde, n, signaler=True):
    """Tâche 0 : signale le début (comme le routeur au premier jeton) puis tarde ; les autres sont
    courtes."""
    def fabrique(i):
        if mode == "async":
            async def tache():
                sonde.debut(i)
                try:
                    if i == 0:
                        await asyncio.sleep(0.02)
                        if signaler:
                            sonde.evenements.append((time.monotonic(), "signal", 0))
                            parallele.signaler_debut_reponse()
                        await asyncio.sleep(ATTENTE_FIN)
                    else:
                        await asyncio.sleep(0.01)
                    return i
                finally:
                    sonde.fin(i)
        else:
            def tache():
                sonde.debut(i)
                try:
                    if i == 0:
                        time.sleep(0.02)
                        if signaler:
                            sonde.evenements.append((time.monotonic(), "signal", 0))
                            parallele.signaler_debut_reponse()
                        time.sleep(ATTENTE_FIN)
                    else:
                        time.sleep(0.01)
                    return i
                finally:
                    sonde.fin(i)
        return tache
    return [fabrique(i) for i in range(n)]


# ── Mécanisme ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("mode", MODES)
def test_amorce_debut_libere_les_autres_au_signal_avant_la_fin_de_la_premiere(mode):
    sonde = Sonde()
    issues = _executer(mode, _taches_signal(mode, sonde, 6), 6, amorce="debut")
    assert [i.valeur for i in issues] == list(range(6))
    signal, fin0 = sonde.instant("signal", 0), sonde.instant("fin", 0)
    for i in range(1, 6):
        assert signal <= sonde.instant("debut", i) < fin0, f"tâche {i} : pas partie entre le signal et la fin"
    assert sonde.max == 6, "tous les autres lots partent d'un coup au plafond = nombre de lots"


@pytest.mark.parametrize("mode", MODES)
def test_amorce_debut_attend_le_signal(mode):
    """Avant le signal, aucune autre tâche ne part."""
    sonde = Sonde()
    _executer(mode, _taches_signal(mode, sonde, 4), 4, amorce="debut")
    assert all(sonde.instant("debut", i) >= sonde.instant("signal", 0) for i in range(1, 4))


@pytest.mark.parametrize("mode", MODES)
def test_controle_negatif_sans_signal_les_autres_attendent_la_fin(mode):
    """Contrôle négatif : sans signal de début (fournisseur qui ne le donne pas), l'amorce dure
    jusqu'à la fin de la première tâche — le test précédent échouerait donc si le signal était
    ignoré."""
    sonde = Sonde()
    _executer(mode, _taches_signal(mode, sonde, 4, signaler=False), 4, amorce="debut")
    assert all(sonde.instant("debut", i) >= sonde.instant("fin", 0) for i in range(1, 4))


@pytest.mark.parametrize("mode", MODES)
def test_sans_amorce_par_defaut_tous_partent_ensemble(mode):
    sonde = Sonde()
    _executer(mode, _taches_signal(mode, sonde, 4, signaler=False), 4)
    assert sonde.instant("debut", 1) < sonde.instant("fin", 0)
    assert sonde.max == 4


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("valeur", [True, False, "fin", "", "DEBUT"])
def test_valeur_d_amorce_inconnue_refusee(mode, valeur):
    with pytest.raises(ValueError, match="amorce"):
        _executer(mode, _taches(mode, Sonde(), 3), 3, amorce=valeur)


def test_signal_hors_amorce_sans_effet():
    parallele.signaler_debut_reponse()  # aucune amorce en cours : ne lève pas, ne fait rien


@pytest.mark.parametrize("mode", MODES)
def test_signal_seulement_dans_la_tache_d_amorce(mode):
    """Un signal émis par une autre tâche que l'amorce ne libère rien (contexte propre à l'amorce)."""
    if mode == "async":
        async def t0():
            await asyncio.sleep(0.01)
            return parallele._LIBERER_AMORCE.get() is not None

        async def t1():
            return parallele._LIBERER_AMORCE.get() is not None
        issues = asyncio.run(parallele.executer([t0, t1], 2, nom="t", amorce="debut"))
    else:
        issues = parallele.executer_fils(
            [lambda: parallele._LIBERER_AMORCE.get() is not None,
             lambda: parallele._LIBERER_AMORCE.get() is not None], 2, nom="t", amorce="debut")
    assert [i.valeur for i in issues] == [True, False]
    assert parallele._LIBERER_AMORCE.get() is None


@pytest.mark.parametrize("mode", MODES)
def test_amorce_debut_troncature_avant_signal_n_en_lance_aucune_autre(mode):
    sonde = Sonde()
    issues = _executer(mode, _taches(mode, sonde, 5, tronquer=0), 4, amorce="debut")
    assert [i.lancee for i in issues] == [True, False, False, False, False]


@pytest.mark.parametrize("mode", MODES)
def test_amorce_debut_plafond_respecte(mode):
    """Plafond 3, 7 tâches : la tâche d'amorce occupe une place jusqu'à sa fin."""
    sonde = Sonde()
    _executer(mode, _taches_signal(mode, sonde, 7), 3, amorce="debut")
    assert sonde.max == 3


# ── Routeur ──────────────────────────────────────────────────────────────────

class _Flux:
    """Faux flux Anthropic : un événement de début de message, puis (après `attente`) un jeton,
    puis la fin. Note l'instant de chaque étape."""

    def __init__(self, journal, kw, attente=0.2):
        self.journal, self.kw, self.attente = journal, kw, attente

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def __aiter__(self):
        async def gen():
            self.journal.append("message_start")
            yield SimpleNamespace(type="message_start")
            self.journal.append("premier_bloc")  # premier contenu produit : pré-remplissage fini
            yield SimpleNamespace(type="content_block_start", index=0,
                                  content_block=SimpleNamespace(type="text", text=""))
            yield SimpleNamespace(type="content_block_delta", index=0,
                                  delta=SimpleNamespace(type="text_delta", text="{"))
            await asyncio.sleep(self.attente)
            yield SimpleNamespace(type="content_block_delta", index=0,
                                  delta=SimpleNamespace(type="text_delta", text="}"))
            self.journal.append("fin_du_flux")
        return gen()

    async def get_final_message(self):
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="{}")],
            usage=SimpleNamespace(input_tokens=10, output_tokens=2, cache_read_input_tokens=0,
                                  cache_creation_input_tokens=0),
            stop_reason="end_turn")


def _routeur(monkeypatch, journal):
    from tests.test_ui_lot_b2_requetes_pipeline_reference import _routeur as routeur_b2
    client = SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: _Flux(journal, kw)))
    return routeur_b2(monkeypatch, client)


def _appeler(r, prompt, fournisseur, journal):
    from app.services.llm_router_service import LLMRequest

    async def corps():
        evenement = threading.Event()

        def liberer():
            journal.append("SIGNAL")
            evenement.set()
        jeton = parallele._LIBERER_AMORCE.set(liberer)
        try:
            return await r._call_provider(LLMRequest(prompt=prompt, agent_type="architect",
                                                     max_tokens=100), fournisseur)
        finally:
            parallele._LIBERER_AMORCE.reset(jeton)
    return asyncio.run(corps())


def test_routeur_anthropic_signale_au_premier_bloc_produit_avant_la_fin_du_flux(monkeypatch):
    from app.services.llm_router_service import MARQUEUR_CACHE
    journal = []
    r = _routeur(monkeypatch, journal)
    rep = _appeler(r, "commun" + MARQUEUR_CACHE + "lot", "anthropic/claude-opus", journal)
    assert rep.success, rep.error
    assert journal.count("SIGNAL") == 1
    assert journal.index("message_start") < journal.index("premier_bloc") < journal.index("SIGNAL") \
        < journal.index("fin_du_flux"), journal


def test_routeur_anthropic_sans_marqueur_libere_avant_l_appel(monkeypatch):
    journal = []
    r = _routeur(monkeypatch, journal)
    rep = _appeler(r, "pas de partie commune", "anthropic/claude-opus", journal)
    assert rep.success, rep.error
    assert journal.index("SIGNAL") < journal.index("message_start"), journal


def test_routeur_hors_anthropic_marqueur_ote_libere_avant_l_appel(monkeypatch):
    from app.services.llm_router_service import MARQUEUR_CACHE
    journal = []
    r = _routeur(monkeypatch, journal)

    async def faux_gpu(request, model, provider_name):
        journal.append("appel_gpu")
        assert MARQUEUR_CACHE not in request.prompt
        from app.services.llm_router_service import LLMResponse
        return LLMResponse(content="{}", provider=provider_name, model_id=model, tokens_in=1,
                           tokens_out=1, cost_usd=0.0, latency_ms=1, success=True)
    monkeypatch.setattr(r, "_call_gpu_local", faux_gpu)
    rep = _appeler(r, "commun" + MARQUEUR_CACHE + "lot", "gpu_nemotron/nemotron", journal)
    assert rep.success
    assert journal == ["SIGNAL", "appel_gpu"], journal
