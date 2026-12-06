/**
 * Mission G / G6 — le client lit la famille du modèle (« Opus », « Modèle local »), servie par
 * le routeur, jamais un numéro de version ; plus de mention technique « Repli : … » dans le fil.
 * `node --test --experimental-strip-types tests/familleModeleG6.test.ts`
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import { familleEnTete, libelleFamille, lignesParActe, type EvenementActivite } from '../src/studio/logique/activite.ts';
import { carteConsentement } from '../src/studio/logique/consentement.ts';

const appel = (id: number, modele: string, famille: { fr: string; en: string } | null, mode = 'spec') =>
  ({ type: 'appel', id, agent: 'architect', agent_brut: 'marcus', mode, objet: null, modele, famille,
    jetons_entree: 1, jetons_sortie: 1, duree_s: 1, debut: '2026-12-04T16:55:00', fin: '2026-12-04T16:55:00',
    succes: true, erreur: null }) as EvenementActivite;

test('ligne d\'activité : la famille servie, sans version', () => {
  const g = lignesParActe([appel(1, 'claude-opus-5-5', { fr: 'Opus', en: 'Opus' }),
    appel(2, 'nemotron-bolt', { fr: 'Modèle local', en: 'Local model' }, 'wbs_lot_1')], [], [], 'fr');
  const details = g.flatMap((x) => x.lignes.map((l) => l.detail));
  assert.ok(details[0].includes('Opus') && !/5[.,]5/.test(details[0]), details[0]);
  assert.ok(details[1].includes('Modèle local') && !details[1].includes('nemotron'), details[1]);
});

test('famille inconnue : dite inconnue, pas devinée ni affichée en identifiant brut', () => {
  assert.equal(libelleFamille(null, 'fr'), 'modèle non répertorié');
  assert.equal(libelleFamille({ fr: 'Sonnet', en: 'Sonnet' }, 'en'), 'Sonnet');
  const g = lignesParActe([appel(1, 'gpt-17-ultra', null)], [], [], 'fr');
  assert.ok(!g[0].lignes[0].detail.includes('gpt-17'), g[0].lignes[0].detail);
});

test('en-tête : famille du dernier appel LLM', () => {
  assert.deepEqual(familleEnTete([appel(1, 'claude-opus-5-5', { fr: 'Opus', en: 'Opus' })]), { fr: 'Opus', en: 'Opus' });
  assert.equal(familleEnTete([]), null);
});

test('carte de consentement : la famille, pas l\'identifiant', () => {
  const c = carteConsentement({ consentement: { decision: 'accepte', modele: 'claude-opus-5-5', famille: { fr: 'Opus', en: 'Opus' } },
    plafond: 100, consommes: 90, reste: 10, credits_par_appel: 20, alerte: true, bascule_sonnet: false,
    supplement_propose: 10, texte_version: 'v1' });
  assert.deepEqual(c?.famille, { fr: 'Opus', en: 'Opus' });
});

test('plus de mention « Repli : la vue fixe… » ni de numéro de version calculé dans le studio', () => {
  for (const f of ['src/studio/Ecrans.tsx', 'src/studio/ui.tsx', 'src/studio/PanneauDetail.tsx', 'src/studio/CarteConsentement.tsx', 'src/pages/StudioExecutionPage.tsx']) {
    const s = readFileSync(new URL(`../${f}`, import.meta.url), 'utf8');
    assert.ok(!s.includes('vue fixe existante') && !s.includes('MentionRepli') && !s.includes('nomModele'), f);
  }
});
