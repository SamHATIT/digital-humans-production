# K4 — Comparaison RAG / coffre par agent (sans Anthropic)

Générateur Bolt (`nemotron-bolt`), juge **Inkling (`inkling2-mini`) à l'aveugle, à titre indicatif** (un petit modèle local juge un domaine expert ; Sonnet et Opus : `juger_anthropic.py`, prêt, non lancé).

Index du coffre : `{"fiches": 18441, "termes": 111360, "ignorees": {"rejet": 12, "index": 305}, "construction_s": 17.423, "memoire_octets": 233152512, "construction_mesuree_s": 17.42}` ; chauffe du RAG (nomic + reranker) : 67.4 s.

## Vue « realiste »

| Agent | Questions | Coffre préféré | RAG préféré | Égalité | Erreurs juge | Note moy. coffre / RAG | Couverture coffre (couvertes / total) | Taille médiane coffre / RAG (car.) | Latence médiane coffre / mixte / RAG (ms) |
|---|---|---|---|---|---|---|---|---|---|
| diego | 6 | 3 | 3 | 0 | 0 | 6.95 / 6.72 | 6 / 6 | 1500.0 / 1500.0 | 3.3 / 0.7 / 55952.0 |
| raj | 6 | 3 | 3 | 0 | 0 | 7.06 / 7.28 | 6 / 6 | 1500.0 / 1500.0 | 529.7 / 43389.5 / 37806.3 |
| zara | 6 | 2 | 4 | 0 | 0 | 5.89 / 6.44 | 6 / 6 | 1500.0 / 1500.0 | 39.5 / 0.6 / 42062.5 |
| elena | 6 | 3 | 2 | 0 | 1 | 7.26 / 6.6 | 6 / 6 | 2000.0 / 2000.0 | 28.2 / 0.6 / 65997.5 |
| jordan | 6 | 3 | 3 | 0 | 0 | 7.11 / 6.45 | 6 / 6 | 2000.0 / 2000.0 | 53.1 / 0.9 / 44984.9 |
| aisha | 6 | 3 | 2 | 0 | 1 | 7.27 / 6.73 | 0 / 6 | 253.0 / 2000.0 | 46.4 / 40193.5 / 46375.1 |
| lucas | 6 | 3 | 3 | 0 | 0 | 7.0 / 7.33 | 6 / 6 | 1500.0 / 1500.0 | 1.3 / 44011.2 / 46498.0 |
| olivia | 6 | 2 | 4 | 0 | 0 | 5.83 / 6.95 | 2 / 6 | 253.0 / 1200.0 | 1.6 / 39872.6 / 43149.9 |
| marcus | 6 | 4 | 2 | 0 | 0 | 7.22 / 6.45 | 6 / 6 | 10338.5 / 13917.5 | 4.1 / 35879.1 / 43188.2 |

## Vue « potentiel »

| Agent | Questions | Coffre préféré | RAG préféré | Égalité | Erreurs juge | Note moy. coffre / RAG | Couverture coffre (couvertes / total) | Taille médiane coffre / RAG (car.) | Latence médiane coffre / mixte / RAG (ms) |
|---|---|---|---|---|---|---|---|---|---|
| diego | 46 | 17 | 29 | 0 | 0 | 6.74 / 7.41 | 43 / 46 | 6485.5 / 4742.0 | 1.9 / 1.8 / 43385.9 |
| raj | 6 | 0 | 6 | 0 | 0 | 5.61 / 7.28 | 4 / 6 | 2694.5 / 6043.5 | 8.2 / 44984.9 / 45237.9 |
| zara | 6 | 2 | 3 | 1 | 0 | 6.61 / 5.78 | 4 / 6 | 6252.0 / 6719.0 | 6.9 / 22116.0 / 44762.0 |
| elena | 6 | 1 | 5 | 0 | 0 | 6.83 / 7.72 | 5 / 6 | 6812.5 / 4511.0 | 6.0 / 1.1 / 48616.6 |
| jordan | 6 | 1 | 5 | 0 | 0 | 5.67 / 7.89 | 5 / 6 | 4194.5 / 6017.5 | 7.5 / 36670.6 / 48784.6 |
| aisha | 6 | 2 | 4 | 0 | 0 | 4.83 / 5.5 | 3 / 6 | 1279.5 / 4849.5 | 2.0 / 40543.6 / 42559.7 |
| lucas | 6 | 2 | 3 | 1 | 0 | 5.17 / 7.06 | 5 / 6 | 5885.0 / 10653.0 | 1.0 / 21093.7 / 44092.1 |
| olivia | 6 | 3 | 3 | 0 | 0 | 4.67 / 5.89 | 2 / 6 | 0.0 / 10180.5 | 1.3 / 40911.4 / 39260.9 |
| marcus | 6 | 3 | 3 | 0 | 0 | 5.39 / 6.28 | 0 / 6 | 0.0 / 4265.0 | 1.4 / 38075.3 / 37041.1 |

## Détail par question

| Question | Vue | Préféré (Inkling) | Note coffre / RAG | Couverture coffre | Sources coffre vues | Sources RAG vues |
|---|---|---|---|---|---|---|
| APEX-01 | potentiel | rag | 7.0 / 8.33 | 0.348 |  | rag:apex-recipes, rag:salesforce_apex_developer_guide.md |
| APEX-02 | potentiel | rag | 4.0 / 7.67 | 0.721 | apex-dev--apex-async-overview, apex-dev--apex-batch-interface--p1, apex-dev--apex-batch-platformevents | rag:salesforce_apex_developer_guide.md |
| APEX-03 | potentiel | coffre | 8.67 / 5.33 | 1.0 | apex-dev--apex-classes-restful-http-testing-httpcalloutmock, apex-ref--apex-interface-httpcalloutmock, apex-ref--apex-class-sf-archive-archiveraccessor | rag:salesforce_apex_reference_guide.md, rag:salesforce_apex_developer_guide.md |
| APEX-04 | potentiel | rag | 7.0 / 7.33 | 1.0 | apex-dev--langcon-apex-soql-vlsq, salesforce-large-data-volumes-bp--ldv-deployments-best-practices-soql-and-sosl, salesforce-large-data-volumes-bp--ldv-deployments-infrastructure-salesforce-query-optimizer | rag:salesforce_apex_developer_guide.md |
| APEX-05 | potentiel | coffre | 8.0 / 7.0 | 1.0 | apex-dev--apex-classes-enforce-usermode, apex-ref--apex-class-system-accesslevel, apex-ref--apex-methods-system-database--p11 | rag:salesforce_apex_developer_guide.md |
| APEX-06 | potentiel | coffre | 7.33 / 6.67 | 1.0 | apex-dev--apex-classes-keywords-sharing, apex-dev--apex-security-sharing-chapter, secure-coding-access-control-protect-from-sharing-violations | rag:salesforce_apex_developer_guide.md |
| APEX-07 | potentiel | coffre | 9.0 / 7.67 | 1.0 | platform-events-publish-callback-class, platform-events-publish-apex, apex-ref--apex-interface-eventbus-eventpublishfailurecallback | rag:salesforce_apex_reference_guide.md |
| APEX-08 | potentiel | rag | 6.33 / 7.33 | 1.0 | apex-dev--apex-callouts-timeouts, apex-dev--apex-classes-annotation-future, apex-dev--apex-invoking-future-methods | rag:salesforce_apex_developer_guide.md |
| APEX-09 | potentiel | coffre | 5.33 / 4.33 | 0.727 | apex-dev--apex-metadata, api-metadata--manifest-samples, apex-ref--apex-namespace-metadata | rag:api_meta.md, rag:salesforce_apex_reference_guide.md |
| APEX-10 | potentiel | coffre | 9.33 / 5.0 | 1.0 | apex-dev--apex-rest-intro, apex-dev--apex-classes-annotation-rest-resource, apex-dev--apex-rest-methods | rag:salesforce_apex_reference_guide.md |
| APEX-11 | potentiel | coffre | 9.33 / 8.33 | 1.0 | apex-dev--langcon-apex-transaction-control, apex-ref--apex-methods-system-database--p9, apex-dev--langcon-apex-loops-for-soql | rag:salesforce_apex_developer_guide.md |
| APEX-12 | potentiel | coffre | 9.67 / 7.33 | 1.0 | apex-dev--pages-security-tips-soql-injection, apex-dev--apex-dynamic-sosl, secure-coding-sql-injection | rag:salesforce_apex_developer_guide.md |
| VER-01 | potentiel | rag | 5.0 / 8.67 | 0.874 | apex-dev--apex-anonymous-block, apex-dev--apex-classes-enforce-usermode, apex-ref--apex-methods-system-database--p11 | rag:sfben_summer26_before_golive_2026-07-12, rag:salesforce_release_notes_7-12-2026.md |
| AX-01 | potentiel | coffre | 9.0 / 7.67 | 0.809 | apex-dev--apex-gov-limits--p1, apex-dev--apex-limits-tips, apex-dev--apex-gov-limits-emails | rag:salesforce_apex_developer_guide.md |
| AX-02 | potentiel | rag | 3.0 / 10.0 | 0.912 | apex-dev--apex-triggers-order-of-execution, apex-dev--apex-debugging-debug-log, apex-dev--apex-debugging-debug-log-precedence | rag:salesforce_apex_developer_guide.md |
| AX-03 | potentiel | coffre | 7.33 / 6.0 | 0.673 | apex-dev--apex-dml-non-mix-sobjects-test-methods, apex-dev--apex-testing-tools-runas, apex-dev--langcon-apex-dml-database-more | rag:salesforce_apex_developer_guide.md |
| AX-04 | potentiel | rag | 4.67 / 7.0 | 0.926 | apex-dev--apex-batch-interface--p2, apex-dev--apex-batch-interface--p1, apex-dev--apex-external-objects-considerations | rag:salesforce_apex_reference_guide.md, rag:salesforce_apex_developer_guide.md |
| AX-05 | potentiel | rag | 6.33 / 9.0 | 0.752 | apex-dev--apex-async-overview, apex-dev--apex-cursors, apex-dev--apex-forcecom-intro | rag:salesforce_apex_developer_guide.md, rag:salesforce_spring_26_release_notes |
| AX-06 | potentiel | rag | 6.67 / 9.0 | 0.804 | apex-dev--apex-queueing-jobs, apex-dev--apex-transaction-finalizers, apex-dev--apex-cursors-versus-batch | rag:salesforce_apex_developer_guide.md |
| AX-07 | potentiel | coffre | 7.33 / 3.33 | 0.85 | apex-dev--apex-scheduler--p1, apex-dev--apex-scheduler--p2, apex-ref--apex-connectapi-chatter-static-methods | rag:salesforce_apex_developer_guide.md |
| AX-08 | potentiel | coffre | 9.0 / 3.33 | 0.809 | apex-dev--apex-continuation-overview, apex-dev--apex-continuation-testing, apex-dev--apex-continuation-multiple-callouts | rag:salesforce_apex_developer_guide.md |
| AX-09 | potentiel | rag | 9.0 / 9.67 | 0.827 | apex-dev--apex-callouts-timeouts, apex-dev--apex-gov-limits--p1, apex-dev--apex-classes-restful-http-testing-dml | rag:salesforce_apex_developer_guide.md |
| AX-10 | potentiel | coffre | 9.33 / 8.0 | 0.879 | named-credentials--get-started, apex-dev--apex-callouts-named-credentials-custom-headers-bodies, apex-dev--apex-callouts-named-credentials | rag:salesforce_apex_developer_guide.md |
| AX-11 | potentiel | coffre | 10.0 / 9.0 | 1.0 | apex-dev--apex-limits-intro, apex-dev--apex-limits-tips, apex-dev--apex-batch-interface--p2 | rag:salesforce_apex_reference_guide.md, rag:salesforce_apex_developer_guide.md |
| AX-12 | potentiel | rag | 7.33 / 8.0 | 0.771 | apex-dev--apex-dynamic, apex-ref--apex-methods-system-schema, apex-dev--apex-dynamic-field-tokens | rag:salesforce_apex_reference_guide.md, rag:salesforce_apex_developer_guide.md |
| AX-13 | potentiel | rag | 7.33 / 8.67 | 0.674 | secure-coding-access-control-protect-from-crud-fls-vulnerabilities, apex-dev--apex-security-sharing-chapter | rag:salesforce_summer_26_release_notes, rag:salesforce_soql_sosl.md, rag:salesforce_release_notes_7-12-2026.md |
| AX-14 | potentiel | rag | 5.0 / 9.0 | 0.661 | apex-dev--apex-analytics-test-reports, apex-dev--connectapi-testingapex | rag:salesforce_apex_reference_guide.md, rag:salesforce_apex_developer_guide.md |
| AX-15 | potentiel | rag | 6.67 / 8.0 | 0.916 | apex-dev--apex-cache-namespace-overview, apex-dev--apex-cache-partition-setup, apex-dev--apex-platform-cache-features | rag:salesforce_apex_developer_guide.md |
| AX-16 | potentiel | rag | 3.0 / 9.67 | 0.813 | apex-dev--apex-classes-annotation-invocablemethod, apex-dev--apex-manpkgs-agent, apex-dev--apex-classes-annotation-invocablevariable | rag:salesforce_apex_developer_guide.md |
| AX-17 | potentiel | rag | 5.67 / 7.67 | 0.917 | apex-dev--apex-bulk-sharing-creating-with-apex, api-metadata--manifest-samples | rag:salesforce_apex_developer_guide.md |
| AX-18 | potentiel | rag | 4.67 / 7.0 | 0.861 | apex-ref--apex-system-cases-getcaseidfromemailheaders, apex-dev--apex-invoking, apex-ref--apex-system-emailmessages-getrecordidfromemail | rag:salesforce_apex_developer_guide.md |
| AX-19 | potentiel | rag | 8.0 / 8.33 | 0.559 | apex-dev--apex-json-json, apex-ref--apex-class-system-json, apex-dev--apex-connectapi-serialization | rag:salesforce_apex_reference_guide.md, rag:salesforce_apex_developer_guide.md |
| AX-20 | potentiel | rag | 8.67 / 9.0 | 0.731 | apex-dev--apex-classes-annotation-auraenabled, apex-dev--versioned-behavior-changes--p2, apex-dev--apex-doc-constructs | rag:salesforce_apex_reference_guide.md, rag:salesforce_apex_developer_guide.md |
| AX-21 | potentiel | coffre | 8.67 / 4.33 | 0.795 | apex-dev--apex-scheduler--p2, apex-dev--apex-batch-interface--p1, apex-dev--apex-queueing-jobs | rag:salesforce_apex_developer_guide.md |
| AX-22 | potentiel | coffre | 9.33 / 7.67 | 0.534 | apex-dev--apex-gov-limits--p1, apex-ref--apex-methods-system-database--p7 | rag:salesforce_apex_reference_guide.md, rag:salesforce_apex_developer_guide.md |
| AX-23 | potentiel | rag | 5.0 / 8.67 | 0.855 | apex-dev--apex-classes-static, apex-dev--apex-triggers-context-variables, apex-dev--apex-qs-core-concepts | rag:salesforce_apex_reference_guide.md, rag:salesforce_apex_developer_guide.md |
| AX-24 | potentiel | rag | 6.67 / 8.33 | 0.768 | apex-dev--apex-classes-static, apex-dev--apex-triggers, apex-dev--apex-web-services-methods-considerations | rag:salesforce_apex_developer_guide.md |
| AX-25 | potentiel | rag | 6.67 / 9.67 | 0.781 | apex-dev--apex-exception-custom, apex-dev--apex-debugging, apex-ref--apex-auth-exceptions | rag:salesforce_apex_developer_guide.md |
| AX-26 | potentiel | rag | 4.0 / 6.67 | 0.91 | apex-dev--apex-gov-limits--p1, apex-dev--apex-testing-integration-testing--p2, apex-dev--apex-limits-tips | rag:salesforce_apex_reference_guide.md |
| AX-27 | potentiel | rag | 4.33 / 8.0 | 0.908 | apex-ref--apex-interface-database-batchable, apex-dev--apex-batch-interface--p1, apex-dev--apex-batch-interface--p2 | rag:salesforce_apex_developer_guide.md |
| DIEGO-01 | realiste | coffre | 7.67 / 5.33 | couvert | apex-dev--apex-triggers-bestpract | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| DIEGO-01 | potentiel | rag | 3.33 / 7.67 | 0.697 | apex-ref--apex-namespace-sfc, apex-ref--apex-namespace-sfdc-surveys, apex-ref--apex-class-canvas-test | rag:apex-recipes, rag:salesforce_apex_developer_guide.md |
| DIEGO-02 | realiste | rag | 8.0 / 9.0 | couvert | apex-dev--apex-triggers-bestpract | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| DIEGO-02 | potentiel | rag | 4.33 / 8.67 | 0.809 | apex-dev--apex-intro-when-use-apex, change-data-capture--cdc-subscribe-apex-triggers, apex-dev--apex-invoking | rag:salesforce_apex_developer_guide.md |
| DIEGO-03 | realiste | coffre | 8.33 / 7.67 | couvert | apex-dev--apex-triggers-bestpract | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| DIEGO-03 | potentiel | rag | 5.33 / 9.0 | 1.0 | apex-dev--apex-testing-integration-testing--p2, apex-dev--apex-manpkgs-chapter, apex-ref--apex-namespace-industriesdigitallending | rag:salesforce_release_notes_7-12-2026.md, rag:salesforce_apex_developer_guide.md |
| DIEGO-04 | realiste | rag | 4.0 / 6.67 | couvert | apex-dev--apex-triggers-bestpract | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| DIEGO-04 | potentiel | rag | 5.33 / 6.33 | 0.129 |  | rag:salesforce_object_reference.pdf, rag:sales_productivity_11-13-2025 (1), rag:salesforce_summer_26_release_notes |
| DIEGO-05 | realiste | rag | 5.67 / 7.67 | couvert | apex-dev--apex-triggers-bestpract | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| DIEGO-05 | potentiel | coffre | 7.33 / 3.33 | 0.791 | apex-ref--apex-namespace-embeddedai, apex-ref--apex-class-embeddedai-recordapexrepresentation, apex-ref--apex-class-embeddedai-apexmap | rag:salesforce_apex_reference_guide.md, rag:agentforce_it_service_11-13-2025, rag:salesforce_apex_developer_guide.md |
| DIEGO-06 | realiste | coffre | 8.0 / 4.0 | couvert | apex-dev--apex-triggers-bestpract | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| DIEGO-06 | potentiel | rag | 5.67 / 4.33 | 0.149 |  | rag:salesforce_apex_reference_guide.md |
| RAJ-01 | realiste | rag | 5.67 / 7.0 | couvert | object-reference--relationships-among-objects | salesforce_object_reference.pdf |
| RAJ-01 | potentiel | rag | 6.33 / 7.0 | 0.333 |  | rag:salesforce_object_reference.pdf, rag:salesforce_release_notes_7-12-2026.md |
| RAJ-02 | realiste | rag | 7.67 / 7.33 | couvert | object-reference--relationships-among-objects | salesforce_object_reference.pdf |
| RAJ-02 | potentiel | rag | 3.33 / 5.33 | 0.627 | field-reference--salesforce-field-reference-programenrleligibilitycrit | rag:salesforce_winter_26_release_notes, rag:salesforce_release_notes_7-12-2026.md |
| RAJ-03 | realiste | rag | 6.67 / 8.33 | couvert | object-reference--relationships-among-objects | salesforce_object_reference.pdf |
| RAJ-03 | potentiel | rag | 8.33 / 8.67 | 0.603 | communities-dev-security-guest-users-flows, object-reference--object-profile, api-metadata--metadata-usermanagementsettings | rag:salesforce_object_reference.pdf, rag:revenue_cloud_11-13-2025, rag:service_cloud |
| RAJ-04 | realiste | coffre | 7.0 / 6.33 | couvert | object-reference--relationships-among-objects | salesforce_object_reference.pdf |
| RAJ-04 | potentiel | rag | 5.0 / 7.0 | 0.45 |  | rag:salesforce_object_reference.pdf, rag:munagavalasa_automation, rag:salesforce_winter25_release_notes |
| RAJ-05 | realiste | coffre | 8.0 / 7.67 | couvert | object-reference--relationships-among-objects | salesforce_object_reference.pdf |
| RAJ-05 | potentiel | rag | 6.33 / 7.33 | 0.539 | object-reference--object-flowinterview, object-reference--object-flowstagerelation, object-reference--object-flowinterviewlog | rag:salesforce_release_notes_7-12-2026.md |
| RAJ-06 | realiste | coffre | 7.33 / 7.0 | couvert | object-reference--relationships-among-objects | salesforce_object_reference.pdf |
| RAJ-06 | potentiel | rag | 4.33 / 8.33 | 1.0 | object-reference--object-flowrecord--p1, field-reference--salesforce-field-reference-permissionset--p5, field-reference--salesforce-field-reference-permissionsetlicense--p5 | rag:service_cloud_11-13-2025, rag:munagavalasa_automation, rag:revenue_cloud_11-13-2025 |
| ZARA-01 | realiste | rag | 5.33 / 5.33 | couvert | lwc--mcp-testing, lwc--events-best-practices | lwc-recipes |
| ZARA-01 | potentiel | coffre | 9.67 / 5.0 | 1.0 | aura-platform--components-config-for-app-builder, aura-platform--components-config-for-app-builder-template-component, aura-platform--components-config-for-app-builder-design-files | rag:lwc-recipes, rag:salesforce_winter_26_release_notes |
| ZARA-02 | realiste | rag | 5.67 / 7.33 | couvert | lwc--mcp-testing, lwc--events-best-practices | lwc-recipes |
| ZARA-02 | potentiel | rag | 6.67 / 7.33 | 0.71 | lwc--use-analytics-dashboard, lightning-types-example-full-editor-renderer--p2, lwc--targets-lightning-agentforce-output | rag:salesforce_summer_26_release_notes, rag:README.md, rag:salesforce_winter_26_release_notes |
| ZARA-03 | realiste | coffre | 7.67 / 5.0 | couvert | lwc--mcp-testing, lwc--events-best-practices | lwc-recipes |
| ZARA-03 | potentiel | rag | 4.67 / 7.33 | 0.172 |  | rag:salesforce_winter_26_release_notes |
| ZARA-04 | realiste | rag | 4.67 / 7.33 | couvert | lwc--mcp-testing, lwc--events-best-practices | lwc-recipes |
| ZARA-04 | potentiel | rag | 4.0 / 6.67 | 0.35 |  | rag:service_cloud_11-13-2025, rag:service_cloud |
| ZARA-05 | realiste | rag | 4.67 / 6.33 | couvert | lwc--mcp-testing, lwc--events-best-practices | lwc-recipes |
| ZARA-05 | potentiel | egalite | 6.0 / 6.0 | 0.584 | lightning-components-security--locker-tools, lwc--get-started-component-library, lightning-component-reference--base-components-reference | rag:README.md, rag:engine.js, rag:lwc-recipes |
| ZARA-06 | realiste | coffre | 7.33 / 7.33 | couvert | lwc--mcp-testing, lwc--events-best-practices | lwc-recipes |
| ZARA-06 | potentiel | coffre | 8.67 / 2.33 | 0.771 | aura-platform--components-config-for-builder-intro, aura-platform--components-config-for-app-builder-template-component, aura-platform--components-config-for-app-builder-design-files | rag:createRecordFunction.html, rag:multipleHTMLTemplates.html, rag:lwc-recipes |
| ELENA-01 | realiste | coffre | 7.33 / 7.0 | couvert | apex-dev--apex-testing-best-practices, apex-dev--apex-intro-learning-apex | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| ELENA-01 | potentiel | rag | 7.67 / 8.67 | 0.777 | apex-dev--apex-testing-intro, apex-dev-guide, lwc--debug-mobile | rag:salesforce_apex_developer_guide.md |
| ELENA-02 | realiste | coffre | 7.33 / 3.67 | couvert | apex-dev--apex-testing-best-practices, apex-dev--apex-intro-learning-apex | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| ELENA-02 | potentiel | coffre | 8.0 / 6.0 | 1.0 | apex-dev--apex-testing, apex-dev--apex-testing-integration-testing--p2, apex-dev--apex-testing-integration-testing--p1 | rag:salesforce_apex_developer_guide.md, rag:sfdev_blog_summer26_dev_guide_2026-07-12, rag:salesforce_release_notes_7-12-2026.md |
| ELENA-03 | realiste | coffre | 8.33 / 6.0 | couvert | apex-dev--apex-testing-best-practices, apex-dev--apex-intro-learning-apex | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| ELENA-03 | potentiel | rag | 6.0 / 6.67 | 0.2 |  | rag:Agentforce-for-Sales-Development-Implementation-Guide |
| ELENA-04 | realiste | erreur du juge | — / — | couvert | apex-dev--apex-testing-best-practices, apex-dev--apex-intro-learning-apex | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| ELENA-04 | potentiel | rag | 8.67 / 9.0 | 1.0 | apex-dev--apex-testing-utility-classes, apex-dev--apex-qs-test, apex-dev--apex-code-coverage-intro | rag:salesforce_apex_developer_guide.md |
| ELENA-05 | realiste | rag | 6.33 / 8.67 | couvert | apex-dev--apex-testing-best-practices, apex-dev--apex-intro-learning-apex | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| ELENA-05 | potentiel | rag | 4.33 / 7.0 | 0.737 | utam--get-started-utam, apex-ref--apex-interface-sfdc-checkout-asynccartprocessor, apex-dev--apex-debug-test-deploy | rag:salesforce_release_notes_7-12-2026.md, rag:salesforce_apex_developer_guide.md |
| ELENA-06 | realiste | rag | 7.0 / 7.67 | couvert | apex-dev--apex-testing-best-practices, apex-dev--apex-intro-learning-apex | salesforce_apex_developer_guide.md, salesforce_apex_developer_guide.md |
| ELENA-06 | potentiel | rag | 6.33 / 9.0 | 0.767 | api-metadata--meta-use-cases-move-to-sandbox, apex-dev--apex-forcecom-flow-invocable-action-callout, apex-dev--apex-connector-external-objects-writeable | rag:salesforce_summer_26_release_notes, rag:salesforce_apex_developer_guide.md |
| JORDAN-01 | realiste | rag | 7.67 / 8.0 | couvert | salesforce-code-analyzer--ci-cd-integration, salesforce-code-analyzer--ci-cd | malmqvist_anti_patterns |
| JORDAN-01 | potentiel | rag | 3.67 / 8.67 | 0.203 |  | rag:api_meta.md |
| JORDAN-02 | realiste | coffre | 7.33 / 5.67 | couvert | salesforce-code-analyzer--ci-cd-integration, salesforce-code-analyzer--ci-cd | malmqvist_anti_patterns |
| JORDAN-02 | potentiel | rag | 1.67 / 9.0 | 0.693 | api-metadata--metadata-territory2model, sfdx-dev-snapshots-create | rag:api_meta.md, rag:omnichannel_inventory_11-13-2025, rag:sales_cloud_basics |
| JORDAN-03 | realiste | rag | 7.0 / 7.33 | couvert | salesforce-code-analyzer--ci-cd-integration, salesforce-code-analyzer--ci-cd | malmqvist_anti_patterns |
| JORDAN-03 | potentiel | rag | 6.0 / 6.67 | 0.642 | api-metadata--metadata-encryptionkeysettings, sfdx-setup-enable-256-bit-encryption | rag:agentforce_it_service_11-13-2025 |
| JORDAN-04 | realiste | coffre | 6.67 / 2.67 | couvert | salesforce-code-analyzer--ci-cd-integration, salesforce-code-analyzer--ci-cd | malmqvist_anti_patterns |
| JORDAN-04 | potentiel | rag | 6.33 / 8.0 | 0.668 | salesforce-migration-guide--forcemigrationtool-deploy-run-local-tests, sfdx-dev-build-mdapi, salesforce-migration-guide--meta-deploy-running-tests | rag:api_meta.md, rag:sfben_winter27_prepare_2026-07-12 |
| JORDAN-05 | realiste | coffre | 7.67 / 6.67 | couvert | salesforce-code-analyzer--ci-cd-integration, salesforce-code-analyzer--ci-cd | malmqvist_anti_patterns |
| JORDAN-05 | potentiel | rag | 7.33 / 8.0 | 0.514 | sfdx-dev-sandboxes, sfdx-dev-build-mdapi, salesforce-cli-reference--cli_reference_org_enable_tracking | rag:api_meta.md, rag:salesforce_spring_26_release_notes, rag:salesforce_apex_developer_guide.md |
| JORDAN-06 | realiste | rag | 6.33 / 8.33 | couvert | salesforce-code-analyzer--ci-cd-integration, salesforce-code-analyzer--ci-cd | malmqvist_anti_patterns |
| JORDAN-06 | potentiel | coffre | 9.0 / 7.0 | 0.555 | salesforce-migration-guide--meta-deploy-running-tests, salesforce-migration-guide--forcemigrationtool-deploy-run-local-tests, api-metadata--meta-deploy--p1 | rag:api_meta.md, rag:marketing_cloud_engagement_11-13-2025 |
| AISHA-01 | realiste | rag | 5.67 / 8.0 | non couvert |  | sales_cloud_basics |
| AISHA-01 | potentiel | rag | 4.33 / 5.67 | 0.12 |  | rag:service_cloud_11-13-2025, rag:service_cloud |
| AISHA-02 | realiste | rag | 6.67 / 7.33 | non couvert |  | sales_cloud_basics |
| AISHA-02 | potentiel | rag | 4.33 / 4.67 | 0.739 | salesforce-migration-guide--forcemigrationtool-deploy-run-local-tests, salesforce-migration-guide--forcemigrationtool-connect, salesforce-migration-guide--commondeploymentissues | rag:salesforce_summer_26_release_notes, rag:service_cloud_11-13-2025, rag:salesforce_winter_26_release_notes |
| AISHA-03 | realiste | coffre | 8.0 / 6.33 | non couvert |  | sales_cloud_basics |
| AISHA-03 | potentiel | rag | 3.33 / 6.33 | 0.392 |  | rag:salesforce_summer_26_release_notes, rag:salesforce_winter_26_release_notes, rag:salesforce_spring_26_release_notes |
| AISHA-04 | realiste | erreur du juge | — / — | non couvert |  | sales_cloud_basics |
| AISHA-04 | potentiel | rag | 3.67 / 5.33 | 0.41 |  | rag:salesforce_spring_26_release_notes |
| AISHA-05 | realiste | coffre | 8.33 / 6.0 | non couvert |  | sales_cloud_basics |
| AISHA-05 | potentiel | coffre | 6.0 / 4.67 | 0.676 | object-reference--data-model, store-migration | rag:salesforce_release_notes_7-12-2026.md, rag:service_cloud_11-13-2025 |
| AISHA-06 | realiste | coffre | 7.67 / 6.0 | non couvert |  | sales_cloud_basics |
| AISHA-06 | potentiel | coffre | 7.33 / 6.33 | 1.0 | c360-a-googlesa360mi-connector, c360-a-youtube-insights-mi-connector, c360-a-googleadmanager-mi-connector | rag:salesforce_release_notes_7-12-2026.md, rag:api_meta.md, rag:salesforce_winter_26_release_notes |
| LUCAS-01 | realiste | coffre | 8.0 / 6.67 | couvert | apex-dev--apex-intro-learning-apex | malmqvist_anti_patterns |
| LUCAS-01 | potentiel | egalite | 6.0 / 6.0 | 1.0 | agentforcevibes--afv-use-afv, salesforce-cli-plugin--yarn-scripts, communities-dev-basics-templates | rag:service_cloud_11-13-2025, rag:salesforce_field_service_11-13-2025 |
| LUCAS-02 | realiste | coffre | 8.33 / 6.33 | couvert | apex-dev--apex-intro-learning-apex | malmqvist_anti_patterns |
| LUCAS-02 | potentiel | rag | 4.67 / 8.67 | 1.0 | communities-dev-basics-templates, b2b-d2c-comm-data-deployment, salesforce-cli-plugin--yarn-scripts | rag:service_cloud_11-13-2025, rag:Agentforce-for-Sales-Development-Implementation-Guide |
| LUCAS-03 | realiste | rag | 7.67 / 8.67 | couvert | apex-dev--apex-intro-learning-apex | malmqvist_anti_patterns |
| LUCAS-03 | potentiel | rag | 3.67 / 8.67 | 0.873 | field-reference--salesforce-field-reference-mutingpermissionset--p3 | rag:salesforce_spring_26_release_notes, rag:service_cloud_11-13-2025, rag:salesforce_winter25_release_notes |
| LUCAS-04 | realiste | coffre | 9.0 / 7.33 | couvert | apex-dev--apex-intro-learning-apex | malmqvist_anti_patterns |
| LUCAS-04 | potentiel | coffre | 8.0 / 5.0 | 1.0 | sfdx-dev--sfdx-setup-add-users-standard, canvas-framework--canvas-personal-app-enable-org, dc-jobs | rag:service_cloud_11-13-2025, rag:salesforce_field_service_11-13-2025 |
| LUCAS-05 | realiste | rag | 2.33 / 7.67 | couvert | apex-dev--apex-intro-learning-apex | malmqvist_anti_patterns |
| LUCAS-05 | potentiel | coffre | 5.67 / 6.0 | 0.164 |  | rag:b2b_commerce_and_d2c_commerce_11-13-2025, rag:sales_performance_management_11-13-2025, rag:Agentforce-for-Sales-Pipeline-Management_-Implementation-Guide |
| LUCAS-06 | realiste | rag | 6.67 / 7.33 | couvert | apex-dev--apex-intro-learning-apex | malmqvist_anti_patterns |
| LUCAS-06 | potentiel | rag | 3.0 / 8.0 | 1.0 | mobile-offline--dx-mobile-mcp-toolset-mobile, object-reference--sforce-api-concepts-object-cheatsheet, aura-platform--docs-examples | rag:salesforce_field_service_11-13-2025 |
| OLIVIA-01 | realiste | rag | 5.0 / 8.0 | non couvert |  | summer26-release-in-a-box.md, salesforce_field_service_11-13-2025 |
| OLIVIA-01 | potentiel | rag | 0.33 / 7.67 | 0.056 |  | rag:salesforce_spring_26_release_notes, rag:salesforce_field_service_11-13-2025 |
| OLIVIA-02 | realiste | rag | 5.0 / 7.67 | couvert | lightning-component-reference--aura-tree-grid--p2 | salesforce_summer_26_release_notes, malmqvist_anti_patterns |
| OLIVIA-02 | potentiel | coffre | 5.67 / 4.67 | 0.602 | lightning-component-reference--aura-tree-grid--p2, api--sforce-api-calls-upsert, api--glossary-api--p2 | rag:loyalty_management_11-13-2025, rag:salesforce_maps_11-13-2025 |
| OLIVIA-03 | realiste | rag | 4.67 / 7.33 | non couvert |  | salesforce_summer_26_release_notes, salesforce_winter_26_release_notes, salesforce_spring_26_release_notes |
| OLIVIA-03 | potentiel | coffre | 5.33 / 4.0 | 0.136 |  | rag:salesforce_spring_26_release_notes, rag:agentforce_it_service_11-13-2025, rag:service_cloud_11-13-2025 |
| OLIVIA-04 | realiste | rag | 5.67 / 7.0 | non couvert |  | Agentforce-for-Sales-Pipeline-Management_-Implementation-Guide |
| OLIVIA-04 | potentiel | rag | 4.0 / 7.33 | 0.12 |  | rag:sales_cloud_basics, rag:Agentforce-for-Sales-Pipeline-Management_-Implementation-Guide |
| OLIVIA-05 | realiste | coffre | 6.67 / 6.0 | non couvert |  | malmqvist_anti_patterns |
| OLIVIA-05 | potentiel | coffre | 6.0 / 4.67 | 0.309 |  | rag:malmqvist_anti_patterns, rag:loyalty_management_11-13-2025, rag:service_channels_11-13-2025 |
| OLIVIA-06 | realiste | coffre | 8.0 / 5.67 | couvert | object-reference--object-contactrequest | salesforce_release_notes_7-12-2026.md, salesforce_release_notes_7-12-2026.md, salesforce_release_notes_7-12-2026.md |
| OLIVIA-06 | potentiel | rag | 6.67 / 7.0 | 0.902 | object-reference--object-contactrequest, api--sforce-api-concepts-security, api--sforce-api-header-emailheader | rag:service_cloud_11-13-2025 |
| MARCUS-01 | realiste | rag | 5.33 / 6.67 | couvert | api--best-practices-with-any-data-loader, api-rest--dome-relationship-traversal, apex-dev--langcon-apex-soql-polymorphic-relationships | salesforce_object_reference.pdf, salesforce_object_reference.pdf, salesforce_object_reference.pdf |
| MARCUS-01 | potentiel | coffre | 6.33 / 5.33 | 0.453 |  | rag:salesforce_spring_26_release_notes, rag:sfben_winter27_prepare_2026-07-12, rag:salesforce_winter_26_release_notes |
| MARCUS-02 | realiste | rag | 7.0 / 7.67 | couvert | api--best-practices-with-any-data-loader, api-rest--dome-relationship-traversal, cml-cml-best-practices | salesforce_object_reference.pdf, salesforce_object_reference.pdf, salesforce_object_reference.pdf |
| MARCUS-02 | potentiel | rag | 4.67 / 8.0 | 0.137 |  | rag:sfdictionary_summer26_full_map_2026-07-12, rag:salesforce_winter_26_release_notes, rag:salesforce_spring_26_release_notes |
| MARCUS-03 | realiste | coffre | 8.0 / 5.67 | couvert | api--best-practices-with-any-data-loader, object-reference--object-taskwhorelation, object-reference--object-prioritizedrcmditem | salesforce_object_reference.pdf, salesforce_object_reference.pdf, salesforce_object_reference.pdf |
| MARCUS-03 | potentiel | rag | 3.67 / 6.67 | 0.171 |  | rag:salesforce_headless_360_consolidated |
| MARCUS-04 | realiste | coffre | 8.33 / 5.67 | couvert | api--best-practices-with-any-data-loader, apex-dev--apex-triggers-recovered-records, api-metadata--metadata-topicsforobjects | salesforce_object_reference.pdf, salesforce_object_reference.pdf, salesforce_object_reference.pdf |
| MARCUS-04 | potentiel | coffre | 8.0 / 5.0 | 0.184 |  | rag:salesforce_release_notes_7-12-2026.md, rag:salesforce_spring_26_release_notes |
| MARCUS-05 | realiste | coffre | 7.67 / 5.67 | couvert | api--best-practices-with-any-data-loader, cml-cml-best-practices, api-asynch--relationship-fields-in-a-header-row-2-0 | salesforce_object_reference.pdf, salesforce_object_reference.pdf, salesforce_object_reference.pdf |
| MARCUS-05 | potentiel | rag | 5.0 / 6.33 | 0.172 |  | rag:salesforce_release_notes_7-12-2026.md, rag:salesforce_spring_26_release_notes, rag:engagement_einstein_and_analytics_11-13-2025 |
| MARCUS-06 | realiste | coffre | 7.0 / 7.33 | couvert | api--best-practices-with-any-data-loader, apex-dev--apex-triggers-recovered-records, api-metadata--metadata-topicsforobjects | salesforce_object_reference.pdf, salesforce_object_reference.pdf, salesforce_object_reference.pdf |
| MARCUS-06 | potentiel | coffre | 4.67 / 6.33 | 0.171 |  | rag:salesforce_headless_360_consolidated |
