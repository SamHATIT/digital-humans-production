/**
 * Mission UI-S (05/12/2026) — l'écran d'exécution devient la conversation.
 * Route `/execution/:executionId/monitor` (remplace l'écran « théâtre »).
 *
 * « Le principal écran est une fenêtre de chat avec éventuellement les lignes
 * d'activité de l'agent […] et la possibilité pour le client d'engager le
 * dialogue s'il le souhaite. Inutile de compliquer les choses. » (Sam, 05/12)
 *
 * - en-tête mince : projet, exécution, modèle en cours, durée, crédits ;
 * - une seule colonne d'actes, cliquable (S1) ;
 * - au centre, selon `choisirMode` : le fil (défaut), l'atelier (gros
 *   livrable ouvert à la demande, S5) ou la salle (portes BR et architecture, S6) ;
 * - panneau de détail à droite seulement au clic sur un élément.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { api, executions } from '../services/api';
import { useLang } from '../contexts/LangContext';
import { findAgentByLabel, getAgentById } from '../lib/agents';
import { withFallbackNotice } from '../lib/opusConsent.ts';
import { canRetryExecution, failureAction, readFailureReason } from '../lib/executionFailure';
import LangToggle from '../components/layout/LangToggle';
import AiDisclosureBanner from '../components/AiDisclosureBanner';
import ValidationGatePanel from '../components/ValidationGatePanel';
import type { EvenementInterface } from '../openui/MessageOpenUI';
import { useStudio } from '../studio/donnees';
import { construireActes, formatDuree, instant, type Acte, type Transition } from '../studio/logique/actes';
import { familleEnTete, libelleFamille, lignesParActe, modeleEnTete } from '../studio/logique/activite';
import { construireFil, livrableMontre, type MessageFil } from '../studio/logique/fil';
import { choisirMode, type DocumentAtelier } from '../studio/logique/mode';
import { TEXTES_ATELIER, modeAtelier } from '../studio/logique/atelier';
import { TEXTES_PORTE } from '../studio/logique/revueCas';
import ColonneActes from '../studio/ColonneActes';
import Fil from '../studio/Fil';
import ZoneSaisie from '../studio/ZoneSaisie';
import PanneauDetail from '../studio/PanneauDetail';
import Atelier from '../studio/Atelier';
import Salle from '../studio/Salle';
import CarteConsentementOpus from '../studio/CarteConsentement';
import RelanceWbs from '../studio/RelanceWbs';
import { relanceWbsProposee } from '../studio/logique/relanceWbs';
import { messagesDeReponseChat } from '../studio/logique/propositions';
import { Avatar, Bouton, NomAgent } from '../studio/ui';
import { StudioContext, type ContexteStudio, type Detail } from '../studio/commun';

const DERNIER = (livrables: { id: number; type: string; at: string | null }[], test: (t: string) => boolean) =>
  [...livrables].filter((l) => test(l.type)).sort((a, b) => (a.at || '').localeCompare(b.at || '')).at(-1)?.id ?? null;

/** Portes ouvertes, pour le mode de l'atelier (mission porte des cas d'usage, §0.6). */
const PORTES = (status: string) => ({
  architecture: status === 'waiting_architecture_validation',
  casUsage: status === 'waiting_use_case_validation',
});

export default function StudioExecutionPage() {
  const { executionId } = useParams<{ executionId: string }>();
  const id = Number(executionId);
  const { t, lang } = useLang();
  const navigate = useNavigate();
  const s = useStudio(id);
  const { progress, activite, livrables, messages, setMessages } = s;

  const [atelier, setAtelier] = useState<DocumentAtelier | null>(null);
  const [salleQuittee, setSalleQuittee] = useState(false);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [brouillon, setBrouillon] = useState('');
  const [envoiEnCours, setEnvoi] = useState(false);
  const [erreurEnvoi, setErreurEnvoi] = useState<string | null>(null);
  const [acteChoisi, setActeChoisi] = useState<string | null>(null);
  const [participant, setParticipant] = useState<string | null>(null);
  const [porte, setPorte] = useState<unknown>(null);
  const [maintenant, setMaintenant] = useState(() => Date.now());
  const finRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!s.live) return;
    const h = setInterval(() => setMaintenant(Date.now()), 10000);
    return () => clearInterval(h);
  }, [s.live]);

  const status = (progress?.status || '').toLowerCase();
  // Une nouvelle porte rouvre la salle, même si le client avait quitté la précédente.
  useEffect(() => { setSalleQuittee(false); }, [status]);

  const transitions: Transition[] = useMemo(() => (activite?.evenements || [])
    .filter((e) => e.type === 'etat')
    .map((e) => ({ at: (e as { at: string }).at, de: (e as { de: string | null }).de, vers: (e as { vers: string | null }).vers })), [activite]);
  const actes = useMemo(() => construireActes(progress || {}, transitions), [progress, transitions]);
  const groupes = useMemo(() => lignesParActe(activite?.evenements || [], transitions, activite?.en_cours || [], lang),
    [activite, transitions, lang]);
  const entrees = useMemo(() => construireFil({ transitions, statut: progress || {}, livrables, messages, activite: groupes }),
    [transitions, progress, livrables, messages, groupes]);

  // Comme une conversation : on arrive au bas du fil et on y reste tant que le
  // client ne remonte pas (les écrans de livrable se chargent après le texte).
  const epingle = useRef(true);

  const acteCourant = actes.find((a) => a.etat === 'en_cours' || a.etat === 'porte');
  const agentEnCours = activite?.en_cours?.find((c) => c.agent)?.agent
    ?? findAgentByLabel(progress?.agent_progress?.find((a) => /running|in_progress/i.test(a.status))?.agent_name)?.id
    ?? acteCourant?.agents[0] ?? null;
  const ids = useMemo(() => ({
    br: DERNIER(livrables, (x) => x === 'pm_br_extraction'),
    couverture: DERNIER(livrables, (x) => x === 'research_analyst_coverage_report'),
    conception: DERNIER(livrables, (x) => /^architect_solution_design(_revised|_rev\d+)?$/.test(x)),
  }), [livrables]);

  // Portes génériques (experts, SDS, BUILD) : panneau existant, dans le fil.
  useEffect(() => {
    if (['waiting_expert_validation', 'waiting_sds_validation', 'waiting_build_validation'].includes(status)) {
      executions.getValidationGate(id).then((d) => setPorte(d?.pending || null)).catch(() => setPorte(null));
    } else setPorte(null);
  }, [status, id]);

  const envoyer = useCallback(async (texte: string, agent: string, options?: { livrableId?: number }) => {
    const maintenantIso = new Date().toISOString();
    epingle.current = true;
    setMessages((m) => [...m, { role: 'user', agent, contenu: texte, at: maintenantIso }]);
    setEnvoi(true);
    setErreurEnvoi(null);
    try {
      const r = await api.post(`/api/pm-orchestrator/executions/${id}/chat`, {
        message: texte, agent_id: agent, langue_interface: lang,
        ...(options?.livrableId ? { deliverable_id: options.livrableId } : {}),
      });
      // G1 : la réponse de l'agent, puis, s'il y a lieu, la carte de demande de changement.
      setMessages((m) => [...m, ...messagesDeReponseChat(r, agent, new Date().toISOString(),
        (texte) => withFallbackNotice(texte, r))]);
    } catch (e) {
      setErreurEnvoi(e instanceof Error ? e.message : String(e));
    } finally {
      setEnvoi(false);
    }
  }, [id, lang, setMessages]);

  const surEvenement = useCallback(async (m: MessageFil, e: EvenementInterface) => {
    if (m.id === undefined || envoiEnCours) return;
    setMessages((liste) => [
      ...liste.map((x) => (x.id === m.id && x.agent === m.agent ? { ...x, reponseUi: e.message, reponseContexte: e.context } : x)),
      { role: 'user', agent: m.agent, contenu: e.message, at: new Date().toISOString(), format: 'openui_action', contexte: e.context },
    ]);
    setEnvoi(true);
    setErreurEnvoi(null);
    try {
      const r = await api.post(`/api/pm-orchestrator/executions/${id}/chat/action`, {
        agent_id: m.agent, message_id: m.id, message: e.message, context: e.context, langue_interface: lang,
      });
      setMessages((liste) => [...liste, { role: 'assistant', agent: m.agent, id: r?.message_id, format: r?.format,
        at: new Date().toISOString(), contenu: withFallbackNotice(r?.response || '', r) }]);
    } catch (err) {
      setMessages((liste) => liste.map((x) => (x.id === m.id && x.agent === m.agent ? { ...x, reponseUi: null, reponseContexte: null } : x)));
      setErreurEnvoi(err instanceof Error ? err.message : String(err));
    } finally {
      setEnvoi(false);
    }
  }, [envoiEnCours, id, lang, setMessages]);

  const rafraichirPage = s.refresh;
  const ctx: ContexteStudio = useMemo(() => ({
    executionId: id,
    projectId: progress?.project_id ?? null,
    agentEnCours,
    envoyer,
    preparer: (texte: string) => setBrouillon(texte),
    ouvrirDetail: (d: Detail) => setDetail(d),
    ouvrirAtelier: (doc) => { setAtelier(doc); setSalleQuittee(true); },
    envoiEnCours,
    statut: status,
    etat: progress?.execution_state ?? null,
    rafraichir: () => { void rafraichirPage(); },
  }), [id, progress?.project_id, agentEnCours, envoyer, envoiEnCours, status, progress?.execution_state, rafraichirPage]);

  const choix = choisirMode({ status, atelier, salleQuittee });
  const filPret = entrees.length > 0;
  useEffect(() => {
    const lacher = () => {
      epingle.current = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 80;
    };
    const lacherVraiment = () => requestAnimationFrame(lacher);
    window.addEventListener('wheel', lacherVraiment, { passive: true });
    window.addEventListener('touchmove', lacherVraiment, { passive: true });
    window.addEventListener('keydown', lacherVraiment);
    // L'atelier et la salle s'ouvrent en haut, pas à la position laissée par le fil.
    if (choix.mode !== 'fil') window.scrollTo({ top: 0 });
    const corps = finRef.current?.parentElement;
    const obs = corps ? new ResizeObserver(() => {
      if (epingle.current) window.scrollTo({ top: document.documentElement.scrollHeight });
    }) : null;
    if (corps) obs?.observe(corps);
    return () => {
      window.removeEventListener('wheel', lacherVraiment);
      window.removeEventListener('touchmove', lacherVraiment);
      window.removeEventListener('keydown', lacherVraiment);
      obs?.disconnect();
    };
  }, [filPret, choix.mode]);

  const choisirActe = (a: Acte) => {
    epingle.current = false;
    setActeChoisi(a.cle);
    setAtelier(null);
    if (status.startsWith('waiting_')) setSalleQuittee(true);
    const livrable = [...livrables].filter((l) => livrableMontre(l.type) === a.cle)
      .sort((x, y) => (x.at || '').localeCompare(y.at || '')).at(-1);
    if (livrable && a.etat === 'fait') setDetail({ type: 'livrable', id: livrable.id, livrableType: livrable.type });
    requestAnimationFrame(() => document.getElementById(`acte-${a.cle}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' }));
  };

  if (s.isInitialLoading) {
    return (
      <div className="bg-ink min-h-screen flex items-center justify-center">
        <Loader2 className="w-6 h-6 text-brass animate-spin" />
      </div>
    );
  }
  if (s.error && !progress) {
    return <div className="bg-ink min-h-screen flex items-center justify-center text-error p-6">{s.error}</div>;
  }

  // En-tête : modèle en cours (dernier appel journalisé), durée (machine d'état), crédits (mesurés).
  const modele = modeleEnTete(activite?.evenements || []);
  const debut = transitions[0]?.at;
  const finExec = s.live ? null : transitions.at(-1)?.at;
  const duree = debut ? ((finExec ? instant(finExec) : maintenant) - instant(debut)) / 1000 : null;
  const echec = readFailureReason(progress);
  const secours = failureAction(echec);
  const nomCible = getAgentById(agentEnCours)?.name[lang];

  const messagesDe = (agents: string[], depuis?: string | null) => messages
    .filter((m) => agents.includes(m.agent) && (!depuis || !m.at || instant(m.at) >= instant(depuis)))
    .sort((a, b) => (a.at ? instant(a.at) : Infinity) - (b.at ? instant(b.at) : Infinity));

  const conversationCompacte = (agent: string, entete: React.ReactNode, depuis?: string | null) => (
    <>
      <div className="flex-1 overflow-y-auto p-[18px] flex flex-col gap-4">
        {entete}
        <Fil entrees={messagesDe([agent], depuis).map((m) => ({ type: 'message' as const, acte: null, message: m, at: m.at }))}
          actes={actes} brLivrableId={ids.br} envoiEnCours={envoiEnCours} onEvenement={surEvenement}
          executionId={id} onProposition={s.lireMessages} />
        {envoiEnCours && <p className="text-[13px] text-bone-3 m-0">{t('Writing…', 'Rédige…')}</p>}
      </div>
      <div className="p-3.5 border-t border-[#1F1F23]">
        <ZoneSaisie brouillon={brouillon} setBrouillon={setBrouillon} livrables={livrables} enDirect={s.live} compacte agentParDefaut={agent} />
        {erreurEnvoi && <p className="m-0 mt-1 text-error text-[12px]" role="alert">{erreurEnvoi}</p>}
      </div>
    </>
  );

  return (
    <StudioContext.Provider value={ctx}>
      <div className="bg-ink text-bone min-h-screen font-sans text-[14px]" data-testid="studio">
        <header className="h-[52px] sticky top-0 z-30 bg-ink flex items-center gap-4 lg:gap-5 px-4 lg:px-5 border-b border-[#232327]">
          <Link to="/" className="font-serif italic text-[22px] text-bone shrink-0">Digital·Humans</Link>
          <span className="text-bone-3 hidden sm:inline">/</span>
          <span className="font-medium truncate hidden sm:inline">{s.projet?.name ?? '…'}</span>
          <span className="font-mono text-[11px] text-bone-3 tracking-[0.06em] shrink-0 hidden md:inline">SDS · {t('RUN', 'EXÉCUTION')} {id}</span>
          <div className="flex-1" />
          {modele && (
            <span className="font-mono text-[12px] text-bone-3 hidden md:inline" title={s.live ? t('Model in use', 'Modèle en cours') : t('Last model used', 'Dernier modèle utilisé')}>
              {s.live ? '' : `${t('last', 'dernier')} : `}{libelleFamille(familleEnTete(activite?.evenements || []), lang === 'fr' ? 'fr' : 'en')}
            </span>
          )}
          {duree !== null && <span className="font-mono text-[12px] text-bone-3 hidden sm:inline">{formatDuree(duree, lang)}</span>}
          <span className="font-mono text-[12px] text-brass shrink-0" title={s.erreurs.credits}>
            {s.credits !== null ? `${s.credits.toLocaleString(lang === 'fr' ? 'fr-FR' : 'en-US')} ${t('credits', 'crédits')}` : s.erreurs.credits ? t('credits ?', 'crédits ?') : ''}
          </span>
          <LangToggle className="hidden md:inline-flex" />
        </header>

        <ColonneActesMobileEtBureau actes={actes} choisi={acteChoisi} onChoisir={choisirActe} maintenant={maintenant}>
          {choix.mode === 'salle' && progress ? (
            <Salle document={choix.document} progress={progress} onQuitter={() => { setSalleQuittee(true); void s.refresh(); }}
              participant={participant ?? (choix.document === 'architecture' ? 'architect' : 'pm')}
              onParticipant={setParticipant}
              discussion={conversationCompacte(participant ?? (choix.document === 'architecture' ? 'architect' : 'pm'),
                <p className="m-0 text-[12px] text-bone-3">{t('Discussion with the agents in the room.', 'Discussion avec les agents de la salle.')}</p>,
                acteCourant?.debut)} />
          ) : choix.mode === 'atelier' ? (
            <Atelier document={choix.document} ids={ids} onDocument={setAtelier} onFermer={() => setAtelier(null)}
              conversation={conversationCompacte({ cas: 'ba', exigences: 'pm', conception: 'architect' }[choix.document],
                <div className="flex gap-3"><Avatar agent={{ cas: 'ba', exigences: 'pm', conception: 'architect' }[choix.document]} taille={32} />
                  <div><NomAgent agent={{ cas: 'ba', exigences: 'pm', conception: 'architect' }[choix.document]} />
                    <p className="m-0 mt-1 text-[13px] text-bone-3">{(modeAtelier(choix.document, PORTES(status)) !== 'decision' ? TEXTES_ATELIER.conversationRemarque
                      : choix.document === 'cas' ? TEXTES_PORTE.conversationDecision : TEXTES_ATELIER.conversationDecision)[lang]}</p></div></div>)} />
          ) : (
            <main className="flex-1 min-w-0 flex flex-col">
              <div className="flex-1 w-full max-w-[820px] mx-auto px-4 lg:px-6 pt-7 pb-3 flex flex-col gap-[22px]">
                <AiDisclosureBanner />
                {s.erreurs.activite && (
                  <p className="m-0 text-[12px] text-warning" role="status">
                    {t('Activity unavailable', 'Activité indisponible')} ({s.erreurs.activite}) — {t('the thread shows deliverables and messages only.', 'le fil ne montre que les livrables et les messages.')}
                  </p>
                )}
                <Fil entrees={entrees} actes={actes} brLivrableId={ids.br} envoiEnCours={envoiEnCours} onEvenement={surEvenement}
                  executionId={id} onProposition={s.lireMessages}
                  apres={<>
                    {/* Sur une exécution terminée, il n'y a plus d'appel à consentir. */}
                    {(s.live || status.startsWith('waiting_')) && (
                      <CarteConsentementOpus executionId={id} conso={s.conso} onDecision={s.lireCompteurs} />
                    )}
                    {(status === 'waiting_br_validation' || status === 'waiting_architecture_validation') && salleQuittee && (
                      <div className="flex gap-3.5">
                        <Avatar agent="pm" />
                        <div className="flex flex-col gap-2.5">
                          <NomAgent agent="pm" />
                          <p className="m-0 text-bone-2">{status === 'waiting_br_validation'
                            ? t('The requirements await your validation before Olivia starts.', 'Les exigences attendent votre validation avant qu’Olivia ne commence.')
                            : t('The architecture awaits your validation.', 'L’architecture attend votre validation.')}</p>
                          <div><Bouton variante="plein" onClick={() => { setSalleQuittee(false); setAtelier(null); }}>{t('Enter the review room', 'Entrer dans la salle de revue')}</Bouton></div>
                        </div>
                      </div>
                    )}
                    {porte !== null && progress && (
                      <ValidationGatePanel executionId={id} pending={porte as never} onResume={() => { setPorte(null); void s.refresh(); }} />
                    )}
                    {status === 'failed' && (
                      <div className="flex gap-3.5" data-testid="echec">
                        <Avatar agent="pm" />
                        <div className="flex flex-col gap-2.5">
                          <NomAgent agent="pm" />
                          <p className="m-0 text-bone-2">{t('The run was interrupted.', 'L’exécution a été interrompue.')}{echec?.message ? ` ${echec.message}` : ''}</p>
                          <div className="flex gap-2 flex-wrap">
                            {secours && <Bouton variante="plein" onClick={() => navigate(secours.href)}>{t(secours.label.en, secours.label.fr)}</Bouton>}
                            {canRetryExecution(progress) && <Bouton onClick={() => void executions.retry(id).then(() => s.refresh())}>{t('Retry the act', 'Rejouer l’acte')}</Bouton>}
                          </div>
                        </div>
                      </div>
                    )}
                    {relanceWbsProposee(progress) && (
                      <RelanceWbs relancer={() => executions.relancerWbs(id)} onLancee={() => void s.refresh()} />
                    )}
                    {envoiEnCours && <p className="m-0 text-[13px] text-bone-3">{nomCible ?? ''} {t('is writing…', 'rédige…')}</p>}
                  </>} />
                <div ref={finRef} />
              </div>
              <div className="sticky bottom-0 z-20 bg-ink border-t border-[#1C1C20] pt-3 shadow-[0_-18px_24px_-8px_#0A0A0B]">
                <div className="w-full max-w-[820px] mx-auto px-4 lg:px-6 pb-5">
                  <ZoneSaisie brouillon={brouillon} setBrouillon={setBrouillon} livrables={livrables} enDirect={s.live} />
                  {erreurEnvoi && <p className="m-0 mt-1.5 text-error text-[12px]" role="alert">{erreurEnvoi}</p>}
                </div>
              </div>
            </main>
          )}
          {detail && <PanneauDetail detail={detail} ids={ids} onFermer={() => setDetail(null)} />}
        </ColonneActesMobileEtBureau>
      </div>
    </StudioContext.Provider>
  );
}

function ColonneActesMobileEtBureau({ actes, choisi, onChoisir, maintenant, children }: {
  actes: Acte[]; choisi: string | null; onChoisir: (a: Acte) => void; maintenant: number; children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col lg:flex-row">
      <ColonneActes actes={actes} choisi={choisi} onChoisir={onChoisir} maintenant={maintenant} />
      {children}
    </div>
  );
}
