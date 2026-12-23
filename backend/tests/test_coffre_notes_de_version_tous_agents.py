"""Notes de version dans le coffre : lues par tous les agents (demande de Sam du 23/12/2026).

Le 23/12, les notes de version Winter '27 et Spring '27 (preview) entrent dans le coffre, domaines
« release-notes-winter27 » et « release-notes-spring27-preview ». En mode coffre / mixte, chaque agent
ne lit que les domaines de `DOMAINES_PAR_AGENT` : aucun ne couvrait les notes de version, et Marcus,
Jordan, Diego… ne les auraient jamais vues. Le mode coffre+rag (studio) n'a pas ce filtre.
"""
import re

import pytest

from app.services import coffre_service as c

DOMAINES_RN = ("release-notes-winter27", "release-notes-spring27-preview")


@pytest.mark.parametrize("agent", sorted(c.DOMAINES_PAR_AGENT))
@pytest.mark.parametrize("domaine", DOMAINES_RN)
def test_chaque_agent_filtre_lit_les_notes_de_version(agent, domaine):
    assert re.search(c.DOMAINES_PAR_AGENT[agent], domaine, re.I), (agent, domaine)


@pytest.mark.parametrize("agent", sorted(c.DOMAINES_PAR_AGENT))
def test_le_filtre_garde_son_sens(agent):
    # Contrôle négatif : le filtre n'est pas devenu « tout le coffre » (mesure du 04/12, rapport §K2).
    assert not re.search(c.DOMAINES_PAR_AGENT[agent], "ios-mobile-sdk", re.I)


FICHE_RN = """---
titre: "{titre}"
type: "feature"
domaine: "{domaine}"
release: "{release}"
noms_api: []
verification: "ok"
---
# {titre}

## Essentials
{essentiel}

## Facts
- {essentiel}
"""


@pytest.fixture
def coffre_rn(tmp_path, monkeypatch):
    d = tmp_path / "coffre"
    d.mkdir()
    (d / "release-notes-spring27-preview-flow-x.md").write_text(FICHE_RN.format(
        titre="Orchestrate Flow Approvals with Parallel Stages", domaine="release-notes-spring27-preview",
        release="Spring '27 (preview)", essentiel="Flow approvals run parallel stages."))
    (d / "release-notes-winter27-flow-y.md").write_text(FICHE_RN.format(
        titre="Debug Flow Approvals Faster", domaine="release-notes-winter27",
        release="Winter '27", essentiel="Flow approvals debug panel shows stages."))
    monkeypatch.delenv("DH_COFFRE_DIR", raising=False)
    monkeypatch.setenv("DH_COFFRE_PATH", str(d))
    c.reinitialiser()
    yield d
    c.reinitialiser()


def test_marcus_trouve_les_notes_de_version_et_la_preview_est_dite(coffre_rn):
    res = {r.nom: r for r in c.rechercher("flow approvals stages", 5, "architect")}
    assert set(res) == {"release-notes-spring27-preview-flow-x", "release-notes-winter27-flow-y"}
    assert "Spring '27 (preview)" in res["release-notes-spring27-preview-flow-x"].extrait
    # Contrôle négatif : une fiche de la release en production n'est pas marquée preview.
    assert "preview" not in res["release-notes-winter27-flow-y"].extrait.lower()
