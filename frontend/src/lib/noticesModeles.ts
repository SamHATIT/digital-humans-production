/**
 * S9 (décision de Sam, 23/12/2026) — ce que le client doit savoir d'un modèle quand on lui dit lequel sera
 * utilisé. Rattaché à l'identifiant du modèle : si la règle du fournisseur change, ou avec le modèle
 * suivant, seul ce fichier change, pas les écrans.
 *
 * Source, lue le 23/12/2026 : support.claude.com, « Covered Models » et « Data retention practices for
 * Covered Models ». Opus 5.6 : échanges gardés au moins 30 jours, puis effacés sauf enquête de sécurité ou
 * obligation légale. Opus 5.5 et Sonnet ne sont pas concernés.
 */
export interface NoticeModele { version: string; fr: string; en: string }

export const NOTICES_MODELES: Record<string, NoticeModele> = {
  'claude-opus-5-6': {
    version: 'opus-5-6-retention-20261223',
    fr: 'Avec Opus 5.6, le fournisseur du modèle conserve vos échanges au moins 30 jours pour des contrôles de sécurité, puis les efface, sauf enquête de sécurité ou obligation légale. Cette règle vient du fournisseur et peut évoluer. Avec Sonnet, elle ne s’applique pas.',
    en: 'With Opus 5.6, the model provider keeps your exchanges for at least 30 days for safety checks, then deletes them, except for a safety investigation or a legal obligation. This rule is set by the provider and may change. It does not apply to Sonnet.',
  },
};

/** Case à cocher sous la notice (accord de Sam du 24/12/2026 : il avait accepté sans voir le texte). */
export const COMPRIS_NOTICE = {
  fr: 'J’ai compris que mes échanges sont conservés au moins 30 jours.',
  en: 'I understand that my exchanges are kept for at least 30 days.',
};

/** L'accord Opus est-il possible ? Un modèle sans notice ne demande rien ; avec notice, il faut avoir coché. */
export function accordPossible(modele: string | null | undefined, compris: boolean): boolean {
  return !(modele && NOTICES_MODELES[modele]) || compris;
}

export function noticeModele(modele: string | null | undefined, lang: 'fr' | 'en'): string | null {
  return (modele && NOTICES_MODELES[modele]?.[lang]) || null;
}
