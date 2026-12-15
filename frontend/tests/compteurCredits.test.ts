/**
 * Compteur de crédits de l'en-tête (08/12/2026, demande de Sam) : afficher le CONSOMMÉ
 * sur le quota (« 5 412 / 100 000 »), la barre suivant le consommé, et non plus le restant
 * (« 94 711 / 100 000 », lu comme une consommation).
 * `node --test --experimental-strip-types tests/compteurCredits.test.ts`
 *
 * Données : solde réel du compte admin en production le 08/12 à 16 h 56
 * (included 100 000, used 5 412, overage 0, available 94 588).
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { compteurCredits } from '../src/components/layout/compteurCredits.ts';

const TEAM = { available: 94_588, included_credits: 100_000, used_credits: 5_412, overage_credits: 0, daily_cap: null, daily_used: 0 };

test('palier payant : consommé sur le quota mensuel, barre au consommé', () => {
  const c = compteurCredits(TEAM);
  assert.equal(c.consomme, 5_412);
  assert.equal(c.quota, 100_000);
  assert.equal(c.restant, 94_588);
  assert.ok(Math.abs(c.ratio - 0.05412) < 1e-9, String(c.ratio));
});

test('contrôle négatif : ce n\'est plus le restant qui est affiché', () => {
  const c = compteurCredits(TEAM);
  assert.notEqual(c.consomme, TEAM.available);
  assert.ok(c.ratio < 0.5, 'la barre ne doit plus être presque pleine à 5 % de consommation');
});

test('dépassement accordé : il agrandit le quota, consommé + restant = quota', () => {
  const c = compteurCredits({ ...TEAM, used_credits: 101_000, overage_credits: 5_000, available: 4_000 });
  assert.equal(c.quota, 105_000);
  assert.equal(c.consomme + c.restant, c.quota);
});

test('palier Free : le plafond du jour est le quota, le consommé est celui du jour', () => {
  const c = compteurCredits({ available: 0, included_credits: 0, used_credits: 0, overage_credits: 0, daily_cap: 300, daily_used: 120 });
  assert.deepEqual([c.consomme, c.quota, c.restant], [120, 300, 180]);
  assert.ok(Math.abs(c.ratio - 0.4) < 1e-9);
});

test('consommé au-delà du quota : barre bornée à 100 %', () => {
  const c = compteurCredits({ ...TEAM, used_credits: 120_000, available: 0 });
  assert.equal(c.ratio, 1);
});

test('quota nul : pas de barre (ratio 0), le consommé reste affiché', () => {
  const c = compteurCredits({ available: 0, included_credits: 0, used_credits: 42, overage_credits: 0, daily_cap: null, daily_used: 0 });
  assert.deepEqual([c.consomme, c.quota, c.ratio], [42, 0, 0]);
});

// Packs de recharge (14/12/2026, décision de Sam) : le solde montre séparément les inclus du mois
// et les packs, avec l'expiration la plus proche. Le compteur du mois ne change pas de sens.
test('packs : ligne séparée avec crédits et expiration la plus proche', async () => {
  const { lignePacks } = await import('../src/components/layout/compteurCredits.ts');
  const b = { ...TEAM, packs_credits: 6_500, packs_expiration_proche: '2027-06-02T10:00:00+00:00' };
  assert.deepEqual(lignePacks(b), { credits: 6_500, expiration: '2027-06-02' });
  // le compteur du mois reste celui des inclus
  assert.equal(compteurCredits(b).quota, 100_000);
});

// 15/12/2026, décision de Sam : les packs sont perdus quand la résiliation prend effet. Le « gel »
// (pack d'un ancien abonné repassé en Free) n'existe plus : ni champ `packs_utilisables`, ni mention.
test('contrôle négatif : sans pack, pas de ligne ; plus de mention « gelés »', async () => {
  const { lignePacks } = await import('../src/components/layout/compteurCredits.ts');
  assert.equal(lignePacks(TEAM), null);
  assert.equal(lignePacks({ ...TEAM, packs_credits: 0, packs_expiration_proche: null }), null);
  const ligne = lignePacks({ ...TEAM, packs_credits: 1_500, packs_expiration_proche: '2027-01-01T00:00:00Z' });
  assert.equal(ligne && 'gele' in ligne, false);
  const { readFileSync } = await import('node:fs');
  const compteur = readFileSync(new URL('../src/components/layout/CreditCounter.tsx', import.meta.url), 'utf8');
  assert.doesNotMatch(compteur, /packs_utilisables|gelés|frozen/);
});
