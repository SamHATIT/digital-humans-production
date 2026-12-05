"""Mission F1 — F1.7 (a) et (b) : exports .docx et PDF du SDS.

Constat (exécution 196, outputs/SDS_Exec196.docx du 05/12) : le texte du .docx
contenait le code source HTML (`<!DOCTYPE html>`, `<style>`, 269 `<div`).
L'exporteur traitait comme du markdown le contenu de `raw_markdown`, c'est-à-dire
le HTML de `build_sds`, la couverture des experts et l'annexe A. Aucun export PDF
côté serveur n'existait.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.f1_donnees import charger_exec196

pytestmark = pytest.mark.skipif(
    not (shutil.which("pandoc") and shutil.which("google-chrome") and shutil.which("pdfinfo")),
    reason="pandoc, google-chrome ou pdfinfo absent : l'export doit alors échouer (testé à part)",
)

RACINE = Path(__file__).resolve().parents[2]
ANNEXE = "\n\n---\n\n# Annexe A — Use Case Specifications\n\n## UC-001-01 : Création\n\n- étape **une**\n"


@pytest.fixture
def sds_196(db_session):
    charger_exec196(db_session)
    outils = str(RACINE / "tools")
    if outils not in sys.path:
        sys.path.insert(0, outils)
    from build_sds import build_sds
    return build_sds(196)


def _texte_docx(chemin):
    import docx
    d = docx.Document(chemin)
    morceaux = [p.text for p in d.paragraphs]
    for t in d.tables:
        for ligne in t.rows:
            morceaux += [c.text for c in ligne.cells]
    return "\n".join(morceaux), d


def test_docx_sans_code_source(sds_196, tmp_path):
    from app.services import export_sds
    chemin = export_sds.convertir_docx(sds_196 + ANNEXE, str(tmp_path / "sds.docx"), "Projet 196",
                                       rendre_mermaid=False)
    texte, doc = _texte_docx(chemin)
    for motif in ("<!DOCTYPE", "<style", "<div", "<script", "</html>"):
        assert motif not in texte, f"code source dans le .docx : {motif}"
    assert "Case_Closed_Requires_Resolution" in texte
    assert "Découpage des travaux (WBS)" in texte and "TASK-001" in texte, "section 13 (WBS)"
    assert "Annexe A" in texte and "UC-001-01" in texte, "le markdown qui suit le HTML est converti aussi"
    assert len(doc.tables) > 10, "les tableaux du SDS restent des tableaux"
    assert "intelligence artificielle" in texte.lower(), "mention AI Act (GL-19)"


def test_controle_negatif_l_ancien_exporteur_mettait_le_html(sds_196, tmp_path):
    from app.services.markdown_to_docx import convert_markdown_to_docx
    chemin = convert_markdown_to_docx(sds_196, str(tmp_path / "ancien.docx"), "Projet 196")
    texte, _ = _texte_docx(chemin)
    assert "<!DOCTYPE" in texte


def test_mermaid_rendu_en_image_ou_dit(tmp_path):
    from app.services import export_sds
    html = ('<!DOCTYPE html><html><head><style>p{}</style></head><body><h1>T</h1>'
            '<div class="mermaid-wrap"><pre class="mermaid">graph TD; A-->B</pre></div></body></html>')
    chemin = export_sds.convertir_docx(html, str(tmp_path / "m.docx"), "P", rendre_mermaid=True)
    texte, doc = _texte_docx(chemin)
    images = [r for r in doc.part.rels.values() if "image" in r.reltype]
    assert images or export_sds.MERMAID_NON_RENDU in texte


def test_phase6_utilise_l_export_structure(sds_196, tmp_path, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app.services import pm_orchestrator_service_v2 as orch
    monkeypatch.setattr(orch.settings, "OUTPUT_DIR", tmp_path, raising=False)
    from app.services import export_sds
    monkeypatch.setattr(export_sds, "RENDRE_MERMAID_PAR_DEFAUT", False)
    service = orch.PMOrchestratorServiceV2.__new__(orch.PMOrchestratorServiceV2)
    chemin = asyncio.run(service._generate_sds_document(
        SimpleNamespace(name="Projet 196"), {}, {}, 196, sds_markdown=sds_196 + ANNEXE))
    assert chemin.endswith(".docx")
    texte, _ = _texte_docx(chemin)
    assert "<!DOCTYPE" not in texte and "<style" not in texte


def test_pdf_cote_serveur(sds_196, tmp_path):
    from app.services import export_sds
    pdf = export_sds.html_vers_pdf(sds_196)
    assert pdf[:5] == b"%PDF-"
    f = tmp_path / "sds.pdf"
    f.write_bytes(pdf)
    infos = subprocess.run(["pdfinfo", str(f)], capture_output=True, text=True, check=True).stdout
    pages = int(next(l.split()[-1] for l in infos.splitlines() if l.startswith("Pages:")))
    assert pages > 20, pages
    texte = subprocess.run(["pdftotext", str(f), "-"], capture_output=True, text=True, check=True).stdout
    assert "Case_Closed_Requires_Resolution" in texte
    assert "<!DOCTYPE" not in texte


def test_pdf_echoue_clairement_sans_chrome(monkeypatch):
    from app.services import export_sds
    monkeypatch.setattr(export_sds, "CHROME", "/chemin/inexistant/chrome")
    with pytest.raises(export_sds.ExportImpossible, match="Chrome"):
        export_sds.html_vers_pdf("<html><body>x</body></html>")


def test_docx_echoue_clairement_sans_pandoc(monkeypatch, tmp_path):
    from app.services import export_sds
    monkeypatch.setattr(export_sds, "PANDOC", "/chemin/inexistant/pandoc")
    with pytest.raises(export_sds.ExportImpossible, match="pandoc"):
        export_sds.convertir_docx("<!DOCTYPE html><html><body>x</body></html>", str(tmp_path / "x.docx"), "P")


def test_route_pdf(sds_196, client, db_session):
    from app.main import app
    from app.models.user import User
    from app.utils.dependencies import get_current_user_from_token_or_header
    from app.models.execution import Execution
    ex = db_session.query(Execution).filter(Execution.id == 196).first()
    user = db_session.query(User).filter(User.id == ex.user_id).first()

    async def _moi():
        return user
    app.dependency_overrides[get_current_user_from_token_or_header] = _moi
    try:
        r = client.get("/api/pm-orchestrator/execute/196/sds-pdf")
    finally:
        app.dependency_overrides.pop(get_current_user_from_token_or_header, None)
    assert r.status_code == 200, r.text[:300]
    assert r.headers["content-type"] == "application/pdf"
    assert r.content[:5] == b"%PDF-"
