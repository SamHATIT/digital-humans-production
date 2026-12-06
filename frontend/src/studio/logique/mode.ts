/**
 * Mission UI-S — quelle mise en page montrer.
 *
 * - `salle` aux portes `WAITING_BR_VALIDATION` et `WAITING_ARCHITECTURE_VALIDATION`
 *   (maquette Salle), sauf si le client l'a quittée pour revenir au fil ;
 * - `atelier` quand le client a ouvert un gros livrable (maquette Atelier) ;
 * - `fil` sinon (maquette Fil, mode par défaut).
 * Les autres portes (experts, SDS) restent dans le fil, avec le panneau de porte
 * générique : la fiche ne demande la salle qu'aux deux premières.
 */
export type Mode = 'fil' | 'atelier' | 'salle';
export type DocumentAtelier = 'cas' | 'exigences' | 'conception';
export type DocumentSalle = 'exigences' | 'architecture';

export type ChoixMode =
  | { mode: 'fil' }
  | { mode: 'atelier'; document: DocumentAtelier }
  | { mode: 'salle'; document: DocumentSalle };

const SALLES: Record<string, DocumentSalle> = {
  waiting_br_validation: 'exigences',
  waiting_architecture_validation: 'architecture',
};

export function choisirMode(e: {
  status?: string | null;
  atelier?: DocumentAtelier | null;
  salleQuittee?: boolean;
}): ChoixMode {
  const salle = SALLES[(e.status || '').toLowerCase()];
  if (salle && !e.salleQuittee) return { mode: 'salle', document: salle };
  if (e.atelier) return { mode: 'atelier', document: e.atelier };
  return { mode: 'fil' };
}
