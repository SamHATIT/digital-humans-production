/**
 * UI adaptative, lot C — logique pure des vues interactives
 * (carte des use cases d'Olivia, schéma de Marcus, couverture d'Emma).
 *
 * Les fixtures reprennent les formes mesurées sur dh_ui_db le 03/12/2026 :
 * - UC : `sf_objects[]` (famille récente) ou `salesforce_components.objects`
 *   (famille ancienne), parfois des objets `{api_name}` ; UC non parsés ;
 * - couverture d'Emma, trois familles : F1 `critical_gaps[{id, category,
 *   severity, what_is_missing, fix_instruction{action, target_path, content,
 *   uc_refs}}]` + `by_category` ; F2 `coverage_by_requirement` (indexé par UC)
 *   + `critical_gaps[{element_type, element_value, uc_refs, recommendation}]` ;
 *   F3 `coverage_report.gaps[{gap_id, uc_id, element_type, element_value}]` ;
 * - écarts de Marcus : `gaps[{id, category (MAJUSCULES), uc_refs,
 *   gap_description, complexity, priority?}]`.
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  automationsDeObjet,
  choisirLivrables,
  cleObjet,
  couvertureParBr,
  ecartsEmma,
  ecartsMarcus,
  filtrerUcs,
  identDepuisIdNoeud,
  indicateursCarte,
  lireUcs,
  objetsDuModele,
  optionsCarte,
  relationsDeObjet,
  scoreGlobal,
  scoresParSection,
  sectionDe,
  trierEcarts,
  ucsCitantObjet,
  SANS_BR,
  type ContexteEcarts,
  type UseCaseItem,
} from '../src/components/vues/modele.ts';
import { relationsDe } from '../src/components/deliverables/erd.ts';

const item = (id: string, br: string | null, content: Record<string, unknown> | null, raw: string | null = null): UseCaseItem => ({
  item_id: id, parent_ref: br, item_type: content ? 'use_case' : 'use_case_raw',
  parse_success: content !== null, content, content_raw: raw,
});

const ITEMS: UseCaseItem[] = [
  item('UC-001-01', 'BR-001', { id: 'UC-001-01', title: 'Créer la requête depuis un email', actor: 'Système', sf_objects: ['Case', 'EmailMessage'] }),
  item('UC-001-02', 'BR-001', { id: 'UC-001-02', title: 'Rattacher le contact', actor: 'Agent support', sf_objects: ['Contact', 'Case (standard)'] }),
  item('UC-002-01', 'BR-002', { id: 'UC-002-01', title: 'Brouillon de réponse IA', actor: 'Agent support',
    salesforce_components: { objects: [{ api_name: 'AI_Response_Draft__c' }, 'Case'] }, main_flow: ['Générer un écrit avec Knowledge'] }),
  item('UC-003-01', 'BR-003', null, 'texte brut non structuré'),
  item('UC-009-01', null, { id: 'UC-009-01', title: 'Purge RGPD', actor: 'Administrateur', sf_objects: 'Data_Retention_Log__c' }),
];

// ------------------------------------------------------------------ C1

test('lireUcs : BR, acteur, objets des deux familles, UC non parsé gardé', () => {
  const ucs = lireUcs(ITEMS);
  assert.equal(ucs.length, 5);
  assert.deepEqual(ucs.map((u) => u.br), ['BR-001', 'BR-001', 'BR-002', 'BR-003', SANS_BR]);
  assert.deepEqual(ucs[2].objets, ['AI_Response_Draft__c', 'Case']);
  assert.deepEqual(ucs[4].objets, ['Data_Retention_Log__c'], 'une chaîne seule vaut une liste d\'un objet');
  assert.equal(ucs[3].parse, false);
  assert.equal(ucs[3].brut, 'texte brut non structuré');
  assert.deepEqual(ucs[3].objets, []);
});

test('lireUcs : parent_br du contenu quand parent_ref manque', () => {
  const [u] = lireUcs([item('UC-1', null, { id: 'UC-1', parent_br: 'BR-007' })]);
  assert.equal(u.br, 'BR-007');
});

test('cleObjet : casse et suffixe descriptif ignorés', () => {
  assert.equal(cleObjet('Case'), cleObjet('case'));
  assert.equal(cleObjet('Case (standard)'), 'case');
  assert.notEqual(cleObjet('Case'), cleObjet('CaseComment'));
  assert.equal(cleObjet('  '), '');
});

test('filtrerUcs : acteur, objet, BR, texte, et leur combinaison', () => {
  const ucs = lireUcs(ITEMS);
  const ids = (l: { id: string }[]) => l.map((u) => u.id);
  assert.deepEqual(ids(filtrerUcs(ucs, {})), ids(ucs), 'aucun filtre : tout');
  assert.deepEqual(ids(filtrerUcs(ucs, { acteur: 'Agent support' })), ['UC-001-02', 'UC-002-01']);
  assert.deepEqual(ids(filtrerUcs(ucs, { objet: 'case' })), ['UC-001-01', 'UC-001-02', 'UC-002-01'], '« Case (standard) » compte pour Case');
  assert.deepEqual(ids(filtrerUcs(ucs, { br: 'BR-001' })), ['UC-001-01', 'UC-001-02']);
  assert.deepEqual(ids(filtrerUcs(ucs, { br: SANS_BR })), ids(ucs), 'BR vide = pas de filtre BR');
  assert.deepEqual(ids(filtrerUcs(ucs, { texte: 'REPONSE' })), ['UC-002-01'], 'sans casse ni accent');
  assert.deepEqual(ids(filtrerUcs(ucs, { texte: 'knowledge' })), ['UC-002-01'], 'cherche aussi dans le scénario');
  assert.deepEqual(ids(filtrerUcs(ucs, { texte: 'brut non' })), ['UC-003-01'], 'un UC non parsé se cherche dans son texte brut');
  assert.deepEqual(ids(filtrerUcs(ucs, { acteur: 'Agent support', objet: 'Contact' })), ['UC-001-02']);
  // Contrôle négatif : un objet que personne ne cite ne rend rien.
  assert.deepEqual(filtrerUcs(ucs, { objet: 'Opportunity' }), []);
  // Contrôle négatif : « Case » ne doit pas attraper « CaseComment ».
  assert.deepEqual(filtrerUcs(lireUcs([item('X', 'BR-1', { id: 'X', sf_objects: ['CaseComment'] })]), { objet: 'Case' }), []);
});

test('optionsCarte : valeurs distinctes comptées, objets regroupés par clé', () => {
  const o = optionsCarte(lireUcs(ITEMS));
  assert.deepEqual(o.acteurs, [
    { valeur: 'Administrateur', n: 1 }, { valeur: 'Agent support', n: 2 }, { valeur: 'Système', n: 1 },
  ]);
  const caseOpt = o.objets.find((x) => cleObjet(x.valeur) === 'case');
  assert.deepEqual(caseOpt, { valeur: 'Case', n: 3 }, 'Case et « Case (standard) » ne font qu\'une option');
  assert.deepEqual(o.brs.map((b) => [b.valeur, b.n]), [['BR-001', 2], ['BR-002', 1], ['BR-003', 1], [SANS_BR, 1]]);
});

test('indicateursCarte : UC par BR, non parsés, écart annoncé / lu', () => {
  const ind = indicateursCarte(lireUcs(ITEMS), 7);
  assert.equal(ind.total, 5);
  assert.equal(ind.nonParses, 1);
  assert.equal(ind.annonce, 7);
  assert.equal(ind.ecart, 2);
  assert.deepEqual(ind.parBr.find((b) => b.br === 'BR-003'), { br: 'BR-003', n: 1, nonParses: 1 });
  // Contrôles négatifs : total conforme ou non annoncé → pas d'écart.
  assert.equal(indicateursCarte(lireUcs(ITEMS), 5).ecart, null);
  assert.equal(indicateursCarte(lireUcs(ITEMS), undefined).ecart, null);
  assert.equal(indicateursCarte(lireUcs(ITEMS), 'n/a').annonce, null);
});

// ------------------------------------------------------------------ C2

const DM = {
  custom_objects: [
    { api_name: 'AI_Response_Draft__c', label: 'Brouillon IA', fields: [{ api_name: 'Case__c', type: 'Lookup' }, { api_name: 'Body__c', type: 'LongTextArea' }] },
  ],
  standard_objects: [{ api_name: 'Case', custom_fields: [{ api_name: 'Routing_Status__c' }] }, { name: 'Contact' }],
  relationships: [
    { from: 'AI_Response_Draft__c', to: 'Case', type: 'Lookup', field: 'Case__c' },
    { parent: 'Contact', child: 'Case', type: 'Lookup', field: 'ContactId' },
    { parent: 'Case / EmailMessage', child: 'Attachment_Log__c', type: 'Lookup' },
  ],
};

const AD = {
  flows: [
    { api_name: 'Case_Route', type: 'Record-Triggered', trigger: { object: 'Case', event: 'After Insert' } },
    { api_name: 'Draft_Notify', trigger: 'After insert on AI_Response_Draft__c' },
    { api_name: 'Nightly', object: 'Contact' },
    { api_name: 'Text_Mention', trigger: 'Runs in case of error' },
  ],
  apex_triggers: [{ name: 'CaseTrigger', object: 'Case', events: ['before insert'] }],
  validation_rules: [{ name: 'Case_Required_Type', object: 'case' }],
  batch_jobs: [{ name: 'Purge', related_objects: ['Case', 'EmailMessage'] }],
  scheduled_jobs: [{ name: 'Sans_Objet' }],
  notes: 'texte libre',
};

test('objetsDuModele : personnalisés et standard, champs des deux conventions', () => {
  const o = objetsDuModele(DM);
  assert.deepEqual(o.map((x) => [x.api, x.standard, x.champs.length]), [
    ['AI_Response_Draft__c', false, 2], ['Case', true, 1], ['Contact', true, 0],
  ]);
  assert.deepEqual(objetsDuModele(undefined), []);
});

test('relationsDeObjet : parent ou enfant, polymorphe scindé', () => {
  const rels = relationsDe(DM);
  assert.equal(relationsDeObjet(rels, 'Case').length, 3, 'Case : enfant de Contact, parent du brouillon et du journal');
  assert.equal(relationsDeObjet(rels, 'EmailMessage').length, 1);
  assert.deepEqual(relationsDeObjet(rels, 'Account'), []);
});

test('automationsDeObjet : champs explicites, déclencheur texte en mot entier, sans faux positif', () => {
  const noms = (api: string) => automationsDeObjet(AD, api).map((a) => a.nom).sort();
  assert.deepEqual(noms('Case'), ['CaseTrigger', 'Case_Required_Type', 'Case_Route', 'Purge']);
  assert.deepEqual(noms('AI_Response_Draft__c'), ['Draft_Notify']);
  assert.deepEqual(noms('Contact'), ['Nightly']);
  // Contrôle négatif : « in case of » n'est pas l'objet Case ; un objet sans automatisation ne rend rien.
  assert.ok(!noms('Case').includes('Text_Mention'));
  assert.deepEqual(noms('Account'), []);
  assert.deepEqual(automationsDeObjet(undefined, 'Case'), []);
  assert.equal(automationsDeObjet(AD, 'Case').find((a) => a.nom === 'CaseTrigger')?.famille, 'apex_triggers');
});

test('ucsCitantObjet : les UC qui citent l\'objet, et eux seuls', () => {
  const ucs = lireUcs(ITEMS);
  assert.deepEqual(ucsCitantObjet(ucs, 'Case').map((u) => u.id), ['UC-001-01', 'UC-001-02', 'UC-002-01']);
  assert.deepEqual(ucsCitantObjet(ucs, 'AI_Response_Draft__c').map((u) => u.id), ['UC-002-01']);
  assert.deepEqual(ucsCitantObjet(ucs, 'Opportunity'), []);
});

test('identDepuisIdNoeud : identifiant d\'entité Mermaid 11 (mesuré : « <id>-entity-<nom>-<n> »)', () => {
  assert.equal(identDepuisIdNoeud('mermaid-diagram-3-entity-Case-0'), 'Case');
  assert.equal(identDepuisIdNoeud('mermaid-diagram-12-entity-AI_Response_Draft__c-14'), 'AI_Response_Draft__c');
  assert.equal(identDepuisIdNoeud('mermaid-diagram-3-entity-Case_Comment__c-1'), 'Case_Comment__c');
  assert.equal(identDepuisIdNoeud('mermaid-diagram-3'), null);
  assert.equal(identDepuisIdNoeud('edge-Case-Contact'), null);
});

// ------------------------------------------------------------------ C3

const CTX: ContexteEcarts = {
  brDeUc: new Map([['UC-001-01', 'BR-001'], ['UC-001-02', 'BR-001'], ['UC-002-01', 'BR-002']]),
  objetsConnus: ['Case', 'Contact', 'AI_Response_Draft__c'],
};

const COV_F1 = {
  overall_coverage_score: 90.0,
  by_category: {
    data_model: { score: 50.0, missing: ['caseshare'] },
    automation: { score: 100.0, missing: [] },
    uc_traceability: { score: 95.0, covered: 19, total: 20, coverage_pct: 95.0 },
  },
  critical_gaps: [
    { id: 'GAP-002', category: 'automation', severity: 'medium', what_is_missing: 'Flow de routage absent sur Case.',
      fix_instruction: { action: 'ADD_FLOW', target_path: 'automation_design.flows', content: { api_name: 'Route', object: 'Case' }, uc_refs: ['UC-001-01'] } },
    { id: 'GAP-001', category: 'data_model', severity: 'high', what_is_missing: "L'objet AI_Response_Suggestion__c est absent, il complète AI_Response_Draft__c.",
      fix_instruction: { action: 'ADD_OBJECT', target_path: 'data_model.custom_objects', content: { api_name: 'AI_Response_Suggestion__c' }, uc_refs: [] } },
    { id: 'GAP-003', category: 'DATA_MODEL', severity: 'critical', what_is_missing: 'À traiter in case of doubt.', uc_refs: ['UC-002-01'] },
    { id: 'GAP-004', category: 'uc_traceability', severity: 'low', what_is_missing: 'Traçabilité incomplète.' },
  ],
  uncovered_use_cases: [{ id: 'UC-001-02', title: 'Rattacher le contact', parent_br: 'BR-001' }],
};

const COV_F2 = {
  overall_coverage_score: 82,
  coverage_by_category: { data_model: { score: 88, covered: ['a'], gaps: ['b'] }, security: { score: 60, covered: [], gaps: ['FLS'] } },
  coverage_by_requirement: {
    'UC-001-01': { title: 'x', coverage_score: 90 }, 'UC-001-02': { title: 'y', coverage_score: 70 }, 'UC-002-01': { title: 'z', coverage_score: 40 },
  },
  critical_gaps: [
    { element_type: 'custom_object', element_value: 'Rental_Line_Item__c', severity: 'high', uc_refs: ['UC-002-01'], recommendation: 'Ajouter un objet de jonction' },
    { element_type: 'sf_field', element_value: 'Contact.Preferred_Language__c', severity: 'medium', uc_refs: ['UC-001-02'], recommendation: 'Champ' },
  ],
};

const COV_F3 = {
  coverage_score: 71.5,
  coverage_report: {
    coverage_score: 71.5,
    gaps: [{ gap_id: 'GAP-001', uc_id: 'UC-001-01', element_type: 'sf_field', element_value: 'Vehicle__c.Total__c', severity: 'high', recommendation: 'Rollup' }],
  },
};

const GAP_MARCUS = {
  gaps: [
    { id: 'GAP-001-01', category: 'DATA_MODEL', uc_refs: ['UC-001-01', 'UC-002-01'], gap_description: 'Configurer Case et ses valeurs.', complexity: 'HIGH', assigned_agent: 'Raj' },
    { id: 'GAP-002-01', category: 'UI', uc_refs: [], gap_description: 'Page Lightning', complexity: 'LOW', priority: 'Critical' },
    { id: 'GAP-003-01', category: 'OTHER', uc_refs: ['UC-005-01'], gap_description: 'Formation', complexity: 'LOW' },
  ],
};

test('sectionDe : catégorie ou chemin cible vers une section de Marcus', () => {
  assert.equal(sectionDe('data_model'), 'data_model');
  assert.equal(sectionDe('DATA_MODEL'), 'data_model');
  assert.equal(sectionDe('automation'), 'automation_design');
  assert.equal(sectionDe('UI'), 'ui_components');
  assert.equal(sectionDe('SECURITY'), 'security_model');
  assert.equal(sectionDe('INTEGRATION'), 'integration_points');
  assert.equal(sectionDe('uc_traceability'), 'uc_traceability');
  assert.equal(sectionDe('', 'automation_design.flows'), 'automation_design', 'le chemin cible prime quand il existe');
  // F2/F3 sans catégorie : le type d'élément d'Emma (objet, champ) relève du modèle de données.
  assert.equal(sectionDe('sf_object'), 'data_model');
  assert.equal(sectionDe('sf_field'), 'data_model');
  assert.equal(sectionDe('custom_object'), 'data_model');
  assert.equal(sectionDe('ui_component'), 'ui_components');
  assert.equal(sectionDe('automation_rule'), null, 'type inconnu : pas de section');
  assert.equal(sectionDe('OTHER'), null, 'pas de section inventée');
  assert.equal(sectionDe(''), null);
});

test('ecartsEmma F1 : UC du correctif, BR déduites des UC, objets explicites ou cités', () => {
  const e = ecartsEmma(COV_F1, CTX);
  const g2 = e.find((x) => x.id === 'GAP-002')!;
  assert.deepEqual([g2.severite, g2.section, g2.ucs, g2.brs, g2.objets], ['medium', 'automation_design', ['UC-001-01'], ['BR-001'], ['Case']]);
  const g1 = e.find((x) => x.id === 'GAP-001')!;
  assert.deepEqual(g1.objets.sort(), ['AI_Response_Draft__c', 'AI_Response_Suggestion__c'], 'objet à créer + objet connu cité');
  assert.deepEqual(g1.brs, [], 'aucune UC : aucune BR inventée');
  const g3 = e.find((x) => x.id === 'GAP-003')!;
  assert.deepEqual(g3.objets, [], 'contrôle négatif : « in case of » ne cite pas Case');
  assert.deepEqual(g3.brs, ['BR-002']);
  assert.equal(g3.section, 'data_model');
  assert.ok(e.every((x) => x.source === 'emma'));
});

test('ecartsEmma F2 et F3 : element_value, champ « Objet.Champ », uc_id', () => {
  const f2 = ecartsEmma(COV_F2, CTX);
  assert.equal(f2.length, 2);
  assert.deepEqual(f2[0].objets, ['Rental_Line_Item__c']);
  assert.equal(f2[0].texte, 'Rental_Line_Item__c');
  assert.equal(f2[0].recommandation, 'Ajouter un objet de jonction');
  assert.deepEqual(f2[1].objets, ['Contact']);
  assert.deepEqual(f2[1].brs, ['BR-001']);
  assert.ok(f2[0].id && f2[1].id && f2[0].id !== f2[1].id, 'identifiant stable même sans id');
  const f3 = ecartsEmma(COV_F3, CTX);
  assert.deepEqual([f3[0].id, f3[0].ucs, f3[0].brs, f3[0].objets], ['GAP-001', ['UC-001-01'], ['BR-001'], ['Vehicle__c']]);
  assert.deepEqual(ecartsEmma({}, CTX), []);
});

test('ecartsMarcus : sévérité seulement si priority, section depuis la catégorie', () => {
  const e = ecartsMarcus(GAP_MARCUS, CTX);
  assert.equal(e.length, 3);
  assert.deepEqual([e[0].severite, e[0].section, e[0].brs, e[0].objets], ['', 'data_model', ['BR-001', 'BR-002'], ['Case']]);
  assert.equal(e[1].severite, 'critical');
  assert.equal(e[2].section, null);
  // Contrôle négatif : une UC absente de deliverable_items ne donne aucune BR (pas de « UC-005 → BR-005 » deviné).
  assert.deepEqual([e[2].ucs, e[2].brs], [['UC-005-01'], []]);
  assert.ok(e.every((x) => x.source === 'marcus'));
});

test('trierEcarts : critiques en tête, sévérité inconnue en dernier, puis identifiant', () => {
  const tous = [...ecartsEmma(COV_F1, CTX), ...ecartsMarcus(GAP_MARCUS, CTX)];
  const ordre = trierEcarts(tous).map((x) => `${x.severite || '?'}:${x.id}`);
  assert.deepEqual(ordre, [
    'critical:GAP-002-01', 'critical:GAP-003', 'high:GAP-001', 'medium:GAP-002', 'low:GAP-004', '?:GAP-001-01', '?:GAP-003-01',
  ]);
  assert.notEqual(trierEcarts(tous), tous, 'ne modifie pas la liste reçue');
});

test('scoreGlobal et scoresParSection : trois familles', () => {
  assert.equal(scoreGlobal(COV_F1), 90);
  assert.equal(scoreGlobal(COV_F3), 71.5);
  assert.equal(scoreGlobal({}), null);
  assert.deepEqual(scoresParSection(COV_F1).map((s) => [s.categorie, s.section, s.score]), [
    ['data_model', 'data_model', 50], ['automation', 'automation_design', 100], ['uc_traceability', 'uc_traceability', 95],
  ]);
  assert.deepEqual(scoresParSection(COV_F2).map((s) => [s.categorie, s.score]), [['data_model', 88], ['security', 60]]);
  assert.deepEqual(scoresParSection(COV_F3), []);
});

test('couvertureParBr : écarts, pire sévérité, UC non couvertes, score moyen des UC (F2 seulement)', () => {
  const ucs = lireUcs(ITEMS);
  const f1 = couvertureParBr(trierEcarts(ecartsEmma(COV_F1, CTX)), ucs, COV_F1);
  assert.deepEqual(f1.map((b) => [b.br, b.ecarts, b.pire, b.score, b.nonCouverts]), [
    ['BR-002', 1, 'critical', null, []],
    ['BR-001', 1, 'medium', null, ['UC-001-02']],
    ['BR-003', 0, '', null, []],
    [SANS_BR, 0, '', null, []],
  ]);
  const f2 = couvertureParBr(ecartsEmma(COV_F2, CTX), ucs, COV_F2);
  assert.equal(f2.find((b) => b.br === 'BR-001')?.score, 80, 'moyenne de 90 et 70');
  assert.equal(f2.find((b) => b.br === 'BR-002')?.score, 40);
  assert.equal(f2.find((b) => b.br === 'BR-003')?.score, null, 'contrôle négatif : pas de score pour une BR sans UC notée');
});

test('choisirLivrables : conception complète la plus récente d\'abord, patchs exclus', () => {
  const r = choisirLivrables([
    { id: 10, deliverable_type: 'ba_use_cases' },
    { id: 11, deliverable_type: 'pm_br_extraction' },
    { id: 12, deliverable_type: 'architect_solution_design' },
    { id: 13, deliverable_type: 'research_analyst_coverage_report' },
    { id: 14, deliverable_type: 'architect_gap_analysis' },
    { id: 15, deliverable_type: 'architect_solution_design_revised_patch_data_model' },
    { id: 16, deliverable_type: 'architect_solution_design_revised' },
    { id: 17, deliverable_type: 'research_analyst_coverage_report' },
    { id: 18, deliverable_type: 'architect_solution_design_rev2' },
  ]);
  assert.deepEqual(r, { conceptions: [18, 16, 12], couverture: 17, couverturesAutres: 1, ecarts: 14, useCases: 10, exigences: 11 });
  assert.deepEqual(choisirLivrables([]), { conceptions: [], couverture: null, couverturesAutres: 0, ecarts: null, useCases: null, exigences: null });
});
