/**
 * UI adaptative, lot C — logique pure des vues interactives : carte des use
 * cases d'Olivia (C1), schéma cliquable de Marcus (C2), couverture d'Emma (C3).
 * Sans React, testée par `node --test` (tests/vuesInteractives.test.ts).
 *
 * Formes mesurées sur dh_ui_db le 03/12/2026 (voir docs/missions/RAPPORT_UI_LOT_C.md) :
 * - 6 010 UC parsés (70 exécutions), 52 non parsés ; objets en `sf_objects[]`
 *   ou `salesforce_components.objects`, parfois en `{api_name}` ;
 * - 62 rapports de couverture en trois familles (F1 : 48, `critical_gaps` à
 *   `fix_instruction` + `by_category` ; F2 : 8, `coverage_by_requirement`
 *   indexé par UC + `coverage_by_category` ; F3 : 6, `coverage_report.gaps`) ;
 * - 62 analyses d'écarts de Marcus : `gaps[{id, category, uc_refs, ...}]`,
 *   sans sévérité sauf `priority` (113 écarts sur 3 263).
 *
 * Règle : un lien n'est fait que s'il est écrit dans les données (champ
 * explicite, identifiant d'UC, ou nom d'objet cité mot pour mot). Aucun lien
 * n'est deviné ; une UC sans BR reste sans BR.
 */
import {
  asArray, asObjects, asText, isObject, pick, pickText,
  type JsonObject,
} from '../deliverables/json.ts';
import type { Relation } from '../deliverables/erd.ts';

// ------------------------------------------------------------------ types

export interface UseCaseItem {
  item_id: string;
  parent_ref: string | null;
  item_type: string;
  parse_success: boolean;
  content: JsonObject | null;
  content_raw: string | null;
}

/** UC lu une fois pour toutes les vues. */
export interface UcLu {
  id: string;
  br: string;
  titre: string;
  acteur: string;
  /** Objets Salesforce tels qu'écrits par Olivia. */
  objets: string[];
  parse: boolean;
  contenu: JsonObject | null;
  brut: string | null;
}

export interface FiltresCarte { acteur?: string; objet?: string; br?: string; texte?: string }
export interface Option { valeur: string; n: number }

export interface ObjetModele {
  api: string;
  cle: string;
  label: string;
  standard: boolean;
  role: string;
  champs: JsonObject[];
}

export interface AutomationObjet { famille: string; nom: string; detail: string }

export type Severite = 'critical' | 'high' | 'medium' | 'low' | '';

export interface Ecart {
  id: string;
  source: 'emma' | 'marcus';
  severite: Severite;
  /** Catégorie telle qu'écrite par l'agent, en minuscules. */
  categorie: string;
  /** Section de la conception de Marcus concernée, ou null si aucune n'est dite. */
  section: string | null;
  texte: string;
  recommandation: string;
  ucs: string[];
  brs: string[];
  objets: string[];
  brut: JsonObject;
}

export interface ContexteEcarts {
  /** UC → BR, lu dans `deliverable_items` (rien n'est déduit du nom de l'UC). */
  brDeUc: Map<string, string>;
  /** Objets du modèle de Marcus, pour reconnaître ceux qu'un texte cite. */
  objetsConnus: string[];
}

export interface ScoreSection { categorie: string; section: string | null; score: number | null; details: JsonObject }

export interface CouvertureBr {
  br: string;
  ucs: number;
  ecarts: number;
  pire: Severite;
  /** Moyenne des scores d'UC (famille F2 seulement), sinon null. */
  score: number | null;
  nonCouverts: string[];
}

/** UC sans BR parente : clé vide, libellé traduit à l'affichage. */
export const SANS_BR = '';

// ------------------------------------------------------------------ outils

const sansAccent = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const triNaturel = (a: string, b: string) => a.localeCompare(b, undefined, { numeric: true });
const triBr = (a: string, b: string) => (a === SANS_BR ? (b === SANS_BR ? 0 : 1) : b === SANS_BR ? -1 : triNaturel(a, b));
const uniques = (l: string[]) => [...new Set(l.filter(Boolean))];

function nombre(v: unknown): number | null {
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  if (typeof v === 'string' && v.trim() !== '') {
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

/** Clé de comparaison d'un objet : premier identifiant, sans casse.
 * « Case (standard) » → « case » ; « CaseComment » reste distinct. */
export function cleObjet(s: string): string {
  const m = /^\s*([A-Za-z0-9_]+)/.exec(s || '');
  return m ? m[1].toLowerCase() : '';
}

/** Liste d'objets : chaîne seule, liste de chaînes ou de `{api_name|name}`. */
function listeObjets(v: unknown): string[] {
  if (typeof v === 'string') return v.trim() ? [v.trim()] : [];
  return asArray(v)
    .map((x) => (isObject(x) ? pickText(x, 'api_name', 'name', 'object') : asText(x)).trim())
    .filter(Boolean);
}

/** Le nom `api` apparaît-il mot pour mot (casse comprise) dans `texte` ?
 * Sensible à la casse exprès : « in case of » ne cite pas l'objet Case. */
function cite(texte: string, api: string): boolean {
  if (!texte || !api) return false;
  const echappe = api.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return new RegExp(`(^|[^A-Za-z0-9_])${echappe}([^A-Za-z0-9_]|$)`).test(texte);
}

// ------------------------------------------------------------------ C1

export function lireUcs(items: UseCaseItem[]): UcLu[] {
  return items.map((it) => {
    const c = it.parse_success && isObject(it.content) ? it.content : null;
    const comp = c && isObject(c.salesforce_components) ? c.salesforce_components : undefined;
    return {
      id: it.item_id,
      br: it.parent_ref || pickText(c || undefined, 'parent_br') || SANS_BR,
      titre: pickText(c || undefined, 'title'),
      acteur: pickText(c || undefined, 'actor').trim(),
      objets: c ? listeObjets(pick(c, 'sf_objects') ?? comp?.objects) : [],
      parse: c !== null,
      contenu: c,
      brut: it.content_raw,
    };
  });
}

function texteUc(u: UcLu): string {
  return sansAccent([u.id, u.titre, u.acteur, u.objets.join(' '), u.contenu ? JSON.stringify(u.contenu) : '', u.brut || ''].join(' '));
}

export function filtrerUcs(ucs: UcLu[], f: FiltresCarte): UcLu[] {
  const objet = f.objet ? cleObjet(f.objet) : '';
  const mots = sansAccent(f.texte || '').split(/\s+/).filter(Boolean);
  return ucs.filter((u) => {
    if (f.acteur && u.acteur !== f.acteur) return false;
    if (f.br && u.br !== f.br) return false;
    if (objet && !u.objets.some((o) => cleObjet(o) === objet)) return false;
    if (mots.length) {
      const h = texteUc(u);
      if (!mots.every((m) => h.includes(m))) return false;
    }
    return true;
  });
}

export function optionsCarte(ucs: UcLu[]): { acteurs: Option[]; objets: Option[]; brs: Option[] } {
  const acteurs = new Map<string, number>();
  const objets = new Map<string, Option>();
  const brs = new Map<string, number>();
  for (const u of ucs) {
    if (u.acteur) acteurs.set(u.acteur, (acteurs.get(u.acteur) || 0) + 1);
    brs.set(u.br, (brs.get(u.br) || 0) + 1);
    for (const k of uniques(u.objets.map(cleObjet))) {
      const premier = u.objets.find((o) => cleObjet(o) === k)!;
      const o = objets.get(k) || { valeur: /^\s*[A-Za-z0-9_]+/.exec(premier)![0].trim(), n: 0 };
      o.n += 1;
      objets.set(k, o);
    }
  }
  return {
    acteurs: [...acteurs].map(([valeur, n]) => ({ valeur, n })).sort((a, b) => a.valeur.localeCompare(b.valeur)),
    objets: [...objets.values()].sort((a, b) => a.valeur.localeCompare(b.valeur)),
    brs: [...brs].map(([valeur, n]) => ({ valeur, n })).sort((a, b) => triBr(a.valeur, b.valeur)),
  };
}

export function indicateursCarte(ucs: UcLu[], annonce?: unknown) {
  const parBr = new Map<string, { br: string; n: number; nonParses: number }>();
  for (const u of ucs) {
    const b = parBr.get(u.br) || { br: u.br, n: 0, nonParses: 0 };
    b.n += 1;
    if (!u.parse) b.nonParses += 1;
    parBr.set(u.br, b);
  }
  const a = nombre(annonce);
  return {
    parBr: [...parBr.values()].sort((x, y) => triBr(x.br, y.br)),
    total: ucs.length,
    nonParses: ucs.filter((u) => !u.parse).length,
    annonce: a,
    ecart: a !== null && a !== ucs.length ? a - ucs.length : null,
  };
}

// ------------------------------------------------------------------ C2

export function objetsDuModele(dm: JsonObject | undefined): ObjetModele[] {
  if (!dm) return [];
  const lire = (o: JsonObject, standard: boolean): ObjetModele | null => {
    const api = pickText(o, 'api_name', 'object', 'name').trim();
    if (!api) return null;
    return {
      api, cle: cleObjet(api), standard,
      label: pickText(o, 'label'),
      role: pickText(o, 'purpose', 'description'),
      champs: asObjects(pick(o, 'fields', 'custom_fields')),
    };
  };
  return [
    ...asObjects(dm.custom_objects).map((o) => lire(o, false)),
    ...asObjects(dm.standard_objects).map((o) => lire(o, true)),
  ].filter((o): o is ObjetModele => o !== null);
}

export function relationsDeObjet(rels: Relation[], api: string): Relation[] {
  const k = cleObjet(api);
  return rels.filter((r) => cleObjet(r.parent) === k || cleObjet(r.enfant) === k);
}

/** Automatisations qui touchent l'objet : champ explicite (`object`,
 * `sobject`, `target_object`, `trigger.object`, `related_objects`, `objects`)
 * ou déclencheur écrit en texte qui cite l'objet mot pour mot. */
export function automationsDeObjet(ad: JsonObject | undefined, api: string): AutomationObjet[] {
  if (!ad) return [];
  const k = cleObjet(api);
  const out: AutomationObjet[] = [];
  for (const [famille, v] of Object.entries(ad)) {
    for (const it of asObjects(v)) {
      const explicites = [
        pickText(it, 'object'), pickText(it, 'sobject'), pickText(it, 'target_object'),
        isObject(it.trigger) ? pickText(it.trigger, 'object') : '',
        ...listeObjets(it.related_objects), ...listeObjets(it.objects),
      ];
      const touche = explicites.some((o) => o && cleObjet(o) === k)
        || (typeof it.trigger === 'string' && cite(it.trigger, api));
      if (!touche) continue;
      const tr = it.trigger;
      const detail = [
        pickText(it, 'type'),
        isObject(tr) ? [pickText(tr, 'event', 'type'), pickText(tr, 'condition')].filter(Boolean).join(' · ') : asText(tr),
        asArray(it.events).map(asText).filter(Boolean).join(', '),
      ].filter(Boolean).join(' — ');
      out.push({ famille, nom: pickText(it, 'api_name', 'name', 'label', 'developer_name') || famille, detail });
    }
  }
  return out;
}

export function ucsCitantObjet(ucs: UcLu[], api: string): UcLu[] {
  const k = cleObjet(api);
  return k ? ucs.filter((u) => u.objets.some((o) => cleObjet(o) === k)) : [];
}

/** Nom Mermaid d'une entité depuis l'identifiant de son nœud SVG.
 * Mermaid 11.12 (mesuré le 03/12/2026) : `<id du rendu>-entity-<nom>-<n>`. */
export function identDepuisIdNoeud(id: string): string | null {
  const m = /-entity-([A-Za-z0-9_]+)-\d+$/.exec(id || '');
  return m ? m[1] : null;
}

// ------------------------------------------------------------------ C3

const SECTIONS = new Set(['data_model', 'automation_design', 'security_model', 'integration_points', 'ui_components',
  'technical_considerations', 'risks', 'reporting', 'queues', 'uc_traceability']);
const CATEGORIES: Record<string, string> = {
  data_model: 'data_model', automation: 'automation_design', security: 'security_model', integration: 'integration_points',
  ui: 'ui_components', ui_components: 'ui_components', reporting: 'reporting', uc_traceability: 'uc_traceability',
  // Types d'élément d'Emma (F2, F3), utilisés quand l'écart n'a pas de catégorie.
  ui_component: 'ui_components', sf_object: 'data_model', sf_field: 'data_model', custom_object: 'data_model', object: 'data_model', field: 'data_model',
};

/** Section de Marcus : chemin cible du correctif s'il en nomme une, sinon
 * catégorie de l'écart. `OTHER` ou inconnu → null (pas de section inventée). */
export function sectionDe(categorie: string, cible?: string): string | null {
  const tete = (cible || '').split('.')[0];
  if (SECTIONS.has(tete)) return tete;
  const c = (categorie || '').toLowerCase();
  return CATEGORIES[c] || (SECTIONS.has(c) ? c : null);
}

function severite(v: unknown): Severite {
  const s = asText(v).toLowerCase();
  return s === 'critical' || s === 'high' || s === 'medium' || s === 'low' ? s : '';
}

/** Objets nommés par un `element_value` : « Objet.Champ » → Objet ;
 * « A__c or B__c » → A__c, B__c. */
function objetsDeValeur(type: string, valeur: string): string[] {
  const t = type.toLowerCase();
  if (!valeur) return [];
  if (t === 'sf_field' || t === 'field') return [valeur.split('.')[0].trim()].filter((x) => /^[A-Za-z][A-Za-z0-9_]*$/.test(x));
  if (['object', 'custom_object', 'sf_object', 'standard_object', 'data_model'].includes(t)) {
    return valeur.split(/[\s,/|]+/).filter((x) => /^[A-Z][A-Za-z0-9_]*$/.test(x));
  }
  return [];
}

function construire(
  brut: JsonObject, source: Ecart['source'], id: string, ctx: ContexteEcarts,
  o: { severite: Severite; categorie: string; cible?: string; texte: string; recommandation: string; ucs: string[]; objets: string[] },
): Ecart {
  const ucs = uniques(o.ucs);
  const textes = `${o.texte}\n${o.recommandation}`;
  const cites = ctx.objetsConnus.filter((api) => cite(textes, api));
  const objets: string[] = [];
  for (const x of [...o.objets, ...cites]) if (!objets.some((y) => cleObjet(y) === cleObjet(x))) objets.push(x);
  return {
    id, source, brut,
    severite: o.severite,
    categorie: o.categorie.toLowerCase(),
    section: sectionDe(o.categorie, o.cible),
    texte: o.texte,
    recommandation: o.recommandation,
    ucs,
    brs: uniques(ucs.map((u) => ctx.brDeUc.get(u) || '')).sort(triBr),
    objets,
  };
}

/** Écarts d'Emma, trois familles (F1 `critical_gaps` à `fix_instruction`,
 * F2 `critical_gaps` à `element_value`, F3 `coverage_report.gaps`). */
export function ecartsEmma(cov: JsonObject, ctx: ContexteEcarts): Ecart[] {
  const rapport = isObject(cov.coverage_report) ? cov.coverage_report : undefined;
  const liste = [...asObjects(cov.critical_gaps), ...asObjects(rapport?.gaps)];
  return liste.map((g, i) => {
    const fix = isObject(g.fix_instruction) ? g.fix_instruction : undefined;
    const contenu = fix && isObject(fix.content) ? fix.content : undefined;
    const action = pickText(fix, 'action').toUpperCase();
    const type = pickText(g, 'element_type');
    const valeur = pickText(g, 'element_value');
    const objets = [
      pickText(contenu, 'object'),
      action === 'ADD_OBJECT' ? pickText(contenu, 'api_name') : '',
      ...objetsDeValeur(type, valeur),
    ].filter(Boolean);
    return construire(g, 'emma', pickText(g, 'id', 'gap_id') || `EMMA-${i + 1}`, ctx, {
      severite: severite(g.severity),
      categorie: pickText(g, 'category') || type,
      cible: pickText(fix, 'target_path'),
      texte: pickText(g, 'what_is_missing', 'description') || valeur,
      recommandation: pickText(g, 'recommendation'),
      ucs: [...listeObjets(g.uc_refs), ...listeObjets(fix?.uc_refs), pickText(g, 'uc_id')],
      objets,
    });
  });
}

/** Écarts de Marcus (`architect_gap_analysis.gaps`) : sévérité lue dans
 * `priority` seulement ; la complexité n'est pas une sévérité. */
export function ecartsMarcus(gap: JsonObject, ctx: ContexteEcarts): Ecart[] {
  return asObjects(gap.gaps).map((g, i) => construire(g, 'marcus', pickText(g, 'id') || `MARCUS-${i + 1}`, ctx, {
    severite: severite(g.priority),
    categorie: pickText(g, 'category'),
    texte: pickText(g, 'gap_description', 'description', 'target_state'),
    recommandation: asText(g.implementation_notes) || pickText(g, 'notes'),
    ucs: listeObjets(g.uc_refs),
    objets: [],
  }));
}

const RANG: Record<Severite, number> = { critical: 0, high: 1, medium: 2, low: 3, '': 4 };

export function trierEcarts(e: Ecart[]): Ecart[] {
  return [...e].sort((a, b) => RANG[a.severite] - RANG[b.severite] || triNaturel(a.id, b.id));
}

export function scoreGlobal(cov: JsonObject): number | null {
  const rapport = isObject(cov.coverage_report) ? cov.coverage_report : undefined;
  return nombre(cov.overall_coverage_score) ?? nombre(cov.coverage_score) ?? nombre(rapport?.coverage_score);
}

export function scoresParSection(cov: JsonObject): ScoreSection[] {
  const cats = isObject(cov.by_category) ? cov.by_category : isObject(cov.coverage_by_category) ? cov.coverage_by_category : {};
  return Object.entries(cats)
    .filter(([, v]) => isObject(v))
    .map(([categorie, v]) => ({
      categorie,
      section: sectionDe(categorie),
      score: nombre((v as JsonObject).score),
      details: v as JsonObject,
    }));
}

export function couvertureParBr(ecarts: Ecart[], ucs: UcLu[], cov: JsonObject): CouvertureBr[] {
  const brDeUc = new Map(ucs.map((u) => [u.id, u.br]));
  const parUc = isObject(cov.coverage_by_requirement) ? cov.coverage_by_requirement : {};
  const lignes = new Map<string, CouvertureBr & { notes: number[] }>();
  const ligne = (br: string) => {
    if (!lignes.has(br)) lignes.set(br, { br, ucs: 0, ecarts: 0, pire: '', score: null, nonCouverts: [], notes: [] });
    return lignes.get(br)!;
  };
  for (const u of ucs) {
    const l = ligne(u.br);
    l.ucs += 1;
    const note = isObject(parUc[u.id]) ? nombre((parUc[u.id] as JsonObject).coverage_score) : null;
    if (note !== null) l.notes.push(note);
  }
  for (const e of ecarts) {
    for (const br of e.brs) {
      const l = ligne(br);
      l.ecarts += 1;
      if (RANG[e.severite] < RANG[l.pire]) l.pire = e.severite;
    }
  }
  for (const u of asObjects(cov.uncovered_use_cases)) {
    const id = pickText(u, 'id');
    const br = pickText(u, 'parent_br') || brDeUc.get(id) || SANS_BR;
    if (id) ligne(br).nonCouverts.push(id);
  }
  return [...lignes.values()]
    .map(({ notes, ...l }) => ({ ...l, score: notes.length ? Math.round((notes.reduce((a, b) => a + b, 0) / notes.length) * 10) / 10 : null }))
    .sort((a, b) => RANG[a.pire] - RANG[b.pire] || triBr(a.br, b.br));
}

/** Livrables à lire pour une exécution. Conceptions complètes (patchs de
 * section exclus), de la plus récente à la plus ancienne : la vue prend la
 * première qui porte un `data_model`. */
export function choisirLivrables(previews: { id: number; deliverable_type: string }[]) {
  const ids = (re: RegExp) => previews.filter((p) => re.test(p.deliverable_type)).map((p) => p.id).sort((a, b) => b - a);
  const couvertures = ids(/^research_analyst_coverage_report$/);
  return {
    conceptions: ids(/^architect_solution_design(_revised|_rev\d+)?$/),
    couverture: couvertures[0] ?? null,
    couverturesAutres: Math.max(0, couvertures.length - 1),
    ecarts: ids(/^architect_gap_analysis$/)[0] ?? null,
    useCases: ids(/^ba_use_cases$/)[0] ?? null,
    exigences: ids(/^(pm_)?br_extraction$/)[0] ?? null,
  };
}
