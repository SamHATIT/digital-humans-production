"""§5 mission plateforme Fontanel (16/12/2026) — version Salesforce de référence.

Décision de Sam (16/12/2026, 15 h 08) : « la plateforme prend l'environnement du client s'il
connecte une sandbox, sinon elle prend la dernière version ; c'est du SaaS, les clients ne peuvent
pas rester sur une ancienne ». Pas d'alerte.

Défaut : `config/platform_state.yaml` figé en `Summer 26` / API `67.0` (mis à jour le 13/07),
injecté dans les prompts ; le référentiel du coffre (`app/data/referentiel_sf.json`,
`version_coffre.releases`) dit `Winter '27` (API 68.0).

Règle nom de release → version d'API (explicite, testée sur la table du coffre) :
API = 3 × AA + {Winter : −13, Spring : −12, Summer : −11}. Table : fiche du coffre
`apex-dev-previous-versions-pdfs` (« Previous Version PDFs », API 30.0 Spring '14 → 68.0 Winter '27),
recopiée dans `fixtures/fontanel_versions_api_coffre.txt`.

Aucun appel Salesforce : l'org connectée est un faux lecteur.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import platform_state, version_salesforce as vs

TABLE = [l.split("|") for l in (Path(__file__).parent / "fixtures" / "fontanel_versions_api_coffre.txt")
         .read_text(encoding="utf-8").split("\n") if l.strip()]


@pytest.fixture(autouse=True)
def _propre():
    vs.oublier()
    platform_state._load_state.cache_clear()
    yield
    vs.oublier()
    platform_state._load_state.cache_clear()


def test_regle_release_vers_api_sur_toute_la_table_du_coffre():
    assert len(TABLE) == 39
    for api, release in TABLE:
        assert vs.version_api_de_release(release) == api, release
        assert vs.release_de_version_api(api) == release, api


def test_release_inconnue_refusee():
    for mauvais in ("Autumn '27", "Winter 27", "", "Summer '2026"):
        with pytest.raises(vs.ReleaseInconnue):
            vs.version_api_de_release(mauvais)


class _Projet:
    def __init__(self, connecte):
        self.id = 140
        self.sf_connected = connecte


def test_sans_org_la_derniere_release_du_coffre():
    ref = vs.version_de_reference(projet=None)
    assert (ref.release, ref.api_version, ref.source) == ("Winter '27", "68.0", "coffre")
    ref = vs.version_de_reference(projet=_Projet(False), lecteur_org=lambda p: pytest.fail("aucune org"))
    assert ref.api_version == "68.0"


def test_org_connectee_sa_version():
    ref = vs.version_de_reference(projet=_Projet(True), lecteur_org=lambda p: "66.0")
    assert (ref.release, ref.api_version, ref.source) == ("Spring '26", "66.0", "org")


def test_org_connectee_illisible_erreur_nommee_pas_de_repli():
    def casse(p):
        raise RuntimeError("sf org display : expired access/refresh token")
    with pytest.raises(vs.VersionDeReferenceIntrouvable, match="org"):
        vs.version_de_reference(projet=_Projet(True), lecteur_org=casse)


def test_referentiel_absent_erreur_nommee(monkeypatch, tmp_path):
    from app.services import referentiel_sf
    monkeypatch.setattr(referentiel_sf, "FICHIER", tmp_path / "absent.json")
    referentiel_sf._brut.cache_clear()
    try:
        with pytest.raises(vs.VersionDeReferenceIntrouvable):
            vs.version_de_reference(projet=None)
    finally:
        referentiel_sf._brut.cache_clear()


@pytest.mark.parametrize("contenu", ["{pas du json", json.dumps({"version_coffre": {"releases": []}}),
                                     json.dumps({"version_coffre": {}}), json.dumps({"autre": 1}),
                                     json.dumps({"version_coffre": {"releases": ["Automne '27"]}})])
def test_referentiel_illisible_erreur_nommee(monkeypatch, tmp_path, contenu):
    from app.services import referentiel_sf
    f = tmp_path / "referentiel_sf.json"
    f.write_text(contenu, encoding="utf-8")
    monkeypatch.setattr(referentiel_sf, "FICHIER", f)
    referentiel_sf._brut.cache_clear()
    try:
        with pytest.raises(vs.VersionDeReferenceIntrouvable):
            vs.version_de_reference(projet=None)
    finally:
        referentiel_sf._brut.cache_clear()


def test_le_fichier_ne_porte_plus_de_version_figee():
    import yaml
    brut = (Path(platform_state._YAML_PATH)).read_text(encoding="utf-8")
    etat = yaml.safe_load(brut)["platform_state"]
    assert "api_version" not in etat and "reference_release" not in etat
    assert "67.0" not in brut


def test_le_bloc_injecte_dit_winter_27_et_68():
    bloc = platform_state.apply_platform_state("SYS", "apex_developer")
    assert "PLATFORM STATE (reference: Salesforce Winter '27, API 68.0)" in bloc
    assert "67.0" not in bloc
    assert "Target API version for all generated metadata, Apex and LWC: 68.0" in bloc
    # Les directives toujours vraies restent.
    for d in ("USER MODE by default", "default to WITH SHARING", "SOAP login()",
              "Username-Password OAuth Flow", "data: URIs", "State Managers"):
        assert d in bloc, d
    revue = platform_state.apply_platform_state("SYS", "qa_tester")
    assert "below 68.0" in revue and "67.0" not in revue


def test_le_bloc_suit_l_org_du_projet(monkeypatch):
    monkeypatch.setattr(vs, "_projet_de_l_execution", lambda eid: _Projet(True))
    monkeypatch.setattr(vs, "lire_version_org", lambda p: "66.0")
    bloc = platform_state.apply_platform_state("SYS", "apex_developer", execution_id=200)
    assert "PLATFORM STATE (reference: Salesforce Spring '26, API 66.0)" in bloc
    assert "Apex and LWC: 66.0" in bloc


def test_referentiel_illisible_l_appel_echoue_au_lieu_de_partir_sans_etat(monkeypatch, tmp_path):
    from app.services import referentiel_sf
    monkeypatch.setattr(referentiel_sf, "FICHIER", tmp_path / "absent.json")
    referentiel_sf._brut.cache_clear()
    try:
        with pytest.raises(vs.VersionDeReferenceIntrouvable):
            platform_state.apply_platform_state("SYS", "apex_developer")
    finally:
        referentiel_sf._brut.cache_clear()


def test_build_deploie_dans_la_version_de_reference(monkeypatch):
    from app.services.sf_admin_service import SFAdminService
    monkeypatch.setattr(vs, "_projet_de_l_execution", lambda eid: None)
    assert SFAdminService._version_api() == "68.0"
