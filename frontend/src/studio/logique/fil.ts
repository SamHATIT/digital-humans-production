/**
 * Mission UI-S — assemblage du fil : un séparateur par acte commencé, puis, à
 * leur heure, les livrables (avec l'écran de l'agent), les groupes d'activité
 * et les messages échangés avec les agents. Rien n'est inventé : un acte non
 * commencé n'a pas de séparateur ; un message sans heure va en fin de fil.
 */
import { ACTES, acteA, fenetres, instant, type CleActe, type Transition } from './actes.ts';
import type { GroupeActivite } from './activite.ts';

export interface LivrableBref { id: number; type: string; at: string | null }
export interface MessageFil {
  id?: number;
  role: 'user' | 'assistant';
  agent: string;
  contenu: string;
  at: string | null;
  format?: string;
  reponseUi?: string | null;
  reponseContexte?: unknown;
  contexte?: unknown;
  /** G1 : carte de demande de changement (`format: "proposition_cr"`). */
  /** Mission porte des cas d'usage : proposition d'Olivia sur la liste (`format: "proposition_uc"`). */
  proposition?: (import('./propositions.ts').PropositionCR & import('./revueCas.ts').PropositionUC) | null;
}

export type EntreeFil =
  | { type: 'separateur'; acte: CleActe; at: string }
  | { type: 'livrable'; acte: CleActe | null; livrableId: number; livrableType: string; at: string | null }
  | { type: 'activite'; acte: CleActe | null; groupe: GroupeActivite; at: string | null }
  | { type: 'message'; acte: CleActe | null; message: MessageFil; at: string | null };

/** Livrable montré au client : le type exact d'un acte, ou sa révision (`_revised`, `_revN`), jamais un patch. */
export function livrableMontre(type: string): CleActe | null {
  if (type.includes('_patch_')) return null;
  for (const a of ACTES) {
    if (a.livrables.some((p) => type === p || type === `${p}_revised` || new RegExp(`^${p}_rev\\d+$`).test(type))) return a.cle;
  }
  return null;
}

export function construireFil(e: {
  transitions: Transition[];
  statut: { status?: string | null; execution_state?: string | null };
  livrables: LivrableBref[];
  messages: MessageFil[];
  activite: GroupeActivite[];
}): EntreeFil[] {
  const f = fenetres(e.transitions);
  const ordreActe = (a: CleActe | null) => (a ? ACTES.findIndex((x) => x.cle === a) : 99);
  const entrees: (EntreeFil & { rang: number })[] = [];
  const t = (at: string | null) => (at ? instant(at) : Number.POSITIVE_INFINITY);

  for (const w of f) entrees.push({ type: 'separateur', acte: w.cle, at: w.debut, rang: 0 });
  for (const l of e.livrables) {
    if (!livrableMontre(l.type)) continue;
    entrees.push({ type: 'livrable', acte: acteA(l.at, f), livrableId: l.id, livrableType: l.type, at: l.at, rang: 2 });
  }
  for (const g of e.activite) entrees.push({ type: 'activite', acte: g.acte, groupe: g, at: g.debut ?? g.fin, rang: 1 });
  for (const m of e.messages) entrees.push({ type: 'message', acte: acteA(m.at, f), message: m, at: m.at, rang: 1 });

  entrees.sort((a, b) => {
    const da = ordreActe(a.acte) - ordreActe(b.acte);
    if (da) return da;
    if (a.type === 'separateur' || b.type === 'separateur') return a.type === 'separateur' ? -1 : 1;
    return t(a.at) - t(b.at) || a.rang - b.rang;
  });
  return entrees.map((x) => {
    const { rang, ...entree } = x;
    void rang;
    return entree as EntreeFil;
  });
}
