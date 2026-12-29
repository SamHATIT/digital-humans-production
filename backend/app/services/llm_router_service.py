#!/usr/bin/env python3
"""
LLM Router Service — Centralized LLM Management with Multi-Profile Support.

Features:
- 3 deployment profiles : cloud / on-premise / freemium (source YAML).
- 2 logical tiers        : orchestrator / worker (per-profile mapping).
- Profile-aware fallback chain (on-premise ne fallback jamais vers cloud).
- Cost tracking via budget_service (pricing read from YAML).
- Continuation automatique sur stop_reason="max_tokens" (CRIT-02 ported from V1).

Env var : DH_DEPLOYMENT_PROFILE = cloud | on-premise | freemium (default: cloud).

Version: 2.0.0 (session3 — Agent C)
"""

import functools
import os
import re
import time
import asyncio
import logging
from enum import Enum
from pathlib import Path
from typing import Optional, Dict, Any, List
import dataclasses
from dataclasses import dataclass, field
from datetime import datetime

import yaml
import httpx
from app.config import settings
from app.services import annulation  # Correctifs Vauclerc — lot C
from app.services import pause_opus  # Correctifs Vauclerc — lot E

try:
    from anthropic import Anthropic, AsyncAnthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False
    Anthropic = None
    AsyncAnthropic = None

try:
    from openai import OpenAI, AsyncOpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False
    OpenAI = None
    AsyncOpenAI = None


logger = logging.getLogger(__name__)


class UnknownProviderPricingError(RuntimeError):
    """BILL-09 — aucun tarif connu pour ce fournisseur/modele.

    Rendre 0 dans ce cas neutralisait le plafond de depense du concierge
    public : un tarif inconnu est refuse, pas devine (regle 6).
    """

    def __init__(self, provider_str: str):
        self.provider_str = provider_str
        super().__init__(
            f"Aucun tarif connu pour '{provider_str}' dans le bloc `pricing` de "
            f"config/llm_routing.yaml. Un cout inconnu ne vaut pas zero : "
            f"ajoutez la cle, ou appelez un modele tarife."
        )


class CreditOwnerMissingError(RuntimeError):
    """Un appel LLM est arrive sans proprietaire de credits identifiable.

    VAGUE B / LOT B1 (decision D10 du 03/09). Avant ce lot, `LLMRequest.user_id`
    valait `None` par defaut et les deux crochets de credit faisaient un no-op
    silencieux : `credit_transactions` contenait 0 ligne pour 222
    `llm_interactions` sur 30 jours de production. Le no-op est remplace par un
    refus qui nomme l'appelant — un appel dont on ne sait pas a qui le facturer
    ne part pas.

    Le seul chemin autorise sans proprietaire est explicite :
    `LLMRequest(sans_compte=True)`, reserve au concierge public.
    """


def nommer_appelant(profondeur: int = 2) -> str:
    """Rend `module.fonction:ligne` du cadre situe `profondeur` niveaux plus haut.

    Sert uniquement a rendre les messages d'erreur exploitables : « appel LLM
    sans proprietaire » sans le nom de l'appelant obligerait a fouiller la pile
    dans les journaux.
    """
    import sys

    try:
        cadre = sys._getframe(profondeur)
    except ValueError:
        return "appelant inconnu"
    return (
        f"{cadre.f_globals.get('__name__', '?')}."
        f"{cadre.f_code.co_name}:{cadre.f_lineno}"
    )


class AgentTier(str, Enum):
    """Logical tiers for agent routing (2 tiers only — was 4 before session3)."""
    ORCHESTRATOR = "orchestrator"   # PM, BA, Architect, Research — raisonnement
    WORKER = "worker"               # Apex, LWC, Admin, QA, DevOps, Data, Trainer


class ProviderType(str, Enum):
    LOCAL = "local"        # Ollama
    ANTHROPIC = "anthropic"
    OPENAI = "openai"


# Backward-compat alias for callers still using TaskComplexity
class TaskComplexity(str, Enum):
    """Deprecated — kept for backward compatibility. Use AgentTier instead."""
    SIMPLE = "worker"
    MEDIUM = "worker"
    COMPLEX = "orchestrator"
    CRITICAL = "orchestrator"


@dataclass
class LLMRequest:
    """Request object for LLM calls."""
    prompt: str
    task_type: Any = None                           # Deprecated — kept for legacy callers
    system_prompt: Optional[str] = None
    max_tokens: int = 4096
    temperature: float = 0.3
    force_provider: Optional[str] = None            # e.g., "anthropic/claude-sonnet"
    force_tier: Optional[str] = None                # 29/11/2026 : "worker"/"orchestrator", remplace le tier de l'agent pour cet appel
    agent_type: Optional[str] = None                # Preferred : routing via agent_tier_map
    project_id: Optional[int] = None
    execution_id: Optional[int] = None
    user_id: Optional[int] = None                   # B1 : proprietaire des credits. Obligatoire sauf sans_compte.
    sans_compte: bool = False                       # B1 : chemin public explicite (concierge). Aucun debit, jamais None implicite.
    # F4.2 : appel de la plateforme elle-meme (motif, ex. « validation savoir-faire »), hors de
    # toute execution client. Seul le compte DH_COMPTE_PLATEFORME_ID peut le porter ; il est
    # debite normalement, et aucun consentement client n'est en jeu (voir _appliquer_consentement_opus).
    appel_plateforme: Optional[str] = None
    subscription_tier: Optional[str] = None         # Phase 3.4 : free/pro/team/enterprise. None = ignore tier_overrides.
    cache_system: bool = False                       # Phase 3.5 : Anthropic prompt caching on system prompt
    metadata: Dict[str, Any] = field(default_factory=dict)
    # Lot B2 UI adaptative (03/12/2026) : partie VARIABLE du prompt systeme, envoyee
    # APRES `system_prompt` (la partie fixe). Anthropic : second bloc, sans
    # cache_control — le point de cache reste sur la partie fixe. Autres fournisseurs :
    # un seul message systeme « fixe\n\nvariable ». None (tous les appels du
    # pipeline) : requete inchangee a l'octet (test de reference du lot B2).
    system_prompt_variable: Optional[str] = None
    # Mission G (06/12/2026) : tâche de l'agent (ex. « wbs », « chat »). Sert au routage par
    # tâche (`routage_par_tache` du YAML) et à tenir le chat hors du consentement Opus.
    tache: Optional[str] = None
    # Correctifs Arvelle (14/12/2026), point 1 : outils (format Anthropic) et choix d'outil, pour
    # un appel qui rend un résultat structuré par appel d'outil (le juge de qualité du SDS). Les
    # appels d'outil rendus sont dans ``LLMResponse.metadata["appels_outils"]``. Seul Anthropic les
    # porte : un autre fournisseur fait échouer l'appel (jamais ignorés). None : requête inchangée.
    outils: Optional[List[Dict[str, Any]]] = None
    choix_outil: Optional[Dict[str, Any]] = None


class ExecutionNonRattacheeError(RuntimeError):
    """F1.6 (05/12/2026) : appel LLM émis pendant une exécution sans en porter l'`execution_id`
    (ou avec un autre). Constat n° 21 de l'essai du 05/12 : un appel « research » du SDS
    (17:47, exécution 196) est parti sans `execution_id` — absent du journal de l'exécution,
    Opus refusé faute d'exécution. C'est une erreur, pas un cas toléré : on n'attribue pas
    l'appel à l'exécution courante à la place de l'appelant, on le refuse en le nommant."""


@dataclass
class LLMResponse:
    content: str
    provider: str
    model_id: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: int
    success: bool
    error: Optional[str] = None
    stop_reason: Optional[str] = None
    continuations: int = 0
    cache_read_input_tokens: int = 0                # Phase 3.5 : tokens cache HIT (90% off)
    cache_creation_input_tokens: int = 0           # Phase 3.5 : tokens cache WRITE (total 5 min + 1 h)
    # 14/12/2026 (barème aligné) : part de l'écriture à 1 h (× 2 au lieu de × 1,25). Toujours
    # renseignée par `_call_anthropic` (détail d'Anthropic, ou durée de vie de l'appel à défaut) ;
    # None ailleurs, où il n'y a pas de cache. Transmise au débit des crédits.
    cache_creation_1h_input_tokens: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    avis_repli: Optional[str] = None                # GL-22 : repli annonce (modele a opt-in non consenti)


#: 29/11/2026 (cache de prompts, accord de Sam) : un appelant qui envoie plusieurs requetes partageant un
#: long debut identique (ex. les passes du WBS par destinataire) place ce marqueur entre la partie commune
#: et la partie variable. Anthropic : la partie commune devient un bloc mis en cache 1 h ; autres
#: fournisseurs : le marqueur est simplement retire.
MARQUEUR_CACHE = "\n<<<DH_CACHE_BREAK>>>\n"


def _should_cache_system(
    agent_type: Optional[str],
    subscription_tier: Optional[str],
    config: Optional[Dict[str, Any]] = None,
) -> bool:
    """Vrai si le prompt systeme de cet appel doit etre mis en cache Anthropic.

    05/11/2026 : la liste des agents eligibles etait en dur ici (Marcus seul),
    alors que le routage vit dans `llm_routing.yaml`. Elle est desormais lue
    dans la section `prompt_caching` du YAML : paliers d'abonnement eligibles
    et tiers d'agents (orchestrator / worker, via `agent_tier_map`).

    Section absente ou agent inconnu : pas de cache, et on le dit (jamais de
    repli silencieux). Le seuil de longueur (~1024 tokens) reste verifie au
    moment de construire la requete.
    """
    conf = (config or {}).get("prompt_caching")
    if not conf:
        logger.warning(
            "[LLMRouter] section prompt_caching absente de llm_routing.yaml — "
            "cache Anthropic desactive"
        )
        return False
    if not agent_type:
        return False
    normalized = agent_type.lower().replace("-", "_").replace(" ", "_")
    agent_tier = ((config or {}).get("agent_tier_map") or {}).get(normalized)
    if agent_tier is None:
        logger.warning(
            "[LLMRouter] agent %r absent de agent_tier_map — pas de cache", agent_type
        )
        return False
    if agent_tier not in set(conf.get("agent_tiers") or []):
        return False
    paliers = {str(x).lower() for x in (conf.get("subscription_tiers") or [])}
    return (subscription_tier or "").lower().strip() in paliers


#: Durees de vie du cache Anthropic acceptees (docs Anthropic, prompt caching).
DUREES_DE_VIE_CACHE = ("5m", "1h")
#: Multiplicateur du prix d'entree pour une ecriture en cache, par duree de vie.
ECRITURE_CACHE_X = {"5m": 1.25, "1h": 2.0}

#: Correctifs du 11/12/2026 (B) : multiplicateur du prix d'entree pour une LECTURE en cache, par
#: model_id Anthropic. Grille « prompt caching » (verifiee par Claude le 11/12) : 0,1 x en general,
#: mais 0,05 x pour Opus 5.5 (4 $ -> 0,20 $ / M) et Sonnet 5.5 (2 $ -> 0,10 $ / M). Avant : 0,10
#: pour tous (`CACHE_LECTURE_X`), lectures d'Opus et Sonnet 5.5 comptees au double.
#: Cle = model_id (et non l'alias du YAML) : un changement de model_id derriere un alias tombe sur
#: le defaut DIT dans le journal, au lieu d'heriter en silence du multiplicateur d'un autre modele.
LECTURE_CACHE_X_PAR_MODELE = {
    "claude-opus-5-5": 0.05,
    "claude-sonnet-5-5": 0.05,
    # 23/12/2026 : grille « prompt caching » d'Anthropic — 5 % aussi sur Opus 5.6 et Sonnet 5.6.
    "claude-opus-5-6": 0.05,
    "claude-sonnet-5-6": 0.05,
    "claude-haiku-4-5-20251001": 0.10,
}
#: Modele absent de la table : cas general de la grille, annonce dans le journal (regle 6).
LECTURE_CACHE_X_DEFAUT = 0.10


def duree_de_vie_cache(config: Optional[Dict[str, Any]], cle: str = "ttl") -> str:
    """Duree de vie du cache, lue dans la section `prompt_caching` de llm_routing.yaml.

    - `ttl` : appels sans partie variable (pipeline), « 5m » par defaut ;
    - `ttl_chat` : tours de chat a deux parties (04/12/2026, decision de Sam : 1 h) ;
      absente, elle suit `ttl`.

    Lot B2 : la duree etait implicite (5 min, valeur par defaut d'Anthropic). Une valeur
    inconnue est refusee, pas devinee (regle 6).
    """
    conf = (config or {}).get("prompt_caching") or {}
    brut = conf.get(cle, conf.get("ttl", "5m")) if cle != "ttl" else conf.get("ttl", "5m")
    valeur = str(brut).strip().lower()
    if valeur not in DUREES_DE_VIE_CACHE:
        raise ValueError(
            f"prompt_caching.{cle}={brut!r} : valeur inconnue (attendu l'une de {DUREES_DE_VIE_CACHE})"
        )
    return valeur


def systeme_en_texte(request: "LLMRequest") -> Optional[str]:
    """Prompt systeme en un seul texte (fournisseurs sans blocs) : fixe puis variable.

    Sans partie variable, rend `request.system_prompt` tel quel (pipeline inchange).
    """
    variable = getattr(request, "system_prompt_variable", None)
    if not variable:
        return request.system_prompt
    if not request.system_prompt:
        return variable
    return f"{request.system_prompt}\n\n{variable}"


class LLMRouterService:
    """
    Multi-profile LLM Router.

    Usage:
        router = get_llm_router()
        response = await router.complete(LLMRequest(
            prompt="...", agent_type="marcus"
        ))

    Profile is selected at init time from DH_DEPLOYMENT_PROFILE env var.
    Re-init (or call reload_config()) to switch profile at runtime.
    """

    # Max continuations for max_tokens stop_reason (CRIT-02 port)
    MAX_CONTINUATIONS = 3

    def __init__(self, config_path: Optional[str] = None, profile: Optional[str] = None):
        self.config_path = config_path or self._get_default_config_path()
        self.config = self._load_config()

        # Profile resolution : explicit arg > env var > YAML default
        self.profile = profile or self._resolve_active_profile()
        self._validate_profile()

        self.providers: Dict[str, Any] = {}
        self.async_providers: Dict[str, Any] = {}

        self.usage_log: List[Dict[str, Any]] = []
        self.session_cost_usd: float = 0.0

        self._init_providers()
        self._valider_routage_par_tache()

        logger.info(
            "LLM Router initialized : profile=%s, build_enabled=%s, config=%s",
            self.profile, self.is_build_enabled(), self.config_path,
        )

        # 23/08 — declarer les plafonds au meme endroit que le tier ne sert a
        # rien si personne ne verifie qu'ils s'appliquent. Le controle tourne au
        # demarrage et journalise ; il ne leve pas : une incoherence de
        # configuration ne doit pas empecher le demarrage, mais ne doit pas non
        # plus passer inapercue.
        self.verifier_coherence_routage()

        # G6 (06/12) : inventaire des modèles locaux servis (même interrupteur que MOD40),
        # dans un fil à part : un serveur local lent ne retarde pas le démarrage.
        try:
            from app.services.capability_resolver import inventorier_locaux, resolver_mode, MODE_OFF
            if resolver_mode() != MODE_OFF:
                import threading
                threading.Thread(target=inventorier_locaux, args=(self.config.get("providers", {}),),
                                 name="inventaire-modeles-locaux", daemon=True).start()
        except Exception as _inv_exc:  # défensif : ne bloque jamais le démarrage
            logger.warning("[MOD40] inventaire local ignoré : %s", _inv_exc)

    # ----------------------------------------------------------------------
    # Config loading
    # ----------------------------------------------------------------------

    def _get_default_config_path(self) -> str:
        candidates = [
            Path(__file__).parent.parent.parent / "config" / "llm_routing.yaml",
            settings.LLM_CONFIG_PATH,
            Path("config/llm_routing.yaml"),
        ]
        for path in candidates:
            if path.exists():
                return str(path)
        raise FileNotFoundError(f"LLM routing config not found. Tried: {candidates}")

    def _load_config(self) -> Dict[str, Any]:
        with open(self.config_path, 'r') as f:
            config = yaml.safe_load(f)
        return self._expand_env_vars(config)

    def _expand_env_vars(self, obj: Any) -> Any:
        if isinstance(obj, str):
            if obj.startswith("${") and obj.endswith("}"):
                var_name = obj[2:-1]
                val = os.environ.get(var_name)
                return val if val else None
            return obj
        if isinstance(obj, dict):
            return {k: self._expand_env_vars(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self._expand_env_vars(item) for item in obj]
        return obj

    def _resolve_active_profile(self) -> str:
        """Profile selection : DH_DEPLOYMENT_PROFILE env > YAML active_profile > YAML default."""
        active = self.config.get("active_profile")
        if active:
            return active
        return self.config.get("default_profile", "cloud")

    def _validate_profile(self):
        # Lot B2 : une duree de vie de cache inconnue arrete le demarrage (regle 6).
        duree_de_vie_cache(self.config)
        duree_de_vie_cache(self.config, "ttl_chat")
        profiles = self.config.get("profiles", {})
        if self.profile not in profiles:
            available = list(profiles.keys())
            raise ValueError(
                f"Profile '{self.profile}' not found in YAML. Available: {available}"
            )
        required_tiers = {"orchestrator", "worker"}
        missing = required_tiers - set(profiles[self.profile].keys())
        if missing:
            raise ValueError(
                f"Profile '{self.profile}' is missing required tiers: {missing}"
            )

    def verifier_fournisseurs_locaux(self, timeout_s: float = 3.0) -> List[str]:
        """Sonde chaque fournisseur LOCAL declare : l endpoint repond-il, et
        sert-il bien le model_id du YAML ?

        Retourne la liste des anomalies (vide = tout repond). Ne leve jamais :
        c est le journal qui porte l alerte, la plateforme doit demarrer meme
        Spark eteint (Free = chat, auth, pages ; ce n est pas le LLM local).

        Pourquoi (03/09/2026, revue vague A) : du 31/08 au 03/09, gpu_nemotron
        pointait un port mort (18080, tunnel Packet.ai eteint) ET un model_id
        que vLLM refusait en 404 ("nemotron-3-nano-30b-a3b" pour un serveur
        qui n a que "nemotron-lightning"). Aucun appel ne pouvait aboutir, et
        rien ne l a dit : pas de SDS lance, timeout de 600 s avant l erreur.
        Le comite, lui, a un garde-fou identique depuis le 30/08 et s est
        arrete proprement — c est comme ca qu on a vu le probleme.
        """
        anomalies: List[str] = []
        for nom, p in self.providers.items():
            if p.get("type") != ProviderType.LOCAL:
                continue
            base = (p.get("base_url") or "").rstrip("/")
            attendus = [m.get("model_id") for m in p.get("models", {}).values()]
            if not base:
                anomalies.append(f"{nom}: base_url vide")
                continue
            try:
                r = httpx.get(f"{base}/models", timeout=timeout_s)
                r.raise_for_status()
                servis = [m.get("id") for m in r.json().get("data", [])]
            except Exception as e:
                anomalies.append(f"{nom}: {base} injoignable ({type(e).__name__}: {e})")
                continue
            for mid in attendus:
                if mid not in servis:
                    anomalies.append(
                        f"{nom}: model_id '{mid}' absent de {base}/models — servis : {servis}"
                    )
        for a in anomalies:
            logger.error("[LLM] FOURNISSEUR LOCAL INOPERANT — %s", a)
        if not anomalies:
            logger.info("[LLM] fournisseurs locaux verifies : %d OK",
                        sum(1 for p in self.providers.values() if p.get("type") == ProviderType.LOCAL))
        return anomalies

    def reload_config(self, profile: Optional[str] = None):
        """Reload YAML + re-init providers. Useful for tests and profile switching."""
        self.config = self._load_config()
        if profile:
            self.profile = profile
        else:
            self.profile = self._resolve_active_profile()
        self._validate_profile()
        self.providers = {}
        self.async_providers = {}
        self._init_providers()

    # ----------------------------------------------------------------------
    # Provider initialization
    # ----------------------------------------------------------------------

    def _init_providers(self):
        providers_config = self.config.get("providers", {})

        if providers_config.get("ollama", {}).get("enabled", False):
            ollama_cfg = providers_config["ollama"]
            self.providers["local"] = {
                "type": ProviderType.LOCAL,
                "base_url": ollama_cfg.get("base_url", "http://localhost:11434"),
                "timeout": ollama_cfg.get("timeout_seconds", 300),
                "models": ollama_cfg.get("models", {}),
            }
            logger.info("Ollama provider configured")

        # ── Serveur GPU dedie (10/08/2026) ──────────────────────────────────
        # llama.cpp expose une API compatible OpenAI. Deux modeles servis sur
        # deux ports, joints par un tunnel SSH permanent (service tunnel-gpu).
        # On enregistre DEUX entrees distinctes — gpu_gemma et gpu_qwen — car
        # chaque modele a son propre port, contrairement aux autres
        # fournisseurs ou un point d'acces sert plusieurs modeles.
        if providers_config.get("gpu_local", {}).get("enabled", False):
            g = providers_config["gpu_local"]
            modeles = g.get("models", {})
            # ── CORRECTIF DU 16/08 ────────────────────────────────────────
            # Cette liste etait FIGEE sur ("gemma", "qwen"). Tout modele ajoute
            # au YAML n'etait jamais enregistre : le routeur cherchait
            # "gpu_qwen38", ne le trouvait pas, et basculait sur le repli.
            # Symptome observe : "Falling back from gpu_qwen38/qwen38 to
            # gpu_oss/oss", suivi de l'echec des deux — 8 lots crees, 0 genere.
            # Le meme defaut rendait gpt-oss inoperant depuis le 13/08 sans que
            # personne ne s'en apercoive, faute d'avoir lance un BUILD complet.
            #
            # On decouvre desormais les modeles a partir du YAML lui-meme :
            # chaque modele declare cherche sa cle base_url_<nom>, et retombe
            # sur base_url si elle est absente. Ajouter un modele ne demande
            # plus de toucher a ce fichier.
            for nom in modeles:
                url_cle = f"base_url_{nom}" if f"base_url_{nom}" in g else "base_url"
                self.providers[f"gpu_{nom}"] = {
                    "type": ProviderType.LOCAL,
                    "base_url": g.get(url_cle, ""),
                    # G3 : un modèle peut déclarer son propre délai (Bolt : sortie lente).
                    "timeout": (modeles[nom] or {}).get("timeout_seconds", g.get("timeout_seconds", 600)),
                    "models": {nom: modeles[nom]},
                }
                logger.info(f"[LLM] Fournisseur GPU '{nom}' sur {g.get(url_cle)}")

        if providers_config.get("anthropic", {}).get("enabled", False) and ANTHROPIC_AVAILABLE:
            api_key_env = providers_config["anthropic"].get("api_key_env", "ANTHROPIC_API_KEY")
            api_key = os.environ.get(api_key_env)
            if api_key:
                timeout = providers_config["anthropic"].get("timeout_seconds", 600)

                # FEAT-FOUNDRY-001 (09/08/2026) — point d'acces configurable.
                # Claude est disponible dans Microsoft Foundry depuis le
                # 29/06/2026, via la MEME Messages API, avec authentification
                # Entra ID ou cle d'API, facturation Azure et retention zero
                # disponible. Un grand compte qui a deja un contrat Microsoft
                # (cas du Credit Logement) peut donc faire tourner la
                # plateforme sur SON abonnement Azure, sans contrat Anthropic
                # separe et sans que ses donnees quittent son perimetre.
                #
                # Sans base_url : comportement inchange, API Anthropic directe.
                base_url = (
                    os.environ.get("ANTHROPIC_BASE_URL")
                    or providers_config["anthropic"].get("base_url")
                )
                extra = {"base_url": base_url} if base_url else {}
                if base_url:
                    logger.info(f"[LLM] Point d'acces Anthropic redirige vers {base_url}")

                self.providers["anthropic"] = {
                    "type": ProviderType.ANTHROPIC,
                    "client": Anthropic(api_key=api_key, timeout=float(timeout), **extra),
                    "models": providers_config["anthropic"].get("models", {}),
                }
                _fabrique_anthropic = (
                    lambda _k=api_key, _t=float(timeout), _x=dict(extra):
                    AsyncAnthropic(api_key=_k, timeout=_t, **_x)
                )
                self.async_providers["anthropic"] = {
                    "type": ProviderType.ANTHROPIC,
                    "client": _fabrique_anthropic(),
                    # 15/11/2026 : un client async par boucle d'evenements (voir
                    # _client_async_par_boucle).
                    "fabrique": _fabrique_anthropic,
                    "models": providers_config["anthropic"].get("models", {}),
                }
                logger.info("Anthropic provider initialized")

                # MOD40 : resolver de capacités au démarrage. Opt-in strict via
                # DH_MOD40_CAPABILITY_RESOLVER (off par défaut → no-op total, aucun
                # appel réseau). Mute le dict `models` partagé sync/async en mode apply.
                try:
                    from app.services.capability_resolver import warm_anthropic_capabilities
                    warm_anthropic_capabilities(
                        self.providers["anthropic"]["client"],
                        self.providers["anthropic"]["models"],
                    )
                except Exception as _mod40_exc:  # défensif : ne bloque jamais le démarrage
                    logger.warning("[MOD40] warmup ignoré: %s", _mod40_exc)
            else:
                logger.warning("%s not set, Anthropic disabled", api_key_env)

        if providers_config.get("openai", {}).get("enabled", False) and OPENAI_AVAILABLE:
            api_key_env = providers_config["openai"].get("api_key_env", "OPENAI_API_KEY")
            api_key = os.environ.get(api_key_env)
            if api_key:
                self.providers["openai"] = {
                    "type": ProviderType.OPENAI,
                    "client": OpenAI(api_key=api_key),
                    "models": providers_config["openai"].get("models", {}),
                }
                self.async_providers["openai"] = {
                    "type": ProviderType.OPENAI,
                    "client": AsyncOpenAI(api_key=api_key),
                    "models": providers_config["openai"].get("models", {}),
                }
                logger.info("OpenAI provider initialized")
            else:
                logger.warning("%s not set, OpenAI disabled", api_key_env)

    # ----------------------------------------------------------------------
    # Public accessors
    # ----------------------------------------------------------------------

    def get_active_profile(self) -> str:
        return self.profile

    def is_build_enabled(self) -> bool:
        from app.utils.build_ouvert import build_ouvert
        return build_ouvert() and bool(self.config["profiles"][self.profile].get("build_enabled", True))

    def get_tier_for_agent(self, agent_type: str) -> AgentTier:
        """Map agent_type -> tier via YAML. Un agent inconnu retombe sur WORKER.

        23/08 — le repli existait deja, mais **en silence**. Il y avait un
        warning quand le *tier* etait invalide (fichier YAML mal ecrit) et
        aucun quand l'*agent* etait inconnu (faute de frappe a l'appel). C'est
        l'inverse de l'utile : le second cas se produit a chaque cle absente de
        la carte, et route Marcus sur Sonnet au lieu d'Opus sans laisser de
        trace. Le SDS est produit, facture, livre — et rien ne dit qu'il a ete
        redige par le mauvais modele.

        Le repli sur WORKER est conserve : c'est un defaut sur, un worker coute
        moins cher qu'un orchestrateur. Ce qui change, c'est le silence.
        """
        normalized = (agent_type or "").lower().replace("-", "_").replace(" ", "_")
        tier_map = self.config.get("agent_tier_map", {})

        if normalized not in tier_map:
            logger.warning(
                "[ROUTAGE] Agent inconnu '%s' (normalise : '%s') — repli sur WORKER. "
                "Si cet agent doit raisonner, l'ajouter a agent_tier_map dans "
                "config/llm_routing.yaml. Cles connues : %s",
                agent_type, normalized, ", ".join(sorted(tier_map)) or "(carte vide)",
            )
            return AgentTier.WORKER

        tier_str = tier_map[normalized]
        try:
            return AgentTier(tier_str)
        except ValueError:
            logger.warning(
                "[ROUTAGE] Tier '%s' invalide pour l'agent '%s' dans agent_tier_map "
                "— repli sur WORKER. Valeurs attendues : %s",
                tier_str, agent_type, ", ".join(t.value for t in AgentTier),
            )
            return AgentTier.WORKER

    def get_max_tokens_for_agent(self, agent_type: str, tier: Optional[AgentTier] = None) -> int:
        """Plafond de sortie d'un agent, lu dans le YAML — plus dans le code.

        23/08 — les plafonds vivaient dans le code alors que le routage de
        modele vit dans ce YAML : le tier venait du fichier, le plafond du
        code, et rien ne verifiait leur coherence. Meme famille que les 52
        chemins absolus du P2 — un parametre d'execution loge au mauvais
        endroit.

        Trois defauts se superposaient, sans se connaitre :
          LLMRequest.max_tokens        = 4096
          llm_service, trois chemins   = 16000
          sites d'appel                = 500, 1500, 2000, 32000

        Lequel s'applique dependait du chemin emprunte. Ils sont desormais
        declares dans `max_tokens` du YAML, par tier, avec surcharge par agent.

        La diversite des valeurs reste voulue : 500 pour une classification et
        32000 pour la redaction d'un SDS sont deux taches sans rapport. Ce qui
        change, c'est qu'elles sont lisibles au meme endroit que la decision de
        modele.
        """
        normalized = (agent_type or "").lower().replace("-", "_").replace(" ", "_")
        conf = self.config.get("max_tokens", {}) or {}

        # Un site d'appel declare (sophie_chat, hitl, change_request...) n'est
        # PAS un agent : il porte son plafond et n'a pas de tier. On le resout
        # avant toute recherche de tier, sinon get_tier_for_agent l'annoncerait
        # comme « agent inconnu » a chaque appel — un avertissement qu'on
        # apprendrait a ignorer, et le dispositif ne vaudrait plus rien.
        contextes = conf.get("par_contexte") or {}
        if normalized in contextes:
            return int(contextes[normalized])

        par_agent = conf.get("par_agent") or {}
        if normalized in par_agent:
            return int(par_agent[normalized])

        if tier is None:
            tier = self.get_tier_for_agent(agent_type)
        par_tier = (conf.get("par_tier") or {})
        if tier.value in par_tier:
            return int(par_tier[tier.value])

        defaut = int(conf.get("defaut", 16000))
        logger.warning(
            "[ROUTAGE] Aucun plafond declare pour l'agent '%s' (tier %s) — "
            "repli sur le defaut %d. Declarer max_tokens.par_agent ou "
            "max_tokens.par_tier dans config/llm_routing.yaml.",
            agent_type, tier.value, defaut,
        )
        return defaut

    def verifier_coherence_routage(self) -> List[str]:
        """Controle de coherence du routage, appele au demarrage.

        23/08 — le defaut signale n'etait pas la diversite des plafonds, c'est
        que **le tier venait du YAML, le plafond du code, et rien ne verifiait
        leur coherence**. Ce controle est la contrepartie du deplacement des
        plafonds dans le YAML : les declarer au meme endroit ne sert a rien si
        personne ne verifie qu'ils s'appliquent.

        Rend la liste des anomalies. Journalisees en WARNING, pas levees : une
        incoherence de configuration ne doit pas empecher le demarrage, mais
        elle ne doit pas non plus passer inapercue.
        """
        anomalies: List[str] = []
        tier_map = self.config.get("agent_tier_map", {}) or {}
        conf = self.config.get("max_tokens", {}) or {}

        # 1. Une surcharge par_agent qui ne designe aucun agent connu est morte :
        #    elle ne s'appliquera jamais, et personne ne le saura.
        for agent in (conf.get("par_agent") or {}):
            if agent not in tier_map:
                anomalies.append(
                    f"max_tokens.par_agent['{agent}'] ne correspond a aucune cle "
                    f"de agent_tier_map — entree morte, elle ne s'appliquera jamais. "
                    f"Si c'est un site d'appel et non un agent, la deplacer dans "
                    f"max_tokens.par_contexte."
                )

        # 2. Un tier declare dans par_tier doit exister dans l'enumeration.
        valides = {t.value for t in AgentTier}
        for tier in (conf.get("par_tier") or {}):
            if tier not in valides:
                anomalies.append(
                    f"max_tokens.par_tier['{tier}'] n'est pas un tier connu "
                    f"({', '.join(sorted(valides))})"
                )

        # 3. Un plafond declare doit tenir dans la fenetre de sortie du modele
        #    routee pour ce tier. NON VERIFIABLE AUJOURD'HUI : aucun modele ne
        #    declare `max_output_tokens` dans providers.*.models. C'est un
        #    constat en soi — l'incoherence se decouvre a l'execution, sur un
        #    livrable en cours. Le controle s'active des qu'un modele declare
        #    sa fenetre.
        for prov, pconf in (self.config.get("providers") or {}).items():
            for nom, mconf in ((pconf or {}).get("models") or {}).items():
                fenetre = (mconf or {}).get("max_output_tokens")
                if fenetre is None:
                    continue
                for source in ("par_tier", "par_agent", "par_contexte"):
                    for cle, plafond in (conf.get(source) or {}).items():
                        if int(plafond) > int(fenetre):
                            anomalies.append(
                                f"max_tokens.{source}['{cle}'] = {plafond} depasse la "
                                f"fenetre de sortie de {prov}/{nom} ({fenetre})"
                            )

        for a in anomalies:
            logger.warning("[ROUTAGE] Incoherence de configuration : %s", a)
        if not anomalies:
            logger.info(
                "[ROUTAGE] Coherence verifiee : %d agents dans agent_tier_map, "
                "%d surcharges par agent, %d par contexte.",
                len(tier_map), len(conf.get("par_agent") or {}),
                len(conf.get("par_contexte") or {}),
            )
        return anomalies

    # ----------------------------------------------------------------------
    # Routing
    # ----------------------------------------------------------------------

    def _select_provider(self, request: LLMRequest) -> str:
        """
        Select provider/model for a request based on the active profile.

        Returns e.g. "anthropic/claude-opus" or "local/mixtral".
        """
        if request.force_provider:
            return request.force_provider

        # G2 : une tâche déclarée dans `routage_par_tache` l'emporte sur le profil et le palier.
        regle = self.regle_tache(request)
        if regle is not None:
            return regle["fournisseur"]

        tier = AgentTier.WORKER
        if request.force_tier:
            # 29/11/2026 (Sam) : le WBS par destinataire passe sur le modele « worker » (Sonnet en
            # profil cloud) sans changer le reste de l'architecte ; independant du profil actif.
            tier = AgentTier(request.force_tier)
        elif request.agent_type:
            tier = self.get_tier_for_agent(request.agent_type)
        elif request.task_type is not None:
            # Legacy TaskComplexity fallback
            try:
                legacy = request.task_type.value if hasattr(request.task_type, "value") else str(request.task_type)
                if legacy in ("complex", "critical", "orchestrator"):
                    tier = AgentTier.ORCHESTRATOR
            except Exception:
                pass

        profile_cfg = self.config["profiles"][self.profile]
        provider = profile_cfg.get(tier.value)
        if not provider:
            raise RuntimeError(
                f"Profile '{self.profile}' is missing tier '{tier.value}' mapping"
            )

        # Tier-based override (Phase 3.4) — appliqué uniquement quand
        # subscription_tier est passé explicitement dans la request.
        # Permet par ex. de router les orchestrators non-Marcus en Sonnet
        # pour le tier Pro 49€, tout en gardant Marcus en Opus.
        tier_overrides = profile_cfg.get("tier_overrides") or {}
        sub_tier = (request.subscription_tier or "").lower().strip()
        if sub_tier and sub_tier in tier_overrides:
            override = tier_overrides[sub_tier] or {}
            agent_normalized = (request.agent_type or "").lower().replace("-", "_").replace(" ", "_")
            keep_list = [a.lower() for a in (override.get("agents_keep_orchestrator") or [])]

            if tier == AgentTier.ORCHESTRATOR and agent_normalized not in keep_list:
                forced = override.get("orchestrator_default")
                if forced:
                    logger.debug(
                        "tier_override: tier=%s agent=%s → forcing %s (was %s)",
                        sub_tier, agent_normalized, forced, provider,
                    )
                    return forced
            # Worker tier — B2 (03/09/2026) : `worker_default` honore, meme
            # mecanisme que l orchestrateur. Sans lui, le Free sous profil cloud
            # envoyait ses ouvriers en Sonnet, que model_pricing refuse au Free.
            if tier == AgentTier.WORKER:
                forced = override.get("worker_default")
                if forced:
                    logger.debug(
                        "tier_override: tier=%s agent=%s → forcing worker %s (was %s)",
                        sub_tier, agent_normalized, forced, provider,
                    )
                    return forced

        return provider

    # ------------------------------------------------------------------
    # G2 — routage par tâche
    # ------------------------------------------------------------------

    CLES_REGLE_TACHE = frozenset({"fournisseur", "repli", "motif", "plafond_sortie"})
    #: Mission WBS, complément reprise (07/12) : plafond de jetons de sortie par genre d'appel.
    GENRES_PLAFOND_SORTIE = frozenset({"lot", "passe"})

    @staticmethod
    def cle_tache(agent_type: Optional[str], tache: Optional[str]) -> Optional[str]:
        """« agent/tâche » avec l'identifiant canonique du registre des agents (architect → marcus)."""
        if not agent_type or not tache:
            return None
        from app.services.agents_registry import try_resolve_agent_id
        agent = try_resolve_agent_id(agent_type) or str(agent_type).lower()
        return f"{agent}/{str(tache).lower()}"

    def regle_tache(self, request: "LLMRequest") -> Optional[Dict[str, Any]]:
        cle = self.cle_tache(request.agent_type, request.tache)
        if cle is None:
            return None
        return (self.config.get("routage_par_tache") or {}).get(cle)

    def _valider_routage_par_tache(self) -> None:
        """Au démarrage : clé « agent/tâche » d'un agent connu, fournisseurs enregistrés, aucune
        option inconnue. Une valeur inconnue arrête le démarrage (règle 6) : elle ne s'appliquerait
        jamais, et rien ne le dirait."""
        from app.services.agents_registry import try_resolve_agent_id
        for cle, regle in (self.config.get("routage_par_tache") or {}).items():
            agent, sep, tache = str(cle).partition("/")
            if not sep or not agent or not tache:
                raise ValueError(f"routage_par_tache : clé {cle!r} illisible (attendu « agent/tâche »)")
            if try_resolve_agent_id(agent) != agent:
                raise ValueError(f"routage_par_tache : agent {agent!r} inconnu ou non canonique "
                                 f"(clé {cle!r}, voir agents_registry.yaml)")
            if not isinstance(regle, dict) or not regle.get("fournisseur"):
                raise ValueError(f"routage_par_tache[{cle!r}] : « fournisseur » obligatoire")
            inconnues = set(regle) - self.CLES_REGLE_TACHE
            if inconnues:
                raise ValueError(f"routage_par_tache[{cle!r}] : option(s) inconnue(s) {sorted(inconnues)} "
                                 f"(connues : {sorted(self.CLES_REGLE_TACHE)})")
            for role in ("fournisseur", "repli"):
                fournisseur = regle.get(role)
                if fournisseur is None:
                    continue
                nom, _, modele = str(fournisseur).partition("/")
                if nom == "local":
                    continue
                conf = self.providers.get(nom)
                if conf is None or modele not in (conf.get("models") or {}):
                    raise ValueError(f"routage_par_tache[{cle!r}] : {role} {fournisseur!r} non "
                                     f"enregistré par le routeur (providers du YAML)")
            if "plafond_sortie" in regle:
                self._valider_plafond_sortie(cle, regle["plafond_sortie"])

    def _valider_plafond_sortie(self, cle: str, plafond: Any) -> None:
        """`plafond_sortie` : {genre: entier > 0} pour chaque genre de GENRES_PLAFOND_SORTIE, rien
        d'autre. Une valeur illisible arrête le démarrage : elle ne doit pas être devinée."""
        prefixe = f"routage_par_tache[{cle!r}].plafond_sortie : "
        if not isinstance(plafond, dict):
            raise ValueError(prefixe + f"dictionnaire {{genre: jetons}} attendu, reçu {plafond!r}")
        if set(plafond) != self.GENRES_PLAFOND_SORTIE:
            raise ValueError(prefixe + f"genres attendus {sorted(self.GENRES_PLAFOND_SORTIE)}, "
                             f"reçus {sorted(map(str, plafond))}")
        for genre, valeur in plafond.items():
            if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur <= 0:
                raise ValueError(prefixe + f"{genre} = {valeur!r} : entier positif de jetons attendu")

    def plafond_sortie(self, cle: str, genre: str) -> int:
        """Plafond de jetons de sortie d'un appel de la tâche `cle` (ex. « marcus/wbs ») pour le
        genre `genre`. Absent ou illisible : ValueError (aucune valeur par défaut, règle 6)."""
        regle = (self.config.get("routage_par_tache") or {}).get(cle) or {}
        if "plafond_sortie" not in regle:
            raise ValueError(f"routage_par_tache[{cle!r}].plafond_sortie absent de llm_routing.yaml : "
                             "le plafond de sortie de chaque appel n'est pas deviné")
        self._valider_plafond_sortie(cle, regle["plafond_sortie"])
        if genre not in regle["plafond_sortie"]:
            raise ValueError(f"routage_par_tache[{cle!r}].plafond_sortie : genre {genre!r} inconnu")
        return int(regle["plafond_sortie"][genre])

    def get_transport_timeout_for_agent(self, agent_type: str, tache: Optional[str] = None) -> int:
        """Delai de lecture (s) du fournisseur sur lequel l'agent est route.

        28/11/2026 (atelier) : l'orchestrateur enveloppe chaque agent dans un
        asyncio.wait_for (900 s pour l'architecte). Quand le delai de lecture du
        fournisseur est plus long (gpu_local a 1 800 s pour Inkling), l'enveloppe
        coupe un appel encore legitime et le fil d'execution continue de charger
        le GPU. L'orchestrateur lit donc ici le delai de transport pour ne jamais
        couper avant lui. Profil actif, sans surcharge d'abonnement. 0 si
        inconnu.

        Fusion 06/12 : `tache` suit le routage par tâche du studio (G2) — le WBS
        de Marcus part sur Bolt (2 400 s par appel) quel que soit le profil.
        """
        try:
            provider_str = self._select_provider(LLMRequest(prompt="", agent_type=agent_type, tache=tache))
            provider_name = provider_str.split("/", 1)[0]
            return int(self.providers.get(provider_name, {}).get("timeout", 0) or 0)
        except Exception:
            return 0

    def _fallback_for(self, provider_str: str) -> Optional[str]:
        """Get the fallback provider for a given provider, scoped to the active profile."""
        chain = self.config["profiles"][self.profile].get("fallback_chain", {}) or {}
        return chain.get(provider_str)

    def _get_model_id(self, provider_str: str) -> str:
        provider_name, model_name = provider_str.split("/", 1)
        if provider_name == "local":
            return model_name
        provider_config = self.providers.get(provider_name, {})
        models = provider_config.get("models", {})
        model_config = models.get(model_name, {})
        return model_config.get("model_id", model_name)

    def _resoudre_tarif(self, provider_str: str) -> Dict[str, float]:
        """Tarif d'un fournisseur/modele, resolu EXPLICITEMENT (BILL-09).

        `_calculate_cost` lisait `pricing[provider_str]` et, sur cle absente,
        rendait un dictionnaire vide : `pricing.get("input", 0)` donnait alors
        un cout de 0. Mesure du 16/09 : le concierge force
        `anthropic/claude-sonnet-4-6`, cle qui n'existe pas dans le bloc
        `pricing` (indexe par `anthropic/claude-sonnet`), donc chaque tour
        public etait compte 0 et le plafond de 20 USD/jour ne montait jamais.

        Resolution, dans l'ordre :
          1. la cle exacte du bloc `pricing` ;
          2. la cle `fournisseur/alias` dont le `model_id` correspond au
             modele demande — c'est ce qui rattrape une forme versionnee ;
          3. un fournisseur local ou GPU : cout CONNU et nul ;
          4. sinon, refus explicite. Un tarif inconnu ne vaut pas zero.
        """
        tarifs = self.config.get("pricing", {}) or {}
        exact = tarifs.get(provider_str)
        if exact:
            return exact

        nom_fournisseur, _, nom_modele = provider_str.partition("/")

        # Un modele servi localement ne coute rien, et c'est un zero connu.
        if nom_fournisseur == "local" or nom_fournisseur.startswith("gpu_"):
            return {"input": 0.0, "output": 0.0}

        # Forme versionnee : on cherche la cle dont le model_id correspond.
        for cle, tarif in tarifs.items():
            cle_fournisseur, _, cle_alias = cle.partition("/")
            if cle_fournisseur != nom_fournisseur:
                continue
            modeles = (self.providers.get(cle_fournisseur, {}) or {}).get("models", {}) or {}
            model_id = (modeles.get(cle_alias, {}) or {}).get("model_id")
            if model_id and model_id == nom_modele:
                return tarif

        raise UnknownProviderPricingError(provider_str)

    def _client_async_par_boucle(self, fournisseur: str):
        """Client async lie a la boucle d'evenements COURANTE.

        15/11/2026 (smoke exec 183, 9 echecs « Event loop is closed ») : le
        client AsyncAnthropic etait partage par toutes les boucles. Or chaque
        appel synchrone (`complete_sync`) cree puis ferme sa propre boucle
        (`asyncio.run`, souvent dans un thread). Les connexions httpx gardees
        en reserve restaient liees a des boucles fermees, et leur reutilisation
        ou leur fermeture plantait l'appel suivant — Olivia perdait des lots,
        Marcus rendait une analyse vide. Un client par boucle supprime le
        partage ; il disparait avec sa boucle (dictionnaire a cles faibles).
        """
        entree = self.async_providers.get(fournisseur, {})
        fabrique = entree.get("fabrique")
        if fabrique is None:
            return entree.get("client")
        try:
            boucle = asyncio.get_running_loop()
        except RuntimeError:
            return entree.get("client")
        import weakref
        cache = entree.get("par_boucle")
        if cache is None:
            cache = weakref.WeakKeyDictionary()
            entree["par_boucle"] = cache
        client = cache.get(boucle)
        if client is None:
            client = fabrique()
            cache[boucle] = client
        return client

    #: Multiplicateurs Anthropic du prix d'entree : ecriture cache 5 min et 1 h. La lecture depend du
    #: modele (`LECTURE_CACHE_X_PAR_MODELE`, `_lecture_cache_x`).
    CACHE_ECRITURE_X = 1.25
    CACHE_ECRITURE_1H_X = 2.0   # 29/11/2026 : ecriture cache 1 h (bloc commun marque par MARQUEUR_CACHE)

    def _lecture_cache_x(self, provider_str: str) -> float:
        """Multiplicateur du prix d'entree pour une lecture en cache (correctifs du 11/12, B).

        Lu dans `LECTURE_CACHE_X_PAR_MODELE` par model_id (alias du YAML resolu, ou forme
        versionnee telle quelle). Modele absent : `LECTURE_CACHE_X_DEFAUT` (0,1 x, cas general de
        la grille), et le journal le dit en nommant le modele — pas de repli silencieux.
        """
        try:
            model_id = self._get_model_id(provider_str)
        except Exception:  # routeur partiel (tests) : on garde le nom tel quel
            model_id = provider_str.partition("/")[2] or provider_str
        x = LECTURE_CACHE_X_PAR_MODELE.get(model_id)
        if x is None:
            logger.warning(
                "[LLM] Lecture de cache : modele %s (%s) absent de LECTURE_CACHE_X_PAR_MODELE ; "
                "multiplicateur par defaut %s x le prix d'entree. Ajoutez-le a la table "
                "(llm_router_service.py) d'apres la grille Anthropic.",
                model_id, provider_str, LECTURE_CACHE_X_DEFAUT,
            )
            x = LECTURE_CACHE_X_DEFAUT
        return x

    def _calculate_cost(self, provider_str: str, tokens_in: int, tokens_out: int,
                        cache_read: int = 0, cache_create: int = 0,
                        ttl: Optional[str] = None,
                        cache_create_1h: Optional[int] = None) -> float:
        """Cout en USD d'un appel. Leve si le tarif est inconnu (BILL-09).

        15/11/2026 : les jetons ecrits (x1,25) et lus dans le cache sont
        comptes ; ils sont hors de `tokens_in` et etaient donc ignores.
        11/12/2026 (B) : la lecture prend le multiplicateur du modele (`_lecture_cache_x`) :
        0,05 x pour Opus 5.5 et Sonnet 5.5, 0,1 x sinon (0,10 x pour tous avant).
        """
        pricing = self._resoudre_tarif(provider_str)
        prix_in = pricing.get("input", 0)
        # Un modele gratuit (local, GPU) n'a pas de multiplicateur a chercher : 0 x n = 0.
        lecture_x = self._lecture_cache_x(provider_str) if (cache_read and prix_in) else 0.0
        # Lot B2 : l'ecriture coute x1,25 a 5 min (CACHE_ECRITURE_X, inchange) et x2 a 1 h.
        # 04/12 : `ttl` est celui de l'appel (1 h pour le chat) ; absent, celui du pipeline.
        ttl = ttl or duree_de_vie_cache(getattr(self, "config", None))
        ecriture_x = self.CACHE_ECRITURE_X if ttl == "5m" else ECRITURE_CACHE_X["1h"]
        if cache_create_1h is None:
            cout_ecriture = cache_create * ecriture_x
        else:
            # Atelier 29/11 (MARQUEUR_CACHE) : un meme appel peut ecrire un bloc 1 h (partie commune
            # du prompt) a cote du point de cache du systeme. Quand Anthropic detaille l'ecriture
            # (`cache_creation.ephemeral_1h_input_tokens`), chaque part prend son prix.
            cache_5m = max(0, cache_create - cache_create_1h)
            cout_ecriture = cache_5m * self.CACHE_ECRITURE_X + cache_create_1h * self.CACHE_ECRITURE_1H_X
        cost_in = ((tokens_in + cout_ecriture
                    + cache_read * lecture_x) / 1_000_000) * prix_in
        cost_out = (tokens_out / 1_000_000) * pricing.get("output", 0)
        return round(cost_in + cost_out, 6)

    def _cout_ou_zero_journalise(self, provider_str: str, tokens_in: int,
                                 tokens_out: int, cache_read: int = 0,
                                 cache_create: int = 0, ttl: Optional[str] = None,
                                 cache_create_1h: Optional[int] = None) -> float:
        """Cout de l'appel pour les chemins qui ne peuvent pas echouer ici.

        Un appel deja parti et deja facture par le fournisseur ne doit pas se
        transformer en erreur cote client parce que notre table de prix est
        incomplete. Mais le trou est CRIE, pas avale : c'est la difference avec
        le zero silencieux d'avant.
        """
        try:
            return self._calculate_cost(provider_str, tokens_in, tokens_out,
                                        cache_read=cache_read, cache_create=cache_create, ttl=ttl,
                                        cache_create_1h=cache_create_1h)
        except UnknownProviderPricingError:
            logger.critical(
                "[LLM] TARIF INCONNU pour %s : le cout de cet appel est compte 0 "
                "faute de tarif. Ajoutez-le au bloc `pricing` de "
                "config/llm_routing.yaml — un garde-fou de budget qui compte 0 "
                "ne garde rien.", provider_str,
            )
            return 0.0

    # ----------------------------------------------------------------------
    # Provider calls
    # ----------------------------------------------------------------------

    async def _call_ollama(self, request: LLMRequest, model: str) -> LLMResponse:
        start_time = time.time()
        ollama_cfg = self.providers.get("local", {})
        if not ollama_cfg:
            return LLMResponse(
                content="", provider=f"local/{model}", model_id=model,
                tokens_in=0, tokens_out=0, cost_usd=0.0, latency_ms=0,
                success=False, error="Ollama provider not initialized",
            )

        base_url = ollama_cfg.get("base_url", "http://localhost:11434")
        timeout = ollama_cfg.get("timeout", 300)

        payload = {
            "model": model,
            "prompt": request.prompt,
            "stream": False,
            "options": {
                "temperature": request.temperature,
                "num_predict": request.max_tokens,
            },
        }
        if request.system_prompt or request.system_prompt_variable:
            payload["system"] = systeme_en_texte(request)

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(f"{base_url}/api/generate", json=payload)
                resp.raise_for_status()
                data = resp.json()

            content = data.get("response", "")
            tokens_out = data.get("eval_count", len(content) // 4)
            tokens_in = data.get("prompt_eval_count", len(request.prompt) // 4)
            latency_ms = int((time.time() - start_time) * 1000)

            return LLMResponse(
                content=content, provider=f"local/{model}", model_id=model,
                tokens_in=tokens_in, tokens_out=tokens_out, cost_usd=0.0,
                latency_ms=latency_ms, success=True,
                stop_reason=data.get("done_reason", "stop"),
            )
        except Exception as e:
            latency_ms = int((time.time() - start_time) * 1000)
            logger.error("Ollama call failed: %s", e)
            return LLMResponse(
                content="", provider=f"local/{model}", model_id=model,
                tokens_in=0, tokens_out=0, cost_usd=0.0, latency_ms=latency_ms,
                success=False, error=str(e),
            )

    async def _call_gpu_local(self, request: LLMRequest, model: str,
                              provider_name: str) -> LLMResponse:
        """Appelle un modele servi par llama.cpp sur le serveur GPU dedie.

        Format OpenAI (/v1/chat/completions), joint par un tunnel SSH.

        PARTICULARITE DES MODELES DE RAISONNEMENT : Gemma 4 remplit
        `reasoning_content` avant `content`. Un max_tokens trop bas est
        entierement consomme par la reflexion et `content` revient VIDE —
        constate le 10/08 avec 30 jetons. On garantit donc un plancher.
        """
        import time

        cfg = self.providers.get(provider_name) or self.providers.get(f"gpu_{model}")
        if not cfg:
            return LLMResponse(content="", provider="gpu_local", model_id=model,
                               tokens_in=0, tokens_out=0, cost_usd=0.0, latency_ms=0,
                               success=False, error=f"fournisseur {provider_name} absent")

        base = (cfg.get("base_url") or "").rstrip("/")
        cfg_modele = (cfg.get("models") or {}).get(model, {}) or {}
        # 05/09 : identifiant SERVI (model_id), pas la cle YAML. La cle dans
        # LLMResponse.model_id faisait echouer le tarif ("No pricing row for
        # model nemotron") : ligne de credit PERDUE, constate au premier
        # parcours Free reel.
        modele_servi = cfg_modele.get("model_id") or model
        messages = []
        if getattr(request, "system_prompt", None) or getattr(request, "system_prompt_variable", None):
            messages.append({"role": "system", "content": systeme_en_texte(request)})
        messages.append({"role": "user", "content": request.prompt})

        # 05/09 : envoyer le model_id du YAML, pas la CLE. La cle "nemotron"
        # arrivait telle quelle a vLLM, qui ne connait que "nemotron-lightning" :
        # 404, reponse vide, et Sophie repondait 200 avec une chaine vide.
        # Constate au premier parcours Free de bout en bout, le 03/09.
        charge = {
            "model": modele_servi,
            "messages": messages,
            # Plancher a 2000 : en dessous, la reflexion mange tout.
            "max_tokens": max(int(getattr(request, "max_tokens", 4096) or 4096), 2000),
        }
        temp = getattr(request, "temperature", None)
        if temp is not None:
            charge["temperature"] = temp

        # ── DESACTIVATION DE LA REFLEXION (16/08) ─────────────────────────
        # Les modeles de raisonnement locaux — Qwen 3.8, gpt-oss, Gemma —
        # produisent un bloc de reflexion AVANT leur reponse. Laisses libres,
        # ils consomment tout le budget de jetons dedans et ne repondent jamais.
        # Mesure du 16/08 sur Qwen 3.8 27B : 1400 jetons produits, contenu VIDE.
        # Avec enable_thinking=false : reponse complete et code Apex correct.
        #
        # C est tres probablement la vraie cause de l echec du 15/08, ou Marcus
        # et Emma recevaient "JSON parse error: Empty response" — on avait mis
        # cela sur le compte du format de sortie.
        #
        # Le plancher a 2000 jetons ci-dessus reste utile en repli : si un
        # fournisseur ignore ce parametre, il faut au moins de quoi finir.
        # PARAMETRABLE PAR MODELE (remarque de Sam, 16/08) : le SDS a besoin de
        # reflexion — Marcus fait de l architecture, Emma de la recherche. Le
        # BUILD transforme une specification deja ecrite en code, le raisonnement
        # y sert moins. On ne desactive donc pas globalement : chaque modele
        # declare son comportement dans llm_routing.yaml.
        #
        # Defaut : reflexion DESACTIVEE. C est le reglage sur pour un premier
        # essai — un modele qui ne repond pas est pire qu un modele qui repond
        # sans avoir reflechi. Passer reasoning: true quand le budget de jetons
        # est large et que la tache le justifie.
        if not cfg_modele.get("reasoning", False):
            charge["chat_template_kwargs"] = {"enable_thinking": False}
        else:
            # Reflexion active : il FAUT de la marge, sinon elle mange tout.
            charge["max_tokens"] = max(charge["max_tokens"], 6000)

        debut = time.time()
        try:
            # httpx plutot qu'aiohttp : deja utilise par _call_ollama, pas de
            # dependance nouvelle a installer.
            async with httpx.AsyncClient(timeout=cfg.get("timeout", 600)) as client:
                r = await client.post(f"{base}/chat/completions", json=charge)
                if r.status_code != 200:
                    return LLMResponse(content="", provider=provider_name, model_id=modele_servi,
                                       tokens_in=0, tokens_out=0, cost_usd=0.0,
                                       latency_ms=int((time.time()-debut)*1000),
                                       success=False,
                                       error=f"HTTP {r.status_code} : {r.text[:200]}")
                d = r.json()

            msg = (d.get("choices") or [{}])[0].get("message", {})
            contenu = msg.get("content") or ""
            if not contenu and msg.get("reasoning_content"):
                # Le modele a tout mis dans la reflexion : on la renvoie plutot
                # que du vide, en le signalant.
                logger.warning(
                    f"[LLM] {provider_name} : content vide, reasoning_content utilise "
                    f"(max_tokens peut-etre trop bas)")
                contenu = msg["reasoning_content"]

            u = d.get("usage") or {}
            return LLMResponse(
                content=contenu, provider=provider_name, model_id=modele_servi, success=True,
                tokens_in=u.get("prompt_tokens", 0),
                tokens_out=u.get("completion_tokens", 0),
                latency_ms=int((time.time() - debut) * 1000),
                cost_usd=0.0,      # cout fixe : le forfait GPU, pas au jeton
                stop_reason=(d.get("choices") or [{}])[0].get("finish_reason"),
            )
        except Exception as e:
            # 27/11/2026 (atelier, execution 4, Marcus 3.2a) : httpx.ReadTimeout
            # a un str() VIDE. L'erreur remontait en "unknown error" et rien ne
            # disait que le delai de lecture (timeout_seconds) etait depasse.
            # On garde toujours le type de l'exception et la latence mesuree.
            latence_ms = int((time.time() - debut) * 1000)
            detail = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
            return LLMResponse(content="", provider=provider_name, model_id=modele_servi,
                               tokens_in=0, tokens_out=0, cost_usd=0.0,
                               latency_ms=latence_ms,
                               success=False,
                               error=f"{detail} (apres {latence_ms // 1000} s)"[:200])

    async def _call_anthropic(self, request: LLMRequest, model_id: str, provider_str: str) -> LLMResponse:
        """Call Anthropic Claude API with automatic continuation on max_tokens (CRIT-02 port)."""
        start_time = time.time()

        async_client = self._client_async_par_boucle("anthropic")
        if not async_client:
            return LLMResponse(
                content="", provider=provider_str, model_id=model_id,
                tokens_in=0, tokens_out=0, cost_usd=0.0, latency_ms=0,
                success=False, error="Anthropic client not initialized",
            )

        # Phase 3.5 : prompt caching — éligible si cache_system=True ET system_prompt
        # assez long (~1024 tokens min côté Anthropic, ~4096 chars en pratique).
        # Anthropic refuse silencieusement le cache_control si trop court → on filtre côté client.
        cache_eligible = (
            request.cache_system
            and request.system_prompt is not None
            and len(request.system_prompt) >= 4096
        )
        if request.cache_system and not cache_eligible:
            logger.debug(
                "cache_system requested but skipped: system_prompt too short "
                "(%d chars, need >=4096) or absent",
                len(request.system_prompt or ""),
            )

        # Lot B2 : point de cache {"type": "ephemeral"} a 5 min (inchange a l'octet),
        # avec "ttl": "1h" si llm_routing.yaml le demande.
        # 04/12 (decision de Sam) : les tours de chat a deux parties prennent `ttl_chat`.
        variable = request.system_prompt_variable
        ttl = duree_de_vie_cache(getattr(self, "config", None), "ttl_chat" if variable else "ttl")
        point_de_cache = {"type": "ephemeral"} if ttl == "5m" else {"type": "ephemeral", "ttl": ttl}

        def _build_kwargs(messages: List[Dict[str, str]]) -> Dict[str, Any]:
            kw = {"model": model_id, "max_tokens": request.max_tokens, "messages": messages}
            if variable:
                # Lot B2 : partie fixe d'abord (point de cache, si eligible), partie
                # variable ensuite. 04/12 (decision de Sam) : la partie variable (contexte
                # du projet, stable dans une conversation) a son propre point de cache ;
                # un changement de projet ou de langue ne casse que ce second bloc.
                blocs = []
                if request.system_prompt:
                    fixe = {"type": "text", "text": request.system_prompt}
                    if cache_eligible:
                        fixe["cache_control"] = dict(point_de_cache)
                    blocs.append(fixe)
                bloc_variable = {"type": "text", "text": variable}
                if cache_eligible:
                    bloc_variable["cache_control"] = dict(point_de_cache)
                blocs.append(bloc_variable)
                kw["system"] = blocs
            elif request.system_prompt:
                if cache_eligible:
                    # Format multi-block obligatoire pour cache_control. Un seul bloc
                    # cached marqué ephemeral (TTL 5 min côté Anthropic).
                    kw["system"] = [{
                        "type": "text",
                        "text": request.system_prompt,
                        "cache_control": dict(point_de_cache),
                    }]
                else:
                    kw["system"] = request.system_prompt
            # Opus 4.7+ : sampling parameters (temperature, top_p, top_k) sont déprécies.
            # Envoyer une de ces valeurs retourne 400. Le code n'utilise ni top_p ni top_k
            # actuellement, donc seul temperature est filtre ici. Si top_p/top_k sont
            # ajoutes plus tard, etendre la condition is_opus_47_plus.
            #
            # Note sur le thinking : adaptive thinking est OFF par defaut sur Opus 4.7.
            # Pour l'activer, set thinking={"type": "adaptive"} explicitement (a faire
            # dans un patch suivant si on veut profiter du raisonnement).
            #
            # Reference : https://platform.claude.com/docs/en/about-claude/models/whats-new-claude-4-7
            # mod39 : sampling params pilotes par un flag capability YAML
            # (supports_temperature, defaut True) plutot qu'un match de version
            # — robuste pour toutes les futures versions de modele.
            _mname = provider_str.split("/", 1)[1] if "/" in provider_str else provider_str
            _mcfg = self.providers.get("anthropic", {}).get("models", {}).get(_mname, {})
            if _mcfg.get("supports_temperature", True) and request.temperature <= 1.0:
                kw["temperature"] = request.temperature
            if request.outils:
                kw["tools"] = request.outils
                if request.choix_outil:
                    kw["tool_choice"] = request.choix_outil
            return kw

        try:
            if MARQUEUR_CACHE in (request.prompt or ""):
                # Fusion 06/12 : `partie_variable`, pas `variable` — ce nom est celui de la partie
                # variable du SYSTEME (lot B2), relue par `_build_kwargs` au moment de l'appel.
                commun, _, partie_variable = request.prompt.partition(MARQUEUR_CACHE)
                messages = [{"role": "user", "content": [
                    {"type": "text", "text": commun, "cache_control": {"type": "ephemeral", "ttl": "1h"}},
                    {"type": "text", "text": partie_variable or "."},
                ]}]
            else:
                messages = [{"role": "user", "content": request.prompt}]
            # STREAM-001 : appel streaming unique (remplace create() + boucle de
            # continuation). Le streaming supprime le timeout non-streaming Anthropic
            # (~10 min), ce qui autorise un max_tokens eleve et une production en UN
            # seul appel -- fin des raccords (seams) qui corrompaient les gros JSON
            # des sections experts (QA/formation vides sur exec 148/155).
            # OBSERV-001 : heartbeat pendant le streaming — les appels longs
            # (806s/173K tokens sur exec 159) etaient indiscernables d'un worker
            # plante (on a failli tuer un run sain). 1 ligne de log / 30s.
            async with async_client.messages.stream(**_build_kwargs(messages)) as stream:
                _hb_last = time.time()
                _hb_chars = 0
                _debut_signale = False
                # Suite parallélisme SDS (09/12, soir) : on lit les événements du flux (et non plus
                # `text_stream`, qui n'en est que le filtre ci-dessous) pour signaler le DÉBUT de la
                # réponse au premier jeton produit (premier bloc de contenu, texte ou réflexion) :
                # la partie commune marquée est alors en cache et lisible par les appels parallèles
                # (doc Anthropic : « a cache entry only becomes available after the first response
                # begins »). Une amorce en cours (parallele, amorce="debut") libère les autres tâches.
                async for _evt in stream:
                    if not _debut_signale and _evt.type in ("content_block_start", "content_block_delta"):
                        _debut_signale = True
                        from app.services import parallele
                        parallele.signaler_debut_reponse()
                    if _evt.type != "content_block_delta" or _evt.delta.type != "text_delta":
                        continue
                    _text = _evt.delta.text
                    _hb_chars += len(_text)
                    _hb_now = time.time()
                    if _hb_now - _hb_last >= 30:
                        logger.info(
                            "[HEARTBEAT] streaming actif: %ds ecoules, ~%d chars recus "
                            "(model=%s, max_tokens=%d)",
                            int(_hb_now - start_time), _hb_chars, model_id, request.max_tokens,
                        )
                        _hb_last = _hb_now
                final = await stream.get_final_message()

            content = "".join(
                b.text for b in final.content if getattr(b, "type", None) == "text"
            )
            appels_outils = [{"nom": b.name, "entree": b.input} for b in final.content
                             if getattr(b, "type", None) == "tool_use"]
            tokens_in = final.usage.input_tokens
            tokens_out = final.usage.output_tokens
            stop_reason = final.stop_reason
            cache_read = getattr(final.usage, "cache_read_input_tokens", 0) or 0
            cache_create = getattr(final.usage, "cache_creation_input_tokens", 0) or 0
            _detail = getattr(final.usage, "cache_creation", None)
            _ecrit_1h = getattr(_detail, "ephemeral_1h_input_tokens", None) if _detail is not None else None
            # Détail absent (ou non entier) : toute l'écriture prend la durée de vie de l'appel (`ttl`),
            # comme le coût le faisait déjà. 14/12/2026 : la part à 1 h est toujours déterminée ici,
            # pour que le débit des crédits (qui refuse une écriture sans répartition) la reçoive.
            cache_create_1h = (_ecrit_1h if isinstance(_ecrit_1h, int)
                               else (cache_create if ttl == "1h" else 0))
            if cache_read or cache_create:
                logger.info("[LLMRouter] cache Anthropic : lu %d, ecrit %d (dont 1 h : %s) — %s",
                            cache_read, cache_create, cache_create_1h, request.agent_type)

            # Filet de securite : la continuation par stitching est volontairement
            # supprimee (source de corruption). Si la reponse est encore tronquee
            # malgre un max_tokens eleve, on loggue fort plutot que de stitcher.
            continuations = 0
            if stop_reason == "max_tokens":
                logger.warning(
                    "STREAM-001: reponse tronquee a max_tokens=%d (model=%s) -- "
                    "augmenter max_tokens si la section est incomplete.",
                    request.max_tokens, model_id,
                )

            latency_ms = int((time.time() - start_time) * 1000)
            cost_usd = self._cout_ou_zero_journalise(provider_str, tokens_in, tokens_out,
                                                     cache_read=cache_read, cache_create=cache_create,
                                                     ttl=ttl, cache_create_1h=cache_create_1h)

            return LLMResponse(
                content=content, provider=provider_str, model_id=model_id,
                tokens_in=tokens_in, tokens_out=tokens_out, cost_usd=cost_usd,
                latency_ms=latency_ms, success=True, stop_reason=stop_reason,
                continuations=continuations,
                cache_read_input_tokens=cache_read,
                cache_creation_input_tokens=cache_create,
                cache_creation_1h_input_tokens=cache_create_1h,
                metadata={"appels_outils": appels_outils} if request.outils else {},
            )
        except Exception as e:
            latency_ms = int((time.time() - start_time) * 1000)
            logger.error("Anthropic call failed: %s", e, exc_info=True)
            return LLMResponse(
                content="", provider=provider_str, model_id=model_id,
                tokens_in=0, tokens_out=0, cost_usd=0.0, latency_ms=latency_ms,
                success=False, error=str(e),
            )

    async def _call_openai(self, request: LLMRequest, model_id: str, provider_str: str) -> LLMResponse:
        start_time = time.time()
        async_client = self.async_providers.get("openai", {}).get("client")
        if not async_client:
            return LLMResponse(
                content="", provider=provider_str, model_id=model_id,
                tokens_in=0, tokens_out=0, cost_usd=0.0, latency_ms=0,
                success=False, error="OpenAI client not initialized",
            )

        messages = []
        if request.system_prompt or request.system_prompt_variable:
            messages.append({"role": "system", "content": systeme_en_texte(request)})
        messages.append({"role": "user", "content": request.prompt})

        try:
            response = await async_client.chat.completions.create(
                model=model_id, messages=messages,
                max_tokens=request.max_tokens, temperature=request.temperature,
            )
            content = response.choices[0].message.content
            tokens_in = response.usage.prompt_tokens
            tokens_out = response.usage.completion_tokens
            latency_ms = int((time.time() - start_time) * 1000)
            cost_usd = self._cout_ou_zero_journalise(provider_str, tokens_in, tokens_out)
            return LLMResponse(
                content=content, provider=provider_str, model_id=model_id,
                tokens_in=tokens_in, tokens_out=tokens_out, cost_usd=cost_usd,
                latency_ms=latency_ms, success=True,
                stop_reason=response.choices[0].finish_reason,
            )
        except Exception as e:
            latency_ms = int((time.time() - start_time) * 1000)
            logger.error("OpenAI call failed: %s", e)
            return LLMResponse(
                content="", provider=provider_str, model_id=model_id,
                tokens_in=0, tokens_out=0, cost_usd=0.0, latency_ms=latency_ms,
                success=False, error=str(e),
            )

    # ----------------------------------------------------------------------
    # Entry points
    # ----------------------------------------------------------------------

    async def complete(self, request: LLMRequest) -> LLMResponse:
        # Correctifs Vauclerc, lot C : un agent annulé (délai dépassé, job annulé, fin
        # d'exécution) n'émet plus aucun appel. Avant : les lots d'Elena continuaient
        # d'appeler Sonnet dix minutes après la fin de l'exécution 198.
        annulation.verifier()
        # B1 : derniere barriere. Aucun appel ne part sans proprietaire de
        # credits declare, ou sans le chemin public explicite.
        self._verifier_proprietaire_credits(request)
        self._verifier_rattachement_execution(request)

        provider_str = self._select_provider(request)
        # GL-22 : un modele a opt-in (Opus) ne part que sur consentement
        # accepte pour CETTE execution et dans le montant accepte ; sinon
        # repli annonce sur le modele declare par le profil.
        provider_str, opt_in, avis_repli = self._appliquer_consentement_opus(
            request, provider_str)
        logger.info(
            "LLM Request: agent=%s, profile=%s, provider=%s",
            request.agent_type, self.profile, provider_str,
        )

        # BILL-01 : RESERVATION avant reseau. Les credits estimes sont retenus
        # sous verrou de la ligne de solde ; deux appels concurrents ne peuvent
        # plus passer sur le meme disponible. Leve si le quota est atteint.
        reservation = self._credit_reserve(request, provider_str, opt_in=opt_in)

        response = await self._call_provider(request, provider_str)

        regle = self.regle_tache(request)
        if regle is not None and not response.success:
            # G2 : le fournisseur d'une tâche routée ne retombe jamais sur la chaîne du profil.
            # Repli seulement s'il est déclaré pour la tâche, et alors annoncé.
            repli = regle.get("repli")
            cle = self.cle_tache(request.agent_type, request.tache)
            if repli:
                avis_repli = (f"{cle} : {provider_str} en échec ({response.error}) ; "
                              f"repli déclaré sur {repli}.")
                logger.warning("[ROUTAGE-TACHE] %s (execution=%s)", avis_repli, request.execution_id)
                self._annoncer_repli_tache(request.execution_id, avis_repli)
                self._credit_release(reservation, f"repli vers {repli} : {response.error}")
                reservation = self._credit_reserve(request, repli)
                response = await self._call_provider(request, repli)
            else:
                logger.error("[ROUTAGE-TACHE] %s : %s en échec, aucun repli déclaré (execution=%s) : %s",
                             cle, provider_str, request.execution_id, response.error)
        # Fallback chain scoped to profile
        elif not response.success:
            fallback = self._fallback_for(provider_str)
            if fallback and fallback != provider_str:
                logger.warning("Falling back from %s to %s (profile=%s)", provider_str, fallback, self.profile)
                # La reservation du fournisseur d'origine est rendue, puis une
                # nouvelle est prise pour le repli : il peut changer de palier
                # et de tarif. Sans cela, le repli serait facture au tarif du
                # modele qui a echoue.
                self._credit_release(reservation, f"repli vers {fallback} : {response.error}")
                reservation = self._credit_reserve(request, fallback)
                response = await self._call_provider(request, fallback)
            elif fallback == provider_str:
                # 05/09 : un echec sans repli est une ERREUR, pas une info.
                logger.error(
                    "[LLM] echec de %s sans repli (profile=%s, agent=%s) : %s",
                    provider_str, self.profile, request.agent_type, response.error,
                )
            else:
                logger.warning(
                    "No fallback configured for %s in profile %s — error surfaced as-is",
                    provider_str, self.profile,
                )

        # BILL-01 : reglement au cout MESURE, ou liberation si l'appel a
        # echoue. Dans les deux cas la tentative laisse une ligne au journal —
        # un appel echoue coute 0 credit mais n'est plus invisible.
        if response.success:
            self._credit_settle(request, reservation, response)
        else:
            self._credit_release(reservation, response.error or "appel en echec")

        response.avis_repli = avis_repli
        self._track_usage(request, response)

        # F1.1 (05/12/2026) : une réponse coupée par la limite de sortie n'est jamais un
        # simple avertissement — elle est inscrite au registre de l'appel d'agent en
        # cours (l'orchestrateur arrête alors l'exécution) et journalisée en ERREUR.
        if response.success:
            from app.services import troncature
            if troncature.est_tronquee(response.stop_reason):
                troncature.signaler({
                    "agent_type": request.agent_type,
                    "execution_id": request.execution_id,
                    "provider": response.provider,
                    "model": response.model_id,
                    "max_tokens": request.max_tokens,
                    "tokens_out": response.tokens_out,
                    "stop_reason": response.stop_reason,
                })
        return response

    @staticmethod
    def _annoncer_repli_tache(execution_id: Optional[int], detail: str) -> None:
        """Marque `degraded` (motif ``repli_tache``) sur l'exécution, une fois par détail."""
        if not execution_id:
            return
        from datetime import datetime, timezone
        from sqlalchemy.orm.attributes import flag_modified
        from app.database import SessionLocal
        from app.models.execution import Execution
        db = SessionLocal()
        try:
            ex = db.get(Execution, execution_id)
            if ex is None:
                raise ValueError(f"exécution {execution_id} introuvable : repli non annonçable")
            marques = list(ex.degraded or [])
            if not any(m.get("motif") == "repli_tache" and m.get("detail") == detail for m in marques):
                marques.append({"motif": "repli_tache", "detail": detail,
                                "at": datetime.now(timezone.utc).isoformat()})
                ex.degraded = marques
                flag_modified(ex, "degraded")
                db.commit()
        finally:
            db.close()

    # ------------------------------------------------------------------
    # GL-22 — consentement Opus
    # ------------------------------------------------------------------

    @staticmethod
    def _verifier_rattachement_execution(request: LLMRequest) -> None:
        """F1.6 : pendant une exécution (contexte posé par l'orchestrateur), tout appel
        porte l'`execution_id` de cette exécution. Hors exécution : rien à vérifier."""
        from app.services.execution_context import execution_courante
        courante = execution_courante()
        if courante is None:
            return
        if request.execution_id is None or int(request.execution_id) != int(courante):
            raise ExecutionNonRattacheeError(
                f"appel LLM (agent={request.agent_type}, appelant={nommer_appelant(3)}) "
                f"pendant l'exécution {courante} avec execution_id={request.execution_id} : "
                f"tout appel lié à une exécution doit porter son execution_id"
            )

    def _appliquer_consentement_opus(self, request: LLMRequest, provider_str: str):
        """Rend (fournisseur, opt_in, avis_repli).

        - modele sans opt-in, ou sans tarif (la reservation le refusera,
          explicitement) : inchange ;
        - opt-in ET consentement accepte pour cette execution, dans le montant
          accepte : inchange, ``opt_in=True`` transmis a la reservation ;
        - sinon : fournisseur ``repli_sans_consentement`` du profil, et le
          repli est ANNONCE (marque ``degraded`` sur l'execution, journal,
          ``avis_repli`` sur la reponse). Sans repli declare : refus.
        """
        if request.sans_compte:
            return provider_str, False, None
        from app.database import SessionLocal
        from app.services.credit_service import CreditService, UnknownModelError
        from app.services import consentement_opus_service as consentement

        if request.appel_plateforme:
            # F4.2 : le consentement Opus protège un client ; un appel de la plateforme n'en a
            # pas. Il n'est admis que pour le compte plateforme déclaré, hors exécution.
            compte = consentement.compte_plateforme()
            if compte is None or request.user_id != compte or request.execution_id is not None:
                raise consentement.ConsentementOpusConfigError(
                    f"appel plateforme « {request.appel_plateforme} » refusé : compte plateforme "
                    f"{'non configuré (DH_COMPTE_PLATEFORME_ID)' if compte is None else compte}, "
                    f"user_id={request.user_id}, execution_id={request.execution_id} — réservé au compte "
                    f"plateforme, jamais sur une exécution client.")
            logger.info("[CONSENTEMENT-OPUS] appel plateforme « %s » (compte %s) : aucun client concerné, "
                        "%s servi sans consentement client", request.appel_plateforme, compte, provider_str)
            return provider_str, True, None

        model_id = self._get_model_id(provider_str)
        db = SessionLocal()
        try:
            try:
                tarif = CreditService(db)._resolve_pricing(model_id)
            except UnknownModelError:
                return provider_str, False, None
            if not tarif.requires_opt_in:
                return provider_str, False, None

            if str(request.tache or "").startswith("chat"):
                # G1 : le consentement Opus porte sur le pipeline d'une exécution, pas sur le
                # chat (portée fixée au GL-22). Un tour de chat routé sur un modèle à opt-in part
                # sur le repli, annoncé à l'appelant ; l'exécution n'est pas marquée dégradée.
                repli = consentement.fournisseur_repli(self, provider_str)
                if not repli:
                    raise consentement.ConsentementOpusConfigError(
                        f"{tarif.model_name} exige un opt-in, le chat n'y est pas couvert, et le "
                        f"profil '{self.profile}' ne declare aucun repli_sans_consentement pour "
                        f"'{provider_str}' : appel refuse.")
                avis = (f"{tarif.model_name} non servi au chat (le consentement Opus couvre le "
                        f"pipeline de l'exécution, pas le chat) : {self._get_model_id(repli)} répond.")
                logger.info("[CONSENTEMENT-OPUS] chat — execution=%s : %s", request.execution_id, avis)
                return repli, False, avis

            estimation = consentement.credits_estimes_appel(
                tarif, request.max_tokens,
                len(request.prompt or "") + len(request.system_prompt or "")
                + len(request.system_prompt_variable or ""))
            # Décision de Sam du 21/12/2026 (option A) : le plafond compte cet appel à son coût
            # probable (plus fort appel réglé de l'agent dans l'exécution), pas à sa borne haute ; la
            # pause et le supplément proposé partent de ce même montant. Un excédent réel n'est pas
            # facturé (CreditService.settle → consentement.credits_hors_montant).
            estimation = consentement.estimation_probable(
                db, request.execution_id, tarif.model_name, request.agent_type, estimation)
            # Correctifs Vauclerc, lot E : une pause ouverte pour cette exécution (autre agent,
            # autre lot) se termine avant que cet appel ne se décide.
            pause_opus.attendre_pause_en_cours(request.execution_id)
            autorise, code, motif = consentement.verifier_pour_appel(
                db, request.user_id, request.execution_id, tarif.model_name, estimation,
                agent_type=request.agent_type)
            proposition = None
            if not autorise and code in ("plafond", "second_temps"):
                # Correctifs Vauclerc, lot E : au plafond, l'appel attend la réponse du client
                # (carte et relance dans le fil) au lieu de partir aussitôt sur Sonnet. Dans un
                # agent de l'orchestrateur seulement ; ailleurs, repli immédiat comme avant.
                # 15/12/2026 : même attente pour le second temps du consentement (premier appel
                # Opus d'Emma ou de Marcus) ; la pause propose alors le second temps.
                if pause_opus.pause_possible():
                    if code == "second_temps":
                        from app.models.consentement_opus import ConsentementOpus
                        ligne = (db.query(ConsentementOpus)
                                 .filter_by(execution_id=request.execution_id,
                                            model_name=tarif.model_name).one())
                        proposition = consentement.proposer_second_temps(db, ligne, router=self).as_dict()
                    issue, detail = pause_opus.attendre_decision(
                        request.execution_id, request.user_id, request.agent_type, estimation,
                        tarif.model_name, proposition=proposition)
                    db.expire_all()
                    if issue in (pause_opus.ISSUE_SUPPLEMENT, pause_opus.ISSUE_BASCULE):
                        autorise, code, motif = consentement.verifier_pour_appel(
                            db, request.user_id, request.execution_id, tarif.model_name, estimation,
                            agent_type=request.agent_type)
                        if not autorise and code == "plafond":
                            motif = f"supplément insuffisant pour l'appel en attente — {motif}"
                    elif issue == pause_opus.ISSUE_SANS_REPONSE:
                        code, motif = "sans_reponse_client", detail
                    else:   # ISSUE_IMPOSSIBLE : le détail dit pourquoi
                        motif = f"{motif} ; {detail}"
                else:
                    logger.info(
                        "[CONSENTEMENT-OPUS] plafond hors agent (execution=%s, agent=%s) : pas de "
                        "pause possible (route HTTP ou script, aucun jeton d'agent), repli immédiat",
                        request.execution_id, request.agent_type)
            if autorise:
                logger.info(
                    "[CONSENTEMENT-OPUS] %s servi pour execution=%s (estimation %s credits)",
                    tarif.model_name, request.execution_id, estimation)
                return provider_str, True, None

            repli = consentement.fournisseur_repli(self, provider_str)
            if not repli:
                raise consentement.ConsentementOpusConfigError(
                    f"{tarif.model_name} exige un opt-in, non donne ({motif}), et le "
                    f"profil '{self.profile}' ne declare aucun repli_sans_consentement "
                    f"pour '{provider_str}' : appel refuse plutot que servi sans accord.")
            modele_repli = self._get_model_id(repli)
            avis = (f"{tarif.model_name} non servi ({motif}) : "
                    f"{request.agent_type or 'agent'} est servi par {modele_repli}.")
            # Reprise R4 : le journal dit ce qui est fait, pas plus. L'avis
            # est rendu a l'appelant (avis_repli) ; il n'atteint le client
            # que si la route le transmet (Studio, chat projet, chat
            # d'execution le font) ; la marque `degraded` n'existe qu'avec
            # une execution.
            logger.warning(
                "[CONSENTEMENT-OPUS] repli — execution=%s user=%s : %s "
                "(avis_repli rendu a l'appelant%s)",
                request.execution_id, request.user_id, avis,
                ", marque degraded posee" if request.execution_id else "")
            if request.execution_id:
                consentement.annoncer_repli(db, request.execution_id, (
                    f"{tarif.model_name} non servi ({code}) : "
                    + ("Emma, Marcus et le juge de qualité sont servis par "
                       if code in ("second_temps", "second_temps_refuse") or proposition is not None
                       else "Marcus et les agents concernes sont servis par ")
                    + f"{modele_repli}."
                    # Lot E : le motif du client (sans réponse) est dit sur la marque ; 15/12 : et
                    # celui du second temps.
                    + (f" Motif : {motif}." if code in ("sans_reponse_client", "second_temps",
                                                         "second_temps_refuse") else "")))
                db.commit()
            return repli, False, avis
        finally:
            db.close()

    # ------------------------------------------------------------------
    # Phase 3.1 — Credit hooks
    # ------------------------------------------------------------------

    @staticmethod
    def _verifier_proprietaire_credits(request: LLMRequest) -> None:
        """Refuse tout appel LLM dont on ne sait pas a qui il est facture.

        Deux cas legitimes, tous deux explicites :
          - `user_id` renseigne  -> appel d'un compte, debite ;
          - `sans_compte=True`   -> concierge public, non debite.

        Tout le reste leve. C'est le remplacement du no-op silencieux qui a
        laisse `credit_transactions` vide (voir CreditOwnerMissingError).
        """
        if request.sans_compte:
            if request.user_id is not None:
                raise CreditOwnerMissingError(
                    "requete LLM incoherente : sans_compte=True ET "
                    f"user_id={request.user_id}. Le chemin public sans compte "
                    "ne porte pas de proprietaire de credits. "
                    f"Appelant : {nommer_appelant(3)}."
                )
            return
        if request.user_id is None:
            raise CreditOwnerMissingError(
                "appel LLM sans proprietaire de credits : "
                f"agent_type={request.agent_type!r}, "
                f"execution_id={request.execution_id!r}, "
                f"appelant={nommer_appelant(3)}. "
                "Renseigner user_id (propage depuis executions.user_id), ou "
                "passer sans_compte=True pour le chemin public sans compte."
            )

    def _credit_reserve(self, request: LLMRequest, provider_str: str, opt_in: bool = False):
        """
        BILL-01 — retient les credits AVANT l'appel reseau et rend la ligne de
        reservation (ou None pour le chemin public sans compte).

        Leve, comme l'ancien pre-flight, si l'appel ne doit pas partir :

          - ``InsufficientCreditsError`` : quota journalier (Free) ou mensuel
            (Pro/Team) atteint ;
          - ``ModelNotAllowedError``     : le palier n'a pas droit au modele ;
          - ``UnknownModelError``        : aucune ligne ``model_pricing`` pour
            ce modele — on ne sait pas le facturer, donc on ne l'appelle pas.

        Difference avec le pre-flight qu'il remplace : le controle n'est plus
        seulement une lecture, il ECRIT la retenue dans la meme transaction que
        le controle. C'est ce qui rend le plafond opposable a la concurrence.
        La session de credits est autonome (SessionLocal) : la retenue est
        commise avant que l'appel parte, elle survit a un echec de l'appelant.
        """
        if request.sans_compte:
            return None
        from app.database import SessionLocal
        from app.services.credit_service import CreditService

        model_id = self._get_model_id(provider_str)
        db = SessionLocal()
        try:
            return CreditService(db).reserve(
                user_id=request.user_id,
                model=model_id,
                max_tokens=request.max_tokens,
                execution_id=request.execution_id,
                project_id=request.project_id,
                opt_in=opt_in,
                agent_type=request.agent_type,
            )
        finally:
            db.close()

    def _credit_settle(self, request: LLMRequest, reservation,
                       response: LLMResponse) -> None:
        """Regle la reservation au cout mesure (jetons reels, modele servi).

        Une erreur ici ne fait pas echouer la reponse — le jeton est deja
        consomme, echouer ne le rendrait pas. Mais la reservation reste alors
        EN COURS au journal : les credits restent retenus et la ligne est
        reconciliable durablement (`CreditService.list_pending_reservations`),
        au lieu de disparaitre dans un message de journal. Le niveau est
        CRITICAL : une ligne de credit perdue est le defaut que ce lot corrige.
        """
        if reservation is None:
            return
        from app.database import SessionLocal
        from app.services.credit_service import CreditService

        db = SessionLocal()
        try:
            CreditService(db).settle(
                reservation_id=reservation.id,
                tokens_in=response.tokens_in or 0,
                tokens_out=response.tokens_out or 0,
                model=response.model_id or None,
                cache_read_tokens=getattr(response, "cache_read_input_tokens", 0) or 0,
                cache_creation_tokens=getattr(response, "cache_creation_input_tokens", 0) or 0,
                cache_creation_1h_tokens=getattr(response, "cache_creation_1h_input_tokens", None),
            )
        except Exception as exc:  # noqa: BLE001
            logger.critical(
                "Reglement de credits EN ECHEC, reservation %s laissee en cours "
                "(user=%s, model=%s, jetons=%s/%s) : %s",
                getattr(reservation, "id", None), request.user_id,
                response.model_id, response.tokens_in, response.tokens_out, exc,
            )
        finally:
            db.close()

    def _credit_release(self, reservation, reason: str) -> None:
        """Rend une reservation dont l'appel a echoue ; la ligne reste au
        journal a 0 credit avec le motif."""
        if reservation is None:
            return
        from app.database import SessionLocal
        from app.services.credit_service import CreditService

        db = SessionLocal()
        try:
            CreditService(db).release(reservation.id, reason=str(reason))
        except Exception as exc:  # noqa: BLE001
            logger.critical(
                "Liberation de credits EN ECHEC, reservation %s laissee en cours : %s",
                getattr(reservation, "id", None), exc,
            )
        finally:
            db.close()

    async def _call_provider(self, request: LLMRequest, provider_str: str) -> LLMResponse:
        provider_name, model_name = provider_str.split("/", 1)
        if request.outils and provider_name != "anthropic":
            # Correctifs Arvelle, point 1 : des outils ignorés rendraient une réponse sans le
            # résultat structuré attendu, sans le dire. Échec franc (règle 6).
            return LLMResponse(
                content="", provider=provider_str, model_id=model_name,
                tokens_in=0, tokens_out=0, cost_usd=0.0, latency_ms=0, success=False,
                error=f"outils demandés, non pris en charge par le fournisseur {provider_name}")
        model_id = self._get_model_id(provider_str)
        if provider_name != "anthropic" and MARQUEUR_CACHE in (request.prompt or ""):
            request = dataclasses.replace(request, prompt=request.prompt.replace(MARQUEUR_CACHE, "\n"))
        if provider_name != "anthropic" or MARQUEUR_CACHE not in (request.prompt or ""):
            # Suite parallélisme SDS (09/12, soir) : aucune partie commune marquée n'atteint le
            # fournisseur, il n'y a pas de cache à attendre : une amorce en cours libère les autres
            # tâches tout de suite. Sinon (Anthropic avec marqueur), au premier jeton du flux.
            from app.services import parallele
            parallele.signaler_debut_reponse()

        if provider_name == "local":
            return await self._call_ollama(request, model_name)
        # FEAT-GPU-001 (10/08) : llama.cpp expose une API compatible OpenAI,
        # PAS celle d'Ollama. On ne peut donc pas reutiliser _call_ollama.
        if provider_name == "gpu_local" or provider_name.startswith("gpu_"):
            return await self._call_gpu_local(request, model_name, provider_name)
        if provider_name == "anthropic":
            return await self._call_anthropic(request, model_id, provider_str)
        if provider_name == "openai":
            return await self._call_openai(request, model_id, provider_str)

        return LLMResponse(
            content="", provider=provider_str, model_id=model_id,
            tokens_in=0, tokens_out=0, cost_usd=0.0, latency_ms=0,
            success=False, error=f"Unknown provider: {provider_name}",
        )

    def _track_usage(self, request: LLMRequest, response: LLMResponse):
        self.session_cost_usd += response.cost_usd
        self.usage_log.append({
            "timestamp": datetime.now().isoformat(),
            "provider": response.provider,
            "model_id": response.model_id,
            "agent_type": request.agent_type,
            "tokens_in": response.tokens_in,
            "tokens_out": response.tokens_out,
            "cost_usd": response.cost_usd,
            "latency_ms": response.latency_ms,
            "success": response.success,
            "project_id": request.project_id,
            "execution_id": request.execution_id,
        })
        if response.cost_usd > 0:
            logger.info(
                "Cost: $%.4f | session total: $%.4f",
                response.cost_usd, self.session_cost_usd,
            )

    def get_session_stats(self) -> Dict[str, Any]:
        if not self.usage_log:
            return {"total_requests": 0, "total_cost_usd": 0.0, "by_provider": {}}
        by_provider: Dict[str, Dict] = {}
        for entry in self.usage_log:
            p = entry["provider"]
            if p not in by_provider:
                by_provider[p] = {"requests": 0, "cost_usd": 0.0, "tokens": 0}
            by_provider[p]["requests"] += 1
            by_provider[p]["cost_usd"] += entry["cost_usd"]
            by_provider[p]["tokens"] += entry["tokens_in"] + entry["tokens_out"]
        return {
            "total_requests": len(self.usage_log),
            "total_cost_usd": round(self.session_cost_usd, 4),
            "by_provider": by_provider,
        }

    def get_available_providers(self) -> Dict[str, bool]:
        return {
            "local/ollama": "local" in self.providers,
            "anthropic": "anthropic" in self.providers,
            "openai": "openai" in self.providers,
        }

    # ----------------------------------------------------------------------
    # Sync + legacy wrappers
    # ----------------------------------------------------------------------

    def attente_synchrone_s(self) -> float:
        """G3 : attente maximale d'un appel synchrone lancé depuis une boucle active. Elle était
        fixée à 600 s, sous le délai d'un modèle lent : un appel légitime était coupé ici avant
        que le fournisseur n'ait répondu. Deux délais (appel puis repli éventuel) plus une marge."""
        plus_long = max([float(p.get("timeout") or 0) for p in self.providers.values()] + [600.0])
        return 2 * plus_long + 60

    def complete_sync(self, request: LLMRequest) -> LLMResponse:
        """Sync wrapper for complete() — handles being inside an async context."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop is not None and loop.is_running():
            import concurrent.futures
            import contextvars
            # Correctifs Vauclerc, lot E : l'attente couvre aussi une pause du consentement Opus
            # (sinon elle coupait un appel en pause) ; le contexte de l'agent (jeton, crédits,
            # échéance du job) suit l'appel dans le thread.
            attente = self.attente_synchrone_s()
            if pause_opus.pause_possible():
                attente += pause_opus.reglages().duree_max_s
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(contextvars.copy_context().run, asyncio.run, self.complete(request))
                return future.result(timeout=attente)
        return asyncio.run(self.complete(request))

    def generate(
        self,
        prompt: str,
        agent_type: str = "worker",
        system_prompt: Optional[str] = None,
        max_tokens: int = 4096,
        temperature: float = 0.3,
        **kwargs,
    ) -> Dict[str, Any]:
        """Sync convenience method matching the legacy LLMService interface."""
        sub_tier = kwargs.get("subscription_tier")
        cache_system = kwargs.get("cache_system")
        if cache_system is None:
            cache_system = _should_cache_system(agent_type, sub_tier, self.config)
        request = LLMRequest(
            prompt=prompt, agent_type=agent_type, system_prompt=system_prompt,
            max_tokens=max_tokens, temperature=temperature,
            project_id=kwargs.get("project_id"),
            execution_id=kwargs.get("execution_id"),
            user_id=kwargs.get("user_id"),
            sans_compte=bool(kwargs.get("sans_compte", False)),
            subscription_tier=sub_tier,
            cache_system=bool(cache_system),
            system_prompt_variable=kwargs.get("system_prompt_variable"),
            tache=kwargs.get("tache"),
            force_tier=kwargs.get("force_tier"),
        )
        response = self.complete_sync(request)
        return _response_to_dict(response)

    async def generate_async(
        self,
        prompt: str,
        agent_type: str = "worker",
        system_prompt: Optional[str] = None,
        max_tokens: int = 4096,
        temperature: float = 0.3,
        **kwargs,
    ) -> Dict[str, Any]:
        """Async convenience method matching the legacy LLMService interface."""
        sub_tier = kwargs.get("subscription_tier")
        cache_system = kwargs.get("cache_system")
        if cache_system is None:
            cache_system = _should_cache_system(agent_type, sub_tier, self.config)
        request = LLMRequest(
            prompt=prompt, agent_type=agent_type, system_prompt=system_prompt,
            max_tokens=max_tokens, temperature=temperature,
            project_id=kwargs.get("project_id"),
            execution_id=kwargs.get("execution_id"),
            user_id=kwargs.get("user_id"),
            sans_compte=bool(kwargs.get("sans_compte", False)),
            subscription_tier=sub_tier,
            cache_system=bool(cache_system),
            system_prompt_variable=kwargs.get("system_prompt_variable"),
            tache=kwargs.get("tache"),
        )
        response = await self.complete(request)
        return _response_to_dict(response)


def _response_to_dict(response: LLMResponse) -> Dict[str, Any]:
    return {
        "content": response.content,
        "model": response.model_id,
        "provider": response.provider,
        "tokens_used": response.tokens_in + response.tokens_out,
        "input_tokens": response.tokens_in,
        "output_tokens": response.tokens_out,
        "cost_usd": response.cost_usd,
        "latency_ms": response.latency_ms,
        "success": response.success,
        "error": response.error,
        "stop_reason": response.stop_reason,
        "continuations": response.continuations,
        "avis_repli": getattr(response, "avis_repli", None),
    }


# ─────────────────────────────────────────────────────────────────────────────
# G6 (06/12) — famille du modèle montrée au client (« Opus », « Sonnet », « Modèle local »).
# Une seule source : la clé `famille` de chaque modèle dans llm_routing.yaml. La charte
# interdit d'afficher un numéro de version. Lecture du fichier seul (sans initialiser les
# fournisseurs) : la fonction sert aussi aux routes de lecture.
# ─────────────────────────────────────────────────────────────────────────────
@functools.lru_cache(maxsize=1)
def _familles_declarees() -> tuple:
    chemin = LLMRouterService._get_default_config_path(None)  # type: ignore[arg-type]
    with open(chemin, "r") as f:
        cfg = yaml.safe_load(f) or {}
    exactes: Dict[str, Dict[str, str]] = {}
    par_mot: Dict[str, Dict[str, str]] = {}
    for fournisseur, pc in (cfg.get("providers") or {}).items():
        for cle, m in ((pc or {}).get("models") or {}).items():
            fam = (m or {}).get("famille")
            if not fam:
                continue
            lib = {"fr": str(fam), "en": str(fam)} if isinstance(fam, str) else {
                "fr": str(fam["fr"]), "en": str(fam["en"])}
            exactes[str(cle)] = lib
            if m.get("model_id"):
                exactes[str(m["model_id"])] = lib
            if fournisseur == "anthropic" and isinstance(fam, str):
                par_mot[fam.lower()] = lib
    return exactes, par_mot


def famille_modele(model_id: Optional[str]) -> Optional[Dict[str, str]]:
    """{"fr", "en"} de la famille, ou None si le modèle n'est pas déclaré.

    Un identifiant Anthropic ancien encore en base (ex. claude-sonnet-4-5-20250929) est
    rattaché à la famille déclarée de même nom (« claude-<famille>-… ») ; toute autre
    valeur inconnue rend None : elle est dite inconnue, pas devinée.
    """
    if not model_id:
        return None
    exactes, par_mot = _familles_declarees()
    if model_id in exactes:
        return dict(exactes[model_id])
    m = re.match(r"^claude-([a-z]+)-\d", model_id)
    if m and m.group(1) in par_mot:
        return dict(par_mot[m.group(1)])
    return None


# Singleton
_router_instance: Optional[LLMRouterService] = None


def get_llm_router() -> LLMRouterService:
    global _router_instance
    if _router_instance is None:
        _router_instance = LLMRouterService()
    return _router_instance


def reset_llm_router():
    """Reset the singleton — used by tests to switch profile via env var."""
    global _router_instance
    _router_instance = None


async def route_llm_request(
    prompt: str,
    agent_type: Optional[str] = None,
    system_prompt: Optional[str] = None,
    **kwargs,
) -> LLMResponse:
    router = get_llm_router()
    request = LLMRequest(
        prompt=prompt, agent_type=agent_type, system_prompt=system_prompt, **kwargs,
    )
    return await router.complete(request)


if __name__ == "__main__":
    async def _test():
        router = LLMRouterService()
        print(f"Profile: {router.get_active_profile()}")
        print(f"Build enabled: {router.is_build_enabled()}")
        print(f"Providers: {router.get_available_providers()}")
        provider = router._select_provider(LLMRequest(prompt="", agent_type="marcus"))
        print(f"Marcus → {provider}")
        provider = router._select_provider(LLMRequest(prompt="", agent_type="diego"))
        print(f"Diego  → {provider}")
    asyncio.run(_test())
