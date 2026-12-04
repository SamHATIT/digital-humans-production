/**
 * UI adaptative, lot C — vues interactives d'une exécution :
 * carte des use cases d'Olivia (C1), schéma de Marcus (C2), couverture
 * d'Emma (C3). Route `/execution/:executionId/vues`.
 *
 * Lecture seule, routes existantes uniquement :
 * `GET /api/deliverables/executions/{id}/previews`, `GET /api/deliverables/{id}`,
 * `GET /api/deliverables/executions/{id}/use-cases`.
 *
 * L'état (vue, filtres, objet, écart ouvert) vit dans l'URL : chaque lien
 * entre vues est une URL, et le bouton « retour » du navigateur la défait.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Loader2 } from 'lucide-react';
import { api } from '../services/api';
import { useLang } from '../contexts/LangContext';
import { asObjects, asText, isObject, pickText, unwrap, type JsonObject } from '../components/deliverables/json';
import {
  choisirLivrables, ecartsEmma, ecartsMarcus, lireUcs, objetsDuModele,
  type UseCaseItem,
} from '../components/vues/modele';
import CarteUseCases from '../components/vues/CarteUseCases';
import SchemaInteractif from '../components/vues/SchemaInteractif';
import CouvertureEmma from '../components/vues/CouvertureEmma';
import type { Navigation } from '../components/vues/navigation';

type Vue = 'carte' | 'schema' | 'couverture';
const VUES: Vue[] = ['carte', 'schema', 'couverture'];

interface Donnees {
  items: UseCaseItem[] | null;
  annonce: unknown;
  conception: JsonObject | null;
  conceptionType: string;
  couverture: JsonObject | null;
  couverturesAutres: number;
  ecarts: JsonObject | null;
  titresBr: Record<string, string>;
  /** Erreurs de lecture, par livrable : affichées, jamais tues. */
  erreurs: string[];
}

async function livrable(id: number): Promise<{ type: string; data: JsonObject | null }> {
  const r = await api.get(`/api/deliverables/${id}`);
  const brut = typeof r === 'string' ? r : asText(r?.content);
  let parsed: unknown = null;
  try { parsed = JSON.parse(brut); } catch { parsed = null; }
  const { data, parseError } = unwrap(parsed);
  return { type: asText(r?.deliverable_type), data: parseError ? null : data };
}

function useDonnees(executionId: number) {
  const [d, setD] = useState<Donnees | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  useEffect(() => {
    let annule = false;
    (async () => {
      const erreurs: string[] = [];
      const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));
      const previews = await api.get(`/api/deliverables/executions/${executionId}/previews`);
      const choix = choisirLivrables(Array.isArray(previews) ? previews : previews?.deliverables || []);
      const lire = async (id: number | null, nom: string) => {
        if (id === null) return null;
        try { return (await livrable(id)).data; } catch (e) { erreurs.push(`${nom} : ${msg(e)}`); return null; }
      };
      const [items, ba, couverture, ecarts, exigences] = await Promise.all([
        choix.useCases === null ? Promise.resolve(null)
          : api.get(`/api/deliverables/executions/${executionId}/use-cases`)
            .then((r: { use_cases?: UseCaseItem[] }) => r?.use_cases || [])
            .catch((e: unknown) => { erreurs.push(`use cases : ${msg(e)}`); return null; }),
        lire(choix.useCases, 'ba_use_cases'),
        lire(choix.couverture, 'research_analyst_coverage_report'),
        lire(choix.ecarts, 'architect_gap_analysis'),
        lire(choix.exigences, 'pm_br_extraction'),
      ]);
      // Conception : la plus récente qui porte un modèle de données.
      let conception: JsonObject | null = null;
      let conceptionType = '';
      for (const id of choix.conceptions) {
        try {
          const l = await livrable(id);
          if (l.data && isObject(l.data.data_model)) { conception = l.data; conceptionType = l.type; break; }
          if (!conception && l.data) { conception = l.data; conceptionType = l.type; }
        } catch (e) { erreurs.push(`architect_solution_design #${id} : ${msg(e)}`); }
      }
      // UC en ligne (forme ancienne de ba_use_cases) : mêmes champs qu'en base.
      const enLigne: UseCaseItem[] | null = ba && asText(ba.storage) !== 'database-first' && asObjects(ba.use_cases).length
        ? asObjects(ba.use_cases).map((uc, i) => ({
          item_id: pickText(uc, 'id') || `UC-${i + 1}`, parent_ref: pickText(uc, 'parent_br') || null,
          item_type: 'use_case', parse_success: true, content: uc, content_raw: null,
        }))
        : null;
      const titresBr: Record<string, string> = {};
      for (const b of asObjects(exigences?.business_requirements ?? exigences?.requirements)) {
        const id = pickText(b, 'id', 'br_id');
        if (id) titresBr[id] = pickText(b, 'title', 'description');
      }
      if (!annule) {
        setD({
          items: enLigne ?? items, annonce: ba?.total_ucs, conception, conceptionType,
          couverture, couverturesAutres: choix.couverturesAutres, ecarts, titresBr, erreurs,
        });
      }
    })().catch((e: unknown) => { if (!annule) setErreur(e instanceof Error ? e.message : String(e)); });
    return () => { annule = true; };
  }, [executionId]);
  return { d, erreur };
}

export default function VuesInteractivesPage() {
  const { t } = useLang();
  const { executionId } = useParams<{ executionId: string }>();
  const id = Number(executionId);
  const [params, setParams] = useSearchParams();
  const { d, erreur } = useDonnees(id);

  const vue: Vue = VUES.includes(params.get('vue') as Vue) ? (params.get('vue') as Vue) : 'carte';
  const p = (k: string) => params.get(k) || undefined;

  const aller = useCallback((v: Vue, f: Record<string, string | undefined>) => {
    const n = new URLSearchParams({ vue: v });
    for (const [k, val] of Object.entries(f)) if (val) n.set(k, val);
    setParams(n);
    window.scrollTo({ top: 0 });
  }, [setParams]);
  const nav = useMemo<Navigation>(() => ({
    versCarte: (f) => aller('carte', { acteur: f.acteur, objet: f.objet, br: f.br, q: f.texte, uc: f.uc }),
    versSchema: (f) => aller('schema', { objet: f.objet, section: f.section }),
    versCouverture: (f) => aller('couverture', { ecart: f.ecart, br: f.br, source: f.source }),
  }), [aller]);

  const ucs = useMemo(() => lireUcs(d?.items || []), [d]);
  const dm = d?.conception && isObject(d.conception.data_model) ? d.conception.data_model : undefined;
  const objets = useMemo(() => objetsDuModele(dm), [dm]);
  const objetsDuSchema = useMemo(() => new Set(objets.map((o) => o.cle)), [objets]);
  const ctx = useMemo(() => ({ brDeUc: new Map(ucs.map((u) => [u.id, u.br])), objetsConnus: objets.map((o) => o.api) }), [ucs, objets]);
  const eEmma = useMemo(() => (d?.couverture ? ecartsEmma(d.couverture, ctx) : []), [d, ctx]);
  const eMarcus = useMemo(() => (d?.ecarts ? ecartsMarcus(d.ecarts, ctx) : []), [d, ctx]);
  const [fActeur, fObjet, fBr, fTexte] = [p('acteur'), p('objet'), p('br'), p('q')];
  const filtres = useMemo(() => ({ acteur: fActeur, objet: fObjet, br: fBr, texte: fTexte }), [fActeur, fObjet, fBr, fTexte]);

  const onglets: [Vue, string][] = [
    ['carte', t("Olivia's use case map", "Carte des use cases d'Olivia")],
    ['schema', t("Marcus's diagram", 'Schéma de Marcus')],
    ['couverture', t("Emma's coverage", "Couverture d'Emma")],
  ];

  return (
    <div className="max-w-[1400px] mx-auto px-4 md:px-6 py-6 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <Link to={`/execution/${id}/monitor`} className="inline-flex items-center gap-1 text-xs text-bone-4 hover:text-bone">
            <ArrowLeft className="w-3.5 h-3.5" /> {t('Back to the execution', "Retour à l'exécution")}
          </Link>
          <h1 className="text-2xl font-serif text-bone mt-1">{t(`Interactive views — execution ${id}`, `Vues interactives — exécution ${id}`)}</h1>
        </div>
      </div>
      <nav className="flex flex-wrap gap-1 border-b border-bone/10" aria-label={t('Views', 'Vues')}>
        {onglets.map(([v, libelle]) => (
          <button
            key={v}
            type="button"
            data-onglet={v}
            aria-current={vue === v ? 'page' : undefined}
            onClick={() => aller(v, {})}
            className={`px-3 py-2 text-sm -mb-px border-b-2 ${vue === v ? 'border-brass text-brass' : 'border-transparent text-bone-3 hover:text-bone'}`}
          >
            {libelle}
          </button>
        ))}
      </nav>

      {erreur ? (
        <p className="text-sm text-error">{t('Could not read the deliverables:', 'Lecture des livrables impossible :')} {erreur}</p>
      ) : !d ? (
        <p className="text-sm text-bone-4 flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> {t('Reading the deliverables…', 'Lecture des livrables…')}</p>
      ) : (
        <>
          {d.erreurs.length > 0 && (
            <div className="border border-error/40 bg-error/5 p-3 text-xs text-error">
              <p>{t('Some deliverables could not be read:', "Certains livrables n'ont pas pu être lus :")}</p>
              <ul className="list-disc pl-5">{d.erreurs.map((e) => <li key={e}>{e}</li>)}</ul>
            </div>
          )}
          {vue === 'carte' && (
            d.items === null
              ? <p className="text-sm text-bone-4 italic">{t("No use case deliverable from Olivia for this execution.", "Aucun livrable de use cases d'Olivia pour cette exécution.")}</p>
              : <CarteUseCases ucs={ucs} annonce={d.annonce} titresBr={d.titresBr} filtres={filtres} ucOuvert={p('uc') ?? null} nav={nav} objetsDuSchema={objetsDuSchema} />
          )}
          {vue === 'schema' && (
            d.conception
              ? (
                <>
                  <p className="text-[11px] text-bone-4">{t(`Source: ${d.conceptionType}`, `Source : ${d.conceptionType}`)}</p>
                  <SchemaInteractif conception={d.conception} ucs={ucs} objet={p('objet') ?? null} section={p('section') ?? null} nav={nav} />
                </>
              )
              : <p className="text-sm text-bone-4 italic">{t("No solution design from Marcus for this execution.", 'Aucune conception de Marcus pour cette exécution.')}</p>
          )}
          {vue === 'couverture' && (
            <CouvertureEmma
              couverture={d.couverture}
              ecartsEmma={eEmma}
              ecartsMarcus={eMarcus}
              ucs={ucs}
              titresBr={d.titresBr}
              objetsDuSchema={objetsDuSchema}
              ecartOuvert={p('ecart') ?? null}
              brChoisie={p('br') ?? null}
              source={p('source') === 'emma' || p('source') === 'marcus' ? (p('source') as 'emma' | 'marcus') : null}
              nav={nav}
              autresRapports={d.couverturesAutres}
            />
          )}
        </>
      )}
    </div>
  );
}
