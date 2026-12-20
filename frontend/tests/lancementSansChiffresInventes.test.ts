/**
 * Mission parcours org / mention IA (19/12/2026), §2 — la page de lancement
 * affichait « ≈ $0.11 · 3 to 5 minutes » (SDS) et « ≈ $0.40 · 6 to 12 minutes »
 * (BUILD), écrits en dur. Mesuré : SDS Fontanel (67 UC) ≈ 12 700 crédits, plus
 * d'une heure. Aucune estimation globale n'est calculée par le serveur avant le
 * lancement : les chiffres sont retirés ; le texte dit ce qui sera soumis.
 *
 *   node --experimental-strip-types --test frontend/tests/lancementSansChiffresInventes.test.ts
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { TEXTES_LANCEMENT } from '../src/lib/textesLancement.ts';

const SRC = join(import.meta.dirname, '..', 'src');

function fichiers(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? fichiers(join(dir, e.name)) : /\.tsx?$/.test(e.name) ? [join(dir, e.name)] : []);
}

// Un montant en dollars écrit en dur (« $0.11 », « 0,40 $ ») ou une fourchette de minutes.
// « 3.5 ${…} » (classe Tailwind suivie d'une interpolation) n'est pas un prix.
const PRIX_EN_DUR = /\$\s?\d|\d[.,]\d\d\s?\$(?!\{)/;
// Les commentaires peuvent citer l'ancien texte.
const COMMENTAIRE = /^\s*(\*|\/\/|\/\*)/;
const DUREE_EN_DUR = /\d+\s+(to|à)\s+\d+\s+min/;

test('aucune page du studio n’écrit un prix en dollars ou une fourchette de minutes en dur', () => {
  const fautifs: string[] = [];
  for (const f of fichiers(SRC)) {
    readFileSync(f, 'utf8').split('\n').forEach((l, i) => {
      if (!COMMENTAIRE.test(l) && (PRIX_EN_DUR.test(l) || DUREE_EN_DUR.test(l))) fautifs.push(`${f.slice(SRC.length + 1)}:${i + 1}: ${l.trim()}`);
    });
  }
  assert.deepEqual(fautifs, []);
});

test('les textes de lancement parlent en crédits, sans chiffre de coût inventé', () => {
  for (const cle of ['sds', 'build'] as const) {
    for (const lang of ['fr', 'en'] as const) {
      const s = TEXTES_LANCEMENT[cle][lang];
      assert.ok(s.length > 0);
      assert.doesNotMatch(s, /\$|€/);
      assert.match(s, lang === 'fr' ? /crédits/ : /credits/);
    }
  }
  assert.equal(TEXTES_LANCEMENT.sds.fr,
    'Coût en crédits, selon le nombre de cas d’usage : si un agent passe par Opus, le montant vous est soumis avant le lancement, puis après les cas d’usage. Durée selon le périmètre — plus d’une heure pour une soixantaine de cas d’usage.');
  assert.equal(TEXTES_LANCEMENT.build.fr, 'Coût en crédits et durée selon le SDS validé.');
});
