/**
 * Mission UI-S, S1 — une seule colonne d'actes, cliquable : un acte terminé
 * ramène le fil à cet acte et ouvre son livrable ; l'acte en cours est signalé.
 * Sous 1024 px, la colonne devient une rangée de pastilles (maquette Fil).
 */
import { useLang } from '../contexts/LangContext';
import { getAgentById } from '../lib/agents';
import { formatDuree, instant, type Acte } from './logique/actes';

function signe(a: Acte, i: number) {
  return a.etat === 'fait' ? '✓' : a.etat === 'en_cours' ? '●' : a.etat === 'porte' ? '!' : a.etat === 'echec' ? '✕' : String(i + 1);
}

const PASTILLE: Record<Acte['etat'], string> = {
  fait: 'bg-[#1E2A1D] text-[#9CC294]',
  en_cours: 'bg-plum text-ink',
  porte: 'bg-warning text-ink',
  echec: 'bg-error text-ink',
  a_venir: 'bg-ink-3 text-bone-3',
};

export default function ColonneActes({ actes, choisi, onChoisir, maintenant }: {
  actes: Acte[];
  choisi: string | null;
  onChoisir: (a: Acte) => void;
  maintenant: number;
}) {
  const { t, lang } = useLang();
  const detail = (a: Acte) => {
    const noms = a.agents.map((x) => getAgentById(x)?.name[lang]).filter(Boolean).join(', ');
    if (a.etat === 'fait') return a.dureeS !== null ? formatDuree(a.dureeS, lang) : t('done', 'terminé');
    if (a.etat === 'en_cours') return `${t('in progress', 'en cours')}${a.debut ? ` · ${formatDuree((maintenant - instant(a.debut)) / 1000, lang)}` : ''}`;
    if (a.etat === 'porte') return t('awaiting your validation', 'attend votre validation');
    if (a.etat === 'echec') return t('interrupted', 'interrompu');
    return noms;
  };
  const titre = (a: Acte) => {
    const noms = a.agents.length === 1 ? ` · ${getAgentById(a.agents[0])?.name[lang] ?? ''}` : '';
    return `${t(a.titre.en, a.titre.fr)}${noms}`;
  };
  const cliquable = (a: Acte) => a.etat !== 'a_venir';

  return (
    <>
      <nav aria-label={t('Acts of the run', 'Actes de l’exécution')}
        className="hidden lg:flex flex-col gap-1 w-[260px] shrink-0 border-r border-[#232327] px-3 py-5 sticky top-[52px] h-[calc(100vh-52px)] overflow-y-auto">
        <p className="mx-2 mb-3 font-mono text-[11px] tracking-[0.08em] text-bone-3 uppercase">{t('The score', 'La partition')}</p>
        {actes.map((a, i) => (
          <button key={a.cle} type="button" disabled={!cliquable(a)} onClick={() => onChoisir(a)}
            aria-current={a.etat === 'en_cours' || a.etat === 'porte' ? 'step' : undefined}
            data-testid={`acte-${a.cle}`} data-etat={a.etat}
            className={`flex gap-3 items-start text-left p-2.5 rounded-lg border w-full transition-colors ${
              a.etat === 'en_cours' || a.etat === 'porte' ? 'border-[#5A4357] bg-[#1D171D]'
                : choisi === a.cle ? 'border-[#33333A] bg-ink-2' : 'border-transparent hover:bg-ink-2'} disabled:cursor-default disabled:hover:bg-transparent`}>
            <span className={`w-[22px] h-[22px] shrink-0 rounded-full flex items-center justify-center font-mono text-[11px] ${PASTILLE[a.etat]}`}>{signe(a, i)}</span>
            <span className="flex flex-col gap-0.5 min-w-0">
              <span className={`font-medium ${a.etat === 'a_venir' ? 'text-bone-3' : 'text-bone'}`}>{titre(a)}</span>
              <span className="text-[12px] text-bone-3">{detail(a)}</span>
            </span>
          </button>
        ))}
        <div className="flex-1" />
        <p className="mx-2 mt-4 text-[12px] leading-normal text-bone-3">
          {t('Click a finished act to reread its thread and deliverable.', 'Cliquez un acte terminé pour relire son fil et son livrable.')}
        </p>
      </nav>
      <nav aria-label={t('Acts of the run', 'Actes de l’exécution')} className="lg:hidden flex gap-1.5 overflow-x-auto px-4 py-2.5 border-b border-[#232327]">
        {actes.map((a, i) => (
          <button key={a.cle} type="button" disabled={!cliquable(a)} onClick={() => onChoisir(a)}
            className={`h-8 px-3 rounded-full border text-[12px] whitespace-nowrap shrink-0 ${
              a.etat === 'en_cours' || a.etat === 'porte' ? 'border-plum bg-[#2A2030] text-bone'
                : a.etat === 'fait' ? 'border-[#24331F] bg-[#141C12] text-[#9CC294]' : 'border-[#26262A] text-bone-3'}`}>
            {signe(a, i)} {t(a.titre.en, a.titre.fr)}
          </button>
        ))}
      </nav>
    </>
  );
}
