/**
 * VAGUE 2 / file C — GL-22 : écran de consentement Opus.
 *
 * Le site promet « Opus on opt-in, cost shown before each call ». Le backend
 * refuse un lancement Pro sans décision (409 `consentement_opus_requis`) et
 * un montant accepté qui n'est plus l'estimation (409
 * `consentement_opus_montant_perime`). Ce module lit ces refus, construit le
 * corps du lancement et porte le texte de l'écran ; la page ne fait que rendre.
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { parseApiError } from '../src/lib/apiContracts.ts';
import {
  OPUS_CONSENT_TEXT_VERSION,
  buildStartBody,
  opusConsentText,
  readOpusConsentRequest,
} from '../src/lib/opusConsent.ts';

// 15/12/2026 : consentement en deux temps (forme v4 du serveur). Pro : Marcus seul sur Opus, premier
// temps à 0 ; Marcus est annoncé par cas d'usage et proposé après Olivia.
const estimation = {
  requis: true,
  modele: 'claude-opus-5-5',
  modele_repli: 'claude-sonnet-5-5',
  deux_temps: true,
  agents_opus: ['marcus'],
  agents_premier_temps: [],
  parts_agents: {},
  credits_agents_estimes: 0,
  credits_reserve_juge: 0,
  credits_estimes: 0,
  credits_repli_estimes: 0,
  agents_second_temps: ['marcus'],
  credits_par_uc: 65,
  credits_repli_par_uc: 32,
  reserve_juge_second_temps: 1322,
  executions_mesurees: [182, 185, 196, 198, 199],
  texte_version: 'gl22-v4-20261215',
  raison: '',
};

test('un 409 consentement_opus_requis rend l’estimation à afficher', () => {
  const err = parseApiError(409, {
    detail: { code: 'consentement_opus_requis', error: 'consentement_opus_requis', message: 'm', estimation },
  });
  assert.deepEqual(readOpusConsentRequest(err), { motif: 'requis', estimation });
});

test('un 409 montant périmé rend la nouvelle estimation', () => {
  const err = parseApiError(409, {
    detail: { code: 'consentement_opus_montant_perime', error: 'consentement_opus_montant_perime', message: 'm', estimation },
  });
  assert.deepEqual(readOpusConsentRequest(err), { motif: 'montant_perime', estimation });
});

test('contrôle négatif : un autre refus n’est pas un consentement à demander', () => {
  assert.equal(readOpusConsentRequest(parseApiError(409, { detail: 'conflit' })), null);
  assert.equal(readOpusConsentRequest(parseApiError(403, { detail: { error: 'feature_not_available' } })), null);
  assert.equal(readOpusConsentRequest(new Error('x')), null);
});

test('accepter envoie le montant affiché, refuser n’en envoie aucun ; les deux envoient la version du texte', () => {
  const team = { ...estimation, credits_estimes: 1403 };
  assert.deepEqual(buildStartBody(4, ['pm', 'architect'], { decision: 'accepte', estimation: team }), {
    project_id: 4,
    selected_agents: ['pm', 'architect'],
    consentement_opus: 'accepte',
    credits_opus_acceptes: 1403,
    texte_version_opus: OPUS_CONSENT_TEXT_VERSION,
  });
  // Pro : le premier temps vaut 0, l'accord de principe envoie 0 (le serveur l'exige égal).
  assert.equal(buildStartBody(4, ['pm'], { decision: 'accepte', estimation }).credits_opus_acceptes, 0);
  assert.deepEqual(buildStartBody(4, ['pm'], { decision: 'refuse', estimation }), {
    project_id: 4,
    selected_agents: ['pm'],
    consentement_opus: 'refuse',
    texte_version_opus: OPUS_CONSENT_TEXT_VERSION,
  });
  assert.deepEqual(buildStartBody(4, ['pm']), { project_id: 4, selected_agents: ['pm'] });
});

test('le repli annoncé sur l’exécution est lu depuis `degraded`, et seulement lui', async () => {
  const { readOpusFallbackNotices } = await import('../src/lib/opusConsent.ts');
  const progress = {
    degraded: [
      { motif: 'rag_unavailable', detail: 'RAG', at: 't0' },
      { motif: 'opus_repli_sonnet', detail: 'Opus refusé : Marcus est servi par claude-sonnet-5.', at: 't1' },
    ],
  };
  assert.deepEqual(readOpusFallbackNotices(progress), [
    'Opus refusé : Marcus est servi par claude-sonnet-5.',
  ]);
  assert.deepEqual(readOpusFallbackNotices({ degraded: [] }), []);
  assert.deepEqual(readOpusFallbackNotices(null), []);
});

test('reprise R4 : l’avis de repli renvoyé par un chat est ajouté à la réponse affichée', async () => {
  const { withFallbackNotice } = await import('../src/lib/opusConsent.ts');
  const avis = 'claude-opus-5 non servi (aucune exécution) : pm est servi par claude-sonnet-5.';
  assert.equal(withFallbackNotice('Bonjour.', { avis_repli: avis }), `Bonjour.\n\n— ${avis}`);
  assert.equal(withFallbackNotice('Bonjour.', { avis_repli: null }), 'Bonjour.');
  assert.equal(withFallbackNotice('Bonjour.', null), 'Bonjour.');
});

// Consentement en deux temps (décision de Sam du 15/12/2026, 8 h 19).
const team = { ...estimation, agents_opus: ['sophie', 'olivia', 'emma', 'marcus'],
  agents_premier_temps: ['sophie', 'olivia'], parts_agents: { sophie: 128, olivia: 1275 },
  credits_agents_estimes: 1403, credits_estimes: 1403, credits_repli_estimes: 702,
  agents_second_temps: ['emma', 'marcus'], credits_par_uc: 99, credits_repli_par_uc: 50 };

test('Team : premier temps pour Sophie et Olivia, la suite annoncée par cas d’usage', () => {
  const fr = opusConsentText(team, 'fr');
  assert.match(fr.title, /Opus/);
  assert.match(fr.body, /Sophie, Olivia, Emma et Marcus/);
  assert.match(fr.body, /deux temps/);
  assert.match(fr.body, /Maintenant : Sophie et Olivia, 1\s403 crédits au plus \(Sophie 128, Olivia 1\s275\)/);
  assert.match(fr.body, /quand Olivia aura rédigé les cas d’usage/);
  assert.match(fr.body, /le montant pour Emma et Marcus — environ 99 crédits par cas d’usage —/);
  assert.match(fr.body, /1\s322 crédits réservés à la relecture du SDS par le juge de qualité/);
  assert.match(fr.body, /sans réponse, ils passeront sur Sonnet/);
  assert.match(fr.body, /cette exécution/);
  assert.match(fr.accept, /1\s403 crédits au plus maintenant/);
  assert.match(fr.refuse, /Sophie, Olivia, Emma et Marcus utiliseront Sonnet/);
  assert.match(fr.refuseNote, /702 crédits au plus pour Sophie et Olivia, puis environ 50 crédits par cas d’usage/);
  const en = opusConsentText(team, 'en');
  assert.match(en.body, /Sophie, Olivia, Emma and Marcus/);
  assert.match(en.body, /two steps/);
  assert.match(en.body, /about 99 credits per use case/);
  assert.match(en.accept, /1,403 credits now/);
});

test('Pro : premier temps à 0, le client accepte le principe ; Marcus seul est nommé', () => {
  const fr = opusConsentText(estimation, 'fr');
  assert.match(fr.body, /Marcus peut être servi par Opus/);
  // Olivia n'est nommée que comme autrice des cas d'usage (sur Sonnet en Pro), jamais servie par Opus.
  assert.doesNotMatch(fr.body, /Sophie|Emma|Olivia(?! aura rédigé)/);
  assert.match(fr.body, /vous acceptez maintenant le principe/);
  assert.match(fr.body, /Marcus — environ 65 crédits par cas d’usage —/);
  assert.match(fr.accept, /Accepter le principe/);
  assert.doesNotMatch(fr.accept, /\b0 crédit/);
  assert.match(fr.refuse, /Marcus utilisera Sonnet/);
  assert.match(fr.refuseNote, /environ 32 crédits par cas d’usage/);
  assert.match(opusConsentText(estimation, 'en').accept, /Accept in principle/);
});

test('contrôle négatif : sans réserve du juge (porte coupée), aucune mention du juge ; pas de valeur vide', () => {
  const sansJuge = { ...team, reserve_juge_second_temps: 0 };
  assert.doesNotMatch(opusConsentText(sansJuge, 'fr').body, /juge/);
  assert.doesNotMatch(opusConsentText(sansJuge, 'en').body, /judge/);
  for (const e of [team, estimation]) {
    for (const lang of ['fr', 'en'] as const) {
      const t = opusConsentText(e, lang);
      assert.doesNotMatch(Object.values(t).join(' '), /undefined|NaN|appels au plus|calls/);
    }
  }
});

test('la version du texte a changé avec lui (v4 du 15/12, deux temps)', () => {
  assert.equal(OPUS_CONSENT_TEXT_VERSION, 'gl22-v4-20261215');
});
