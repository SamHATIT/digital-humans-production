"""Delai maximal d'un job ARQ, selon le profil de routage (VAGUE 1 / FILE C).

CAL-01, mesure du 15/09 : `WorkerSettings.job_timeout` valait 3600 pour tout le
monde. Le job de reprise de l'execution 172, demarre a 09:24:31, a ete annule a
10:24:31 en plein appel de Marcus (« Patching architecture, attempt 1 »). A
12,4 tok/s de generation — debit mesure de Muse Glimmer 30B Q8 sur le Spark —
une seule phase depasse l'heure ; en profil cloud (Sonnet/Opus), une heure est
large.

Le delai suit donc le profil de routage du worker (`DH_DEPLOYMENT_PROFILE`, la
meme variable que `LLMRouterService`), et reste surchargeable sans toucher au
code : c'est ce que la calibration a fait a la main le 15/09 en editant
`worker.py`, puis defait le 16/09.

Ce module ne depend de rien : il est importe par `WorkerSettings`, et faire
dependre le demarrage du worker du routeur LLM (donc de chromadb et
python-docx) serait un pas dans la mauvaise direction.
"""
import logging
import os

logger = logging.getLogger("arq.worker")

#: Delai par defaut, profils servis par des fournisseurs cloud.
DELAI_CLOUD = 3600

#: Delai des profils servis par des modeles locaux. 21600 s (6 h) est la valeur
#: retenue par la calibration du 15/09 apres la coupure de l'execution 172.
DELAI_LOCAL = 21600

#: Profils connus. Un profil absent de cette table prend le delai cloud, en le
#: disant : le worker doit demarrer (refuser l'empecherait de tourner sur un
#: profil legitime mais non liste), mais pas en silence.
DELAI_PAR_PROFIL = {
    "cloud": DELAI_CLOUD,
    "freemium": DELAI_CLOUD,
    "on-premise": DELAI_LOCAL,
    "gpu_local": DELAI_LOCAL,
    "test_gpu_complet": DELAI_LOCAL,
}


def job_timeout_seconds() -> int:
    """Delai maximal d'un job, en secondes.

    Ordre : `DH_JOB_TIMEOUT_SECONDS` (decision explicite de l'exploitant), puis
    le profil de routage, puis le delai cloud avec un WARNING.

    Raises:
        ValueError: si `DH_JOB_TIMEOUT_SECONDS` n'est pas un entier positif.
            Une valeur illisible n'est pas devinee (regle 6) : un delai faux se
            paierait par des jobs coupes en plein appel LLM.
    """
    brut = os.environ.get("DH_JOB_TIMEOUT_SECONDS", "").strip()
    if brut:
        try:
            valeur = int(brut)
        except ValueError:
            raise ValueError(
                f"DH_JOB_TIMEOUT_SECONDS={brut!r} : entier de secondes attendu"
            ) from None
        if valeur <= 0:
            raise ValueError(
                f"DH_JOB_TIMEOUT_SECONDS={brut!r} : un delai doit etre positif"
            )
        return valeur

    return _delai_du_profil()


def _delai_du_profil() -> int:
    """Délai du profil de routage (`DELAI_PAR_PROFIL`) ; profil inconnu : cloud, avec un WARNING."""
    profil = os.environ.get("DH_DEPLOYMENT_PROFILE", "").strip() or "cloud"
    if profil in DELAI_PAR_PROFIL:
        return DELAI_PAR_PROFIL[profil]

    logger.warning(
        "[Worker] Profil de routage %r inconnu de DELAI_PAR_PROFIL : delai de "
        "job fixe a %s s (valeur cloud). Ajoutez-le a la table ou posez "
        "DH_JOB_TIMEOUT_SECONDS.",
        profil,
        DELAI_CLOUD,
    )
    return DELAI_CLOUD


# ---------------------------------------------------------------------------
# Mission F5 — CAL-01 : un délai par type de tâche
# ---------------------------------------------------------------------------
#
# Mesure du 05/12/2026 (lecture seule de `dh_ui_db`, `llm_interactions` de l'exécution 196, profil
# `cloud`, Opus puis Sonnet) : le plus long des trois jobs de l'exécution (16:07 -> 17:02, phases 2 à 3
# jusqu'à la porte d'architecture) a duré environ 55 min, soit 92 % du délai cloud de 3 600 s. Une
# conception un peu plus longue aurait été coupée. Le délai cloud des tâches du pipeline passe donc
# à 7 200 s (environ deux fois le job mesuré). En local, 21 600 s reste la valeur de la calibration
# du 15/09.
#
# Les purges nocturnes (`maintenance`) ne lisent que la base : dix minutes suffisent, et un délai de
# six heures masquerait une purge bloquée.
#
# Ordre de lecture pour une tâche : `DH_JOB_TIMEOUT_<TYPE>_SECONDS`, puis `DH_JOB_TIMEOUT_SECONDS`
# (surcharge globale existante), puis la table ci-dessous selon le profil de routage.

#: Délai des tâches du pipeline en profil cloud (secondes).
DELAI_PIPELINE_CLOUD = 7200

#: Délai par type de tâche : (profil cloud, profil local).
DELAI_PAR_TACHE = {
    "sds": (DELAI_PIPELINE_CLOUD, DELAI_LOCAL),
    "architecture": (DELAI_PIPELINE_CLOUD, DELAI_LOCAL),
    "build": (DELAI_PIPELINE_CLOUD, DELAI_LOCAL),
    "maintenance": (600, 600),
}


def _lire_surcharge(nom: str):
    """Entier positif lu dans `nom`, ou None si la variable est absente ou vide."""
    brut = os.environ.get(nom, "").strip()
    if not brut:
        return None
    try:
        valeur = int(brut)
    except ValueError:
        raise ValueError(f"{nom}={brut!r} : entier de secondes attendu") from None
    if valeur <= 0:
        raise ValueError(f"{nom}={brut!r} : un délai doit être positif")
    return valeur


def delai_tache(tache: str) -> int:
    """Délai maximal, en secondes, d'un job du type `tache` (sds, architecture, build, maintenance).

    Raises:
        ValueError: type de tâche inconnu, ou surcharge illisible (règle 6 : rien n'est deviné).
    """
    if tache not in DELAI_PAR_TACHE:
        raise ValueError(
            f"type de tâche {tache!r} inconnu ; types connus : {sorted(DELAI_PAR_TACHE)}")
    propre = _lire_surcharge(f"DH_JOB_TIMEOUT_{tache.upper()}_SECONDS")
    if propre is not None:
        return propre
    globale = _lire_surcharge("DH_JOB_TIMEOUT_SECONDS")
    if globale is not None:
        return globale
    cloud, local = DELAI_PAR_TACHE[tache]
    return local if _delai_du_profil() == DELAI_LOCAL else cloud
