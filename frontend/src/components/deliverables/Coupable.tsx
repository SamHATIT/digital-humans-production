/**
 * Correctifs du lot A, D2 — identifiant coupable en fin de ligne après « _ »,
 * « . » ou « / » (noms d'API Salesforce).
 *
 * Sans point de coupure, un nom comme `AI_Response_Audit_Log__c` (police à
 * chasse fixe) fixe à lui seul la largeur minimale de sa colonne : le tableau
 * des objets de Marcus mesurait 682 px au minimum pour 506 px disponibles, et
 * ses colonnes de droite passaient hors cadre. Un segment de trois caractères
 * ou moins (`c`, `kav`, `mdt`) reste collé au précédent.
 */
import { Fragment } from 'react';

function segments(texte: string): string[] {
  const out: string[] = [];
  for (const m of texte.split(/(?<=[_./])(?=[^_./])/)) {
    if (out.length && m.length <= 3) out[out.length - 1] += m;
    else out.push(m);
  }
  return out;
}

export default function Coupable({ texte }: { texte: string }) {
  return (
    <>
      {segments(texte).map((m, i) => (
        <Fragment key={i}>
          {i > 0 && <wbr />}
          {m}
        </Fragment>
      ))}
    </>
  );
}
