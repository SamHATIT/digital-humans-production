/**
 * S7 (décision de Sam, 23/12/2026) — à la validation des exigences, le client choisit le nombre
 * maximum de cas d'usage par exigence (1, 2 ou 3 ; 2 par défaut) et voit le coût estimé de chacun.
 * Les chiffres viennent du serveur (`GET …/execute/{id}/choix-cas-usage`), jamais recalculés ici.
 */
export type NombreCas = 1 | 2 | 3;
type Lang = 'fr' | 'en';

export interface OptionCas {
  cas_par_exigence: NombreCas;
  uc_max: number;
  /** `null` : estimation indisponible. */
  credits: number | null;
}

export interface ChoixCasUsage {
  exigences: number;
  defaut: NombreCas;
  options: OptionCas[];
  indisponible: string | null;
}

/** Espaces insécables ordinaires : le même texte quel que soit le navigateur. */
const nb = (n: number, lang: Lang) => n.toLocaleString(lang === 'fr' ? 'fr-FR' : 'en-US').replace(/\u202f/g, '\u00a0');

export const TEXTES_CHOIX = {
  titre: { fr: 'Niveau de détail des cas d’usage', en: 'Level of detail of the use cases' },
  aide: {
    fr: 'Olivia rédige au plus ce nombre de cas pour chaque exigence. Plus il y en a, plus le SDS est détaillé et plus il coûte.',
    en: 'Olivia writes at most this number of cases for each requirement. More cases mean a more detailed and more expensive SDS.',
  },
  indisponible: {
    fr: 'Le coût n’a pas pu être estimé. Vous pouvez quand même choisir.',
    en: 'The cost could not be estimated. You can still choose.',
  },
} as const;

export function libelleOption(o: OptionCas, lang: Lang): string {
  const n = o.cas_par_exigence;
  return lang === 'fr'
    ? `${n} cas maximum par exigence`
    : `Up to ${n} case${n > 1 ? 's' : ''} per requirement`;
}

export function detailOption(o: OptionCas, lang: Lang): string {
  const cas = lang === 'fr' ? `jusqu’à ${nb(o.uc_max, lang)} cas` : `up to ${nb(o.uc_max, lang)} cases`;
  if (o.credits === null) return cas;
  return lang === 'fr'
    ? `${cas}, environ ${nb(o.credits, lang)} crédits jusqu’au SDS`
    : `${cas}, about ${nb(o.credits, lang)} credits to the SDS`;
}

/** Ce que l'écran coche : le choix du client, sinon le défaut du serveur. */
export function choixAffiche(choix: NombreCas | null, serveur: ChoixCasUsage | null): NombreCas | null {
  return choix ?? serveur?.defaut ?? null;
}

/** Corps de `POST …/resume` : sans choix explicite, rien n'est envoyé et le serveur trace son défaut. */
export function corpsReprise(action?: string, annotations?: unknown[], choix?: NombreCas | null): Record<string, unknown> {
  const corps: Record<string, unknown> = {};
  if (action) corps.action = action;
  if (annotations && annotations.length) corps.annotations = annotations;
  if (choix) corps.cas_par_exigence = choix;
  return corps;
}
