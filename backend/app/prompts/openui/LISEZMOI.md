# Prompt OpenUI du chat d'exécution (lot B UI adaptative)

Ces deux fichiers sont **générés** ; ne pas les éditer à la main.

| Fichier | Rôle |
|---|---|
| `dh_chat_prompt.txt` | Ajouté au prompt système de Sophie et Marcus quand `DH_OPENUI_CHAT=1`. |
| `dh_chat_prompt.spec.json` | LibrarySpec (schéma JSON des composants) lu par le validateur `frontend/scripts/openui-valider.mjs`. |

Source : `frontend/src/openui/` (`schemas.ts`, `library.tsx`, `promptOptions.ts`).

## Régénérer

    cd frontend && npm run openui:prompt

ce qui exécute :

    DO_NOT_TRACK=1 OPENUI_TELEMETRY_DISABLED=1 openui --no-telemetry generate src/openui/gen-entry.ts \
      --export dhLibrary --prompt-options dhPromptOptions \
      --out ../backend/app/prompts/openui/dh_chat_prompt.txt --no-interactive

`--no-telemetry` et les deux variables coupent la télémétrie de la CLI (PostHog). Aucun autre appel
réseau n'est fait par `generate`. Ne jamais utiliser `openui deploy`, `generate-api-key` ni le cloud Thesys.

## Installer les paquets sans télémétrie

`@openuidev/lang-core` a un script `postinstall` qui envoie une télémétrie d'installation
(PostHog, via `dgoeivjus9jfp.cloudfront.net`). Installer avec :

    DO_NOT_TRACK=1 OPENUI_TELEMETRY_DISABLED=1 npm install --ignore-scripts

## Compatibilité de l'historique

Les programmes OpenUI sont stockés tels quels dans `project_conversations`. Pour qu'ils restent
lisibles : ne jamais réordonner ni retirer un champ d'un composant ; n'ajouter qu'en fin, optionnel
(spécification OpenUI, `prompt.md` §3.2). Changer la bibliothèque de façon incompatible impose de
changer `BIBLIOTHEQUE_VERSION` dans `app/services/openui_chat.py`.
