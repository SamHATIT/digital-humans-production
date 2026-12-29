/**
 * Org Salesforce à la création du projet — mission du 19/12/2026, §5 (décision de Sam,
 * 14 h 01-14 h 18 : la connexion doit pouvoir se faire avant le lancement).
 *
 * Étape « Org Salesforce (facultatif) » de `ProjectWizard`, méthode OAuth seulement (le parcours
 * client). Au lancement : projet créé, identifiants enregistrés (`PUT /projects/{id}/settings`),
 * connexion testée (`POST /projects/{id}/test-salesforce`). Si le test échoue, le SDS ne part
 * pas : le projet est conservé, l'utilisateur corrige ou choisit « Continuer sans org » (les
 * identifiants de l'essai raté sont alors effacés, `sf_oauth_effacer`).
 *
 * Le secret et la clé ne vivent que dans l'état React de l'étape : jamais dans le brouillon
 * (`brouillonWizard` n'écrit que les champs du formulaire), jamais dans un journal.
 * Module pur, testé par `frontend/tests/orgCreation.test.ts`.
 */
import { urlMyDomainManquante } from './connexionSalesforce.ts';

export type ChoixOrg = 'avec' | 'sans' | null;
type Lang = 'fr' | 'en';

export interface SaisieOrg {
  url: string;
  cle: string;
  secret: string;
}

export const SAISIE_ORG_VIDE: SaisieOrg = { url: '', cle: '', secret: '' };

export const TEXTES_ORG = {
  titre: { fr: 'Org Salesforce (facultatif)', en: 'Salesforce org (optional)' },
  lede: {
    fr: 'Connectez l’org du client pour que Marcus parte de son état réel. Sans org, le projet part d’une org neuve ; vous pourrez la connecter plus tard dans les Paramètres du projet.',
    en: 'Connect the client’s org so Marcus starts from its actual state. Without an org, the project starts from a blank org; you can connect it later in the project Settings.',
  },
  avec: { fr: 'Connecter une org (OAuth)', en: 'Connect an org (OAuth)' },
  sans: { fr: 'Continuer sans org', en: 'Continue without an org' },
  tester: { fr: 'Tester la connexion', en: 'Test the connection' },
  noteTest: {
    fr: 'Le test crée le projet pour y enregistrer la connexion ; le SDS ne démarre qu’au lancement.',
    en: 'The test creates the project to store the connection; the SDS only starts at launch.',
  },
  succesTest: { fr: 'Connexion réussie.', en: 'Connection succeeded.' },
  choixRequis: {
    fr: 'Choisissez : connecter une org, ou continuer sans org.',
    en: 'Choose: connect an org, or continue without one.',
  },
  cleRequise: { fr: 'Indiquez la clé client (Consumer Key).', en: 'Enter the Consumer Key.' },
  secretRequis: { fr: 'Indiquez le secret client (Consumer Secret).', en: 'Enter the Consumer Secret.' },
  echecTest: {
    fr: (cause: string) => `La connexion à l’org a échoué : ${cause} Le projet est créé et conservé ; le SDS n’a pas démarré. Corrigez les identifiants, ou choisissez « Continuer sans org ».`,
    en: (cause: string) => `The connection to the org failed: ${cause} The project is created and kept; the SDS has not started. Fix the credentials, or choose “Continue without an org”.`,
  },
  causeInconnue: { fr: 'Salesforce n’a pas donné de raison.', en: 'Salesforce gave no reason.' },
} as const;

/** Ce qui manque pour avancer, ou `null`. */
export function erreurSaisieOrg(choix: ChoixOrg, saisie: SaisieOrg, lang: Lang = 'fr'): string | null {
  if (choix === 'sans') return null;
  if (choix !== 'avec') return TEXTES_ORG.choixRequis[lang];
  const url = urlMyDomainManquante('oauth', saisie.url);
  if (url) return url;
  if (!saisie.cle.trim()) return TEXTES_ORG.cleRequise[lang];
  if (!saisie.secret) return TEXTES_ORG.secretRequis[lang];
  return null;
}

/** Ligne du récapitulatif avant lancement. « Connectée » seulement après un test réussi. */
export function ligneRecapOrg(choix: ChoixOrg, saisie: SaisieOrg, testee: boolean, lang: Lang = 'fr'): string {
  const url = saisie.url.trim();
  if (choix === 'avec' && url) {
    if (testee) return lang === 'fr' ? `Org connectée : ${url}` : `Connected org: ${url}`;
    return lang === 'fr' ? `Org à connecter au lancement : ${url}` : `Org to connect at launch: ${url}`;
  }
  return lang === 'fr' ? 'Sans org (projet neuf)' : 'No org (blank project)';
}

export interface DependancesOrg {
  creerProjet: () => Promise<number>;
  enregistrer: (projetId: number, corps: { sf_instance_url: string; sf_consumer_key: string; sf_consumer_secret: string }) => Promise<unknown>;
  tester: (projetId: number) => Promise<{ success?: boolean; message?: string; avertissement?: string | null } | null>;
  effacer: (projetId: number) => Promise<unknown>;
}

export interface EtatOrg {
  /** Projet déjà créé (test précédent, ou lancement refusé) : réutilisé, jamais recréé. */
  projetId: number | null;
  choix: ChoixOrg;
  saisie: SaisieOrg;
  /** Des identifiants ont été enregistrés sur ce projet par un essai précédent. */
  orgEnregistree: boolean;
}

export interface ResultatOrg {
  ok: boolean;
  projetId: number | null;
  orgEnregistree: boolean;
  testee: boolean;
  message?: string;
  /** Connexion réussie, mais l’org n’est pas faite pour la production (Developer Edition, sandbox). */
  avertissement?: string;
}

function texteErreur(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

/**
 * Crée le projet si besoin, puis enregistre et teste l'org (choix « avec »), ou efface les
 * identifiants d'un essai raté (choix « sans »). `ok: false` = ne pas lancer le SDS.
 */
export async function preparerProjetEtOrg(deps: DependancesOrg, etat: EtatOrg, lang: Lang = 'fr'): Promise<ResultatOrg> {
  let { projetId, orgEnregistree } = etat;
  const erreur = erreurSaisieOrg(etat.choix, etat.saisie, lang);
  if (erreur) return { ok: false, projetId, orgEnregistree, testee: false, message: erreur };

  try {
    if (projetId === null) projetId = await deps.creerProjet();
  } catch (e) {
    return { ok: false, projetId: null, orgEnregistree, testee: false, message: texteErreur(e) };
  }

  if (etat.choix === 'sans') {
    try {
      if (orgEnregistree) await deps.effacer(projetId);
    } catch (e) {
      return { ok: false, projetId, orgEnregistree, testee: false, message: texteErreur(e) };
    }
    return { ok: true, projetId, orgEnregistree: false, testee: false };
  }

  try {
    await deps.enregistrer(projetId, {
      sf_instance_url: etat.saisie.url.trim(),
      sf_consumer_key: etat.saisie.cle.trim(),
      sf_consumer_secret: etat.saisie.secret,
    });
    orgEnregistree = true;
    const r = await deps.tester(projetId);
    if (r?.success === true) return { ok: true, projetId, orgEnregistree, testee: true, ...(r.avertissement ? { avertissement: r.avertissement } : {}) };
    const cause = (r?.message ?? '').trim() || TEXTES_ORG.causeInconnue[lang];
    return { ok: false, projetId, orgEnregistree, testee: false, message: TEXTES_ORG.echecTest[lang](/[.!?]$/.test(cause) ? cause : `${cause}.`) };
  } catch (e) {
    return { ok: false, projetId, orgEnregistree, testee: false, message: TEXTES_ORG.echecTest[lang](`${texteErreur(e)}.`) };
  }
}

/** Champs du formulaire écrits dans le brouillon `localStorage` — liste fermée. */
const CHAMPS_BROUILLON = [
  'name', 'industry', 'salesforce_product', 'salesforce_edition', 'user_role',
  'description', 'business_goals', 'constraints', 'agreed_terms',
] as const;

/** Brouillon du wizard : seulement les champs du formulaire ; ni clé ni secret, jamais. */
export function brouillonWizard(donnees: Record<string, unknown>): string {
  const sortie: Record<string, unknown> = {};
  for (const champ of CHAMPS_BROUILLON) if (champ in donnees) sortie[champ] = donnees[champ];
  return JSON.stringify(sortie);
}
