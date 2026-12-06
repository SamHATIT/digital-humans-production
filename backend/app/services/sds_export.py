"""Export du SDS rendu en HTML vers les formats telechargeables (Word et PDF).

Depuis l'iteration 8, Emma `write_sds` ne redige plus de Markdown : `build_sds`
rend le document en HTML (shell « Studio » + partials Jinja2). Le champ
`raw_markdown` contient donc du HTML, auquel l'orchestrateur ajoute ensuite en
Markdown la couverture des specialistes et l'annexe A.

Ce melange etait passe a `markdown_to_docx`, qui ecrit chaque ligne qui n'est
pas du Markdown comme un paragraphe de texte : le client recevait le code
source HTML (`<!DOCTYPE html>`, CSS, balises) sur ~480 pages.

Ce module traite le document pour ce qu'il est :
- la partie HTML est gardee telle quelle ;
- les complements Markdown sont convertis en HTML et inseres avant `</body>` ;
- les diagrammes Mermaid sont rendus en images (mmdc) pour que Word et le PDF
  les montrent sans JavaScript ;
- Word : pandoc html -> docx, puis mention IA (GL-19) via le point de sortie
  unique `sauvegarder_docx_avec_mention` ;
- PDF : Chrome headless imprime le HTML, fidele au rendu Studio.

Fusion atelier -> studio (06/12/2026) : la phase 6 n'appelle plus
`exporter_sds_html`. La reponse du studio au meme defaut (F1.7a/b, 05/12 :
`export_sds.convertir_docx` en phase 6, PDF a la demande par /sds-pdf) est la
plus recente et l'emporte (regle 2 de la mission). Ce module reste utilise par
la route /sds-editable (SDS exportes par l'atelier : PDF + .docx a cote).

Decision de Sam (28/11) : le livrable client est le PDF seul. Le .docx est une
« version editable » exportee a la demande depuis la version en ligne ; un
convertisseur ne reproduit pas la mise en page Studio (portee par le CSS), donc
le document porte en tete un avertissement explicite, et l'interface le repete
avant le telechargement. Il est range a cote du PDF : `<nom>_editable.docx`.
"""
from __future__ import annotations

import html as html_lib
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

PANDOC_TIMEOUT_S = 300
CHROME_TIMEOUT_S = 240

_DEBUT_HTML = re.compile(r"^\s*(<!DOCTYPE\s+html|<html[\s>])", re.IGNORECASE)
_FIN_HTML = re.compile(r"</html\s*>", re.IGNORECASE)
_MERMAID = re.compile(
    r"<pre\b[^>]*class=[\"'][^\"']*\bmermaid\b[^\"']*[\"'][^>]*>\s*(?:<code[^>]*>)?(.*?)(?:</code>\s*)?</pre>",
    re.IGNORECASE | re.DOTALL,
)
_BALISE = re.compile(r"<[^>]+>")


#: Avertissement porte en tete de la version editable (transparence : la mise
#: en page n'est pas celle du document de reference).
AVERTISSEMENT_EDITABLE = (
    "Version éditable générée automatiquement à partir de la version en ligne. "
    "La conversion vers Word ne reproduit pas fidèlement la mise en page : "
    "tableaux, page de garde, sommaire et numérotation peuvent contenir des "
    "erreurs de mise en forme à vérifier. Le document de référence est le PDF."
)


class ExportSDSError(RuntimeError):
    """L'export du SDS n'a pas pu etre produit."""


#: Atelier 28/11 (exec. 22-24) : trois exports simultanes ont porte le worker a
#: 6,2 coeurs et le VPS a 81 % (14 processus Chrome, mmdc, pandoc). Les exports
#: d'un meme worker passent desormais par une file : DH_EXPORTS_SIMULTANES au
#: plus (2 par defaut). Limite par processus : avec plusieurs workers, il faudra
#: un verrou partage (Redis) ou le delestage prevu sur le Spark.
def _exports_simultanes() -> int:
    try:
        return max(1, int(os.environ.get("DH_EXPORTS_SIMULTANES", "2")))
    except ValueError:
        logger.warning("[SDS export] DH_EXPORTS_SIMULTANES illisible : 2 retenu")
        return 2


_FILE_EXPORTS = threading.BoundedSemaphore(_exports_simultanes())


def est_html(contenu: Optional[str]) -> bool:
    """Le document fourni est-il un document HTML complet ?"""
    return bool(contenu) and bool(_DEBUT_HTML.match(contenu))


def separer_html_et_complements(contenu: str) -> Tuple[str, str]:
    """Coupe le document en (HTML complet, complements Markdown ajoutes apres)."""
    fins = list(_FIN_HTML.finditer(contenu))
    if not fins:
        return contenu, ""
    fin = fins[-1].end()
    complements = contenu[fin:].strip()
    # Le separateur `---` pose par l'orchestrateur avant chaque ajout n'a pas de
    # sens en tete de section : on le retire s'il ouvre les complements.
    complements = re.sub(r"^(-{3,}\s*\n)+", "", complements).strip()
    return contenu[:fin], complements


def _pandoc() -> str:
    chemin = shutil.which("pandoc")
    if not chemin:
        raise ExportSDSError("pandoc introuvable : export Word du SDS impossible")
    return chemin


def _chrome() -> Optional[str]:
    for nom in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        chemin = shutil.which(nom)
        if chemin:
            return chemin
    return None


def markdown_vers_html(markdown: str) -> str:
    """Convertit un fragment Markdown (GFM : tableaux, listes) en fragment HTML."""
    if not markdown.strip():
        return ""
    res = subprocess.run(
        [_pandoc(), "-f", "gfm", "-t", "html"],
        input=markdown.encode("utf-8"),
        capture_output=True,
        timeout=PANDOC_TIMEOUT_S,
    )
    if res.returncode != 0:
        raise ExportSDSError(
            "pandoc markdown -> html a echoue : " + res.stderr.decode("utf-8", "replace")[:300]
        )
    return res.stdout.decode("utf-8")


def composer_html(contenu: str) -> str:
    """HTML unique : document Studio + complements Markdown convertis."""
    html_doc, complements = separer_html_et_complements(contenu)
    if not complements:
        return html_doc
    fragment = markdown_vers_html(complements)
    bloc = f'\n<section class="sds-complements">\n{fragment}\n</section>\n'
    positions = list(re.finditer(r"</body\s*>", html_doc, re.IGNORECASE))
    if positions:
        i = positions[-1].start()
        return html_doc[:i] + bloc + html_doc[i:]
    i = list(_FIN_HTML.finditer(html_doc))[-1].start()
    return html_doc[:i] + bloc + html_doc[i:]


def _rendre_mermaid(code: str, dossier: str, nom: str, fmt: str) -> Optional[str]:
    """Rend un diagramme Mermaid avec mmdc : SVG (vectoriel) ou PNG large.

    Le PDF prend le SVG : un ERD de 50 objets reste zoomable au lieu d'etre une
    bande illisible de 800 px. Word prend un PNG de 2000 px (SVG mal gere).
    """
    from app.services.markdown_to_docx import (
        PUPPETEER_CONFIG, _ensure_puppeteer_config, _fix_mermaid_syntax,
    )

    mmdc = shutil.which("mmdc")
    if not mmdc:
        return None
    _ensure_puppeteer_config()
    source = os.path.join(dossier, f"{nom}.mmd")
    sortie = os.path.join(dossier, f"{nom}.{fmt}")
    with open(source, "w", encoding="utf-8") as f:
        f.write(_fix_mermaid_syntax(code))
    cmd = [mmdc, "-i", source, "-o", sortie, "-b", "white", "-p", PUPPETEER_CONFIG]
    if fmt == "png":
        cmd += ["-w", "2000"]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        logger.warning("[SDS export] mmdc a depasse 120 s sur %s", nom)
        return None
    if res.returncode != 0 or not os.path.isfile(sortie):
        logger.warning(
            "[SDS export] mmdc n'a pas rendu %s : %s",
            nom, (res.stderr or res.stdout).decode("utf-8", "replace")[:200],
        )
        return None
    return sortie


def diagrammes_en_images(html_doc: str, dossier: str, fmt: str = "svg") -> Tuple[str, int, int]:
    """Remplace chaque bloc Mermaid par une image (svg ou png) rendue par mmdc.

    Un diagramme que mmdc ne sait pas rendre reste en bloc de code lisible
    (il est compte et journalise, pas masque).
    Retourne (html, rendus, echecs).
    """
    rendus = 0
    echecs = 0

    def remplacer(m: re.Match) -> str:
        nonlocal rendus, echecs
        code = html_lib.unescape(_BALISE.sub("", m.group(1))).strip()
        if not code:
            return m.group(0)
        image = _rendre_mermaid(code, dossier, f"diagramme_{rendus + echecs + 1}", fmt)
        if image:
            rendus += 1
            return (
                f'<p class="sds-diagramme"><img src="{Path(image).name}" alt="Diagramme" '
                'style="max-width:100%;height:auto"></p>'
            )
        echecs += 1
        return f"<pre>{html_lib.escape(code)}</pre>"

    return _MERMAID.sub(remplacer, html_doc), rendus, echecs


def html_vers_docx(html_doc: str, chemin_docx: str, dossier: str) -> str:
    """pandoc html -> docx, puis mention IA (corps + metadonnees)."""
    source = os.path.join(dossier, "sds_export.html")
    with open(source, "w", encoding="utf-8") as f:
        f.write(html_doc)
    brut = os.path.join(dossier, "sds_pandoc.docx")
    res = subprocess.run(
        [_pandoc(), "-f", "html", "-t", "docx", "--resource-path", dossier, source, "-o", brut],
        capture_output=True,
        timeout=PANDOC_TIMEOUT_S,
        cwd=dossier,
    )
    if res.returncode != 0 or not os.path.isfile(brut):
        raise ExportSDSError(
            "pandoc html -> docx a echoue : " + res.stderr.decode("utf-8", "replace")[:300]
        )
    from docx import Document

    from app.utils.ai_disclosure import sauvegarder_docx_avec_mention

    return sauvegarder_docx_avec_mention(Document(brut), chemin_docx)


def html_vers_pdf(html_doc: str, chemin_pdf: str, dossier: str) -> str:
    """Imprime le HTML en PDF avec Chrome headless. Leve ExportSDSError sinon."""
    chrome = _chrome()
    if not chrome:
        raise ExportSDSError("Chrome introuvable : PDF du SDS non produit")
    source = os.path.join(dossier, "sds_export.html")
    with open(source, "w", encoding="utf-8") as f:
        f.write(html_doc)
    profil = os.path.join(dossier, "chrome-profil")
    cmd = [
        chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
        f"--user-data-dir={profil}", "--no-pdf-header-footer", "--virtual-time-budget=20000",
        f"--print-to-pdf={chemin_pdf}", Path(source).as_uri(),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=CHROME_TIMEOUT_S)
    except subprocess.TimeoutExpired as e:
        raise ExportSDSError(f"Chrome n'a pas imprime le PDF en {CHROME_TIMEOUT_S}s") from e
    if res.returncode != 0 or not os.path.isfile(chemin_pdf) or os.path.getsize(chemin_pdf) == 0:
        raise ExportSDSError(
            f"PDF du SDS non produit (code {res.returncode}) : "
            + res.stderr.decode("utf-8", "replace")[-300:]
        )
    return chemin_pdf


def avec_avertissement_editable(html_doc: str) -> str:
    """Insere l'avertissement en tete du corps (version editable seulement)."""
    bloc = (
        '<p class="sds-avertissement"><strong>Avertissement</strong> — '
        f"<em>{html_lib.escape(AVERTISSEMENT_EDITABLE)}</em></p>\n"
    )
    m = re.search(r"<body\b[^>]*>", html_doc, re.IGNORECASE)
    if not m:
        return bloc + html_doc
    return html_doc[: m.end()] + "\n" + bloc + html_doc[m.end():]


def chemin_editable_associe(chemin_pdf: str) -> str:
    """La version editable d'un SDS est rangee a cote du PDF."""
    p = Path(chemin_pdf)
    return str(p.with_name(p.stem + "_editable.docx"))


def exporter_sds_html(contenu: str, chemin_pdf: str) -> Tuple[str, Optional[str]]:
    """Exporte un SDS HTML : PDF (livrable, obligatoire) + .docx editable (au mieux).

    Leve ExportSDSError si le PDF ne peut pas etre produit. Un echec de la
    version editable est journalise en erreur et n'empeche pas la livraison :
    elle est secondaire et sa route repond alors 404 avec un message clair.
    """
    html_doc = composer_html(contenu)
    editable: Optional[str] = None
    attente = time.time()
    with _FILE_EXPORTS, tempfile.TemporaryDirectory(prefix="sds_export_") as dossier:
        attente = time.time() - attente
        if attente >= 1:
            logger.info("[SDS export] Attente dans la file d'export : %.0f s", attente)
        html_svg, rendus, echecs = diagrammes_en_images(html_doc, dossier, "svg")
        if rendus or echecs:
            logger.info("[SDS export] Diagrammes Mermaid : %s rendus, %s laisses en code", rendus, echecs)
        pdf = html_vers_pdf(html_svg, chemin_pdf, dossier)
        try:
            dossier_png = os.path.join(dossier, "word")
            os.makedirs(dossier_png)
            html_png, _, _ = diagrammes_en_images(html_doc, dossier_png, "png")
            editable = html_vers_docx(
                avec_avertissement_editable(html_png), chemin_editable_associe(chemin_pdf), dossier_png
            )
        except Exception as e:  # noqa: BLE001 — journalise, la livraison PDF tient
            logger.error("[SDS export] Version editable non produite : %s", e)
    logger.info("[SDS export] PDF : %s ; version editable : %s", pdf, editable or "non produite")
    return pdf, editable
