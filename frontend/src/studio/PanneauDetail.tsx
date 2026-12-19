/**
 * Mission UI-S — panneau de détail à droite, seulement au clic sur un élément
 * (cas, exigence, écart, décision, livrable). Contenu lu dans le livrable réel,
 * rendu par la vue lisible existante (`ReadableValue`, lot A).
 */
import { X } from 'lucide-react';
import { useLang } from '../contexts/LangContext';
import ReadableValue, { ReadableCompact } from '../components/deliverables/ReadableValue';
import { asObjects, isObject, pickText, type JsonObject } from '../components/deliverables/json';
import { useLivrable } from './donnees';
import { libelleLivrable } from './logique/activite';
import { useStudioCtx, useUcs, type Detail } from './commun';

function Ligne({ k, v }: { k: string; v: React.ReactNode }) {
  return (<><dt className="text-bone-3">{k}</dt><dd className="m-0 break-words">{v || '—'}</dd></>);
}

function Corps({ d, ids }: { d: Detail; ids: Record<string, number | null> }) {
  const { t, lang } = useLang();
  const ctx = useStudioCtx();
  const listeCas = d.type === 'livrable' && d.livrableType === 'ba_use_cases';
  const { ucs } = useUcs(ctx.executionId, d.type === 'uc' || listeCas);
  const idLivrable = d.type === 'br' ? ids.br : d.type === 'ecart' ? ids.couverture : d.type === 'decision' ? ids.conception
    : d.type === 'livrable' ? d.id : null;
  const { data, erreur } = useLivrable(idLivrable);
  if (erreur) return <p className="text-error text-[13px]">{erreur}</p>;

  if (d.type === 'uc') {
    const u = ucs?.find((x) => x.id === d.id);
    if (!u) return <p className="text-bone-3 text-[13px]">{ucs ? t('Use case not found.', 'Cas introuvable.') : '…'}</p>;
    return (
      <>
        <p className="m-0 font-mono text-[12px] text-brass">{u.id}</p>
        <p className="m-0 font-semibold leading-snug">{u.titre}</p>
        <dl className="m-0 grid grid-cols-[84px_1fr] gap-x-2.5 gap-y-2 text-[13px] leading-snug">
          <Ligne k={t('Requirement', 'Exigence')} v={u.br} />
          <Ligne k={t('Actor', 'Acteur')} v={u.acteur} />
          <Ligne k={t('Objects', 'Objets')} v={u.objets.join(', ')} />
        </dl>
        {u.contenu && <div className="text-[13px]"><ReadableValue value={u.contenu} /></div>}
      </>
    );
  }
  let element: JsonObject | undefined;
  if (d.type === 'br') element = asObjects(data?.business_requirements).find((b) => pickText(b, 'id') === d.id);
  if (d.type === 'ecart') element = asObjects(data?.critical_gaps).find((g) => pickText(g, 'id') === d.id);
  if (d.type === 'decision') {
    const dm = isObject(data?.data_model) ? data!.data_model as JsonObject : undefined;
    element = asObjects(dm?.architecture_decisions).find((x) => pickText(x, 'id') === d.id);
  }
  // Le livrable des cas d'usage n'est qu'un pointeur vers deliverable_items :
  // on montre les cas eux-mêmes, chacun ouvrable.
  if (listeCas) {
    return (
      <>
        <p className="m-0 font-semibold">{libelleLivrable(d.livrableType, lang)}</p>
        <p className="m-0 text-[12px] text-bone-3">{ucs ? t(`${ucs.length} use cases`, `${ucs.length} cas d’usage`) : '…'}</p>
        <ul className="m-0 p-0 list-none flex flex-col gap-1">
          {(ucs || []).map((u) => (
            <li key={u.id}>
              <button type="button" onClick={() => ctx.ouvrirDetail({ type: 'uc', id: u.id })}
                className="w-full text-left flex gap-2 items-baseline py-1 hover:text-bone text-bone-2">
                <span className="font-mono text-[11px] text-brass shrink-0">{u.id}</span>
                <span className="text-[13px] leading-snug">{u.titre}</span>
              </button>
            </li>
          ))}
        </ul>
      </>
    );
  }
  if (d.type === 'livrable') {
    return (
      <>
        <p className="m-0 font-semibold">{libelleLivrable(d.livrableType, lang)}</p>
        {data ? <div className="text-[13px]"><ReadableValue value={data} /></div> : <p className="text-bone-3">…</p>}
      </>
    );
  }
  if (!data) return <p className="text-bone-3">…</p>;
  if (!element) return <p className="text-bone-3 text-[13px]">{t('Element not found in the deliverable.', 'Élément introuvable dans le livrable.')}</p>;
  return (
    <>
      <p className="m-0 font-mono text-[12px] text-brass">{d.id}</p>
      <p className="m-0 font-semibold leading-snug">{pickText(element, 'title', 'topic', 'what_is_missing')}</p>
      <div className="text-[13px]"><ReadableValue value={element} /></div>
    </>
  );
}

export default function PanneauDetail({ detail, ids, onFermer }: { detail: Detail; ids: Record<string, number | null>; onFermer: () => void }) {
  const { t } = useLang();
  return (
    <aside aria-label={t('Detail', 'Détail')} data-testid="panneau-detail"
      className="fixed inset-0 z-40 bg-ink lg:static lg:z-auto lg:w-[340px] lg:shrink-0 border-l border-[#232327] p-5 flex flex-col gap-3.5 overflow-y-auto lg:h-[calc(100vh-52px)] lg:sticky lg:top-[52px]">
      <div className="flex justify-between items-center">
        <span className="font-mono text-[11px] tracking-[0.08em] text-bone-3 uppercase">{t('Detail', 'Détail')}</span>
        <button type="button" aria-label={t('Close the detail', 'Fermer le détail')} onClick={onFermer} className="text-bone-3 hover:text-bone">
          <X className="w-4 h-4" />
        </button>
      </div>
      <ReadableCompact.Provider value={true}>
        <Corps d={detail} ids={ids} />
      </ReadableCompact.Provider>
    </aside>
  );
}
