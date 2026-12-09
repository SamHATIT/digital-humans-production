"""Mission parallélisme dans les phases du SDS (09/12/2026) — le mécanisme commun
(`app/services/parallele.py`), pour ses deux exécuteurs (coroutines et fils).

Chaque propriété exigée par la fiche (§2.2, §2.4) a son test :
plafond respecté (concurrence mesurée), amorce terminée avant le départ des autres, ordre des
résultats = ordre d'entrée quel que soit l'ordre d'achèvement, échec isolé et tracé, troncature
qui arrête les tâches en attente, plafond invalide refusé, plafond 1 = série dans le contexte de
l'appelant. Contrôle négatif : le test de concurrence échoue si l'on exécute en série.
"""
import asyncio
import contextvars
import logging
import threading
import time

import pytest

from app.services import parallele, troncature


class Sonde:
    """Mesure la concurrence réelle et la chronologie (thread-safe)."""

    def __init__(self):
        self.verrou = threading.Lock()
        self.en_cours = 0
        self.max = 0
        self.evenements = []  # (instant, "debut"|"fin", indice)

    def debut(self, i):
        with self.verrou:
            self.en_cours += 1
            self.max = max(self.max, self.en_cours)
            self.evenements.append((time.monotonic(), "debut", i))

    def fin(self, i):
        with self.verrou:
            self.en_cours -= 1
            self.evenements.append((time.monotonic(), "fin", i))

    def instant(self, quoi, i):
        return next(t for t, q, j in self.evenements if q == quoi and j == i)


def _duree(i, n):
    # Achèvement en ordre inverse de l'entrée : la dernière tâche est la plus courte.
    return 0.01 + 0.01 * (n - i)


def _taches_async(sonde, n, echouer=None, tronquer=None):
    def fabrique(i):
        async def tache():
            sonde.debut(i)
            try:
                await asyncio.sleep(_duree(i, n))
                if tronquer is not None and i == tronquer:
                    raise troncature.SortieTronqueeError(f"lot {i} tronqué")
                if echouer is not None and i == echouer:
                    raise RuntimeError(f"lot {i} en panne")
                return f"r{i}"
            finally:
                sonde.fin(i)
        return tache
    return [fabrique(i) for i in range(n)]


def _taches_fils(sonde, n, echouer=None, tronquer=None):
    def fabrique(i):
        def tache():
            sonde.debut(i)
            try:
                time.sleep(_duree(i, n))
                if tronquer is not None and i == tronquer:
                    raise troncature.SortieTronqueeError(f"lot {i} tronqué")
                if echouer is not None and i == echouer:
                    raise RuntimeError(f"lot {i} en panne")
                return f"r{i}"
            finally:
                sonde.fin(i)
        return tache
    return [fabrique(i) for i in range(n)]


def _executer(mode, taches, plafond, **kw):
    if mode == "async":
        return asyncio.run(parallele.executer(taches, plafond, nom="test", **kw))
    return parallele.executer_fils(taches, plafond, nom="test", **kw)


def _taches(mode, sonde, n, **kw):
    return (_taches_async if mode == "async" else _taches_fils)(sonde, n, **kw)


MODES = ["async", "fils"]


@pytest.mark.parametrize("mode", MODES)
def test_plafond_respecte_et_atteint(mode):
    sonde = Sonde()
    issues = _executer(mode, _taches(mode, sonde, 9), 4)
    assert all(i.ok for i in issues)
    assert sonde.max == 4, f"concurrence maximale mesurée {sonde.max}, plafond 4"


@pytest.mark.parametrize("mode", MODES)
def test_controle_negatif_en_serie_la_concurrence_vaut_un(mode):
    """Contrôle négatif (règle 2) : la même mesure, en série, donne 1. Le test précédent
    échouerait donc si l'exécuteur tournait en série sous un plafond 4."""
    sonde = Sonde()
    _executer(mode, _taches(mode, sonde, 9), 1)
    assert sonde.max == 1
    with pytest.raises(AssertionError):
        assert sonde.max == 4


@pytest.mark.parametrize("mode", MODES)
def test_amorce_terminee_avant_le_depart_des_autres(mode):
    # Suite du 09/12 au soir : l'amorce est explicite (« debut ») ; sans signal de début, elle dure
    # jusqu'à la fin de la première tâche (tests/test_parallele_amorce_debut.py porte le signal).
    sonde = Sonde()
    _executer(mode, _taches(mode, sonde, 6), 4, amorce="debut")
    fin_amorce = sonde.instant("fin", 0)
    for i in range(1, 6):
        assert sonde.instant("debut", i) >= fin_amorce, f"tâche {i} partie avant la fin de l'amorce"


@pytest.mark.parametrize("mode", MODES)
def test_sans_amorce_les_premieres_partent_ensemble(mode):
    """Contrôle négatif de l'amorce : sans elle, la tâche 2 part avant la fin de la tâche 1."""
    sonde = Sonde()
    _executer(mode, _taches(mode, sonde, 6), 4)  # défaut : aucune amorce
    assert sonde.instant("debut", 1) < sonde.instant("fin", 0)


@pytest.mark.parametrize("mode", MODES)
def test_ordre_des_resultats_egal_ordre_d_entree(mode):
    sonde = Sonde()
    issues = _executer(mode, _taches(mode, sonde, 8), 4)
    fins = [j for _, q, j in sonde.evenements if q == "fin"]
    assert fins != sorted(fins), "les tâches doivent finir dans le désordre pour que le test prouve"
    assert [i.valeur for i in issues] == [f"r{i}" for i in range(8)]
    assert [i.indice for i in issues] == list(range(8))


@pytest.mark.parametrize("mode", MODES)
def test_echec_isole_et_trace(mode, caplog):
    sonde = Sonde()
    with caplog.at_level(logging.ERROR, logger="app.services.parallele"):
        issues = _executer(mode, _taches(mode, sonde, 6, echouer=2), 4, noms=[f"lot {i}" for i in range(6)])
    assert [i.ok for i in issues] == [True, True, False, True, True, True]
    assert isinstance(issues[2].erreur, RuntimeError)
    assert all(i.lancee for i in issues), "un échec ordinaire n'empêche pas les autres de partir"
    assert "lot 2" in caplog.text and "en panne" in caplog.text
    assert isinstance(parallele.premiere_erreur(issues), RuntimeError)


@pytest.mark.parametrize("mode", MODES)
def test_troncature_arrete_les_taches_en_attente(mode):
    sonde = Sonde()
    # Plafond 2, amorce 0 ; la tâche 1 est tronquée : 2 est déjà partie avec elle, 3.. attendent.
    issues = _executer(mode, _taches(mode, sonde, 8, tronquer=1), 2)
    assert isinstance(issues[1].erreur, troncature.SortieTronqueeError)
    non_lancees = [i.indice for i in issues if not i.lancee]
    assert non_lancees, "au moins une tâche en attente ne doit pas démarrer"
    lancees = {j for _, q, j in sonde.evenements if q == "debut"}
    assert lancees.isdisjoint(non_lancees)
    assert all(isinstance(issues[j].erreur, parallele.TacheNonLancee) for j in non_lancees)
    assert isinstance(parallele.premiere_erreur(issues), troncature.SortieTronqueeError)


@pytest.mark.parametrize("mode", MODES)
def test_troncature_de_l_amorce_n_en_lance_aucune_autre(mode):
    sonde = Sonde()
    issues = _executer(mode, _taches(mode, sonde, 5, tronquer=0), 4, amorce="debut")
    assert [i.lancee for i in issues] == [True, False, False, False, False]


@pytest.mark.parametrize("mode", MODES)
def test_arreter_sur_toute_exception(mode):
    """Les boucles où tout échec était fatal (WBS, section 3) passent `arreter_sur=(Exception,)`."""
    sonde = Sonde()
    issues = _executer(mode, _taches(mode, sonde, 6, echouer=0), 4, arreter_sur=(Exception,), amorce="debut")
    assert [i.lancee for i in issues] == [True] + [False] * 5


@pytest.mark.parametrize("mode", MODES)
def test_plafond_un_appelle_en_serie_dans_l_ordre(mode):
    sonde = Sonde()
    issues = _executer(mode, _taches(mode, sonde, 5), 1)
    assert [j for _, q, j in sonde.evenements if q == "debut"] == list(range(5))
    assert sonde.max == 1 and [i.valeur for i in issues] == [f"r{i}" for i in range(5)]


def test_plafond_un_fils_reste_dans_le_fil_de_l_appelant():
    fils = []
    parallele.executer_fils([lambda: fils.append(threading.get_ident())] * 3, 1, nom="t")
    assert set(fils) == {threading.get_ident()}


def test_fils_le_contexte_de_l_appelant_suit_chaque_tache():
    cle = contextvars.ContextVar("cle", default=None)
    cle.set("appelant")
    vus = parallele.executer_fils([lambda: cle.get()] * 5, 3, nom="t")
    assert [i.valeur for i in vus] == ["appelant"] * 5


def test_fils_une_troncature_signalee_dans_une_tache_remonte_au_registre_de_l_appelant():
    """Le registre F1.1 de `_run_agent` doit recevoir une coupure signalée depuis un fil."""
    def tache():
        troncature.signaler({"agent_type": "architect", "stop_reason": "max_tokens"})
        return 1
    with troncature.registre() as reg:
        parallele.executer_fils([tache] * 4, 4, nom="t")
    assert len(reg) == 4


@pytest.mark.parametrize("brut", ["0", "-1", "deux", "1.5", " 4x"])
@pytest.mark.parametrize("phase", sorted(parallele.VARIABLES_PLAFOND))
def test_plafond_invalide_refuse(monkeypatch, phase, brut):
    monkeypatch.setenv(parallele.VARIABLES_PLAFOND[phase], brut)
    with pytest.raises(ValueError, match=parallele.VARIABLES_PLAFOND[phase]):
        parallele.plafond(phase)
    with pytest.raises(ValueError):
        parallele.verifier_plafonds()


def test_plafond_par_defaut_et_lu(monkeypatch):
    for v in parallele.VARIABLES_PLAFOND.values():
        monkeypatch.delenv(v, raising=False)
    assert parallele.verifier_plafonds() == {"uc": 4, "wbs": 4, "sections": 4}
    monkeypatch.setenv("DH_CONCURRENCE_WBS", "8")
    assert parallele.plafond("wbs") == 8


def test_phase_inconnue_refusee():
    with pytest.raises(KeyError):
        parallele.plafond("olivia")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("valeur", [0, -2, True, 2.0])
def test_plafond_invalide_refuse_par_l_executeur(mode, valeur):
    with pytest.raises(ValueError):
        _executer(mode, [], valeur)


def test_annulation_de_l_appelant_annule_les_taches_en_cours():
    commencees, finies = [], []

    async def longue(i):
        commencees.append(i)
        await asyncio.sleep(5)
        finies.append(i)

    async def principal():
        t = asyncio.ensure_future(parallele.executer(
            [lambda i=i: longue(i) for i in range(4)], 4, nom="t"))
        await asyncio.sleep(0.05)
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t

    asyncio.run(principal())
    assert commencees and not finies


@pytest.mark.parametrize("plafond", [1, 4])
@pytest.mark.parametrize("mode", MODES)
def test_en_ordre_livre_dans_l_ordre_d_entree_au_fil_de_l_eau(mode, plafond):
    sonde = Sonde()
    livrees = []

    def consommer(issue):
        livrees.append((issue.indice, time.monotonic(), threading.get_ident()))

    _executer(mode, _taches(mode, sonde, 7), plafond, en_ordre=consommer)
    assert [i for i, _, _ in livrees] == list(range(7))
    # Au fil de l'eau : la première issue est livrée avant la fin de la dernière tâche.
    assert livrees[0][1] < max(t for t, q, _ in sonde.evenements if q == "fin")
    # Toujours dans le fil de l'appelant (sessions SQLAlchemy non partagées entre fils).
    assert {f for _, _, f in livrees} == {threading.get_ident()}


@pytest.mark.parametrize("mode", MODES)
def test_en_ordre_recoit_aussi_les_echecs_et_les_non_lancees(mode):
    sonde = Sonde()
    livrees = []
    _executer(mode, _taches(mode, sonde, 6, tronquer=1), 2, en_ordre=livrees.append)
    assert [i.indice for i in livrees] == list(range(6))
    assert isinstance(livrees[1].erreur, troncature.SortieTronqueeError)


@pytest.mark.parametrize("mode", MODES)
def test_un_consommateur_qui_leve_arrete_tout(mode):
    sonde = Sonde()

    def consommer(issue):
        if issue.indice == 0:
            raise OSError("base indisponible")

    with pytest.raises(OSError):
        _executer(mode, _taches(mode, sonde, 6), 4, en_ordre=consommer)
