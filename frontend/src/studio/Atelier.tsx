/**
 * Mission UI-S, S5 — l'atelier (maquette Atelier) : la conversation à gauche,
 * le gros livrable ouvert à droite comme espace de travail — tableau filtrable
 * des cas d'usage, des exigences, des décisions de la conception — avec des
 * gestes (valider, annoter, demander une reprise) qui partent dans le fil comme
 * messages à l'agent. L'état de chaque ligne est relu dans ces messages.
 */
import { useMemo, useState } from 'react';
import { X } from 'lucide-react';
import { useLang } from '../contexts/LangContext';
import { getAgentById } from '../lib/agents';
import { useLivrable } from './donnees';
import { ecranDecisions, ecranExigences } from './logique/ecrans';
import { etatsAtelier, phraseGeste, type EtatLigne, type Geste } from './logique/atelier';
import type { DocumentAtelier } from './logique/mode';
import type { MessageFil } from './logique/fil';
import { Bouton } from './ui';
import { libelleCategorie, useStudioCtx, useUcs } from './commun';

interface Ligne { id: string; titre: string; colonne: string; categorie: string; recherche: string }

const AGENT_DOC: Record<DocumentAtelier, string> = { cas: 'ba', exigences: 'pm', conception: 'architect' };

const ETAT_UI: Record<EtatLigne | 'a_revoir', { fr: string; en: string; c: string }> = {
  valide: { fr: '✓ validé', en: '✓ validated', c: 'text-[#9CC294]' },
  annote: { fr: '● annoté', en: '● annotated', c: 'text-brass' },
  reprise: { fr: 'reprise demandée', en: 'rework asked', c: 'text-[#D9B8D3]' },
  a_revoir: { fr: 'à revoir', en: 'to review', c: 'text-bone-3' },
};

export default function Atelier({ document, ids, messages, onDocument, onFermer, conversation }: {
  document: DocumentAtelier;
  ids: Record<string, number | null>;
  messages: MessageFil[];
  onDocument: (d: DocumentAtelier) => void;
  onFermer: () => void;
  conversation: React.ReactNode;
}) {
  const { t, lang } = useLang();
  const ctx = useStudioCtx();
  const [filtre, setFiltre] = useState('');
  const [categorie, setCategorie] = useState<string | null>(null);
  const [choisie, setChoisie] = useState<string | null>(null);
  const { ucs } = useUcs(ctx.executionId);
  const br = useLivrable(ids.br);
  const conception = useLivrable(ids.conception);
  const exig = useMemo(() => ecranExigences(br.data), [br.data]);
  const decisions = useMemo(() => ecranDecisions(conception.data).decisions, [conception.data]);
  const agent = AGENT_DOC[document];
  const etats = useMemo(() => etatsAtelier(messages, agent), [messages, agent]);

  const catDeBr = useMemo(() => new Map(exig.exigences.map((e) => [e.id, e.categorie])), [exig]);
  const lignes: Ligne[] = useMemo(() => {
    if (document === 'cas') {
      return (ucs || []).map((u) => ({ id: u.id, titre: u.titre, colonne: u.acteur, categorie: catDeBr.get(u.br) || '',
        recherche: `${u.id} ${u.br} ${u.titre} ${u.acteur} ${u.objets.join(' ')}` }));
    }
    if (document === 'exigences') {
      return exig.exigences.map((e) => ({ id: e.id, titre: e.titre, colonne: e.priorite, categorie: e.categorie,
        recherche: `${e.id} ${e.titre} ${e.description} ${e.categorie}` }));
    }
    return decisions.map((d) => ({ id: d.id, titre: d.sujet, colonne: '', categorie: '', recherche: `${d.id} ${d.sujet} ${d.decision}` }));
  }, [document, ucs, exig, decisions, catDeBr]);

  const categories = useMemo(() => {
    const n = new Map<string, number>();
    for (const l of lignes) if (l.categorie) n.set(l.categorie, (n.get(l.categorie) || 0) + 1);
    return [...n].sort((a, b) => b[1] - a[1]);
  }, [lignes]);
  const plat = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  const visibles = lignes.filter((l) => (!categorie || l.categorie === categorie)
    && plat(filtre).split(/\s+/).filter(Boolean).every((m) => plat(l.recherche).includes(m)));
  const compte = { valide: 0, annote: 0, reprise: 0 };
  for (const l of lignes) { const e = etats.get(l.id); if (e) compte[e] += 1; }
  const aRevoir = lignes.length - compte.valide - compte.annote - compte.reprise;

  const geste = (g: Geste, id: string) => {
    const nom = getAgentById(agent)?.name.fr ?? '';
    if (g === 'valider') void ctx.envoyer(phraseGeste('valider', id, lang), agent);
    else ctx.preparer(`@${nom} ${phraseGeste(g, id, lang)} `);
  };
  const tousTitre = { cas: t('Validate the use cases', 'Valider les cas d’usage'), exigences: t('Validate the requirements', 'Valider les exigences'), conception: t('Validate the design', 'Valider la conception') }[document];
  const onglets: [DocumentAtelier, string][] = [
    ['cas', `${t('Use cases', 'Cas d’usage')} · ${ucs?.length ?? '…'}`],
    ['exigences', `${t('Requirements', 'Exigences')} · ${exig.total || '…'}`],
    ['conception', `${t('Design decisions', 'Décisions de conception')} · ${decisions.length || '…'}`],
  ];

  return (
    <div className="flex flex-col lg:flex-row flex-1 min-w-0" data-testid="atelier">
      <section aria-label={t('Conversation', 'Conversation')}
        className="lg:w-[460px] lg:shrink-0 border-r border-[#1F1F23] flex flex-col min-h-0 lg:h-[calc(100vh-52px)] lg:sticky lg:top-[52px] order-2 lg:order-1">
        {conversation}
      </section>
      <section aria-label={t('Workspace', 'Espace de travail')} className="flex-1 min-w-0 flex flex-col bg-[#0D0D0F] order-1 lg:order-2">
        <header className="min-h-14 flex items-center gap-1 px-4 border-b border-[#1F1F23] flex-wrap py-2">
          {onglets.map(([k, l]) => (
            <button key={k} type="button" onClick={() => { onDocument(k); setCategorie(null); setChoisie(null); }}
              className={`h-[34px] px-3 rounded-lg text-[14px] ${document === k ? 'bg-ink-3 text-bone' : 'text-bone-3 hover:text-bone'}`}>{l}</button>
          ))}
          <div className="flex-1" />
          <span className="text-[12px] text-bone-3" data-testid="compte-atelier">
            {compte.valide} {t('validated', 'validés')} · {compte.annote} {t('annotated', 'annotés')} · {compte.reprise} {t('rework', 'reprises')} · {aRevoir} {t('to review', 'à revoir')}
          </span>
          <button type="button" onClick={onFermer} aria-label={t('Close the workshop', 'Fermer l’atelier')} className="ml-2 text-bone-3 hover:text-bone"><X className="w-4 h-4" /></button>
        </header>
        <div className="p-4 flex gap-2 flex-wrap items-center">
          <label htmlFor="filtre-atelier" className="text-[12px] text-bone-3">{t('Filter', 'Filtrer')}</label>
          <input id="filtre-atelier" value={filtre} onChange={(e) => setFiltre(e.target.value)}
            placeholder={t('BR-018, actor, keyword…', 'BR-018, acteur, mot-clé…')}
            className="h-[34px] w-60 rounded-[10px] border border-[#2A2A2F] bg-[#141416] text-bone px-3 outline-none focus:border-bone-4" />
          {categories.map(([c, n]) => (
            <button key={c} type="button" onClick={() => setCategorie(categorie === c ? null : c)}
              className={`px-2.5 py-1.5 rounded-full border text-[12px] ${categorie === c ? 'border-[#5A4357] text-[#D9B8D3]' : 'border-[#2A2A2F] text-bone-3'}`}>
              {libelleCategorie(c, lang)} · {n}
            </button>
          ))}
        </div>
        <div className="px-4 pb-4 overflow-x-auto">
          <div className="min-w-[640px] border border-[#1F1F23] rounded-[14px] overflow-hidden" role="table">
            <div role="row" className="grid grid-cols-[110px_minmax(0,1fr)_170px_130px] gap-3 px-3.5 py-2.5 bg-[#141416] font-mono text-[11px] tracking-[0.06em] text-bone-3 uppercase">
              <span>{document === 'cas' ? t('Case', 'Cas') : 'ID'}</span><span>{t('Title', 'Titre')}</span>
              <span>{document === 'cas' ? t('Actor', 'Acteur') : document === 'exigences' ? t('Priority', 'Priorité') : ''}</span><span>{t('State', 'État')}</span>
            </div>
            {visibles.map((l) => {
              const e = etats.get(l.id) ?? 'a_revoir';
              const ouverte = choisie === l.id;
              return (
                <div key={l.id} role="row" className={`border-t border-[#1A1A1D] ${ouverte ? 'bg-[#1A1519]' : ''}`}>
                  <button type="button" onClick={() => setChoisie(ouverte ? null : l.id)}
                    className="w-full text-left grid grid-cols-[110px_minmax(0,1fr)_170px_130px] gap-3 px-3.5 py-3 items-center hover:bg-[#151517]">
                    <span className="font-mono text-[12px] text-brass">{l.id}</span>
                    <span className="leading-snug">{l.titre}</span>
                    <span className="text-[13px] text-bone-3 truncate">{l.colonne}</span>
                    <span className={`text-[12px] ${ETAT_UI[e].c}`}>{ETAT_UI[e][lang]}</span>
                  </button>
                  {ouverte && (
                    <div className="flex gap-2 flex-wrap px-3.5 pb-3">
                      <Bouton variante="plein" className="h-9" disabled={ctx.envoiEnCours} onClick={() => geste('valider', l.id)}>{t('Validate', 'Valider')}</Bouton>
                      <Bouton className="h-9" onClick={() => geste('annoter', l.id)}>{t('Annotate', 'Annoter')}</Bouton>
                      <Bouton className="h-9" onClick={() => geste('reprendre', l.id)}>{t('Ask for a rework', 'Demander une reprise')}</Bouton>
                      <Bouton variante="discret" className="h-9" onClick={() => ctx.ouvrirDetail(
                        document === 'cas' ? { type: 'uc', id: l.id } : document === 'exigences' ? { type: 'br', id: l.id } : { type: 'decision', id: l.id })}>
                        {t('Detail', 'Détail')}
                      </Bouton>
                    </div>
                  )}
                </div>
              );
            })}
            {visibles.length === 0 && <p className="px-3.5 py-4 text-bone-3 text-[13px]">{lignes.length ? t('No row matches the filter.', 'Aucune ligne ne correspond au filtre.') : t('Reading…', 'Lecture…')}</p>}
          </div>
        </div>
        <div className="mt-auto px-4 py-3.5 border-t border-[#1F1F23] flex gap-2.5 items-center flex-wrap">
          <span className="text-[13px] text-bone-3">{t('When everything suits you:', 'Quand tout vous convient :')}</span>
          <Bouton variante="plein" disabled={ctx.envoiEnCours}
            onClick={() => void ctx.envoyer(t(`I validate all ${lignes.length} rows of the workshop (${document}).`, `Je valide l’ensemble : ${lignes.length} lignes (${{ cas: 'cas d’usage', exigences: 'exigences', conception: 'décisions de conception' }[document]}).`), agent)}>
            {tousTitre}
          </Bouton>
          <Bouton onClick={onFermer}>{t('Back to the thread', 'Revenir au fil')}</Bouton>
        </div>
      </section>
    </div>
  );
}
