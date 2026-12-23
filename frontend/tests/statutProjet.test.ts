import test from 'node:test';
import assert from 'node:assert/strict';
import { LIBELLES_BUILD, peutRelancerBuild } from '../src/lib/statutProjet.ts';

test('BUILD arrêté : relance proposée', () => {
  for (const s of ['failed', 'cancelled', 'FAILED']) assert.equal(peutRelancerBuild('build_in_progress', s), true);
});
test('BUILD en cours, terminé, projet non approuvé ou statut inconnu : pas de relance', () => {
  for (const s of ['running', 'completed', 'pending', null, undefined]) assert.equal(peutRelancerBuild('build_in_progress', s), false);
  for (const p of ['build_completed', 'sds_approved', 'sds_generated', null]) assert.equal(peutRelancerBuild(p, 'failed'), false);
});
test('les deux états ont un libellé', () => assert.deepEqual(Object.keys(LIBELLES_BUILD), ['build_in_progress', 'build_completed']));
