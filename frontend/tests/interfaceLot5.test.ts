/** Lot 5 (23/12/2026) : S9 (notice par modèle), S14 (Word). `node --test tests/interfaceLot5.test.ts` */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { NOTICES_MODELES, noticeModele } from '../src/lib/noticesModeles.ts';
import { TEXTES_WORD, cheminWord, nomWord } from '../src/lib/versionWord.ts';

test('S9 : la notice d’Opus 5.6 existe dans les deux langues et dit la durée, la fin et la réserve', () => {
  const fr = noticeModele('claude-opus-5-6', 'fr') ?? '';
  const en = noticeModele('claude-opus-5-6', 'en') ?? '';
  assert.match(fr, /au moins 30 jours.*efface.*sauf.*peut évoluer/);
  assert.match(en, /at least 30 days.*deletes.*except.*may change/);
  for (const n of Object.values(NOTICES_MODELES)) assert.ok(n.version && n.fr && n.en);
});

test('S9 : aucune notice pour un modèle non concerné, inconnu ou absent', () => {
  for (const m of ['claude-sonnet-5-6', 'claude-opus-5-5', 'autre', '', null, undefined]) assert.equal(noticeModele(m, 'fr'), null);
});

test('S14 : le Word, pas le PDF', () => {
  assert.equal(cheminWord(203), '/api/pm-orchestrator/execute/203/sds-editable');
  assert.equal(nomWord(203), 'SDS_203_editable.docx');
  for (const t of Object.values(TEXTES_WORD)) assert.ok(t.fr && t.en && t.fr !== t.en);
});
