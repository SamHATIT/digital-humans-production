# Rapport — Mission F4 : questions entre agents et savoir-faire validé

Session autonome du 05/12/2026, sur la branche `ui/interface-adaptative`, partie de `183e356`. Rien n'est poussé ni déployé.
Fiche : `docs/missions/F4_SAVOIR_FAIRE_VALIDE.md`. Preuves : `docs/missions/preuves-f4/`.

Je n'ai pas touché :
- à `/root/workspace/digital-humans-production` ;
- à `digital_humans_db` ;
- aux unités `digital-humans-*` ;
- à `/root/workspace/wt-routeur`.

J'ai ouvert `dh_ui_db` en lecture seule, pour deux usages :
- copier `model_pricing` dans les bases jetables ;
- lire les livrables 1128 et 697.

J'ai lu le coffre sans y écrire.

Légende :
- **exécuté** : commande lancée et sortie constatée ;
- **lu** : lu, non exécuté.

---

## 1. Fait (avec preuve exécutée)

### 1.1 Questions entre agents (F4.1)

`backend/app/services/questions_agents.py` : un médiateur posé par l'orchestrateur pour chaque tâche
(`_run_agent` : `poser_mediateur`, puis `retirer_mediateur` dans `finally`). Hors orchestrateur, il n'y a pas de
médiateur : l'agent ne peut pas poser de question, et le rapport l'indique en clair (`"non_posee"`, motif « aucun
médiateur »).

Exigences de la fiche, et leur preuve exécutée (`test_f4_1_questions_agents.py`, 16 tests verts) :

| Exigence | Mise en œuvre | Test |
|---|---|---|
| Passage obligé par l'orchestrateur | médiateur dans une `ContextVar`, posé et retiré par `_run_agent` | `contexte_mediateur_pose_et_retire`, `orchestrateur_pose_un_mediateur_par_tache` |
| Nombre maximal d'allers-retours | 2 par tâche (`MAX_TOURS_PAR_TACHE`) | `nombre_maximal_d_allers_retours` |
| Budget en crédits | 600 crédits par tâche. Si les crédits ne sont pas mesurables (modèle sans tarif), les questions s'arrêtent. | `budget_en_credits`, `credits_non_mesurables_arretent_les_questions` |
| Délai | 600 s. Au-delà, la question est refusée « délai dépassé ». | `delai` |
| Échange enregistré, rattaché à l'exécution | `project_conversations`, avec `execution_id` | `question_repondue_puis_enregistree_dans_le_fil_des_deux_agents` |
| Visible du client dans le fil | lisible par la route existante `GET …/executions/{id}/chat/history?agent_id=emma` (et `marcus`) | `fil_visible_par_la_route_d_historique` |
| Jamais d'échange entre projets | refus si le projet de l'exécution ≠ le projet du demandeur ; rien n'est écrit | `jamais_d_echange_entre_projets` |
| Cibles limitées | seule la cible `architect` (Marcus) est autorisée ; une question à soi-même ou vide est refusée | `cible_non_autorisee_et_question_vide` |

Marcus a un nouveau mode, `answer_question` (prompt `marcus_architect.yaml`). Les citations de sa réponse passent
par le **même script** que F2.5 (`couverture_typee.verifier_reponse_modele`) : une citation introuvable telle
quelle dans la conception est refusée. Emma (mode validate) pose **une** question groupée à Marcus, mais seulement
dans un cas : il reste des écarts après ses propres citations, **et** le score est sous le seuil de 95 %.

**Preuve demandée par la fiche** : les écarts d'Emma du 05/12 (rapport 1223 : 29 éléments déclarés manquants dans
la conception 1222) ont été posés à Marcus, sur Sonnet, dans une base jetable (exécuté :
`rejeu_questions_sonnet/journal.txt`).

- **25 écarts levés**, chacun avec une citation vérifiée par script ; 0 refusé ; 4 restants. 157 crédits, 0,471 $.
- Exemples de faux écarts levés :
  - GAP-029 `GenAiPromptTemplate`, levé par la citation
    `"metadata_type":"GenAiPromptTemplate","api_name":"DH_Draft_Reply",…` ;
  - GAP-001 à 003, des flows, levés par `"api_name":"…","type":"Autolaunched Flow"`.
- Les 4 restants sont justes :
  - GAP-004/005/006 sont des renommages : Emma avait inventé le nom, et Marcus nomme le composant qui existe sous
    un autre nom ;
  - GAP-023 `BotVersion` est réellement absent.
- Fil : 4 lignes dans `project_conversations` (`fil_project_conversations.json`). Pour chacun des deux fils, celui
  d'Emma et celui de Marcus : une ligne `question_agent` et une ligne `reponse_agent`, avec `context_summary`
  `{de, a, tour, statut, crédits, modèle}`.

Défaut trouvé pendant ce rejeu, puis corrigé avec un test rouge (`adf7e58`) : le contrôle F2.5 acceptait une
citation réduite au **nom** de l'élément. Un nom seul ne prouve rien, puisque le nom vient de la question. La
citation doit maintenant contenir au moins 6 caractères alphanumériques en dehors du nom
(`couverture_typee.CONTEXTE_MIN`). Les 7 levées F2 passent toujours (`levees_f2_regle_contexte.txt`).

Deuxième défaut, corrigé de la même façon (`37cecca`) : une réponse tronquée de Marcus arrêtait la tâche
**d'Emma**, parce que le registre de troncature F1.1 est commun à la tâche.
- Correctif : la réponse s'exécute sous son propre registre. Une réponse tronquée est refusée et non transmise.
  Ses crédits restent comptés.
- Preuve : `rejeu_questions_bolt_8000_tronque/` (avant le correctif), `tests_rouges_reponse_tronquee.txt`.

### 1.2 Savoir-faire validé (F4.2)

`backend/app/services/savoir_faire.py` (tests `test_f4_2_savoir_faire.py`, 18 verts) :

- **Origine** (`verifier_origine`) : une leçon ne naît que d'un fait vérifiable en base.
  - `constat_client` : l'extrait « avant » doit se trouver dans le livrable cité, et ce livrable doit appartenir à
    l'exécution citée.
  - `correction_client` : un commentaire `a_modifier` contenant l'extrait doit figurer dans `validation_history`,
    suivi d'une approbation de la même porte.
  - Tout autre type est refusé, sans être deviné (voir §4).
- **Généralité, par script** (`controler_generalite`), avant tout appel au modèle :
  - suffixes personnalisés (`__c`, `__mdt`…) ;
  - identifiants BR, UC, GAP et AD ;
  - adresses e-mail et URL ;
  - nom du projet ;
  - identifiants tirés des livrables du projet.
- **Validateur** (`valider`) : Opus dans le rôle d'un architecte Salesforce relecteur, sur trois critères fixes.
  - *Vraie* : citation d'une fiche du coffre. Le script vérifie que la fiche fait partie des extraits fournis et
    que la citation y figure telle quelle (au moins 20 caractères).
  - *Générale* : vérifiée par le modèle, en plus du script.
  - *Sans contradiction* : avec les leçons déjà admises.
  - **La décision est prise par le script** (`decider`), à partir du verdict structuré du modèle : un « oui » sans
    citation vérifiée vaut refus.
  - Réglage `DH_SAVOIR_FAIRE_VALIDATEUR` = `modele` (défaut), `humain` ou `les_deux_si_fort_impact`. Une valeur
    inconnue lève une erreur (`ValueError`).
  - L'appel est facturé au compte plateforme (`DH_COMPTE_PLATEFORME_ID`, via le champ `appel_plateforme` du
    routeur). Il n'est accepté que sans exécution et pour ce compte (tests `appel_plateforme_*`).
  - Si le modèle servi n'est pas le modèle demandé, l'appel échoue (`RuntimeError`) ; il n'y a pas de repli
    silencieux.
- **Non-régression** (`evaluer_non_regression`) : on rejoue la section concernée par Marcus (mode patch) deux
  fois, sans puis avec la leçon, sur plusieurs livrables passés.
  - Une leçon est refusée dans trois cas : elle fait perdre des éléments ; elle laisse ou introduit le motif
    interdit ; elle fait baisser le score F2.
  - Un témoin instable donne « non_concluant », qui est aussi refusé.
- **Format** : `backend/savoir_faire/<nom>/SKILL.md`, au format agentskills.io :
  - frontmatter `name`, `description` et `metadata` (valeurs en chaînes) ;
  - `references/dossier.json` (validation et non-régression complètes) ;
  - `journal.jsonl`.
  - Versionné et réversible : `retirer()` passe la leçon au statut `retiree`, incrémente la version et garde
    l'ancienne dans `versions/`.
  - On sait où chaque leçon a servi : `ou_a_servi()` lit `agent_deliverables.content_metadata.savoir_faire`.
- **Usage** : `_run_agent_interne` charge les leçons admises selon trois critères — l'agent, le mode, et des mots
  clés présents dans la tâche. Il les injecte dans le prompt (« ## Savoir-faire validé ») et inscrit
  `{nom, version}` dans les métadonnées du livrable. Un dépôt illisible est tracé comme dégradation, sans être
  ignoré en silence.

**Rejeux réels** (exécutés, base jetable, rattachés à l'exécution 196) :

| Candidat | Rôle | Résultat | Preuve |
|---|---|---|---|
| C — leçon IsClosed + `Resolution_Summary__c`, BR-024 | données client | **refusée par le script**, sans appel au modèle (0 $) | `rejeu_savoir_faire_1_bug_executions/` |
| B — « citer sans modéliser les objets standard non modifiés » | `correction_client` réelle | origine vérifiée ; **refusée par Opus** : aucune fiche fournie ne soutient la règle (0,125 $) | idem |
| A — « tester IsClosed plutôt qu'un libellé de statut » (constat n° 14 du 05/12, livrable 1222) | chaîne complète | **validée** par Opus. La citation vérifiée par script, « Multiple case status values can represent a closed Case. », vient de `object-reference--object-casestatus.md`. Non-régression sur Sonnet : 1222 **améliore**, 1128 neutre, 697 neutre → **admise** | `rejeu_savoir_faire_3_sonnet/` |
| D — « remplacer les règles de validation par des flows » (nuisible, volontaire) | contrôle négatif | **degrade** sur 1222 (« éléments perdus avec la leçon : Case_Closed_Requires_Resolution ») | idem |

Détail de A sur 1222 (`rejeu_statut-ferme-isclosed_1222.json`) :
- le témoin, sans la leçon, garde `AND(ISCHANGED(Status), ISPICKVAL(Status, 'Closed'), …)` ;
- avec la leçon, la règle devient `AND(ISCHANGED(IsClosed), IsClosed, ISBLANK(Resolution_Summary__c), …)` ;
- c'est la correction attendue, et rien d'autre ne change (1 élément sur 1).

Sur 1128 et 697, la section ne contient aucun `ISPICKVAL(Status, …)` de Case. Le témoin est identique à l'origine,
et la leçon n'ajoute rien.

Chargement de la leçon admise (exécuté, `chargement_lecon_admise.txt`) :
- `architect`/`patch` sur une tâche qui cite `validation_rules` : la leçon est chargée ;
- `architect`/`design` sans mot clé, `research_analyst`, mode `sds` : rien n'est chargé.

### 1.3 Suite complète

`pytest_suite_complete_f4.txt`, avec la leçon admise présente dans `backend/savoir_faire/` :
**1 678 passés, 29 ignorés, 7 xfail, 0 échec** (22 min 05 s).

Référence mesurée au début de la mission, sur une extraction propre de `183e356` : 1 644 passés, 29 ignorés,
7 xfail, 0 échec (`pytest_reference_183e356.txt`). L'écart de 34 tests passés correspond exactement aux 16 + 18 tests F4
ajoutés. Aucun test existant n'a changé d'état.

---

## 2. Non confirmé

- **Chemin intégré d'Emma avec question**, dans une vraie validation.
  - Sur 1217 (Sonnet), Emma atteint seule 95,7 % : elle ne pose donc pas de question, comme prévu
    (`rejeu_questions_sonnet/`).
  - Avec le seuil forcé à 101 (déclaré : `--seuil 101`), Emma pose la question. Marcus répond « manquant » pour les
    8 écarts : il a manqué `KnowledgeArticleVersionId`, pourtant présent dans la conception. 0 levé, 98 crédits
    (`rejeu_questions_sonnet_emma_seuil_force/`).
  - Le mécanisme fonctionne de bout en bout, mais ce rejeu-là ne lève rien.
- **Bolt ne convient pas au mode `answer_question`.**
  - Premier essai (`rejeu_questions_bolt_avant_regle_contexte/`) : 11 écarts « levés » par des citations réduites
    au nom seul (« GenAiPromptTemplate »…), et 4 refusés. C'est ce rejeu qui a révélé le défaut du contrôle F2.5
    (§1.1). Sous la règle actuelle, ces 11 levées sont refusées.
  - Deuxième essai : réponse tronquée à 8 000 jetons, refusée.
  - Troisième essai : JSON aux citations échappées ; 0 levé, 1 refusé.
  - Les deux derniers essais ont été faits sous la règle actuelle : rien de faux n'y a été levé.
- **Les levées « objet standard non utilisé »** prouvent qu'une décision existe (`"modeled":false`), pas que le
  besoin est couvert. Exemple : Asset, que F2 jugeait être un vrai manque.
- **La non-régression ne repose que sur trois livrables et un tirage par livrable.** Sonnet n'est pas
  déterministe : un second tirage pourrait donner un témoin instable. L'évaluation le dirait alors
  (`non_concluant`), mais je ne l'ai pas mesuré.

## 3. Ouvert

1. **Recherche dans le coffre** : la recherche BM25 sur un texte en français ramène des fiches hors sujet (pour B :
   ShippingCarrier, GraphQL…). Une leçon juste peut donc être refusée faute de fiche. Les mots clés anglais du
   candidat aident (pour A, la bonne fiche est venue). Piste : requête en anglais, ou mots clés officiels saisis
   avec le candidat.
2. **Score F2 peu sensible** : vider `automation_design` ne fait passer 1222 que de 99,4 à 98,5 %, car les besoins
   sont typés au niveau du type. Le critère « baisse du score » de la non-régression est donc faible. Les critères
   « éléments perdus » et « motif interdit » portent l'essentiel.
3. **Compte plateforme** : il faut créer le compte et renseigner `DH_COMPTE_PLATEFORME_ID` dans l'environnement
   réel. Sans lui, la validation échoue avec une erreur explicite (`ConsentementOpusConfigError`).
4. **Métadonnée `non_regression` du SKILL.md** : elle résume « ameliore sur ['1222', '1128', '697'] » ; le détail
   par livrable (1 améliore, 2 neutres) est dans `references/dossier.json`. Un résumé plus précis serait
   préférable.
5. **Services dh-ui** : ils tournent toujours l'ancien code (non redémarrés, conformément à la consigne). F4 n'est
   pas actif dans l'instance de test.

## 4. Non fait, et pourquoi

- **Questions des experts** (« un expert à Marcus : la suite du modèle de données ») : non câblées. Seule Emma pose
  des questions. Le médiateur est générique, mais je n'ai pas voulu modifier en plus les prompts de Diego, Zara et
  Jordan dans cette mission.
- **Interface** : aucune modification du frontend. Le fil affiche les rôles inconnus (`question_agent`,
  `reponse_agent`, `refus_question`) comme `assistant` : le contenu est visible, mais sans mise en forme dédiée
  (« salle de revue » des maquettes).
- **Déclencheurs automatiques des candidats** : les candidats ne naissent pas encore automatiquement d'un
  déploiement réussi, d'un rejet d'Elena corrigé ou d'une correction client. Les fonctions de vérification
  existent ; les candidats du rejeu ont été saisis à la main à partir de faits réels du 05/12.
- **Origines `rejet_qa_corrige` et `correction_testee`** : refusées comme non vérifiables. Aucune table ne relie
  aujourd'hui un rejet d'Elena à une correction acceptée, ou une correction à un test passé. Je refuse plutôt que
  de deviner.
- **Interface de retrait et de consultation** (« où la leçon a servi ») : fonctions seulement (`retirer`,
  `ou_a_servi`), sans route ni écran.
- **Alimentation de la charte des réflexes et de l'entraînement d'Inkling et Bolt** : hors périmètre (« plus tard »
  dans la fiche).

## 5. Décisions prises seul

1. **Une seule cible, Marcus**, et une seule question groupée par validation d'Emma : c'est le moins coûteux qui
   réponde à la fiche. Plafonds : 2 tours, 600 crédits, 600 s.
2. **Emma ne questionne que sous le seuil de 95 %**, après ses propres citations. Au-dessus, poser une question
   coûterait sans rien changer à la décision.
3. **Fil** : chaque échange est écrit dans le fil d'Emma **et** dans celui de Marcus, ce qui le rend visible des
   deux côtés avec la route existante. Je n'ai pas créé de nouvelle table.
4. **Validateur Opus facturé à un compte plateforme**, jamais au client ni à une exécution : la validation d'une
   leçon sert toute la plateforme. Le consentement Opus par exécution (GL-22) ne s'applique pas ; le contournement
   est limité à ce compte et à un appel sans exécution.
5. **Décision par script**, le modèle ne fournissant que des éléments vérifiables (fiche et citation). Un modèle ne
   peut pas admettre une leçon par un simple « oui ».
6. **Non-régression sur Sonnet**, pas sur Bolt. Le rejeu Bolt était trop bruité (le témoin invente ou perd des
   règles), et Sonnet est plus proche du Marcus réel. Le harnais garde les deux (`--profil bolt|cloud`).
7. **Admission de A dans `backend/savoir_faire/`** (commitée), puisqu'elle a satisfait toutes les conditions. Elle
   est réversible par `retirer()`.
8. **Rejeux rattachés à l'exécution 196** : les exécutions 188 et 148 (livrables 1128 et 697) ne sont pas dans la
   base jetable.

## 6. Erreurs commises

1. **Admission de A sur du bruit (règle 7)**. Le premier rejeu de non-régression, sur Bolt, a conclu « améliore »
   sur 1128. En réalité, le témoin (sans la leçon) avait inventé une règle ISPICKVAL. Avec la leçon, Bolt ajoutait
   aussi des règles non demandées, et le témoin 697 perdait les 4 éléments d'origine.
   - Cause : l'évaluation comparait « avec » à « sans », sans vérifier que « sans » restait fidèle à l'origine.
   - Correctif : test rouge d'abord (`tests_rouges_nr_temoin.txt`), commit `42bb721`.
   - Réévaluation des trois rejeux Bolt : non_concluant partout (`reevaluation_bolt_nouvelle_regle.txt`).
   - L'admission fautive n'avait pas été commitée ; elle a été supprimée.
2. **Un premier critère « motif attendu absent » dégradait tout livrable qui ne contenait pas l'erreur.** Corrigé :
   le motif attendu n'est exigé que si le motif interdit figurait à l'origine (`dbf2e2b`).
3. **`validation_rules` pris pour un identifiant du projet** par le contrôle de généralité, qui refusait alors la
   leçon A. Corrigé : un identifiant doit contenir au moins une majuscule.
4. **Harnais** :
   - premier rejeu attaché aux exécutions 188 et 148, absentes de la base jetable (clé étrangère) ;
   - un rejeu lancé sans `--admettre`, à refaire.
   Les deux sont gardés dans `rejeu_savoir_faire_1_bug_executions/`.
5. **Tests mal construits par moi**, corrigés dans le test (pas dans le code) :
   - une citation trop courte ;
   - un mauvais chemin de `validation_rules` (1222 : `automation_design`) ;
   - un score testé sans cas d'usage.
6. **Attentes en tâche de fond** : des boucles `pgrep -f` se reconnaissaient elles-mêmes et ne finissaient jamais.
   Je les ai arrêtées (`TaskStop`). Elles n'ont eu aucun effet sur les rejeux.

## 7. Coût Anthropic

Calculé à partir de `llm_interactions` de chaque base jetable (exporté dans `*/llm_interactions.json`), aux tarifs
codés dans les harnais : Opus 5/25 $, Sonnet 3/15 $ par million de jetons.

| Rejeu | Appels | Coût |
|---|---|---|
| `rejeu_questions_sonnet` (29 écarts du 05/12 + Emma sur 1217) | 2 Sonnet | 0,8115 $ |
| `rejeu_questions_sonnet_emma_seuil_force` | 2 Sonnet | 0,6384 $ |
| `rejeu_savoir_faire_1_bug_executions` (validation B et A) | 2 Opus | 0,2149 $ |
| `rejeu_savoir_faire_2_bolt_regle_fautive` (validation A, rejeux Bolt) | 1 Opus | 0,0919 $ |
| `rejeu_savoir_faire_3_sonnet` (validation A, 7 rejeux Sonnet) | 1 Opus + 7 Sonnet | 0,2464 $ |
| Rejeux Bolt (3) | — | 0 $ |
| **Total** | | **2,003 $** (budget : 3 $) |

## 8. État de l'environnement en fin de mission

Vérifié par exécution le 05/12/2026 vers 23 h 45 UTC :

- `sha256sum /root/workspace/dh-ui-env/env.sh` → `f4cd116f05c9…`, identique au relevé du début de mission.
  - Je n'ai jamais écrit dans `env.sh`.
  - Les profils `test_gpu_complet` et `cloud` n'ont été posés que dans les processus de rejeu (`os.environ` du
    harnais), jamais dans un fichier.
- `sha256sum backend/.env` (worktree) → `d586ba6076a3…`, identique au début.
- `systemctl show -p ActiveEnterTimestamp` : `dh-ui-backend`, `dh-ui-worker` et `dh-ui-frontend` sont actives
  depuis `2026-12-05 18:08:29 UTC`, soit avant la mission. Aucune n'a été redémarrée. Aucune unité
  `digital-humans-*` n'a été touchée.
- Bases jetables détruites : `SELECT datname FROM pg_database WHERE datname LIKE 'f4_%'` → `[]`.
  - `dh_ui_db` n'a été ouverte qu'en lecture seule (`set_session(readonly=True)`).
  - `digital_humans_db` n'a pas été ouverte.
- Fichiers temporaires :
  - worktree de référence `/tmp/f4-ref` retiré (`git worktree remove --force`) ;
  - `/tmp/f4_liv_*.json`, `/tmp/f4_essai_C` et `/tmp/f4_rejeu_*.log` supprimés ;
  - `/tmp/wt-b`, qui n'est pas à moi, a été laissé en place.
- Rien n'a été écrit dans `/root/workspace/wt-routeur` ni dans `/root/workspace/digital-humans-production`. Seul
  l'interpréteur `venv` de ce dernier a servi, et en lecture. Le coffre n'a été que lu.
- Nouveau dans le dépôt : `backend/savoir_faire/` (la leçon admise et `journal.jsonl`). Elle n'est chargée que pour
  `architect` en modes design, patch et fix_gaps, sur des tâches qui citent les règles de validation. Pour la
  retirer : `savoir_faire.retirer("statut-ferme-isclosed", motif)`.
- Le rapport Telegram prévu par CLAUDE.md n'a pas été envoyé : aucun envoi externe n'était autorisé dans cette
  session.
- **Rien poussé.** Les commits F4 n'existent que sur la branche locale `ui/interface-adaptative` :
  `d3836d1`, `adf7e58`, `37cecca`, `08c9a22`, `dbf2e2b`, `42bb721`, `2f521c6`, `475e2e1`, plus le commit de ce
  rapport.
