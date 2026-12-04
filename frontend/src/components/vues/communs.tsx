/**
 * Éléments communs des vues interactives (lot C) : panneau latéral, badge de
 * sévérité, bouton-lien vers une autre vue.
 */
import { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { useLang } from '../../contexts/LangContext';
import type { Severite } from './modele';
import { libelleSeverite, TON_SEVERITE } from './libelles';

/** Panneau latéral : ouvert par-dessus la vue, qui reste en place derrière
 * (on ne quitte pas la carte ni le schéma). Échap ferme. */
export function Panneau({ titre, onFermer, children, etiquette }: {
  titre: React.ReactNode; onFermer: () => void; children: React.ReactNode; etiquette: string;
}) {
  const { t } = useLang();
  useEffect(() => {
    const f = (e: KeyboardEvent) => { if (e.key === 'Escape') onFermer(); };
    window.addEventListener('keydown', f);
    return () => window.removeEventListener('keydown', f);
  }, [onFermer]);
  return (
    <aside
      role="dialog"
      aria-label={etiquette}
      data-panneau
      className="fixed top-0 right-0 bottom-0 z-[90] w-full max-w-[520px] bg-ink-2 border-l border-bone/15 shadow-2xl flex flex-col"
    >
      <div className="flex items-start justify-between gap-3 px-4 py-3 border-b border-bone/10">
        <div className="min-w-0 text-sm text-bone">{titre}</div>
        <button
          type="button"
          onClick={onFermer}
          className="shrink-0 inline-flex items-center gap-1 px-2 py-1 text-[11px] text-bone-3 hover:text-bone border border-bone/15"
        >
          <X className="w-3.5 h-3.5" /> {t('Close', 'Fermer')}
        </button>
      </div>
      <div className="flex-1 overflow-y-auto p-4 space-y-4">{children}</div>
    </aside>
  );
}

export function BadgeSeverite({ s }: { s: Severite }) {
  const { t } = useLang();
  return (
    <span className={`inline-block px-1.5 py-0.5 rounded border text-[10px] uppercase tracking-wide whitespace-nowrap ${TON_SEVERITE[s]}`}>
      {libelleSeverite(s, t)}
    </span>
  );
}

/** Lien vers une autre vue (bouton : la navigation passe par l'URL). */
export function LienVue({ onClick, children, titre }: { onClick: () => void; children: React.ReactNode; titre?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={titre}
      className="inline-flex items-center gap-1 px-1.5 py-0.5 whitespace-nowrap shrink-0 rounded border border-brass/30 bg-brass/5 text-[11px] font-mono text-brass hover:bg-brass/15 hover:border-brass/60"
    >
      {children}
    </button>
  );
}

export function Rubrique({ titre, children }: { titre: string; children: React.ReactNode }) {
  return (
    <section>
      <h4 className="text-[11px] uppercase tracking-wide text-bone-4 mb-1.5">{titre}</h4>
      {children}
    </section>
  );
}

/** Texte long (rôle d'un objet décrit par Marcus) : début visible, suite à la demande. */
export function TexteLong({ texte, limite = 320 }: { texte: string; limite?: number }) {
  const { t } = useLang();
  const [tout, setTout] = useState(false);
  if (texte.length <= limite) return <p className="text-sm text-bone-2 whitespace-pre-wrap">{texte}</p>;
  return (
    <div>
      <p className="text-sm text-bone-2 whitespace-pre-wrap">{tout ? texte : `${texte.slice(0, limite).trimEnd()}…`}</p>
      <button type="button" onClick={() => setTout((x) => !x)} className="mt-1 text-[11px] text-brass hover:underline">
        {tout ? t('Show less', 'Réduire') : t('Read more', 'Lire la suite')}
      </button>
    </div>
  );
}
