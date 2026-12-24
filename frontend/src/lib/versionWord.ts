/** S14 — version Word du SDS : adresse, avertissement et échec, partagés par la fiche projet et le studio. */
type Lang = 'fr' | 'en';

export const cheminWord = (executionId: number) => `/api/pm-orchestrator/execute/${executionId}/sds-editable`;
export const nomWord = (executionId: number) => `SDS_${executionId}_editable.docx`;

/** Essai 205 : pendant l'écriture du SDS, le Word n'existe pas encore ; un clic répondait « pas disponible ». */
export function wordEnPreparation(statut: { execution_state?: string | null } | null | undefined): boolean {
  return /^sds_phase\d+_/.test((statut?.execution_state || '').toLowerCase());
}

export const TEXTES_WORD = {
  preparation: { fr: 'Le fichier Word est en cours de préparation : il sera prêt à la fin du SDS.', en: 'The Word file is being prepared: it will be ready when the SDS is finished.' },
  bouton: { fr: 'Word modifiable', en: 'Editable Word' },
  avertissement: {
    fr: 'Version éditable (Word), générée automatiquement à partir de la version en ligne.\n\nLa conversion ne reproduit pas fidèlement la mise en page : tableaux, page de garde, sommaire et numérotation peuvent contenir des erreurs de mise en forme à vérifier.\n\nLe document de référence est le PDF.',
    en: 'Editable version (Word), generated automatically from the online version.\n\nThe conversion does not faithfully reproduce the layout: tables, cover page, table of contents and numbering may contain formatting errors that you should check.\n\nThe reference document is the PDF.',
  },
  note: {
    fr: 'Le Word est une conversion automatique : sa mise en page est à vérifier.',
    en: 'The Word file is an automatic conversion: check its layout.',
  },
  echec: {
    fr: 'La version Word n’est pas disponible pour ce SDS.',
    en: 'The Word version is not available for this SDS.',
  },
} as const satisfies Record<string, Record<Lang, string>>;
