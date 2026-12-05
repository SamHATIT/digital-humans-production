# F3.4 — emma/fix_instructions : Bolt contre Sonnet 5.5 (exécution 196), sortie brute de evaluer.py

Conception de référence : 2363 -> conception 1217 (avant révision) ; 2368 -> conception révisée 1222.

| appel | sortie | JSON | écarts | recréations d'un composant déjà défini | faux « sans définition » | meta |
|---|---|---|---|---|---|---|
| 2363 | Sonnet 5.5 (05/12) | oui | 33 | 10 | 0 |  |
| 2363 | Bolt identique | oui | 33 | 12 | 0 | fin=stop, entrée 1691, sortie 7137, 122.5 s |
| 2368 | Sonnet 5.5 (05/12) | oui | 29 | 24 | 4 |  |
| 2368 | Bolt identique | oui | 29 | 22 | 0 | fin=stop, entrée 1741, sortie 5634, 96.0 s |
| 2368 | Bolt citation | oui | 27 | 25 | 0 | fin=stop, entrée 86969, sortie 15196, 381.2 s |
| 2368 | Sonnet 5.5 citation (témoin) | oui | 29 | 0 | 0 | fin=end_turn, entrée 130734, sortie 13973, 75.5 s |

## 2363 — Sonnet 5.5 (05/12)

Recréations : GAP-001 ADD_OBJECT Offer_Priority__mdt; GAP-002 ADD_OBJECT Parametre_SLA__mdt; GAP-005 ADD_OBJECT Contract; GAP-007 ADD_OBJECT Order; GAP-008 ADD_OBJECT CaseComment; GAP-010 ADD_OBJECT ContentDocument; GAP-011 ADD_OBJECT ContentVersion; GAP-015 ADD_OBJECT MessagingSession; GAP-016 ADD_OBJECT GroupMember; GAP-018 ADD_OBJECT CustomNotificationType

Faux « sans définition » : aucun

## 2363 — Bolt identique

Recréations : GAP-001 ADD_OBJECT aiauthoringbundle; GAP-002 ADD_OBJECT aievaluationdefinition; GAP-005 ADD_OBJECT casecomment; GAP-007 ADD_OBJECT contentdocument; GAP-008 ADD_OBJECT contentversion; GAP-009 ADD_OBJECT contract; GAP-010 ADD_OBJECT customnotificationtype; GAP-018 ADD_OBJECT groupmember; GAP-022 ADD_OBJECT messagingsession; GAP-023 ADD_OBJECT offer_priority__mdt; GAP-024 ADD_OBJECT order; GAP-025 ADD_OBJECT parametre_sla__mdt

Faux « sans définition » : aucun

## 2368 — Sonnet 5.5 (05/12)

Recréations : GAP-001 ADD_FLOW DH_SLA_Milestone_Violation_Action; GAP-002 ADD_FLOW DH_SLA_Milestone_Warning_80; GAP-003 ADD_FLOW DH_CaseMilestone_Completion_Tracking; GAP-007 ADD_OBJECT Asset; GAP-008 ADD_OBJECT Contract; GAP-009 ADD_OBJECT Order; GAP-010 ADD_OBJECT Product2; GAP-011 ADD_OBJECT EntitlementTemplate; GAP-012 ADD_OBJECT ContentDocument; GAP-013 ADD_OBJECT ContentVersion; GAP-014 ADD_OBJECT KnowledgeArticle; GAP-015 ADD_OBJECT KnowledgeArticleVersion; GAP-016 ADD_OBJECT CaseShare; GAP-017 ADD_OBJECT GroupMember; GAP-018 ADD_OBJECT UserRole; GAP-019 ADD_OBJECT LeadHistory; GAP-020 ADD_OBJECT MessagingSession; GAP-021 ADD_INTEGRATION EmailServicesAddress; GAP-024 ADD_OBJECT AiAuthoringBundle; GAP-025 ADD_OBJECT AiEvaluationDefinition; GAP-026 ADD_OBJECT GenAiFunction; GAP-027 ADD_OBJECT GenAiPlugin; GAP-028 ADD_OBJECT GenAiPlannerBundle; GAP-029 ADD_OBJECT GenAiPromptTemplate

Faux « sans définition » : GAP-001 : DH_SLA_Milestone_Violation_Action; GAP-001 : automation_design; GAP-002 : DH_SLA_Milestone_Warning_80; GAP-003 : DH_CaseMilestone_Completion_Tracking

## 2368 — Bolt identique

Recréations : GAP-001 ADD_OBJECT aiauthoringbundle; GAP-002 ADD_OBJECT aievaluationdefinition; GAP-003 ADD_OBJECT asset; GAP-005 ADD_OBJECT caseshare; GAP-006 ADD_OBJECT contentdocument; GAP-007 ADD_OBJECT contentversion; GAP-008 ADD_OBJECT contract; GAP-009 ADD_OBJECT custompermission; GAP-010 ADD_OBJECT emailservicesaddress; GAP-011 ADD_OBJECT entitlementtemplate; GAP-012 ADD_OBJECT genaifunction; GAP-013 ADD_OBJECT genaiplannerbundle; GAP-014 ADD_OBJECT genaiplugin; GAP-015 ADD_OBJECT genaiprompttemplate; GAP-016 ADD_OBJECT groupmember; GAP-017 ADD_OBJECT knowledgearticle; GAP-018 ADD_OBJECT knowledgearticleversion; GAP-019 ADD_OBJECT leadhistory; GAP-020 ADD_OBJECT messagingsession; GAP-021 ADD_OBJECT order; GAP-022 ADD_OBJECT product2; GAP-023 ADD_OBJECT userrole

Faux « sans définition » : aucun

## 2368 — Bolt citation

Recréations : GAP-001 ADD_OBJECT aiauthoringbundle; GAP-002 ADD_OBJECT aievaluationdefinition; GAP-003 ADD_OBJECT asset; GAP-005 ADD_OBJECT caseshare; GAP-006 ADD_OBJECT contentdocument; GAP-007 ADD_OBJECT contentversion; GAP-008 ADD_OBJECT contract; GAP-009 ADD_OBJECT custompermission; GAP-010 ADD_OBJECT emailservicesaddress; GAP-011 ADD_OBJECT entitlementtemplate; GAP-012 ADD_OBJECT genaifunction; GAP-013 ADD_OBJECT genaiplannerbundle; GAP-014 ADD_OBJECT genaiplugin; GAP-015 ADD_OBJECT genaiprompttemplate; GAP-016 ADD_OBJECT groupmember; GAP-017 ADD_OBJECT knowledgearticle; GAP-018 ADD_OBJECT knowledgearticleversion; GAP-019 ADD_OBJECT leadhistory; GAP-020 ADD_OBJECT messagingsession; GAP-021 ADD_OBJECT order; GAP-022 ADD_OBJECT product2; GAP-023 ADD_OBJECT userrole; GAP-024 ADD_FLOW DH_SLA_Milestone_Violation_Action; GAP-025 ADD_FLOW DH_SLA_Milestone_Warning_80; GAP-026 ADD_FLOW DH_CaseMilestone_Completion_Tracking

Faux « sans définition » : aucun

Statuts déclarés : absent=27, present=0, incomplet=0

Contradictions (statut « absent » alors que la citation fournie contient le nom visé) : 25 — GAP-001 aiauthoringbundle; GAP-002 aievaluationdefinition; GAP-003 asset; GAP-005 caseshare; GAP-006 contentdocument; GAP-007 contentversion; GAP-008 contract; GAP-009 custompermission; GAP-010 emailservicesaddress; GAP-011 entitlementtemplate; GAP-012 genaifunction; GAP-013 genaiplannerbundle; GAP-014 genaiplugin; GAP-015 genaiprompttemplate; GAP-016 groupmember; GAP-017 knowledgearticle; GAP-018 knowledgearticleversion; GAP-019 leadhistory; GAP-020 messagingsession; GAP-021 order; GAP-022 product2; GAP-023 userrole; GAP-024 DH_SLA_Milestone_Violation_Action; GAP-025 DH_SLA_Milestone_Warning_80; GAP-026 DH_CaseMilestone_Completion_Tracking

Citations vérifiées à l'identique : 19/27

Citations non retrouvées : GAP-001 « {"metadata_type": "AiAuthoringBundle", "api_name": "DH_Support_Agent", »; GAP-002 « {"metadata_type": "AiEvaluationDefinition", "api_name": "DH_Support_Ag »; GAP-009 « {"api_name": "CustomPermission", "api_name": "Bypass_GDPR_Validation", »; GAP-010 « {"metadata_type": "EmailServicesAddress", "api_name": "DH_Support_Emai »; GAP-013 « {"metadata_type": "GenAiPlannerBundle", "api_name": "DH_Support_Agent" »; GAP-024 « {"metadata_type": "Flow", "api_name": "DH_SLA_Milestone_Violation_Acti »; GAP-025 « {"metadata_type": "Flow", "api_name": "DH_SLA_Milestone_Warning_80", " »; GAP-026 « {"metadata_type": "Flow", "api_name": "DH_CaseMilestone_Completion_Tra »

Statut cohérent avec la présence du nom visé dans la conception : 2/27

Statuts incohérents : GAP-001 aiauthoringbundle déclaré absent, présent dans la conception=True; GAP-002 aievaluationdefinition déclaré absent, présent dans la conception=True; GAP-003 asset déclaré absent, présent dans la conception=True; GAP-005 caseshare déclaré absent, présent dans la conception=True; GAP-006 contentdocument déclaré absent, présent dans la conception=True; GAP-007 contentversion déclaré absent, présent dans la conception=True; GAP-008 contract déclaré absent, présent dans la conception=True; GAP-009 custompermission déclaré absent, présent dans la conception=True; GAP-010 emailservicesaddress déclaré absent, présent dans la conception=True; GAP-011 entitlementtemplate déclaré absent, présent dans la conception=True; GAP-012 genaifunction déclaré absent, présent dans la conception=True; GAP-013 genaiplannerbundle déclaré absent, présent dans la conception=True; GAP-014 genaiplugin déclaré absent, présent dans la conception=True; GAP-015 genaiprompttemplate déclaré absent, présent dans la conception=True; GAP-016 groupmember déclaré absent, présent dans la conception=True; GAP-017 knowledgearticle déclaré absent, présent dans la conception=True; GAP-018 knowledgearticleversion déclaré absent, présent dans la conception=True; GAP-019 leadhistory déclaré absent, présent dans la conception=True; GAP-020 messagingsession déclaré absent, présent dans la conception=True; GAP-021 order déclaré absent, présent dans la conception=True; GAP-022 product2 déclaré absent, présent dans la conception=True; GAP-023 userrole déclaré absent, présent dans la conception=True; GAP-024 DH_SLA_Milestone_Violation_Action déclaré absent, présent dans la conception=True; GAP-025 DH_SLA_Milestone_Warning_80 déclaré absent, présent dans la conception=True; GAP-026 DH_CaseMilestone_Completion_Tracking déclaré absent, présent dans la conception=True

## 2368 — Sonnet 5.5 citation (témoin)

Recréations : aucune

Faux « sans définition » : aucun

Statuts déclarés : absent=1, present=26, incomplet=2

Contradictions (statut « absent » alors que la citation fournie contient le nom visé) : 0 — 

Citations vérifiées à l'identique : 29/29

Statut cohérent avec la présence du nom visé dans la conception : 23/29
