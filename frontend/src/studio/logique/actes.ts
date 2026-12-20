/**
 * Mission UI-S — la colonne d'actes, seule et cliquable.
 *
 * Les actes sont dérivés de la machine d'état réelle (`executions.state_history`,
 * servi par `/api/studio/executions/{id}/activite`) et du statut de progression.
 * Heures de début et de fin : celles des transitions enregistrées, pas une
 * estimation. Un état inconnu n'est rattaché à aucun acte.
 */

export type CleActe = 'brief' | 'cas' | 'analyse' | 'architecture' | 'experts' | 'sds';
export type EtatActe = 'fait' | 'en_cours' | 'porte' | 'echec' | 'a_venir';

export interface Transition { at: string; de: string | null; vers: string | null }

export interface DefActe {
  cle: CleActe;
  numero: string;
  titre: { fr: string; en: string };
  /** Agents qui jouent l'acte (identifiants studio, `lib/agents.ts`). */
  agents: string[];
  /** Préfixes de `deliverable_type` montrés dans le fil pour cet acte. */
  livrables: string[];
}

export const ACTES: DefActe[] = [
  { cle: 'brief', numero: 'I', titre: { fr: 'Le brief', en: 'The brief' }, agents: ['pm'], livrables: ['pm_br_extraction'] },
  { cle: 'cas', numero: 'II', titre: { fr: 'Cas d’usage', en: 'Use cases' }, agents: ['ba'], livrables: ['ba_use_cases'] },
  { cle: 'analyse', numero: 'III', titre: { fr: 'Analyse', en: 'Analysis' }, agents: ['research_analyst'], livrables: ['research_analyst_uc_digest'] },
  {
    cle: 'architecture', numero: 'IV', titre: { fr: 'Architecture', en: 'Architecture' }, agents: ['architect', 'research_analyst'],
    livrables: ['architect_as_is', 'architect_solution_design', 'research_analyst_coverage_report', 'architect_gap_analysis', 'architect_wbs'],
  },
  {
    cle: 'experts', numero: 'V', titre: { fr: 'Spécifications expertes', en: 'Expert specifications' },
    agents: ['qa', 'devops', 'data', 'trainer'],
    livrables: ['qa_qa_specifications', 'devops_devops_specifications', 'data_data_specifications', 'trainer_trainer_specifications'],
  },
  { cle: 'sds', numero: 'VI', titre: { fr: 'Le SDS', en: 'The SDS' }, agents: ['research_analyst'], livrables: ['research_analyst_sds_document'] },
];

const ORDRE: CleActe[] = ACTES.map((a) => a.cle);

/** Acte d'un état de la machine (`sds_phase2_5_running` → analyse), ou null. */
export function acteDeEtat(etat: string | null | undefined): CleActe | null {
  const s = (etat || '').toLowerCase();
  if (s === 'waiting_br_validation') return 'brief';
  if (s === 'waiting_use_case_validation') return 'cas';
  if (s === 'waiting_architecture_validation') return 'architecture';
  if (s === 'waiting_expert_validation') return 'experts';
  if (s === 'waiting_sds_validation' || s === 'sds_complete') return 'sds';
  const m = /^sds_phase(\d)(_5)?_/.exec(s);
  if (!m) return null;
  if (m[1] === '2' && m[2]) return 'analyse';
  return ({ '1': 'brief', '2': 'cas', '3': 'architecture', '4': 'experts', '5': 'sds' } as Record<string, CleActe>)[m[1]] ?? null;
}

export interface Acte extends DefActe {
  etat: EtatActe;
  debut: string | null;
  fin: string | null;
  dureeS: number | null;
  /** Nombre de passages par une porte de validation dans l'acte. */
  portes: number;
}

const PORTE: Record<string, CleActe> = {
  waiting_br_validation: 'brief',
  waiting_use_case_validation: 'cas',
  waiting_architecture_validation: 'architecture',
  waiting_expert_validation: 'experts',
  waiting_sds_validation: 'sds',
};

/** Instant d'une heure servie : sans fuseau (`state_history`), elle est en UTC, comme les autres. */
export function instant(at: string): number {
  return Date.parse(/(?:[zZ]|[+-]\d\d:?\d\d)$/.test(at) ? at : `${at}Z`);
}

const secondes = (a: string, b: string) => (instant(b) - instant(a)) / 1000;

export function construireActes(
  statut: { status?: string | null; execution_state?: string | null },
  transitions: Transition[],
): Acte[] {
  const status = (statut.status || '').toLowerCase();
  const etat = (statut.execution_state || '').toLowerCase();
  const debut: Partial<Record<CleActe, string>> = {};
  const fin: Partial<Record<CleActe, string>> = {};
  const portes: Partial<Record<CleActe, number>> = {};
  let dernierActe: CleActe | null = null;
  for (const t of transitions) {
    const vers = (t.vers || '').toLowerCase();
    const a = acteDeEtat(vers);
    if (a && !debut[a] && !vers.startsWith('waiting_') && vers !== 'sds_complete') debut[a] = t.at;
    if (a && /_complete$/.test(vers)) fin[a] = t.at;
    if (PORTE[vers]) portes[PORTE[vers]] = (portes[PORTE[vers]] || 0) + 1;
    if (a) dernierActe = a;
  }
  // Acte courant : celui de l'état servi ; sur un échec, le dernier acte atteint.
  let courant = acteDeEtat(etat);
  if (status === 'failed' || etat === 'failed') courant = dernierActe;
  const iCourant = courant ? ORDRE.indexOf(courant) : -1;
  const termine = status === 'completed' || etat === 'sds_complete';

  return ACTES.map((def, i) => {
    let e: EtatActe;
    if (termine) e = 'fait';
    else if (iCourant < 0) e = debut[def.cle] ? 'fait' : 'a_venir';
    else if (i < iCourant) e = 'fait';
    else if (i > iCourant) e = 'a_venir';
    else if (status === 'failed' || etat === 'failed') e = 'echec';
    else if (status.startsWith('waiting_') && PORTE[status] === def.cle) e = 'porte';
    else e = 'en_cours';
    const d = debut[def.cle] ?? null;
    const f = e === 'fait' ? (fin[def.cle] ?? null) : null;
    return {
      ...def, etat: e, debut: d, fin: f,
      dureeS: d && f ? Math.round(secondes(d, f) * 10) / 10 : null,
      portes: portes[def.cle] || 0,
    };
  });
}

/** Fenêtres horaires [début, fin) des actes commencés, pour ranger un événement. */
export function fenetres(transitions: Transition[]): { cle: CleActe; debut: string }[] {
  const out: { cle: CleActe; debut: string }[] = [];
  for (const t of transitions) {
    const a = acteDeEtat(t.vers);
    if (!a) continue;
    if (!out.some((x) => x.cle === a)) out.push({ cle: a, debut: t.at });
  }
  return out.sort((x, y) => instant(x.debut) - instant(y.debut));
}

/** Acte en cours à l'instant `at` (le dernier commencé avant), ou null avant le premier. */
export function acteA(at: string | null | undefined, f: { cle: CleActe; debut: string }[]): CleActe | null {
  if (!at) return null;
  const t = instant(at);
  let r: CleActe | null = null;
  for (const x of f) if (instant(x.debut) <= t) r = x.cle;
  return r;
}

export function formatDuree(s: number | null | undefined, lang: 'fr' | 'en' = 'fr'): string {
  if (s === null || s === undefined || !Number.isFinite(s)) return '';
  const total = Math.round(s);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const sec = total % 60;
  if (h) return `${h} h ${String(m).padStart(2, '0')}`;
  if (m) return lang === 'fr' ? `${m} min ${sec} s` : `${m} min ${sec} s`;
  return `${sec} s`;
}
