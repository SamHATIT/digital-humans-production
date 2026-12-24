/**
 * Mission UI-S, S6 — la salle aux portes de validation (maquette Salle) :
 * participants à gauche, document au centre avec avis élément par élément,
 * discussion à droite avec les agents concernés, valider / demander une
 * révision. Réutilise ce qui marche : `ArchitectureReviewPanel` (porte
 * d'architecture, validation élément par élément du lot A, `resume`
 * approve/revise) et `ElementReview` + `validate-all` + `resume` (porte des
 * exigences, comme `BRValidationPage`).
 */
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useLang } from '../contexts/LangContext';
import { api, executions } from '../services/api';
import { STUDIO_ENSEMBLE, getAgentById } from '../lib/agents';
import ArchitectureReviewPanel from '../components/ArchitectureReviewPanel';
import ChoixCasParExigence from '../components/ChoixCasParExigence';
import type { NombreCas } from '../lib/casParExigence';
import { ElementReview, ReviewProvider } from '../components/deliverables/review';
import { annotationsAEnvoyer, compterRevue, restreindre, useReviewState, type Annotation } from '../components/deliverables/reviewState';
import type { ExecutionProgress } from '../hooks/useExecutionStream';
import type { DocumentSalle } from './logique/mode';
import { TEXTES_ATELIER } from './logique/atelier';
import { useRevueAtelier } from './donnees';
import { Avatar, Bouton, Pastille } from './ui';
import { libelleCategorie, teinte, useStudioCtx } from './commun';

interface BrServeur { id: number; br_id: string; category?: string; requirement?: string; priority?: string; status?: string }

const PRESENTS: Record<DocumentSalle, { agent: string; etat: [string, string] }[]> = {
  architecture: [
    { agent: 'architect', etat: ['answers', 'répond'] },
    { agent: 'research_analyst', etat: ['follows coverage', 'suit la couverture'] },
    { agent: 'pm', etat: ['in the background', 'en retrait'] },
  ],
  exigences: [
    { agent: 'pm', etat: ['answers', 'répond'] },
    { agent: 'ba', etat: ['will write the use cases', 'rédigera les cas d’usage'] },
  ],
};

function SalleExigences({ projectId, onFait }: { projectId: number; onFait: () => void }) {
  const { t, lang } = useLang();
  const ctx = useStudioCtx();
  const review = useReviewState();
  const [brs, setBrs] = useState<BrServeur[] | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [enCours, setEnCours] = useState(false);
  const [casParExigence, setCasParExigence] = useState<NombreCas | null>(null);
  useEffect(() => {
    api.get(`/api/br/${projectId}`).then((d: { brs?: BrServeur[] }) => setBrs(d?.brs || []))
      .catch((e: unknown) => setErreur(e instanceof Error ? e.message : String(e)));
  }, [projectId]);
  const ids = useMemo(() => (brs || []).map((b) => b.br_id), [brs]);
  const c = compterRevue(review, ids);
  const valider = async () => {
    const { annotations, incompletes } = annotationsAEnvoyer(restreindre(review, ids));
    if (incompletes.length) {
      setErreur(t(`Missing comment for: ${incompletes.join(', ')}`, `Commentaire manquant pour : ${incompletes.join(', ')}`));
      return;
    }
    setEnCours(true);
    setErreur(null);
    try {
      await api.post(`/api/br/${projectId}/validate-all`);
      await executions.resume(ctx.executionId, undefined, annotations as Annotation[], casParExigence);
      onFait();
    } catch (e) {
      setErreur(e instanceof Error ? e.message : String(e));
    } finally {
      setEnCours(false);
    }
  };
  return (
    <ReviewProvider state={review}>
      <div className="flex items-center gap-3 flex-wrap">
        <p className="m-0 font-mono text-[11px] tracking-[0.08em] text-bone-3 uppercase">{t('Business requirements', 'Exigences métier')} · {ids.length}</p>
        <span className="text-[12px] text-bone-3">{c.ok} OK · {c.aModifier} {t('to change', 'à modifier')} · {c.sansAvis} {t('not reviewed', 'sans avis')}</span>
        <div className="flex-1" />
        <Link to={`/br-validation/${projectId}?executionId=${ctx.executionId}`} className="text-[13px] text-brass hover:underline">
          {t('Edit, add or delete requirements', 'Modifier, ajouter ou supprimer des exigences')}
        </Link>
      </div>
      {erreur && <p className="m-0 text-error text-[13px]" role="alert">{erreur}</p>}
      <div className="flex flex-col gap-2">
        {(brs || []).map((b) => (
          <div key={b.id} className="border border-[#1F1F23] rounded-xl p-3.5 flex flex-col gap-2 bg-[#121214]">
            <div className="flex gap-3 items-baseline">
              <span className="font-mono text-[12px] text-brass">{b.br_id}</span>
              {b.category && <span className="text-[12px] text-bone-3">{libelleCategorie(b.category, lang)}</span>}
              {b.priority && <span className="text-[12px] text-bone-4">{b.priority}</span>}
            </div>
            <p className="m-0 leading-relaxed">{b.requirement}</p>
            <ElementReview elementId={b.br_id} type="business_requirement" label={t('For Olivia:', 'Pour Olivia :')} />
          </div>
        ))}
        {!brs && !erreur && <p className="text-bone-3">…</p>}
      </div>
      {brs && <ChoixCasParExigence executionId={ctx.executionId} nbExigences={ids.length} choix={casParExigence} onChoix={setCasParExigence} />}
      <div className="flex gap-2.5 sticky bottom-0 py-3 bg-[#0D0D0F]">
        <Bouton variante="plein" disabled={enCours || !brs} onClick={() => void valider()}>{t('Validate the requirements', 'Valider les exigences')}</Bouton>
      </div>
    </ReviewProvider>
  );
}

export default function Salle({ document, progress, onQuitter, discussion, onParticipant, participant }: {
  document: DocumentSalle;
  progress: ExecutionProgress;
  onQuitter: () => void;
  discussion: React.ReactNode;
  participant: string;
  onParticipant: (agent: string) => void;
}) {
  const { t, lang } = useLang();
  const ctx = useStudioCtx();
  const [invites, setInvites] = useState<string[]>([]);
  const [invitation, setInvitation] = useState(false);
  const [action, setAction] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const revueAtelier = useRevueAtelier(ctx.executionId, document === 'architecture');
  const presents = [...PRESENTS[document], ...invites.map((a) => ({ agent: a, etat: ['invited', 'invité'] as [string, string] }))];
  const research = progress.agent_progress?.find((a) => a.agent_name?.includes('Emma') || a.agent_name?.includes('Research'));
  const extra = research?.extra_data;
  const ouverts = document === 'architecture' ? (extra?.critical_gaps?.length ?? null) : null;

  const architecture = async (act: 'approve_architecture' | 'revise_architecture', annotations?: Annotation[]) => {
    setAction(true);
    setErreur(null);
    try {
      await executions.resume(ctx.executionId, act, annotations);
      onQuitter();
    } catch (e) {
      setErreur(e instanceof Error ? e.message : String(e));
    } finally {
      setAction(false);
    }
  };

  return (
    <div className="flex flex-col flex-1 min-w-0" data-testid="salle" data-document={document}>
      <div className="min-h-14 flex items-center gap-4 px-5 border-b border-[#1F1F23] flex-wrap py-2">
        <Pastille ton="prune">
          {document === 'architecture' ? t('Architecture review', 'Revue de l’architecture') : t('Requirements review', 'Revue des exigences')}
          {ouverts !== null ? ` · ${ouverts} ${t('open points', 'points ouverts')}` : ''}
        </Pastille>
        <span className="text-[13px] text-bone-3">{t('The run waits for your decision.', 'L’exécution attend votre décision.')}</span>
        <div className="flex-1" />
        <Bouton variante="discret" onClick={onQuitter}>{t('Back to the thread', 'Revenir au fil')}</Bouton>
      </div>
      <div className="flex flex-col xl:flex-row flex-1 min-w-0">
        <aside aria-label={t('Participants', 'Participants')} className="xl:w-[220px] xl:shrink-0 border-r border-[#1F1F23] px-3.5 py-4 flex xl:flex-col gap-1.5 flex-wrap">
          <p className="w-full m-0 mx-1.5 mb-2 font-mono text-[11px] tracking-[0.08em] text-bone-3 uppercase">{t('In the room', 'Dans la salle')}</p>
          <div className="flex items-center gap-2.5 px-1.5 py-2 rounded-[10px]">
            <span className="w-[30px] h-[30px] rounded-[10px] bg-[#2B2419] text-brass flex items-center justify-center font-semibold text-[13px]">{t('Y', 'V')}</span>
            <span className="flex flex-col"><span>{t('You', 'Vous')}</span><span className="text-[12px] text-bone-3">{t('owner', 'propriétaire')}</span></span>
          </div>
          {presents.map((p) => (
            <button key={p.agent} type="button" onClick={() => onParticipant(p.agent)}
              className={`flex items-center gap-2.5 px-1.5 py-2 rounded-[10px] text-left ${participant === p.agent ? 'bg-ink-2' : 'hover:bg-ink-2'}`}>
              <Avatar agent={p.agent} taille={30} />
              <span className="flex flex-col">
                <span className={teinte(p.agent).texte}>{getAgentById(p.agent)?.name[lang]}</span>
                <span className="text-[12px] text-bone-3">{t(p.etat[0], p.etat[1])}</span>
              </span>
            </button>
          ))}
          <p className="w-full m-0 mx-1.5 mt-3 mb-2 font-mono text-[11px] tracking-[0.08em] text-bone-3 uppercase">{t('Invite', 'Inviter')}</p>
          <button type="button" onClick={() => setInvitation((v) => !v)}
            className="text-left h-9 px-2.5 rounded-[10px] border border-dashed border-[#33333A] text-bone-3 text-[13px]">
            + {t('another agent', 'un autre agent')}
          </button>
          {invitation && STUDIO_ENSEMBLE.filter((a) => !presents.some((p) => p.agent === a.id)).map((a) => (
            <button key={a.id} type="button" onClick={() => { setInvites((x) => [...x, a.id]); setInvitation(false); onParticipant(a.id); }}
              className={`text-left px-2.5 py-1 text-[13px] ${teinte(a.id).texte} hover:bg-ink-2 rounded-lg`}>{a.name[lang]}</button>
          ))}
        </aside>
        <main aria-label={t('Document', 'Document')} className="flex-1 min-w-0 px-5 xl:px-7 py-6 flex flex-col gap-4 bg-[#0D0D0F]">
          {erreur && <p className="m-0 text-error text-[13px]" role="alert">{erreur}</p>}
          {document === 'architecture' ? (
            <>
            {revueAtelier.revue && revueAtelier.revue.annotations.length > 0 && (
              <p className="m-0 text-[13px] text-bone-2" data-testid="resume-atelier">{TEXTES_ATELIER.salleResume[lang](revueAtelier.revue.compte)}</p>
            )}
            {revueAtelier.erreur && <p className="m-0 text-[13px] text-warning" role="status">{revueAtelier.erreur}</p>}
            <ArchitectureReviewPanel
              gestesAtelier={revueAtelier.revue?.compte ?? null}
              executionId={ctx.executionId}
              onApprove={(a) => void architecture('approve_architecture', a)}
              onRevise={(a) => void architecture('revise_architecture', a)}
              isActioning={action}
              coverageScore={extra?.coverage_score ?? null}
              besoinsCouverts={extra?.besoins_couverts ?? null}
              besoinsTotal={extra?.besoins_total ?? null}
              criticalGaps={extra?.critical_gaps || []}
              uncoveredUseCases={extra?.uncovered_use_cases || []}
              revisionCount={extra?.revision_count ?? 0}
            />
            </>
          ) : ctx.projectId ? (
            <SalleExigences projectId={ctx.projectId} onFait={onQuitter} />
          ) : null}
        </main>
        <section aria-label={t('Discussion', 'Discussion')} className="xl:w-[400px] xl:shrink-0 border-l border-[#1F1F23] flex flex-col min-h-[420px] xl:h-[calc(100vh-108px)] xl:sticky xl:top-[108px]">
          {discussion}
        </section>
      </div>
    </div>
  );
}
