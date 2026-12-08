# Mission — correctifs Vauclerc, suite (B bis, E, alignement des tests)

Rédigée le 08/12/2026 à 7 h 50 (heure de Paris), après lecture du rapport de nuit par Claude et par Sam. Skill
obligatoire : `dh-discipline-de-preuve`. Même branche : `correctifs/vauclerc-20261207` (à partir de `83fc075`).
Rapport : **compléter** `docs/missions/RAPPORT_CORRECTIFS_VAUCLERC.md` (nouvelle section « Suite du 08/12 » en tête de
la synthèse, sans réécrire l'historique de la nuit). Budget Anthropic : **0 $**. Aucun SDS ni BUILD lancé.

## 0. Décisions de Sam (08/12, 7 h 47) — elles font foi

1. **Lot E** : attente de 15 min, relance, puis 15 min encore ; **la relance passe par le fil seul** (pas d'e-mail).
   Sam n'a pas tranché « statut d'exécution en attente du client » contre « pause de l'appel seulement » : prends
   l'option la plus légère qui reste **visible** (carte dans le fil + marque sur l'exécution lisible par l'interface),
   et motive le choix dans le rapport.
2. **WBS sur Sonnet : décision durable** (« sur Bolt c'est beaucoup trop lent »). Les 20 tests qui attendent encore
   `gpu_nemotron/nemotron` et un plafond de lot à 64 000 (`test_g2_routage_par_tache` ×18,
   `test_wbs_passes::test_plafond_de_sortie_lu_dans_la_config`,
   `test_fusion_atelier_studio::test_delai_de_transport_suit_le_routage_par_tache`) **suivent la nouvelle décision** :
   les mettre à jour pour qu'ils vérifient la config actuelle (Sonnet, 128 000) — ne pas les affaiblir (règle 2 :
   l'assertion doit toujours prouver quelque chose ; un test qui vérifiait « routé sur Bolt » doit vérifier « routé
   sur le fournisseur déclaré dans la config », avec un contrôle négatif).
3. **Lots d'Elena 3 par 3** : validé, rien à changer.
4. **Pas de marqueur d'invalidation manuelle** d'une conception : on passe par l'agent correspondant. Rien à faire,
   sinon s'assurer que le rapport ne le propose plus.

## 1. Constat de Claude sur Vauclerc réel (08/12, mesuré)

La nuit, les mesures du lot B ont été faites sur la doublure 196 (accès à `dh_ui_db` refusé). Claude a extrait le
contexte réel de 198 (lecture seule, sans secret) dans `/root/workspace/dh-ui-env/ctx198.json` (95 UC, 86 écarts,
356 tâches) et relancé `b_mesure_entrees.py` avec `/root/workspace/dh-ui-env/mesure_b_198.py`, avant (`f711501`) et
après (`41ef808`). Sortie : `/root/workspace/dh-ui-env/mesure_b_198.txt`. Lancement (depuis `backend/`) :
`ANTHROPIC_API_KEY=sk-ant-faux-hors-ligne DH_ENV_FILE=.env.test <venv>/python3 /root/workspace/dh-ui-env/mesure_b_198.py`
(la fausse clé ne sert qu'à laisser le routeur s'initialiser ; `_call_llm` est remplacé, aucun appel ne part).

- Jordan : complet après correctif (avant : 139 champs, 16 règles de validation manquants). 105 k → 79 k jetons.
- **Aisha : les 18 règles de validation manquent encore.** Chez Vauclerc, Marcus les range dans
  `architecture.automation_design.validation_rules` (0 sur les objets) ; l'extrait d'Aisha ne lit que celles des
  objets (`extraits_experts.py`, inventaire du modèle de données). Jordan, lui, les reçoit.
- **Lucas : les 362 critères d'acceptation manquent encore.** À 95 UC l'extrait dépasse la limite et passe en
  résumé déclaré (`[INPUT REDUCED — use_cases: all 95 use cases, one summary line each.]`, `_ligne_uc` ne garde que
  « N acceptance criteria »). C'est déclaré, mais c'est précisément ce que Lucas réclamait. À 57 UC (196), ils
  passaient : la doublure agrandie par duplication ne reproduisait pas la longueur réelle des critères.
- La ligne `volumes_utilisateurs` (« 2 agents + 1 responsable ») est propre à 196 : sans objet sur 198.

## 2. Objectif et ordre

1. **B bis — Aisha** : les règles de validation de `automation_design` (et toute autre place où la conception les
   range) entrent dans l'extrait d'Aisha comme dans celui de Jordan. Test rouge sur le contexte 198.
2. **B bis — Lucas** : tous les critères d'acceptation des 95 UC lui parviennent, **sans coupe et sans résumé qui les
   supprime**. Pistes à évaluer et choisir (motiver, mesurer en jetons sur 198) : retirer d'abord ce dont Lucas n'a
   pas besoin (sections d'architecture résumées plus fort, tâches des autres agents en simple décompte par phase) pour
   que les critères tiennent ; ou découper Lucas en lots d'UC comme Elena, avec assemblage ; ou une forme compacte des
   critères (une ligne par critère, identifiants conservés). Contrainte : l'entrée de Lucas reste **≤ 117 k jetons**
   (sa taille avant correctif sur 198) et idéalement bien en dessous. Preuve : `mesure_b_198.py` ne signale plus aucun
   manque pour Lucas et Aisha ; contrôle négatif conservé.
3. **Alignement des 20 tests** sur la décision WBS-Sonnet durable (§ 0.2), dans un commit à part.
4. **E — pause du consentement Opus**, selon le plan de la nuit (section « Lot E » du rapport) et les décisions du
   § 0.1 : attente 15 min (configurable), relance dans le fil, 15 min encore, puis Sonnet par défaut avec le motif
   « sans réponse du client » ; supplément proposé ≥ appel suivant estimé ; l'enveloppe d'agent, `complete_sync` et
   le job ARQ ne doivent pas tuer un appel en pause (les quatre délais du rapport). Tests avec horloge simulée ou
   délais réduits par variable d'environnement : réponse « supplément » → Opus servi ; « bascule » → Sonnet avec le
   motif du client ; pas de réponse → relance puis Sonnet avec le motif ; exécution annulée pendant la pause → sortie
   immédiate ; hors agent (route HTTP, chat) → comportement actuel, journalisé.
5. Suite complète à la fin : aucun nouvel échec ; les 20 tests du § 0.2 verts ; tout écart expliqué.

S'arrêter proprement si le temps manque, dans l'ordre ci-dessus : un lot fini et prouvé vaut mieux que deux entamés.

## 3. Interdits (inchangés)

Ne rien pousser. Ne toucher ni à `/root/workspace/wt-ui-adaptative`, ni à `/root/workspace/dh-atelier`, ni à
`/root/workspace/digital-humans-production`, ni aux bases en écriture (`dh_ui_db` lecture seule si l'accès est
donné ; sinon `ctx198.json` suffit), ni aux unités `dh-ui-*`, `dh-atelier-*`, `digital-humans-*`, `cockpit*`, nginx,
n8n. Aucun appel Anthropic, aucune écriture Salesforce, aucune exécution SDS/BUILD. Jamais de repli silencieux.
Commits en français : défaut, cause, correctif, preuve exécutée. Entrée au `CHANGELOG.md`.
