"""Battement de cœur d'un job ARQ — mission F5, CAL-11.

La réconciliation du démarrage (vague 1 / file C) juge une exécution RUNNING sur le statut ARQ de
son job. Ce statut ne suffit pas quand le worker qui portait le job disparaît sans se fermer
(SIGKILL, OOM, coupure de la machine) : la clé `arq:in-progress:<job>` lui survit jusqu'à
`délai du job + 10 s`, soit jusqu'à six heures en profil local. Pendant ce temps, l'exécution reste
« en cours » pour le client, et aucun worker ne peut la distinguer d'une exécution vivante.

Chaque job du pipeline publie donc un battement dans Redis, depuis un **thread** à lui : une boucle
d'événements bloquée par un appel synchrone long (Chroma, export .docx) ne fait pas passer un job
vivant pour mort.

Deux clés par job :
- `dh:battement:<job_id>`, posée toutes les `INTERVALLE_S` secondes avec une durée de vie de
  `DUREE_DE_VIE_S` secondes. Si elle est présente, le processus du job vit ;
- `dh:battement-protocole:<job_id>`, posée au départ, sans renouvellement. Elle dit que ce job
  bat. Sans elle, l'absence de battement ne prouve rien (job lancé par un code d'avant ce module),
  et l'on revient au statut ARQ, sans rien deviner (règle 6).

Les deux clés sont effacées à la fin normale du job, et à son annulation.
"""
import logging
import threading
from typing import List, Optional

logger = logging.getLogger("arq.worker")

INTERVALLE_S = 20
DUREE_DE_VIE_S = 90
#: Durée de vie de la clé de protocole : plus longue que le plus long délai de job (6 h).
DUREE_PROTOCOLE_S = 2 * 24 * 3600

VIVANT = "vivant"
EXPIRE = "expire"
INCONNU = "inconnu"


def cle_vivant(job_id: str) -> str:
    return f"dh:battement:{job_id}"


def cle_protocole(job_id: str) -> str:
    return f"dh:battement-protocole:{job_id}"


def _client_sync():
    """Client Redis synchrone, sur la base et l'hôte du worker (`arq_config`)."""
    import redis

    from app.workers.arq_config import REDIS_SETTINGS
    return redis.Redis(host=REDIS_SETTINGS.host, port=REDIS_SETTINGS.port,
                       db=REDIS_SETTINGS.database, socket_timeout=5)


class Battement:
    """Publie le battement d'un job tant qu'il n'est pas arrêté (`with Battement(job_id): ...`)."""

    def __init__(self, job_id: Optional[str], intervalle: float = INTERVALLE_S,
                 duree_de_vie: int = DUREE_DE_VIE_S):
        self.job_id = job_id
        self.intervalle = intervalle
        self.duree_de_vie = duree_de_vie
        self._arret = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._redis = None

    def __enter__(self):
        return self.demarrer()

    def __exit__(self, *exc):
        self.arreter()
        return False

    def demarrer(self) -> "Battement":
        """Pose les deux clés et lance le thread de renouvellement ; rend `self`."""
        if not self.job_id:
            # Appel hors ARQ (tests, script) : il n'y a pas de job à réconcilier.
            logger.debug("[Battement] aucun job_id : pas de battement")
            return self
        try:
            self._redis = _client_sync()
            self._redis.set(cle_protocole(self.job_id), b"1", ex=DUREE_PROTOCOLE_S)
            self._redis.set(cle_vivant(self.job_id), self._file(), ex=self.duree_de_vie)
        except Exception as e:
            # Sans battement, la réconciliation retombe sur le statut ARQ (comportement d'avant).
            # Le job n'est pas arrêté pour autant, mais le défaut est dit.
            logger.error(f"[Battement] job {self.job_id} : battement impossible ({e})")
            self._redis = None
            return self
        self._thread = threading.Thread(target=self._boucle, name=f"battement-{self.job_id}",
                                        daemon=True)
        self._thread.start()
        return self

    @staticmethod
    def _file() -> str:
        """Valeur du battement : la file de ce worker (B3 c), pour savoir laquelle est servie."""
        from app.workers.arq_config import ARQ_QUEUE_NAME
        return ARQ_QUEUE_NAME

    def _boucle(self):
        while not self._arret.wait(self.intervalle):
            try:
                self._redis.set(cle_vivant(self.job_id), self._file(), ex=self.duree_de_vie)
            except Exception as e:
                logger.error(f"[Battement] job {self.job_id} : renouvellement impossible ({e})")

    def arreter(self) -> None:
        """Arrête le renouvellement et efface les clés (fin normale ou annulation du job)."""
        self._arret.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        if self._redis is not None:
            try:
                self._redis.delete(cle_vivant(self.job_id), cle_protocole(self.job_id))
            except Exception as e:
                logger.error(f"[Battement] job {self.job_id} : clés non effacées ({e})")
            finally:
                self._redis.close()
                self._redis = None


async def etat_battement(redis, job_id: str) -> str:
    """`vivant`, `expire` (le job battait et a cessé sans finir) ou `inconnu` (le job ne bat pas)."""
    if await redis.exists(cle_vivant(job_id)):
        return VIVANT
    if await redis.exists(cle_protocole(job_id)):
        return EXPIRE
    return INCONNU


async def jobs_vivants(redis, file: str) -> List[str]:
    """B3 c — jobs de ``file`` qui battent en ce moment. ARQ pose sa clé de santé depuis sa boucle : un
    long appel synchrone (Diego, BUILD du 15/11) l'empêche de la renouveler alors que le worker
    travaille. Le battement du job, posé par un thread, le prouve."""
    prefixe, vivants = cle_vivant(""), []
    async for cle in redis.scan_iter(match=f"{prefixe}*", count=200):
        cle = cle.decode() if isinstance(cle, bytes) else cle
        valeur = await redis.get(cle)
        valeur = valeur.decode() if isinstance(valeur, bytes) else valeur
        if valeur == file:
            vivants.append(cle[len(prefixe):])
    return sorted(vivants)


async def oublier(redis, job_id: str) -> None:
    """Efface les clés d'un job jugé mort (pour ne pas le juger deux fois)."""
    await redis.delete(cle_vivant(job_id), cle_protocole(job_id))
