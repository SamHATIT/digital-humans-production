/**
 * Mission UI-S, S2 — lignes d'activité repliables, tirées d'événements réels.
 *
 * Source : `/api/studio/executions/{id}/activite` (appels journalisés dans
 * `llm_interactions`, livrables, transitions, progression en cours). Une ligne =
 * un événement enregistré ; le texte est le libellé du mode d'appel (table
 * ci-dessous, mesurée sur l'exécution 196), un mode inconnu est rendu tel quel.
 * Les tours de chat (`chat_*`) ne sont pas de l'activité : ce sont les messages
 * du fil. Les recherches RAG ne sont pas journalisées : aucune ligne n'en parle.
 */
import { acteA, fenetres, formatDuree, instant, type CleActe, type Transition } from './actes.ts';

export type EvenementActivite =
  | {
    type: 'appel'; id?: number; agent: string | null; agent_brut: string; mode: string | null; objet: string | null;
    modele: string | null;
    /** G6 : famille servie par le routeur (llm_routing.yaml) ; null = modèle non déclaré. */
    famille?: Famille | null;
    jetons_entree: number | null; jetons_sortie: number | null; duree_s: number | null;
    debut: string | null; fin: string | null; succes: boolean | null; erreur: string | null;
  }
  | { type: 'livrable'; agent: string | null; livrable: string; at: string | null; id: number }
  | { type: 'etat'; at: string | null; de: string | null; vers: string | null };

export interface EnCours { agent: string | null; message: string | null; progression: number | null; depuis: string | null }

export interface Activite {
  execution_id: number;
  evenements: EvenementActivite[];
  en_cours: EnCours[];
  sources: string[];
  non_observable: string[];
}

export type Signe = 'fait' | 'en_cours' | 'echec';

export interface LigneActivite { signe: Signe; texte: string; detail: string | null; at: string | null }

export interface GroupeActivite {
  acte: CleActe | null;
  agent: string | null;
  agentBrut: string | null;
  lignes: LigneActivite[];
  debut: string | null;
  fin: string | null;
}

const MODES: Record<string, [string, string]> = {
  extract_br: ['Extracts the requirements from the brief', 'Extrait les exigences du brief'],
  generate_uc: ['Writes use cases', 'Rédige des cas d’usage'],
  analyze: ['Digests the use cases', 'Synthétise les cas d’usage'],
  design: ['Designs the architecture', 'Conçoit l’architecture'],
  as_is: ['Reads the existing org', 'Lit l’org existante'],
  fix_instructions: ['Checks coverage, writes the fixes', 'Vérifie la couverture et rédige les corrections'],
  patch: ['Revises a section of the design', 'Révise une section de la conception'],
  gap: ['Analyses the gaps', 'Analyse les écarts'],
  wbs: ['Breaks down the work (WBS)', 'Découpe le travail (WBS)'],
  spec: ['Writes the specifications', 'Rédige ses spécifications'],
  sds_strategy: ['Writes the training strategy', 'Rédige la stratégie de formation'],
  write_sds: ['Assembles the SDS', 'Assemble le SDS'],
};

const LIVRABLES: Record<string, [string, string]> = {
  pm_br_extraction: ['Requirements delivered', 'Exigences remises'],
  ba_use_cases: ['Use cases delivered', 'Cas d’usage remis'],
  research_analyst_uc_digest: ['Use-case digest delivered', 'Synthèse des cas remise'],
  architect_as_is: ['Existing-org analysis delivered', 'Analyse de l’existant remise'],
  architect_solution_design: ['Design delivered', 'Conception remise'],
  architect_solution_design_revised: ['Revised design delivered', 'Conception révisée remise'],
  research_analyst_coverage_report: ['Coverage report delivered', 'Rapport de couverture remis'],
  architect_gap_analysis: ['Gap analysis delivered', 'Analyse des écarts remise'],
  architect_wbs: ['WBS delivered', 'WBS remis'],
  research_analyst_sds_document: ['SDS delivered', 'SDS remis'],
  apex_apex_specifications: ['Apex specifications delivered', 'Spécifications Apex remises'],
  lwc_lwc_specifications: ['LWC specifications delivered', 'Spécifications LWC remises'],
  admin_admin_specifications: ['Configuration specifications delivered', 'Spécifications de configuration remises'],
  qa_qa_specifications: ['Test specifications delivered', 'Spécifications de test remises'],
  devops_devops_specifications: ['Deployment specifications delivered', 'Spécifications de déploiement remises'],
  data_data_specifications: ['Data specifications delivered', 'Spécifications de données remises'],
  trainer_trainer_specifications: ['Training specifications delivered', 'Spécifications de formation remises'],
};

export function libelleMode(mode: string | null | undefined, lang: 'fr' | 'en'): string {
  if (!mode) return lang === 'fr' ? 'Appel au modèle' : 'Model call';
  const l = MODES[mode];
  return l ? l[lang === 'fr' ? 1 : 0] : mode;
}

export function libelleLivrable(type: string, lang: 'fr' | 'en'): string {
  const l = LIVRABLES[type];
  if (l) return l[lang === 'fr' ? 1 : 0];
  return `${lang === 'fr' ? 'Livrable remis' : 'Deliverable'} : ${type}`;
}

export interface Famille { fr: string; en: string }

/** G6 : la famille du modèle, servie par le routeur — jamais un numéro de version (charte). */
export function libelleFamille(f: Famille | null | undefined, lang: 'fr' | 'en'): string {
  if (f && f[lang]) return f[lang];
  return lang === 'fr' ? 'modèle non répertorié' : 'unlisted model';
}

/**
 * Modèle à montrer dans l'en-tête : celui du dernier appel LLM d'agent. Les
 * échanges de chat et les étapes journalisées « (no LLM) » (assemblage du SDS)
 * ne sont pas des appels de modèle.
 */
function dernierAppelLlm(evenements: EvenementActivite[]) {
  const appels = evenements.filter((e): e is Extract<EvenementActivite, { type: 'appel' }> =>
    e.type === 'appel' && !!e.modele && !/\bno LLM\b/i.test(e.modele) && !e.mode?.startsWith('chat'));
  return appels.at(-1) ?? null;
}

export function modeleEnTete(evenements: EvenementActivite[]): string | null {
  return dernierAppelLlm(evenements)?.modele ?? null;
}

/** G6 : ce que l'en-tête montre — la famille du dernier appel LLM. */
export function familleEnTete(evenements: EvenementActivite[]): Famille | null {
  return dernierAppelLlm(evenements)?.famille ?? null;
}

const nb = (n: number | null | undefined, lang: 'fr' | 'en') =>
  n === null || n === undefined ? '?' : n.toLocaleString(lang === 'fr' ? 'fr-FR' : 'en-US');

export function lignesParActe(
  evenements: EvenementActivite[],
  transitions: Transition[],
  enCours: EnCours[],
  lang: 'fr' | 'en' = 'fr',
): GroupeActivite[] {
  const f = fenetres(transitions);
  const groupes: GroupeActivite[] = [];
  const groupe = (acte: CleActe | null, agent: string | null, brut: string | null) => {
    let g = groupes.find((x) => x.acte === acte && x.agent === agent && (agent !== null || x.agentBrut === brut));
    if (!g) {
      g = { acte, agent, agentBrut: brut, lignes: [], debut: null, fin: null };
      groupes.push(g);
    }
    return g;
  };
  const etendre = (g: GroupeActivite, debut: string | null, fin: string | null) => {
    if (debut && (!g.debut || instant(debut) < instant(g.debut))) g.debut = debut;
    if (fin && (!g.fin || instant(fin) > instant(g.fin))) g.fin = fin;
  };

  for (const e of evenements) {
    if (e.type === 'appel') {
      if ((e.mode || '').startsWith('chat')) continue;
      const g = groupe(acteA(e.fin, f), e.agent, e.agent_brut);
      const morceaux = [
        e.objet,
        libelleFamille(e.famille, lang),
        `${nb(e.jetons_entree, lang)} → ${nb(e.jetons_sortie, lang)} ${lang === 'fr' ? 'jetons' : 'tokens'}`,
        formatDuree(e.duree_s, lang),
      ].filter(Boolean);
      g.lignes.push({
        signe: e.succes === false ? 'echec' : 'fait',
        texte: libelleMode(e.mode, lang) + (e.succes === false && e.erreur ? ` — ${e.erreur}` : ''),
        detail: morceaux.join(' · '),
        at: e.fin,
      });
      etendre(g, e.debut, e.fin);
    } else if (e.type === 'livrable') {
      if (e.livrable.includes('_patch_')) continue;
      const g = groupe(acteA(e.at, f), e.agent, null);
      g.lignes.push({ signe: 'fait', texte: libelleLivrable(e.livrable, lang), detail: e.livrable, at: e.at });
      etendre(g, null, e.at);
    }
  }
  for (const c of enCours) {
    const acte = acteA(c.depuis, f) ?? (f.length ? f[f.length - 1].cle : null);
    const g = groupe(acte, c.agent, null);
    // Sans message servi, l'état « en cours » reste un fait observé : on le montre.
    g.lignes.push({ signe: 'en_cours', texte: c.message || (lang === 'fr' ? 'Travaille' : 'Working'), detail: c.progression !== null ? `${c.progression} %` : null, at: c.depuis });
    etendre(g, c.depuis, null);
  }
  return groupes;
}
