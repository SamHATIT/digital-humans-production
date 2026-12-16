"""Mission F5 — GL-12 : phrases fixes du gabarit SDS selon la langue du projet, français par défaut.

Statut re-mesuré le 05/12 :
- le gabarit est bilingue depuis la vague 2 / file C (`6b8c22a`, `tools/lib/sds_i18n.py`,
  `test_vague2_c_gl12_gabarit_sds.py`) ;
- le SDS de l'exécution 196 du 05/12 (projet en `fr`) porte « Olivia a produit 57 cas d'usage à
  partir des 28 BR » ;
- reste un écart avec la fiche, « français par défaut » : sans langue de projet (NULL), le rendu
  repartait en anglais (`langue_du_projet(None)` -> "en", `collect_sds` : `language or "en"`),
  alors que la colonne `projects.language` vaut `fr` par défaut.
"""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "tools"))


def test_sans_langue_le_sds_est_en_francais():
    from lib import sds_i18n
    assert sds_i18n.langue_du_projet(None) == "fr"
    assert sds_i18n.langue_du_projet("") == "fr"


def test_controle_une_langue_explicite_est_respectee():
    from lib import sds_i18n
    assert sds_i18n.langue_du_projet("en") == "en"
    assert sds_i18n.langue_du_projet("fr-FR") == "fr"


def test_la_collecte_rend_fr_pour_un_projet_sans_langue(monkeypatch):
    from lib import collect_sds

    ligne = {"exec_id": 1, "status": "COMPLETED", "started_at": None, "completed_at": None,
             "cost_usd": 0, "project_id": 2, "name": "P", "description": "",
             "business_requirements": "", "language": None,
             # Correctifs Vauclerc, lot D : colonnes de la fiche ajoutées au SELECT.
             "salesforce_product": None, "project_type": None,
             # Mission plateforme Fontanel (§2) : requirements_text ajouté au SELECT (source du brief).
             "requirements_text": None}

    class _Curseur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, *a):
            pass

        def fetchone(self):
            return ligne

    class _Connexion:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def cursor(self, **k):
            return _Curseur()

    monkeypatch.setattr(collect_sds, "_db_conn", lambda: _Connexion())
    assert collect_sds.collect_execution_metadata(1)["project"]["language"] == "fr"
