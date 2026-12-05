/**
 * Mission F1 (05/12/2026) — F1.8 : un 401 sur `/api/auth/login` veut dire
 * « identifiants incorrects », pas « session expirée ».
 *
 * Constat de l'essai du 05/12 (n° 3) : `apiCall` traitait TOUT 401 comme une
 * session expirée (purge du jeton + `window.location.href = '/login'`) ; sur la
 * page de connexion, un mauvais mot de passe rechargeait `/login` sans message.
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { renvoieVersLogin, messageEchecConnexion } from '../src/lib/authRedirect.ts';
import { ApiError } from '../src/lib/apiContracts.ts';

test('un 401 sur la route de connexion ne renvoie pas vers /login', () => {
  assert.equal(renvoieVersLogin('/api/auth/login', 401), false);
  assert.equal(renvoieVersLogin('/api/auth/login?x=1', 401), false);
});

test('contrôle négatif : un 401 sur une route authentifiée renvoie vers /login', () => {
  assert.equal(renvoieVersLogin('/api/auth/me', 401), true);
  assert.equal(renvoieVersLogin('/api/projects', 401), true);
  // un chemin qui CONTIENT « login » sans être la route de connexion
  assert.equal(renvoieVersLogin('/api/admin/login-history', 401), true);
});

test('les autres statuts ne renvoient jamais vers /login', () => {
  assert.equal(renvoieVersLogin('/api/projects', 403), false);
  assert.equal(renvoieVersLogin('/api/projects', 500), false);
});

test('le message d’un 401 de connexion dit « identifiants incorrects », dans les deux langues', () => {
  const err = new ApiError('Invalid email or password', { status: 401 });
  const fr = (_en: string, frs: string) => frs;
  const en = (ens: string) => ens;
  assert.match(messageEchecConnexion(err, fr), /identifiants incorrects/i);
  assert.match(messageEchecConnexion(err, en), /incorrect email or password/i);
});

test('un autre échec garde le message du serveur (compte inactif, 429…)', () => {
  const err = new ApiError('Account is inactive', { status: 403 });
  const fr = (_en: string, frs: string) => frs;
  assert.equal(messageEchecConnexion(err, fr), 'Account is inactive');
  assert.match(messageEchecConnexion('bizarre', fr), /Échec de connexion/);
});
