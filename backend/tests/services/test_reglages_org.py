"""Réglages de l'org faits par le BUILD (205 : alertes de 7 h à 16 h, erreurs sans destinataire, groupe vide)."""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services import reglages_org as ro
from app.services.phased_build_executor import PhasedBuildExecutor as P

PARIS = [{"description": '"event": "Quotidien à 07:00 Europe/Paris"'}, {"description": "Europe/Paris pour l'organisation, En cours/En retard"}]


class Org:
    def __init__(self, fuseau="America/Los_Angeles", membres=(), refus=None, admin=True):
        self.fuseau, self.membres, self.refus, self.admin, self.ecrits = fuseau, list(membres), refus, admin, []

    async def check_connection(self):
        return {"connected": True, "username": "a@b.c"} if self.admin else {"connected": False}

    async def requete(self, q):
        r = ([{"Id": "O", "TimeZoneSidKey": self.fuseau}] if "FROM Organization" in q else
             [{"Id": "U", "TimeZoneSidKey": "Europe/Madrid"}] if "FROM User" in q else
             [{"GroupId": g} for g in self.membres] if "FROM GroupMember" in q else
             [{"Id": "G1", "DeveloperName": "Admins"}, {"Id": "G2", "DeveloperName": "Autres"}])
        return {"success": True, "records": r, "error": None}

    async def _e(self, *a):
        self.ecrits.append(a)
        return {"success": not self.refus, "error": self.refus}
    modifier = creer = _e


def _regler(org, prevu="Europe/Paris", email="client@x.fr", service=False, deploi=True):
    d = AsyncMock(return_value={"success": deploi, "error": "refus"})
    return {n["reglage"]: n["statut"] for n in asyncio.run(ro.regler(org, d, prevu, email, service))}, d


@pytest.mark.parametrize("taches, attendu", [
    (PARIS, "Europe/Paris"), ([], None), ([{"description": "Lecture/Ecriture, Desktop/Mobile"}], None),
    (PARIS + [{"description": "America/New_York"}], None), ([{"description": None}], None)])
def test_fuseau_de_la_conception(taches, attendu):
    assert ro.fuseau_prevu(taches) == attendu


def test_org_neuve_reglee():
    org = Org()
    notes, d = _regler(org)
    assert notes == {"fuseau": ro.FAIT, "alertes_erreurs": ro.FAIT}
    assert org.ecrits == [("Organization", "O", {"TimeZoneSidKey": "Europe/Paris"})]
    fichiers = d.await_args[0][0]
    assert any("<email>client@x.fr</email>" in t for t in fichiers.values()) and any("UseApexExceptionEmail>true" in t for t in fichiers.values())


def test_sans_fuseau_prevu_celui_de_l_administrateur():
    org = Org()
    _regler(org, prevu=None)
    assert org.ecrits[0][2] == {"TimeZoneSidKey": "Europe/Madrid"}


def test_deja_a_l_heure_rien_n_est_ecrit():
    org = Org("Europe/Paris")
    assert _regler(org)[0]["fuseau"] == ro.DEJA and org.ecrits == []


def test_org_en_service_jamais_modifiee():
    org = Org()
    notes, d = _regler(org, service=True)
    assert set(notes.values()) == {ro.A_FAIRE} and org.ecrits == []
    d.assert_not_awaited()


def test_echecs_dits():
    assert _regler(Org(refus="droits"))[0]["fuseau"] == ro.ECHEC
    assert _regler(Org(), email=None)[0]["alertes_erreurs"] == ro.ECHEC
    assert _regler(Org(), deploi=False)[0]["alertes_erreurs"] == ro.ECHEC
    assert _regler(Org(admin=False), prevu=None)[0]["fuseau"] == ro.ECHEC


def test_seul_un_groupe_vide_recoit_l_administrateur():
    org = Org(membres=["G2"])
    asyncio.run(ro.peupler_groupes(org, ["Admins", "Autres"]))
    assert org.ecrits == [("GroupMember", {"GroupId": "G1", "UserOrGroupId": "U"})]


def _build(reglages):
    ex, ordre = P(project_id=1, execution_id=205, db=MagicMock()), []
    ex.jordan_service = MagicMock()
    ex.jordan_service.verifier_connexion = AsyncMock(return_value={"connected": True})
    ex.jordan_service.generate_final_package_xml = AsyncMock(return_value={})
    ex.jordan_service.peupler_groupes = AsyncMock(return_value=[])
    ex.jordan_service.regler_l_org = AsyncMock(side_effect=lambda t: ordre.append("reglages") or reglages)
    ex._charger_phases_deployees = MagicMock(return_value={})
    ex._update_phase_status, ex._sauver_phase_deployee, ex._marquer = AsyncMock(), MagicMock(), MagicMock()

    async def phase(*a, **k):
        ordre.append("phase")
        return {"success": True, "aggregated_snapshot": {"files": {"force-app/main/default/groups/Admins.group-meta.xml": "x"}}}
    ex.execute_phase = phase
    r = asyncio.run(ex.execute_build([{"task_id": "1", "task_type": "dev_data_model", "assigned_agent": "Raj", "name": "Objet", "description": "x"}]))
    return ex, r, ordre


def test_reglages_avant_la_premiere_phase_puis_groupes():
    ex, r, ordre = _build([{"reglage": "fuseau", "statut": "a_faire_par_le_client", "detail": "x"}])
    assert ordre == ["reglages", "phase"] and r["success"], r  # un réglage laissé au client n'est pas un échec
    ex.jordan_service.peupler_groupes.assert_awaited_once_with(["Admins"])


def test_reglage_en_echec_dit_a_la_fin():
    _, r, _ = _build([{"reglage": "fuseau", "statut": "echec", "detail": "droits"}])
    assert not r["success"] and "reglage fuseau : droits" in r["error"]


def test_ecriture_gardee():
    from app.services.sfdx_service import SFDXService
    s = SFDXService.__new__(SFDXService)
    s._refuser_ecriture, s._run_command = MagicMock(side_effect=PermissionError("fermé")), AsyncMock()
    with pytest.raises(PermissionError):
        asyncio.run(s.modifier("Organization", "O", {"TimeZoneSidKey": "Europe/Paris"}))
    s._run_command.assert_not_awaited()
