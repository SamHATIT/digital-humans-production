/**
 * Packs de recharge (14/12/2026, décisions de Sam) : bloc d'achat des écrans de facturation.
 * `node --experimental-strip-types --test tests/packsCredits.test.ts`
 * Catalogue servi par `GET /api/billing/packs` (prix HT en centimes) ; achat par
 * `POST /api/billing/packs/{pack}/checkout` ; un refus est montré, jamais avalé (règle 6).
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { blocPacks, prixHT, motifRefusAchat } from '../src/lib/packsCredits.ts';

const LISTE = {
  packs: [
    { pack: '1500', credits: 1500, prix_ht_centimes: 1000, devise: 'eur', disponible: true, raison: null },
    { pack: '5000', credits: 5000, prix_ht_centimes: 3000, devise: 'eur', disponible: false,
      raison: 'prix Stripe non configuré (STRIPE_PRICE_ID_PACK_5000)' },
    { pack: '20000', credits: 20000, prix_ht_centimes: 11000, devise: 'eur', disponible: true, raison: null },
  ],
  validite_mois: 12, paliers: ['pro', 'team'], achetable: true, refus: null,
};

test('prix affichés hors taxes', () => {
  assert.match(prixHT(1000, 'fr'), /^10,00\s€ HT$/);
  assert.equal(prixHT(11000, 'en'), '€110.00 excl. VAT');
});

test('bloc Pro/Team : trois packs, prix au crédit, pack sans prix montré indisponible avec sa raison', () => {
  const b = blocPacks(LISTE, 'fr');
  assert.equal(b.visible, true);
  assert.deepEqual(b.packs.map((p) => [p.pack, p.achetable]), [['1500', true], ['5000', false], ['20000', true]]);
  assert.match(b.packs[1].note ?? '', /STRIPE_PRICE_ID_PACK_5000/);
  assert.match(b.packs[2].parCredit, /0,55\s?c/);
  assert.match(b.regles, /12 mois/);
  assert.match(b.regles, /inclus du mois d’abord/);
});

// 15/12/2026, décision de Sam (CGV, article 5) : la règle de résiliation est dite avant l'achat.
test('règles : les packs sont perdus quand la résiliation prend effet, sans remboursement', () => {
  assert.match(blocPacks(LISTE, 'fr').regles, /résiliation de l’abonnement prend effet, les crédits non utilisés des packs sont perdus, sans remboursement/);
  assert.match(blocPacks(LISTE, 'en').regles, /cancellation takes effect, unused pack credits are lost, with no refund/);
});

test('contrôle négatif : compte non autorisé — bloc visible, aucun achat possible, raison dite', () => {
  const b = blocPacks({ ...LISTE, achetable: false,
    refus: { code: 'sans_abonnement', raison: 'aucun abonnement actif' } }, 'fr');
  assert.equal(b.packs.every((p) => !p.achetable), true);
  assert.match(b.refus ?? '', /aucun abonnement actif/);
});

test('Free : le bloc ne s’affiche pas', () => {
  const b = blocPacks({ ...LISTE, achetable: false, refus: { code: 'palier', raison: 'réservés aux abonnements pro et team' } }, 'fr');
  assert.equal(b.visible, false);
});

test('motif d’un refus du serveur (403 détaillé, 503 texte)', () => {
  assert.equal(motifRefusAchat(403, { detail: { code: 'sans_abonnement', message: 'aucun abonnement actif' } }), 'aucun abonnement actif');
  assert.equal(motifRefusAchat(503, { detail: 'prix absent' }), 'prix absent');
  assert.equal(motifRefusAchat(500, null), 'HTTP 500');
});
