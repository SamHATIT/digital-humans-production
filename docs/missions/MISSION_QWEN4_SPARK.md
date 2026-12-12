# Mission — Qwen4-35B-A3B sur le Spark, comparé à Inkling 2 Mini sur le 198 (nuit du 12 au 13/12/2026)

Session Claude Code autonome, sans humain pour répondre (Sam lit le rapport le 13/12 au matin). Worktree `/root/workspace/wt-parallele-sds`, nouvelle branche `mesure/qwen4-spark-20261212` (partie de la branche courante du worktree). Skill **dh-discipline-de-preuve** obligatoire. Lis d'abord `docs/missions/RAPPORT_PARALLELE_SDS.md` (§5 : mesures Inkling du 09/12, script `docs/missions/preuves-parallele-sds/rejeu_198.py`, `analyser.py`, `comparer_wbs.py`).

## 0. Décisions de Sam (12/12, 18 h 09 → 18 h 10)
- Lancer ce soir le test de Qwen4-35B-A3B sur le Spark, pour avoir les données de comparaison demain matin.
- **Bolt peut être arrêté momentanément** : il n'a rien à faire ce soir. Inkling aussi peut être arrêté si la mémoire l'exige (rien ne l'utilise ce soir ; les mesures Inkling du 09/12 servent de référence).
- **À la fin, quoi qu'il arrive (succès, échec, blocage), remettre le Spark dans son état d'origine** : conteneurs `vllm-bolt` et `vllm-inkling` relancés, et vérifier depuis le VPS que `127.0.0.1:18084/v1/models` répond `nemotron-bolt` et `127.0.0.1:18085/v1/models` répond `inkling2-mini`. Bolt sert le palier gratuit de la production : son retour n'est pas optionnel.

## 1. Ce qui est en place
- Poids : `~/modeles/qwen4-35b-a3b-fp8` sur le Spark (Qwen/Qwen4-35B-A3B-FP8, Apache 2.0, 55 fichiers vérifiés, architecture `Qwen4MoeForConditionalGeneration`, ~60 Go). Accès : `ssh -p 2222 -i /root/.ssh/id_spark spark-dh@127.0.0.1` depuis le VPS.
- Conteneurs actuels : `vllm-bolt` (port 8001 → VPS 18084, `lancer-bolt.sh`, `GPU_UTIL` 0,40), `vllm-inkling` (port 8003 → VPS 18085, `lancer-inkling.sh`, 0,35, effort de raisonnement « medium » par défaut). Lis les deux scripts avant de toucher à quoi que ce soit.
- Images vLLM présentes : `vllm/vllm-openai:nightly` (il y a 2 semaines, sans doute antérieure à Qwen4, sorti le 04/12), image épinglée de Bolt, etc. Qwen4 a un support vLLM « day 0 » annoncé (Blackwell) ; llama.cpp et GGUF existent aussi (`ggml-org/Qwen4-35B-A3B-GGUF`), `~/llama.cpp` est sur le Spark.
- Base de mesure : copie `dh_ui_parallele` (VPS), déjà pointée par `backend/.env` du worktree. Exécution 198.
- Sam prévient : les recettes Docker du Spark posent souvent problème et les réglages sont rarement optimaux. Vérifie, mesure, ne suppose pas.

## 2. Travail, dans l'ordre
1. **Servir Qwen4** sur le Spark, de préférence avec vLLM (tirer une image nightly arm64 récente qui connaît `qwen4_moe` ; vérifier qu'elle la reconnaît avant de lancer). Arrête Bolt d'abord (`docker stop vllm-bolt`), Inkling seulement si la mémoire ne suffit pas. Sers Qwen4 sur un port libre, ou sur 8003 à la place d'Inkling (le tunnel 18085 existe déjà) ; nom servi `qwen4-35b-a3b`. Mets le script de lancement dans `~/lancer-qwen4.sh` (commenté comme les autres). Limite à environ 2 h le temps passé sur la mise en service ; si vLLM ne marche pas, essaie llama.cpp avec le GGUF Q6_K ; si rien ne marche, documente précisément pourquoi, remets le Spark en état et arrête-toi.
2. **Sonde de débit** (comme la §5.1 du rapport) : 1, 4 et 8 flux, sorties courtes, réflexion coupée ; puis la même chose avec la réflexion au niveau utilisé pour les mesures.
3. **Niveau de réflexion** : Qwen4 a quatre niveaux (xhigh, high par défaut, low, off) et peut produire énormément de jetons de raisonnement. Inkling tournait en « medium ». Choisis le niveau principal le plus proche en coût (probablement « low ») et justifie-le ; fais **un** passage supplémentaire au niveau « high » sur la section 3 pour voir l'effet sur la qualité et la durée.
4. **Rejouer les mesures du 09/12 sur le 198** avec Qwen4, mêmes scripts et mêmes plafonds que pour Inkling : section 3 d'Emma (plafond 1 et 4), UC d'Olivia (plafond 4, et 1 si le temps le permet), lots de conception du WBS (plafond 4). Le profil local des scripts doit viser Qwen4 (modification locale de configuration permise, annulée ensuite et notée, comme pour la mesure Haiku du 08/12).
5. **Qualité**, mêmes contrôles que pour Inkling : nombre d'UC (et UC citées dans la section 3), lots complets, tâches du WBS, reprises et compléments, JSON valide du premier coup, réponses tronquées. Ajoute 3 extraits courts côte à côte (Inkling / Qwen4 / Anthropic de référence) sur un même UC, pour que Sam juge à l'œil.
6. **Remise en état** (§0), vérifiée depuis le VPS.
7. **Rapport** `docs/missions/RAPPORT_QWEN4_SPARK.md` : mise en service (image, réglages, mémoire), tableau comparatif Qwen4 / Inkling / Anthropic (durée, débit, jetons de sortie dont réflexion, qualité), verdict factuel par phase, ce qui reste ouvert, ce qui n'a pas été fait et pourquoi. Commite à chaque étape.

## 3. Interdits
- Ne pousse rien, ne fusionne rien. Ne touche ni à `/root/workspace/wt-ui-adaptative`, ni à `/root/workspace/dh-atelier`, ni à `/root/workspace/digital-humans-production`.
- `dh_ui_db` en lecture seule ; seule base écrite : `dh_ui_parallele` ; `dh_atelier_db` et `digital_humans_db` interdites.
- Aucune unité du VPS redémarrée. Sur le Spark : seuls `vllm-bolt`, `vllm-inkling` et le conteneur Qwen4 que tu crées ; ne touche pas à `lobe-chat`, à ComfyUI, aux tunnels, ni aux autres modèles ; ne supprime aucun fichier de `~/modeles`.
- **Aucun appel Anthropic** (0 $). Aucune écriture Salesforce.
- Ne modifie pas `lancer-bolt.sh` ni `lancer-inkling.sh`.
- Si tu es bloqué, écris-le dans le rapport, remets le Spark en état et arrête-toi proprement.
