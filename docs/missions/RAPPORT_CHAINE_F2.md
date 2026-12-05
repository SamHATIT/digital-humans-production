# Rapport — Mission F2 : un calcul de couverture qui dit vrai

Session autonome du 05/12/2026, branche `ui/interface-adaptative`, partie de `dc1511a`. Rien n'est poussé ni déployé.
Fiche : `docs/missions/CHAINE_F2_COUVERTURE.md`. Preuves : `docs/missions/preuves-f2/`.

Je n'ai touché ni à `/root/workspace/digital-humans-production`, ni à `digital_humans_db`, ni aux unités
`digital-humans-*`, ni à `/root/workspace/wt-routeur`. `dh_ui_db` n'a été ouverte qu'en lecture seule, pour copier
`model_pricing` dans les bases jetables du rejeu. J'ai lu le coffre (`/root/workspace/coffre-sf/coffre`) sans y écrire.

Légende : **exécuté** = commande lancée et sortie constatée ; **lu** = lu, non exécuté.

---

## 1. Fait (avec preuve exécutée)

### Scores sur les conceptions de l'exécution 196

| Conception | Avant F2 (code `dc1511a`, remesuré) | F2, programme seul | F2, après citations vérifiées |
|---|---|---|---|
| 1217 (avant révision) | 73,0 %, 33 manques | **91,5 %**, 14 écarts | Sonnet : **95,2 %** (6 levés, 8 restants) · Bolt : 92,0 % (1 levé) |
| 1222 (après révision) | 74,8 %, 29 manques | **99,4 %**, 1 écart | sans objet : au-dessus de 95 %, le modèle n'est pas appelé |

Sources : `scores_avant_f2_code_dc1511a.txt` (code d'avant, mêmes entrées : 73,0 et 74,8, comme les livrables 1218
et 1223), `scores_f2_programme_1217_1222.txt`, `rejeu_sonnet/journal.txt`, `rejeu_bolt/journal.txt`.

Le recalcul à la main du 05/12 donnait 97 %. Sur 1222, le programme donne 99,4 %, c'est proche. Sur 1217, le
programme seul donne 91,5 %, **sous le seuil de 95 %**. Après les citations vérifiées sur Sonnet, il donne 95,2 %.
Je n'ai pas réglé le calcul pour atteindre un chiffre ; les 14 écarts sont relus un par un ci-dessous.

Aucune fusion AD-06 n'est comptée comme manque. Sur 1217, `Offer_Priority__mdt` et `Parametre_SLA__mdt` sont
couverts « par fusion » vers `Offer_SLA_Setting__mdt` (lecture du texte d'AD-06 ; 1217 ne porte pas encore de champ
`remplace`). Sur 1222, ils sont modélisés (AD-06 révisée). Test : `test_f24_fusion_ad06_vaut_correspondance`.

### Écarts restants, relus un par un

**1222 : un écart.**

| Écart | Verdict | Raison |
|---|---|---|
| `BotVersion` (UC-018-03, BR-018 MUST) | **faux** | Objet de plateforme implicite. La version de l'agent naît du déploiement de l'Agent Script (`AiAuthoringBundle`, présent) ; la conception ne le nomme pas, et le programme ne peut pas le savoir. Le modèle n'a pas été appelé (99,4 % ≥ 95). |

**1217 : 14 écarts du programme.**

| Écart (UC, exigence) | Sonnet | Verdict après relecture | Raison |
|---|---|---|---|
| E-001 `AiAuthoringBundle` (UC-018-0x, BR-018 MUST) | levé : « décrit en Agent Script (AiAuthoringBundle) » | faux écart, levée juste | Écrit dans `agentforce_design.agent.type`, sans élément structuré. |
| E-002 `EntitlementTemplate` (UC-009-02, BR-009) | reste ; ADD_METADATA | **vrai** | La conception prend un autre chemin (5 Entitlements de référence, AD-07) sans le dire face à ce besoin. 1222 le cite « non utilisé ». |
| E-003 `Asset` (UC-022-02, BR-022) | reste ; CITE_UNMODIFIED_STANDARD | **vrai** | UC-022-02 veut les « produits détenus ». Rien dans 1217 ne les lit. |
| E-004 `BotVersion` (UC-018-03) | reste | **faux** | Même raison que sur 1222. |
| E-005 `ContentDocument` (UC-003-0x) | levé : « Relie les pièces jointes (ContentDocument) à l'EmailMessage » | faux écart, levée juste | Utilisé, pas modélisé. |
| E-006 `ContentVersion` (UC-003-01) | levé : « Pièces jointes → ContentVersion liées à l'EmailMessage » | faux écart, levée juste | Même chose. |
| E-007 `Contract` (UC-022-02) | levé : « Aucun accès aux objets Order, Contract ou Opportunity en écriture » | **levée contestable** | La citation est vraie et nomme `Contract`, mais elle interdit l'écriture. UC-022-02 demande de *lire* les contrats actifs. Elle ne prouve pas la couverture. Voir §2. |
| E-008 `EmailServicesAddress` (UC-001-01) | reste | **faux** (mauvais nom côté Olivia) | Le besoin réel (Email-to-Case) est couvert. `EmailServicesAddress` sert aux services e-mail Apex, pas à l'adresse de routage Email-to-Case. |
| E-009 `KnowledgeArticle` (UC-013-01, UC-027-01) | reste | **faux** | Article maître implicite de `Knowledge__kav`, qui est modélisé. |
| E-010 `KnowledgeArticleVersion` (UC-027-01, BR-027 SHOULD → medium) | reste | **faux** | Même chose (`KnowledgeArticleVersionId` est cité dans une relation, sous une clé que le programme ne lit pas). |
| E-011 `LeadHistory` (UC-028-01) | reste | **vrai** | Aucun suivi d'historique sur Lead dans 1217 (AD-10 : aucun champ Lead modifié). |
| E-012 `MessagingSession` (UC-017/018/019) | levé : « et non par MessagingSession » | faux écart, levée juste | Exclusion délibérée (AD-09), ce que le prompt admet comme couverture. |
| E-013 `Order` (UC-017-01) | levé : même citation que E-007 | levée défendable | UC-017-01 interdit les engagements sur les commandes. L'interdiction d'écrire sur `Order` y répond. |
| E-014 `Product2` (UC-022-02) | reste | **vrai** | Même raison que `Asset`. |

Bilan sur 1217 : sur les 14 écarts, 4 sont vrais (EntitlementTemplate, Asset, Product2, LeadHistory). Les 10 autres
sont faux. Sonnet en a levé 6 avec une citation vérifiée : 5 levées justes ou défendables, 1 contestable (`Contract`).
Il en reste 4 faux non levés : BotVersion, EmailServicesAddress, KnowledgeArticle, KnowledgeArticleVersion.
Avant F2, le rapport 1218 comptait 33 manques, dont les métadonnées Agentforce, les Flows, `Validation Rule`, `Apex`
et les deux `__mdt` fusionnés.

### Par objectif

| Objectif | Commit | Preuve exécutée |
|---|---|---|
| F2.1 Référentiel | `bec1cb8` | `tools/construire_referentiel_sf.py` lit le coffre en lecture seule. Il en tire 1 703 objets (titres des fiches `object-reference--object-*`), 984 types de métadonnées (702 fiches `api-metadata--metadata-*` et 836 lignes cochées du rapport de couverture) et 5 familles d'objets associés (History, Share, Feed, ChangeEvent, OwnerSharingRule). Aucune collision de casse. Le fichier `backend/app/data/referentiel_sf.json` est versionné et porte la version du coffre (Winter '27, SHA-256 des 2 752 fiches lues). `--verifier` → « référentiel à jour ». Complément par l'org : `charger(objets_org=…)`, alimenté par les objets relevés à l'analyse de l'existant (`system_salesforce_metadata`). |
| F2.2 Inventaire | `24f96a1` | Le type est déduit de la section : 41 sections couvertes, plus tout `metadata_type` explicite et les enfants d'objet (règles de validation, types d'enregistrement, champs). Les objets standard cités sans modification sont listés à part. Fusions : champ `remplace` (ajouté aux prompts `design` et `patch` de Marcus) ; à défaut, lecture du texte des décisions (registre F1.4). Un `remplace` illisible est une erreur signalée. Tests `test_f22_*`. |
| F2.3 Besoins typés | `24f96a1` | `sf_needs` (`{"type": <type officiel>, "name": …}`) est ajouté aux modes `generate` et `generate_batch` d'Olivia. Pour les cas d'usage d'avant F2 (ceux de 196), le type est déduit de `sf_objects` et `sf_automation`, et l'origine est déclarée (`deduit`). Tests `test_f23_*`. |
| F2.4 Comparaison | `24f96a1` | La comparaison se fait type à type et nom à nom. Une fusion vaut correspondance. Un nom absent du référentiel est une erreur signalée (`erreurs_referentiel`), jamais un manque. Même entrée → même score (`test_f24_meme_entree_meme_score`). Contrôle négatif : 1222 sans `DH_Draft_Reply`, avec un besoin typé qui le demande, fait apparaître l'écart `GenAiPromptTemplate DH_Draft_Reply`, high, MUST. Cela se vérifie dans le test et dans le rejeu (`rejeu_bolt/journal.txt` : 98,5 % avec, 97,6 % sans). |
| F2.5 Citations | `24f96a1` | Emma fait un seul appel sous 95 %. Pour chaque écart, elle donne une citation ou une instruction. Un script vérifie chaque citation : elle doit figurer telle quelle dans la conception et nommer l'élément. Un identifiant inconnu est refusé. La gravité est fixée par la priorité de l'exigence d'origine (MUST → high). `AiAuthoringBundle`, BR-018, est désormais high ; le constat le donnait « low ». Au rejeu Bolt, la citation « descrit en Agent Script » (pour « décrit ») a été **refusée**. Tests `test_f25_*`. |

**Tests rouges d'abord (exécuté)** : sur `dc1511a`, `test_f2_couverture.py` → 13 échecs et 10 erreurs
(`preuves-f2/tests_rouges_avant_f2.txt`), puis 26/26.

**Suite complète** : voir §1 bis.

### 1 bis. Suite complète

Commande, exécutée : `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) python -m pytest tests/ -q`
(interpréteur `/root/workspace/digital-humans-production/backend/venv/bin/python3`).

| Arbre | Échecs | Passés | Ignorés | xfail | Fichier |
|---|---|---|---|---|---|
| Référence `dc1511a`, extraite dans `/tmp/f2-ref` | 2 | 1 588 | 57 | 7 | `preuves-f2/pytest_reference_dc1511a.txt` |
| F2 (`24f96a1` + rapport) | **1** | **1 643** | 29 | 7 | `preuves-f2/pytest_suite_complete_apres.txt` |

Total collecté : 1 654 puis 1 680. Les 26 de plus sont les tests F2 (`test_f2_couverture.py`).

**Les deux échecs de la référence** (`test_f1_5…interrupteur_active_meme_ancrage[sophie|marcus]`) sont un artefact
de l'extraction. `/tmp/f2-ref` n'a pas `frontend/node_modules`, donc pas de validateur OpenUI. Prouvé en
exécutant : avec un lien symbolique vers `node_modules`, les 3 tests passent. Le lien a été retiré ensuite.

**L'échec restant de la suite F2** est
`test_vague2_b_ops01_sonde_rag.py::test_controle_un_appel_qui_tient_le_gil_bloque_la_boucle_meme_en_to_thread`.
F2 ne l'a pas causé. C'est un test de chronométrage, instable sur cette machine. Le fichier a été rejoué seul trois
fois sur chaque arbre (`preuves-f2/ops01_gil_isole.txt`, charge ≈ 1,8). Il échoue **aussi sur `dc1511a`**, trois
fois sur trois, par son voisin `test_le_demarrage_ne_compte_pas_chroma_dans_le_processus` (0,31–0,34 s mesurés
pour un seuil de 0,3 s). Sur l'arbre F2, ce même voisin échoue trois fois (0,36–0,40 s). Lors d'un passage
précédent, le fichier entier est passé une fois sur trois (13 passés). F2 ne touche ni la sonde RAG ni le
démarrage : `git diff dc1511a..HEAD --stat` ne liste aucun fichier `rag`/`main.py`. Le seuil de 0,3 s est trop
serré quand une autre session charge la machine (mission F3 en parallèle). Je le signale sans le modifier : ce
n'est pas le périmètre F2.

**Ignorés, 57 contre 29** : mesuré en partie. Les fichiers qui portent une marque de saut ont été rejoués avec
`-rs` sur les deux arbres (`preuves-f2/skips_compares.txt`) : 43 ignorés sur la référence, 29 sur F2. La
différence vient de 14 tests `test_ui_lot_b_openui_chat.py` sautés pour « validateur OpenUI absent ». C'est le
même artefact d'extraction (`node_modules`). Les 14 autres ignorés de la référence n'apparaissent pas dans ce
sous-ensemble. **Je n'ai pas trouvé leur origine** (aucun `skip` dans les `conftest.py`). Ce n'est pas mesuré,
donc je n'en dis pas plus. Sur les 29 ignorés de F2, 27 sont expliqués par ce sous-ensemble : 25 « routeur agent-tester démonté »
et 2 « DH_TEST_DB_PASSWORD absent ». Les 2 derniers sont hors de ce sous-ensemble, et je ne les ai pas identifiés.

---

## 2. Non confirmé

1. **La citation vérifiée ne prouve pas la couverture, seulement l'existence d'un passage qui nomme l'élément.** La
   levée de `Contract` (E-007) en est l'exemple. Le script garantit que le modèle n'invente pas de texte ; il ne
   garantit pas que le passage réponde au besoin. Le modèle garde donc une part de jugement sur le choix du passage.
   Les citations sont restituées (`ecarts_leves`) pour relecture humaine. Je n'ai pas trouvé de règle déterministe qui
   en dise plus sans réintroduire du jugement.
2. **Complément du référentiel par une org réelle** : codé et testé avec un livrable `system_salesforce_metadata`
   simulé. 196 est un projet sans org, donc ce chemin n'a pas tourné sur une vraie org.
3. **`sf_needs` d'Olivia sur un vrai modèle** : le prompt est modifié, mais je n'ai pas rejoué Olivia (hors budget,
   et le rejeu porte sur des cas d'usage déjà produits). Le calcul des `sf_needs` est prouvé sur des entrées construites.
4. **`remplace` de Marcus sur un vrai modèle** : même chose, prompt modifié et lecture testée, aucune génération réelle.
5. **Seuil de 95 % sur 1217 par le programme seul** : non atteint (91,5 %). Il n'est atteint qu'après les citations
   sur Sonnet (95,2 %), dont une levée contestable. Sans elle, le score serait d'environ 94,6 %, que je n'ai
   pas recalculé par le code (estimation : un objet de moins sur 36, à 20 % de poids).

---

## 3. Ouvert

1. **Écarts de la catégorie `queues`** : le mode `patch` de l'orchestrateur ne patche que des sections objets
   (`dict`), et `queues` est une liste. Un écart de type `Queue` est donc classé `queues` et sauté par la révision
   automatique, avec une ligne de journal (comportement existant pour toute catégorie non routée). Je n'ai pas ouvert
   ce chemin sans test.
2. **Faux écarts que le programme ne peut pas lever** : objets implicites de la plateforme (`BotVersion`,
   `KnowledgeArticle`, `KnowledgeArticleVersion`), et noms mal choisis par Olivia (`EmailServicesAddress` pour
   Email-to-Case). `sf_needs` devrait réduire le second cas. Pour le premier, il faudrait une liste d'objets
   implicites par fonctionnalité ; je ne l'ai pas inventée.
3. **Sections non inventoriées** : `integration_points`, `milestone_flow_actions`, `owd`, et les principes en texte
   libre. Elles sont listées dans le rapport (`sections_non_inventoriees`). Ce qu'elles couvrent passe par la citation.
4. **Services dh-ui non redémarrés** : aucun changement F2 n'est actif dans l'instance de test (même situation que F1).
5. **Score affiché = score après citations.** La porte d'architecture lit `overall_coverage_score`, qui inclut les
   levées vérifiées. `score_programmatique` est conservé à côté. C'est une décision (voir §5) que Sam peut inverser.

---

## 4. Non fait, et pourquoi

1. **Passage du modèle sur 1222** : le programme y donne 99,4 %, au-dessus du seuil, donc le code n'appelle pas le
   modèle. Forcer l'appel aurait mesuré un chemin que la production ne prend pas.
2. **Rejeu d'Olivia et de Marcus avec les nouveaux prompts** : hors budget de la fiche (1 $), et hors des entrées
   rejouables (leurs sorties de 196 existent déjà).
3. **Interface** : hors périmètre (§4 de la fiche). Les champs lus par le studio (`what_is_missing`, `element_type`,
   `element_value`, `severity`, `uc_refs`) sont conservés ; aucune modification frontend.

---

## 5. Décisions prises seul

1. **Référentiel versionné dans le dépôt** (`backend/app/data/referentiel_sf.json`), et non dans le coffre, qui est en
   lecture seule. « Versionné avec le coffre » = le fichier porte l'empreinte des fiches lues, et un test le déclare
   périmé si le coffre change.
2. **Noms tirés du titre des fiches** ; les titres qui ne sont pas des noms d'API sont écartés et comptés (78 côté
   objets, 1 côté types). Le rapport de couverture est hétérogène (puces, tableaux, liste entre parenthèses) : j'ai
   écrit un analyseur pour chaque forme rencontrée.
3. **Tous les objets ont le type `CustomObject`** (standard, `__c`, `__mdt`, `__e`, `__kav`), comme dans le Metadata API.
4. **Besoin de type seul** (« un Flow », « GenAiPromptTemplate » dans `sf_objects`) : couvert dès que la conception
   a un élément de ce type. Un cas d'usage qui ne nomme que le type ne dit pas lequel.
5. **Règles de couverture d'un objet nommé**, dans l'ordre : identique, fusion déclarée, cité sans modification,
   type présent (l'objet est le nom d'un type inventorié), référence structurelle (clé `object` d'un flow, d'une
   règle…), produit par un type de la conception (`UserRole` ← `Role`, `QueueSobject` ← `Queue`, `GroupMember` ←
   `Group`, `EmailServicesAddress` ← `EmailServicesFunction`), famille Share (`CaseShare` ← règle de partage sur
   Case), rapprochement CAL-08 (renommage, conservé et restitué comme tel).
6. **Objets de plateforme exclus**, repris du calcul d'avant (User, Group, BusinessHours…). J'en ai retiré les types
   que la conception construit (Report, Dashboard, ListView, Queue, NamedCredential, MilestoneType), qui deviennent
   des besoins typés.
7. **Pondération inchangée** (objets 20 %, automatisations et métadonnées 15 %, interface 10 %, traçabilité 55 %).
   La catégorie `automation` regroupe toutes les métadonnées qui ne sont ni des objets ni de l'interface.
8. **Un seul appel au modèle** (citation ou instruction par écart) au lieu de deux, et seulement sous 95 %, comme avant.
9. **Score de la porte = programme + levées vérifiées** (`overall_coverage_score`), programme seul conservé
   (`score_programmatique`). F2.5 a pour but d'enlever les faux écarts prouvés ; les ignorer à la porte annulerait
   F2.5.
10. **Fusions des conceptions sans `remplace`** (1217) lues dans le texte des décisions par la règle F1.4 ; l'origine
    est dite (`texte_decision`).
11. **Adaptation délibérée de 3 tests CAL-08** (« Price Rule », « Quote Template », « Product Rule ») : ce ne sont pas
    des noms d'API (l'objet CPQ est `SBQQ__PriceRule__c`), donc des erreurs signalées et non des manques (F2.4). Les
    contrôles négatifs sur les vrais manques sont conservés.
12. **Mappage `queues` retiré** de `CATEGORY_TO_SECTION` après lecture du mode `patch` (voir Ouvert, 1).

---

## 6. Erreurs commises

- Trois de mes propres tests étaient faux au premier passage : une assertion sur une liste de dictionnaires, un
  contrôle négatif qui cherchait le nom dans du texte libre, et une automatisation attendue à 100 % sur 1217 alors
  qu'`AiAuthoringBundle` y manque bel et bien. Corrigés avant le commit.
- Mon premier test exigeait ≥ 95 % sur 1217 par le programme. Le chiffre mesuré est 91,5 %. J'ai remplacé
  l'exigence par la liste figée des 14 écarts relus, plutôt que d'ajuster le calcul.
- **Identifiants d'écart renumérotés après une levée** : constaté au rejeu Bolt (E-006 désigne ContentVersion dans
  les refus, puis Contract dans les restants ; `rejeu_bolt/journal.txt` garde la trace du défaut). Test rouge
  `test_f25_les_identifiants_d_ecart_restent_stables_apres_levee`, puis correctif, avant le passage Sonnet.
- `test_f22_prompt_marcus_demande_remplace` a été écrit **après** la modification du prompt : il n'a jamais été vu
  rouge.
- J'ai d'abord ajouté `"queues"` au routage des catégories sans lire le mode `patch` ; je l'ai retiré (Ouvert, 1).
- Premier lancement de la suite de référence sans `TEST_DATABASE_URL` : refus du conftest, relancée.

---

## 7. Coût Anthropic

Budget de la fiche : 1 $. Tarifs du dépôt pour Sonnet : 3 $ / 15 $ par million de jetons.

| Poste | Appels | Modèle | Coût | Source |
|---|---|---|---|---|
| Emma, citations sur 1217 | 1 | `claude-sonnet-5-5` | **0,3570 $** | 90 965 / 5 610 jetons, `rejeu_sonnet/llm_interactions.json` ; recalcul à la main : 0,2729 + 0,0842 |
| Emma, citations sur 1217 (Bolt) | 1 | `nemotron-bolt` | 0 $ | 58 292 / 4 595 jetons, `rejeu_bolt/llm_interactions.json` |
| **Total Anthropic** | 1 | | **0,357 $** | sous le budget de 1 $ |

L'appel est rattaché à l'exécution 196 (`execution_id`), comme l'exige F1.6. Les deux bases jetables sont détruites
à la fin de chaque rejeu.

---

## 8. État de l'environnement en fin de mission

Vérifié par exécution le 05/12/2026 vers 22 h 30 UTC :

- `sha256sum /root/workspace/dh-ui-env/env.sh` → `f4cd116f05c9…`, identique au relevé du début de mission.
  Je n'ai jamais écrit dans `env.sh`. Le profil `test_gpu_complet` n'a été posé que dans les processus de rejeu
  (`os.environ` du harnais), jamais dans un fichier.
- `sha256sum backend/.env` (worktree) → `d586ba6076a3…`, identique au début.
- `systemctl show -p ActiveEnterTimestamp` : `dh-ui-backend`, `dh-ui-worker` et `dh-ui-frontend` sont actives
  depuis `2026-12-05 18:08:29 UTC`, soit avant la mission. Aucune n'a été redémarrée. Aucune unité
  `digital-humans-*` n'a été touchée.
- `SELECT datname FROM pg_database WHERE datname LIKE 'f2_%'` → aucune ligne : les bases jetables sont détruites.
  `dh_ui_db` n'a été ouverte qu'en lecture seule (copie de `model_pricing`). `digital_humans_db` n'a pas été
  ouverte.
- Worktree de référence `/tmp/f2-ref` : retiré (`git worktree remove --force`). Son `.env` était un lien
  symbolique vers celui du worktree, qui n'a pas changé (empreinte ci-dessus).
- Rien écrit dans `/root/workspace/wt-routeur` ni dans `/root/workspace/digital-humans-production` (seul son
  interpréteur `venv` a servi, en lecture). Le coffre `/root/workspace/coffre-sf/coffre` n'a été que lu.
- **Rien poussé.** Les commits F2 n'existent que sur la branche locale `ui/interface-adaptative`.
- Les services dh-ui tournent toujours l'ancien code. F2 n'est pas actif dans l'instance de test (voir §3.4).
