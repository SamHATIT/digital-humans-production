/**
 * Mission plateforme Fontanel (16/12/2026, §4) — les gestes de l'atelier atteignent la révision.
 * `node --test --experimental-strip-types tests/atelierRevue.test.ts`
 *
 * Exécution 200 (dh_ui_db, lecture seule) : « I validate AD-01 » … « AD-10 » envoyés au chat de
 * Marcus (project_conversations 147 à 175) ; la porte approuvée à 14:17:21 n'en portait aucun.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  TEXTES_ATELIER, corpsGeste, decisionsSansGeste, etatsRevue, modeAtelier, phraseRemarque,
  type AnnotationAtelier,
} from '../src/studio/logique/atelier.ts';

test('mode : seule la conception, porte ouverte, enregistre des décisions', () => {
  assert.equal(modeAtelier('conception', { architecture: true, casUsage: false }), 'decision');
  // Contrôles négatifs : hors porte (la 200 après 14:17:21) ; cas d'usage pendant la porte
  // d'architecture (mission porte des cas d'usage : « cas » n'a la main qu'à SA porte, voir
  // porteCasUsage.test.ts) ; exigences (aucun chemin de reprise).
  assert.equal(modeAtelier('conception', { architecture: false, casUsage: false }), 'remarque');
  assert.equal(modeAtelier('cas', { architecture: true, casUsage: false }), 'remarque');
  assert.equal(modeAtelier('exigences', { architecture: true, casUsage: true }), 'remarque');
});

test('états : lus dans les annotations rangées côté serveur, pas dans le chat', () => {
  const a: AnnotationAtelier[] = [
    { element_id: 'AD-01', statut: 'ok', commentaire: null },
    { element_id: 'AD-03', statut: 'ok', commentaire: 'Vérifier la licence Scheduler' },
    { element_id: 'AD-06', statut: 'a_modifier', commentaire: 'Un seul jeu de champs' },
  ];
  const e = etatsRevue(a);
  assert.equal(e.get('AD-01'), 'valide');
  assert.equal(e.get('AD-03'), 'annote');
  assert.equal(e.get('AD-06'), 'reprise');
  assert.equal(e.get('AD-02'), undefined);
  assert.equal(etatsRevue(null).size, 0);
});

test('gestes : annoter et reprendre exigent un texte ; valider n’en porte pas', () => {
  assert.deepEqual(corpsGeste('valider', 'ignoré'), { statut: 'ok', commentaire: null });
  assert.deepEqual(corpsGeste('annoter', '  Vérifier la licence  '), { statut: 'ok', commentaire: 'Vérifier la licence' });
  assert.deepEqual(corpsGeste('reprendre', 'Un seul jeu de champs'), { statut: 'a_modifier', commentaire: 'Un seul jeu de champs' });
  assert.ok('erreur' in corpsGeste('reprendre', '   '));
  assert.ok('erreur' in corpsGeste('annoter', ''));
});

test('« Valider la conception » ne touche pas aux décisions déjà marquées', () => {
  const ids = ['AD-01', 'AD-02', 'AD-03'];
  assert.deepEqual(decisionsSansGeste(ids, [{ element_id: 'AD-02', statut: 'a_modifier', commentaire: 'x' }]), ['AD-01', 'AD-03']);
});

test('textes : le mode remarque dit qu’aucune décision n’est enregistrée', () => {
  assert.match(TEXTES_ATELIER.bandeauRemarque.fr, /ne sont pas enregistrés comme décision/);
  assert.match(TEXTES_ATELIER.bandeauDecision.fr, /enregistrés pour la porte d’architecture/);
  assert.equal(TEXTES_ATELIER.salleResume.fr({ valide: 7, annote: 1, reprise: 2 }),
    'Atelier : 7 décision(s) validée(s), 1 annotée(s), 2 reprise(s) demandée(s) — elles partent avec votre décision.');
  assert.equal(phraseRemarque('UC-015-01', 'fr'), 'À propos de UC-015-01 : ');
});
