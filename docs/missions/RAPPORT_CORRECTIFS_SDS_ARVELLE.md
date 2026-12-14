# Rapport — Correctifs du SDS après le test Arvelle (exécution 199), 14/12/2026

Session Claude Code autonome, worktree `/root/workspace/wt-correctifs-sds`, branche
`correctifs/sds-arvelle-20261214` (base `d6044b5`, fiche de mission). Skill dh-discipline-de-preuve appliquée.
**Rien n'est poussé ni fusionné.** Aucun appel Anthropic, aucun appel au Spark, aucune écriture Salesforce,
aucune exécution SDS/BUILD lancée, aucune unité systemd redémarrée. `model_pricing` et le barème non modifiés.
`.env` (clé invalide, `ANTHROPIC_BASE_URL=http://127.0.0.1:9`) non modifié. Bases : `dh_ui_correctifs` lue en
lecture seule (`PGOPTIONS=-c default_transaction_read_only=on`) pour les recalculs ; tests sur la base de test
hermétique (`digital_humans_test_ui`, `DH_ENV_FILE=.env.test`).

Convention : **exécuté** = commande lancée et sortie constatée ; **lu** = lu dans le code ou les données, non exécuté.

---

## 0. Mesure de référence et suite après

Commande (exécutée, une session pytest à la fois, sans `-x`) :
`TEST_DATABASE_URL=… DH_ENV_FILE=.env.test python -m pytest tests/ -q -p no:cacheprovider`.

| Mesure | Code | Résultat |
|---|---|---|
| Référence (règle 4) | `d6044b5`, copie détachée propre `/tmp/csa/ref` | **4 failed, 2162 passed**, 57 skipped, 7 xfailed (42 min 55 s) |
| Après, premier passage | arbre de travail = `ea285c9` | 14 failed, 2192 passed (10 nouveaux, traités ci-dessous) |
| **Après, final** | **`c95b4de`** | **5 failed, 2198 passed**, 57 skipped, 7 xfailed (43 min 17 s) |

Échecs de la référence, présents à l'identique dans la mesure finale (non liés à cette mission) :
`test_f1_5_chat_ancre::test_interrupteur_active_meme_ancrage[sophie|marcus]` et
`test_vauclerc_b_extraits_experts::test_entrees_d_elena_inchangees[57|95]`. La référence du 11/12 (CHANGELOG) en
comptait 2 ; les 2 de `test_vauclerc_b` sont déjà présents à `d6044b5` — vraisemblablement dus à `7f7a19c`
(Elena par lots de 6), **non vérifié**.

5ᵉ échec de la mesure finale : `test_vague1_b_bill01_reservation_atomique::test_n_debits_simultanes_pour_un_solde_de_n_moins_un`
(`InvalidRequestError: This session is provisioning a new connection; concurrent operations are not permitted`).
Vert dans le premier passage « après » et dans la référence ; **5 fois vert sur 5** rejoué seul sur `c95b4de`.
`credit_service.py` et `app/models/` ne sont pas modifiés par la branche. Classé instable (course dans le test),
sans preuve de cause.

Les 10 nouveaux échecs du premier passage, tous traités :
- `test_wbs_lots_partie_commune` ×2 et `test_parallele_sds_requetes_reference` ×2 : références à l'octet du WBS,
  changées à dessein par le point 5 → recapturées après preuve (point 5) ;
- `test_section3_contexte_projet` ×4 : chemin supprimé par le point 3 → tests retirés, avec un cinquième resté vert
  à vide (point 3) ;
- `test_parallele_amorce_debut[fils]` ×2 : temporisations de 20 ms ; 5 fois vert sur 5 seul, vert dans la mesure
  finale ; `parallele.py` non modifié. Instable sous charge.

Observation (suite de référence, code non modifié par moi) : un test du routeur interroge `/v1/models` des
fournisseurs locaux déclarés ; `127.0.0.1:18084` a répondu (`servis : ['nemotron-bolt']`). Lecture de la liste des
modèles seulement ; aucune génération demandée par cette mission.

---

## 1. Fait, avec preuve

Chaque point : cause prouvée sur la 199, test rouge sur le code de base (copie détachée propre à `d6044b5`, tests
du point copiés seuls), correctif, test vert, contrôle négatif. Résultats rouges/verts : §1.10.

### Point 1 — le juge passe par le routeur

- **Cause (lu)** : `porte_qualite_sds.py` appelait `httpx.post("https://api.anthropic.com/v1/messages")` (lignes
  118-125 de la base) avec sa propre table de prix (5 $ / 25 $) : ni `llm_interactions`, ni crédits, ni consentement.
- **Recherche des appels Anthropic directs (exécuté)** — `grep -rnE "api\.anthropic\.com|/v1/messages|x-api-key"
  backend/app backend/agents` sur la base : **deux lignes, toutes deux dans `porte_qualite_sds.py`** (124, 125).
  Après : `grep -rnE "api\.anthropic\.com|anthropic\.(Anthropic|AsyncAnthropic)\(|import anthropic|from anthropic|x-api-key|/v1/messages" app/ agents/`
  → une seule ligne, `app/services/llm_router_service.py:37` (import du SDK dans le routeur). Hors `app/` et
  `agents/`, seuls des tests mentionnent anthropic.
- **Correctif** :
  - `LLMRequest` accepte `outils` / `choix_outil` (outils de l'API Messages) ; le routeur les passe à Anthropic et
    rend les appels d'outil dans `metadata["appels_outils"]`. Un fournisseur autre qu'Anthropic **refuse** une
    requête avec outils (échec explicite, pas de repli muet).
  - `evaluer_sds(sds, *, execution_id, project_id, user_id)` appelle `routeur.complete_sync(...)` avec
    `force_provider` dérivé de `DH_PORTE_QUALITE_MODELE` (model_id → alias de `llm_routing.yaml` ; modèle inconnu
    refusé), `agent_type="juge_qualite"`, puis `log_llm_interaction` (agent `juge_qualite`, mode `revue_qualite`).
    Le coût vient du routeur (tarif de la grille : Opus 5.5 à 4 $ / 20 $). La revue porte en plus `modele`
    (servi), `modele_demande`, `avis_repli`.
  - L'orchestrateur (phase 5) passe `execution_id`, `project_id` et le propriétaire des crédits ; le résumé
    `porte_qualite` gagne `modele_demande` et `avis_repli`.
- **Preuve (exécuté)** : `tests/test_arvelle_1_juge_routeur.py` (client Anthropic factice répondant un `tool_use`,
  `httpx.post` interdit) : ligne `llm_interactions` (`juge_qualite`, Opus, 100 000 / 10 000 jetons, execution_id) ;
  débit de 750 crédits sur l'exécution ; coût 0,6 $ (= 0,1 M × 4 + 0,01 M × 20) ; la charge du juge entre dans
  le montant Opus (après elle, `verifier_pour_appel` répond `plafond`) ; modèle inconnu refusé ; outils refusés par
  un fournisseur local ; grep sans appel direct. Contrôle négatif : plafond de 10 crédits → Sonnet servi,
  `modele_demande` = Opus, `avis_repli` mentionnant le plafond, marque `opus_repli_sonnet`.
- **Ce que le mécanisme de consentement ferait au juge — à trancher par Sam (je ne choisis pas)** :
  - Mesuré sur la 199 (lu en base, calculé) : plafond Opus accepté 6 720 + 5 × 1 920 + 2 169 = **18 489 crédits** ;
    Opus consommé avant le juge **16 180** ; reste **2 309**. Estimation de l'appel du juge par le routeur
    ≈ ⌈971 k caractères / 2⌉ × 5 / 1000 + 32 × 25 ≈ **3 228 crédits** (le vrai appel de la 199 : 458 618 jetons
    d'entrée, 11 396 de sortie ≈ 2 578 crédits).
  - Donc, avec ce correctif, **sur la 199 le juge aurait atteint le plafond**. Il tourne hors de tout jeton
    d'annulation d'agent : aucune pause possible ; le routeur **se replie sur Sonnet, annoncé** (`avis_repli`,
    marque `opus_repli_sonnet`, `modele` ≠ `modele_demande` dans la revue). Le juge n'est ni bloqué ni arrêté,
    mais il ne juge plus avec Opus.
  - Profil `test_gpu_complet` (`.env` du studio, lu) : aucun `repli_sans_consentement` déclaré → le routeur lève
    `ConsentementOpusConfigError`, attrapée par la phase 5 comme « porte indisponible » : **le juge ne tournerait
    pas** dans ce profil au-delà du plafond.
  - Options pour Sam (non implémentées) : réserver la part du juge dans le montant Opus proposé au consentement ;
    accepter le repli Sonnet annoncé ; ou sortir le juge du montant Opus (contraire à la décision du 14/12).
    Les économies du point 3 (≈ 1 879 crédits Opus en moins par exécution) couvrent une partie de l'écart.

### Point 2 — faux négatifs du validateur de couverture

- **Causes (lu, reproduit sur la 199)** dans `couverture_typee` :
  1. sections jamais lues : `integration_points` (Named Credential `Sage_API`), `automation_design.prompt_templates`,
     `automation_design.agentforce_agents` (agents → GenAiPlannerBundle, sujets → GenAiPlugin, actions → GenAiFunction) ;
  2. un élément décrit dans le texte (« règle de validation », « Matching Rule et Duplicate Rule », « External
     Credential Sage_OAuth », « Messaging for In-App and Web », « Embedded Service ») n'était jamais vu ;
  3. préfixes de convention (`File_`, `RPT_`…) : `File_Conseillers_Litiges` ne couvrait pas `Conseillers_Litiges` ;
  4. renommage dérivé d'une fusion d'objet déclarée (AD-02 `Location__c` → `Contrat_Location__c`) non suivi
     pour les éléments dérivés (`LocationTrigger` → `ContratLocationTrigger`) ;
  5. un renommage volontaire non dérivable (`DisponibiliteVehiculeService` → `AvailabilityService`) ne pouvait
     être levé par aucune citation (la citation devait contenir le nom manquant).
- **Correctif** : sections lues ; mentions typées dans le texte (négation des 4 mots précédents → pas de
  couverture ; une mention ne couvre qu'un besoin **de type**, jamais un besoin nommé ; risques et considérations
  techniques exclus) ; préfixes de convention ; successeur par fusion déclarée ; statut « remplace » dans la
  réponse du modèle (`remplace_par` doit être un élément de l'inventaire du même type, citation telle quelle qui
  le nomme). Prompts : `emma_research.yaml` (fix_instructions) et `marcus_architect.yaml` (answer_question)
  proposent « remplace ».
- **Recalcul hors ligne sur la 199 (exécuté)**, `docs/missions/preuves-correctifs-arvelle/couv_avant.json` et
  `couv_apres.json` : score programmatique **86,4 % → 91,0 %** (86,4 = `score_programmatique` du rapport 1263) ;
  besoins manquants **36 → 21** ; automatisations 31,2 % → 62,5 %. Les 15 levés : 6 mentions (Duplicate/Matching
  Rule, EmbeddedServiceConfig, ExternalCredential `Sage_OAuth`, MessagingChannel, ValidationRule), 5 par sections
  lues (NamedCredential `Sage_API`, GenAiPromptTemplate, GenAiPlannerBundle, GenAiPlugin, GenAiFunction),
  3 préfixes (`File_Conseillers_Litiges`, `File_Gestion_Sinistres`, `RPT_Entretiens_A_Echeance`), 1 fusion dérivée
  (`LocationTrigger`). Chacun relu : l'élément cité est présent dans la conception 1262.
- **Restent manquants (21)**, classés (lu dans la conception 1262, jugement à confirmer par Sam) :
  - renommages sémantiques que seul le modèle peut déclarer (désormais possible avec « remplace ») :
    `ContratLocationDisponibiliteService(+Test)`, `DisponibiliteVehiculeService`, `ImmobilisationTrigger(+Handler)`,
    flows `Prolonger_Contrat_Location`, `Vehicule_Statut_Disponibilite_Quotidien`,
    `Immobilisation_MAJ_Statut_Vehicule`, QuickAction `Prolonger_le_contrat`, dashboard `Echeances_flotte`,
    notification `Alerte_Immobilisation_Vehicule` ;
  - vrais manques probables : CustomPermission `Correction_Facture`, files `Gestion_Contrats` et `Gestion_Parc`,
    les 5 règles de validation **nommées** (une mention générique ne couvre pas un besoin nommé — contrôle négatif) ;
  - objets standard mal typés par Olivia (`BusinessHours`, `ConversationEntry` en CustomObject).
- **Preuve (exécuté)** : `tests/test_arvelle_2_couverture.py` ; contrôles négatifs : mention niée, besoin nommé
  non couvert par une mention, `Gestion_Parc` reste manquant, `ReservationTrigger` et `DisponibiliteVehiculeService`
  sans fusion déclarée restent manquants, quatre refus de « remplace » (remplaçant absent, d'un autre type,
  citation introuvable, citation qui ne le nomme pas).

### Point 3 — l'annexe A est retirée (choix : retrait, pas alignement)

- **Cause (lu, constaté sur 1270)** : la phase 5 faisait rédiger par le modèle (4 appels `sds_uc_batch`, 2 Opus,
  2 Sonnet) des spécifications de UC à partir des UC d'Olivia, écrits avant la consolidation de l'architecture, et
  les ajoutait après « Fin de la spécification ».
- **Justification du retrait** : `Bypass_Statut_Loue` (2 occurrences) et `ReservationOverlapService` (3) ne
  figurent que dans l'annexe et dans **aucune** table `remplace` des AD-xx : un alignement par les tables aurait
  laissé des noms abandonnés, et un alignement par le modèle n'est pas prouvable hors ligne. Les UC restent
  indexés en 3.1 et tracés vers l'architecture en 6.11 (rendus par `build_sds`, sans modèle).
- **Effets** : 4 appels en moins par exécution (≈ 1 879 crédits Opus, ≈ 2,1 $ sur la 199) ; **le correctif A du
  11/12 (contexte du projet de la section 3) devient sans objet**, son code d'appel n'est plus exécuté (import
  conservé ; `generate_uc_section_batched` n'a plus d'appelant en phase 5).
- **Preuve (exécuté)** : `tests/test_arvelle_3_annexe_a.py` — phase 5 avec 25 UC : `generate_uc_section_batched`
  non appelé, `has_annexe` faux, ni « Annexe A » ni `Rental__c` dans `sds_markdown_final`, `annexe_a_presente` faux.
- **Tests devenus sans objet (commit `c95b4de`)** : 5 tests de `test_section3_contexte_projet.py` exécutaient la phase 5
  jusqu'à la section 3 : 4 échouaient, et `test_le_reste_du_prompt_est_inchange` restait **vert à vide** (boucle sur
  une liste vide). Retirés ; les 2 tests de `generate_uc_section_batched` appelé directement restent.
- **Reste (lu, rendu 199 après)** : des noms d'avant consolidation subsistent dans le HTML, **hors annexe** :
  3.1 (14 : texte des UC d'Olivia), 4.1-4.4 (17 : digest d'Emma sur ces UC), 11.2 (1 : Elena). Ce sont les
  contenus des agents amont, pas l'assemblage. Voir « Ouvert ».

### Point 4 — « 31 UC » au lieu de 76

- **Cause (lu dans `llm_interactions` de la 199, et dans le code)** : TASK-245 et TASK-281 recopient GAP-001-95.
  La porte `after_architecture` a été approuvée (16:51:02) : le gap est parti par
  `resume_from_architecture_validation`, qui passait `use_cases` limité à 50, sans digest ni exigences ;
  `_build_uc_context` n'en mettait que 10 (`use_cases[:10]`), sans total. Le prompt du gap (476 702 caractères,
  `/tmp/csa/gap.txt`) ne contient aucun total (« 76 use cases » : 0 occurrence). **D'où vient exactement « 31 » :
  déduction non prouvée** (vraisemblablement « un UC par exigence »).
- **Correctif** : `_entree_gap` donne au chemin de reprise la même entrée que le chemin principal (digest relu
  en base, exigences, tous les UC) ; `_build_uc_context` liste tous les UC et préfixe une ligne de périmètre
  « **Scope: N use cases, M business requirements.** ».
- **Preuve (exécuté)** : `tests/test_arvelle_4_perimetre_gap_wbs.py` (78 UC synthétiques tous listés ; digest →
  76 et 31 ; contrôle négatif : sans entrée, aucun périmètre inventé ; `_entree_gap`). Prompt reconstruit hors ligne
  pour la 199 (`preuves-correctifs-arvelle/gap_wbs_199_apres.txt`) : digest présent, 76 UC, 31 BR, ligne
  « **Scope: 76 use cases, 31 business requirements.** », 490 444 caractères.

### Point 5 — Apex avant les flows qui l'appellent

- **Cause (lu)** : Jordan découpe ses releases sur les phases du WBS (« Fin de PHASE-22 ») ; le WBS est construit
  par lots dans l'ordre de `wbs_decoupe.GROUPES`, où `automatisation` (flows) précédait `apex` (199 : flows en
  PHASE-12–22, Apex en PHASE-23–31).
- **Correctif par construction** : `apex` avant `automatisation` ; `automation_design.platform_events` passe au
  groupe du modèle de données (un trigger Apex s'y abonne : éviter l'inversion inverse). Titres de groupes précisés.
- **Preuve (exécuté)** : `tests/test_arvelle_5_ordre_apex_flows.py` ; sur la conception 1262 (hors ligne) : lots
  `modele_donnees, securite, apex×3, automatisation×4, interface, transverse`.
- **Régression introduite par mon premier jet, trouvée et corrigée (commit `2674c25`)** : la répartition des écarts
  entre lots départageait les égalités par l'ordre des groupes ; avec l'Apex avant les flows, 4 écarts AUTOMATION de
  la fixture 196 (GAP-001-42, 46, 51, 55) passaient du lot de flows au lot Apex. Désormais, à égalité, le lot du
  groupe désigné par la catégorie de l'écart l'emporte. Test rouge puis vert, contrôle négatif (le score le plus haut
  gagne toujours). Effet voulu : GAP-001-75 (UI, « Développer le LWC ») passe du lot de flows au lot interface.
- **Références à l'octet recapturées (commit `7ba775b`)** : `wbs_lots_reference_prompts.json` et
  `parallele_sds_reference_requetes.json`. Preuve que l'écart vient du seul `wbs_decoupe.py` : base + nouveau
  `wbs_decoupe.py` seul → les 4 mêmes échecs ; HEAD + ancien `wbs_decoupe.py` → 9 verts. Après recapture : seules
  les entrées `wbs` de la référence parallèle changent ; blocs communs des lots identiques à l'octet. Le mode
  d'écriture de `test_wbs_lots_partie_commune` enregistrait `sha(p)` alors que le test relit `sha(ordre_avant(p))`
  (identiques seulement sur le code d'avant le marqueur) : corrigé.
- **Non prouvé** : que Jordan suive cet ordre de bout en bout (il lit le WBS produit par le modèle) — à observer au
  test de bout en bout.

### Point 6 — section 1.2 : le brief restitué

- **Cause (lu, fixture du brief réel du projet 139)** : `_parse_initial_needs` ne retenait que les puces ; le brief
  Arvelle écrit ses besoins en lignes simples sous « Besoins : ». Seules les trois lignes de contexte (puces)
  passaient.
- **Constat infirmé** : « Secteur : Logistique » n'est pas un défaut de code ; c'est la valeur choisie dans
  l'assistant de création (liste fermée de `ProjectWizard.tsx`).
- **Correctif** : les lignes non vides sous « Besoins : » (jusqu'au titre suivant) sont des besoins ; puces inchangées.
- **Preuve (exécuté)** : `tests/test_arvelle_6_brief_section_1_2.py` + rendu 199 : **3 → 11 lignes** (3 de contexte
  + 8 besoins).

### Point 7 — index 3.1 jusqu'à UC-031-05

- **Cause (lu, constaté en base)** : BR par lots de 2, 31 BR → BR-031 seul, mode « une exigence », où le modèle
  n'écrit pas `parent_br`. `deliverable_items.parent_ref` vaut BR-031, mais `collect_use_cases` et `_get_use_cases`
  ne lisaient que le contenu. Pas de borne ni de décalage d'une unité.
- **Correctif** : à l'écriture, `parent_br` manquant = l'exigence du lot si elle est seule, ou celle que désigne
  l'identifiant (UC-031-xx → BR-031) si elle est dans le lot ; sinon rien n'est deviné (erreur au journal). À la
  lecture : `parent_ref` seulement s'il est cohérent avec l'identifiant.
- **Preuve (exécuté)** : `tests/test_arvelle_7_uc_sans_br.py` (contrôles négatifs : identifiant sans BR,
  `parent_ref` incohérent) ; rendu 199 : 3.1 passe de **71 UC (dernier UC-030-04) à 76 (dernier UC-031-05)**.
  Le titre « BR non renseigné » du digest 4.1 vient du modèle sur l'entrée d'alors : il disparaîtra à la prochaine
  exécution (non prouvable hors ligne).

### Point 9 — finitions de l'assemblage

- 7.4 (`gap.risk_areas`) : risques en chaînes → une colonne ; risques structurés → domaine / gravité / description.
- 10.4 : plan de communication (`timing`, `audience` si présent, `channel`, `content`|`message`), KPI
  (`metric`|`kpi`|`name`, `target`, `frequency` si présent, `measurement`|`method`) ; « Canal », « Contenu » au catalogue FR.
- Statut : `build_sds(execution_id, statut_document=…)` ; `write_sds` (phase 5) rend le document au statut
  `WAITING_SDS_VALIDATION` (« EN RELECTURE ») au lieu de celui de l'exécution (RUNNING, « EN COURS »). Valeur inconnue
  refusée. Décision prise seul : un document produit en phase 5 part en relecture ; le rendu à la demande
  (`sds_versions`, routes d'export) garde le statut réel de l'exécution.
- Mermaid : filtres `mermaid_id` (ASCII, `[A-Za-z0-9_]`, préfixe `n_` si l'identifiant ne commence pas par une
  lettre) et `mermaid_label` (guillemets neutralisés), appliqués aux **trois organigrammes produits par gabarit**
  (12.1, 12.3, 9.8). L'ERD (6.1) est un texte écrit par Marcus, non généré : non réécrit ; ses identifiants sont
  valides sur la 199 (vérifié, 0 entité invalide).
- **Preuve (exécuté)** : `tests/test_arvelle_9_finition_assemblage.py` ; rendu 199 stocké (1270) contre rendu après
  (`preuves-correctifs-arvelle/rendu_199_stocke_vs_apres.txt`) : statut EN COURS → EN RELECTURE ; 12.1 : 2 nœuds
  invalides → 0 ; 7.4 : 14 cellules vides sur 21 → 0 sur 7 ; 10.4 : 30 vides sur 50 → 0 sur 42.
- Test existant adapté : `test_vague2_c_gl12_gabarit_sds.py` déclare les filtres de son rendu sans base ; les deux
  nouveaux filtres y sont ajoutés (sans cela : « No filter named mermaid_id »).

### 1.10 Rouges puis verts

Exécuté. Base : copie détachée propre `/tmp/csa/rouge` à `d6044b5`, seuls les nouveaux tests et la fixture copiés ;
après : l'arbre de travail. Commande : `python -m pytest tests/test_arvelle_*.py -q -p no:cacheprovider -rA`
(base de test hermétique).

| Point | Fichier de test | Base (d6044b5) | Après |
|---|---|---|---|
| 1 | `test_arvelle_1_juge_routeur.py` | 8 rouges / 8 | 8 verts |
| 2 | `test_arvelle_2_couverture.py` | 6 rouges, 3 contrôles négatifs verts | 9 verts |
| 3 | `test_arvelle_3_annexe_a.py` | 1 rouge | 1 vert |
| 4 | `test_arvelle_4_perimetre_gap_wbs.py` | 3 rouges, 1 contrôle négatif vert | 4 verts |
| 5 | `test_arvelle_5_ordre_apex_flows.py` | 2 rouges, 1 contrôle négatif vert | 3 verts |
| 6 | `test_arvelle_6_brief_section_1_2.py` | 1 rouge, 2 contrôles verts | 3 verts |
| 7 | `test_arvelle_7_uc_sans_br.py` | 4 rouges | 4 verts |
| 9 | `test_arvelle_9_finition_assemblage.py` | 8 rouges (variante, voir ci-dessous) | 8 verts |
| 5 bis | égalité des écarts (+2 tests, même fichier) | rouge contre `8cb6514` (mon premier jet), vert sur `d6044b5` ; contrôle négatif vert | 2 verts |
| | **Total** | **33 rouges, 7 verts** (40 tests d'origine) | **42 verts** (dans la suite finale) |

Les rouges ont été relus un par un (`--tb=line`) : chacun échoue sur l'assertion du défaut ou sur l'absence de la
nouvelle interface (`evaluer_sds(execution_id=…)`, `brs_du_lot`, `_entree_gap`, `statut_couverture`, `mermaid_id`).
Point 9 : sur la base, l'absence du filtre `mermaid_id` faisait échouer l'installation des tests 7.4 et 10.4 avant
leur assertion ; ils ont été rejoués sur la base avec des filtres neutres (variante locale, non commitée) : 8 rouges,
chacun sur le défaut (nœuds `DEV (DEV_Raj, …)`, cellules « — » et vides en 7.4, contenu absent en 10.4, statut).

Défauts de mes propres tests trouvés en route, corrigés avant les commits : fixtures du point 9 aux mauvaises clés
(`risks` au lieu de `risk_areas`, `change_management` au lieu de `adoption_plan`, contexte devops incomplet) ;
assertion du point 1 sur le mot « plafond » alors que l'avis de repli dit « montant accepté atteint » (comportement
correct, assertion fausse) ; un test 7.4 nommé « contrôle négatif » était rouge sur la base : renommé
`test_7_4_risques_structures_trois_colonnes_remplies` (ce n'est pas un contrôle négatif).

---

## 2. Point 8 — diagnostic seulement (non implémenté)

- **Ce qu'Elena reçoit (lu dans `app/services/elena_decoupe.py` et dans le prompt du lot 11 de la 199)** : les UC
  complets d'Olivia (anciens noms et comportements : « Reportée », WorkOrder, Asset…) ; de l'architecture, le seul
  `data_model` allégé (objets, champs, picklists, sans descriptions), **sans** `architecture_decisions` ni tables
  `remplace` ; la traçabilité des UC du lot ; pour les autres sections, flows compris, **un index de noms seulement**.
  Elle teste donc ce que disent les UC, faute de voir ce que la conception a retenu.
- **Proposition pour Sam** : ajouter aux lots d'Elena (1) les tables `remplace` des AD (≈ 11 031 caractères en
  compact), (2) le détail des flows cités par la traçabilité des UC du lot (les 43 flows complets font ≈ 101 808
  caractères : à filtrer par lot), (3) une consigne : tester la conception, et lister à part les comportements des
  UC absents de la conception au lieu de les tester.
- **Pourquoi non implémenté** : l'effet ne se prouve que par un appel au modèle (interdit ici). Le changement de
  prompt est contenu, mais un test hors ligne ne prouverait que la présence du texte, pas la correction du défaut.

---

## 3. Constats infirmés ou nuancés

- Point 6 : le « secteur faux » est la valeur saisie dans l'assistant (liste fermée), pas un défaut de la chaîne.
- Point 7 : pas de borne ni de décalage d'une unité ; c'est l'exigence absente des UC du dernier lot.
- Point 4 : pas de « nombre de BR » passé au WBS ; aucun total n'était passé du tout (et seulement 10 UC).
- Point 2 : le 88 % du rapport 1263 inclut les levées par le modèle ; le score programmatique est 86,4 %.

---

## 4. Erreurs de raisonnement du modèle (hors périmètre, non corrigées)

Relevées dans la revue 1271, non traitées ici :
- double facturation possible : `Date_Derniere_Facturation__c` non utilisée par `MonthlyInvoiceBatch` ;
- deux logiques de franchise non réconciliées ;
- WorkOrder écarté à tort « faute de FSL » ;
- volumétries incohérentes entre sections ;
- MFA réservée aux administrateurs ;
- `Numero_Permis__c` absent de l'historique des champs ;
- métadonnées d'intégration absurdes en 6.9 ;
- délai d'alerte 7 jours contre 30 ; alertes adressées au gestionnaire de flotte au lieu du chef d'agence ;
- règle C1 contredite ; API 67.0 contre v62.0 ;
- Emma a répondu « manquant » pour des éléments présents (en partie levé désormais par le statut « remplace »).

---

## 5. Ce qui change dans les requêtes envoyées aux modèles (pour le test de bout en bout)

1. **Juge de qualité** : passe par le routeur, avec l'outil `evaluation_sds` (`tool_choice: auto`), `max_tokens`
   32 000, modèle `DH_PORTE_QUALITE_MODELE` ; journalisé, débité, soumis au consentement Opus (repli Sonnet annoncé
   au plafond, voir point 1). Même grille et même texte de SDS qu'avant.
2. **Emma `fix_instructions`** et **Marcus `answer_question`** : une option « remplace » (avec `remplace_par`)
   s'ajoute à « present » / « manquant » / « ne_sais_pas ».
3. **Marcus `gap`** : ligne « **Scope: N use cases, M business requirements.** » en tête du contexte des UC ;
   tous les UC listés (plus de `[:10]`) ; au chemin de reprise après la porte d'architecture, digest d'Emma,
   exigences et tous les UC (au lieu de 50 UC seuls). Prompt plus long (199 : 476 702 → 490 444 caractères).
4. **WBS** : ordre des lots changé (Apex avant flows ; événements de plateforme avec le modèle de données), titres
   de groupes précisés, et à égalité de score un écart va au lot de sa catégorie → les prompts des lots changent de
   contenu et d'ordre (blocs communs inchangés à l'octet).
5. **Phase 5** : plus d'appels `sds_uc_batch` (4 sur la 199 : 2 Opus, 2 Sonnet).
6. Olivia : inchangé (le `parent_br` manquant est complété après coup, sans changer le prompt).

---

## 6. Ouvert

- Les 21 manques restants (§ point 2) : renommages sémantiques à déclarer par le modèle (« remplace ») ; vrais
  manques à confirmer par Sam.
- `wbs_decoupe.SPECS_ELEMENTS` ne lit pas `automation_design.prompt_templates` ni `agentforce_agents` : aucun lot
  Agentforce sur la 199 (ordre des lots ci-dessus). Non corrigé (hors des 9 points).
- Noms d'avant consolidation dans 3.1, 4.x et 11.2 (contenus d'Olivia, d'Emma, d'Elena) : relève du point 8 et d'un
  éventuel alignement des UC après architecture.
- Ordre des releases de Jordan : prouvé seulement sur l'ordre des lots du WBS.
- Juge et consentement Opus : décision de Sam (point 1).

- Code sans appelant en phase 5 depuis le point 3 : `generate_uc_section_batched` (et `_contexte_projet_section3`
  de l'orchestrateur, correctif A du 11/12). Non démonté pour garder le correctif minimal ; à démonter si Sam
  confirme le retrait de l'annexe.

## 7. Non fait, et pourquoi

- Point 8 : non implémenté (preuve impossible sans appel au modèle) — proposition au §2.
- Aucun rejeu réel de la phase 5 ni du gap : interdit (0 appel Anthropic).
- ERD : non assaini (texte du modèle, analyse risquée ; valide sur la 199).
- Fusion dans le studio : à faire par Claude après vérification (décision de Sam).
