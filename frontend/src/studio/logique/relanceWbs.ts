/**
 * Relancer un SDS terminé à partir du WBS (demande de Sam du 23/12/2026, exécution 204).
 *
 * Proposé sur un SDS terminé seulement (`execution_state` = `sds_complete`) : ni pendant une
 * phase, ni à une porte, ni après le lancement d'un BUILD. Le serveur (`/relancer-wbs`) refait
 * le contrôle et dit la raison d'un refus ; l'écran ne la devine pas.
 */
export const ETAT_RELANCE_WBS = 'sds_complete';

export function relanceWbsProposee(statut: { execution_state?: string | null } | null | undefined): boolean {
  return (statut?.execution_state || '').toLowerCase() === ETAT_RELANCE_WBS;
}

export const TEXTES_RELANCE_WBS = {
  invite: {
    en: 'The SDS is complete. You can rerun it from the WBS: the validated design, coverage and gaps are kept; Marcus’s WBS, the experts and the SDS writing are redone (Sonnet credits).',
    fr: 'Le SDS est terminé. Vous pouvez le relancer à partir du WBS : la conception validée, la couverture et les écarts sont conservés ; le WBS de Marcus, les experts et l’écriture du SDS sont refaits (crédits Sonnet).',
  },
  bouton: { en: 'Rerun from the WBS', fr: 'Relancer à partir du WBS' },
  confirmer: { en: 'Confirm the rerun', fr: 'Confirmer la relance' },
  annuler: { en: 'Cancel', fr: 'Annuler' },
  avertissement: {
    en: 'The current WBS, expert deliverables and SDS will be replaced by new versions.',
    fr: 'Le WBS, les livrables des experts et le SDS actuels seront remplacés par de nouvelles versions.',
  },
} as const;
