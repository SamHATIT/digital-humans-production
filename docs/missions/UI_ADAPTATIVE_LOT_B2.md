# Mission UI adaptative — Lot B2 : finition du dialogue OpenUI (contexte, langues, historique, cache)

Rédigée le 03/12/2026 pour une session Claude Code lancée sur le VPS. Accord de Sam le 03/12 (« petit lot de finition : ok »).
Branche `ui/interface-adaptative`, répertoire `/root/workspace/wt-ui-adaptative`, partie de `f7cfc54`
(= lot B `5e40113` + correctifs du lot A fusionnés). Personne d'autre ne travaille sur cette branche.

## 0. Cadre

Le cadre des lots A et B s'applique tel quel (`UI_ADAPTATIVE_LOT_B.md` §0) : travail dans ce répertoire seulement ;
interdits `/root/workspace/digital-humans-production`, `digital_humans_db`, unités `digital-humans-*`, `git push`,
écriture Salesforce, cloud Thesys ; environnement de test `env.sh` (backend 8022, frontend 3022, `dh_ui_db`, Bolt) ;
skill `dh-discipline-de-preuve` ; référence de tests re-mesurée sur une extraction propre de `f7cfc54` ; commits
atomiques en français avec preuve ; entrée datée dans `CHANGELOG.md`. L'interrupteur `DH_OPENUI_CHAT` reste désactivé
par défaut : active-le seulement sur `dh-ui-backend` pour le passage réel, puis remets l'environnement comme tu l'as trouvé.
**Pas d'appel aux modèles Anthropic dans ce lot** : la validation sur Anthropic est prévue avec Sam le 04/12 au soir.
**Ne modifie rien sur le Spark** (lecture seule autorisée).

## 1. Objectifs

**F1 — Le contexte du projet dans le chat d'exécution.** Constat du lot B (§5, point 3) : `hitl_routes` ne donne à
l'agent les données du projet que si un `deliverable_id` est passé ; les questions de cadrage de Sophie restent
génériques et redemandent ce que le brief dit déjà. Donne à Sophie et Marcus, dans ce chat, un contexte borné :
- Sophie : le brief du projet et les BR extraites (identifiant, titre, priorité) ;
- Marcus : les BR et le résumé de sa conception (objets, décisions), quand ils existent ;
- taille bornée et mesurée (caractères et jetons estimés), troncature dite, jamais silencieuse ;
- même cloisonnement que le reste de la route. Mesure la différence sur le passage réel : les questions de Sophie
  ne redemandent plus ce qui est dans le brief (compare avec les captures du lot B, même exécution 189 ou une autre
  copie de 186, et dis-le).

**F2 — Les écrans OpenUI dans les deux langues.** Les textes portés par les composants (`Choisir`, `Valider…`,
`✓ Choix : …`, `RECOMMANDÉ`, messages d'état) passent par `useLang` / `t(en, fr)`, comme le reste du studio.
Le contenu écrit par le modèle suit déjà la langue de la conversation (`avec_consigne_langue`) : vérifie-le en
anglais et en français sur le passage réel.

**F3 — Réafficher les réponses du client.** Constat du lot B (§5, point 4) : après rechargement, l'interface est
verrouillée mais les cases cochées et le choix ne sont pas restitués, et la bulle du client ne montre que le libellé
du bouton. Après rechargement, l'écran répondu montre les réponses (en lecture seule) et le choix retenu ; la bulle
du client résume ce qu'il a répondu. Les données existent déjà (contexte de l'action stocké).

**F4 — Le cache des prompts dans le chat.** Constat (lu dans le code par Claude le 03/12, à vérifier) :
- le routeur sait mettre le prompt système en cache Anthropic (`_should_cache_system`, `cache_control` ephemeral,
  section `prompt_caching` de `llm_routing.yaml`, paliers pro/team/enterprise, prompt ≥ 4096 caractères) ;
- mais le chat d'exécution appelle `generate_llm_response` sans `execution_id` ni `subscription_tier` : le palier
  n'est pas résolu, donc **aucun cache** sur ces tours, alors que le prompt OpenUI ajoute ~1 500 jetons fixes ;
- l'ordre du prompt système est : profil de l'agent (avec le nom du projet) + consigne de langue + prompt OpenUI
  (+ `apply_platform_state`). Toute partie variable placée avant la fin du bloc mis en cache casse le cache.

Attendu :
- le palier est résolu pour les tours de chat (comme dans le pipeline) ;
- le prompt système est ordonné en **partie fixe d'abord** (profil générique + prompt OpenUI), mise en cache, puis la
  **partie variable** (nom du projet, langue, état de la plateforme, contexte F1) dans un second bloc non mis en cache.
  Si le routeur ne sait faire qu'un bloc, étends-le (deux blocs, le point de cache sur le premier), sans changer les
  appels existants du pipeline : **contrôle négatif exigé**, les requêtes construites pour les appels du pipeline
  restent identiques à l'octet (référence capturée avant modification, comme au lot B) ;
- la durée de vie du cache (5 min par défaut, 1 h possible) devient un réglage de `llm_routing.yaml`, **laissé à
  5 min**, avec une note chiffrée dans le rapport (un tour de chat humain dépasse souvent 5 min : quel est l'arbitrage
  écriture 1 h contre réécritures à 5 min ?). Vérifie le seuil minimal de mise en cache des modèles du profil `cloud`
  dans la documentation Anthropic (docs.claude.com), et dis si la partie fixe le dépasse ;
- preuves : tests unitaires sur la requête construite (bloc fixe avec `cache_control`, bloc variable sans ; partie fixe
  identique d'un projet à l'autre et d'une langue à l'autre) ; la mesure réelle des jetons lus en cache se fera sur
  Anthropic le 04/12 — prépare pour cela un court script de mesure (deux tours successifs, lecture de
  `cache_creation_input_tokens` / `cache_read_input_tokens`) **sans le lancer**.
- Côté Spark (Bolt) : lis, sans rien modifier, si vLLM a le cache de préfixe actif (script de lancement, arguments du
  processus), et dis si l'ordre fixe-puis-variable en profite aussi (latence).

## 2. Preuves exigées

Tests backend rouges d'abord puis verts, contrôles négatifs (interrupteur coupé : prompt identique à l'octet ; appels du
pipeline : requête identique à l'octet), `tsc` et eslint avant/après, et un passage réel sur Bolt (interrupteur activé) :
cadrage de Sophie en anglais puis en français, arbitrage de Marcus, rechargement — avec captures dans
`docs/missions/captures-lot-b2/` et lignes `llm_interactions` citées.

## 3. Hors périmètre

L'anglais restant en mode français (titres de cartes de livrables, libellé de porte, « Export CSV ») : Sam a dit que ce
n'est pas grave. Le lot C. La validation sur Anthropic (04/12 avec Sam). Toute modification de la production ou du Spark.

## 4. Rapport attendu

`docs/missions/RAPPORT_UI_LOT_B2.md`, mêmes sections qu'aux lots A et B.
