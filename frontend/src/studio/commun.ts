/**
 * Mission UI-S — constantes, contexte et fonctions partagés par les composants
 * de l'écran de conversation (séparés des composants pour le rafraîchissement
 * à chaud de Vite).
 */
import { createContext, useContext, useEffect, useState } from 'react';
import { api } from '../services/api';
import { getAgentById, type AgentAccent } from '../lib/agents';
import { lireUcs, type UcLu, type UseCaseItem } from '../components/vues/modele';
import { instant } from './logique/actes';

/** Fond et texte de l'avatar par couleur d'acte (maquettes : #1B1F2E/#AEB8E0, #2A2030/#D9B8D3…). */
export const TEINTE: Record<AgentAccent | 'brass', { fond: string; texte: string; bord: string }> = {
  indigo: { fond: 'bg-[#1B1F2E]', texte: 'text-[#AEB8E0]', bord: 'border-[#6E7DB8]' },
  plum: { fond: 'bg-[#2A2030]', texte: 'text-[#D9B8D3]', bord: 'border-[#9B6E94]' },
  terra: { fond: 'bg-[#2E1F18]', texte: 'text-[#E3B49B]', bord: 'border-[#C57F5C]' },
  sage: { fond: 'bg-[#18231A]', texte: 'text-[#A9C3A3]', bord: 'border-[#7A9474]' },
  ochre: { fond: 'bg-[#2B2419]', texte: 'text-[#D9B98A]', bord: 'border-[#B88B3F]' },
  brass: { fond: 'bg-[#2B2419]', texte: 'text-brass', bord: 'border-brass' },
};

export function teinte(agentId: string | null | undefined) {
  return TEINTE[getAgentById(agentId)?.accent ?? 'brass'];
}

export function heure(at: string | null | undefined, lang: 'fr' | 'en'): string {
  if (!at) return '';
  const d = new Date(instant(at));
  return d.toLocaleTimeString(lang === 'fr' ? 'fr-FR' : 'en-GB', { hour: '2-digit', minute: '2-digit' });
}

const PREFIXE_AGENT: [string, string][] = [
  ['research_analyst_', 'research_analyst'], ['architect_', 'architect'], ['pm_', 'pm'], ['ba_', 'ba'],
  ['qa_', 'qa'], ['devops_', 'devops'], ['data_', 'data'], ['trainer_', 'trainer'],
];
export function agentDuLivrable(type: string): string | null {
  return PREFIXE_AGENT.find(([p]) => type.startsWith(p))?.[1] ?? null;
}

const CATEGORIES: Record<string, [string, string]> = {
  AUTOMATION: ['Automation', 'Automatisation'],
  DATA_MODEL: ['Data model', 'Modèle de données'],
  SECURITY: ['Security', 'Sécurité'],
  INTEGRATION: ['Integration', 'Intégration'],
  UI_UX: ['Interface', 'Interface'],
  REPORTING: ['Reporting', 'Reporting'],
};
export function libelleCategorie(c: string, lang: 'fr' | 'en') {
  const l = CATEGORIES[c.toUpperCase()];
  return l ? l[lang === 'fr' ? 1 : 0] : c;
}

const ucsCache = new Map<number, Promise<UcLu[]>>();
/** Mission porte des cas d'usage : après une fusion, la liste lue doit être relue (nouveau cas). */
export function oublierUcs(executionId: number) { ucsCache.delete(executionId); }
export function useUcs(executionId: number, actif = true) {
  const [ucs, setUcs] = useState<UcLu[] | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  useEffect(() => {
    if (!actif) return;
    let p = ucsCache.get(executionId);
    if (!p) {
      p = api.get(`/api/deliverables/executions/${executionId}/use-cases`)
        .then((r: { use_cases?: UseCaseItem[] }) => lireUcs(r?.use_cases || []));
      p.catch(() => ucsCache.delete(executionId));
      ucsCache.set(executionId, p);
    }
    let annule = false;
    p.then((u) => { if (!annule) setUcs(u); })
      .catch((e: unknown) => { if (!annule) setErreur(e instanceof Error ? e.message : String(e)); });
    return () => { annule = true; };
  }, [executionId, actif]);
  return { ucs, erreur };
}

// ---------------------------------------------------------------- contexte

export type Detail =
  | { type: 'uc'; id: string }
  | { type: 'br'; id: string }
  | { type: 'ecart'; id: string; source: 'emma' }
  | { type: 'decision'; id: string }
  | { type: 'livrable'; id: number; livrableType: string };

export interface ContexteStudio {
  executionId: number;
  projectId: number | null;
  agentEnCours: string | null;
  /** Envoie un message à un agent ; la réponse arrive dans le fil. */
  envoyer: (texte: string, agent: string, options?: { livrableId?: number }) => Promise<void>;
  /** Pré-remplit la zone de saisie (ex. « @Marcus à propos de AD-01 : »). */
  preparer: (texte: string) => void;
  ouvrirDetail: (d: Detail) => void;
  ouvrirAtelier: (doc: 'cas' | 'exigences' | 'conception') => void;
  envoiEnCours: boolean;
  /** Mission porte des cas d'usage : statut de l'exécution (la revue se relit quand il change) et
   *  relecture de la page après la décision de la porte. Optionnels (harnais, anciennes vues). */
  statut?: string;
  /** Essai 205 : état fin de l'exécution (`sds_phase5_running`…), pour savoir si le Word existe. */
  etat?: string | null;
  rafraichir?: () => void;
}

export const StudioContext = createContext<ContexteStudio | null>(null);
export function useStudioCtx(): ContexteStudio {
  const c = useContext(StudioContext);
  if (!c) throw new Error('StudioContext absent');
  return c;
}
