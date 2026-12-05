fix_instructions variante citation : 130734 / 13973 jetons par appel (témoin Sonnet 2368)
WBS découpé, comportement observé de Bolt : (758261, 1147520, 63) (entrée, sortie au tokenizer Anthropic estimé, appels)
WBS découpé, borne basse : (315053, 347742, 25) (entrée, sortie estimées, appels)

# Coût d'un SDS (jetons réels de l'exécution 196, prix publics, sans cache)

Appels : 38 ; sorties confirmées par la facture : 30

| tâche | aujourd'hui (05/12) | proposée, WBS Sonnet découpé | proposée, WBS Opus découpé | proposée, WBS Sonnet découpé (borne basse) | proposée, WBS Opus découpé (borne basse) | proposée, WBS Bolt découpé |
|---|---|---|---|---|---|---|
| marcus/design | 2.62 $ (opus) | 2.62 $ (opus) | 2.62 $ (opus) | 2.62 $ (opus) | 2.62 $ (opus) | 2.62 $ (opus) |
| marcus/patch | 1.59 $ (sonnet) | 1.59 $ (sonnet) | 1.59 $ (sonnet) | 1.59 $ (sonnet) | 1.59 $ (sonnet) | 1.59 $ (sonnet) |
| olivia/generate_uc | 1.19 $ (opus) | 0.59 $ (sonnet) | 0.59 $ (sonnet) | 0.59 $ (sonnet) | 0.59 $ (sonnet) | 0.59 $ (sonnet) |
| marcus/wbs | 1.05 $ (sonnet) | 12.99 $ (sonnet) | 25.98 $ (opus) | 4.11 $ (sonnet) | 8.22 $ (opus) | 0.00 $ (bolt) |
| marcus/gap | 0.78 $ (sonnet) | 0.78 $ (sonnet) | 0.78 $ (sonnet) | 0.78 $ (sonnet) | 0.78 $ (sonnet) | 0.78 $ (sonnet) |
| emma/analyze | 0.65 $ (opus) | 0.65 $ (opus) | 0.65 $ (opus) | 0.65 $ (opus) | 0.65 $ (opus) | 0.65 $ (opus) |
| elena/spec | 0.58 $ (sonnet) | 0.58 $ (sonnet) | 0.58 $ (sonnet) | 0.58 $ (sonnet) | 0.58 $ (sonnet) | 0.58 $ (sonnet) |
| aisha/spec | 0.40 $ (sonnet) | 0.40 $ (sonnet) | 0.40 $ (sonnet) | 0.40 $ (sonnet) | 0.40 $ (sonnet) | 0.40 $ (sonnet) |
| emma/fix_instructions | 0.33 $ (sonnet) | 0.80 $ (sonnet) | 0.80 $ (sonnet) | 0.80 $ (sonnet) | 0.80 $ (sonnet) | 0.80 $ (sonnet) |
| sophie/extract_br | 0.24 $ (opus) | 0.24 $ (opus) | 0.24 $ (opus) | 0.24 $ (opus) | 0.24 $ (opus) | 0.24 $ (opus) |
| jordan/spec | 0.19 $ (sonnet) | 0.19 $ (sonnet) | 0.19 $ (sonnet) | 0.19 $ (sonnet) | 0.19 $ (sonnet) | 0.19 $ (sonnet) |
| lucas/sds_strategy | 0.18 $ (sonnet) | 0.18 $ (sonnet) | 0.18 $ (sonnet) | 0.18 $ (sonnet) | 0.18 $ (sonnet) | 0.18 $ (sonnet) |
| sophie/chat_openui | 0.15 $ (sonnet) | 0.15 $ (sonnet) | 0.15 $ (sonnet) | 0.15 $ (sonnet) | 0.15 $ (sonnet) | 0.15 $ (sonnet) |
| emma/write_sds | 0.00 $ (script) | 0.00 $ (script) | 0.00 $ (script) | 0.00 $ (script) | 0.00 $ (script) | 0.00 $ (script) |
| **total** | **9.95 $** | **21.77 $** | **34.76 $** | **12.88 $** | **16.99 $** | **8.77 $** |
