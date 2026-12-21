/**
 * Mission UI-S — le fil : la fenêtre principale est une conversation.
 * Séparateur par acte, message de l'agent avec l'écran de son livrable, lignes
 * d'activité repliables (événements réels), questions du client et réponses
 * des agents (texte, ou écran du catalogue OpenUI pour Sophie et Marcus).
 */
import { useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { useLang } from '../contexts/LangContext';
import { getAgentById } from '../lib/agents';
import { renderInlineMarkdown } from '../lib/safeMarkdown';
import MessageOpenUI, { type EvenementInterface } from '../openui/MessageOpenUI';
import { ACTES, formatDuree, instant, type Acte } from './logique/actes';
import type { EntreeFil, MessageFil } from './logique/fil';
import type { GroupeActivite } from './logique/activite';
import EcranLivrable from './Ecrans';
import CarteDemandeChangement from './CarteDemandeChangement';
import CarteRevueCas from './CarteRevueCas';
import { Avatar, NomAgent, Separateur } from './ui';
import { agentDuLivrable, heure } from './commun';

const MD = {
  code: 'px-1 py-0.5 bg-ink-3 text-brass-2 text-[12px] font-mono rounded',
  strong: 'text-bone font-semibold',
  em: 'text-bone-2',
};

function TexteSeparateur({ acte }: { acte: Acte }) {
  const { t, lang } = useLang();
  const noms = acte.agents.map((a) => getAgentById(a)?.name[lang]).filter(Boolean).join(', ');
  const fin = acte.etat === 'fait' && acte.fin ? heure(acte.fin, lang)
    : acte.etat === 'en_cours' ? t('now', 'en cours') : acte.etat === 'porte' ? t('awaiting you', 'vous attend') : '';
  return <>{t('Act', 'Acte')} {acte.numero} · {t(acte.titre.en, acte.titre.fr)} · {noms} · {heure(acte.debut, lang)}{fin ? ` → ${fin}` : ''}</>;
}

export function LignesActivite({ groupe, ouvertParDefaut }: { groupe: GroupeActivite; ouvertParDefaut: boolean }) {
  const { t, lang } = useLang();
  const [ouvert, setOuvert] = useState(ouvertParDefaut);
  const duree = groupe.debut && groupe.fin ? (instant(groupe.fin) - instant(groupe.debut)) / 1000 : null;
  const enCours = groupe.lignes.some((l) => l.signe === 'en_cours');
  return (
    <div className="border-l border-[#33333A] pl-3.5 py-0.5 flex flex-col gap-2" data-testid="lignes-activite">
      <button type="button" onClick={() => setOuvert((v) => !v)} aria-expanded={ouvert}
        className="self-start inline-flex items-center gap-1 text-bone-3 text-[13px] hover:text-bone">
        {t('Activity', 'Activité')} · {groupe.lignes.length} {t(groupe.lignes.length > 1 ? 'steps' : 'step', groupe.lignes.length > 1 ? 'étapes' : 'étape')}
        {duree !== null && ` · ${formatDuree(duree, lang)}`}
        {enCours && <span className="ml-1 w-1.5 h-1.5 rounded-full bg-brass animate-pulse" aria-hidden />}
        {ouvert ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
      </button>
      {ouvert && groupe.lignes.map((l, i) => (
        <div key={i} className="flex gap-2.5 font-mono text-[12px] leading-normal">
          <span className={`shrink-0 w-3.5 ${l.signe === 'fait' ? 'text-[#7FA878]' : l.signe === 'echec' ? 'text-error' : 'text-brass'}`}>
            {l.signe === 'fait' ? '✓' : l.signe === 'echec' ? '✕' : '◌'}
          </span>
          <span className="min-w-0">
            <span className={l.signe === 'en_cours' ? 'text-bone' : 'text-bone-3'}>{l.texte}{l.signe === 'en_cours' ? '…' : ''}</span>
            {l.detail && <span className="block text-bone-4 break-words">{l.detail}{l.at ? ` · ${heure(l.at, lang)}` : ''}</span>}
          </span>
        </div>
      ))}
    </div>
  );
}

function BulleClient({ m }: { m: MessageFil }) {
  const { lang } = useLang();
  const a = getAgentById(m.agent);
  return (
    <div className="flex justify-end" data-testid="message-client">
      <div className="max-w-[520px] bg-[#1C1C1F] border border-[#2C2C31] rounded-xl rounded-br px-3.5 py-3 leading-relaxed">
        <span className="block text-[11px] font-mono text-bone-4 mb-1">→ @{a ? a.name[lang] : m.agent}{m.at ? ` · ${heure(m.at, lang)}` : ''}</span>
        <span className="whitespace-pre-wrap break-words">{m.contenu}</span>
      </div>
    </div>
  );
}

function MessageAgent({ m, verrouille, onEvenement, executionId, onProposition }: {
  m: MessageFil; verrouille: boolean; onEvenement: (m: MessageFil, e: EvenementInterface) => void;
  executionId?: number; onProposition?: () => void;
}) {
  const { lang } = useLang();
  return (
    <div className="flex gap-3.5" data-testid="message-agent">
      <Avatar agent={m.agent} />
      <div className="flex flex-col gap-2.5 min-w-0 flex-1">
        <NomAgent agent={m.agent} suffixe={m.at ? <span className="text-bone-4 text-[12px]"> · {heure(m.at, lang)}</span> : null} />
        {m.format === 'proposition_cr' && executionId !== undefined ? (
          <CarteDemandeChangement executionId={executionId} proposition={m.proposition} onDecision={() => onProposition?.()} />
        ) : m.format === 'proposition_uc' ? (
          <CarteRevueCas proposition={m.proposition} onDecision={() => onProposition?.()} />
        ) : m.format === 'openui' ? (
          <MessageOpenUI contenu={m.contenu} verrouille={verrouille || !!m.reponseUi} reponse={m.reponseUi}
            contexteReponse={m.reponseContexte} classesMarkdown={MD} onEvenement={(e) => onEvenement(m, e)} />
        ) : (
          <p className="m-0 leading-relaxed text-bone-2 whitespace-pre-wrap break-words">{renderInlineMarkdown(m.contenu, MD)}</p>
        )}
      </div>
    </div>
  );
}

export default function Fil({ entrees, actes, brLivrableId, envoiEnCours, onEvenement, apres, executionId, onProposition }: {
  entrees: EntreeFil[];
  actes: Acte[];
  brLivrableId: number | null;
  envoiEnCours: boolean;
  onEvenement: (m: MessageFil, e: EvenementInterface) => void;
  apres?: React.ReactNode;
  /** G1 : carte de demande de changement (décision envoyée, puis fil relu). */
  executionId?: number;
  onProposition?: () => void;
}) {
  const { lang } = useLang();
  return (
    <div className="flex flex-col gap-[22px]">
      {entrees.map((e, i) => {
        if (e.type === 'separateur') {
          const a = actes.find((x) => x.cle === e.acte) ?? { ...ACTES.find((x) => x.cle === e.acte)!, etat: 'fait', debut: e.at, fin: null, dureeS: null, portes: 0 } as Acte;
          return <Separateur key={`s-${e.acte}`} id={`acte-${e.acte}`}><TexteSeparateur acte={a} /></Separateur>;
        }
        if (e.type === 'livrable') {
          const agent = agentDuLivrable(e.livrableType);
          return (
            <div key={`l-${e.livrableId}`} id={`livrable-${e.livrableId}`} className="flex gap-3.5 scroll-mt-6" data-testid="livrable-fil" data-type={e.livrableType}>
              <Avatar agent={agent} />
              <div className="flex flex-col gap-2.5 min-w-0 flex-1">
                <NomAgent agent={agent} suffixe={e.at ? <span className="text-bone-4 text-[12px]"> · {heure(e.at, lang)}</span> : null} />
                <EcranLivrable id={e.livrableId} type={e.livrableType} brLivrableId={brLivrableId} />
              </div>
            </div>
          );
        }
        if (e.type === 'activite') {
          const g = e.groupe;
          const enCours = g.lignes.some((l) => l.signe === 'en_cours');
          return (
            <div key={`a-${i}`} className="flex gap-3.5">
              <Avatar agent={g.agent} />
              <div className="flex flex-col gap-2.5 min-w-0 flex-1">
                <NomAgent agent={g.agent} brut={g.agentBrut} suffixe={enCours ? <span className="text-brass text-[12px]"> · {lang === 'fr' ? 'en cours' : 'working'}</span> : null} />
                <LignesActivite groupe={g} ouvertParDefaut={enCours} />
              </div>
            </div>
          );
        }
        const m = e.message;
        return m.role === 'user'
          ? <BulleClient key={`m-${m.id ?? i}`} m={m} />
          : <MessageAgent key={`m-${m.id ?? i}`} m={m} verrouille={envoiEnCours} onEvenement={onEvenement}
              executionId={executionId} onProposition={onProposition} />;
      })}
      {apres}
    </div>
  );
}
