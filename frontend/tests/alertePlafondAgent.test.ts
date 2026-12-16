/**
 * Mission WBS reprise (16/12/2026), §4 — l'alerte de plafond nomme l'agent qui l'atteint.
 *
 * Constat (studio, exécution 200, pause du 1er temps à 13:42:36) : la carte disait « Le prochain appel
 * de Marcus est estimé à 192 crédits » alors que l'appel en attente était celui d'Olivia (`ba`) :
 * « Marcus » était écrit en dur dans `CarteConsentement.tsx`.
 * Correctif : pendant une pause, le prénom vient de `pause.agent` (agent_type → prénom) ; hors
 * pause, aucun agent n'attend : la carte dit « le prochain appel Opus », sans nom inventé.
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { carteConsentement, texteAlertePlafond } from '../src/studio/logique/consentement.ts';

const base = { consentement: { decision: 'accepte', modele: 'claude-opus-5-5' }, plafond: 1403, consommes: 1234,
  reste: 169, credits_par_appel: 140, alerte: true, bascule_sonnet: false, supplement_propose: 400,
  texte_version: 'uis-s7-v1-20261205' };
const pause = (agent: string | null) => ({ etat: 'en_attente' as const, depuis: 't0', echeance: null, relance_le: null,
  agent, estimation_appel: 192, plafond: 1403, consommes: 1234, manque: 23 });

test('200 : la pause d’Olivia nomme Olivia, pas Marcus', () => {
  const c = carteConsentement({ ...base, pause: pause('ba') })!;
  assert.equal(c.agent, 'Olivia');
  const fr = texteAlertePlafond(c, 'fr');
  assert.match(fr, /Le prochain appel d’Olivia est estimé à 192 crédits/);
  assert.doesNotMatch(fr, /Marcus/);
  assert.match(texteAlertePlafond(c, 'en'), /The next Olivia call is estimated at 192 credits/);
});

test('les autres agents du SDS sont nommés par leur prénom', () => {
  for (const [agent, prenom] of [['pm', 'Sophie'], ['research_analyst', 'Emma'], ['architect', 'Marcus']]) {
    assert.equal(carteConsentement({ ...base, pause: pause(agent) })!.agent, prenom);
  }
  assert.match(texteAlertePlafond(carteConsentement({ ...base, pause: pause('architect') })!, 'fr'),
    /Le prochain appel de Marcus/);
});

test('contrôle négatif : sans pause, aucun agent n’est inventé', () => {
  const c = carteConsentement({ ...base, pause: null })!;
  assert.equal(c.agent, null);
  const fr = texteAlertePlafond(c, 'fr');
  assert.match(fr, /Le prochain appel Opus est estimé à 140 crédits/);
  assert.doesNotMatch(fr, /Marcus|Olivia/);
  assert.match(texteAlertePlafond(c, 'en'), /The next Opus call is estimated at 140 credits/);
});
