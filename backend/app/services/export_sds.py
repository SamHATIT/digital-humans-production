"""Mission F1 (05/12/2026) — F1.7 (a) et (b) : exports .docx et PDF du SDS.

Constat (exécution 196) : le .docx contenait le code source HTML (`<!DOCTYPE`,
`<style>`, des centaines de `<div`). Le SDS est du HTML rendu par `build_sds`,
suivi de la couverture des experts et de l'annexe A en markdown. L'exporteur le
lisait comme du markdown, ligne à ligne. Aucun PDF n'était produit côté serveur.

(a) .docx : le HTML est nettoyé (scripts, styles et boutons retirés ; diagrammes
    Mermaid rendus en image par mmdc, sinon montrés comme source avec une mention
    qui le dit). Le markdown qui suit le HTML est converti en HTML. Le tout est
    transformé en Word par pandoc, puis la mention AI Act est appliquée
    (`sauvegarder_docx_avec_mention`).
(b) PDF : Chrome sans interface imprime le HTML du SDS avec sa feuille
    d'impression (`@media print` du gabarit) ; les scripts tournent, donc les
    diagrammes sont rendus.

Un outil absent fait échouer l'export avec un message clair (règle 6) : jamais
un fichier « à peu près ».
"""
from __future__ import annotations

import html as html_lib
import logging
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

PANDOC = shutil.which("pandoc") or "/usr/bin/pandoc"
CHROME = shutil.which("google-chrome") or "/usr/bin/google-chrome"
RENDRE_MERMAID_PAR_DEFAUT = True
MERMAID_NON_RENDU = "Diagramme non rendu en image — source Mermaid ci-dessous."
DELAI_CHROME_S = 120
BUDGET_RENDU_MS = 20000


class ExportImpossible(RuntimeError):
    """Un export n'a pas pu être produit ; la cause est dans le message."""


def separer_sds(texte: str) -> Tuple[Optional[str], str]:
    """(HTML du document ou None, markdown qui suit)."""
    debut = re.search(r"<!DOCTYPE html|<html[\s>]", texte, re.I)
    fin = texte.lower().rfind("</html>")
    if not debut or fin == -1:
        return None, texte
    fin += len("</html>")
    return texte[debut.start():fin], texte[:debut.start()] + texte[fin:]


def _verifier(outil: str, nom: str) -> None:
    if not (os.path.isfile(outil) and os.access(outil, os.X_OK)):
        raise ExportImpossible(f"export impossible : {nom} introuvable ({outil})")


def _pandoc(entree: str, de: str, vers: str, sortie: Optional[str] = None) -> str:
    _verifier(PANDOC, "pandoc")
    cmd = [PANDOC, "-f", de, "-t", vers]
    if sortie:
        cmd += ["-o", sortie]
    r = subprocess.run(cmd, input=entree, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise ExportImpossible(f"export impossible : pandoc a échoué ({r.stderr.strip()[:500]})")
    return r.stdout


def _rendre_mermaid(source: str, dossier: str) -> Optional[str]:
    try:
        from app.services.markdown_to_docx import convert_mermaid_to_image
        chemin = convert_mermaid_to_image(source, dossier)
        return chemin if chemin and os.path.isfile(chemin) else None
    except Exception as e:  # dit dans le document, pas silencieux
        logger.warning("[F1.7a] rendu Mermaid impossible : %s", e)
        return None


def html_pour_docx(document: str, dossier: str, rendre_mermaid: bool) -> str:
    """HTML du SDS débarrassé de ce que Word ne doit pas recevoir."""
    h = re.sub(r"<script\b.*?</script\s*>", "", document, flags=re.S | re.I)
    h = re.sub(r"<style\b.*?</style\s*>", "", h, flags=re.S | re.I)
    h = re.sub(r"<button\b.*?</button\s*>", "", h, flags=re.S | re.I)
    h = re.sub(r"<!--.*?-->", "", h, flags=re.S)

    def mermaid(m: re.Match) -> str:
        source = html_lib.unescape(m.group(1)).strip()
        image = _rendre_mermaid(source, dossier) if rendre_mermaid else None
        if image:
            return f'<p><img src="{image}" alt="Diagramme" /></p>'
        return f"<p><em>{MERMAID_NON_RENDU}</em></p><pre>{html_lib.escape(source)}</pre>"

    return re.sub(r'<pre class="mermaid"[^>]*>(.*?)</pre>', mermaid, h, flags=re.S | re.I)


def convertir_docx(sds_texte: str, chemin: str, titre: str,
                   rendre_mermaid: Optional[bool] = None) -> str:
    """Écrit le .docx du SDS à `chemin` et rend ce chemin. Lève ExportImpossible."""
    from docx import Document

    from app.utils.ai_disclosure import sauvegarder_docx_avec_mention

    if rendre_mermaid is None:
        rendre_mermaid = RENDRE_MERMAID_PAR_DEFAUT
    _verifier(PANDOC, "pandoc")
    document, reste = separer_sds(sds_texte)
    with tempfile.TemporaryDirectory(prefix="sds_docx_") as dossier:
        if document is None:
            corps = _pandoc(reste, "markdown", "html")
            source = f"<html><head><title>{html_lib.escape(titre)}</title></head><body>{corps}</body></html>"
        else:
            source = html_pour_docx(document, dossier, rendre_mermaid)
            if reste.strip():
                suite = _pandoc(reste, "markdown", "html")
                position = source.lower().rfind("</body>")
                source = (source[:position] + suite + source[position:]) if position != -1 else source + suite
        _pandoc(source, "html", "docx", sortie=chemin)
    if not Path(chemin).is_file():
        raise ExportImpossible(f"export impossible : pandoc n'a rien écrit à {chemin}")
    sauvegarder_docx_avec_mention(Document(chemin), chemin)
    logger.info("[F1.7a] SDS .docx écrit : %s", chemin)
    return chemin


def html_vers_pdf(html: str) -> bytes:
    """PDF du SDS par Chrome sans interface (feuille d'impression du gabarit)."""
    _verifier(CHROME, "Chrome")
    with tempfile.TemporaryDirectory(prefix="sds_pdf_") as dossier:
        source = Path(dossier) / "sds.html"
        sortie = Path(dossier) / "sds.pdf"
        source.write_text(html, encoding="utf-8")
        cmd = [CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
               f"--user-data-dir={dossier}/profil", "--no-pdf-header-footer",
               "--run-all-compositor-stages-before-draw", f"--virtual-time-budget={BUDGET_RENDU_MS}",
               f"--print-to-pdf={sortie}", source.as_uri()]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=DELAI_CHROME_S)
        except subprocess.TimeoutExpired:
            raise ExportImpossible(f"export PDF impossible : Chrome n'a pas fini en {DELAI_CHROME_S} s")
        if not sortie.is_file() or sortie.stat().st_size == 0:
            raise ExportImpossible(
                f"export PDF impossible : Chrome n'a rien produit (code {r.returncode}, "
                f"{(r.stderr or '').strip()[-400:]})")
        donnees = sortie.read_bytes()
    if not donnees.startswith(b"%PDF-"):
        raise ExportImpossible("export PDF impossible : le fichier produit n'est pas un PDF")
    return donnees
