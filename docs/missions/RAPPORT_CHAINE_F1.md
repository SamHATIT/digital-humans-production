# Rapport — Mission F1 : la chaîne ne perd plus rien

Session autonome du 05/12/2026, branche `ui/interface-adaptative`. Rien n'est poussé ni déployé.
Fiche : `docs/missions/CHAINE_F1_AUCUNE_PERTE.md`. Preuves : `docs/missions/preuves-f1/`.

Je n'ai touché ni à `/root/workspace/digital-humans-production`, ni à `digital_humans_db`, ni aux unités
`digital-humans-*`, ni à `/root/workspace/wt-routeur`. `dh_ui_db` n'a été lue qu'en lecture seule
(`set_session(readonly=True)`). Je n'ai fait aucune écriture Salesforce.

Le venv de `digital-humans-production` a servi d'interpréteur, sans écriture. Les rejeux tournent chacun sur une base de test
jetable, créée puis détruite par `rejeu_f1.py`.

Légende : **exécuté** = commande lancée et sortie constatée ; **lu** = lu, non exécuté.

---

## 1. Fait (avec preuve exécutée)

| Objectif | Commit(s) | Preuve exécutée |
|---|---|---|
| F1.8 Connexion | `be3efb0` | `node --test tests/authRedirect.test.ts` : rouge (module absent), puis 5/5. Playwright : avant, 1 rechargement et aucun message ; après, 0 rechargement et le message s'affiche (`f18_playwright.txt`, `f18_login_401.png`). Contrôle négatif : un jeton invalide sur `/projects` renvoie toujours vers `/login`. |
| F1.7(c) Visionneuse | `d2c7891` | 2 tests de source, rouges puis verts. Playwright sur le vrai SDS de l'exécution 189 : avant, 0 SVG Mermaid ; après, 4/4 SVG, `print()` est appelé, et `localStorage`, `cookie` et `parent.localStorage` sont refusés (`SecurityError`, `window.origin = 'null'`). Preuves : `f17c_playwright.txt`, `f17c_visionneuse_ex189.png`. |
| F1.6 Comptage | `7949931` | Écart de l'appel 2370 expliqué avant correction : 205 181 + 64 000 = 269 181, soit le total stocké comme sortie (`f16_ecart_2370.txt`). 16 sites fautifs. `test_f1_6_comptage_jetons.py` : rouge, puis 8/8. Le routeur refuse tout appel d'une exécution qui n'a pas son `execution_id` (`ExecutionNonRattacheeError`). |
| F1.1 Troncature | `87fc485`, `464a4f4`, `feaf73a` | `test_f1_1_troncature.py` : rouge, puis 14/14. `test_f1_1a_wbs_decoupe.py` : rouge, puis 13/13. Contrôle par script du WBS 1225 d'avant : flows 6/21, Apex 6/15, modèles de prompt 0/3, LWC 0/3, Agentforce 0/13 (`f11a_controle_wbs_1225_avant.txt`). Sur 196, le WBS par lots en fait 10 lots (`f11a_lots_exec196.txt`). Rejeu : §1 bis. |
| F1.2 Entrées | `cae4545` | `test_f1_2` : 14/14. Les 6 tests côté agents sont rouges sur le code d'avant (worktree temporaire de HEAD). Mesure sur 196 (`f12_tailles_entrees_196.md`) : chaque expert recevait auparavant 25 000 caractères sur 635 678, sans aucun flow. Ce qu'ils reçoivent désormais : QA 315 474, données 204 370, formation 159 053, déploiement 116 247 caractères, chacun selon une règle écrite par sujet ; ce qui est omis est déclaré. |
| F1.3 Version en vigueur | `e6b4cb5` | `test_f1_3` : 8/8. Le SDS reconstruit sur 196 contient les 11 objets, les 26 relations et `Case_Closed_Requires_Resolution`, ainsi que le WBS en section 13. La cartographie des lectures directes est dans `cartographie_f1.md`. |
| F1.4 Registre de projet | `3a56431` | `test_f1_4` : 11/11. Sur les données réelles, AD-06 est la seule fusion de 1217, et les réintroductions de 1222 sont déclarées. Contrôle négatif : le texte d'AD-06 recopié dans une révision est détecté, puis tracé (`reintroduction_non_declaree` et alerte admin). |
| F1.5 Chat ancré | `b633e3e`, `4484e28` | `test_f1_5` : 19/19. F1.5 + lot B + B2 : 74 passed. Le test « rapport de couverture » échoue sur HEAD avant `4484e28` (worktree temporaire, `1 failed`). Rejeu sur Bolt : §1 bis. |
| F1.7(a)(b) Exports | `5b23686` | `test_f1_7ab_exports.py` : 8/8 ; il échoue si le texte du .docx contient `<!DOCTYPE` ou `<style`. Contrôle négatif : l'ancien exporteur y met bien `<!DOCTYPE`. Le .docx compte 507 paragraphes, 211 tableaux, 4 images et 0 balise ; l'ancien contenait 269 `<div`. Le PDF fait 130 pages A4. Captures : `f17a_docx_page1.png`, `f17b_pdf_p29_erd.png`, `f17b_pdf_p75_validation.png`, `f17b_pdf_p129_wbs.png`. Route `GET /api/pm-orchestrator/execute/{id}/sds-pdf`. |

**Suite complète (exécutée, HEAD `feaf73a`)** : `1618 passed, 29 skipped, 7 xfailed`, code 0
(`pytest_suite_complete_apres.txt`). Référence mesurée au début de la mission (`d97ba1d`) : `1 failed, 1512 passed,
29 skipped, 7 xfailed` (`pytest_reference_d97ba1d.txt`).
- Écart : 1513 tests exécutés en référence (1512 passés + 1 échec) contre 1618 aujourd'hui, soit +105. J'en explique
  104 : 102 tests `test_f1_*` (collectés) et 2 tests F1.7(c) dans `test_vague1_a_sec10_html_livrables.py`. Le 105ᵉ
  n'est pas identifié.
- L'échec de référence, `test_vague1_b_bill01_reservation_atomique.py::test_n_debits_simultanes_pour_un_solde_de_n_moins_un`,
  passe dans les trois passages faits depuis (deux suites complètes et un ciblé). Aucun commit F1 ne touche aux crédits.
  Je n'ai pas cherché la cause de l'échec de référence ; c'est probablement un test sensible à la concurrence, mais ce
  n'est pas établi.

### 1 bis. Rejeux sur les entrées réelles de 196

Harnais : `preuves-f1/rejeu_f1.py`.
- Il crée une base jetable et y charge le jeu versionné de 196, extrait en lecture seule de `dh_ui_db`.
- Il copie `model_pricing` en lecture seule.
- Il rejoue les étapes avec le vrai code des agents et de l'orchestrateur.
- Il calcule le coût depuis `llm_interactions`, avec les tarifs du dépôt.
- Il détruit la base à la fin.

**Chat d'Emma, Bolt (exécuté)**, question « pas de souci majeur ? » sur la vraie route du chat :
- avant `4484e28`, elle inventait « 6 exigences sur 28 non couvertes » (`f15_chat_emma_bolt_avant_couverture.txt`) ;
- après, elle cite le rapport réel : 74,8 %, `NEEDS_REVISION`, `programmatic_only`, automation 0,0 %, data_model 48,9 %, 29 manques, GAP-001 `DH_SLA_Milestone_Violation_Action`. Valeurs vérifiées dans le livrable 1223 (`f15_chat_emma_bolt_apres_couverture.txt`).
- À « Combien de tâches compte le WBS ? », elle répond « je n'ai pas cette information », aux deux passages.
- Défaut restant, constaté : elle appelle « SDS (deliverable 1222) » la conception révisée.

**Chat d'Emma, Sonnet (exécuté, profil `cloud`).** Les deux tours ont été servis par `claude-sonnet-5-5` ; le repli
depuis Opus est dit au client (`avis_repli`).
- À « pas de souci majeur ? », elle répond : 74,8 %, `NEEDS_REVISION`, 29 manques, GAP-001 à GAP-006, GAP-011. Elle
  déclare la coupe du contexte : « Je n'en vois que 17 dans le rapport tronqué, je ne peux pas décrire les 12 autres. »
- À la question sur le WBS : « je n'ai pas le nombre de tâches ».
- Preuves : `f15_chat_emma_sonnet_apres_couverture.txt`, `f15_chat_emma_sonnet_reponse1.json`.

**WBS, Bolt, 10 lots (exécuté ; `rejeu_bolt/journal.txt`, `rejeu_bolt/llm_interactions.json`).**
- Les 10 appels ont tous répondu, sans troncature, avec au plus 23 108 jetons de sortie par lot, et tous sont rattachés
  à l'exécution 196.
- Le code de production a **refusé d'assembler** : « lot 2 illisible (JSON non analysable) ». Bolt a oublié une
  accolade fermante (ligne 233, `rejeu_bolt/lot2_reponse_brute.txt`). C'est l'issue (c) voulue, sans repli.
- **Mesure annexe, hors code de production** : en ajoutant l'accolade à la main dans une copie, puis en lançant
  `assembler()` et `tools/controle_wbs.py`, on obtient **168 tâches, COMPLET**. Flows 21/21, Apex 15/15, modèles de
  prompt 3/3, LWC 3/3, Agentforce 13/13 (`rejeu_bolt/controle_wbs_bolt_lot2_repare.txt`). Le WBS 1225 de l'exécution
  d'origine en couvrait 15 sur 55, avec 23 tâches.

**WBS, Sonnet, lots Agentforce 7 et 8 (exécuté ; `rejeu_sonnet/`).** 2 appels, 35 tâches, aucun manque sur les 16
éléments de ces lots (3 modèles de prompt, 13 métadonnées Agentforce), 0 troncature. Sorties de 27 327 et 20 144
jetons.

**Experts.** Le contrôle des sections analyse le JSON contenu dans le markdown (`sections_expert.py`) ; je l'ai écrit
après avoir vu que la vérification « sections vides » du harnais ne regardait que la clé `raw_markdown` (§6).
- Avant, sur les livrables d'origine de 196 (`sections_experts_avant_apres.txt`) : Jordan 1229 a un JSON **coupé, non
  analysable** ; Lucas 1227 a un **`parse_error`**.
- Jordan sur Sonnet : JSON complet, 13 sections, 30 éléments d'inventaire, 50 933 jetons de sortie (limite 64 000).
  Une seule valeur à 0 : `phase: 0`, un numéro de phase. Il déclare ce qu'il n'a pas reçu dans `missing_inputs` (7
  entrées). Il déploie `Offer_Priority__mdt` et `Parametre_SLA__mdt` : la conception révisée 1222 les réintroduit à la
  demande du client (AD-06 révisée). C'est donc la bonne version en vigueur, pas une perte de mémoire.
- Sur Bolt (`rejeu_bolt/sections_experts_bolt.txt`) :
  - Jordan : 8 sections, une liste vide (`metadata_inventory[25].components`) ;
  - Aisha : 9 sections, 6 `estimated_records: '0'` sur des objets nouveaux ;
  - Lucas : 9 sections, aucune valeur vide.
- **Elena (QA) sur Bolt : livrable vide déclaré réussi.** 0 jeton, 600,7 s. Le délai du fournisseur local (600 s) a été
  dépassé et le routeur a rendu `success=False`, mais l'agent a ignoré ce drapeau. Défaut corrigé dans ce lot (§1 ter).

**SDS (exécuté, Bolt).**
- `build_sds(196)` reconstruit 664 497 caractères ; le .docx et le PDF sont écrits.
- Le WBS de Bolt n'a pas été enregistré (refus d'assembler) : le SDS rejoué porte donc le WBS 1225 d'origine, que le
  contrôle juge INCOMPLET (`rejeu_bolt/controle_wbs_en_vigueur.txt`). C'est attendu, et dit.
- Le SDS sur la conception révisée est prouvé par `test_f1_3` (11 objets, 26 relations, `Case_Closed_Requires_Resolution`).

### 1 ter. Défaut trouvé au rejeu, corrigé : un appel LLM en échec devenait un livrable vide « réussi »

- **Constat** : au rejeu Bolt, Elena a rendu `{"success": true, "content": {"raw_markdown": ""}}`.
- **Cause (grep exécuté)** : les 11 agents lisent `response["content"]` sans tester le `success` de l'appel. Seul
  Jordan avait une garde contre la réponse vide (FIX-EMPTY-001), et elle perdait la cause.
- **Correctif** : `llm_service.exiger_reponse` lève `AppelLLMEchoue` avec la cause du routeur, et il est appelé après
  chacun des 17 appels LLM des agents. Jordan garde un nouvel essai pour la réponse vide, pas pour l'échec.
  L'orchestrateur trace alors l'expert en échec (`expert_failed`, non fatal par choix produit PROD-07) au lieu
  d'enregistrer un livrable vide.
- **Preuve** : `test_f1_1b_appel_llm_en_echec.py`, 7 tests rouges sur HEAD (`f11b_tests_rouges_sur_head.txt`) puis
  7/7. Contrôle négatif : une réponse valide passe. Une garde structurelle vérifie qu'aucun appel LLM d'agent n'est
  sans contrôle.
- **Non touché** : le chat du studio et `generate_llm_response` lui-même. Le chat lit la réponse en échec pour lever
  les alertes fournisseur ; c'est un choix antérieur, commenté dans le code.


---

## 2. Non confirmé

1. **WBS complet produit par le code de production, de bout en bout.** Sur Bolt, le code refuse d'assembler (lot 2 mal
   formé). La complétude n'est mesurée qu'en annexe, après réparation à la main d'une accolade. Sur Sonnet, seuls 2 lots
   sur 10 ont été joués, par budget. Je n'ai donc vu nulle part un WBS de 10 lots assemblé par le code puis enregistré.
2. **Expert QA (Elena) sur un vrai modèle.** Sur Bolt, le délai de 600 s est dépassé (entrée de 315 K caractères) ; je ne
   l'ai pas joué sur Sonnet, par budget. Sa sortie réelle avec l'entrée F1.2 n'est pas observée.
3. **Experts Aisha et Lucas sur Sonnet** : non joués, par budget. Sur Bolt, ils produisent des sections complètes.
4. **Comportement de BUILD après `exiger_reponse`** : seule la suite de tests le vérifie. Il n'y a pas d'E2E BUILD,
   comme pour toute la branche.
5. **Services dh-ui** : non redémarrés, donc aucun des correctifs F1 n'a tourné dans l'instance de test ; seulement
   dans les tests et le harnais de rejeu.

---

## 3. Ouvert

1. **Services dh-ui non redémarrés.** Ils tournent sans `--reload`, avec le code de 18:08 ; aucun des commits F1 n'est
   donc actif dans l'instance de test. Je n'ai pas eu de consigne pour les redémarrer, et l'environnement devait
   rester dans l'état trouvé.
2. **Plafonds de sortie du YAML.** Le seul appelant de `get_max_tokens_for_agent` (section `max_tokens` de
   `llm_routing.yaml`) est `consentement_opus_service.py:152` (grep exécuté). Les agents passent leurs propres valeurs.
   F1.1 rend une troncature visible et bloquante, mais n'unifie pas la source de ces limites.
3. **`_generate_word_sds` n'existe pas.** `grep "def _generate_word_sds"` ne trouve rien. Il est pourtant appelé à
   `pm_orchestrator_service_v2.py:3432`, dans la régénération ciblée, sous un `except Exception` qui retombe sur
   `_generate_markdown_sds`. C'est un repli silencieux au sens de la règle 6. Je l'ai lu sans l'exécuter, et je ne l'ai pas corrigé : la
   régénération ciblée n'est pas dans le périmètre F1.
4. **Bouton PDF dans l'interface** : la route serveur existe, mais aucun bouton du studio ne l'appelle encore.
5. **Capture du .docx** : LibreOffice est absent du serveur. La capture montre le .docx relu par pandoc puis affiché
   par Chrome ; ce n'est pas un rendu Word.
6. **« — — SCÈNE »** : double tiret préexistant dans le gabarit du SDS, non corrigé (hors F1).
7. **Bloc « PROJECT CONTEXT » vide** dans le prompt du rédacteur SDS (lu dans les prompts tracés), non traité.
8. **Expert QA sur Bolt** : l'appel a dépassé le délai de 600 s du fournisseur local. L'entrée QA (≈ 90 K jetons) et
   une sortie de 64 K excèdent de toute façon les 131 072 jetons de Bolt. Bolt n'est donc pas un banc possible pour la QA
   avec l'entrée F1.2. Sur Anthropic (200 K), il n'y a pas de dépassement.
9. **Commits d'autres sessions** sur la même branche pendant la mission (`ab4d03f` F5, `6760703` et `8bec4cc` F4,
   `f717559`). Je n'y ai pas touché.
10. **Le chat d'une exécution n'est ni tracé ni rattaché quand l'interrupteur OpenUI est coupé** (constaté au rejeu :
    0 ligne dans `llm_interactions`, et `avis_repli` dit « aucune exécution »). F1.6 dit qu'« un appel sans exécution qui
    concerne une exécution est une erreur ». Or le lot B a un test de contrat explicite,
    `test_interrupteur_coupe_rien_de_plus_dans_llm_interactions`, qui exige l'inverse. Passer l'`execution_id` au
    routeur changerait aussi le consentement Opus dans le chat. Je n'ai pas tranché : décision à prendre par Sam.
11. **JSON mal formé par un modèle** : le WBS échoue (issue c) au lieu de redemander le lot. Un seul nouvel essai
    sur un lot illisible serait une issue (b) contrôlable. Je ne l'ai pas ajouté sans décision, parce qu'il double le
    coût d'un lot fautif.
12. **Revue BUILD d'Elena (`generate_test`)** : un appel en échec donnait auparavant un verdict FAIL, qui relançait la
    génération du code ; il lève désormais une erreur. Une panne de fournisseur n'est plus prise pour un défaut de code,
    mais le chemin BUILD n'est couvert que par les tests.

---

## 4. Non fait, et pourquoi

1. **Passage réel complet sur Sonnet (10 lots + 4 experts + SDS).** Une estimation à partir des appels mesurés (≈ 0,39 $
   par lot de WBS, 0,93 $ pour Jordan) le chiffre à plus de 5 $, au-delà du budget de 3 $. J'ai choisi 2 lots
   Agentforce (les catégories à 0/13 et 0/3 dans le WBS d'origine) et l'expert déploiement (coupé à 16 000 jetons dans
   l'exécution d'origine).
2. **Nouveau rejeu de l'expert QA sur Bolt après le correctif** : il échouerait désormais de façon explicite, et les
   tests unitaires le prouvent déjà. Je n'ai pas engagé dix minutes de GPU pour constater l'erreur.
3. **Bouton PDF dans le studio** (voir Ouvert, 4) et **redémarrage des services** : hors consigne.
4. **Traçage des tours de chat dans `llm_interactions` quand l'interrupteur est coupé** (voir Ouvert, 10) : cela
   contredit un test de contrat du lot B ; c'est à arbitrer.

---

## 5. Décisions prises seul

1. **Issues de F1.1** : (c) arrêt, avec message et alerte admin, pour toute troncature. (a) découpage prévu pour le WBS (lots d'au
   plus 12 éléments par groupe de la conception ; un seul appel de complément, puis `WbsIncompletError`) et pour le
   rédacteur SDS (lots de 20 UC au lieu de 50). Je n'ai pas retenu (b), la continuation : l'assemblage d'un JSON coupé
   n'est pas contrôlable proprement.
2. **Orchestrateur sans WBS** : `_exiger_wbs` lève `WbsNonProduitError`. Une exécution sans WBS échoue au lieu de
   continuer.
3. **Limite des experts : 350 000 caractères** (`LIMITE_EXPERT`). Avec 200 000, la QA (315 K) aurait encore été coupée.
   Conséquence : environ 90 K jetons d'entrée pour la QA, contre 15 K auparavant, soit environ +0,22 $ par exécution sur Sonnet.
4. **Registre de projet sous forme de vue reconstruite** depuis les livrables et les traces, sans nouvelle table : pas de
   migration, et l'écriture se fait par les seuls événements déjà tracés.
5. **Retours client exclus du bloc injecté aux agents** (contrat A3, qui les transmet déjà ailleurs) et inclus dans le
   chat.
6. **Réintroduction non déclarée tracée et signalée, non bloquante.** Une fusion déclarée peut légitimement être
   défaite : le bloquer arrêterait une révision juste.
7. **Ancrage du chat actif même quand l'interrupteur OpenUI est coupé** : l'état réel et la consigne « je ne sais pas »
   ne dépendent pas de l'interface.
8. **Adaptation délibérée de 6 tests de contrat** des lots B et B2 (`_sans_ancrage_f15`). Ils comparaient le prompt
   système à l'octet ; ils comparent désormais la partie hors ancrage.
9. **Rapport de couverture dans le contexte du chat** d'Emma, de Sophie et de Marcus, borné à 3 000 caractères. Ajouté
   après le rejeu sur Bolt.
10. **Harnais `--lots` / `--experts`** pour le passage réel limité : seuls les lots Agentforce 7 et 8 et l'expert déploiement passent sur
    Sonnet, afin de tenir le budget.
11. **PDF par Chrome sans interface, .docx par pandoc** : `ExportImpossible` si l'outil manque (règle 6), jamais de repli
    vers l'ancien exporteur.
12. **Garde `exiger_reponse` côté agents, pas dans `generate_llm_response`** : le chat du studio a besoin de recevoir la
    réponse en échec pour ses alertes fournisseur. Jordan garde un nouvel essai pour une réponse vide, pas pour un échec,
    puisqu'un délai de 600 s dépassé ne se rejoue pas.
13. **Pas de nouvel essai sur un lot de WBS illisible** (voir Ouvert, 11).

---

## 6. Erreurs commises

- `f11a_lots_exec196.txt`, commité dans `464a4f4`, ne contenait qu'une trace `ModuleNotFoundError` : le script avait été lancé hors
  de `backend/`. Je ne l'ai vu qu'en relisant les preuves pour ce rapport. Il est régénéré dans `2af4227`.
- Mon résumé intermédiaire donnait comme échec de référence `test_vague1_c_prod04…`. Le journal de référence
  (`pytest_reference_d97ba1d.txt`) dit `test_vague1_b_bill01_reservation_atomique.py::test_n_debits_simultanes_pour_un_solde_de_n_moins_un`.
- `assembler` (WBS) modifiait les tâches reçues en place ; je l'ai vu au test et corrigé avant le commit.
- `LIMITE_EXPERT` était d'abord fixée à 200 K, sans mesurer la QA ; corrigée à 350 K après mesure.
- F1.4 : la première version répétait les retours client dans le bloc des agents et cassait 5 tests A3. Je les en ai retirés.
- F1.7 : le caractère « · » du titre cassait l'en-tête `Content-Disposition` (latin-1). Corrigé en RFC 5987.
- La vérification « sections vides » du harnais de rejeu ne regardait que les clés de premier niveau du contenu
  (`raw_markdown`). Elle aurait laissé passer une section à 0 dans le JSON (règle 2). Je l'ai remplacée, pour la preuve,
  par `sections_expert.py`, qui analyse le JSON.
- Les `.log` sont ignorés par git : le journal de la suite de référence, cité en preuve, n'avait jamais été commité.
  Il est renommé en `.txt` (`5d2fb11`).
- La docstring de `rejeu_f1.py` affirmait que `dh_ui_db` n'était jamais ouverte, alors qu'elle l'est, en lecture seule,
  pour `model_pricing`. Corrigée.
- Rejeu : cinq faux départs du harnais avant le premier appel utile (`.env` lu depuis le répertoire courant, propriétaire
  des crédits absent, base de test inexistante, `model_pricing` absent, solde de crédits absent). Aucun n'a coûté
  d'appel Anthropic.

---

## 7. Coût Anthropic

Budget de la fiche : 3 $, réservé au passage réel. Tarifs du dépôt pour Sonnet : 3 $ / 15 $ par million de jetons.

| Poste | Appels | Jetons entrée / sortie | Coût | Source |
|---|---|---|---|---|
| Sonde de routage (profil `cloud`, Marcus → `claude-sonnet-5-5`) | 1 | — | 0,0026 $ | mesurée en début de passage |
| WBS lots 7 et 8 (Sonnet) | 2 | 22 436 / 47 471 | 0,7794 $ | `llm_interactions` de la base jetable |
| Expert Jordan (Sonnet) | 1 | 55 241 / 50 933 | 0,9297 $ | idem (total 1,7091 $, recalculé à la main) |
| Chat d'Emma (Sonnet, 2 tours) | 2 | non mesuré | **≤ 0,11 $ (borne)** | non tracé dans `llm_interactions` (Ouvert, 10) |
| **Total** | 6 | | **≤ 1,82 $** | |

La borne du chat est **estimée, pas mesurée**. Le contexte injecté mesure 14 164 caractères (mesure exécutée sur le jeu
de 196). Avec le prompt du profil et l'historique, cela fait au plus 10 000 jetons d'entrée par tour, plus au plus
1 500 jetons de sortie par tour (`max_tokens` de la route) : 2 × (10 000 × 3 + 1 500 × 15) / 10⁶ ≈ 0,105 $. Les
crédits de la base jetable, qui portaient la mesure exacte, ont été détruits avec elle.

Tous les autres appels (WBS sur Bolt en 10 lots, 4 experts, chat) sont passés sur Bolt, à 0 $.

---

## 8. État de l'environnement en fin de mission (exécuté)

- `sha256(dh-ui-env/env.sh)` = `f4cd116f05c9…` et `sha256(backend/.env)` = `d586ba6076a3…` : identiques aux valeurs
  relevées au début. Le profil `test_gpu_complet` est inchangé.
- `dh-ui-backend`, `dh-ui-frontend` et `dh-ui-worker` sont actifs depuis `2026-12-05 18:08:29 UTC`. Je ne les ai pas
  redémarrés.
- Aucune base `f1_rejeu_*` ne reste (`pg_database`). Les worktrees temporaires créés pour les tests rouges sont
  supprimés. `/tmp/wt-b` vient d'une autre session ; je n'y ai pas touché.
- Rien n'a été poussé. Je n'ai pas touché à `/root/workspace/wt-routeur`, à `digital-humans-production`, à
  `digital_humans_db` ni aux unités `digital-humans-*`.
