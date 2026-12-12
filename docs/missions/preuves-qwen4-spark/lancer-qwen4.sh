#!/bin/bash
# Qwen4-35B-A3B FP8 (Qwen/Qwen4-35B-A3B-FP8, Apache 2.0) — mission de mesure du 12/12/2026 (décision de Sam, 18 h 09) :
# comparaison avec Inkling 2 Mini sur l'exécution 198. Conteneur TEMPORAIRE : Bolt et Inkling arrêtés pendant la mesure,
# relancés ensuite (docker rm -f vllm-qwen4 && docker start vllm-bolt vllm-inkling).
# Image : nightly-c6a0f556 (vLLM 0.35.0rc1.dev866, 12/12), première image locale qui connaît Qwen4MoeForConditionalGeneration
#   (le « nightly » du 28/11 ne connaît que Qwen4Exp, pré-version).
# Recette vLLM « dgx_spark_gb10 » (recipes.vllm.ai), avec ces écarts :
#   - port 8003 (tunnel VPS 18085 d'Inkling, déjà en place), nom servi qwen4-35b-a3b ;
#   - --language-model-only : texte seul (l'encodeur de vision demande un pilote R595+, le Spark a le 580) ;
#   - KV fp8 au lieu de nvfp4 : comme Inkling (comparabilité), la mémoire ne manque pas à 131k ;
#   - contexte 131 072 comme Inkling (au lieu de « auto ») ; ${SEQS:-8} requêtes (sonde à 8 flux) ;
#   - mémoire ${GPU_UTIL:-0.55} au lieu de 0.75 : la table n-gram (~20 Go) vit en mémoire hôte, partagée avec le GPU ;
#   - niveau de réflexion par défaut ${NIVEAU:-low} (le routeur n'envoie aucun réglage quand reasoning: true).
# Journaux : docker logs vllm-qwen4.
exec docker run -d --name vllm-qwen4 --gpus all --ipc=host \
  -e LANG=C.UTF-8 -e LC_ALL=C.UTF-8 -e PYTHONIOENCODING=utf-8 \
  -e VLLM_ENGINE_READY_TIMEOUT_S=1800 ${RUST:+-e VLLM_USE_RUST_FRONTEND=1} \
  -p ${PORT:-8003}:8000 -v ~/modeles/qwen4-35b-a3b-fp8:/modeles/qwen4-35b-a3b-fp8:ro \
  vllm/vllm-openai:nightly-c6a0f5563f33f071335ab1956f5b27dbfa4b9102 \
  /modeles/qwen4-35b-a3b-fp8 \
  --served-model-name qwen4-35b-a3b \
  --trust-remote-code --language-model-only \
  --tensor-parallel-size 1 \
  --gpu-memory-utilization ${GPU_UTIL:-0.55} \
  --max-model-len ${MAX_LEN:-131072} --max-num-seqs ${SEQS:-8} \
  --kv-cache-dtype fp8 --attention-config.indexer_kv_dtype fp8 \
  --enable-prefix-caching \
  --reasoning-parser qwen4 \
  --enable-auto-tool-choice --tool-call-parser qwen4 \
  --default-chat-template-kwargs "{\"reasoning_effort\": \"${NIVEAU:-low}\"}" \
  --speculative-config '{"method":"mtp","num_speculative_tokens":3,"index_share_for_mtp_iteration":true}' \
  --seed 42
