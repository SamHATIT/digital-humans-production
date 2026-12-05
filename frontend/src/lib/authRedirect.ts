/**
 * Mission F1 (05/12/2026) — F1.8 : distinguer « identifiants incorrects » de
 * « session expirée ».
 *
 * `apiCall` traitait tout 401 comme une session expirée : purge du jeton et
 * `window.location.href = '/login'`. Sur la route de connexion elle-même, un
 * 401 veut dire « mauvais identifiants » : la page se rechargeait sans message
 * (constat n° 3 de l'essai du 05/12). Module pur, testé par
 * `frontend/tests/authRedirect.test.ts`.
 */
import { ApiError } from './apiContracts.ts';

/** Routes où un 401 est une réponse métier (identifiants refusés), pas une session expirée. */
const ROUTES_DE_CONNEXION = ['/api/auth/login'];

function cheminSeul(endpoint: string): string {
  const i = endpoint.search(/[?#]/);
  return i === -1 ? endpoint : endpoint.slice(0, i);
}

/** Vrai si ce statut, sur cette route, doit purger la session et renvoyer vers /login. */
export function renvoieVersLogin(endpoint: string, status: number): boolean {
  if (status !== 401) return false;
  return !ROUTES_DE_CONNEXION.includes(cheminSeul(endpoint));
}

type Traduire = (en: string, fr: string) => string;

/** Message affiché sur la page de connexion pour un échec de `auth.login`. */
export function messageEchecConnexion(err: unknown, t: Traduire): string {
  if (err instanceof ApiError && err.status === 401) {
    return t('Incorrect email or password.', 'Identifiants incorrects.');
  }
  if (err instanceof Error && err.message) return err.message;
  return t('Login failed. Please check your credentials.', 'Échec de connexion. Vérifiez vos identifiants.');
}
