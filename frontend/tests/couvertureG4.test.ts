/**
 * Mission G / G4 — les vrais écarts visibles, les faux écarts à part.
 * `node --test --experimental-strip-types tests/couvertureG4.test.ts`
 *
 * Données réelles : validation de la conception 1217 de l'exécution 196 rejouée par F2
 * sur Sonnet (8 écarts restants, 6 levés par citation vérifiée).
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import { ecranEcartsEmma, phraseCouverture } from '../src/studio/logique/ecrans.ts';

const R1217 = JSON.parse(readFileSync(
  new URL('../../docs/missions/preuves-f2/rejeu_sonnet/validation_1217.json', import.meta.url), 'utf8')).content;

test('1217 : 8 écarts confirmés en tête, 6 levés à part avec leur citation', () => {
  const e = ecranEcartsEmma(R1217);
  assert.equal(e.ecarts.length, 8);
  assert.equal(e.leves.length, 6);
  for (const l of e.leves) {
    assert.ok(l.citation.length > 0, l.id);
    assert.ok(l.element.length > 0, l.id);
  }
  const confirmes = new Set(e.ecarts.map((g) => g.manque));
  for (const l of e.leves) assert.ok(![...confirmes].some((m) => m.includes(`« ${l.element} »`)), l.element);
  assert.deepEqual(e.leves.find((l) => l.element === 'AiAuthoringBundle')?.citation,
    'décrit en Agent Script (AiAuthoringBundle)');
});

test('la phrase dit les confirmés, puis les levés à part', () => {
  const e = ecranEcartsEmma(R1217);
  assert.equal(phraseCouverture(e, 'fr'),
    'Couverture de la conception : 95,2 %. 8 écarts confirmés à arbitrer ; 6 autres levés par une citation de la conception, repliés plus bas.');
  assert.equal(phraseCouverture(e, 'en'),
    'Design coverage: 95.2 %. 8 confirmed gaps to settle; 6 others cleared by a quote from the design, folded below.');
});

test('sans levée : rien de replié, et la phrase ne parle pas de levées', () => {
  const e = ecranEcartsEmma({ overall_coverage_score: 99.4, verdict: 'APPROVED', critical_gaps: [
    { id: 'E-001', severity: 'high', element_type: 'CustomObject', element_value: 'BotVersion',
      what_is_missing: 'CustomObject « BotVersion » attendu par UC-018-03 : absent de la conception' }] });
  assert.deepEqual(e.leves, []);
  assert.equal(phraseCouverture(e, 'fr'), 'Couverture de la conception : 99,4 %. 1 écart confirmé à arbitrer.');
});

test('une levée obtenue de Marcus dit sa source', () => {
  const e = ecranEcartsEmma({ critical_gaps: [], ecarts_leves: [
    { id: 'E-4', element_type: 'CustomObject', element_value: 'Order', citation: 'non par Order', source: 'marcus' }] });
  assert.equal(e.leves[0].source, 'marcus');
  assert.equal(phraseCouverture(e, 'fr'),
    'Couverture de la conception : ? %. Aucun écart confirmé ; 1 autre levé par une citation de la conception, replié plus bas.');
});
