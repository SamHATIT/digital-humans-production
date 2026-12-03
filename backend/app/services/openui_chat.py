"""OpenUI dans le chat d'exécution (lot B UI adaptative) — Sophie et Marcus.

Interrupteur ``DH_OPENUI_CHAT`` (désactivé par défaut). Désactivé, rien ne change :
le prompt système est rendu tel quel, à l'octet près, et l'historique lu en texte
(un message sans marqueur se relit à l'identique).

Activé, pour Sophie et Marcus seulement :

- le prompt OpenUI versionné (``app/prompts/openui/dh_chat_prompt.txt``, généré par
  la CLI OpenUI depuis ``frontend/src/openui/``) est ajouté au prompt système ;
- la réponse est contrôlée par l'analyseur officiel (``@openuidev/lang-core``) via
  ``frontend/scripts/openui-valider.mjs`` ;
- un programme invalide est renvoyé **une** fois au modèle avec la liste d'erreurs ;
  encore invalide, il est affiché en texte avec ``MENTION_REPLI`` et tracé en journal ;
- le message est stocké avec les marqueurs du protocole OpenUI (spec ``prompt.md`` §7),
  qui ne retournent jamais au modèle (§7.5).

Pourquoi le contrôle se fait ici (sous-processus Node) et pas dans le navigateur :
le renvoi d'erreur et la décision de repli sont prises **avant** de stocker et de
répondre, côté serveur, sur l'analyseur de référence ; le navigateur ne peut ni
mentir sur le résultat ni stocker un programme invalide. Voir RAPPORT_UI_LOT_B.md.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, quote

from app.config import settings

logger = logging.getLogger(__name__)

VARIABLE = "DH_OPENUI_CHAT"
AGENTS_OPENUI = frozenset({"sophie", "marcus"})

BIBLIOTHEQUE_ID = "digital-humans"
BIBLIOTHEQUE_VERSION = "1.0.0"

_PROMPTS = Path(__file__).resolve().parent.parent / "prompts" / "openui"
PROMPT_PATH = _PROMPTS / "dh_chat_prompt.txt"
SPEC_PATH = _PROMPTS / "dh_chat_prompt.spec.json"
VALIDATEUR_PATH = Path(settings.PROJECT_ROOT) / "frontend" / "scripts" / "openui-valider.mjs"
DELAI_VALIDATEUR_S = 20

# Un tour OpenUI écrit un programme : 1 500 jetons (limite du chat texte) tronquaient
# déjà des réponses de Sonnet en B0 (jusqu'à 2 951 jetons de sortie).
MAX_TOKENS_OPENUI = 4000

MENTION_REPLI = (
    "⚠ Interface non affichée : le programme d'interface produit par l'agent restait "
    "invalide après une correction. Sa réponse est montrée en texte brut ci-dessous."
)

_VRAI = {"1", "true", "on", "yes"}
_FAUX = {"", "0", "false", "off", "no"}

MARQUEUR = "]]>openui:"
# Modes tracés dans llm_interactions.agent_mode (varchar(20)). Lot B2 : le lot B
# écrivait « chat_openui_correction » (22 caractères) ; l'insertion échouait et
# llm_logger l'avalait — constaté au passage réel du 03/12 (exécution 191).
MODE_TOUR = "chat_openui"
MODE_CORRECTION = "chat_openui_corr"
KINDS_ACTION = {"decision", "answers"}
TAILLE_MAX_CONTEXTE = 8000


class ValidateurIndisponible(RuntimeError):
    """Le contrôle OpenUI ne peut pas tourner : on refuse, on ne devine pas."""


# ---------------------------------------------------------------------------
# Interrupteur
# ---------------------------------------------------------------------------

def openui_actif() -> bool:
    """Lu à chaque appel. Une valeur inconnue est refusée (règle 6), pas devinée."""
    brut = os.environ.get(VARIABLE)
    if brut is None:
        return False
    valeur = brut.strip().lower()
    if valeur in _VRAI:
        return True
    if valeur in _FAUX:
        return False
    raise ValueError(f"{VARIABLE}={brut!r} : valeur inconnue (attendu 1/true/on ou 0/false/off)")


def agent_openui(agent_id: str) -> bool:
    return agent_id in AGENTS_OPENUI and openui_actif()


ENTETE_CONTEXTE = "CONTEXTE DU PROJET"
_RENVOI_CONTEXTE = f"décrit dans la section « {ENTETE_CONTEXTE} » ci-dessous"


def profil_generique(modele_profil: str) -> str:
    """Profil de l'agent sans le nom du projet (lot B2, F4).

    Le profil du registre porte « Tu es en charge du projet "{project_name}" ». Pour que
    la partie fixe du prompt soit identique d'un projet à l'autre (et donc cachable), le
    nom du projet passe dans la partie variable ; le profil y renvoie.
    """
    return (modele_profil.replace('"{project_name}"', _RENVOI_CONTEXTE)
            .replace("{project_name}", _RENVOI_CONTEXTE))


_CONSIGNE_INTERFACE = {
    "en": ("This applies to every text you write, including the interface titles, questions, options "
           "and button labels, even though the project context above is in another language."),
    "fr": ("Cela vaut pour tout le texte que tu écris, y compris les titres, questions, options et "
           "libellés de boutons de l'interface, même si le contexte du projet ci-dessus est dans une "
           "autre langue."),
    None: ("This applies to every text you write, including the interface labels / Cela vaut aussi "
           "pour les libellés de l'interface."),
}


def parties_systeme(modele_profil: str, nom_projet: str, message: str,
                    contexte_projet: str, langue_interface: str | None = None) -> tuple[str, str]:
    """Prompt système d'un tour OpenUI, en deux parties (lot B2, F4).

    - partie FIXE : profil générique + prompt OpenUI versionné — ne dépend ni du projet,
      ni de la langue, ni de l'état de la plateforme ; c'est elle qui est mise en cache ;
    - partie VARIABLE : nom du projet, contexte du projet (F1), consigne de langue.
      (L'état de la plateforme y est ajouté par ``generate_llm_response``.)

    Langue : celle du message ; à défaut (libellé de bouton, « OK ? »), celle de
    l'interface (``langue_interface``). La consigne couvre aussi les textes de
    l'interface : au passage réel du 03/12, Bolt recopiait en français les questions
    tirées du brief alors que la consigne demandait l'anglais.
    """
    from app.services.langue_reponse import avec_consigne_langue, langue_de_reponse

    fixe = profil_generique(modele_profil) + "\n\n" + PROMPT_PATH.read_text(encoding="utf-8")
    variable = f"{ENTETE_CONTEXTE}\nNom du projet : {nom_projet}\n\n{contexte_projet}"
    variable = avec_consigne_langue(variable, message, langue_interface)
    return fixe, f"{variable} {_CONSIGNE_INTERFACE[langue_de_reponse(message, langue_interface)]}"


def max_tokens(agent_id: str, defaut: int) -> int:
    return MAX_TOKENS_OPENUI if agent_openui(agent_id) else defaut


# ---------------------------------------------------------------------------
# Validation (Node + @openuidev/lang-core)
# ---------------------------------------------------------------------------

def _node() -> str | None:
    return shutil.which("node")


def verifier_validateur() -> None:
    """À appeler AVANT l'appel LLM : un refus ne se facture pas."""
    manquants = [str(p) for p in (VALIDATEUR_PATH, SPEC_PATH, PROMPT_PATH) if not Path(p).is_file()]
    if _node() is None:
        manquants.append("node (PATH)")
    lang_core = Path(VALIDATEUR_PATH).parent.parent / "node_modules" / "@openuidev" / "lang-core"
    if not lang_core.is_dir():
        manquants.append(str(lang_core))
    if manquants:
        raise ValidateurIndisponible("validateur OpenUI indisponible : " + ", ".join(manquants))


def valider(texte: str) -> dict[str, Any]:
    """Analyse une réponse : ``{format, program, prose, valid, errors}``."""
    verifier_validateur()
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "DO_NOT_TRACK": "1",
        "OPENUI_TELEMETRY_DISABLED": "1",
        "NODE_ENV": "production",
    }
    try:
        sortie = subprocess.run(
            [_node(), str(VALIDATEUR_PATH), str(SPEC_PATH)],
            input=json.dumps({"text": texte}),
            capture_output=True, text=True, timeout=DELAI_VALIDATEUR_S, env=env,
            cwd=str(Path(VALIDATEUR_PATH).parent.parent), check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValidateurIndisponible(f"validateur OpenUI en échec : {exc}") from exc
    if sortie.returncode != 0:
        raise ValidateurIndisponible(
            f"validateur OpenUI en échec (code {sortie.returncode}) : {sortie.stderr.strip()[:500]}"
        )
    try:
        return json.loads(sortie.stdout)
    except json.JSONDecodeError as exc:
        raise ValidateurIndisponible(f"validateur OpenUI : sortie illisible ({exc})") from exc


def message_correction(erreurs: list[dict]) -> str:
    return (
        "[Contrôle automatique de l'interface] Your openui-lang program has errors and cannot be "
        "displayed:\n" + json.dumps(erreurs, ensure_ascii=False, indent=1)
        + "\nRewrite your complete answer with a corrected program."
    )


def finaliser(
    reponse: dict,
    relancer: Callable[[str], dict],
    agent_id: str,
    execution_id: int,
) -> tuple[str, str, dict]:
    """Contrôle la réponse d'un agent OpenUI.

    Rend ``(texte_a_stocker, format, derniere_reponse_llm)`` avec format ∈ {text, openui}.
    ``relancer(message)`` refait l'appel LLM avec la correction ; appelé au plus une fois.
    """
    contenu = reponse.get("content") or ""
    v = valider(contenu)
    if v["format"] == "text":
        return contenu, "text", reponse
    if v["valid"]:
        return envelopper_reponse(contenu), "openui", reponse

    logger.info("[OpenUI] exécution %s, %s : programme invalide, renvoi de l'erreur au modèle (%s)",
                execution_id, agent_id, [e.get("code") for e in v["errors"]])
    seconde = relancer(message_correction(v["errors"]))
    contenu2 = seconde.get("content") or ""
    v2 = valider(contenu2)
    if v2["format"] == "openui" and v2["valid"]:
        return envelopper_reponse(contenu2), "openui", seconde
    if v2["format"] == "text":
        # Le modèle a renoncé à l'interface : c'est une réponse texte, pas un repli.
        return contenu2, "text", seconde
    logger.warning(
        "[OpenUI] exécution %s, %s : programme encore invalide après une correction — "
        "affiché en texte avec mention. Erreurs : %s",
        execution_id, agent_id, json.dumps(v2["errors"], ensure_ascii=False)[:2000],
    )
    return f"{MENTION_REPLI}\n\n{contenu2}", "text", seconde


# ---------------------------------------------------------------------------
# Protocole de message (spec OpenUI prompt.md §7)
# ---------------------------------------------------------------------------

def _attribut_bibliotheque() -> str:
    return "library=" + quote(f"{BIBLIOTHEQUE_ID}@{BIBLIOTHEQUE_VERSION}", safe="")


def envelopper_reponse(texte: str) -> str:
    return f"{MARQUEUR}content?{_attribut_bibliotheque()}\n{texte}\n{MARQUEUR}end"


def envelopper_action(message: str, contexte: dict, reponse_a: int) -> str:
    contexte_json = json.dumps([f"User clicked: {message}", {}, contexte], ensure_ascii=False)
    return f"{MARQUEUR}content?reply_to={reponse_a}\n{message}\n{MARQUEUR}context\n{contexte_json}\n{MARQUEUR}end"


def lire(stocke: str) -> dict[str, Any]:
    """Relit un message stocké. Sans marqueur en tête : texte, rendu à l'identique."""
    if not stocke.startswith(MARQUEUR):
        return {"format": "text", "content": stocke, "context": None, "attributs": {}}
    sections: list[tuple[str, dict, list[str]]] = []
    for ligne in stocke.split("\n"):
        if ligne.startswith(MARQUEUR):
            entete = ligne[len(MARQUEUR):]
            kind, _, attrs = entete.partition("?")
            sections.append((kind, {k: v[-1] for k, v in parse_qs(attrs).items()}, []))
        elif sections:
            sections[-1][2].append(ligne)
    contenus = [s for s in sections if s[0] == "content"]
    if not contenus:
        return {"format": "text", "content": stocke, "context": None, "attributs": {}}
    _, attributs, lignes = contenus[-1]  # « last content wins » (§7.3)
    contexte = None
    for kind, _, corps in sections:
        if kind == "context":
            try:
                contexte = json.loads("\n".join(corps))
            except json.JSONDecodeError:
                contexte = None
    return {
        "format": "openui_action" if "reply_to" in attributs else "openui",
        "content": "\n".join(lignes),
        "context": contexte,
        "attributs": attributs,
    }


def pour_le_modele(stocke: str) -> str:
    """Ce que le modèle relit d'un message de l'historique : jamais de marqueur (§7.5)."""
    m = lire(stocke)
    if m["format"] == "openui_action":
        return f"{m['content']}\ncontext and form values = {json.dumps(m['context'], ensure_ascii=False)}"
    return m["content"]


def controler_contexte(contexte: dict) -> None:
    """Forme minimale d'un événement : sinon ValueError (→ 422)."""
    if not isinstance(contexte, dict) or contexte.get("kind") not in KINDS_ACTION:
        raise ValueError(f"context.kind doit valoir l'une de {sorted(KINDS_ACTION)}")
    if len(json.dumps(contexte, ensure_ascii=False)) > TAILLE_MAX_CONTEXTE:
        raise ValueError(f"context dépasse {TAILLE_MAX_CONTEXTE} caractères")
