/**
 * A1 — Use cases d'Olivia et digest d'Emma (UI adaptative, lot A).
 *
 * Formes réelles (échantillon dh_ui_db, 5 791 UC, 02/12/2026) :
 * - famille récente : id, title, actor, trigger, main_flow[], alt_flows[],
 *   acceptance_criteria[] (texte, parfois {given, when, then}), sf_objects[],
 *   sf_fields[], sf_automation (texte, objet ou liste), parent_br ;
 * - famille ancienne : preconditions[], postconditions[],
 *   alternative_flows[{condition, steps[]}], salesforce_components
 *   {objects, fields, automation}.
 * Le livrable `ba_use_cases` n'est qu'un pointeur vers `deliverable_items` :
 * les UC sont lus par `GET /api/deliverables/executions/{id}/use-cases`.
 */
import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ChevronDown, ChevronRight, Loader2, User, Zap } from 'lucide-react';
import { api } from '../../services/api';
import { useLang } from '../../contexts/LangContext';
import ReadableValue from './ReadableValue';
import {
  asArray, asObjects, asText, asTextList, isObject, pick, pickText,
  type Json, type JsonObject,
} from './json';

interface UseCaseItem {
  item_id: string;
  parent_ref: string | null;
  item_type: string;
  parse_success: boolean;
  content: JsonObject | null;
  content_raw: string | null;
}

/** Champs que la carte affiche ; le reste passe par le repli lisible. */
const CHAMPS_CONNUS = new Set([
  'id', 'title', 'actor', 'trigger', 'main_flow', 'alt_flows', 'alternative_flows',
  'acceptance_criteria', 'sf_objects', 'sf_fields', 'sf_automation', 'parent_br',
  'preconditions', 'postconditions', 'salesforce_components',
]);

type T = <V>(en: V, fr: V) => V;

function criteres(v: Json, t: T): string[] {
  return asArray(v)
    .map((c) => {
      if (isObject(c)) {
        const g = asText(c.given), w = asText(c.when), th = asText(c.then);
        if (g || w || th) return [g && t(`Given ${g}`, `Étant donné ${g}`), w && t(`when ${w}`, `quand ${w}`), th && t(`then ${th}`, `alors ${th}`)].filter(Boolean).join(', ');
        return asTextList([c]).join('');
      }
      return asText(c);
    })
    .filter(Boolean);
}

function fluxAlternatifs(uc: JsonObject): { condition: string; steps: string[] }[] {
  const anciens = asObjects(uc.alternative_flows).map((f) => ({
    condition: pickText(f, 'condition', 'name', 'title'),
    steps: asTextList(f.steps),
  }));
  const recents = asTextList(uc.alt_flows).map((s) => ({ condition: s, steps: [] }));
  return [...recents, ...anciens];
}

function automations(uc: JsonObject): string[] {
  const comp = isObject(uc.salesforce_components) ? uc.salesforce_components : undefined;
  const v = pick(uc, 'sf_automation') ?? comp?.automation;
  const vide = /^\s*(none|null|n\/a|aucune?|-)\s*$/i;
  const l = isObject(v) ? asTextList([v], 'name', 'type', 'description') : asTextList(v, 'name', 'type', 'description');
  return l.filter((x) => !vide.test(x));
}

function Tags({ items, tone }: { items: string[]; tone: 'indigo' | 'plum' | 'sage' }) {
  if (!items.length) return null;
  const cls = {
    indigo: 'bg-indigo/10 border-indigo/30 text-indigo',
    plum: 'bg-plum/10 border-plum/30 text-plum',
    sage: 'bg-sage/10 border-sage/30 text-sage',
  }[tone];
  return (
    <div className="flex flex-wrap gap-1">
      {items.map((t, i) => (
        <span key={i} className={`px-1.5 py-0.5 rounded border text-[11px] font-mono ${cls}`}>{t}</span>
      ))}
    </div>
  );
}

function Bloc({ titre, children }: { titre: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="text-[11px] uppercase tracking-wide text-bone-4 mb-1">{titre}</p>
      {children}
    </div>
  );
}

function Liste({ items, ordered = false }: { items: string[]; ordered?: boolean }) {
  const { t } = useLang();
  if (!items.length) return <p className="text-xs text-bone-4 italic">{t('not specified', 'non renseigné')}</p>;
  const Tag = ordered ? 'ol' : 'ul';
  return (
    <Tag className={`${ordered ? 'list-decimal' : 'list-disc'} pl-5 space-y-0.5 text-sm text-bone-2`}>
      {items.map((s, i) => <li key={i}>{s.replace(/^\s*\d+[.)]\s*/, '')}</li>)}
    </Tag>
  );
}

export function UseCaseCard({ uc, fallbackId, defaultOpen = false }: { uc: JsonObject; fallbackId?: string; defaultOpen?: boolean }) {
  const { t } = useLang();
  // Lot C : le panneau de la carte ouvre l'UC déplié.
  const [open, setOpen] = useState(defaultOpen);
  const comp = isObject(uc.salesforce_components) ? uc.salesforce_components : undefined;
  const objets = asTextList(pick(uc, 'sf_objects') ?? comp?.objects);
  const champs = asTextList(pick(uc, 'sf_fields') ?? comp?.fields);
  const autos = automations(uc);
  const alt = fluxAlternatifs(uc);
  const extras = Object.fromEntries(Object.entries(uc).filter(([k]) => !CHAMPS_CONNUS.has(k)));
  const id = pickText(uc, 'id') || fallbackId || 'UC';
  return (
    <div className="bg-ink border border-bone/15 rounded-lg" data-uc={id}>
      <button type="button" onClick={() => setOpen((o) => !o)} className="w-full text-left p-3 flex items-start gap-2">
        {open ? <ChevronDown className="w-4 h-4 mt-0.5 text-bone-4 shrink-0" /> : <ChevronRight className="w-4 h-4 mt-0.5 text-bone-4 shrink-0" />}
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-2 flex-wrap">
            <span className="font-mono text-xs text-brass">{id}</span>
            <span className="text-sm text-bone">{pickText(uc, 'title') || <em className="text-bone-4">{t('untitled', 'sans titre')}</em>}</span>
          </div>
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-bone-4">
            <span className="inline-flex items-center gap-1"><User className="w-3 h-3" />{pickText(uc, 'actor') || t('actor not specified', 'acteur non renseigné')}</span>
            {pickText(uc, 'trigger') && (
              <span className="inline-flex items-center gap-1"><Zap className="w-3 h-3" />{pickText(uc, 'trigger')}</span>
            )}
          </div>
        </div>
      </button>
      {open && (
        <div className="px-4 pb-4 space-y-3 border-t border-bone/10 pt-3">
          {asTextList(uc.preconditions).length > 0 && <Bloc titre={t('Preconditions', 'Préconditions')}><Liste items={asTextList(uc.preconditions)} /></Bloc>}
          <Bloc titre={t('Main flow', 'Scénario principal')}><Liste items={asTextList(uc.main_flow)} ordered /></Bloc>
          {alt.length > 0 && (
            <Bloc titre={t('Alternative flows', 'Scénarios alternatifs')}>
              <ul className="space-y-1 text-sm text-bone-2">
                {alt.map((f, i) => (
                  <li key={i}>
                    <span className="text-bone-3">{f.condition}</span>
                    {f.steps.length > 0 && <Liste items={f.steps} ordered />}
                  </li>
                ))}
              </ul>
            </Bloc>
          )}
          <Bloc titre={t('Acceptance criteria', "Critères d'acceptation")}><Liste items={criteres(uc.acceptance_criteria, t)} /></Bloc>
          {asTextList(uc.postconditions).length > 0 && <Bloc titre={t('Postconditions', 'Postconditions')}><Liste items={asTextList(uc.postconditions)} /></Bloc>}
          {(objets.length > 0 || champs.length > 0 || autos.length > 0) && (
            <Bloc titre="Salesforce">
              <div className="space-y-1.5">
                <Tags items={objets} tone="indigo" />
                <Tags items={champs} tone="plum" />
                {autos.length > 0 && <Liste items={autos} />}
              </div>
            </Bloc>
          )}
          {Object.keys(extras).length > 0 && (
            <Bloc titre={t('Other information', 'Autres informations')}><ReadableValue value={extras} depth={1} /></Bloc>
          )}
        </div>
      )}
    </div>
  );
}

/** Groupe des UC sans BR parente : clé vide, libellé traduit à
 * l'affichage, placé en dernier (comme l'ancien « Sans BR » après « BR-… »). */
const SANS_BR = '';

function grouperParBr(items: { br: string; uc: JsonObject | null; raw?: string | null; id: string }[]) {
  const groupes = new Map<string, typeof items>();
  for (const it of items) {
    const k = it.br || SANS_BR;
    if (!groupes.has(k)) groupes.set(k, []);
    groupes.get(k)!.push(it);
  }
  return [...groupes.entries()].sort(([a], [b]) =>
    a === SANS_BR ? 1 : b === SANS_BR ? -1 : a.localeCompare(b, undefined, { numeric: true }));
}

function GroupesBr({ items, titres }: {
  items: { br: string; uc: JsonObject | null; raw?: string | null; id: string }[];
  titres?: Record<string, string>;
}) {
  const { t } = useLang();
  const groupes = useMemo(() => grouperParBr(items), [items]);
  return (
    <div className="space-y-4">
      {groupes.map(([br, ucs]) => (
        <section key={br} data-br={br}>
          <h5 className="text-sm text-bone-3 mb-2">
            <span className="font-mono text-brass mr-2">{br === SANS_BR ? t('No BR', 'Sans BR') : br}</span>
            {titres?.[br] && <span className="text-bone-2">{titres[br]}</span>}
            <span className="ml-2 text-xs text-bone-4">{ucs.length} UC</span>
          </h5>
          <div className="space-y-2">
            {ucs.map((u) =>
              u.uc ? (
                <UseCaseCard key={u.id} uc={u.uc} fallbackId={u.id} />
              ) : (
                <div key={u.id} className="border border-ochre/30 bg-ochre/5 rounded-lg p-3">
                  <p className="text-xs text-ochre flex items-center gap-1">
                    <AlertTriangle className="w-3.5 h-3.5" /> {u.id}{t(": Olivia's answer could not be parsed, raw text kept", " : réponse d'Olivia non structurée (parsing en échec), texte brut conservé")}
                  </p>
                  <pre className="mt-2 text-xs text-bone-3 whitespace-pre-wrap max-h-40 overflow-y-auto">{u.raw}</pre>
                </div>
              ),
            )}
          </div>
        </section>
      ))}
    </div>
  );
}

/** `ba_use_cases` : UC en ligne (forme ancienne) ou pointeur vers la base. */
export function BaUseCasesView({ data, executionId }: { data: JsonObject; executionId?: number }) {
  const { t } = useLang();
  const enLigne = asObjects(data.use_cases);
  const pointeur = asText(data.storage) === 'database-first';
  const [items, setItems] = useState<UseCaseItem[] | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!pointeur || !executionId) return;
    let annule = false;
    api.get(`/api/deliverables/executions/${executionId}/use-cases`)
      .then((r: { use_cases?: UseCaseItem[] }) => { if (!annule) setItems(r?.use_cases || []); })
      .catch((e: unknown) => { if (!annule) setError(e instanceof Error ? e.message : String(e)); });
    return () => { annule = true; };
  }, [pointeur, executionId]);

  if (!pointeur) {
    if (!enLigne.length) {
      return <p className="text-sm text-bone-4 italic">{t(`No use case in this deliverable (${asText(data.total_ucs) || 0} announced).`, `Aucun use case dans ce livrable (${asText(data.total_ucs) || 0} annoncé).`)}</p>;
    }
    return (
      <GroupesBr items={enLigne.map((uc, i) => ({
        br: pickText(uc, 'parent_br'), uc, id: pickText(uc, 'id') || `UC-${i + 1}`,
      }))} />
    );
  }
  if (!executionId) return <p className="text-sm text-error">{t('Use cases are stored in the database: the execution id needed to read them is missing.', "Use cases stockés en base : identifiant d'exécution manquant pour les lire.")}</p>;
  if (error) return <p className="text-sm text-error">{t('Could not read the use cases:', 'Lecture des use cases impossible :')} {error}</p>;
  if (!items) return <p className="text-sm text-bone-4 flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> {t('Reading the use cases…', 'Lecture des use cases…')}</p>;
  const annonce = Number(data.total_ucs);
  return (
    <div className="space-y-3">
      <p className="text-xs text-bone-4">
        {t(
          `${items.length} use case${items.length > 1 ? 's' : ''} read from the database`,
          `${items.length} use case${items.length > 1 ? 's' : ''} lu${items.length > 1 ? 's' : ''} en base`,
        )}
        {Number.isFinite(annonce) && annonce !== items.length && (
          <span className="text-ochre">{t(` — the deliverable announces ${annonce}`, ` — le livrable en annonce ${annonce}`)}</span>
        )}
      </p>
      <GroupesBr items={items.map((it) => ({
        br: it.parent_ref || pickText(it.content || undefined, 'parent_br'),
        uc: it.parse_success ? it.content : null,
        raw: it.content_raw,
        id: it.item_id,
      }))} />
    </div>
  );
}

/** `research_analyst_uc_digest` : synthèse d'Emma, par BR. */
export function UcDigestView({ data }: { data: JsonObject }) {
  const { t } = useLang();
  const digest = isObject(data.digest) ? data.digest : data;
  const parBr = isObject(digest.by_requirement) ? digest.by_requirement : {};
  const clusters = isObject(data.clusters) ? asObjects(data.clusters.clusters) : [];
  const transverses = isObject(digest.cross_cutting_concerns) ? digest.cross_cutting_concerns : undefined;
  const recommandations = asArray(digest.recommendations);
  const volumes = isObject(digest.data_volume_estimates) ? digest.data_volume_estimates : undefined;
  const entrees = Object.entries(parBr).sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }));
  const connus = new Set(['by_requirement', 'cross_cutting_concerns', 'recommendations', 'data_volume_estimates',
    'artifact_id', 'title', 'generated_at', 'total_use_cases_analyzed', 'digest', 'clusters', 'digest_id', 'project_summary']);
  const extras = Object.fromEntries(Object.entries(digest).filter(([k]) => !connus.has(k)));

  return (
    <div className="space-y-4">
      {asText(digest.total_use_cases_analyzed) && (
        <p className="text-xs text-bone-4">{t(`${asText(digest.total_use_cases_analyzed)} use cases analysed · ${entrees.length} BR`, `${asText(digest.total_use_cases_analyzed)} use cases analysés · ${entrees.length} BR`)}</p>
      )}
      {entrees.length > 0 && (
        <div className="space-y-2">
          {entrees.map(([br, v]) => {
            const b = isObject(v) ? v : {};
            const champs = isObject(b.sf_fields)
              ? Object.entries(b.sf_fields).map(([o, fs]) => `${o} : ${asTextList(fs).join(', ')}`)
              : asTextList(b.sf_fields);
            return (
              <section key={br} className="bg-ink border border-bone/15 rounded-lg p-3" data-br={br}>
                <h5 className="text-sm">
                  <span className="font-mono text-brass mr-2">{br}</span>
                  <span className="text-bone-2">{pickText(b, 'title')}</span>
                  {asText(b.uc_count) && <span className="ml-2 text-xs text-bone-4">{asText(b.uc_count)} UC</span>}
                </h5>
                <div className="mt-2 grid md:grid-cols-2 gap-3">
                  <Bloc titre={t('Objects', 'Objets')}><Tags items={asTextList(b.sf_objects)} tone="indigo" /></Bloc>
                  {champs.length > 0 && <Bloc titre={t('Fields', 'Champs')}><Liste items={champs} /></Bloc>}
                  {asArray(b.automations).length > 0 && (
                    <Bloc titre={t('Automation', 'Automatisations')}><Liste items={asTextList(b.automations, 'type', 'purpose')} /></Bloc>
                  )}
                  {asArray(b.ui_components).length > 0 && (
                    <Bloc titre={t('Interface', 'Interface')}><Liste items={asTextList(b.ui_components, 'name', 'type', 'purpose')} /></Bloc>
                  )}
                </div>
                {asArray(b.key_acceptance_criteria).length > 0 && (
                  <div className="mt-2"><Bloc titre={t('Key acceptance criteria', "Critères d'acceptation clés")}><Liste items={criteres(b.key_acceptance_criteria, t)} /></Bloc></div>
                )}
              </section>
            );
          })}
        </div>
      )}
      {clusters.length > 0 && (
        <Bloc titre={t('Clusters', 'Regroupements (clusters)')}><ReadableValue value={clusters} depth={1} /></Bloc>
      )}
      {transverses && <Bloc titre={t('Cross-cutting concerns', 'Préoccupations transverses')}><ReadableValue value={transverses} depth={1} /></Bloc>}
      {recommandations.length > 0 && <Bloc titre={t('Recommendations', 'Recommandations')}><ReadableValue value={recommandations} depth={1} /></Bloc>}
      {volumes && <Bloc titre={t('Estimated data volumes', 'Volumétrie estimée')}><ReadableValue value={volumes} depth={1} /></Bloc>}
      {Object.keys(extras).length > 0 && <Bloc titre={t('Other information', 'Autres informations')}><ReadableValue value={extras} depth={1} /></Bloc>}
    </div>
  );
}
