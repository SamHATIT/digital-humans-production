/**
 * Mission UI-S — petites pièces communes de l'écran de conversation, dans la
 * charte (ink / bone / brass, couleurs d'acte, Cormorant italique pour les noms
 * d'agents, Inter pour le texte, JetBrains Mono pour les repères) avec une
 * touche moderne : coins arrondis, pastilles, densité d'outil.
 */
import type { ReactNode } from 'react';
import { getAgentById } from '../lib/agents';
import { teinte } from './commun';
import { useLang } from '../contexts/LangContext';

export function Avatar({ agent, taille = 34 }: { agent: string | null; taille?: number }) {
  const a = getAgentById(agent);
  const c = teinte(agent);
  if (!a) {
    return (
      <span aria-hidden style={{ width: taille, height: taille }}
        className="shrink-0 rounded-full bg-ink-3 text-bone-3 flex items-center justify-center font-mono text-[11px]">?</span>
    );
  }
  return (
    <img aria-hidden src={`/avatars/small/${a.slug}.png`} alt="" style={{ width: taille, height: taille }}
      className={`shrink-0 rounded-full object-cover border ${c.bord} ${c.fond}`} />
  );
}

export function NomAgent({ agent, brut, suffixe }: { agent: string | null; brut?: string | null; suffixe?: ReactNode }) {
  const { t, lang } = useLang();
  const a = getAgentById(agent);
  return (
    <p className="m-0 leading-tight">
      <span className="font-serif italic text-[19px] text-bone">{a ? a.name[lang] : (brut || t('Unknown agent', 'Agent inconnu'))}</span>
      {a && <span className="text-bone-3 text-[12px]"> · {t(a.role.en.split(' · ')[0], a.role.fr.split(' · ')[0])}</span>}
      {suffixe}
    </p>
  );
}

export function Separateur({ children, id }: { children: ReactNode; id?: string }) {
  return (
    <div id={id} className="flex items-center gap-3 text-bone-3 font-mono text-[11px] tracking-[0.06em] uppercase scroll-mt-6">
      <span className="flex-1 h-px bg-[#232327]" />
      <span className="text-center">{children}</span>
      <span className="flex-1 h-px bg-[#232327]" />
    </div>
  );
}

type Variante = 'plein' | 'contour' | 'discret';
export function Bouton({ variante = 'contour', children, className = '', ...p }:
  { variante?: Variante } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  const v = {
    plein: 'bg-brass text-ink font-semibold hover:bg-[#E2C9A3] border border-brass',
    contour: 'border border-[#3A3A40] text-bone hover:border-bone-3',
    discret: 'border border-transparent text-bone-3 hover:text-bone',
  }[variante];
  return (
    <button type="button" {...p}
      className={`h-10 px-4 rounded-[10px] text-[14px] transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${v} ${className}`}>
      {children}
    </button>
  );
}

export function Carte({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`border border-[#2A2A2F] rounded-2xl bg-[#121214] p-[18px] flex flex-col gap-3.5 ${className}`}>{children}</div>;
}

export function Pastille({ children, ton = 'neutre' }: { children: ReactNode; ton?: 'neutre' | 'vert' | 'laiton' | 'rouge' | 'prune' }) {
  const c = {
    neutre: 'bg-ink-3 text-bone-3',
    vert: 'bg-[#1A2318] text-[#9CC294]',
    laiton: 'bg-[#2B2419] text-brass',
    rouge: 'bg-[#2A1517] text-[#E3A3A0]',
    prune: 'bg-[#2A2030] text-[#D9B8D3]',
  }[ton];
  return <span className={`inline-flex items-center px-2.5 py-1 rounded-full text-[12px] ${c}`}>{children}</span>;
}

/** Repli dit comme repli (S4) : la vue fixe existante, quand aucun écran dédié n'existe. */
export function MentionRepli() {
  const { t } = useLang();
  return (
    <p className="m-0 font-mono text-[11px] text-bone-4">
      {t('Fallback: the existing fixed view of this deliverable.', 'Repli : la vue fixe existante de ce livrable.')}
    </p>
  );
}

