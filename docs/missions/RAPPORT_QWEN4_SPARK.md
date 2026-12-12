# Rapport — Qwen4-35B-A3B sur le Spark, comparé à Inkling 2 Mini sur le 198 (nuit du 12 au 13/12/2026)

Session Claude Code autonome, worktree `/root/workspace/wt-parallele-sds`, branche `mesure/qwen4-spark-20261212`
(partie de `c1597b9`, fiche de mission). Rien n'est poussé ni fusionné. Fiche : `docs/missions/MISSION_QWEN4_SPARK.md`.
Convention (skill dh-discipline-de-preuve) : **exécuté** = commande lancée et sortie constatée ; **lu** = lecture,
non exécutée. Preuves brutes : `docs/missions/preuves-qwen4-spark/`.

État : **en cours** (rédigé au fil de l'eau).

## 1. Mise en service (étape 1)

### 1.1 État d'origine du Spark (exécuté, 12/12 17:13-17:17 UTC)
- `vllm-bolt` (image `nightly-cf5cea2d…`, port 8001, démarré 15:08 UTC) et `vllm-inkling` (image
  `sha256:c2dc759f…`, port 8003, démarré 15:11 UTC), tous deux `--restart unless-stopped` ; `lobe-chat` actif.
- Depuis le VPS : `127.0.0.1:18084/v1/models` → `nemotron-bolt` (131 072) ; `127.0.0.1:18085/v1/models` →
  `inkling2-mini` (131 072).
- Sauvegarde sur le Spark : `~/mission-qwen4/inspect-avant.json` (`docker inspect` des deux), `ps-avant.txt`,
  `free-avant.txt`. Mémoire avant arrêt : 80 Go utilisés sur 121, 41 disponibles.
- **Arrêt** des deux conteneurs à 17:17 UTC (`docker stop`, pas de `rm`) : mémoire 4 Go utilisés, 116 disponibles.
  Inkling arrêté en plus de Bolt parce que Qwen4 est servi sur son port 8003 (le tunnel VPS 18085 existe déjà,
  les tunnels sont hors périmètre) et que la recette demande ~60 Go (poids GPU + table n-gram en mémoire hôte),
  ce qui ne tient pas à côté d'Inkling (0,35 × 121 Go).

### 1.2 Image et recette
- Le `vllm/vllm-openai:nightly` local (28/11, vLLM 0.34.1rc1.dev254) ne connaît que `Qwen4Exp*`, pas
  `Qwen4MoeForConditionalGeneration` (grep du registre exécuté dans l'image). Tiré :
  `vllm/vllm-openai:nightly-c6a0f5563f33f071335ab1956f5b27dbfa4b9102` (12/12, multi-arch, arm64 ;
  vLLM `0.35.0rc1.dev866+gc6a0f5563`), qui l'enregistre (`registry.py:652`) et contient les parsers
  `qwen4_engine_reasoning_parser.py` / `qwen4_engine_tool_parser.py`. Étiquette épinglée, pas `:nightly`
  (aucun script du Spark n'utilise `:nightly` nu, vérifié par grep, mais on ne déplace pas une étiquette partagée).
- Recette : recipes.vllm.ai, variante `dgx_spark_gb10` (lue par un sous-agent, **non vérifiée** ligne à ligne
  hors de ce qui a démarré). Script `~/lancer-qwen4.sh` (copie : `preuves-qwen4-spark/lancer-qwen4.sh`), écarts
  commentés : port 8003 et nom `qwen4-35b-a3b` ; `--language-model-only` (l'encodeur de vision demande un pilote
  R595+, le Spark a le 580.196.07, exécuté `nvidia-smi`) ; KV `fp8` comme Inkling au lieu de `nvfp4` ; contexte
  131 072 comme Inkling au lieu de `auto` ; 8 requêtes ; mémoire 0,55 au lieu de 0,75 (table n-gram ~20 Go en
  mémoire hôte partagée) ; effort de raisonnement par défaut `low` (§3) ; MTP 3 jetons comme la recette ;
  conteneur **temporaire** (`-d`, sans `--restart`).
- Démarrage **exécuté** 17:18:12 → 17:21:27 UTC (~3 min 15 s), premier essai, sans erreur
  (`mise_en_service.log`) : poids 36,54 Gio, KV 8,62 Gio = **509 047 jetons**, concurrence annoncée **3,88×** à
  131 072 (Inkling : ≈ 3,03), mémoire du Spark ensuite 73 Go utilisés / 47 disponibles.
- Avertissements notés : tokenizer « lent » (implémentation de référence Qwen4, `tokenizer_mode=qwen4`) ;
  `max_num_scheduled_tokens` ramené à 2 048 à cause du MTP ; les paramètres d'échantillonnage par défaut
  viennent de `generation_config.json` (température 1,0, top_k 20, top_p 0,95). Le routeur envoie sa propre
  température, la même que pour Inkling (constatée dans les requêtes capturées : 0,7 pour la section 3 d'Emma ;
  UC et WBS : §4) : top_k 20 / top_p 0,95 restent ceux du modèle.
  **Je n'ai pas appliqué** la température 1,0 recommandée pour le mode réflexion : les mesures gardent les
  requêtes du routeur à l'identique de celles d'Inkling (comparabilité). Effet sur la qualité : non mesuré.

### 1.3 Contrôles depuis le VPS (exécutés)
- `curl 127.0.0.1:18085/v1/models` → `[('qwen4-35b-a3b', 131072)]`.
- **Niveau de réflexion effectif** (`controle_niveau_reflexion.txt`) : rendu du gabarit par `/tokenize` +
  `/detokenize`. Sans réglage dans la requête (cas du routeur, `reasoning: true` n'envoie aucun
  `chat_template_kwargs`), le prompt commence par `<|im_start|>system\nReasoning effort is set to low.<|im_end|>`,
  y compris quand la requête a son propre message système (deux messages système à la suite). `high` et `off`
  rendent « set to high » / « set to off » (`<think></think>` vide).
- **Constats à connaître pour une intégration** : la réflexion revient dans `message.reasoning` (pas
  `reasoning_content`, que lit le repli du routeur) ; `chat_template_kwargs: {"enable_thinking": false}` est
  **refusé (HTTP 400)** — « conflict thinking settings: enable_thinking=False reasoning_effort='low' » — dès que
  le serveur a un effort par défaut : un profil qui servirait Qwen4 avec `reasoning: false` échouerait sur
  chaque appel (lu dans le routeur : `reasoning: false` envoie exactement ce réglage).

## 2. Sonde de débit (étape 2, exécutée 12/12 17:25-17:27 UTC, Spark sans autre charge)

Même prompt, mêmes 400 jetons de sortie et même température (0,4) que `sonde_debit.py` du 09/12 (Inkling) ;
script `sonde_debit_qwen4.py`, sortie brute `sonde_debit.txt`. « off » = `chat_template_kwargs
{"reasoning_effort": "off"}` ; « low » = aucun réglage (défaut du serveur, comme le routeur).

| flux | Qwen4 off : mur / agrégé / par flux | Qwen4 low : mur / agrégé / par flux | Inkling 09/12 (réflexion coupée) |
|---|---|---|---|
| 1 | 8,8 s / 45,2 j/s / 45,2 | 9,5 s / 42,0 j/s / 42,0 | 9,9 s / 40,6 j/s |
| 4 | 16,9 s / 92,7 j/s / 23,7-29,2 | 16,2 s / 98,5 j/s / 24,6-27,4 | 17,0 s / 94,3 j/s / 23,6-34,7 |
| 8 | 19,6 s / 160,6 j/s / 20,4-23,4 | 20,4 s / 156,6 j/s / 19,6-21,3 | 19,0 s / 168,4 j/s / 21,1-25,7 |

Lecture : **débit de génération équivalent à Inkling** (±10 %, un passage par point). En « low », sur ce prompt
court, la réflexion prend de 90 à 400 jetons sur 400 : plusieurs réponses n'ont aucun contenu (`fin length`,
contenu 0 car.) — sans conséquence pour les mesures réelles, où le routeur donne au moins 6 000 jetons de marge.
Sur les rejeux longs (un flux), le débit mesuré par les compteurs vLLM est de ~55 j/s ; le MTP y fait accepter
~76 % des jetons proposés (`spec_decode_num_accepted_tokens_total` / `…draft_tokens_total` sur 30 s, exécuté).

## 3. Niveau de réflexion (étape 3)

**Choix : « low » pour toutes les mesures principales**, « high » une fois sur la section 3 (plafond 4).
Justification au moment du choix : Inkling tournait en « medium » (niveau intermédiaire choisi par Sam, « pas besoin
de xhigh ») ; Qwen4 n'a pas de « medium » (xhigh, high par défaut, low, off) ; la fiche demande le plus proche en
coût et `off` changerait la nature de la comparaison (Inkling réfléchit). Vérification après coup (exécutée) :

| section 3, plafond 4 | durée | jetons de sortie | dont réflexion | caractères rendus | UC titrés sous leur id |
|---|---|---|---|---|---|
| Qwen4 low | 1 262 s | 117 519 | 11 487 (10 %) | 393 634 | 75 / 95 |
| Qwen4 high | 1 528 s (+21 %) | 138 594 (+18 %) | 20 779 (15 %) | 439 811 | **95 / 95** |
| Inkling medium (09/12, sans amorce / avec) | 920 s / 899 s | 74 929 / 70 356 | non mesuré | 237 351 / 226 285 | 95 / 95 |

- La réflexion de Qwen4 reste minoritaire aux deux niveaux (10 % → 15 %) : ce qui coûte, c'est la **longueur du
  contenu** (≈ 1,7 × les caractères d'Inkling en low, 1,9 × en high), pas la réflexion. « low » est bien le
  niveau le moins cher ; « high » ajoute ~20 % de durée.
- Le passage « high » est le seul où Qwen4 garde les 95 identifiants (son lot 3 titre `#### 41. UC-015-01 — …`).
  **Un seul passage** : je ne peux pas séparer l'effet du niveau de la variabilité d'un tirage (température 0,7).
- « high » a été obtenu en ajoutant `chat_template_kwargs {"reasoning_effort": "high"}` à chaque requête
  (variable `QWEN4_EFFORT_INJECTE` du script), sans redémarrer le serveur ; le rendu du gabarit est le même qu'un
  serveur réglé sur « high » (§1.3). Requêtes capturées : les 5 portent bien ce réglage.

## 4. Rejeux sur 198 (étape 4, exécutés 12/12 17:30 → 20:46 UTC)

### 4.1 Conditions
- **Même code que les mesures Inkling** : worktree détaché `/tmp/qwen4/ref` au commit `ddad62c`
  (`git diff e59a8af ddad62c -- backend/` vide, exécuté ; les mesures Inkling du 09/12 ont été prises entre ces
  deux commits). Le code actuel de la branche (`c1597b9`) a changé depuis le prompt des lots du WBS, l'amorce et
  la section 3 (`git diff --stat ddad62c HEAD -- backend/app backend/agents`, 5 fichiers) : le rejouer aurait
  mélangé l'effet du modèle et celui du code.
- **Même script** : `rejeu_198_qwen4.py` est une copie de `rejeu_198.py` ; ses différences sont listées en tête
  du fichier (racine du worktree détaché, `model_id` remplacé **en mémoire** par `qwen4-35b-a3b` après contrôle de
  `/v1/models`, clé Anthropic invalide et adresse Anthropic sur un port fermé, capture des réponses brutes, nom
  des fichiers de sortie, option d'effort injecté, option de diagnostic du plafond de sortie). Même profil
  `atelier_inkling`, mêmes plafonds de concurrence, mêmes plafonds de sortie (64 000 pour les lots du WBS, forcés
  en mémoire comme le 09/12 ; 64 000 pour la section 3 ; 16 000 codés dans l'agent d'Olivia), mêmes températures.
  **Aucun fichier de configuration modifié**, même localement : la « modification locale de configuration » permise
  par la fiche a pris la forme d'un remplacement en mémoire.
- **Base** : `dh_ui_parallele` seule (vérifiée par le script). **Une écriture hors rejeux** : ligne
  `model_pricing('qwen4-35b-a3b')`, copie de celle d'`inkling2-mini` (sans elle, le service de crédits refuse
  l'appel : `faux_depart_1_tarif_absent.log`). Elle est laissée en place (§8).
- **0 appel Anthropic facturable.** Un appel `GET /v1/models` est parti vers Anthropic au deuxième faux départ
  (MOD40 en mode `warn` dans `.env`), avec une clé invalide : refusé 401, aucun coût. Ensuite : MOD40 `off` et
  `ANTHROPIC_BASE_URL=http://127.0.0.1:9` avant tout chargement ; la sonde de route du script (tous paliers sur
  `gpu_inkling/`) est restée vraie à chaque rejeu (`journal_*.txt`, ligne `routes=`).
- **Ordre** : section 3 p1 → p4 → p4 « high » → UC p4 → WBS p4 → UC p4 variante. Cache de préfixe vLLM : chaud
  seulement pour la section 3 au plafond 4 (76 160 / 83 376), comme pour Inkling (99 328 / 99 550) ; froid partout
  ailleurs.

### 4.2 Tableau (sortie brute de `analyser_qwen4.py`, fichier `tableau_mesures_qwen4.md`)

| phase | modèle | réflexion | plafond | durée (s) | appels | entrée | sortie | dont réflexion | j/s agrégés | coupées | JSON strict / clôture / nettoyeur / illisible | préfixe vLLM | qualité |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| sections | inkling2-mini | medium | 1 | 1740.7 | 5 | 99550 | 80727 | non mesuré | 46.4 | non mesuré | — | 768 / 99550 | 264 047 car., 95 cités / **95 titrés** / 0 inventé |
| sections | qwen4 | low | 1 | 2248.1 | 5 | 83376 | 120222 | 12366 (10 %) | 53.5 | 0 / 5 | — | 0 / 83376 | 404 941 car., 95 cités / **75 titrés** / 20 inventés |
| sections | inkling2-mini | medium | 4 | 898.5 | 5 | 99550 | 70356 | non mesuré | 78.3 | non mesuré | — | 99328 / 99550 | 226 285 car., 95 / 95 / 0 |
| sections | inkling2-mini | medium | 4 sans amorce | 920.4 | 5 | 99550 | 74929 | non mesuré | 81.4 | non mesuré | — | 99328 / 99550 | 237 351 car., 95 / 95 / 0 |
| sections | qwen4 | low | 4 | 1262.0 | 5 | 83376 | 117519 | 11487 (10 %) | 93.1 | 0 / 5 | — | 76160 / 83376 | 393 634 car., **75 cités** / 75 titrés / 20 inventés |
| sections | qwen4 | high | 4 | 1528.2 | 5 | 83376 | 138594 | 20779 (15 %) | 90.7 | 0 / 5 | — | 0 / 83376 | 439 811 car., 95 / **95** / 0 |
| uc | inkling2-mini | medium | 4 | 1349.9 | 15 | 30014 | 102144 | non mesuré | 75.7 | non mesuré | 15 / 0 / 0 / 0 | 1664 / 30014 | 15 lots complets, 78 UC |
| uc | qwen4 | low | 4 | 1849.0 | 11 | 20375 | 140239 | 74611 (53 %) | 75.8 | **3 / 11** | 8 / 0 / 3 / 0 | 0 / 20375 | **ÉCHEC** : 8 lots complets (57 UC), 3 tronqués, 4 non lancés |
| wbs (lots) | inkling2-mini | medium | 4 | 1735.7 | 10 | 220195 | 196951 | non mesuré | 113.5 | non mesuré | 10 / 0 / 0 / 0 | 1024 / 220195 | 10 lots, 120 tâches, 27 phases, 0 reprise |
| wbs (lots) | inkling2-mini | medium | 4 sans amorce | 1543.1 | 10 | 220195 | 193903 | non mesuré | 125.7 | non mesuré | 10 / 0 / 0 / 0 | 1152 / 220195 | 10 lots, 121 tâches, 24 phases, 0 reprise |
| wbs (lots) | qwen4 | low | 4 | 2650.6 | 10 | 161382 | 257793 | 32954 (13 %) | 97.3 | 0 / 10 | 9 / 0 / 1 / 0 | 0 / 161382 | 10 lots, **190 tâches**, 39 phases, 0 reprise |

Notes de lecture :
- Les jetons d'**entrée** diffèrent pour les mêmes prompts (Qwen4 : −16 % à −32 %) : tokenizers différents. Les
  jetons de sortie ne se comparent donc qu'en ordre de grandeur ; les caractères rendus sont plus parlants.
- « coupées » et « dont réflexion » : non mesurés pour Inkling (le script du 09/12 ne gardait pas la réponse
  brute). Pour les UC, aucun des 45 appels Inkling du 09/12 n'a atteint 16 000 jetons (maximum 10 613, exécuté
  sur les trois fichiers `mesure_uc_spark_p*`).
- « nettoyeur » : réponses que `json_cleaner` récupère. Pour les UC, ce sont **les trois réponses tronquées**
  (le nettoyeur referme un JSON coupé) ; la règle F1.1 les avait bloquées avant (stop_reason `length`). Pour le
  WBS, le lot 6 contient une concaténation façon code (`"source": "Définition : " + defectCategory`), récupérée.
- Pas de plafond 1 pour les UC ni pour le WBS : §9.

### 4.3 Référence Anthropic (recalculée, `reference_anthropic.txt`)
Relue dans `dh_ui_parallele` (copie de `dh_ui_db` ; `dh_ui_db` n'a pas été ouverte), lecture seule :

| boucle de 198 | source | modèle | durée | sortie | qualité |
|---|---|---|---|---|---|
| section 3 | exécution du 07/12, 5 lots en série | Opus 5.5 (lots 1, 2, 5) et Sonnet 5.5 (3, 4) | 1 031 s cumulés | 151 769 | 296 543 car., 95 cités / 95 titrés |
| UC d'Olivia | exécution du 07/12, 15 lots en série | Opus 5.5 | 1 749 s cumulés | 119 704 | 95 UC, JSON strict 15/15, appel le plus long 11 485 jetons |
| WBS, lots | rejeu du 09/12, plafond 4 (`mesure_wbs_anthropic_p4.json.gz`) | Sonnet 5.5 | 849 s (début → fin du dernier lot) | 381 116 | 10 lots ; 350 tâches au total dont 128 des passes, soit **222 issues des lots** |
