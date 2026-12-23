"""Porte de qualité du SDS par juge expert (décision de Sam du 29/11/2026).

Pourquoi : le score de couverture d'Emma ne prédit pas la qualité. Sur deux paires lues à l'aveugle par Sam
(logifleet, omnichannel), le score le plus haut couronnait le livrable le plus mince. Les clients cibles sont
des experts Salesforce qui voient immédiatement une conception superficielle ou une erreur de plateforme.

Ce que fait la porte : un juge (l'Opus du routage par défaut) lit le SDS complet tel que présenté à l'approbation et
rend, par appel d'outil structuré, 8 notes justifiées (grille de Sam), la liste des erreurs qu'un consultant
relèverait (bloquante / majeure / mineure, avec l'endroit) et un verdict :
- « publiable » : moyenne ≥ 7 et aucune erreur bloquante ;
- « à réviser » : moyenne ≥ 5 ;
- « à refaire » : sinon.
Calibrage du 29/11 sur 4 SDS : même classement que Sam, échelle ≈ 3 points plus sévère ; le juge a relevé des
sections vides (troncatures) que la lecture humaine avait manquées. Seuils à recalibrer avec Sam.

La porte informe, elle ne bloque pas : l'approbation reste humaine. Une panne de la porte n'empêche jamais le
SDS d'être présenté ; elle est journalisée et visible dans le résumé de la porte d'approbation.
Réglages : DH_PORTE_QUALITE (on/off, on par défaut), DH_PORTE_QUALITE_MODELE (par défaut : l'Opus du routage, alias claude-opus).
Depuis le 14/12 (correctifs Arvelle, décision de Sam) : l'appel passe par le routeur (journal, crédits,
consentement Opus), voir `evaluer_sds`.
"""
from __future__ import annotations

import html
import json
import logging
import os
import re
from html.parser import HTMLParser
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

DIMENSIONS = ["exigences_cas_usage", "modele_donnees", "automatisations", "securite_rgpd", "integrations",
              "migration_donnees", "tests_ci_cd", "honnetete_coherence"]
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


#: Correctifs Arvelle (14/12/2026), point 1 : identité du juge dans le journal (`llm_interactions`).
AGENT_JOURNAL = "juge_qualite"
MODE_JOURNAL = "revue_qualite"
MAX_TOKENS = 32000


def fournisseur_du_juge(routeur) -> str:
    """« anthropic/<alias> » du modèle réglé (DH_PORTE_QUALITE_MODELE, un model_id). Inconnu : erreur.

    Sans réglage : l'Opus du routage (alias ``claude-opus`` de llm_routing.yaml). Avant le 23/12/2026 :
    « claude-opus-5-5 » en dur — la bascule du YAML en 5.6 aurait fait refuser chaque revue."""
    modeles = (((routeur.config.get("providers") or {}).get("anthropic") or {}).get("models") or {})
    modele = os.environ.get("DH_PORTE_QUALITE_MODELE") or ((modeles.get("claude-opus") or {}).get("model_id"))
    if not modele:
        raise RuntimeError("porte de qualité : ni DH_PORTE_QUALITE_MODELE ni alias claude-opus dans "
                           "llm_routing.yaml : appel refusé")
    for alias, conf in modeles.items():
        if (conf or {}).get("model_id") == modele:
            return f"anthropic/{alias}"
    raise RuntimeError(f"porte de qualité : modèle {modele!r} (DH_PORTE_QUALITE_MODELE) absent des modèles "
                       f"Anthropic déclarés dans llm_routing.yaml : appel refusé")


def evaluer_sds(sds: str, *, execution_id: int, project_id: Optional[int], user_id: int) -> Dict[str, Any]:
    """Appelle le juge ; retourne l'évaluation (notes, erreurs, moyenne, verdict, coût). Lève en cas d'échec.

    Correctifs Arvelle (14/12/2026), point 1 : l'appel passe par le routeur, comme tout appel de
    l'exécution. Il est donc journalisé (`llm_interactions`, rattaché à l'exécution), débité en
    crédits sur le compte du projet (`credit_transactions`), chiffré au tarif du routeur, et
    soumis au consentement Opus de l'exécution : son débit compte dans le montant accepté, et au
    plafond le mécanisme commun s'applique (repli annoncé). La revue dit quel modèle a jugé
    (`modele`), celui qui était demandé (`modele_demande`) et l'avis de repli s'il y en a un.
    Avant : `httpx.post` direct, ni journal, ni débit, coût à 5 / 25 $ le million.
    """
    from app.services.llm_router_service import LLMRequest, get_llm_router
    routeur = get_llm_router()
    fournisseur = fournisseur_du_juge(routeur)
    modele_demande = routeur._get_model_id(fournisseur)
    texte = sds_en_texte(sds)
    prompt = GRILLE + texte
    rep = routeur.complete_sync(LLMRequest(
        prompt=prompt, max_tokens=MAX_TOKENS, force_provider=fournisseur, agent_type=AGENT_JOURNAL,
        execution_id=execution_id, project_id=project_id, user_id=user_id,
        outils=[OUTIL], choix_outil={"type": "auto"}))
    from app.services.llm_logger import log_llm_interaction
    if log_llm_interaction(agent_id=AGENT_JOURNAL, prompt=prompt, response=json.dumps(
            rep.metadata.get("appels_outils") or rep.content or "", ensure_ascii=False),
            execution_id=execution_id, agent_mode=MODE_JOURNAL, tokens_input=rep.tokens_in,
            tokens_output=rep.tokens_out, model=rep.model_id, provider=rep.provider,
            execution_time_seconds=(rep.latency_ms or 0) / 1000, success=rep.success,
            error_message=rep.error) is None:
        logger.error("[porte qualité] journal llm_interactions du juge impossible (exécution %s)", execution_id)
    if not rep.success:
        raise RuntimeError(f"porte de qualité : appel du juge en échec ({rep.error})")
    appel = next((a for a in rep.metadata.get("appels_outils") or [] if a.get("nom") == OUTIL["name"]), None)
    if not appel:
        raise RuntimeError(f"porte de qualité : pas d'évaluation rendue (stop_reason={rep.stop_reason})")
    res = dict(appel["entree"])
    notes = [float(res["notes"][k]["note"]) for k in DIMENSIONS]
    bloquantes = [e for e in res.get("erreurs", []) if e.get("gravite") == "bloquante"]
    moyenne = round(sum(notes) / len(notes), 2)
    if moyenne >= SEUIL_PUBLIABLE and not bloquantes:
        verdict = "publiable"
    elif moyenne >= SEUIL_A_REVISER:
        verdict = "à réviser"
    else:
        verdict = "à refaire"
    if rep.avis_repli:
        logger.warning("[porte qualité] juge servi par %s au lieu de %s : %s",
                       rep.model_id, modele_demande, rep.avis_repli)
    res.update({
        "moyenne": moyenne, "verdict": verdict, "erreurs_bloquantes": len(bloquantes),
        "modele": rep.model_id, "modele_demande": modele_demande, "avis_repli": rep.avis_repli,
        "seuils": {"publiable": SEUIL_PUBLIABLE, "a_reviser": SEUIL_A_REVISER},
        "cout_usd": round(rep.cost_usd or 0.0, 3),
        "jetons": {"entree": rep.tokens_in, "sortie": rep.tokens_out},
        "duree_s": round((rep.latency_ms or 0) / 1000), "caracteres_evalues": len(texte),
    })
    return res
