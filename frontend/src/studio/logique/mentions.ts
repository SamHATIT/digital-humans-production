/**
 * Mission UI-S, S3 — mention @ de n'importe lequel des onze agents.
 * `@Prénom` n'importe où dans le message, sans casse ni accents. Une mention
 * inconnue est signalée (`inconnue`), jamais redirigée en silence vers un autre
 * agent. Une adresse email (`x@y`) n'est pas une mention.
 */
import { STUDIO_ENSEMBLE, type StudioAgent } from '../../lib/agents.ts';

const plat = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

const PAR_PRENOM = new Map(STUDIO_ENSEMBLE.map((a) => [plat(a.name.fr), a.id]));

const MOTIF = /(^|[\s(«"'])@([\p{L}][\p{L}\p{N}_-]*)/u;

export function analyserMention(texte: string): { agent: string | null; texte: string; inconnue: string | null } {
  const m = MOTIF.exec(texte);
  if (!m) return { agent: null, texte, inconnue: null };
  const id = PAR_PRENOM.get(plat(m[2]));
  if (!id) return { agent: null, texte, inconnue: m[2] };
  const debut = m.index + m[1].length;
  const reste = (texte.slice(0, debut) + texte.slice(debut + 1 + m[2].length)).replace(/\s{2,}/g, ' ').trim();
  return { agent: id, texte: reste, inconnue: null };
}

export function suggestionsMention(prefixe: string): StudioAgent[] {
  const p = plat(prefixe);
  return STUDIO_ENSEMBLE.filter((a) => plat(a.name.fr).startsWith(p));
}

/** Agent qui recevra le message : la mention, sinon l'agent en cours, sinon Sophie. */
export function destinataire(texte: string, agentEnCours: string | null): string {
  return analyserMention(texte).agent ?? agentEnCours ?? 'pm';
}

/** Agents connus mentionnés par `@Prénom`, distincts, dans l'ordre d'apparition. */
export function agentsMentionnes(texte: string): string[] {
  const motif = new RegExp(MOTIF.source, 'gu');
  const ids: string[] = [];
  for (const m of texte.matchAll(motif)) {
    const id = PAR_PRENOM.get(plat(m[2]));
    if (id && !ids.includes(id)) ids.push(id);
  }
  return ids;
}

/**
 * Agent unique à qui l'on écrit, pour la mention « <Prénom> est une IA… » :
 * `null` si plusieurs agents distincts sont mentionnés (le message ne part
 * qu'au premier, mais l'utilisateur s'adresse à plusieurs).
 */
export function destinataireUnique(texte: string, agentParDefaut: string | null): string | null {
  return agentsMentionnes(texte).length > 1 ? null : destinataire(texte, agentParDefaut);
}
