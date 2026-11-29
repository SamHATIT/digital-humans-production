"""Porte de qualité du SDS par juge expert (décision de Sam du 29/11/2026).

Pourquoi : le score de couverture d'Emma ne prédit pas la qualité. Sur deux paires lues à l'aveugle par Sam
(logifleet, omnichannel), le score le plus haut couronnait le livrable le plus mince. Les clients cibles sont
des experts Salesforce qui voient immédiatement une conception superficielle ou une erreur de plateforme.

Ce que fait la porte : un juge (Opus 5.5 par défaut) lit le SDS complet tel que présenté à l'approbation et
rend, par appel d'outil structuré, 8 notes justifiées (grille de Sam), la liste des erreurs qu'un consultant
relèverait (bloquante / majeure / mineure, avec l'endroit) et un verdict :
- « publiable » : moyenne ≥ 7 et aucune erreur bloquante ;
- « à réviser » : moyenne ≥ 5 ;
- « à refaire » : sinon.
Calibrage du 29/11 sur 4 SDS : même classement que Sam, échelle ≈ 3 points plus sévère ; le juge a relevé des
sections vides (troncatures) que la lecture humaine avait manquées. Seuils à recalibrer avec Sam.

La porte informe, elle ne bloque pas : l'approbation reste humaine. Une panne de la porte n'empêche jamais le
SDS d'être présenté ; elle est journalisée et visible dans le résumé de la porte d'approbation.
Réglages : DH_PORTE_QUALITE (on/off, on par défaut), DH_PORTE_QUALITE_MODELE (claude-opus-5-5 par défaut).
"""
from __future__ import annotations

import html
import logging
import os
import re
import time
from html.parser import HTMLParser
from typing import Any, Dict

import httpx

logger = logging.getLogger(__name__)

DIMENSIONS = ["exigences_cas_usage", "modele_donnees", "automatisations", "securite_rgpd", "integrations",
              "migration_donnees", "tests_ci_cd", "honnetete_coherence"]
PRIX = {"claude-opus-5-5": (5, 25), "claude-sonnet-5-5": (3, 15)}
SEUIL_PUBLIABLE = 7.0
SEUIL_A_REVISER = 5.0

GRILLE = """Tu es un architecte Salesforce certifié CTA, relecteur exigeant pour un cabinet de conseil. Tu évalues un SDS
(Solution Design Specification) produit pour un client. Tes lecteurs sont des consultants Salesforce expérimentés :
ils repèrent immédiatement une conception superficielle, une erreur de plateforme, une section vide ou une
contradiction.

Note chaque dimension de 0 à 10, avec une justification courte et concrète (cite le document) :
1. exigences_cas_usage — couverture du besoin réel du brief, finesse et traçabilité des exigences et cas d'usage.
2. modele_donnees — types, contraintes, clés d'unicité/idempotence, relations, OWD ; usage des objets et produits
   standard (Order, Loyalty Management, Data Cloud, Service…) plutôt que des objets custom qui les réinventent.
3. automatisations — choix Flow/Apex motivés, ordre d'exécution, bulkification, idempotence, limites de plateforme.
4. securite_rgpd — profils minimaux, permission sets, partage, FLS, utilisateurs d'intégration, MFA, consentements,
   minimisation et purge des données personnelles.
5. integrations — patrons (synchrone/asynchrone), gestion d'erreurs et reprises, sécurité des échanges, volumes.
6. migration_donnees — phases, bypass des automatisations, nettoyage, validation après chargement, retour arrière,
   RGPD, protection contre les doubles exécutions (factures, e-mails de masse).
7. tests_ci_cd — cas de test ciblés sur les risques réels, données de test, pipeline, stratégie de déploiement.
8. honnetete_coherence — absence de contradictions internes, hypothèses et limites signalées franchement.

Liste aussi les ERREURS qu'un consultant expérimenté relèverait (contradiction, erreur de plateforme, section vide,
oubli grave, estimation irréaliste), avec gravité (bloquante | majeure | mineure) et l'endroit du document.

Rends ton évaluation en appelant l'outil « evaluation_sds ».

SDS À ÉVALUER :
"""

_NOTE = {"type": "object", "properties": {"note": {"type": "number"}, "justification": {"type": "string"}},
         "required": ["note", "justification"]}
OUTIL = {"name": "evaluation_sds", "description": "Évaluation structurée d'un SDS selon la grille.",
         "input_schema": {"type": "object", "properties": {
             "notes": {"type": "object", "properties": {k: _NOTE for k in DIMENSIONS}, "required": DIMENSIONS},
             "erreurs": {"type": "array", "items": {"type": "object", "properties": {
                 "gravite": {"type": "string", "enum": ["bloquante", "majeure", "mineure"]},
                 "ou": {"type": "string"}, "description": {"type": "string"}},
                 "required": ["gravite", "ou", "description"]}},
             "points_forts": {"type": "array", "items": {"type": "string"}},
             "synthese": {"type": "string"}},
             "required": ["notes", "erreurs", "points_forts", "synthese"]}}


class _Texte(HTMLParser):
    def __init__(self):
        super().__init__()
        self.morceaux, self._ignore = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._ignore += 1
        elif tag in ("p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "section", "table"):
            self.morceaux.append("\n")
        elif tag in ("td", "th"):
            self.morceaux.append(" | ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._ignore:
            self._ignore -= 1

    def handle_data(self, data):
        if not self._ignore:
            self.morceaux.append(data)


def sds_en_texte(sds: str) -> str:
    """SDS HTML (ou markdown) → texte compact pour le juge."""
    if re.search(r"<(html|body|div|table)\b", sds or "", re.I):
        p = _Texte()
        p.feed(sds)
        sds = html.unescape("".join(p.morceaux))
    sds = re.sub(r"[ \t]{2,}", " ", sds)
    return re.sub(r"\n\s*\n+", "\n\n", sds).strip()


def active() -> bool:
    return os.environ.get("DH_PORTE_QUALITE", "on").lower() not in ("off", "0", "false", "non")


def evaluer_sds(sds: str) -> Dict[str, Any]:
    """Appelle le juge ; retourne l'évaluation (notes, erreurs, moyenne, verdict, coût). Lève en cas d'échec."""
    cle = os.environ.get("ANTHROPIC_API_KEY", "")
    if not cle:
        raise RuntimeError("porte de qualité : clé Anthropic absente (profil local)")
    modele = os.environ.get("DH_PORTE_QUALITE_MODELE", "claude-opus-5-5")
    texte = sds_en_texte(sds)
    t0 = time.time()
    r = httpx.post("https://api.anthropic.com/v1/messages", headers={
        "x-api-key": cle, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": modele, "max_tokens": 32000, "tools": [OUTIL], "tool_choice": {"type": "auto"},
              "messages": [{"role": "user", "content": GRILLE + texte}]}, timeout=1200)
    r.raise_for_status()
    d = r.json()
    appel = next((b for b in d.get("content", []) if b.get("type") == "tool_use"), None)
    if not appel:
        raise RuntimeError(f"porte de qualité : pas d'évaluation rendue (stop_reason={d.get('stop_reason')})")
    res = appel["input"]
    notes = [float(res["notes"][k]["note"]) for k in DIMENSIONS]
    bloquantes = [e for e in res.get("erreurs", []) if e.get("gravite") == "bloquante"]
    moyenne = round(sum(notes) / len(notes), 2)
    if moyenne >= SEUIL_PUBLIABLE and not bloquantes:
        verdict = "publiable"
    elif moyenne >= SEUIL_A_REVISER:
        verdict = "à réviser"
    else:
        verdict = "à refaire"
    u = d.get("usage", {})
    pin, pout = PRIX.get(modele, (5, 25))
    res.update({
        "moyenne": moyenne, "verdict": verdict, "erreurs_bloquantes": len(bloquantes), "modele": modele,
        "seuils": {"publiable": SEUIL_PUBLIABLE, "a_reviser": SEUIL_A_REVISER},
        "cout_usd": round((u.get("input_tokens", 0) * pin + u.get("output_tokens", 0) * pout) / 1e6, 3),
        "jetons": {"entree": u.get("input_tokens"), "sortie": u.get("output_tokens")},
        "duree_s": round(time.time() - t0), "caracteres_evalues": len(texte),
    })
    return res
