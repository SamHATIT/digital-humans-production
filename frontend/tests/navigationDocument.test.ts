/** Sommaire du SDS : page blanche au clic (Sam, 23/12/2026). Le défilement réel est vérifié dans Chrome. */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { avecNavigationInterne, SCRIPT_NAVIGATION } from '../src/lib/navigationDocument.ts';

test('le script est ajouté une fois, avant la dernière fermeture de body', () => {
  const r = avecNavigationInterne('<html><body><pre>&lt;/body&gt;</pre><p>x</p></BODY></html>');
  assert.equal(r.split(SCRIPT_NAVIGATION).length, 2);
  assert.ok(r.endsWith(SCRIPT_NAVIGATION + '</BODY></html>'));
});

test('un document sans body reste entier', () => {
  assert.equal(avecNavigationInterne('<p>x</p>'), '<p>x</p>' + SCRIPT_NAVIGATION);
});

test('seuls les liens internes sont interceptés', () => {
  assert.match(SCRIPT_NAVIGATION, /closest\('a\[href\^="#"\]'\)/);
});

test('la visionneuse l’utilise et son origine reste opaque', () => {
  const api = readFileSync(new URL('../src/services/api.ts', import.meta.url), 'utf8');
  assert.match(api, /cadre\.srcdoc = avecNavigationInterne\(contenu\)/);
  assert.match(api, /setAttribute\('sandbox', 'allow-scripts allow-modals'\)/);
});
