/**
 * Mission parcours org / mention IA (19/12/2026), §1 — charte du 27/11, §2 :
 * sous la zone de saisie, une ligne sobre, sans excuse :
 *   FR « Sophie est une IA et peut se tromper. »
 *   EN « Sophie is AI and can make mistakes. »
 * Le prénom est celui de l'agent à qui l'on écrit. Sans destinataire unique
 * (plusieurs @, fil général), une formulation collective.
 *
 *   node --experimental-strip-types --test frontend/tests/mentionErreurIA.test.ts
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { aiMistakeNotice, AI_MISTAKE_NOTICE_GROUP } from '../src/lib/aiDisclosure.ts';
import { agentsMentionnes, destinataireUnique } from '../src/studio/logique/mentions.ts';

test('texte exact de la charte, en français et en anglais', () => {
  assert.equal(aiMistakeNotice('Sophie', 'fr'), 'Sophie est une IA et peut se tromper.');
  assert.equal(aiMistakeNotice('Sophie', 'en'), 'Sophie is AI and can make mistakes.');
  assert.equal(aiMistakeNotice('Marcus', 'fr'), 'Marcus est une IA et peut se tromper.');
});

test('sans prénom : formulation collective, jamais une chaîne vide', () => {
  for (const vide of [null, undefined, '', '   ']) {
    assert.equal(aiMistakeNotice(vide, 'fr'), AI_MISTAKE_NOTICE_GROUP.fr);
    assert.equal(aiMistakeNotice(vide, 'en'), AI_MISTAKE_NOTICE_GROUP.en);
  }
  assert.equal(AI_MISTAKE_NOTICE_GROUP.fr, 'Les agents de Digital·Humans sont des IA et peuvent se tromper.');
  assert.equal(AI_MISTAKE_NOTICE_GROUP.en, 'Digital·Humans agents are AI and can make mistakes.');
});

test('langue inconnue : français (règle 6, la mention ne disparaît pas)', () => {
  assert.equal(aiMistakeNotice('Zara', 'de'), 'Zara est une IA et peut se tromper.');
  assert.equal(aiMistakeNotice('Zara', undefined), 'Zara est une IA et peut se tromper.');
});

test('agents mentionnés : distincts, dans l’ordre, inconnus et emails ignorés', () => {
  assert.deepEqual(agentsMentionnes('Bonjour'), []);
  assert.deepEqual(agentsMentionnes('@Marcus revois AD-03'), ['architect']);
  assert.deepEqual(agentsMentionnes('@Marcus et @olivia, puis @Marcus'), ['architect', 'ba']);
  assert.deepEqual(agentsMentionnes('écrire à x@sophie.fr et @Inconnu'), []);
});

test('destinataire unique : la mention, sinon l’agent par défaut', () => {
  assert.equal(destinataireUnique('@Marcus revois AD-03', 'pm'), 'architect');
  assert.equal(destinataireUnique('Bonjour', 'ba'), 'ba');
  assert.equal(destinataireUnique('', null), 'pm');
});

test('plusieurs agents mentionnés : aucun destinataire unique', () => {
  assert.equal(destinataireUnique('@Marcus et @Olivia, regardez UC-012', 'pm'), null);
  // contrôle négatif : la même mention répétée reste un destinataire unique
  assert.equal(destinataireUnique('@Marcus ... @marcus', 'pm'), 'architect');
});
