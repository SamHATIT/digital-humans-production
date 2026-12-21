/**
 * Mission G / G1 — demande de changement proposée dans le fil (décision 1 de Sam).
 * Le serveur sert la proposition (ce qui change, impact, coût estimé, coût mesuré
 * de l'analyse) ; rien n'est recalculé ici. Aucune CR n'existe avant la validation.
 */
import type { MessageFil } from './fil.ts';

export type StatutProposition = 'a_valider' | 'validee' | 'refusee';
const STATUTS: StatutProposition[] = ['a_valider', 'validee', 'refusee'];

export interface PropositionCR {
  message_id?: number;
  statut?: string;
  titre?: string;
  description?: string;
  categorie?: string;
  priorite?: string;
  demande_client?: string;
  impact?: {
    summary?: string | null;
    affected_brs?: string[] | null;
    affected_use_cases?: string[] | null;
    affected_architecture_sections?: string[] | null;
    risk_level?: string | null;
    estimated_effort?: string | null;
  };
  agents_a_relancer?: string[];
  agents_ignores?: string[];
  cout_estime_usd?: number;
  cout_analyse?: { tokens_entree?: number; tokens_sortie?: number; cout_usd?: number | null; modele?: string | null };
  cr_number?: string | null;
}

export interface CarteProposition {
  messageId: number;
  statut: StatutProposition;
  decidable: boolean;
  titre: string;
  description: string;
  resumeImpact: string;
  risque: string | null;
  effort: string | null;
  elementsTouches: string[];
  agents: string[];
  agentsIgnores: string[];
  coutEstimeUsd: number | null;
  jetonsAnalyse: number;
  coutAnalyseUsd: number | null;
  crNumber: string | null;
}

export function carteProposition(p: PropositionCR | null | undefined): CarteProposition | null {
  if (!p || typeof p.message_id !== 'number' || !p.titre) return null;
  const statut = (p.statut ?? 'a_valider') as StatutProposition;
  if (!STATUTS.includes(statut)) return null;
  const i = p.impact ?? {};
  return {
    messageId: p.message_id,
    statut,
    decidable: statut === 'a_valider',
    titre: p.titre,
    description: p.description ?? '',
    resumeImpact: i.summary ?? '',
    risque: i.risk_level ?? null,
    effort: i.estimated_effort ?? null,
    elementsTouches: [...(i.affected_brs ?? []), ...(i.affected_use_cases ?? []), ...(i.affected_architecture_sections ?? [])],
    agents: p.agents_a_relancer ?? [],
    agentsIgnores: p.agents_ignores ?? [],
    coutEstimeUsd: typeof p.cout_estime_usd === 'number' ? p.cout_estime_usd : null,
    jetonsAnalyse: (p.cout_analyse?.tokens_entree ?? 0) + (p.cout_analyse?.tokens_sortie ?? 0),
    coutAnalyseUsd: p.cout_analyse?.cout_usd ?? null,
    crNumber: p.cr_number ?? null,
  };
}

interface ReponseChat {
  response?: string;
  content?: string;
  message_id?: number;
  format?: string;
  proposition?: (PropositionCR & { type?: string }) | null;
  proposition_indisponible?: string | null;
}

/** Messages à ajouter au fil après `POST …/chat` : la réponse de l'agent, puis la carte. */
export function messagesDeReponseChat(r: ReponseChat | null | undefined, agent: string, at: string,
  texte: (contenu: string) => string): MessageFil[] {
  const sortie: MessageFil[] = [{ role: 'assistant', agent, id: r?.message_id, format: r?.format, at,
    contenu: texte(r?.response || r?.content || '') }];
  // Mission porte des cas d'usage (20/12/2026) : pendant la revue des UC, Olivia répond par une
  // proposition sur la liste (`type: "revue_cas_usage"`), rendue par sa propre carte.
  const surLesCas = r?.proposition?.type === 'revue_cas_usage';
  if (r?.proposition && typeof r.proposition.message_id === 'number') {
    sortie.push({ role: 'assistant', agent, id: r.proposition.message_id, format: surLesCas ? 'proposition_uc' : 'proposition_cr',
      at, contenu: '', proposition: r.proposition });
  } else if (r?.proposition_indisponible) {
    const t = r.proposition_indisponible;
    sortie.push({ role: 'assistant', agent, format: 'text', at,
      contenu: /^proposition sur les cas d/.test(t) ? `${t.charAt(0).toUpperCase()}${t.slice(1)}.` : `Demande de changement : ${t}.` });
  }
  return sortie;
}
