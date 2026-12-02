/**
 * UI adaptative, correctifs du lot A — D1 : compteurs de la page des exigences.
 *
 * Le défaut : en mode revue, le haut de page affichait le statut serveur des BR
 * (« 0 validated · 0 modified · 29 pending ») pendant que la ligne d'aide
 * comptait la revue élément par élément (« 1 OK · 1 to change ») : deux
 * notions, mêmes mots. Et une BR supprimée après avoir été annotée restait
 * comptée, et son annotation partait à l'envoi.
 *
 * Le contrat : la revue se compte sur les BR présentes (non supprimées) ;
 * « sans avis » = BR présentes − OK − à modifier ; une annotation dont la BR
 * n'est plus présente ne compte pas et n'est pas envoyée.
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  annotationsAEnvoyer,
  compterRevue,
  restreindre,
  type Annotation,
} from '../src/components/deliverables/reviewState.ts';

const br = (id: string, statut: Annotation['statut'], commentaire: string | null = null): Annotation => ({
  element_id: id, type_livrable: 'business_requirement', statut, commentaire,
});

const revue = {
  annotations: {
    'BR-001': br('BR-001', 'a_modifier', 'Traiter aussi facturation@'),
    'BR-002': br('BR-002', 'ok'),
  },
};

test('mode revue : N OK, N à modifier, N sans avis sur les BR présentes', () => {
  const presentes = ['BR-001', 'BR-002', 'BR-003', 'BR-004'];
  assert.deepEqual(compterRevue(revue, presentes), { ok: 1, aModifier: 1, sansAvis: 2 });
});

test('une BR annotée puis supprimée ne compte plus', () => {
  const presentes = ['BR-002', 'BR-003', 'BR-004'];
  assert.deepEqual(compterRevue(revue, presentes), { ok: 1, aModifier: 0, sansAvis: 2 });
});

test("l'annotation d'une BR supprimée n'est pas envoyée", () => {
  const { annotations } = annotationsAEnvoyer(restreindre(revue, ['BR-002', 'BR-003']));
  assert.deepEqual(annotations.map((a) => a.element_id), ['BR-002']);
});

test("un « à modifier » sans commentaire sur une BR supprimée ne bloque plus l'envoi", () => {
  const incomplet = { annotations: { 'BR-009': br('BR-009', 'a_modifier', '') } };
  assert.deepEqual(annotationsAEnvoyer(restreindre(incomplet, ['BR-001'])).incompletes, []);
  // Contrôle négatif : présente, elle bloque toujours.
  assert.deepEqual(annotationsAEnvoyer(restreindre(incomplet, ['BR-009'])).incompletes, ['BR-009']);
});

test('contrôle négatif : toutes les BR présentes annotées → 0 sans avis, jamais négatif', () => {
  assert.deepEqual(compterRevue(revue, ['BR-001', 'BR-002']), { ok: 1, aModifier: 1, sansAvis: 0 });
  assert.deepEqual(compterRevue(revue, []), { ok: 0, aModifier: 0, sansAvis: 0 });
});
