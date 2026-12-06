/**
 * Mission G / G1 — carte de demande de changement dans le fil.
 * `node --test --experimental-strip-types tests/propositionsCr.test.ts`
 *
 * Forme servie par `POST …/chat` (champ `proposition`) et par `…/chat/history`
 * (messages `format: "proposition_cr"`).
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { carteProposition, messagesDeReponseChat } from '../src/studio/logique/propositions.ts';

const P = {
  message_id: 41, statut: 'a_valider', titre: 'Champ date de relance', description: 'Ajouter un champ.',
  categorie: 'data_model', priorite: 'high', demande_client: 'Il faudrait un champ.',
  impact: { summary: 'Modèle de données touché.', affected_brs: ['BR-004'], affected_use_cases: ['UC-004-01'],
    affected_architecture_sections: ['data_model'], risk_level: 'low', estimated_effort: '0,5 j' },
  agents_a_relancer: ['architect'], agents_ignores: ['sophie'], cout_estime_usd: 2.3,
  cout_analyse: { tokens_entree: 1200, tokens_sortie: 300, cout_usd: 0.0054, modele: 'claude-sonnet-5-5' },
};

test('la carte reprend ce qui change, l’impact et les deux coûts, sans les recalculer', () => {
  const c = carteProposition(P)!;
  assert.equal(c.messageId, 41);
  assert.equal(c.titre, 'Champ date de relance');
  assert.deepEqual(c.elementsTouches, ['BR-004', 'UC-004-01', 'data_model']);
  assert.deepEqual(c.agents, ['architect']);
  assert.deepEqual(c.agentsIgnores, ['sophie']);
  assert.equal(c.coutEstimeUsd, 2.3);
  assert.equal(c.jetonsAnalyse, 1500);
  assert.equal(c.decidable, true);
});

test('une proposition décidée n’est plus décidable et dit son numéro de CR', () => {
  const c = carteProposition({ ...P, statut: 'validee', cr_number: 'CR-003' })!;
  assert.equal(c.decidable, false);
  assert.equal(c.statut, 'validee');
  assert.equal(c.crNumber, 'CR-003');
  assert.equal(carteProposition({ ...P, statut: 'refusee' })!.decidable, false);
});

test('statut inconnu ou forme incomplète : pas de carte inventée', () => {
  assert.equal(carteProposition({ ...P, statut: 'peut-etre' }), null);
  assert.equal(carteProposition({ ...P, message_id: undefined }), null);
  assert.equal(carteProposition(null), null);
});

test('la réponse du chat donne le message de l’agent, puis la carte', () => {
  const at = '2026-12-06T14:00:00Z';
  const m = messagesDeReponseChat({ response: 'Bien noté.', message_id: 40, format: 'text', proposition: P }, 'sophie', at, (t) => t);
  assert.equal(m.length, 2);
  assert.equal(m[0].contenu, 'Bien noté.');
  assert.equal(m[1].format, 'proposition_cr');
  assert.equal(m[1].id, 41);
  const sans = messagesDeReponseChat({ response: 'Phase 2.', message_id: 42 }, 'sophie', at, (t) => t);
  assert.equal(sans.length, 1);
  const indispo = messagesDeReponseChat({ response: 'Ok.', message_id: 43, proposition_indisponible: 'détection illisible' }, 'sophie', at, (t) => t);
  assert.equal(indispo.length, 2);
  assert.match(indispo[1].contenu, /détection illisible/);
});
