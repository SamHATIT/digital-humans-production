# Rapport — Qwen4-35B-A3B sur le Spark, comparé à Inkling 2 Mini sur le 198 (nuit du 12 au 13/12/2026)

Session Claude Code autonome, worktree `/root/workspace/wt-parallele-sds`, branche `mesure/qwen4-spark-20261212`
(partie de `c1597b9`, fiche de mission). Rien n'est poussé ni fusionné. Fiche : `docs/missions/MISSION_QWEN4_SPARK.md`.
Convention (skill dh-discipline-de-preuve) : **exécuté** = commande lancée et sortie constatée ; **lu** = lecture,
non exécutée. Preuves brutes : `docs/missions/preuves-qwen4-spark/`.

État : **terminé** le 12/12/2026 vers 21 h 05 UTC. Spark remis en état et vérifié depuis le VPS à 20:57 UTC.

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
  131 072 (Inkling : ≈ 3,03 le 09/12 ; 1,58 à son démarrage du 12/12 à 15:13, d'après son journal), mémoire du Spark ensuite 73 Go utilisés / 47 disponibles.
- Avertissements notés : tokenizer « lent » (implémentation de référence Qwen4, `tokenizer_mode=qwen4`) ;
  `max_num_scheduled_tokens` ramené à 2 048 à cause du MTP ; les paramètres d'échantillonnage par défaut
  viennent de `generation_config.json` (température 1,0, top_k 20, top_p 0,95). Le routeur envoie sa propre
  température, la même que pour Inkling (constatée dans les requêtes capturées : 0,7 pour la section 3 d'Emma,
  0,4 pour les UC d'Olivia et les lots du WBS) : top_k 20 / top_p 0,95 restent ceux du modèle.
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

## 4. Rejeux sur 198 (étape 4, exécutés 12/12 17:30 → 20:49 UTC)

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
| uc — *variante de diagnostic, sortie 32 000* | qwen4 | low | 4 | 2294.8 | 15 | 27884 | 183364 | 81224 (44 %) | 79.9 | 0 / 15 | 15 / 0 / 0 / 0 | 0 / 27884 | 15 lots complets, **109 UC** |

Notes de lecture :
- Les jetons d'**entrée** diffèrent pour les mêmes prompts (Qwen4 : −16 % à −32 %) : tokenizers différents. Les
  jetons de sortie ne se comparent donc qu'en ordre de grandeur ; les caractères rendus sont plus parlants.
- « coupées » et « dont réflexion » : non mesurés pour Inkling (le script du 09/12 ne gardait pas la réponse
  brute). Pour les UC, aucun des 45 appels Inkling du 09/12 n'a atteint 16 000 jetons (maximum 10 613, exécuté
  sur les trois fichiers `mesure_uc_spark_p*`).
- « nettoyeur » : réponses que `json_cleaner` récupère. Pour les UC, ce sont **les trois réponses tronquées**
  (le nettoyeur referme un JSON coupé) ; la règle F1.1 les avait bloquées avant (stop_reason `length`). Pour le
  WBS, le lot 6 contient une concaténation façon code (`"source": "Définition : " + defectCategory`), récupérée.
- **Variante des UC** (dernière ligne) : `max_tokens` porté à 32 000 dans la requête HTTP (au lieu des 16 000 codés
  dans l'agent), tout le reste identique ; F1.1 restait actif. **Non comparable** aux autres lignes : elle répond
  seulement à « Qwen4 finit-il le travail, en combien de temps ? ». Un seul appel y dépasse 16 000 (16 444) ;
  au passage aux mêmes plafonds, 3 sur 11 l'avaient atteint : la longueur des réponses varie beaucoup d'un tirage à l'autre.
- Pas de plafond 1 pour les UC ni pour le WBS : §9.

### 4.3 Référence Anthropic (recalculée, `reference_anthropic.txt`)
Relue dans `dh_ui_parallele` (copie de `dh_ui_db` ; `dh_ui_db` n'a pas été ouverte), lecture seule :

| boucle de 198 | source | modèle | durée | sortie | qualité |
|---|---|---|---|---|---|
| section 3 | exécution du 07/12, 5 lots en série | Opus 5.5 (lots 1, 2, 5) et Sonnet 5.5 (3, 4) | 1 031 s cumulés | 151 769 | 296 543 car., 95 cités / 95 titrés |
| UC d'Olivia | exécution du 07/12, 15 lots en série | Opus 5.5 | 1 749 s cumulés | 119 704 | 95 UC, JSON strict 15/15, appel le plus long 11 485 jetons |
| WBS, lots | rejeu du 09/12, plafond 4 (`mesure_wbs_anthropic_p4.json.gz`) | Sonnet 5.5 | 849 s (début → fin du dernier lot) | 381 116 | 10 lots ; 350 tâches au total dont 128 des passes, soit **222 issues des lots** |

## 5. Qualité (étape 5)

Contrôles de la fiche, tous exécutés par `analyser_qwen4.py` (tableau §4.2) ou par les scripts cités :

| contrôle | Inkling medium | Qwen4 low | Qwen4 high | Anthropic |
|---|---|---|---|---|
| UC d'Olivia (nombre) | 78 (p4), 79 (p1), 81 (p8) | **échec** aux mêmes plafonds (57 UC sur 8 lots) ; 109 en variante 32 000 | — | 95 (Opus) |
| champs par UC : étapes / critères / champs SF (`champs_uc.txt`) | 5,0 / 2,9 / 4,4 | 6,0 / 4,0 / 11,4 (variante) | — | 5,6 / 3,8 / 8,2 |
| section 3 : UC cités / titrés sous leur identifiant | 95 / 95 (4 mesures) | p1 : 95 / 75 ; p4 : **75 / 75** | 95 / 95 | 95 / 95 |
| section 3 : caractères | 226-264 k | 394-405 k | 440 k | 297 k |
| lots complets (WBS) | 10 / 10 | 10 / 10 | — | 10 / 10 |
| tâches du WBS issues des lots | 120-125 | 190 | — | 222 |
| reprises / compléments (WBS) | 0 / 0 | 0 / 0 | — | 0 / 0 |
| JSON valide du premier coup (UC + WBS) | 25 / 25 strict | WBS 9 / 10 strict (1 récupéré) ; UC 15 / 15 (variante) | — | UC 15 / 15 |
| réponses tronquées | non mesuré (UC : aucune ≥ 16 000) | UC : **3 / 11** à 16 000 ; ailleurs 0 | 0 / 5 | UC : aucune (max 11 485) ; autres : non mesuré |

Ce que ça dit, et ce que ça ne dit pas :
- **Identifiants d'UC (section 3)** : défaut propre à Qwen4 en « low ». Le lot 3 (UC 41 à 60) est retitré `UC-041…` au
  plafond 1 (identifiant d'origine relégué en « Référence analyse ») et `UC-41…` au plafond 4 (identifiant d'origine
  **absent** du texte). Le prompt (code inchangé, lu) dit « This batch covers Use Cases 41 to 60 » et « Maintain
  consistent formatting and numbering with previous batches » : cause plausible, **non testée**. Pour l'aval
  (traçabilité UC ↔ BR ↔ WBS), un UC sans son identifiant est perdu.
- **Volume ≠ justesse** : Qwen4 écrit 1,5 à 1,7 × plus de caractères qu'Inkling et plus qu'Anthropic, ses UC ont
  plus de champs SF. Je n'ai **pas** vérifié que ces champs existent ou sont pertinents (aucun juge de qualité
  lancé, aucun appel Anthropic permis). À juger à l'œil sur les extraits.
- **Français** : dans l'extrait d'UC-001-01 de Qwen4 low, deux fautes visibles (« seules les produits », « un
  partenaire qui ne trouve pas ou facilement une référence »). Constat sur un extrait, pas une mesure.
- **Extraits côte à côte** : `preuves-qwen4-spark/extraits_uc_001_01.md` — UC-001-01 (catalogue partenaire,
  BR-001) dans la section 3 : Inkling (4 350 car.), Qwen4 low (5 737), Qwen4 high (5 399), Anthropic Opus (3 575).
  Produits par script, coupés à 1 400 caractères, sans retouche.

## 6. Verdict factuel, par phase

Débit brut du Spark : **identique** pour les deux modèles (§2). Les écarts de durée viennent de ce que chaque modèle
**produit** (longueur du contenu, réflexion), pas de la vitesse de génération.

| phase (198) | Qwen4 low contre Inkling medium | contre Anthropic |
|---|---|---|
| Section 3 d'Emma | complète, 0 troncature ; **×1,29 plus lente** au plafond 1 (2 248 / 1 741 s), **×1,37-1,40** au plafond 4 (1 262 / 920-899 s) ; texte 1,5-1,7 × plus long ; **20 UC sur 95 perdent leur identifiant** dans les deux passages low (aucun chez Inkling) ; « high » : 95/95, +21 % de durée (un passage) | 1 031 s (série, Opus/Sonnet) contre 2 248 s (série) |
| UC d'Olivia | **échec aux mêmes plafonds** : la réflexion (37-81 % des jetons) fait dépasser 16 000 à 3 lots sur 11, F1.1 arrête la phase. Avec 32 000 : 15/15, 109 UC, JSON strict 15/15, **×1,70 plus lente** (2 295 / 1 350 s) | 1 749 s (série, Opus), 95 UC |
| WBS, lots de conception | complet, 0 reprise, 0 troncature ; **×1,53 plus lent** (2 651 / 1 736 s ; ×1,72 contre la variante sans amorce) ; 190 tâches contre 120 ; 1 JSON récupéré par le nettoyeur | 849 s (Sonnet, plafond 4), 222 tâches |

En une phrase : **à débit égal, Qwen4 low produit des livrables plus fournis (plus proches d'Anthropic en volume
sur le WBS et les UC) mais 30 à 70 % plus lents qu'Inkling, et il n'est pas utilisable tel quel** : les UC
d'Olivia échouent au plafond de sortie actuel et la section 3 perd des identifiants d'UC. Un passage par point,
sorties non déterministes (température 0,4-0,7) : ces rapports sont des ordres de grandeur.

## 7. Remise en état du Spark (étape 6, exécutée)

Preuve : `preuves-qwen4-spark/remise_en_etat.txt`.
- 20:49:47 UTC : journal du conteneur sauvé (`~/mission-qwen4/vllm-qwen4.log`), `docker rm -f vllm-qwen4`,
  `docker start vllm-bolt vllm-inkling`.
- **Incident** : démarrés ensemble, Inkling a d'abord échoué (« Available KV cache memory: -5.63 GiB », Bolt
  occupait la mémoire en chargeant), puis la politique `unless-stopped` l'a relancé avec un KV **réduit** (136 600
  jetons, 1,04×, contre 206 600 à 15:13). Redémarré seul (`docker restart vllm-inkling`) une fois Bolt stable :
  **422 708 jetons (3,23×)**, `RestartCount` 0. C'est plus qu'à 15:13 (la capacité dépend de la mémoire libre au
  démarrage) et dans le budget de 0,35 ; Bolt : 1 080 182 jetons (15:12 : 1 042 068).
- **Contrôle final depuis le VPS, 20:57:41 UTC** : `127.0.0.1:18084/v1/models` → `nemotron-bolt` (131 072),
  génération « OK » ; `127.0.0.1:18085/v1/models` → `inkling2-mini` (131 072), génération « OK ». Conteneurs :
  `vllm-bolt`, `vllm-inkling`, `lobe-chat` actifs ; plus de `vllm-qwen4`. Mêmes images et même politique de
  redémarrage qu'à l'origine (`docker inspect`). Mémoire : 91 Go utilisés / 30 disponibles (80 / 41 à l'origine,
  écart = KV d'Inkling plus grand).
- **Durée d'indisponibilité** : Bolt (palier Free) et Inkling arrêtés de 17:17 à 20:53 (Bolt) / 20:57 (Inkling) UTC.
- `lancer-bolt.sh` et `lancer-inkling.sh` non modifiés ; `lobe-chat`, ComfyUI, tunnels, autres modèles non touchés ;
  rien supprimé dans `~/modeles`.

## 8. Ce qui reste ouvert

1. **Olivia sur Qwen4** : il faudrait soit un plafond de sortie ≥ 32 000 pour Olivia (codé à 16 000 dans
   `salesforce_business_analyst.py`), soit un effort plus bas pour elle (« off » n'a pas été mesuré sur les UC),
   soit accepter des troncatures. Décision de Sam.
2. **Section 3 et numérotation** : la consigne « numbering with previous batches » du prompt est ambiguë pour
   Qwen4 ; la clarifier (« garder les identifiants UC-xxx-yy fournis ») est une piste **non testée**.
3. **Intégration de Qwen4 au routeur, si elle est décidée** : `enable_thinking: false` refusé (400) avec un effort
   par défaut ; réflexion dans `message.reasoning` et non `reasoning_content` ; modèle absent de
   `llm_routing.yaml` et de `model_pricing` (sauf la ligne ajoutée dans la copie).
4. **Paramètres d'échantillonnage** : la température recommandée par Qwen (1,0 en mode réflexion) n'a pas été
   essayée ; les rejeux gardent celles du routeur (0,4-0,7). Effet sur la qualité et la longueur : inconnu.
5. **Une mesure par point**, sorties non déterministes : la variabilité est réelle (UC : 3 troncatures sur 11
   au premier passage, 1 dépassement sur 15 au second). Le « high » sur la section 3 n'a qu'un passage.
6. **Laissé en place** :
   - `dh_ui_parallele` : ligne `model_pricing('qwen4-35b-a3b')` ; 51 lignes `llm_interactions` et 51
     `credit_transactions` sur l'exécution 198 (modèle `qwen4-35b-a3b`), 0 `agent_deliverables` (requêtes
     exécutées). `dh_ui_db`, `dh_atelier_db`, `digital_humans_db` : non ouvertes.
   - Spark : image `vllm/vllm-openai:nightly-c6a0f556…` (~40 Go), `~/lancer-qwen4.sh` (demandé par la fiche),
     `~/mission-qwen4/` (état d'origine, journal complet de vLLM), `~/pull-vllm-qwen4.log`.
   - Le worktree détaché `/tmp/qwen4/ref` est retiré en fin de session (§10).
7. **Inkling** a aujourd'hui une capacité KV différente de celle de 15:13 (3,23× contre 1,58×), plus grande, parce
   qu'il a démarré après Bolt. Rien à faire si cela convient ; à savoir pour la prochaine relance : **démarrer
   Bolt, attendre qu'il serve, puis Inkling**.

## 9. Ce qui n'a pas été fait, et pourquoi

- **UC d'Olivia au plafond 1** (« si le temps le permet ») : pas fait. Aux mêmes plafonds, la phase s'arrête à la
  première troncature (3 lots sur 11 au plafond 4) ; un passage en série aurait surtout mesuré la durée jusqu'à
  cet arrêt, en prolongeant l'arrêt de Bolt (palier Free). J'ai préféré la variante de diagnostic à 32 000, qui
  dit si Qwen4 finit le travail et en combien de temps.
- **Plafond 1 du WBS, plafond 8** : non demandés par la fiche.
- **llama.cpp / GGUF** : inutile, vLLM a servi Qwen4 au premier essai.
- **Juge de qualité, comparaison sémantique des UC** : non faits (pas d'appel Anthropic permis ; aucun juge local
  validé). La qualité est mesurée par les contrôles structurels de la fiche et les extraits.
- **Rapport Telegram de `CLAUDE.md`** : non envoyé (publication extérieure non demandée par la fiche).
- **Fusion, publication** : rien poussé, rien fusionné.

## 10. Commits (branche `mesure/qwen4-spark-20261212`, rien poussé)

```
0fdd476  Mission Qwen4, étape 1 : Qwen4-35B-A3B servi sur le Spark (vLLM nightly-c6a0f556, port 8003)
ba70c07  Mission Qwen4, étape 2 : sonde de débit (1, 4, 8 flux ; réflexion coupée puis « low »)
5fefeed  Mission Qwen4 : script de rejeu, deux faux départs corrigés (routeur sans Anthropic, tarif absent)
532705c  Mission Qwen4 : script d'analyse comparatif et rapport, §1 (mise en service)
f957f7c  Mesure Qwen4 : section 3 de 198 au plafond 1 (low) : 2 248 s, 120 222 jetons dont 12 366 de réflexion
3911f68  Mesure Qwen4 : section 3 de 198 au plafond 4 (low) : 1 262 s ; identifiants d'UC perdus dans un lot
3840163  Mesure Qwen4 : section 3 de 198 au plafond 4 en « high » (1 528 s) ; rapport §2 et §3
c198591  Mesure Qwen4 : UC d'Olivia sur 198 au plafond 4 (low) : ÉCHEC, 3 réponses tronquées à 16 000 jetons
5ee324a  Mission Qwen4 : variante de diagnostic des UC (plafond de sortie 32 000), analyse des échecs partiels
9fc3c8b  Mesure Qwen4 : lots de conception du WBS de 198 au plafond 4 (low) : 2 651 s, 10 lots complets
1d2f0ae  Rapport Qwen4 §4 : conditions des rejeux, tableau comparatif, référence Anthropic recalculée
b79d623  Mesure Qwen4 : UC d'Olivia, variante sortie 32 000 (15/15 lots, 109 UC, 2 295 s) ; Spark remis en état
(ce commit) rapport final : qualité, verdict, remise en état, ouvert, non fait
```

Worktree détaché `/tmp/qwen4/ref` (commit `ddad62c`, copie de `backend/.env`) retiré en fin de session
(`git worktree remove --force`, exécuté).
