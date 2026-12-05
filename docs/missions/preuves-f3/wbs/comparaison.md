# Comparaison des WBS — sortie brute de comparer_wbs.py

| critère | bolt_decoupe_filtre | bolt_decoupe_brut | opus_128k_tronque | sonnet_64k_tronque_0512 |
|---|---|---|---|---|
| tâches | 232 | 240 | 44 | 23 |
| phases | 6 | 6 | 5 | 3 |
| composants couverts / 172 | 172 (100 %) | 172 (100 %) | 171 (99 %) | 76 (44 %) |
| — donnees | 19/19 | 19/19 | 19/19 | 19/19 |
| — securite | 42/42 | 42/42 | 42/42 | 28/42 |
| — automatisations | 56/56 | 56/56 | 55/56 | 28/56 |
| — agentforce | 17/17 | 17/17 | 17/17 | 0/17 |
| — interface | 38/38 | 38/38 | 38/38 | 1/38 |
| — Flow | 21/21 | 21/21 | 21/21 | 6/21 |
| — ApexClass | 12/12 | 12/12 | 12/12 | 3/12 |
| — ApexTrigger | 3/3 | 3/3 | 3/3 | 3/3 |
| — PermissionSet | 11/11 | 11/11 | 11/11 | 1/11 |
| — GenAiPromptTemplate | 3/3 | 3/3 | 3/3 | 0/3 |
| — LWC | 3/3 | 3/3 | 3/3 | 0/3 |
| — FlexiPage | 6/6 | 6/6 | 6/6 | 0/6 |
| — Report | 13/13 | 13/13 | 13/13 | 0/13 |
| dépendances déclarées | 940 | 820 | 124 | 47 |
| dépendances vers un id inconnu | 0 | 0 | 0 | 0 |
| auto-dépendances | 0 | 0 | 0 | 0 |
| cycles (composantes) | 0 | 0 | 0 | 0 |
| violations de l'ordre du BUILD | 266 | 184 | 25 | 6 |
| références implicites satisfaites | 229/290 (79 %) | 258/329 (78 %) | 157/179 (88 %) | 51/62 (82 %) |
| attribution non conforme à la table | 0 | 0 | 5 | 1 |
| types inconnus du BUILD | 0 | 0 | 0 | 0 |
| agents | Aisha=2, Diego=23, Elena=60, Jordan=6, Lucas=3, Raj=135, Zara=3 | Aisha=2, Diego=23, Elena=60, Jordan=6, Lucas=3, Raj=142, Zara=4 | Aisha=4, Diego=10, Elena=2, Jordan=1, Marcus=1, Raj=22, Zara=4 | Aisha=1, Diego=6, Elena=1, Jordan=1, Raj=14 |
| tâches par phase BUILD (1..6) | {1: 31, 2: 83, 3: 11, 4: 39, 5: 38, 6: 30} | {1: 31, 2: 83, 3: 15, 4: 41, 5: 40, 6: 30} | {1: 11, 2: 12, 3: 5, 4: 10, 5: 3, 6: 3} | {1: 6, 2: 8, 3: 2, 4: 4, 5: 2, 6: 1} |

## bolt_decoupe_filtre — détails

Composants manquants : aucun

Violations de l'ordre du BUILD : TASK-040 (BUILD 1, dev_data_model) -> TASK-039 (BUILD 2, dev_apex); TASK-078 (BUILD 4, dev_validation) -> TASK-043 (BUILD 5, setup_permissions); TASK-079 (BUILD 4, dev_validation) -> TASK-051 (BUILD 5, setup_permissions); TASK-081 (BUILD 4, dev_flow) -> TASK-069 (BUILD 5, config_sharing); TASK-081 (BUILD 4, dev_flow) -> TASK-070 (BUILD 5, config_sharing); TASK-081 (BUILD 4, dev_flow) -> TASK-071 (BUILD 5, config_sharing); TASK-081 (BUILD 4, dev_flow) -> TASK-072 (BUILD 5, config_sharing); TASK-081 (BUILD 4, dev_flow) -> TASK-073 (BUILD 5, config_sharing); TASK-081 (BUILD 4, dev_flow) -> TASK-074 (BUILD 5, config_sharing); TASK-082 (BUILD 4, dev_flow) -> TASK-077 (BUILD 5, setup_permissions); TASK-083 (BUILD 4, dev_flow) -> TASK-069 (BUILD 5, config_sharing); TASK-083 (BUILD 4, dev_flow) -> TASK-070 (BUILD 5, config_sharing); TASK-083 (BUILD 4, dev_flow) -> TASK-071 (BUILD 5, config_sharing); TASK-083 (BUILD 4, dev_flow) -> TASK-072 (BUILD 5, config_sharing); TASK-083 (BUILD 4, dev_flow) -> TASK-073 (BUILD 5, config_sharing); TASK-083 (BUILD 4, dev_flow) -> TASK-074 (BUILD 5, config_sharing); TASK-085 (BUILD 4, dev_flow) -> TASK-069 (BUILD 5, config_sharing); TASK-085 (BUILD 4, dev_flow) -> TASK-070 (BUILD 5, config_sharing); TASK-085 (BUILD 4, dev_flow) -> TASK-071 (BUILD 5, config_sharing); TASK-085 (BUILD 4, dev_flow) -> TASK-072 (BUILD 5, config_sharing); TASK-085 (BUILD 4, dev_flow) -> TASK-073 (BUILD 5, config_sharing); TASK-085 (BUILD 4, dev_flow) -> TASK-074 (BUILD 5, config_sharing); TASK-086 (BUILD 4, dev_flow) -> TASK-041 (BUILD 5, config_profiles); TASK-086 (BUILD 4, dev_flow) -> TASK-042 (BUILD 5, config_sharing); TASK-086 (BUILD 4, dev_flow) -> TASK-045 (BUILD 5, config_profiles) … (+241)

Cycles : aucun

Dépendances inconnues : aucune

Références implicites non satisfaites (exemples) : TASK-002 nomme Support_General (construit par TASK-073) sans en dépendre; TASK-003 nomme Support_General (construit par TASK-073) sans en dépendre; TASK-011 nomme Support_Facturation (construit par TASK-069) sans en dépendre; TASK-011 nomme Support_Incident_Technique (construit par TASK-070) sans en dépendre; TASK-011 nomme Support_Question_Produit (construit par TASK-071) sans en dépendre; TASK-011 nomme Support_Demande_Commerciale (construit par TASK-072) sans en dépendre; TASK-011 nomme Support_General (construit par TASK-073) sans en dépendre; TASK-011 nomme Support_Escalade (construit par TASK-064, TASK-074) sans en dépendre; TASK-019 nomme ResponseProposalAction (construit par TASK-105, TASK-127) sans en dépendre; TASK-021 nomme Bypass_GDPR_Validation (construit par TASK-043, TASK-053, TASK-055) sans en dépendre; TASK-021 nomme Prevent_Edit_Anonymized_Case (construit par TASK-078) sans en dépendre; TASK-021 nomme CaseAnonymizationBatch (construit par TASK-108, TASK-113, TASK-114) sans en dépendre

Attribution non conforme : aucune

Types inconnus du BUILD : aucun

Tâches Agentforce (type, agent, phase BUILD) : TASK-019 dev_data_model Raj -> BUILD 1; TASK-020 dev_data_model Raj -> BUILD 1; TASK-045 config_profiles Raj -> BUILD 5; TASK-050 setup_permissions Raj -> BUILD 5; TASK-057 setup_permissions Raj -> BUILD 5; TASK-058 setup_permissions Raj -> BUILD 5; TASK-059 setup_permissions Raj -> BUILD 5; TASK-083 dev_flow Raj -> BUILD 4; TASK-086 dev_flow Raj -> BUILD 4; TASK-090 dev_flow Raj -> BUILD 4; TASK-093 dev_flow Raj -> BUILD 4; TASK-096 dev_flow Raj -> BUILD 4; TASK-104 dev_apex Diego -> BUILD 2; TASK-105 dev_apex Diego -> BUILD 2; TASK-106 dev_apex Diego -> BUILD 2; TASK-120 dev_flow Raj -> BUILD 4; TASK-121 dev_flow Raj -> BUILD 4; TASK-122 dev_flow Raj -> BUILD 4; TASK-123 dev_apex Diego -> BUILD 2; TASK-124 dev_apex Diego -> BUILD 2; TASK-125 dev_flow Raj -> BUILD 4; TASK-126 dev_flow Raj -> BUILD 4; TASK-127 dev_apex Diego -> BUILD 2; TASK-128 dev_apex Diego -> BUILD 2; TASK-129 dev_apex Diego -> BUILD 2; TASK-130 dev_apex Diego -> BUILD 2; TASK-131 dev_apex Diego -> BUILD 2; TASK-132 dev_apex Diego -> BUILD 2; TASK-133 dev_apex Diego -> BUILD 2; TASK-134 dev_apex Diego -> BUILD 2; TASK-135 config_profiles Raj -> BUILD 5; TASK-149 dev_flow Raj -> BUILD 4


## bolt_decoupe_brut — détails

Composants manquants : aucun

Violations de l'ordre du BUILD : TASK-011 (BUILD 1, dev_data_model) -> TASK-026 (BUILD 5, config_profiles); TASK-037 (BUILD 4, dev_flow) -> TASK-026 (BUILD 5, config_profiles); TASK-040 (BUILD 1, dev_data_model) -> TASK-039 (BUILD 2, dev_apex); TASK-078 (BUILD 4, dev_validation) -> TASK-043 (BUILD 5, setup_permissions); TASK-079 (BUILD 4, dev_validation) -> TASK-051 (BUILD 5, setup_permissions); TASK-081 (BUILD 4, dev_flow) -> TASK-026 (BUILD 5, config_profiles); TASK-082 (BUILD 4, dev_flow) -> TASK-077 (BUILD 5, setup_permissions); TASK-083 (BUILD 4, dev_flow) -> TASK-026 (BUILD 5, config_profiles); TASK-085 (BUILD 4, dev_flow) -> TASK-026 (BUILD 5, config_profiles); TASK-086 (BUILD 4, dev_flow) -> TASK-027 (BUILD 5, config_profiles); TASK-089 (BUILD 4, dev_flow) -> TASK-076 (BUILD 5, setup_permissions); TASK-094 (BUILD 4, dev_flow) -> TASK-043 (BUILD 5, setup_permissions); TASK-101 (BUILD 2, dev_apex) -> TASK-076 (BUILD 5, setup_permissions); TASK-105 (BUILD 2, dev_apex) -> TASK-092 (BUILD 4, dev_flow); TASK-107 (BUILD 2, dev_apex) -> TASK-029 (BUILD 3, config_layouts); TASK-108 (BUILD 2, dev_apex) -> TASK-043 (BUILD 5, setup_permissions); TASK-109 (BUILD 1, dev_data_model) -> TASK-088 (BUILD 4, dev_flow); TASK-110 (BUILD 1, dev_data_model) -> TASK-087 (BUILD 4, dev_flow); TASK-115 (BUILD 2, test_unit) -> TASK-036 (BUILD 4, dev_flow); TASK-116 (BUILD 4, dev_validation) -> TASK-053 (BUILD 5, setup_permissions); TASK-118 (BUILD 4, dev_flow) -> TASK-026 (BUILD 5, config_profiles); TASK-118 (BUILD 4, dev_flow) -> TASK-077 (BUILD 5, setup_permissions); TASK-121 (BUILD 4, dev_flow) -> TASK-027 (BUILD 5, config_profiles); TASK-130 (BUILD 2, dev_apex) -> TASK-125 (BUILD 4, dev_flow); TASK-130 (BUILD 2, dev_apex) -> TASK-126 (BUILD 4, dev_flow) … (+159)

Cycles : aucun

Dépendances inconnues : aucune

Références implicites non satisfaites (exemples) : TASK-002 nomme Support_General (construit par TASK-073) sans en dépendre; TASK-003 nomme Support_General (construit par TASK-073) sans en dépendre; TASK-011 nomme Support_Facturation (construit par TASK-069) sans en dépendre; TASK-011 nomme Support_Incident_Technique (construit par TASK-070) sans en dépendre; TASK-011 nomme Support_Question_Produit (construit par TASK-071) sans en dépendre; TASK-011 nomme Support_Demande_Commerciale (construit par TASK-072) sans en dépendre; TASK-011 nomme Support_General (construit par TASK-073) sans en dépendre; TASK-011 nomme Support_Escalade (construit par TASK-064, TASK-074) sans en dépendre; TASK-019 nomme ResponseProposalAction (construit par TASK-105, TASK-127) sans en dépendre; TASK-021 nomme Bypass_GDPR_Validation (construit par TASK-043, TASK-053, TASK-055) sans en dépendre; TASK-021 nomme Prevent_Edit_Anonymized_Case (construit par TASK-022, TASK-078) sans en dépendre; TASK-021 nomme CaseAnonymizationBatch (construit par TASK-108, TASK-113, TASK-114) sans en dépendre

Attribution non conforme : aucune

Types inconnus du BUILD : aucun

Tâches Agentforce (type, agent, phase BUILD) : TASK-019 dev_data_model Raj -> BUILD 1; TASK-020 dev_data_model Raj -> BUILD 1; TASK-027 config_profiles Raj -> BUILD 5; TASK-045 config_profiles Raj -> BUILD 5; TASK-050 setup_permissions Raj -> BUILD 5; TASK-057 setup_permissions Raj -> BUILD 5; TASK-058 setup_permissions Raj -> BUILD 5; TASK-059 setup_permissions Raj -> BUILD 5; TASK-083 dev_flow Raj -> BUILD 4; TASK-086 dev_flow Raj -> BUILD 4; TASK-090 dev_flow Raj -> BUILD 4; TASK-093 dev_flow Raj -> BUILD 4; TASK-096 dev_flow Raj -> BUILD 4; TASK-104 dev_apex Diego -> BUILD 2; TASK-105 dev_apex Diego -> BUILD 2; TASK-106 dev_apex Diego -> BUILD 2; TASK-120 dev_flow Raj -> BUILD 4; TASK-121 dev_flow Raj -> BUILD 4; TASK-122 dev_flow Raj -> BUILD 4; TASK-123 dev_apex Diego -> BUILD 2; TASK-124 dev_apex Diego -> BUILD 2; TASK-125 dev_flow Raj -> BUILD 4; TASK-126 dev_flow Raj -> BUILD 4; TASK-127 dev_apex Diego -> BUILD 2; TASK-128 dev_apex Diego -> BUILD 2; TASK-129 dev_apex Diego -> BUILD 2; TASK-130 dev_apex Diego -> BUILD 2; TASK-131 dev_apex Diego -> BUILD 2; TASK-132 dev_apex Diego -> BUILD 2; TASK-133 dev_apex Diego -> BUILD 2; TASK-134 dev_apex Diego -> BUILD 2; TASK-135 config_profiles Raj -> BUILD 5; TASK-149 dev_flow Raj -> BUILD 4


## opus_128k_tronque — détails

Composants manquants : C112 EmailServicesAddress DH_Support_EmailToCase

Violations de l'ordre du BUILD : TASK-004 (BUILD 1, dev_data_model) -> TASK-001 (BUILD 6, doc_technical); TASK-004 (BUILD 1, dev_data_model) -> TASK-002 (BUILD 6, deploy_prepare); TASK-009 (BUILD 1, dev_data_model) -> TASK-001 (BUILD 6, doc_technical); TASK-012 (BUILD 4, dev_validation) -> TASK-011 (BUILD 5, setup_permissions); TASK-013 (BUILD 1, dev_data_model) -> TASK-002 (BUILD 6, deploy_prepare); TASK-015 (BUILD 3, config_layouts) -> TASK-014 (BUILD 5, config_sharing); TASK-016 (BUILD 4, dev_flow) -> TASK-014 (BUILD 5, config_sharing); TASK-017 (BUILD 4, dev_flow) -> TASK-014 (BUILD 5, config_sharing); TASK-019 (BUILD 1, dev_data_model) -> TASK-018 (BUILD 4, dev_flow); TASK-020 (BUILD 2, dev_apex) -> TASK-018 (BUILD 4, dev_flow); TASK-021 (BUILD 2, dev_apex) -> TASK-011 (BUILD 5, setup_permissions); TASK-023 (BUILD 2, dev_apex) -> TASK-015 (BUILD 3, config_layouts); TASK-024 (BUILD 2, dev_apex) -> TASK-018 (BUILD 4, dev_flow); TASK-027 (BUILD 4, dev_flow) -> TASK-011 (BUILD 5, setup_permissions); TASK-029 (BUILD 2, dev_apex) -> TASK-026 (BUILD 4, dev_flow); TASK-030 (BUILD 2, dev_apex) -> TASK-027 (BUILD 4, dev_flow); TASK-033 (BUILD 4, dev_flow) -> TASK-011 (BUILD 5, setup_permissions); TASK-034 (BUILD 2, dev_apex) -> TASK-015 (BUILD 3, config_layouts); TASK-037 (BUILD 3, dev_lwc) -> TASK-035 (BUILD 4, dev_flow); TASK-038 (BUILD 3, dev_lwc) -> TASK-035 (BUILD 4, dev_flow); TASK-040 (BUILD 3, dev_lwc) -> TASK-039 (BUILD 6, config_reports); TASK-041 (BUILD 3, dev_lwc) -> TASK-036 (BUILD 5, config_profiles); TASK-041 (BUILD 3, dev_lwc) -> TASK-039 (BUILD 6, config_reports); TASK-042 (BUILD 2, dev_apex) -> TASK-012 (BUILD 4, dev_validation); TASK-042 (BUILD 2, dev_apex) -> TASK-036 (BUILD 5, config_profiles)

Cycles : aucun

Dépendances inconnues : aucune

Références implicites non satisfaites (exemples) : TASK-003 nomme DH_Responsable_Support (construit par TASK-011, TASK-014) sans en dépendre; TASK-003 nomme Lead_VR_Protect_Qualification (construit par TASK-012) sans en dépendre; TASK-007 nomme DH_Support_Manager (construit par TASK-036) sans en dépendre; TASK-008 nomme dhAiProposalPanel (construit par TASK-037, TASK-041) sans en dépendre; TASK-009 nomme Support_Facturation (construit par TASK-014) sans en dépendre; TASK-009 nomme Support_Incident_Technique (construit par TASK-014) sans en dépendre; TASK-009 nomme Support_Question_Produit (construit par TASK-014) sans en dépendre; TASK-009 nomme Support_Demande_Commerciale (construit par TASK-014) sans en dépendre; TASK-009 nomme Support_General (construit par TASK-014) sans en dépendre; TASK-009 nomme Support_Escalade (construit par TASK-011, TASK-014) sans en dépendre; TASK-009 nomme AIGuardrailValidator (construit par TASK-029) sans en dépendre; TASK-011 nomme Case_Share_Escalation_Queue_Managers (construit par TASK-014) sans en dépendre

Attribution non conforme : TASK-001 doc_technical -> Marcus (attendu Lucas); TASK-003 dev_data_model -> Aisha (attendu Raj); TASK-013 dev_data_model -> Aisha (attendu Raj); TASK-019 dev_data_model -> Aisha (attendu Raj); TASK-044 dev_data_model -> Aisha (attendu Raj)

Types inconnus du BUILD : aucun

Tâches Agentforce (type, agent, phase BUILD) : TASK-027 dev_flow Raj -> BUILD 4; TASK-028 dev_apex Diego -> BUILD 2; TASK-029 dev_apex Diego -> BUILD 2; TASK-030 dev_apex Diego -> BUILD 2; TASK-031 dev_flow Raj -> BUILD 4; TASK-032 dev_flow Raj -> BUILD 4; TASK-035 dev_flow Raj -> BUILD 4; TASK-036 config_profiles Raj -> BUILD 5; TASK-041 dev_lwc Zara -> BUILD 3


## sonnet_64k_tronque_0512 — détails

Composants manquants : C031 PermissionSet DH_Support_Agent, C032 PermissionSet DH_Support_Manager, C033 PermissionSet DH_Knowledge_Reader, C034 PermissionSet DH_Knowledge_Author, C035 PermissionSet DH_Sales_Case_Reader, C036 PermissionSet DH_Agentforce_Support_Agent, C037 PermissionSet DH_GDPR_Batch_Runner, C038 PermissionSet DH_Lead_Qualification_Bypass, C039 PermissionSet DH_Email_To_Case_Context, C041 PermissionSet DH_Agentforce_Admin, C042 PermissionSetGroup DH_PSG_Support_Agent, C043 PermissionSetGroup DH_PSG_Support_Manager, C044 PermissionSetGroup DH_PSG_Sales_Reader, C045 PermissionSetGroup DH_PSG_Support_Admin, C070 Flow DH_Case_BeforeUpdate_Tracking, C071 Flow DH_Case_AfterInsert_Followup, C074 Flow DH_AI_Generate_Draft, C075 Flow DH_AI_Draft_Request_Subscriber, C076 Flow DH_Send_Block_Log_Subscriber, C077 Flow DH_Validate_AI_Response, C078 Flow DH_Regenerate_AI_Proposal, C079 Flow DH_Summarize_Case, C080 Flow DH_Agent_Get_Case_Context, C081 Flow DH_Agent_Record_Topic, C082 Flow DH_AI_Forbidden_Commitment_Escalation, C083 Flow DH_Prompt_Language_Instruction, C084 Flow DH_Link_Contact_Manually, C085 Flow DH_AI_Stuck_Draft_Cleanup, C088 Flow DH_Case_Offer_Priority_Assignment, C094 ApexClass KnowledgeSearchAction, C095 ApexClass CustomerOfferAction, C096 ApexClass ResponseProposalAction, C097 ApexClass AIGuardrailValidator, C098 ApexClass CaseClassificationAction, C099 ApexClass AIProposalHashAction, C100 ApexClass CaseEmailDefaultsHandler, C101 ApexClass CaseAnonymizationBatch, C102 ApexClass CaseAnonymizationScheduler, C105 ScheduledJob CaseAnonymizationScheduler, C106 ScheduledJob CaseAnonymizationBatch, C107 ScheduledJob DH_AI_Stuck_Draft_Cleanup, C112 EmailServicesAddress DH_Support_EmailToCase, C118 GenAiPromptTemplate DH_Case_Summary, C119 GenAiPromptTemplate DH_Draft_Reply, C120 GenAiPromptTemplate DH_Case_Classification, C121 GenAiFunction Lire_Offre_Client, C122 GenAiFunction Rechercher_Articles_Knowledge, C123 GenAiFunction Recuperer_Contexte_Requete, C124 GenAiFunction Rediger_Proposition, C125 GenAiFunction Enregistrer_Proposition_Reponse, C126 GenAiFunction Escalader_Engagement_Interdit, C127 GenAiFunction Enregistrer_Sujet_Actif, C128 GenAiPlugin DH_Topic_Facturation, C129 GenAiPlugin DH_Topic_Incident_Technique, C130 GenAiPlugin DH_Topic_Question_Produit, C131 GenAiPlugin DH_Topic_Demande_Commerciale, C132 GenAiPlannerBundle DH_Support_Agent, C133 AiAuthoringBundle DH_Support_Agent, C134 AiEvaluationDefinition DH_Support_Agent_Tests, C136 LightningApp DH_Support_Admin, C137 FlexiPage DH_Case_Record_Page, C138 FlexiPage DH_Case_Sales_Record_Page, C139 FlexiPage DH_Support_Home, C140 FlexiPage DH_Case_Routing_Rule_Record_Page, C141 FlexiPage DH_Knowledge_Record_Page, C142 FlexiPage DH_AI_Guardrail_Violation_Record_Page, C143 LWC dhAiProposalPanel, C144 LWC dhCaseAlertsBanner, C145 LWC dhAiAdoptionTile, C146 QuickAction Case.DH_Validate_AI_Response, C147 QuickAction Case.DH_Regenerate_AI_Proposal, C148 QuickAction Case.DH_Summarize_Case, C149 QuickAction Case.DH_Link_Contact, C150 QuickAction Case.SendEmail, C151 ReportType DH_Cases_With_Milestones, C152 ReportType DH_Cases_With_SLA_Breaches, C153 ReportType DH_Guardrail_Violations, C154 Report DH_Open_Cases_By_Queue_Offer, C155 Report DH_SLA_Performance_By_Offer, C156 Report DH_Avg_First_Response_Time, C157 Report DH_Cases_By_Category_30D, C158 Report DH_AI_Acceptance_Rate, C159 Report DH_Routing_Accuracy, C160 Report DH_Cases_To_Link, C161 Report DH_SLA_Breaches_By_Offer_Queue, C162 Report DH_AI_Classification_Accuracy, C163 Report DH_AI_Guardrail_Violations, C164 Report DH_AI_Send_Blocks, C165 Report DH_GDPR_Anonymization_Log, C166 Report DH_Sales_Requests_Open, C167 Dashboard DH_Support_Dashboard, C168 Dashboard DH_AI_Compliance_Dashboard, C169 ListView DH_Cases_To_Link, C170 ListView DH_Sales_Requests, C171 ListView DH_AI_Pending_Validation, C172 ListView DH_Escalated

Violations de l'ordre du BUILD : TASK-010 (BUILD 4, dev_validation) -> TASK-008 (BUILD 5, setup_permissions); TASK-011 (BUILD 3, config_apps) -> TASK-008 (BUILD 5, setup_permissions); TASK-014 (BUILD 2, dev_apex) -> TASK-012 (BUILD 3, config_apps); TASK-017 (BUILD 2, dev_apex) -> TASK-016 (BUILD 4, dev_flow); TASK-018 (BUILD 2, dev_apex) -> TASK-016 (BUILD 4, dev_flow); TASK-019 (BUILD 2, dev_apex) -> TASK-008 (BUILD 5, setup_permissions)

Cycles : aucun

Dépendances inconnues : aucune

Références implicites non satisfaites (exemples) : TASK-006 nomme Support_Facturation (construit par TASK-011) sans en dépendre; TASK-006 nomme Support_Incident_Technique (construit par TASK-011) sans en dépendre; TASK-006 nomme Support_Question_Produit (construit par TASK-011) sans en dépendre; TASK-006 nomme Support_Demande_Commerciale (construit par TASK-011) sans en dépendre; TASK-006 nomme Support_General (construit par TASK-011, TASK-012) sans en dépendre; TASK-006 nomme Support_Escalade (construit par TASK-009, TASK-011) sans en dépendre; TASK-008 nomme SLA_Breach__c (construit par TASK-005) sans en dépendre; TASK-008 nomme AI_Send_Block_Log__c (construit par TASK-005) sans en dépendre; TASK-008 nomme AI_Guardrail_Violation__c (construit par TASK-005) sans en dépendre; TASK-008 nomme GDPR_Anonymization_Log__c (construit par TASK-005) sans en dépendre; TASK-008 nomme Case_Closed_Requires_Resolution (construit par TASK-010) sans en dépendre

Attribution non conforme : TASK-017 dev_apex -> Aisha (attendu Diego)

Types inconnus du BUILD : aucun

Tâches Agentforce (type, agent, phase BUILD) : aucune

