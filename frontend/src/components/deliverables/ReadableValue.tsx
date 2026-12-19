/**
 * Repli lisible (UI adaptative, lot A) : rend n'importe quelle valeur JSON
 * sous forme de texte, listes, tableaux et paires clé/valeur, au lieu du JSON
 * brut. Sert aux sections que les rendus dédiés ne connaissent pas, et aux
 * champs inattendus d'une forme connue.
 */
import { createContext, useContext, useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { useLang } from '../../contexts/LangContext';
import { asText, humanize, isObject, type Json, type JsonObject } from './json';

type T = <V>(en: V, fr: V) => V;

/** Rendu étroit (panneau Détail, 340 px) : une liste d'objets devient des fiches empilées au lieu
 *  d'un tableau à colonnes, illisible à cette largeur (19/12/2026, GAP-001 du run 201). */
export const ReadableCompact = createContext(false);

const MAX_ROWS = 60;

function isScalar(v: Json): boolean {
  return v === null || ['string', 'number', 'boolean'].includes(typeof v);
}

function scalarText(v: Json, t: T): string {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'boolean') return v ? t('yes', 'oui') : t('no', 'non');
  return asText(v);
}

/** Colonnes d'un tableau d'objets : clés scalaires (ou listes de scalaires)
 * les plus fréquentes, au plus 6. */
function columnsOf(rows: JsonObject[]): string[] {
  const freq = new Map<string, number>();
  for (const r of rows.slice(0, 50)) {
    for (const [k, v] of Object.entries(r)) {
      const ok = isScalar(v) || (Array.isArray(v) && v.every(isScalar));
      if (ok) freq.set(k, (freq.get(k) || 0) + 1);
    }
  }
  return [...freq.entries()].sort((a, b) => b[1] - a[1]).slice(0, 6).map(([k]) => k);
}

function cellText(v: Json, t: T): string {
  if (Array.isArray(v)) return v.map((x) => scalarText(x, t)).join(', ');
  return scalarText(v, t);
}

function ObjectTable({ rows }: { rows: JsonObject[] }) {
  const { t } = useLang();
  const compact = useContext(ReadableCompact);
  const cols = columnsOf(rows);
  const [showAll, setShowAll] = useState(false);
  const shown = showAll ? rows : rows.slice(0, MAX_ROWS);
  if (compact) {
    // Fiches empilées : toutes les clés de chaque ligne, lues de haut en bas.
    return (
      <div className="space-y-2">
        {shown.map((r, i) => (
          <div key={i} className="border border-bone/10 rounded-md px-2.5 py-2 min-w-0">
            <dl className="grid grid-cols-[minmax(84px,max-content)_minmax(0,1fr)] gap-x-2.5 gap-y-1 text-xs m-0">
              {Object.entries(r).map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-bone-4 [overflow-wrap:anywhere]">{humanize(k)}</dt>
                  <dd className="m-0 min-w-0 text-bone-2 whitespace-pre-wrap [overflow-wrap:anywhere]">{cellText(v, t)}</dd>
                </div>
              ))}
            </dl>
          </div>
        ))}
        {rows.length > MAX_ROWS && (
          <button type="button" onClick={() => setShowAll((s) => !s)} className="text-xs text-brass hover:underline">
            {showAll ? t('Show less', 'Réduire') : t(`Show the next ${rows.length - MAX_ROWS} rows`, `Afficher les ${rows.length - MAX_ROWS} lignes suivantes`)}
          </button>
        )}
      </div>
    );
  }
  const hiddenKeys = new Set<string>();
  for (const r of rows) for (const k of Object.keys(r)) if (!cols.includes(k)) hiddenKeys.add(k);
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs border-collapse">
        <thead>
          <tr className="bg-ink-2 text-bone-4">
            {cols.map((c) => (
              <th key={c} className="text-left px-2 py-1.5 font-medium whitespace-nowrap">{humanize(c)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {shown.map((r, i) => (
            <tr key={i} className="border-t border-bone/10 align-top">
              {cols.map((c) => (
                <td key={c} className="px-2 py-1.5 text-bone-2 whitespace-pre-wrap">{cellText(r[c], t)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > MAX_ROWS && (
        <button type="button" onClick={() => setShowAll((s) => !s)} className="mt-1 text-xs text-brass hover:underline">
          {showAll ? t('Show less', 'Réduire') : t(`Show the next ${rows.length - MAX_ROWS} rows`, `Afficher les ${rows.length - MAX_ROWS} lignes suivantes`)}
        </button>
      )}
      {hiddenKeys.size > 0 && (
        <details className="mt-1">
          <summary className="text-[11px] text-bone-4 cursor-pointer">
            {t('Details not shown in the table:', 'Détails non tabulés :')} {[...hiddenKeys].map(humanize).join(', ')}
          </summary>
          <div className="mt-2 space-y-2">
            {rows.map((r, i) => {
              const rest = Object.fromEntries(Object.entries(r).filter(([k]) => hiddenKeys.has(k)));
              if (!Object.keys(rest).length) return null;
              const name = asText(r.name) || asText(r.api_name) || asText(r.id) || `#${i + 1}`;
              return (
                <div key={i} className="border-l border-bone/15 pl-2">
                  <p className="text-[11px] text-brass font-mono">{name}</p>
                  <ReadableValue value={rest} depth={2} />
                </div>
              );
            })}
          </div>
        </details>
      )}
    </div>
  );
}

function Section({ title, children, depth }: { title: string; children: React.ReactNode; depth: number }) {
  const [open, setOpen] = useState(depth < 1);
  return (
    <div className="border-l border-bone/10 pl-3">
      <button type="button" onClick={() => setOpen((o) => !o)} className="flex items-center gap-1 text-sm text-bone-3 hover:text-bone">
        {open ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
        {title}
      </button>
      {open && <div className="mt-1.5">{children}</div>}
    </div>
  );
}

export default function ReadableValue({ value, depth = 0 }: { value: Json; depth?: number }) {
  const { t } = useLang();
  if (isScalar(value) || value === undefined) {
    return <p className="text-sm text-bone-2 whitespace-pre-wrap">{scalarText(value ?? null, t)}</p>;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <p className="text-xs text-bone-4 italic">{t('(empty)', '(vide)')}</p>;
    if (value.every(isScalar)) {
      return (
        <ul className="list-disc pl-5 space-y-0.5 text-sm text-bone-2">
          {value.slice(0, 200).map((v, i) => <li key={i} className="whitespace-pre-wrap">{scalarText(v, t)}</li>)}
        </ul>
      );
    }
    if (value.every(isObject)) return <ObjectTable rows={value as JsonObject[]} />;
    return (
      <div className="space-y-2">
        {value.map((v, i) => <ReadableValue key={i} value={v} depth={depth + 1} />)}
      </div>
    );
  }
  if (isObject(value)) {
    const entries = Object.entries(value);
    const scalars = entries.filter(([, v]) => isScalar(v));
    const complex = entries.filter(([, v]) => !isScalar(v));
    return (
      <div className="space-y-2">
        {scalars.length > 0 && (
          <dl className="grid grid-cols-[minmax(120px,max-content)_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm">
            {scalars.map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-bone-4 [overflow-wrap:anywhere]">{humanize(k)}</dt>
                <dd className="min-w-0 text-bone-2 whitespace-pre-wrap [overflow-wrap:anywhere]">{scalarText(v, t)}</dd>
              </div>
            ))}
          </dl>
        )}
        {complex.map(([k, v]) => (
          <Section key={k} title={humanize(k)} depth={depth}>
            <ReadableValue value={v} depth={depth + 1} />
          </Section>
        ))}
      </div>
    );
  }
  return null;
}
