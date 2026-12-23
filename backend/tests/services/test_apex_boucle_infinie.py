"""23/12/2026 — `sanitize_apex_code` figeait le BUILD : boucle sans fin sur deux requêtes protégées."""
import multiprocessing

import pytest

from agents.roles.salesforce_developer_apex import sanitize_apex_code

DEUX = """public class A {
    List<Account> a = [SELECT Id FROM Account WITH SECURITY_ENFORCED];
    List<Contact> c = [
        SELECT Id
        FROM Contact
        WHERE AccountId = :id
        WITH SECURITY_ENFORCED
        ORDER BY Name LIMIT 5
    ];
}"""


def _borne(code, delai=5):
    """Dans un processus à part : une boucle sans fin échoue au lieu de bloquer la suite."""
    q = multiprocessing.get_context("fork").Queue()
    p = multiprocessing.get_context("fork").Process(target=lambda: q.put(sanitize_apex_code(code)))
    p.start()
    try:
        return q.get(timeout=delai)
    except Exception:
        pytest.fail("sanitize_apex_code n'a pas rendu la main")
    finally:
        p.kill()


def test_deux_requetes_protegees_rendent_la_main_et_restent_protegees():
    assert _borne(DEUX) == DEUX, "un code correct n'est pas modifié"


@pytest.mark.parametrize("requete,attendu", [
    ("[SELECT Id FROM Case GROUP BY Id WITH SECURITY_ENFORCED]", "[SELECT Id FROM Case WITH SECURITY_ENFORCED GROUP BY Id]"),
    ("[SELECT Id FROM Case LIMIT 1 WITH SECURITY_ENFORCED]", "[SELECT Id FROM Case WITH SECURITY_ENFORCED LIMIT 1]"),
    ("[SELECT Id FROM Case WITH SECURITY_ENFORCED WHERE X = 1 WITH SECURITY_ENFORCED]", "[SELECT Id FROM Case WHERE X = 1 WITH SECURITY_ENFORCED]"),
    ("[SELECT Id, (SELECT Id FROM Contacts ORDER BY Name) FROM Account ORDER BY Name WITH SECURITY_ENFORCED]",
     "[SELECT Id, (SELECT Id FROM Contacts ORDER BY Name) FROM Account WITH SECURITY_ENFORCED ORDER BY Name]"),
    ("[SELECT Id FROM Case WITH USER_MODE LIMIT 1]", "[SELECT Id FROM Case WITH USER_MODE LIMIT 1]"),
])
def test_la_clause_est_rangee_dans_sa_requete(requete, attendu):
    assert _borne(f"x = {requete};") == f"x = {attendu};"


def test_deux_requetes_sur_une_ligne_gardent_chacune_leur_protection():
    code = "a = [SELECT Id FROM A WITH SECURITY_ENFORCED]; b = [SELECT Id FROM B WITH SECURITY_ENFORCED];"
    assert _borne(code) == code


def test_le_reste_du_code_n_est_pas_abime():
    code = "for (;;) { break; }\nString s = 'a  b;;';\nMap<Id, List<Integer>> m = x[0];\n    foo();"
    assert _borne(code) == code
    assert _borne("foo();;\nbar();; // fin\n") == "foo();\nbar(); // fin\n"
