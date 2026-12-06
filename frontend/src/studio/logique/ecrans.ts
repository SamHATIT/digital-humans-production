/**
 * Mission UI-S, S4 — les écrans que les agents posent dans le fil, construits
 * depuis le livrable réel. Rien n'est inventé : un champ absent rend une liste
 * vide, et l'écran le dit.
 *
 * - exigences de Sophie (`pm_br_extraction.business_requirements`) ;
 * - couverture exigence → cas d'usage (UC en base, lien seulement par
 *   `parent_ref` : une UC sans BR parente ne couvre rien) ;
 * - décisions d'architecture de Marcus (`data_model.architecture_decisions`)
 *   et risques (`risks`) ;
 * - écarts d'Emma (`research_analyst_coverage_report`).
 */
import { asArray, asObjects, isObject, pickText, type JsonObject } from '../../components/deliverables/json.ts';
import type { UcLu } from '../../components/vues/modele.ts';

export interface Exigence { id: string; titre: string; categorie: string; priorite: string; description: string }

export function ecranExigences(livrable: JsonObject | null | undefined) {
  const brs = asObjects(livrable?.business_requirements ?? livrable?.requirements);
  const exigences: Exigence[] = brs.map((b) => ({
    id: pickText(b, 'id', 'br_id'),
    titre: pickText(b, 'title'),
    categorie: pickText(b, 'category'),
    priorite: pickText(b, 'priority'),
    description: pickText(b, 'description', 'requirement'),
  }));
  const n = new Map<string, number>();
  for (const e of exigences) if (e.categorie) n.set(e.categorie, (n.get(e.categorie) || 0) + 1);
  const categories = [...n].map(([cle, k]) => ({ cle, n: k })).sort((a, b) => b.n - a.n || a.cle.localeCompare(b.cle));
  return { total: exigences.length, categories, exigences };
}

export function ecranCouverture(ucs: UcLu[], brIds: string[]) {
  const parBr = new Map<string, number>();
  for (const u of ucs) if (u.br) parBr.set(u.br, (parBr.get(u.br) || 0) + 1);
  const trous = brIds.filter((b) => !parBr.get(b));
  return {
    totalExigences: brIds.length,
    couvertes: brIds.length - trous.length,
    trous,
    totalCas: ucs.length,
    sansExigence: ucs.filter((u) => !u.br).length,
    parBr: brIds.map((b) => ({ br: b, cas: parBr.get(b) || 0 })),
  };
}

export interface Decision { id: string; sujet: string; decision: string }
export interface Risque { risque: string; impact: string; probabilite: string; attenuation: string }

export function ecranDecisions(conception: JsonObject | null | undefined): { decisions: Decision[]; risques: Risque[] } {
  if (!isObject(conception)) return { decisions: [], risques: [] };
  const dm = isObject(conception.data_model) ? conception.data_model : undefined;
  const decisions = asObjects(dm?.architecture_decisions ?? conception.architecture_decisions).map((d) => ({
    id: pickText(d, 'id'),
    sujet: pickText(d, 'topic', 'title'),
    decision: pickText(d, 'decision', 'description'),
  }));
  const risques = asObjects(conception.risks).map((r) => ({
    risque: pickText(r, 'risk', 'description'),
    impact: pickText(r, 'impact'),
    probabilite: pickText(r, 'probability'),
    attenuation: pickText(r, 'mitigation'),
  }));
  return { decisions, risques };
}

const RANG: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };

export interface EcartEmma { id: string; categorie: string; severite: string; manque: string; action: string }
/** G4 : écart levé par une citation vérifiée dans la conception (F2.5, ou Marcus en F4.1). */
export interface EcartLeve { id: string; element: string; type: string; citation: string; source: string; ucs: string[] }

export function ecranEcartsEmma(rapport: JsonObject | null | undefined) {
  if (!isObject(rapport)) return { score: null, verdict: '', ecarts: [] as EcartEmma[], leves: [] as EcartLeve[], nonCouverts: [] as string[] };
  const score = typeof rapport.overall_coverage_score === 'number' ? rapport.overall_coverage_score : null;
  const ecarts: EcartEmma[] = asObjects(rapport.critical_gaps).map((g) => ({
    id: pickText(g, 'id'),
    categorie: pickText(g, 'category'),
    severite: pickText(g, 'severity').toLowerCase(),
    manque: pickText(g, 'what_is_missing', 'gap', 'description'),
    action: isObject(g.fix_instruction) ? pickText(g.fix_instruction, 'action') : '',
  })).sort((a, b) => (RANG[a.severite] ?? 9) - (RANG[b.severite] ?? 9) || a.id.localeCompare(b.id, undefined, { numeric: true }));
  // G4 : les levées sont montrées à part, repliées, avec la citation (le calcul de F2 est inchangé :
  // `critical_gaps` = écarts restants après levées, `ecarts_leves` = levées vérifiées).
  const leves: EcartLeve[] = asObjects(rapport.ecarts_leves).map((l) => ({
    id: pickText(l, 'id'),
    element: pickText(l, 'element_value', 'element'),
    type: pickText(l, 'element_type'),
    citation: pickText(l, 'citation'),
    source: pickText(l, 'source') || 'emma',
    ucs: asArray(l.uc_refs).map(String),
  }));
  return {
    score,
    verdict: pickText(rapport, 'verdict'),
    ecarts,
    leves,
    nonCouverts: asArray(rapport.uncovered_use_cases).map(String),
  };
}

/** G4 : la phrase de l'écran — les confirmés d'abord, les levés ensuite et seulement s'il y en a. */
export function phraseCouverture(e: { score: number | null; ecarts: unknown[]; leves: unknown[] }, lang: 'fr' | 'en'): string {
  const n = e.ecarts.length;
  const l = e.leves.length;
  const score = e.score === null ? '?' : lang === 'fr' ? String(e.score).replace('.', ',') : String(e.score);
  if (lang === 'fr') {
    const conf = n === 0 ? 'Aucun écart confirmé' : `${n} écart${n > 1 ? 's' : ''} confirmé${n > 1 ? 's' : ''} à arbitrer`;
    const lev = l === 0 ? '' : ` ; ${l} autre${l > 1 ? 's' : ''} levé${l > 1 ? 's' : ''} par une citation de la conception, replié${l > 1 ? 's' : ''} plus bas`;
    return `Couverture de la conception : ${score} %. ${conf}${lev}.`;
  }
  const conf = n === 0 ? 'No confirmed gap' : `${n} confirmed gap${n > 1 ? 's' : ''} to settle`;
  const lev = l === 0 ? '' : `; ${l} other${l > 1 ? 's' : ''} cleared by a quote from the design, folded below`;
  return `Design coverage: ${score} %. ${conf}${lev}.`;
}
