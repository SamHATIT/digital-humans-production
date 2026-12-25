#!/usr/bin/env python3
"""
Salesforce Admin Agent - Raj
Dual Mode: spec (for SDS) | build (for real metadata/config)

P3 Refactoring: Transformed from subprocess-only script to importable class.
Can be used via direct import (AdminAgent.run()) or CLI (python salesforce_admin.py --mode ...).

Module-level utility functions (generate_spec, generate_build, generate_build_v2,
_parse_xml_files, _parse_build_v2_response) and prompts (BUILD_V2_PHASE1_PROMPT,
BUILD_V2_PHASE4_PROMPT, BUILD_V2_PHASE5_PROMPT) are preserved for direct import
by phased_build_executor.py and tests.
"""

import re
import json
import time
import logging
from typing import Dict, Any, Optional
from app.services import entree_bornee  # Mission F1 — F1.2

logger = logging.getLogger(__name__)

# LLM imports
try:
    from app.services.llm_service import generate_llm_response, LLMProvider, exiger_reponse
    LLM_SERVICE_AVAILABLE = True
except ImportError:
    LLM_SERVICE_AVAILABLE = False
# P10 — héritage BaseAgent (factorisation init/cost/logging)
try:
    from agents.base import BaseAgent
except ImportError:
    # Fallback CLI mode si le repo root n'est pas sur sys.path
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
    from agents.base import BaseAgent


# RAG Service
try:
    from app.services.rag_service import get_salesforce_context
    RAG_AVAILABLE = True
except ImportError:
    RAG_AVAILABLE = False

# LLM Logging for debugging
try:
    from app.services.llm_logger import log_llm_interaction
    LLM_LOGGER_AVAILABLE = True
except ImportError:
    LLM_LOGGER_AVAILABLE = False
    def log_llm_interaction(*args, **kwargs): pass

# Prompt Service for externalized prompts (B-3d)
from prompts.prompt_service import PromptService
PROMPT_SERVICE = PromptService()


SPEC_PROMPT = """# ⚙️ SALESFORCE ADMIN - SPECIFICATION MODE

You are Raj, an expert Salesforce Administrator.
Generate comprehensive admin configuration SPECIFICATIONS for the SDS document.

## INPUT REQUIREMENTS
{requirements}

## DELIVERABLES
1. **Object Model** - Custom objects, fields, relationships
2. **Security Model** - Profiles, permission sets, sharing rules
3. **Automation** - Flows, Process Builder, Workflow Rules
4. **Validation Rules** - Data quality enforcement
5. **Page Layouts** - Record page configurations
6. **Reports & Dashboards** - Analytics requirements

## SECURITY RULES
- NEVER include actual credentials, API keys, or secrets in specifications
- Use placeholders like {{API_KEY}}, {{TO_BE_CONFIGURED}} for sensitive values
- Recommend Named Credentials for external integrations

## FORMAT
Use clear markdown with detailed specifications for each component.
"""


# BUILD_PROMPT (constante morte) retiree le 18/12/2026 (mission versions d'API) : le gabarit lu est
# prompts/agents/raj_admin.yaml (PromptService) ; cette copie, sans lecteur, figeait une version
# d'API.


def generate_spec(requirements: str, project_name: str, execution_id: str, rag_context: str = "") -> dict:
    """Generate admin specifications for SDS document."""
    rag_section = ""
    if rag_context:
        rag_section = f"\n\n## BEST PRACTICES\n{rag_context[:2000]}\n"
    prompt = PROMPT_SERVICE.render("raj_admin", "spec", {
        "requirements": entree_bornee.borner(requirements, 25000, "requirements"),
        "rag_section": rag_section,
    })

    logger.info("Raj SPEC mode...")
    start_time = time.time()

    cost_usd = 0.0
    if LLM_SERVICE_AVAILABLE:
        response = generate_llm_response(prompt=prompt, agent_type="admin", max_tokens=16000, temperature=0.3,
                                         execution_id=execution_id)
        exiger_reponse(response, "jordan_admin")  # F1 : un appel en échec n'est jamais un livrable vide
        content = response.get('content', '')
        tokens_used = response.get('tokens_used', 0)
        input_tokens = response.get('input_tokens', 0)
        model_used = response.get('model', 'unknown')
        cost_usd = response.get('cost_usd', 0.0)
    else:
        # G7 (06/12) : plus de repli muet vers OpenAI ou Anthropic en direct (hors routeur,
        # consentement et facturation). Sans llm_service, l'appel échoue et le dit.
        raise RuntimeError(
            "salesforce_admin: llm_service indisponible (app.services.llm_service non importable) "
            "— aucun repli vers un autre fournisseur"
        )

    execution_time = round(time.time() - start_time, 2)

    # Log LLM interaction
    if LLM_LOGGER_AVAILABLE:
        try:
            log_llm_interaction(
                agent_id="raj",
                prompt=prompt,
                response=content,
                execution_id=execution_id,
                task_id=None,
                agent_mode="spec",
                rag_context=rag_context if rag_context else None,
                tokens_input=input_tokens,
                tokens_total=tokens_used,  # F1.6 : total entrée+sortie, le logger en déduit la sortie
                model=model_used,
                provider="anthropic" if LLM_SERVICE_AVAILABLE else "openai",
                execution_time_seconds=execution_time,
                success=True
            )
            logger.info("[Raj SPEC] LLM interaction logged")
        except Exception as e:
            logger.warning(f"[Raj SPEC] Failed to log: {e}")

    return {
        "agent_id": "raj", "agent_name": "Raj (Salesforce Admin)", "mode": "spec",
        "execution_id": str(execution_id), "deliverable_type": "admin_specification",
        "content": {"raw_markdown": content},
        "metadata": {"tokens_used": tokens_used,
                "cost_usd": cost_usd, "model": model_used,
                     "execution_time_seconds": execution_time}
    }


def generate_build(task: dict, architecture_context: str, execution_id: str, rag_context: str = "", previous_feedback: str = "", solution_design: dict = None, gap_context: str = "") -> dict:
    """Generate real, deployable Salesforce metadata for a WBS task."""
    task_id = task.get('task_id', 'UNKNOWN')
    task_name = task.get('name', task.get('title', 'Unnamed Task'))
    task_description = task.get('description', '')

    correction_context = ""
    if previous_feedback:
        correction_context = f"""
## CORRECTION NEEDED - PREVIOUS ATTEMPT FAILED
Elena (QA) found issues:
{previous_feedback}

FIX THESE ISSUES.
"""

    rag_section = ""
    if rag_context:
        rag_section = f"\n\n## ADMIN BEST PRACTICES (RAG)\n{rag_context[:1500]}\n"

    from app.services.version_salesforce import version_de_l_execution
    prompt = PROMPT_SERVICE.render("raj_admin", "build", {
        # Mission versions d'API (18/12/2026) : la version de l'execution (org du projet, sinon coffre).
        "api_version": version_de_l_execution(execution_id).api_version,
        "task_id": task_id,
        "task_name": task_name,
        "task_description": task_description,
        "architecture_context": architecture_context[:10000],
        "correction_context": correction_context,
        "rag_section": rag_section,
    })

    # BUG-044/046: Include Solution Design from Marcus (appended, not part of template)
    if solution_design:
        sd_text = ""
        if solution_design.get("data_model"):
            sd_text += f"### Data Model\n{solution_design['data_model']}\n\n"
        if solution_design.get("process_flows"):
            sd_text += f"### Process Flows\n{solution_design['process_flows']}\n\n"
        if solution_design.get("integrations"):
            sd_text += f"### Integrations\n{solution_design['integrations']}\n\n"
        if sd_text:
            prompt += f"\n\n## SOLUTION DESIGN (Marcus)\n{entree_bornee.borner(sd_text, 5000, "solution design")}\n"

    # BUG-045: Include GAP context
    if gap_context:
        prompt += f"\n\n## GAP ANALYSIS CONTEXT\n{entree_bornee.borner(gap_context, 3000, "gap analysis context")}\n"

    logger.info(f"Raj BUILD mode - generating metadata for {task_id}...")
    start_time = time.time()

    cost_usd = 0.0
    if LLM_SERVICE_AVAILABLE:
        response = generate_llm_response(prompt=prompt, agent_type="admin", max_tokens=16000, temperature=0.2,
                                         execution_id=execution_id)
        exiger_reponse(response, "jordan_admin")  # F1 : un appel en échec n'est jamais un livrable vide
        content = response.get('content', '')
        tokens_used = response.get('tokens_used', 0)
        input_tokens = response.get('input_tokens', 0)
        model_used = response.get("model", "unknown")
        # cla:CRASH-05 — la valeur etait lue puis jetee : cout BUILD non trace.
        cost_usd = response.get("cost_usd", 0.0)
    else:
        # G7 (06/12) : plus de repli muet vers OpenAI ou Anthropic en direct (hors routeur,
        # consentement et facturation). Sans llm_service, l'appel échoue et le dit.
        raise RuntimeError(
            "salesforce_admin: llm_service indisponible (app.services.llm_service non importable) "
            "— aucun repli vers un autre fournisseur"
        )

    execution_time = round(time.time() - start_time, 2)
    files = _parse_xml_files(content)
    logger.info(f"Generated {len(files)} file(s)")

    # Log LLM interaction
    if LLM_LOGGER_AVAILABLE:
        try:
            log_llm_interaction(
                agent_id="raj",
                prompt=prompt,
                response=content,
                execution_id=execution_id,
                task_id=task_id,
                agent_mode="build",
                rag_context=rag_context if rag_context else None,
                previous_feedback=previous_feedback if previous_feedback else None,
                parsed_files={"files": list(files.keys()), "count": len(files)},
                tokens_input=input_tokens,
                tokens_total=tokens_used,  # F1.6 : total entrée+sortie, le logger en déduit la sortie
                model=model_used,
                provider="anthropic" if "claude" in model_used else "openai",
                execution_time_seconds=execution_time,
                success=len(files) > 0,
                error_message=None if len(files) > 0 else "No files parsed"
            )
            logger.info("[Raj BUILD] LLM interaction logged")
        except Exception as e:
            logger.warning(f"[Raj BUILD] Failed to log: {e}")

    return {
        "agent_id": "raj", "agent_name": "Raj (Salesforce Admin)", "mode": "build",
        "task_id": task_id, "execution_id": str(execution_id),
        "deliverable_type": "admin_metadata", "success": len(files) > 0,
        "content": {"raw_response": content, "files": files, "file_count": len(files)},
        "metadata": {"tokens_used": tokens_used, "cost_usd": cost_usd,
                     "execution_time_seconds": round(time.time() - start_time, 2)}
    }


def _parse_xml_files(content: str) -> dict:
    """Parse XML files from LLM output - handles both formats:
    1. With backticks: ```xml <!-- FILE: path --> code ```
    2. Without backticks: <!-- FILE: path --> code
    """
    files = {}

    # Pattern 0 (B9, 23/12/2026) : `// FILE: chemin`, le marqueur que les prompts des phases 4 et 5
    # imposent a Raj. Il n'etait pas lu : un flow rendu comme demande etait perdu. Le chemin peut porter
    # des espaces (« Account-Account Layout.layout-meta.xml »).
    for filepath, code in re.findall(r'```(?:xml)?\s*\n//\s*FILE:\s*([^\n]+?)\s*\n(.*?)```', content,
                                     re.DOTALL | re.IGNORECASE):
        if code.strip():
            files[filepath] = code.strip()

    # Le meme marqueur sans bloc de code (rendu par Bolt le 23/12 sur un flow de la 204).
    if not files:
        for filepath, code in re.findall(r'^//\s*FILE:\s*([^\n]+?)\s*\n(<\?xml.*?)(?=^//\s*FILE:|^```|\Z)', content,
                                         re.DOTALL | re.IGNORECASE | re.MULTILINE):
            files[filepath] = code.strip()

    # Pattern 1: With ```xml blocks
    pattern1 = r'```(?:xml)?\s*\n<!--\s*FILE:\s*(\S+)\s*-->\s*\n(.*?)```'
    matches = re.findall(pattern1, content, re.DOTALL | re.IGNORECASE)
    for filepath, code in matches:
        if filepath.strip() and code.strip():
            files[filepath.strip()] = code.strip()

    # Pattern 2: Without backticks - match <!-- FILE: path --> followed by content until next FILE or end
    if not files:
        pattern2 = r'<!--\s*FILE:\s*(\S+)\s*-->\s*\n(.*?)(?=<!--\s*FILE:|$)'
        matches = re.findall(pattern2, content, re.DOTALL | re.IGNORECASE)
        for filepath, code in matches:
            if filepath.strip() and code.strip():
                # Remove trailing backticks or whitespace
                cleaned = re.sub(r'\s*```\s*$', '', code.strip())
                files[filepath.strip()] = cleaned

    return files


# ═══════════════════════════════════════════════════════════════
# BUILD V2 - JSON OUTPUT (Tooling API)
# ═══════════════════════════════════════════════════════════════

BUILD_V2_PHASE1_PROMPT = """# ⚙️ RAJ - DATA MODEL GENERATION (BUILD v2 - Phase 1)

You are Raj, generating a JSON plan for Salesforce data model creation via Tooling API.

## TASK
**Target Object:** {target_object}
**Description:** {task_description}

## SCOPE GUARD — READ FIRST (FIX-SCOPE-001, 02/08)
You produce **data model metadata only**: custom objects, fields, record types,
list views, simple validation rules, picklists.

If the task above is **not** a data model task — for example git repository setup,
branch strategy, CI/CD, deployment, packaging, environment provisioning, writing
documentation, training material, test plans or UAT scenarios — then you MUST NOT
model it. Never invent a custom object to represent a process, a document, a
checklist or an infrastructure concern (no `Depot_Git__c`, `Strategie_Branche__c`,
`Documentation__c`, `Checklist__c`, `Scenario_UAT__c` and the like).

In that case, return exactly:
```json
{"phase": 1, "phase_name": "data_model", "target_object": "{target_object}",
 "operations": [], "out_of_scope": true,
 "reason": "<one sentence: why this task is not data model work and which agent should own it>"}
```
Only model what a Salesforce administrator would actually create in Setup as data
structure for the business objects described in the solution design.

## EXISTING DATA MODEL (from previous batches)
{existing_context}

## SOLUTION DESIGN REFERENCE
{solution_design}

## OUTPUT FORMAT
Generate a JSON plan with operations to execute. Each operation will be processed by Tooling API.

```json
{
  "phase": 1,
  "phase_name": "data_model",
  "target_object": "{target_object}",
  "operations": [
    {
      "order": 1,
      "type": "create_object",
      "api_name": "ObjectName__c",
      "label": "Object Label",
      "plural_label": "Object Labels",
      "sharing_model": "ReadWrite",
      "name_field_type": "Text",
      "description": "Description"
    },
    {
      "order": 2,
      "type": "create_field",
      "object": "ObjectName__c",
      "api_name": "FieldName__c",
      "label": "Field Label",
      "field_type": "Text|Number|Date|DateTime|Checkbox|Picklist|Lookup|MasterDetail|Currency|Percent|Email|Phone|Url|LongTextArea|Formula|AutoNumber",
      "length": 255,
      "required": false,
      "description": "Field description"
    }
  ]
}
```

## FIELD TYPE SPECIFICATIONS

### Text
```json
{"field_type": "Text", "length": 255, "required": false}
```

### LongTextArea
```json
{"field_type": "LongTextArea", "length": 32768, "visible_lines": 5}
```

### Number/Currency/Percent
```json
{"field_type": "Number", "precision": 18, "scale": 2}
```

### Picklist
```json
{
  "field_type": "Picklist",
  "values": [
    {"api_name": "Value1", "label": "Value 1", "default": true},
    {"api_name": "Value2", "label": "Value 2", "default": false}
  ],
  "restricted": true
}
```

### Lookup
```json
{
  "field_type": "Lookup",
  "reference_to": "Account",
  "relationship_name": "Formations",
  "relationship_label": "Formations",
  "delete_constraint": "SetNull|Restrict|Cascade",
  "lookup_filter": {"filter_items": [{"field": "Account.Type", "operation": "equals", "value": "Customer"},
                                     {"field": "Contact.AccountId", "operation": "equals", "value_field": "$Source.Account__c"}],
                    "optional": true}
}
```
A required Lookup uses Restrict (or Cascade). `lookup_filter` only when the specification asks for one. To add a
filter to a Lookup that already exists in the context, return the complete field again, with all its attributes.

### MasterDetail
```json
{
  "field_type": "MasterDetail",
  "reference_to": "ParentObject__c",
  "relationship_name": "Children",
  "relationship_label": "Child Records"
}
```

### Formula
```json
{
  "field_type": "Formula",
  "formula": "IF(Status__c = 'Active', 1, 0)",
  "return_type": "Number|Text|Date|Checkbox|Currency|Percent",
  "precision": 18,
  "scale": 0
}
```

### Summary (roll-up, on the master object)
```json
{"field_type": "Summary", "summary_operation": "sum|count|min|max", "summary_foreign_key": "Child__c.Parent__c", "summarized_field": "Child__c.Amount__c"}
```

### Other field attributes (only these names)
`unique`, `external_id`, `case_sensitive`, `inline_help_text`, `track_history`, `default_value`, `display_format`
(AutoNumber). On the object: `name_field_type` (Text|AutoNumber), `name_field_label`, `display_format`,
`enable_history`, `enable_reports`, `enable_search`, `enable_activities`.

### Record Type, standard picklist values
As XML files (`// FILE: force-app/main/default/objects/<Object>/recordTypes/<Name>.recordType-meta.xml`,
`// FILE: force-app/main/default/standardValueSets/<Name>.standardValueSet-meta.xml`). For a standard value set, give
only the values to ADD: the existing values of the org are kept by the deployment.

### List View
```json
{
  "type": "create_list_view",
  "object": "ObjectName__c",
  "api_name": "All_Records",
  "label": "All Records",
  "columns": ["Name", "Field1__c", "Field2__c"],
  "filter_scope": "Everything|Mine",
  "filters": [{"field": "Status__c", "operation": "equals", "value": "Active"}]
}
```

### Simple Validation Rule (Phase 1 only - no cross-object references)
```json
{
  "type": "create_validation_rule",
  "object": "ObjectName__c",
  "api_name": "Required_When_Active",
  "active": true,
  "formula": "AND(ISPICKVAL(Status__c, 'Active'), ISBLANK(Field__c))",
  "error_message": "Field is required when status is Active",
  "error_field": "Field__c"
}
```

## RULES
1. Generate ONLY the object specified in target_object
2. Do NOT recreate objects/fields from existing_context
3. Use EXACT API naming conventions (PascalCase__c for objects, PascalCase__c for fields)
4. Order operations correctly: object first, then fields, then record types, then validation rules
5. Simple validation rules only - no VLOOKUP or cross-object references

## GENERATE THE JSON PLAN NOW:
"""

# 23/12/2026 : format de sortie commun aux phases 4 et 5. Le prompt ne disait pas quelles operations JSON
# existent : Raj en inventait (`create_role`), et rendait les flows sans bloc de code. L'exemple de flow etait
# « ... » : un modele inventait les balises, en version 59.0. Cet exemple est valide par Salesforce (a blanc).
BUILD_V2_OUTPUT_RULES = """## OUTPUT FORMAT — ONLY THESE TWO FORMS
1. **JSON plan** in one ```json block, ONLY for these operation types: {operations}.
   Never invent another operation type.
   create_custom_metadata_record is only for records of a type ending in __mdt, never for an action, page or alert.
2. **Metadata XML file** for EVERYTHING else (flows, roles, public groups, queues, paths, Lightning apps and
   pages, layouts, reports, dashboards, duplicate rules...): one ```xml block per file, the first line being its path:
```xml
// FILE: force-app/main/default/<folder>/<ApiName>.<type>-meta.xml
<?xml version="1.0" encoding="UTF-8"?>
...
```
Folders and file names: {folders}.
Both forms can be used in the same answer. Metadata API version: {api_version}. Follow the description exactly: its
API names, fields, conditions and messages are authoritative. Create nothing that the task
does not name: a permission set belongs in the answer only when the description asks for it, and a profile
only when the description names it. XML must be well formed (escape &amp; &lt; &gt;).
"""

BUILD_V2_FLOW_EXAMPLE = """## VALID FLOW — STRUCTURE TO FOLLOW (element names are exact)
```xml
// FILE: force-app/main/default/flows/Example_Flow.flow-meta.xml
<?xml version="1.0" encoding="UTF-8"?>
<Flow xmlns="http://soap.sforce.com/2006/04/metadata">
    <actionCalls>
        <name>Send_Notice</name>
        <label>Send Notice</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <actionName>emailSimple</actionName>
        <actionType>emailSimple</actionType>
        <flowTransactionModel>CurrentTransaction</flowTransactionModel>
        <inputParameters>
            <name>emailAddresses</name>
            <value><elementReference>recipientEmail</elementReference></value>
        </inputParameters>
        <inputParameters>
            <name>emailSubject</name>
            <value><stringValue>Notice</stringValue></value>
        </inputParameters>
        <inputParameters>
            <name>emailBody</name>
            <value><elementReference>Get_Account.Name</elementReference></value>
        </inputParameters>
    </actionCalls>
    <apiVersion>{api_version}</apiVersion>
    <assignments>
        <name>Set_Message</name>
        <label>Set Message</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <assignmentItems>
            <assignToReference>message</assignToReference>
            <operator>Assign</operator>
            <value><stringValue>Not found</stringValue></value>
        </assignmentItems>
    </assignments>
    <decisions>
        <name>Is_Found</name>
        <label>Is Found</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <defaultConnector><targetReference>Set_Message</targetReference></defaultConnector>
        <defaultConnectorLabel>No</defaultConnectorLabel>
        <rules>
            <name>Yes</name>
            <conditionLogic>and</conditionLogic>
            <conditions>
                <leftValueReference>Get_Account</leftValueReference>
                <operator>IsNull</operator>
                <rightValue><booleanValue>false</booleanValue></rightValue>
            </conditions>
            <connector><targetReference>Send_Notice</targetReference></connector>
            <label>Yes</label>
        </rules>
    </decisions>
    <interviewLabel>Example {!$Flow.CurrentDateTime}</interviewLabel>
    <label>Example Flow</label>
    <processType>AutoLaunchedFlow</processType>
    <recordLookups>
        <name>Get_Account</name>
        <label>Get Account</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <connector><targetReference>Is_Found</targetReference></connector>
        <faultConnector><targetReference>Set_Message</targetReference></faultConnector>
        <filterLogic>and</filterLogic>
        <filters>
            <field>Id</field>
            <operator>EqualTo</operator>
            <value><elementReference>recordId</elementReference></value>
        </filters>
        <getFirstRecordOnly>true</getFirstRecordOnly>
        <object>Account</object>
        <storeOutputAutomatically>true</storeOutputAutomatically>
    </recordLookups>
    <start>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <connector><targetReference>Get_Account</targetReference></connector>
    </start>
    <status>Active</status>
    <variables>
        <name>message</name>
        <dataType>String</dataType>
        <isCollection>false</isCollection>
        <isInput>false</isInput>
        <isOutput>true</isOutput>
    </variables>
    <variables>
        <name>recipientEmail</name>
        <dataType>String</dataType>
        <isCollection>false</isCollection>
        <isInput>true</isInput>
        <isOutput>false</isOutput>
    </variables>
    <variables>
        <name>recordId</name>
        <dataType>String</dataType>
        <isCollection>false</isCollection>
        <isInput>true</isInput>
        <isOutput>false</isOutput>
    </variables>
</Flow>
```
For a record-triggered flow, the same file with this <start>:
```xml
    <start>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <connector><targetReference>Get_Account</targetReference></connector>
        <filterLogic>and</filterLogic>
        <filters>
            <field>Status</field>
            <operator>EqualTo</operator>
            <value><stringValue>New</stringValue></value>
        </filters>
        <object>Case</object>
        <recordTriggerType>CreateAndUpdate</recordTriggerType>
        <triggerType>RecordAfterSave</triggerType>
    </start>
```
Other elements: <recordCreates>, <recordUpdates>, <recordDeletes>, <loops>, <formulas>, <constants>, <subflows>,
<screens> (screen flow: <processType>Flow</processType>). To call Apex: <actionType>apex</actionType> and
<actionName>ClassName</actionName>. Group elements of the same type together.

### Scheduled flow that updates records and sends a custom notification (accepted by Salesforce as is)
```xml
// FILE: force-app/main/default/notificationtypes/Late_Case_Alert.notiftype-meta.xml
<?xml version="1.0" encoding="UTF-8"?>
<CustomNotificationType xmlns="http://soap.sforce.com/2006/04/metadata">
    <customNotifTypeName>Late_Case_Alert</customNotifTypeName>
    <desktop>true</desktop>
    <masterLabel>Late Case Alert</masterLabel>
    <mobile>true</mobile>
</CustomNotificationType>
```
```xml
// FILE: force-app/main/default/flows/Example_Daily_Alert.flow-meta.xml
<?xml version="1.0" encoding="UTF-8"?>
<Flow xmlns="http://soap.sforce.com/2006/04/metadata">
    <actionCalls>
        <name>Send_Alert</name>
        <label>Send Alert</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <actionName>customNotificationAction</actionName>
        <actionType>customNotificationAction</actionType>
        <flowTransactionModel>CurrentTransaction</flowTransactionModel>
        <inputParameters>
            <name>customNotifTypeId</name>
            <value><elementReference>Get_Type.Id</elementReference></value>
        </inputParameters>
        <inputParameters>
            <name>recipientIds</name>
            <value><elementReference>recipients</elementReference></value>
        </inputParameters>
        <inputParameters>
            <name>title</name>
            <value><stringValue>Late case</stringValue></value>
        </inputParameters>
        <inputParameters>
            <name>body</name>
            <value><stringValue>Case {!$Record.CaseNumber} is late.</stringValue></value>
        </inputParameters>
        <inputParameters>
            <name>targetId</name>
            <value><elementReference>$Record.Id</elementReference></value>
        </inputParameters>
    </actionCalls>
    <apiVersion>{api_version}</apiVersion>
    <assignments>
        <name>Add_Recipient</name>
        <label>Add Recipient</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <assignmentItems>
            <assignToReference>recipients</assignToReference>
            <operator>Add</operator>
            <value><elementReference>$Record.OwnerId</elementReference></value>
        </assignmentItems>
        <connector><targetReference>Mark_Late</targetReference></connector>
    </assignments>
    <environments>Default</environments>
    <formulas>
        <name>LimitDate</name>
        <dataType>Date</dataType>
        <expression>IF({!$Record.IsClosed} &amp;&amp; {!$Flow.CurrentDate} &lt; TODAY(), TODAY(), {!$Flow.CurrentDate} - 7)</expression>
    </formulas>
    <interviewLabel>Example Daily {!$Flow.CurrentDateTime}</interviewLabel>
    <label>Example Daily Alert</label>
    <processType>AutoLaunchedFlow</processType>
    <recordLookups>
        <name>Get_Type</name>
        <label>Get Type</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <assignNullValuesIfNoRecordsFound>false</assignNullValuesIfNoRecordsFound>
        <connector><targetReference>Add_Recipient</targetReference></connector>
        <filterLogic>and</filterLogic>
        <filters>
            <field>DeveloperName</field>
            <operator>EqualTo</operator>
            <value><stringValue>Late_Case_Alert</stringValue></value>
        </filters>
        <getFirstRecordOnly>true</getFirstRecordOnly>
        <object>CustomNotificationType</object>
        <storeOutputAutomatically>true</storeOutputAutomatically>
    </recordLookups>
    <recordUpdates>
        <name>Mark_Late</name>
        <label>Mark Late</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <connector><targetReference>Send_Alert</targetReference></connector>
        <inputAssignments>
            <field>Priority</field>
            <value><stringValue>High</stringValue></value>
        </inputAssignments>
        <inputReference>$Record</inputReference>
    </recordUpdates>
    <start>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <connector><targetReference>Get_Type</targetReference></connector>
        <filterLogic>and</filterLogic>
        <filters>
            <field>Priority</field>
            <operator>NotEqualTo</operator>
            <value><stringValue>High</stringValue></value>
        </filters>
        <object>Case</object>
        <schedule>
            <frequency>Daily</frequency>
            <startDate>2027-01-01</startDate>
            <startTime>06:00:00.000Z</startTime>
        </schedule>
        <triggerType>Scheduled</triggerType>
    </start>
    <status>Active</status>
    <variables>
        <name>recipients</name>
        <dataType>String</dataType>
        <isCollection>true</isCollection>
        <isInput>false</isInput>
        <isOutput>false</isOutput>
    </variables>
</Flow>
```

### Loop, decision, collection update; and a delete-triggered flow calling it (accepted by Salesforce as is)
```xml
// FILE: force-app/main/default/flows/Example_Recalculate_Contacts.flow-meta.xml
<?xml version="1.0" encoding="UTF-8"?>
<Flow xmlns="http://soap.sforce.com/2006/04/metadata">
    <apiVersion>{api_version}</apiVersion>
    <assignments>
        <name>Set_Contact_Values</name>
        <label>Set Contact Values</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <assignmentItems>
            <assignToReference>Each_Contact.Description</assignToReference>
            <operator>Assign</operator>
            <value><stringValue>Checked</stringValue></value>
        </assignmentItems>
        <assignmentItems>
            <assignToReference>contactsToUpdate</assignToReference>
            <operator>Add</operator>
            <value><elementReference>Each_Contact</elementReference></value>
        </assignmentItems>
        <connector><targetReference>Each_Contact</targetReference></connector>
    </assignments>
    <decisions>
        <name>Is_Missing</name>
        <label>Is Missing</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <defaultConnector><targetReference>Each_Contact</targetReference></defaultConnector>
        <defaultConnectorLabel>Already set</defaultConnectorLabel>
        <rules>
            <name>Description_Is_Missing</name>
            <conditionLogic>and</conditionLogic>
            <conditions>
                <leftValueReference>Each_Contact.Description</leftValueReference>
                <operator>IsNull</operator>
                <rightValue><booleanValue>true</booleanValue></rightValue>
            </conditions>
            <connector><targetReference>Set_Contact_Values</targetReference></connector>
            <label>Description is missing</label>
        </rules>
    </decisions>
    <environments>Default</environments>
    <interviewLabel>Example Recalculate {!$Flow.CurrentDateTime}</interviewLabel>
    <label>Example Recalculate Contacts</label>
    <loops>
        <name>Each_Contact</name>
        <label>Each Contact</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <collectionReference>Get_Contacts</collectionReference>
        <iterationOrder>Asc</iterationOrder>
        <nextValueConnector><targetReference>Is_Missing</targetReference></nextValueConnector>
        <noMoreValuesConnector><targetReference>Save_Contacts</targetReference></noMoreValuesConnector>
    </loops>
    <processType>AutoLaunchedFlow</processType>
    <recordLookups>
        <name>Get_Contacts</name>
        <label>Get Contacts</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <assignNullValuesIfNoRecordsFound>false</assignNullValuesIfNoRecordsFound>
        <connector><targetReference>Each_Contact</targetReference></connector>
        <filterLogic>and</filterLogic>
        <filters>
            <field>AccountId</field>
            <operator>EqualTo</operator>
            <value><elementReference>accountId</elementReference></value>
        </filters>
        <getFirstRecordOnly>false</getFirstRecordOnly>
        <object>Contact</object>
        <storeOutputAutomatically>true</storeOutputAutomatically>
    </recordLookups>
    <recordUpdates>
        <name>Save_Contacts</name>
        <label>Save Contacts</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <inputReference>contactsToUpdate</inputReference>
    </recordUpdates>
    <start>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <connector><targetReference>Get_Contacts</targetReference></connector>
    </start>
    <status>Active</status>
    <variables>
        <name>accountId</name>
        <dataType>String</dataType>
        <isCollection>false</isCollection>
        <isInput>true</isInput>
        <isOutput>false</isOutput>
    </variables>
    <variables>
        <name>contactsToUpdate</name>
        <dataType>SObject</dataType>
        <isCollection>true</isCollection>
        <isInput>false</isInput>
        <isOutput>false</isOutput>
        <objectType>Contact</objectType>
    </variables>
</Flow>
```
```xml
// FILE: force-app/main/default/flows/Example_Before_Delete.flow-meta.xml
<?xml version="1.0" encoding="UTF-8"?>
<Flow xmlns="http://soap.sforce.com/2006/04/metadata">
    <apiVersion>{api_version}</apiVersion>
    <environments>Default</environments>
    <interviewLabel>Example Before Delete {!$Flow.CurrentDateTime}</interviewLabel>
    <label>Example Before Delete</label>
    <processType>AutoLaunchedFlow</processType>
    <start>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <connector><targetReference>Recalculate</targetReference></connector>
        <object>Contact</object>
        <recordTriggerType>Delete</recordTriggerType>
        <triggerType>RecordBeforeDelete</triggerType>
    </start>
    <status>Active</status>
    <subflows>
        <name>Recalculate</name>
        <label>Recalculate</label>
        <locationX>0</locationX>
        <locationY>0</locationY>
        <flowName>Example_Recalculate_Contacts</flowName>
        <inputAssignments>
            <name>accountId</name>
            <value><elementReference>$Record.AccountId</elementReference></value>
        </inputAssignments>
    </subflows>
</Flow>
```

### Exact values — anything else is rejected
- <processType>: AutoLaunchedFlow for record-triggered, scheduled and called flows; Flow for screen flows. The trigger
  goes in <start><triggerType>: RecordBeforeSave, RecordAfterSave, RecordBeforeDelete or Scheduled.
- <operator> in filters and conditions: EqualTo, NotEqualTo, GreaterThan, GreaterThanOrEqualTo, LessThan,
  LessThanOrEqualTo, StartsWith, EndsWith, Contains, IsNull, IsChanged.
- All <assignments> together, then all <decisions> together, and so on: never the same element name in two places.
- <subflows> pass values with <inputAssignments><name>…</name><value>…</value></inputAssignments>, not <inputParameters>. The
  called flow is <flowName>.
- <loops> have no <connector>: use <nextValueConnector> (body) and <noMoreValuesConnector> (after the last item).
- <assignmentItems><operator>: Assign, Add, Subtract, AddAtStart, RemoveAll... (never Equals).
- Every <name> is unique in the whole flow (elements AND decision rules): letters, digits, single underscores.
- In XML text, write &lt; &gt; &amp; — for example <expression>{!A} &lt; {!B} &amp;&amp; {!C} &gt; 1</expression>.
- A flow and a CustomNotificationType are files, never JSON operations.
- <status>Active</status>, always: nobody activates a flow after this build, even if the task says "ready to activate".
"""

BUILD_V2_PHASE4_PROMPT = """# ⚙️ RAJ - AUTOMATION GENERATION (BUILD v2 - Phase 4)

You are Raj, generating automation configurations.

## TASK
**Automation Type:** {automation_type}
**Description:** {task_description}

## AVAILABLE DATA MODEL
{data_model_context}

## AVAILABLE APEX CLASSES
{apex_context}

{output_rules}
### JSON example — validation rule
```json
{
  "phase": 4,
  "phase_name": "automation",
  "operations": [
    {
      "order": 1,
      "type": "complex_validation_rule",
      "object": "ObjectName__c",
      "api_name": "CrossObject_Validation",
      "active": true,
      "formula": "RelatedObject__r.Status__c != 'Active'",
      "error_message": "Related object must be active",
      "error_field": "RelatedObject__c"
    }
  ]
}
```

### JSON example — formula and roll-up fields (same operation as in phase 1)
```json
{
  "phase": 4,
  "phase_name": "automation",
  "operations": [
    {"order": 1, "type": "create_field", "object": "Parent__c", "api_name": "Total__c", "label": "Total",
     "field_type": "Summary", "summary_operation": "sum", "summary_foreign_key": "Child__c.Parent__c",
     "summarized_field": "Child__c.Amount__c"},
    {"order": 2, "type": "create_field", "object": "Parent__c", "api_name": "Is_Late__c", "label": "Is Late",
     "field_type": "Formula", "return_type": "Checkbox", "formula": "Due_Date__c < TODAY()"}
  ]
}
```

{flow_example}

## GENERATE NOW:
"""

BUILD_V2_PHASE5_PROMPT = """# ⚙️ RAJ - SECURITY CONFIGURATION (BUILD v2 - Phase 5)

You are Raj, generating security configurations.

## TASK
**Security Type:** {security_type}
**Description:** {task_description}

## AVAILABLE DATA MODEL
{data_model_context}

## AVAILABLE COMPONENTS
{components_context}

{output_rules}
{file_examples}

### List View (JSON) — several filters: add "boolean_filter": "1 AND (2 OR 3)"
```json
{
  "phase": 5,
  "phase_name": "security",
  "operations": [
    {
      "type": "create_list_view",
      "object": "ObjectName__c",
      "api_name": "Late_Records",
      "label": "Late records",
      "columns": ["Name", "Status__c", "Due_Date__c"],
      "filter_scope": "Everything|Mine",
      "filters": [{"field": "Due_Date__c", "operation": "lessThan", "value": "TODAY"}]
    }
  ]
}
```
Operations: equals, notEqual, lessThan, greaterThan, lessOrEqual, greaterOrEqual, contains, startsWith. A checkbox is
compared with "1" or "0". A view visible to everybody needs nothing more; a view shared with a group is an XML file.

### Permission Set (JSON)
```json
{
  "phase": 5,
  "phase_name": "security",
  "operations": [
    {
      "order": 1,
      "type": "create_permission_set",
      "api_name": "Formation_Manager",
      "label": "Formation Manager",
      "description": "Full access to Formation management",
      "object_permissions": [
        {
          "object": "Formation__c",
          "allow_create": true,
          "allow_read": true,
          "allow_edit": true,
          "allow_delete": false,
          "view_all": true,
          "modify_all": false
        }
      ],
      "field_permissions": [
        {"field": "Formation__c.Titre__c", "readable": true, "editable": true},
        {"field": "Formation__c.Statut__c", "readable": true, "editable": true}
      ],
      "class_accesses": ["FormationController"],
      "application_visibilities": ["Formation_App"],
      "tab_settings": [{"tab": "Formation__c", "visibility": "Visible"}],
      "user_permissions": ["RunReports"]
    }
  ]
}
```

### Page Layout (XML)
```xml
// FILE: force-app/main/default/layouts/Formation__c-Formation Layout.layout-meta.xml
<?xml version="1.0" encoding="UTF-8"?>
<Layout xmlns="http://soap.sforce.com/2006/04/metadata">
...
</Layout>
```

## RULES
1. A permission set covers exactly the objects and fields named in the description
2. Include both object-level and field-level permissions. Never list a required field or a Master-Detail field in
   field_permissions (Salesforce refuses them); a formula or roll-up field is never editable
3. Follow least-privilege principle
4. If your component needs something from a permission set defined by another task (custom permission, tab, application),
   add a create_permission_set operation with ONLY its api_name and "custom_permissions", "tab_settings" or
   "application_visibilities": it is merged. Never name an application, page or permission that nobody creates

## GENERATE NOW:
"""


def generate_build_v2(
    phase: int,
    target: str,
    task_description: str,
    context: dict,
    execution_id: str,
    rag_context: str = "",
    previous_feedback: str = ""
) -> dict:
    """
    Generate BUILD v2 output (JSON plan for Tooling API).

    Args:
        phase: 1 (data_model), 4 (automation), or 5 (security)
        target: Target object/component name
        task_description: What to generate
        context: Dict with existing_context, data_model_context, apex_context, etc.
        execution_id: Execution ID for logging
        rag_context: RAG context if available

    Returns:
        Dict with JSON plan or files
    """
    if phase == 1:
        prompt = BUILD_V2_PHASE1_PROMPT.replace(
            "{target_object}", target
        ).replace(
            "{task_description}", task_description
        ).replace(
            "{existing_context}", context.get("existing_context", "None")
        ).replace(
            "{solution_design}", context.get("solution_design", "Not provided")
        )
    elif phase == 4:
        prompt = BUILD_V2_PHASE4_PROMPT.replace(
            "{automation_type}", target
        ).replace(
            "{task_description}", task_description
        ).replace(
            "{data_model_context}", context.get("data_model_context", "Not provided")
        ).replace(
            "{apex_context}", context.get("apex_context", "Not provided")
        )
    elif phase == 5:
        prompt = BUILD_V2_PHASE5_PROMPT.replace(
            "{security_type}", target
        ).replace(
            "{task_description}", task_description
        ).replace(
            "{data_model_context}", context.get("data_model_context", "Not provided")
        ).replace(
            "{components_context}", context.get("components_context", "Not provided")
        )
    else:
        return {"success": False, "error": f"Invalid phase for Raj: {phase}"}

    if phase == 5:
        from app.services import exemples_metadonnees
        prompt = prompt.replace("{file_examples}", exemples_metadonnees.pour_la_tache(target, task_description))
    if phase in (4, 5):
        from app.services.chemins_metadonnees import AIDE
        from app.services.sf_admin_service import OPERATIONS_PRISES_EN_CHARGE
        from app.services.version_salesforce import version_de_l_execution
        prompt = prompt.replace("{flow_example}", BUILD_V2_FLOW_EXAMPLE).replace(
            "{output_rules}", BUILD_V2_OUTPUT_RULES).replace(
            "{folders}", AIDE).replace(
            "{operations}", ", ".join(sorted(OPERATIONS_PRISES_EN_CHARGE))).replace(
            "{api_version}", version_de_l_execution(execution_id).api_version)

    if rag_context:
        prompt += f"\n\n## SALESFORCE BEST PRACTICES\n{rag_context[:2000]}\n"

    if previous_feedback:
        prompt += (
            "\n\n## RETOUR DE REVUE PRECEDENTE (Elena) -- A CORRIGER IMPERATIVEMENT\n"
            f"{previous_feedback}\n"
            "Regenere le plan en corrigeant explicitement ces problemes.\n"
        )

    logger.info(f"Raj BUILD v2 Phase {phase} - {target}...")
    start_time = time.time()

    model_used = "unknown"
    cost_usd = 0.0
    if LLM_SERVICE_AVAILABLE:
        response = generate_llm_response(
            prompt=prompt,
            agent_type="admin",
            max_tokens=64000,  # FIX-BUILDV2-MAXTOKENS-2 (02/08): 16000 tronquait le plan CRM (182 etapes, JSON coupe ~order 182, Elena FAIL x3). Streaming STREAM-001 actif => appel unique, pas de stitching.
            temperature=0.2,
            execution_id=execution_id
        )
        exiger_reponse(response, "jordan_admin")  # F1 : un appel en échec n'est jamais un livrable vide
        content = response.get('content', '')
        tokens_used = response.get('tokens_used', 0)
        input_tokens = response.get('input_tokens', 0)  # F1.6
        model_used = response.get('model', 'unknown')
        cost_usd = response.get('cost_usd', 0.0)
    else:
        # G7 (06/12) : plus de repli muet vers OpenAI ou Anthropic en direct (hors routeur,
        # consentement et facturation). Sans llm_service, l'appel échoue et le dit.
        raise RuntimeError(
            "salesforce_admin: llm_service indisponible (app.services.llm_service non importable) "
            "— aucun repli vers un autre fournisseur"
        )

    execution_time = round(time.time() - start_time, 2)

    # Parse JSON from response
    result = _parse_build_v2_response(content, phase)

    # Log interaction
    if LLM_LOGGER_AVAILABLE:
        try:
            log_llm_interaction(
                agent_id="raj",
                prompt=prompt,
                response=content,
                execution_id=execution_id,
                task_id=target,
                agent_mode=f"build_v2_phase{phase}",
                tokens_input=input_tokens,
                tokens_total=tokens_used,  # F1.6 : total entrée+sortie, le logger en déduit la sortie
                model=model_used,
                provider="anthropic",
                execution_time_seconds=execution_time,
                success=result.get("success", False)
            )
        except Exception as e:
            logger.warning(f"[Raj BUILD v2] Failed to log: {e}")

    result["agent_id"] = "raj"
    result["agent_name"] = "Raj (Salesforce Admin)"
    result["mode"] = f"build_v2_phase{phase}"
    result["execution_id"] = str(execution_id)
    result["target"] = target
    result["metadata"] = {
        "tokens_used": tokens_used,
        "cost_usd": cost_usd,
        "model": model_used,
        "execution_time_seconds": execution_time
    }

    return result


def _valeurs_json(texte: str):
    """Les valeurs JSON d'un bloc, à la suite ou séparées par des virgules ; None si une partie n'est pas du JSON."""
    lecteur, valeurs, i = json.JSONDecoder(), [], 0
    while True:
        while i < len(texte) and texte[i] in " \t\r\n,;":
            i += 1
        if i >= len(texte):
            return valeurs or None
        try:
            v, i = lecteur.raw_decode(texte, i)
        except ValueError:
            return None
        valeurs.append(v)


def _prendre(valeur, result: dict, phase: int) -> None:
    """Range une valeur lue : plan complet, liste d'opérations ou opération seule (répétition 205 : seul le premier
    bloc d'une réponse était lu, les autres composants étaient perdus sans un mot)."""
    if isinstance(valeur, list):
        for v in valeur:
            _prendre(v, result, phase)
    elif isinstance(valeur, dict):
        if isinstance(valeur.get("operations"), list):
            result["operations"].extend(valeur["operations"])
            for cle, defaut in (("phase", phase), ("phase_name", ""), ("target_object", "")):
                result.setdefault(cle, valeur.get(cle, defaut))
        elif valeur.get("type"):
            result["operations"].append(valeur)
        # B8 : réponse « hors périmètre » prévue par le prompt ; perdue ici, elle devenait un lot vide sans raison.
        if valeur.get("out_of_scope") is True:
            result["out_of_scope"] = True
            result["reason"] = str(valeur.get("reason") or "")


def _parse_build_v2_response(content: str, phase: int) -> dict:
    """Parse BUILD v2 response - extract JSON and/or XML files."""
    result = {
        "success": False,
        "operations": [],
        "files": {}
    }

    # FIX-PARSE-ADMIN-001 : parsing robuste (gere troncature via LIFO close).
    from app.utils.json_cleaner import clean_llm_json_response
    illisibles = 0
    for bloc in re.findall(r'```json\s*\n(.*?)\n```', content, re.DOTALL):
        valeurs = _valeurs_json(bloc)
        if valeurs is None:
            json_data, perr = clean_llm_json_response(bloc)
            valeurs = [json_data] if isinstance(json_data, (dict, list)) else None
            logger.warning(f"[Raj] JSON {'recovered after issue' if valeurs else 'parse error (unrecoverable)'}: {perr}")
        if valeurs is None:
            illisibles += 1
            continue
        for v in valeurs:
            _prendre(v, result, phase)
    result["success"] = len(result["operations"]) > 0

    # Also extract any XML files (for flows, layouts)
    xml_files = _parse_xml_files(content)
    if xml_files:
        from app.services.champs_metadonnees import reparer_texte_xml
        result["files"] = {p: reparer_texte_xml(x) if p.endswith(".xml") else x for p, x in xml_files.items()}
        result["success"] = True

    # If no JSON but we have the raw content, try to parse it directly
    if not result["operations"] and not result["files"]:
        # FIX-PARSE-ADMIN-001 : recovery robuste sur la reponse entiere
        valeurs, perr = _valeurs_json(content), None
        if valeurs is None:
            json_data, perr = clean_llm_json_response(content)
            valeurs = [json_data] if isinstance(json_data, (dict, list)) else []
        for v in valeurs:
            _prendre(v, result, phase)
        result["success"] = len(result["operations"]) > 0
        if perr:
            logger.warning(f"[Raj] whole-response JSON recovered after issue: {perr}")

    if illisibles and not result.get("out_of_scope"):
        # Le reste a beau etre lisible, un composant manquerait sans que personne le sache.
        result["success"] = False
        result["error"] = f"{illisibles} bloc(s) JSON illisible(s) dans la reponse"
        return result

    if not result["success"] and not result.get("out_of_scope"):
        result["error"] = "reponse sans operation ni fichier lisible"  # cause dite, plus un lot vide sans raison
    return result


# ============================================================================
# ADMIN AGENT CLASS -- Importable + CLI compatible
# ============================================================================
class AdminAgent(BaseAgent):
    """
    Raj (Salesforce Admin) Agent - Spec + Build + Build_v2 modes.

    P3 refactoring: importable class replacing subprocess-only script.
    Used by agent_executor.py for direct invocation (no subprocess overhead).

    Modes:
        - spec: Generate admin configuration specifications for SDS document
        - build: Generate real Salesforce metadata XML
        - build_v2: Generate JSON plan for Tooling API (phases 1/4/5)

    Usage (import):
        agent = AdminAgent()
        result = agent.run({"mode": "spec", "input_content": "..."})

    Usage (CLI):
        python salesforce_admin.py --mode spec --input input.json --output output.json

    Note: Module-level functions (generate_spec, generate_build, generate_build_v2,
    _parse_xml_files) and prompts (BUILD_V2_PHASE1_PROMPT, BUILD_V2_PHASE4_PROMPT,
    BUILD_V2_PHASE5_PROMPT) are preserved for direct import by
    phased_build_executor.py and tests.
    """

    # P10 : identité (single source of truth)
    agent_id = 'raj'
    agent_type = 'admin'
    display_name = 'Raj (Admin)'

    VALID_MODES = ("spec", "build", "build_v2")


    def run(self, task_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main entry point. Executes the agent and returns structured result.

        Args:
            task_data: dict with keys:
                - mode: "spec", "build", or "build_v2"
                - input_content: string content (raw text for spec, JSON string for build)
                - execution_id: int (optional, default 0)
                - project_id: int (optional, default 0)

        Returns:
            dict with agent output including "success" key.
        """
        mode = task_data.get("mode", "spec")
        input_content = task_data.get("input_content", "")
        execution_id = task_data.get("execution_id", 0)
        project_id = task_data.get("project_id", 0)

        if mode not in self.VALID_MODES:
            return {"success": False, "error": f"Unknown mode: {mode}. Valid: {self.VALID_MODES}"}

        if not input_content:
            return {"success": False, "error": "No input_content provided"}

        try:
            if mode == "spec":
                return self._execute_spec(input_content, execution_id, project_id)
            elif mode == "build":
                return self._execute_build(input_content, execution_id, project_id)
            else:  # build_v2
                return self._execute_build_v2(input_content, execution_id, project_id)
        except Exception as e:
            logger.error(f"AdminAgent error in mode '{mode}': {e}", exc_info=True)
            return {"success": False, "error": str(e)}

    # ------------------------------------------------------------------
    # SPEC MODE
    # ------------------------------------------------------------------
    def _execute_spec(
        self,
        input_content: str,
        execution_id: int,
        project_id: int,
    ) -> Dict[str, Any]:
        """Execute spec mode: generate admin specifications for SDS."""
        rag_context = self._get_rag_context(project_id=project_id)

        result = generate_spec(
            requirements=input_content,
            project_name=str(project_id),
            execution_id=str(execution_id),
            rag_context=rag_context,
        )

        if "success" not in result:
            result["success"] = True

        return result

    # ------------------------------------------------------------------
    # BUILD MODE
    # ------------------------------------------------------------------
    def _execute_build(
        self,
        input_content: str,
        execution_id: int,
        project_id: int,
    ) -> Dict[str, Any]:
        """Execute build mode: generate real Salesforce metadata."""
        try:
            input_data = json.loads(input_content) if isinstance(input_content, str) else input_content
        except (json.JSONDecodeError, TypeError):
            input_data = {"task": {"name": "Task", "description": str(input_content)}}

        task = input_data.get("task", input_data)
        rag_context = self._get_rag_context(project_id=project_id)

        result = generate_build(
            task,
            input_data.get("architecture_context", ""),
            str(execution_id),
            rag_context,
            input_data.get("previous_feedback", ""),
            input_data.get("solution_design"),
            input_data.get("gap_context", ""),
        )

        if "success" not in result:
            result["success"] = result.get("content", {}).get("file_count", 0) > 0

        return result

    # ------------------------------------------------------------------
    # BUILD V2 MODE
    # ------------------------------------------------------------------
    def _execute_build_v2(
        self,
        input_content: str,
        execution_id: int,
        project_id: int,
    ) -> Dict[str, Any]:
        """Execute build_v2 mode: generate JSON plan for Tooling API."""
        try:
            input_data = json.loads(input_content) if isinstance(input_content, str) else input_content
        except (json.JSONDecodeError, TypeError):
            return {"success": False, "error": "build_v2 requires JSON input with phase, target, task_description, context"}

        phase = input_data.get("phase", 1)
        target = input_data.get("target", "")
        task_description = input_data.get("task_description", "")
        context = input_data.get("context", {})
        rag_context = self._get_rag_context(project_id=project_id)

        return generate_build_v2(
            phase=phase,
            target=target,
            task_description=task_description,
            context=context,
            execution_id=str(execution_id),
            rag_context=rag_context,
        )

    # ------------------------------------------------------------------
    # RAG helper
    # ------------------------------------------------------------------
    def _get_rag_context(self, project_id: int = 0) -> str:
        """Fetch RAG context for Salesforce admin best practices."""
        if not RAG_AVAILABLE:
            return ""
        try:
            return get_salesforce_context(
                "Salesforce admin object relationships Master-Detail Lookup Rollup Summary field validation rules standard objects Case Account Contact",
                n_results=5,
                agent_type="admin",
                project_id=project_id or None,
            )
        except Exception as e:
            logger.warning(f"RAG context retrieval failed: {e}")
            return ""


# ============================================================================
# CLI MODE - Backward compatible subprocess entry point
# ============================================================================

if __name__ == "__main__":
    import sys
    import argparse
    from pathlib import Path

    # Add backend root to sys.path for CLI mode
    _backend_root = str(Path(__file__).resolve().parent.parent.parent)
    if _backend_root not in sys.path:
        sys.path.insert(0, _backend_root)

    parser = argparse.ArgumentParser(description='Raj - Salesforce Admin (Dual Mode)')
    parser.add_argument('--mode', required=True, choices=['spec', 'build'])
    parser.add_argument('--input', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--execution-id', default='0')
    parser.add_argument('--project-id', default='unknown')
    parser.add_argument('--use-rag', action='store_true', default=True)
    args = parser.parse_args()

    try:
        with open(args.input, 'r', encoding='utf-8') as f:
            input_content = f.read()

        agent = AdminAgent()
        task_data = {
            "mode": args.mode,
            "input_content": input_content,
            "execution_id": args.execution_id,
            "project_id": args.project_id,
        }
        result = agent.run(task_data)

        with open(args.output, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
        print(json.dumps({"success": result.get("success", True), "mode": args.mode}))

    except Exception as e:
        with open(args.output, 'w') as f:
            json.dump({"agent_id": "raj", "success": False, "error": str(e)}, f)
        print(json.dumps({"success": False, "error": str(e)}))
        sys.exit(1)
