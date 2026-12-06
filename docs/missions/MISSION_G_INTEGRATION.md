# Mission G — Intégration, décisions de Sam du 05/12 et correctifs avant le test complet

Branche : `ui/interface-adaptative` (worktree `/root/workspace/wt-ui-adaptative`), partie de `c0674f0`.
Skill obligatoire : `dh-discipline-de-preuve`. Rapport final : `docs/missions/RAPPORT_MISSION_G.md`.
Budget Anthropic : **3 $**. Tout ce qui peut tourner sur Bolt (`nemotron-bolt`, 127.0.0.1:18084) y tourne.

## 0. Contexte, à lire avant de commencer

- Rapports de la nuit, dans `docs/missions/` : `RAPPORT_CHAINE_F1.md`, `RAPPORT_CHAINE_F2.md`,
  `RAPPORT_F4_SAVOIR_FAIRE.md`, `RAPPORT_F5_WORKER.md` ; branche `f3/routeur-par-tache` :
  `docs/missions/RAPPORT_F3_ROUTEUR.md` ; branche `ui/studio-chat` : `docs/missions/RAPPORT_UI_STUDIO_CHAT.md`.
- Constats de l'essai du 05/12 : `/root/workspace/essai-anthropic-20261205/CONSTATS_ESSAI_20261205.md`.
- Base de test des suites : `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url)`, depuis `backend/`,
  avec l'interpréteur `/root/workspace/digital-humans-production/backend/venv/bin/python3` et `env -u GITHUB_TOKEN`.
- Mesurer la référence (suite complète, `node --test`, `tsc`, `eslint`) **avant** de toucher au code (règle 4).

## 1. Décisions de Sam (05/12 au soir et 06/12), qui font foi

Citées mot pour mot quand c'est utile :

1. **Le chat est toujours enregistré.** « il faut impacter les éventuels changements demandés dans le chat dans le SDS
   et justifier de l'augmentation du coût en tokens. » Puis : « on avait créé des change requests, il suffit de les
   intégrer et de les faire valider dans la conversation. »
2. **Un nouvel essai sur un lot de WBS illisible** : oui (« surtout s'il est en local »).
3. **Le WBS tourne en local, sur Bolt**, découpé par lots : « je préfère lent et bien qu'il manque la moitié des
   tâches ». Plus tard, éventuellement un serveur RTX : la configuration doit permettre de changer le modèle du WBS
   sans toucher au code.
4. **Jordan et Lucas : limite de sortie de 16 000 à 32 000.**
5. **Elena (QA, mode spec)** : « à découper, et à fiabiliser ».
6. **Écarts de couverture** : « ça arrive, il faut juste éviter de les noyer dans une tonne de faux positifs ».
7. **Olivia sur Bolt** : Emma n'est pas dans le Free, mais Olivia l'est, sur Bolt. Le rendu d'Olivia sur Bolt mesuré par
   F3 n'est pas au niveau (titres en anglais, 47 UC au lieu de 57, procédures au lieu de cas d'usage métier).
8. **Numéros de version des modèles** : la charte interdit de les afficher (on écrit « Opus », « Sonnet »). Sam demande si
   le routeur peut gérer ça et se mettre à jour.
9. **Appel déjà parti au moment d'un arrêt** (F5 §3) : on le laisse facturé ; remboursement au cas par cas.

## 2. Objectifs

### G0 — Intégrer l'interface en conversation

Fusionner `ui/studio-chat` (UI-S, `e74df6d`) dans `ui/interface-adaptative`. Résoudre les conflits sans perdre ni les
correctifs F1 à F5 ni les écrans UI-S. Appliquer la migration `030s_studio_complement_opus` à `dh_ui_db` (base de test
seulement), puis vérifier que la carte de consentement fonctionne pour de vrai. Suites complètes vertes après fusion.

### G1 — Chat tracé et demandes de changement validées dans le fil (décision 1)

- Tout tour de chat d'une exécution passe par le routeur avec son `execution_id`, est tracé dans `llm_interactions` et
  facturé à l'exécution, que l'interrupteur OpenUI soit actif ou non. Réécrire le test de contrat du lot B
  `test_interrupteur_coupe_rien_de_plus_dans_llm_interactions` (il exigeait l'inverse ; le dire dans le rapport).
- Relire d'abord l'existant : `app/models/change_request.py`, `app/api/routes/change_requests.py`, `sds_versions.py`,
  `hitl_routes.py`. Écrire dans le rapport ce que fait aujourd'hui une demande de changement, de sa création à son
  intégration dans le SDS.
- Quand le client demande un changement dans le chat, l'agent propose une demande de changement **dans le fil** (une
  carte, comme le consentement Opus) : ce qui change, l'impact, le coût estimé. Le client valide ou refuse dans la
  carte. Une demande validée suit le circuit existant jusqu'au SDS ; elle alimente aussi le registre de projet (F1.4).
- Pas de demande de changement créée sans validation du client.

### G2 — WBS sur Bolt, nouvel essai sur un lot illisible (décisions 2 et 3)

- Routage par tâche : `marcus/wbs` sur Bolt quel que soit le profil (cloud compris), par la configuration
  (`llm_routing.yaml`), sans code spécifique au modèle. Repli annoncé, jamais silencieux.
- Un lot au JSON illisible est redemandé **une fois**, avec la cause ; au second échec, arrêt nommé (`WbsIncompletError`).
- Preuve : rejeu des 10 lots de l'exécution 196 sur Bolt par le **code de production**, assemblé **et enregistré** dans
  une base jetable, puis `tools/controle_wbs.py` : complet. (F1 n'a jamais vu un WBS de 10 lots assemblé par le code.)

### G3 — Limites et experts (décisions 4 et 5)

- Jordan et Lucas : 32 000 jetons de sortie, à la même source que les autres limites si possible.
- Elena (mode spec) : découper la tâche (par section ou par lot de cas d'usage, au choix argumenté), avec contrôle de
  complétude par script et assemblage, comme le WBS. Fiabiliser : aucun délai dépassé sur Bolt avec l'entrée F1.2
  (315 K caractères), aucune troncature. Preuve : rejeu d'Elena sur Bolt, sections complètes vérifiées par
  `sections_expert.py`.

### G4 — Les vrais écarts visibles, les faux écarts à part (décision 6)

Dans le rapport de couverture et dans ce que le client voit : les écarts confirmés d'abord, en tête et peu nombreux ;
les écarts levés par citation regroupés à part, repliés, avec la citation. Rejouer sur 1217 et 1222 et montrer ce que le
client lit. Ne pas changer le calcul de F2 sans le dire.

### G5 — Olivia pour le Free (décision 7)

Mesurer, sans rien appliquer : Olivia sur Bolt avec une consigne de langue française et un prompt ajusté pour des cas
d'usage métier, sur les 14 appels de 196, évalués par `evaluer.py` de F3 (branche `f3/routeur-par-tache`,
`docs/missions/preuves-f3/essais/`) contre la référence Opus. Puis le même jeu sur Sonnet (environ 0,60 $). Rendre un
tableau comparatif et le coût par SDS du Free dans les deux cas. **La décision revient à Sam.**

### G6 — Défauts de l'interface relevés le 05/12 (décision 8)

- Retirer du fil le texte technique « Repli : la vue fixe existante de ce livrable ».
- Afficher la **famille** du modèle (« Opus », « Sonnet », « Modèle local »), jamais le numéro de version. La famille
  vient du routeur (une seule source), pas d'une table dans le front.
- Libellés des rôles des agents : une seule source, `agents_registry.yaml`, en français et en anglais (relevé :
  « Business Analyste », « Ingénieure QA », « Analyste recherche »).
- Routeur : au démarrage, lister les modèles disponibles (API Anthropic et modèle local servi) et **alerter** l'admin
  si une version plus récente que celle configurée existe. **Pas de bascule automatique** : un changement de modèle
  change la qualité et le prix (F3 a trouvé la table de prix encore aux tarifs 4.x) ; la bascule reste une décision de
  Sam, appliquée par la configuration. Corriger au passage la table `pricing` aux tarifs actuels (vérifiés en ligne,
  source citée dans le rapport).

### G7 — Défauts de mesure restants (F3 §6)

- `prompt[:100000]` dans `llm_logger.py` : garder le prompt complet, ou une empreinte et un fichier rejouable.
- Replis silencieux latents vers `gpt-4o-mini` dans cinq rôles (F3 §6, point 5) : les retirer (échec franc).

### G8 — Prêt pour le test complet

- Studio de test (`dh-ui-*`) redémarré sur le code final par `env.sh redemarrer`, profil `cloud` pour les agents et
  Bolt pour le WBS (G2), chat OpenUI actif. Vérifier `/health`, la connexion du compte de Sam (user 2), et qu'un projet
  peut être créé.
- Écrire dans le rapport la procédure du test complet pour Sam (création du projet, ce qu'il doit voir à chaque acte,
  consentement Opus, WBS sur Bolt, durée et coût attendus).
- **Ne lance pas le test complet toi-même** et ne lance aucun BUILD : Sam le lance.

## 3. Interdits

- Ne pousse rien. Ne touche ni à `/root/workspace/digital-humans-production`, ni à `digital_humans_db`, ni aux unités
  `digital-humans-*`, ni au coffre (`/root/workspace/coffre-sf/coffre`, lecture seule), ni à l'org Salesforce.
- Ne redémarre pas `cockpit.service` (port 8097).
- Aucune écriture Salesforce. Aucune publication externe (Telegram compris).
- Commits atomiques en français : le défaut, la cause, le correctif, la preuve exécutée.

## 4. Rapport

Sections obligatoires : fait (avec preuve exécutée), non confirmé, ouvert, non fait et pourquoi, décisions prises seul,
erreurs commises, coût Anthropic, état de l'environnement, et la procédure du test complet (G8).
