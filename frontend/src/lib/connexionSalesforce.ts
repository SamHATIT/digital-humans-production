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

/**
 * Mission parcours org (19/12/2026), §3. Le serveur ne renvoie jamais le secret client ; il dit
 * seulement s'il est enregistré (`sf_consumer_secret_saved`). Le test de connexion lit le secret
 * enregistré : un champ vide le conserve (`PUT /settings` garde le secret courant).
 */
export function secretEnregistreAide(enregistre: boolean): string | null {
  return enregistre
    ? 'Un secret est enregistré (il n’est jamais affiché). Ne le ressaisissez que pour le changer : « Test Connection » utilise le secret enregistré si ce champ est vide.'
    : null;
}

export type MethodeSalesforce = 'sfdx' | 'oauth';

/** Méthode affichée à l'ouverture : celle des identifiants enregistrés ; SFDX par défaut. */
export function methodeInitiale(enregistree: string | null | undefined): MethodeSalesforce {
  return enregistree === 'oauth' ? 'oauth' : 'sfdx';
}
