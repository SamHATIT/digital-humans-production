/** S7 — choix du nombre de cas par exigence. `node --test tests/casParExigence.test.ts` */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { choixAffiche, corpsReprise, detailOption, libelleOption, type ChoixCasUsage } from '../src/lib/casParExigence.ts';

const serveur: ChoixCasUsage = {
  exigences: 30, defaut: 2, indisponible: null,
  options: [
    { cas_par_exigence: 1, uc_max: 30, credits: 4000 },
    { cas_par_exigence: 2, uc_max: 60, credits: 7450 },
    { cas_par_exigence: 3, uc_max: 90, credits: 10900 },
  ],
};

test('sans choix : le défaut du serveur est coché, rien n’est envoyé', () => {
  assert.equal(choixAffiche(null, serveur), 2);
  assert.equal(choixAffiche(null, null), null);
  assert.deepEqual(corpsReprise(undefined, [], null), {});
});

test('le choix du client est coché et transmis', () => {
  assert.equal(choixAffiche(3, serveur), 3);
  assert.deepEqual(corpsReprise(undefined, [{ element_id: 'BR-001' }], 3), { annotations: [{ element_id: 'BR-001' }], cas_par_exigence: 3 });
  assert.deepEqual(corpsReprise('approve_architecture'), { action: 'approve_architecture' });
});

test('nombre de cas et coût affichés tels que servis, en français et en anglais', () => {
  const [un, deux] = serveur.options;
  assert.equal(libelleOption(un, 'en'), 'Up to 1 case per requirement');
  assert.equal(libelleOption(deux, 'fr'), '2 cas maximum par exigence');
  assert.equal(detailOption(deux, 'fr'), 'jusqu’à 60 cas, environ 7\u00a0450 crédits jusqu’au SDS');
  assert.equal(detailOption(deux, 'en'), 'up to 60 cases, about 7,450 credits to the SDS');
  assert.equal(detailOption({ ...deux, credits: null }, 'fr'), 'jusqu’à 60 cas');
});
