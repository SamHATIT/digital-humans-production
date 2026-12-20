"""Mission G / G1 — propositions de demande de changement dans le fil du chat.

Une proposition est un message de l'agent, stocké dans ``project_conversations`` avec un
marqueur propre (pas celui d'OpenUI) ; la décision du client est un message « user » qui
lui répond (``reply_to``). Les marqueurs ne sortent jamais vers le client ni vers le modèle :
:func:`lire` les décode pour l'historique, :func:`pour_le_modele` en fait du texte.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

MARQUEUR = "]]>dh:"
FORMAT_PROPOSITION = "proposition_cr"
FORMAT_DECISION = "decision_cr"
#: Mission porte des cas d'usage (20/12/2026) : proposition d'Olivia sur la liste des UC (retraits,
#: fusions rédigées, gain en crédits) pendant la revue, et la décision du client.
FORMAT_PROPOSITION_UC = "proposition_uc"
FORMAT_DECISION_UC = "decision_uc"
DECISIONS = {"valider": "validee", "refuser": "refusee"}


def envelopper_proposition(proposition: Dict[str, Any]) -> str:
    return f"{MARQUEUR}{FORMAT_PROPOSITION}\n{json.dumps(proposition, ensure_ascii=False)}"


def envelopper_decision(reponse_a: int, statut: str, cr_number: Optional[str] = None,
                        cr_id: Optional[int] = None) -> str:
    corps = {"reply_to": reponse_a, "statut": statut, "cr_number": cr_number, "cr_id": cr_id}
    return f"{MARQUEUR}{FORMAT_DECISION}\n{json.dumps(corps, ensure_ascii=False)}"


def lire(stocke: Optional[str]) -> Optional[Dict[str, Any]]:
    """{"format", "donnees"} pour un message marqué ; None pour tout autre message."""
    if not stocke or not stocke.startswith(MARQUEUR):
        return None
    entete, _, corps = stocke[len(MARQUEUR):].partition("\n")
    if entete not in (FORMAT_PROPOSITION, FORMAT_DECISION, FORMAT_PROPOSITION_UC, FORMAT_DECISION_UC):
        return None
    try:
        donnees = json.loads(corps)
    except ValueError:
        return None
    return {"format": entete, "donnees": donnees} if isinstance(donnees, dict) else None


def resume(proposition: Dict[str, Any]) -> str:
    impact = (proposition.get("impact") or {}).get("summary") or ""
    return (f"Demande de changement proposée : {proposition.get('titre')}. "
            f"{proposition.get('description') or ''} {impact}").strip()


def envelopper_proposition_uc(proposition: Dict[str, Any]) -> str:
    return f"{MARQUEUR}{FORMAT_PROPOSITION_UC}\n{json.dumps(proposition, ensure_ascii=False)}"


def envelopper_decision_uc(reponse_a: int, statut: str) -> str:
    return f"{MARQUEUR}{FORMAT_DECISION_UC}\n{json.dumps({'reply_to': reponse_a, 'statut': statut})}"


def resume_uc(p: Dict[str, Any]) -> str:
    """Texte de la proposition d'Olivia, pour l'historique et le modèle (sans marqueur)."""
    retraits = ", ".join(r["id"] for r in p.get("retraits") or [])
    fusions = " ; ".join(" + ".join(f["sources"]) for f in p.get("fusions") or [])
    gain = (p.get("gain") or {}).get("credits_economises")
    return ("Proposition sur la liste des cas d'usage : "
            + (f"retirer {retraits}" if retraits else "")
            + (" ; " if retraits and fusions else "")
            + (f"fusionner {fusions}" if fusions else "")
            + (f" (environ {gain} crédits de moins pour la suite)" if gain else "") + ".")


def decision_uc(db, execution_id: int, message_id: int) -> Optional[Dict[str, Any]]:
    """La décision du client sur une proposition UC (None : pas encore décidée)."""
    from app.models.project_conversation import ProjectConversation
    for m in db.query(ProjectConversation).filter(
            ProjectConversation.execution_id == execution_id, ProjectConversation.role == "user",
            ProjectConversation.message.like(f"{MARQUEUR}{FORMAT_DECISION_UC}%")).all():
        lu = lire(m.message)
        if lu and lu["donnees"].get("reply_to") == message_id:
            return lu["donnees"]
    return None


def pour_le_modele(stocke: str) -> Optional[str]:
    lu = lire(stocke)
    if lu is None:
        return None
    d = lu["donnees"]
    if lu["format"] == FORMAT_PROPOSITION_UC:
        return resume_uc(d) + " (en attente de la décision du client)"
    if lu["format"] == FORMAT_DECISION_UC:
        return ("Le client a accepté" if d.get("statut") == "acceptee" else "Le client a refusé") + \
            " la proposition sur la liste des cas d'usage."
    if lu["format"] == FORMAT_PROPOSITION:
        return resume(d) + " (en attente de la décision du client)"
    verdict = "validée" if d.get("statut") == "validee" else "refusée"
    return f"Le client a {verdict} la demande de changement" + (
        f" {d['cr_number']}" if d.get("cr_number") else "") + "."
