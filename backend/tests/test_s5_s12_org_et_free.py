"""S5 (lecture de l'org) et S12 (Free à 300) — 23/12/2026. Réponses de `sf` relevées sur l'org de la 204."""
import importlib.util
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import lecture_org
from app.services.pm_orchestrator_service_v2 import PMOrchestratorServiceV2
from tests.test_etat_des_lieux_oauth import JETON, _etat_des_lieux, _FauxSf, org_b  # noqa: F401
from tests.test_oauth_mydomain import dns  # noqa: F401

RACINE = Path(__file__).resolve().parents[1]
OBJETS = ["Account", "Case", "AIApplication", "Vehicule__c", "Param__mdt"]
ORGANISATION = {"records": [{"attributes": {"type": "Organization"}, "OrganizationType": "Developer Edition",
                             "IsSandbox": False, "InstanceName": "CAN96"}], "totalSize": 1, "done": True}


class SfReel(_FauxSf):
    """Comme le CLI 2.113.6 : option inconnue refusée, `org display` sans édition."""

    def __init__(self, organisation=ORGANISATION, objets=None, **k):
        super().__init__(**k)
        self.organisation, self.objets = organisation, objets

    async def __call__(self, args, timeout=30, env=None):
        r = await super().__call__(args, timeout, env)
        cp = lambda code, corps, err="": subprocess.CompletedProcess(args, code, json.dumps(corps) if corps else "", err)  # noqa: E731
        if r.returncode:
            return r
        if args[:3] == ["sf", "sobject", "list"]:
            if "--sobject-type" in args:
                return cp(2, None, "Nonexistent flag: --sobject-type\\nSee more help with --help")
            return self.objets or cp(0, {"status": 0, "result": OBJETS})
        if args[:3] == ["sf", "data", "query"]:
            return cp(0, {"status": 0, "result": self.organisation}) if self.organisation else cp(1, {"message": f"Bearer {JETON} refusé"})
        if args[:3] == ["sf", "org", "display"]:
            corps = json.loads(r.stdout)
            corps["result"].pop("edition", None)
            return cp(0, corps)
        return r


def lire(sf, projet):
    moi = SimpleNamespace(_run_sfdx_async=sf, db=None, _save_deliverable=lambda **k: True,
                          _create_metadata_summary=lambda md: PMOrchestratorServiceV2._create_metadata_summary(None, md))
    r = _etat_des_lieux(moi, projet)
    assert r["success"] is True, r
    return r["summary"], r["full_metadata"]


def test_edition_et_objets_lus(org_b):  # noqa: F811
    s, m = lire(SfReel(), org_b.projet)
    assert (s["total_objects"], s["custom_objects"], s["custom_object_count"]) == (5, ["Vehicule__c"], 1)
    assert (s["org_edition"], s["org_type"], s["is_sandbox"]) == ("Developer Edition", "CAN96", False)
    assert "not_read" not in s and "lectures_en_echec" not in m


def test_echec_dit_jamais_zero_objet(org_b):  # noqa: F811
    refus = subprocess.CompletedProcess([], 1, "", "ECONNRESET")
    s, m = lire(SfReel(organisation=None, objets=refus), org_b.projet)
    assert s["total_objects"] is None and s["custom_object_count"] is None and m["objects"] is None
    assert s["org_edition"] == "not read"
    echecs = set(m["lectures_en_echec"])
    assert {"objets", "édition"} <= echecs and "ECONNRESET" in s["not_read"]
    # 29/12 : chaque rubrique de l'inventaire refusée est dite aussi, aucune n'est prise pour une absence.
    assert {c for c in echecs if not c.startswith("inventaire, ")} == {"objets", "édition"} and len(m["inventaire"]["non_lu"]) > 10
    assert JETON not in json.dumps([s, m])


def test_org_vraiment_vide_reste_zero(org_b):  # noqa: F811
    vide = subprocess.CompletedProcess([], 0, json.dumps({"result": []}), "")
    s, _ = lire(SfReel(objets=vide), org_b.projet)
    assert s["total_objects"] == 0 and "not_read" not in s


@pytest.mark.parametrize("retour", [
    subprocess.CompletedProcess([], 0, "pas du json", ""), subprocess.CompletedProcess([], 0, '{"result": {}}', "")])
def test_reponse_illisible_est_un_echec(retour):
    assert lecture_org.resultat(retour, list) == (None, "réponse illisible")


def test_les_1700_objets_standard_ne_chassent_pas_les_champs():
    """Avec la liste enfin lue, 45 Ko de noms standard pousseraient `object_fields` hors du plafond."""
    from agents.roles.salesforce_solution_architect import preparer_metadonnees_as_is
    champs = {"Case": [{"name": f"Champ_{i}__c", "type": "string", "label": "x" * 60} for i in range(300)]}
    noms = [f"ObjetStandardAvecUnNomLong{i}" for i in range(1740)] + ["Vehicule__c"]
    texte = preparer_metadonnees_as_is(json.dumps({"org_info": {}, "objects": noms, "object_fields": champs}))
    assert "Champ_299__c" in texte and "TRONQUE" not in texte
    lu = json.loads(texte)["objects"]
    assert lu == {"custom": ["Vehicule__c"], "standard_count": 1740}
    # Contrôle : objets pas lus → dit tel quel, pas « 0 ».
    assert json.loads(preparer_metadonnees_as_is(json.dumps({"objects": None})))["objects"] is None


# ── S12 ─────────────────────────────────────────────────────────────────────

def test_migration_040_free_a_300(db_session):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text

    from app.models.credit import TierConfig
    spec = importlib.util.spec_from_file_location("m040", RACINE / "alembic/versions/040_free_300_credits_jour.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.down_revision == "039_modeles_5_6"
    for nom, plafond in (("free", 50), ("pro", None), ("team", None)):
        db_session.add(TierConfig(tier_name=nom, monthly_credits=1, daily_credits_cap=plafond, price_eur_monthly=1, description=nom))
    db_session.commit()
    lire_ = lambda: {t: (c, d) for t, c, d in db_session.execute(text("SELECT tier_name, daily_credits_cap, description FROM tier_config"))}  # noqa: E731
    with Operations.context(MigrationContext.configure(db_session.connection())):
        m.upgrade()
        apres = lire_()
        assert apres["free"][0] == 300 and "300" in apres["free"][1]
        assert (apres["pro"], apres["team"]) == ((None, "pro"), (None, "team"))
        m.downgrade()
        assert lire_()["free"][0] == 300  # la production y était déjà avant la migration


def test_une_seule_tete_de_migration():
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    c = Config()
    c.set_main_option("script_location", str(RACINE / "alembic"))
    assert ScriptDirectory.from_config(c).get_heads() == ["040_free_300_credits_jour"]
