/**
 * Relancer un SDS terminé à partir du WBS (23/12/2026) : proposé sur un SDS terminé seulement.
 *
 *   node --experimental-strip-types --test frontend/tests/relanceWbs.test.ts
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { relanceWbsProposee } from '../src/studio/logique/relanceWbs.ts';

test('un SDS terminé propose la relance au WBS', () => {
  assert.equal(relanceWbsProposee({ execution_state: 'sds_complete' }), true);
  assert.equal(relanceWbsProposee({ execution_state: 'SDS_COMPLETE' }), true);
});

test('contrôle négatif : ni en cours, ni à une porte, ni après un BUILD, ni sans état', () => {
  for (const etat of ['sds_phase4_running', 'waiting_sds_validation', 'waiting_architecture_validation',
    'build_queued', 'build_complete', 'deployed', 'failed', 'queued', '', null, undefined]) {
    assert.equal(relanceWbsProposee({ execution_state: etat }), false, String(etat));
  }
  assert.equal(relanceWbsProposee(null), false);
});
