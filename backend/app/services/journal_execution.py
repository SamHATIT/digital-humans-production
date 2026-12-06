"""Journal d'une exécution (`executions.logs`) : une liste JSON d'entrées, toujours.

Mission F5 — CAL-02. `execute_workflow` écrit `logs` comme une liste JSON
(`{"type", "message", "timestamp"}`) et `motif_echec_execution` la relit avec `json.loads` pour
servir `failure_reason` au client. Quatre autres écrivains ajoutaient du texte brut
(`logs + "\\n" + motif`) : la clôture d'un job annulé (`tasks._clore_en_echec`), la réconciliation
du démarrage (`worker._marquer_echouee`) et la clôture d'une annulation (`_clore_annulee`). Après
un délai dépassé, le journal devenait illisible : le client ne voyait aucun motif, et le motif
d'un échec antérieur était perdu lui aussi.

Toute écriture passe désormais par `ajouter_entree`. Un journal hérité en texte brut n'est pas
jeté : il devient la première entrée (`type: "texte"`).
"""
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

#: Codes d'échec servis au client par `failure_reason`, avec leur message. Un code absent de cette
#: table n'est jamais servi (règle 6 : on ne nomme pas une cause que l'on ne connaît pas).
MESSAGES_CLIENT: Dict[str, str] = {
    "job_timeout": (
        "Le délai maximal d'exécution a été dépassé : l'exécution a été arrêtée. Le travail des "
        "étapes terminées est conservé ; vous pouvez la reprendre depuis la dernière étape "
        "terminée (bouton Reprendre)."
    ),
    "job_interrompu": (
        "L'exécution a été interrompue par un arrêt du service. Le travail des étapes terminées "
        "est conservé ; vous pouvez la reprendre depuis la dernière étape terminée (bouton "
        "Reprendre). Elle n'est pas relancée automatiquement."
    ),
    "worker_disparu": (
        "Le service qui portait cette exécution s'est arrêté sans la clore. Le travail des étapes "
        "terminées est conservé ; vous pouvez la reprendre depuis la dernière étape terminée "
        "(bouton Reprendre). Elle n'est pas relancée automatiquement."
    ),
}


def lire(brut: Optional[str]) -> List[Dict[str, Any]]:
    """Les entrées du journal ; un journal en texte brut devient une entrée `texte`."""
    if not brut:
        return []
    try:
        entrees = json.loads(brut)
    except (TypeError, ValueError):
        return [{"type": "texte", "message": brut}]
    if not isinstance(entrees, list):
        return [{"type": "texte", "message": brut}]
    return entrees


def ajouter_entree(execution, message: str, *, type_: str = "error",
                   code: Optional[str] = None, detail: Optional[str] = None) -> Dict[str, Any]:
    """Ajoute une entrée à `execution.logs` (sans commit) et la rend.

    `message` peut atteindre le client ; `detail` (technique : durées, identifiants de job) reste
    pour l'exploitation et n'est pas servi par `failure_reason`.
    """
    entree: Dict[str, Any] = {
        "type": type_,
        "message": message,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if code:
        entree["code"] = code
    if detail:
        entree["detail"] = detail
    entrees = lire(execution.logs)
    entrees.append(entree)
    execution.logs = json.dumps(entrees, ensure_ascii=False)
    return entree
