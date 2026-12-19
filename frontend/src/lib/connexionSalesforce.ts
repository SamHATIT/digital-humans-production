/**
 * Connexion d'une org Salesforce par OAuth (modale Paramètres du projet) — mission du 19/12/2026.
 *
 * Le jeton du Client Credentials Flow se demande au My Domain de l'org
 * (`POST https://<My Domain>/services/oauth2/token`) : l'URL My Domain est obligatoire. Le serveur
 * reste seul juge de sa forme (`version_salesforce.url_d_authentification`, `url_guard`) ; ici,
 * seulement ce que le navigateur peut dire sans deviner : le champ est vide.
 */

export const LIBELLE_URL_MY_DOMAIN = 'URL My Domain de votre org (Setup → My Domain)';

export const CONSIGNE_APPLICATION_OAUTH =
  'Dans Salesforce, créez une External Client App (Setup → External Client App Manager) ou une ' +
  'Connected App. Dans ses Policies OAuth, cochez « Enable Client Credentials Flow » et désignez ' +
  'un utilisateur « Run As » : la plateforme agira avec ses droits. Copiez ensuite la Consumer ' +
  'Key et le Consumer Secret ci-dessous.';

/** Message à afficher si l'URL My Domain manque pour la méthode OAuth ; `null` sinon. */
export function urlMyDomainManquante(methode: string, url: string | null | undefined): string | null {
  if (methode !== 'oauth') return null;
  if ((url ?? '').trim()) return null;
  return 'Indiquez l’URL My Domain de votre org (Setup → My Domain), de la forme https://votre-domaine.my.salesforce.com.';
}
