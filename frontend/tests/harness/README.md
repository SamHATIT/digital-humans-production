# Harnais de rendu Chromium — vague 1, file D

Sert à vérifier **dans un navigateur** ce qu'un test de module ne peut pas
voir : qu'un élément est réellement rendu, visible, et placé où il doit
l'être. Ajouté pour GL-19 (mentions IA, article 50 de l'AI Act).

Ce n'est pas une page de l'application : elle n'est pas routée, et
`npm run build` ne la construit pas (point d'entrée distinct). Les appels
réseau des composants y sont neutralisés — ce qui est vérifié est le rendu,
pas le transport.

## Jouer le contrôle

```bash
cd frontend
export PATH=/opt/node22/bin:$PATH
npx vite build --base ./ --outDir dist-harness --emptyOutDir tests/harness
cd tests/harness/dist-harness && npx http-server -p 8199 -s . &
node chk_gl19.mjs      # script Playwright, reproduit dans le rapport de file
```

Le `file://` ne suffit pas : Chromium refuse les modules ES chargés depuis ce
protocole (CORS). Il faut servir le répertoire en HTTP local.

Vues disponibles via `?vue=` : `studio` (`ChatSidebarStudio`), `legacy`
(`ChatSidebar`), `banner` (le bandeau seul), `detail`, `saisie` (zone de saisie
du fil, agent en cours Marcus) et `atelier` (zone compacte, destinataire Olivia) ;
`&brouillon=` pré-remplit la zone (ex. `@Zara …`).

Constaté le 19/12/2026 : sans `--config vite.config.ts`, le build prend
`tests/harness` pour racine, ignore le plugin React et la page rend
« React is not defined ». Commande qui marche :
`npx vite build --config vite.config.ts --base ./ --outDir dist-harness --emptyOutDir tests/harness`,
puis `python3 -m http.server 8199 --bind 127.0.0.1` dans `dist-harness/`
(`npx http-server` n'est pas installé : npx le téléchargerait).
Contrôle de la mention « <Prénom> est une IA… » : `chk_mention_ia.mjs`.

`dist-harness/` est un artefact de build : il n'est pas suivi par git.
