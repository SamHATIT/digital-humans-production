/** Essai 205 (24/12/2026) : titre de couverture, et branchements de la case S9 dans chaque écran d'accord. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { wordEnPreparation } from '../src/lib/versionWord.ts';
import { libelleGravite, titreCouverture } from '../src/lib/couvertureConception.ts';

const src = (f: string) => readFileSync(new URL(`../src/${f}`, import.meta.url), 'utf8');

test('le titre compte les besoins et garde la note en détail', () => {
  const a = titreCouverture({ score: 94.8, couverts: 17, total: 19 }, 'fr');
  assert.equal(a.principal, '17 besoins sur 19 trouvés dans la conception, 2 à vérifier');
  assert.match(a.detail!, /94 %/);
  assert.equal(a.complet, false);
  assert.match(titreCouverture({ score: 94.8, couverts: 17, total: 19, revisions: 2 }, 'en').principal, /17 of 19 .*after 2 revisions, 2 to check/);
  const plein = titreCouverture({ score: 100, couverts: 19, total: 19 }, 'fr');
  assert.equal(plein.complet, true);
  assert.doesNotMatch(plein.principal, /vérifier/);
});

test('contrôle négatif : sans compte servi, la note seule, jamais arrondie à 100', () => {
  const a = titreCouverture({ score: 99.6 }, 'fr');
  assert.equal(a.principal, 'Couverture : 99 %');
  assert.equal(a.detail, null);
  assert.equal(a.complet, false);
});

test('gravité en clair, valeur inconnue montrée telle quelle', () => {
  assert.equal(libelleGravite('high', 'fr'), 'Important :');
  assert.equal(libelleGravite('bizarre', 'fr'), 'bizarre :');
});

test('les deux écrans transmettent le compte des besoins', () => {
  for (const f of ['studio/Salle.tsx', 'pages/ExecutionMonitoringPage.tsx']) {
    assert.match(src(f), /besoinsCouverts=\{extra\?\.besoins_couverts/);
    assert.match(src(f), /besoinsTotal=\{extra\?\.besoins_total/);
  }
});

test('S9 : chaque écran d’accord montre la case et y soumet son bouton', () => {
  for (const [f, bouton] of [
    ['components/OpusConsentDialog.tsx', /disabled=\{busy \|\| !accordPossible\(/],
    ['pages/CadragePage.tsx', /disabled=\{[^}]*!accordPossible\(/],
    ['studio/CarteConsentement.tsx', /disabled=\{[^}]*!accordPossible\(/],
    ['studio/PorteCasUsage.tsx', /corpsValidation\(r, \{[^}]*compris \}\)/],
  ] as const) {
    assert.match(src(f), /<NoticeModele [^>]*onCompris=/, f);
    assert.match(src(f), bouton, f);
  }
});

test('Word : en préparation pendant les phases du SDS, disponible ensuite', () => {
  for (const e of ['sds_phase5_running', 'sds_phase4_running', 'SDS_PHASE3_RUNNING']) assert.equal(wordEnPreparation({ execution_state: e }), true, e);
  for (const e of ['sds_complete', 'build_running', null]) assert.equal(wordEnPreparation({ execution_state: e }), false, String(e));
  assert.match(src('studio/Ecrans.tsx'), /disabled=\{word === 'envoi' \|\| enPreparation\}/);
});
