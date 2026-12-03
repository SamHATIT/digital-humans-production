/**
 * P2-Full: Generic validation gate panel.
 *
 * Displayed when an execution is paused at a configurable validation gate
 * (after_expert_specs, after_sds_generation, after_build_code).
 *
 * Shows:
 * - Gate name and deliverables summary
 * - "Approve & Continue" button
 * - "Request Changes" button with annotation textarea
 */
import { useEffect, useState } from 'react';
import { CheckCircle, RotateCcw, MessageSquare, Loader2, FileText, AlertTriangle, ChevronDown, ChevronRight } from 'lucide-react';
import { api, executions } from '../services/api';
import StructuredRenderer from './StructuredRenderer';
import { ElementReview, ReviewProvider } from './deliverables/review';
import { annotationsAEnvoyer, compter, useReviewState } from './deliverables/reviewState';
import { useLang } from '../contexts/LangContext';

/**
 * UI lot A / A3 — qui relit un rejet commenté, porte par porte (même table
 * que `app/services/retour_client.py`, PORTES). Afficher la vérité au client :
 * sur les portes sans lecteur, le commentaire est conservé mais aucun agent
 * ne le relira.
 */
// Textes [anglais, français].
const LECTEURS: Record<string, [string, string] | null> = {
  after_expert_specs: [
    'Elena, Jordan, Aisha and Lucas read every comment when they run again.',
    'Elena, Jordan, Aisha et Lucas relisent chaque commentaire à la relance.',
  ],
  after_sds_generation: null,
  after_build_code: null,
};
const SANS_LECTEUR: Record<string, [string, string]> = {
  after_sds_generation: [
    'The SDS is rendered from the database, with no writing agent: your comment will be kept, but no agent will read it on the rerun.',
    "Le SDS est rendu depuis la base, sans agent rédacteur : votre commentaire sera conservé, mais aucun agent ne le relira à la relance.",
  ],
  after_build_code: [
    'BUILD agents do not read validation comments: your comment will be kept, but not read on the rerun.',
    "Les agents BUILD ne relisent pas les commentaires de validation : votre commentaire sera conservé, mais pas relu à la relance.",
  ],
};
const EXPERTS: { id: string; nom: [string, string] }[] = [
  { id: 'qa', nom: ['Elena — testing (QA)', 'Elena — tests (QA)'] },
  { id: 'devops', nom: ['Jordan — deployment (DevOps)', 'Jordan — déploiement (DevOps)'] },
  { id: 'data', nom: ['Aisha — data migration', 'Aisha — migration de données'] },
  { id: 'trainer', nom: ['Lucas — training', 'Lucas — formation'] },
];

interface Apercu { id: number; deliverable_type: string }

function SpecExpert({ expert, livrable }: { expert: { id: string; nom: [string, string] }; livrable?: Apercu }) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const [contenu, setContenu] = useState<string | null>(null);
  useEffect(() => {
    if (!open || contenu !== null || !livrable) return;
    api.get(`/api/deliverables/${livrable.id}`)
      .then((d: { content?: string }) => setContenu(typeof d === 'string' ? d : d?.content || ''))
      .catch((e: unknown) => setContenu(t(`Could not read it: ${e instanceof Error ? e.message : String(e)}`, `Lecture impossible : ${e instanceof Error ? e.message : String(e)}`)));
  }, [open, contenu, livrable, t]);
  return (
    <div className="bg-ink border border-bone/15 rounded-lg p-3" data-expert={expert.id}>
      <div className="flex items-start justify-between gap-3">
        <button type="button" disabled={!livrable} onClick={() => setOpen((o) => !o)} className="flex items-center gap-1.5 text-sm text-bone disabled:text-bone-4">
          {open ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
          {t(...expert.nom)}
          {!livrable && <span className="text-xs text-bone-4 ml-2">{t('(no specification produced)', '(aucune spécification produite)')}</span>}
        </button>
        {livrable && <ElementReview elementId={expert.id} type="expert_spec" compact />}
      </div>
      {open && livrable && (
        <div className="mt-3 max-h-[420px] overflow-y-auto">
          {contenu === null ? <Loader2 className="w-4 h-4 animate-spin text-bone-4" /> : (
            <StructuredRenderer deliverableType={livrable.deliverable_type} content={contenu} />
          )}
        </div>
      )}
    </div>
  );
}

interface ValidationGatePanelProps {
  executionId: number;
  pending: {
    gate: string;
    gate_label: string;
    deliverables: Record<string, any>;
    paused_at: string;
  };
  onResume: () => void;
}

export default function ValidationGatePanel({
  executionId,
  pending,
  onResume,
}: ValidationGatePanelProps) {
  const { t } = useLang();
  const [mode, setMode] = useState<string>('idle');
  const [annotations, setAnnotations] = useState('');
  const [error, setError] = useState('');
  const review = useReviewState();
  const nb = compter(review);
  const parElement = pending.gate === 'after_expert_specs';
  const [specs, setSpecs] = useState<Apercu[]>([]);
  useEffect(() => {
    if (!parElement) return;
    api.get(`/api/deliverables/executions/${executionId}/previews`)
      .then((d: Apercu[] | { deliverables?: Apercu[] }) => setSpecs(Array.isArray(d) ? d : d?.deliverables || []))
      .catch(() => setSpecs([]));
  }, [parElement, executionId]);
  const livrableDe = (expert: string) =>
    [...specs].reverse().find((d) => d.deliverable_type.startsWith(`${expert}_`));

  const handleApprove = async () => {
    if (nb.aModifier > 0) {
      setError(t(
        'Some specifications are marked "to change": request changes, or remove those marks.',
        'Des spécifications sont marquées « à modifier » : demandez des changements, ou retirez ces marques.',
      ));
      return;
    }
    setMode('submitting');
    setError('');
    try {
      const { annotations: oks } = annotationsAEnvoyer(review);
      await executions.submitValidationGate(executionId, true, oks.length ? oks : undefined);
      onResume();
    } catch (err: any) {
      setError(err.message || t('Approval failed.', "Échec de l'approbation."));
      setMode('idle');
    }
  };

  const handleReject = async () => {
    // Revue élément par élément si des éléments sont marqués, sinon texte libre.
    const { annotations: structurees, incompletes } = annotationsAEnvoyer(review);
    if (incompletes.length) {
      setError(t(`Missing comment for: ${incompletes.join(', ')}`, `Commentaire manquant pour : ${incompletes.join(', ')}`));
      return;
    }
    const parElements = structurees.some((a) => a.statut === 'a_modifier');
    if (!parElements && !annotations.trim()) {
      setError(parElement
        ? t('Mark at least one specification "to change" with a comment, or write a general comment.', 'Marquez au moins une spécification « à modifier » avec un commentaire, ou écrivez un commentaire général.')
        : t('Please write a comment for the agent before requesting changes.', 'Écrivez un commentaire pour l’agent avant de demander des changements.'));
      return;
    }
    if (parElements && annotations.trim()) {
      setError(t(
        'A general comment and per-specification comments cannot be sent together: move the general comment onto the specifications it concerns.',
        'Commentaire général et commentaires par spécification ne peuvent pas partir ensemble : reportez le commentaire général sur les spécifications concernées.',
      ));
      return;
    }
    setMode('submitting');
    setError('');
    try {
      await executions.submitValidationGate(executionId, false, parElements ? structurees : annotations);
      onResume();
    } catch (err: any) {
      setError(err.message || t('Could not send your comments.', "Échec de l'envoi des commentaires."));
      setMode('annotating');
    }
  };

  const deliverables = pending.deliverables || {};

  return (
    <div className="mb-6 bg-plum/10 border border-plum/30 rounded-xl p-6">
      <div className="flex items-start gap-4">
        <div className="w-12 h-12 rounded-xl bg-plum/20 flex items-center justify-center flex-shrink-0">
          <FileText className="w-6 h-6 text-plum" />
        </div>
        <div className="flex-1">
          <h3 className="text-lg font-semibold text-plum mb-2">
            {pending.gate_label || t('Validation required', 'Validation requise')}
          </h3>
          <p className="text-bone-3 mb-4">
            {t(
              'The pipeline has paused for your review. Examine the deliverables, then approve to continue or request changes with a comment.',
              'Le pipeline est en pause pour votre revue. Examinez les livrables, puis approuvez pour continuer ou demandez des changements en commentant.',
            )}
          </p>

          {/* Deliverables summary */}
          {Object.keys(deliverables).length > 0 && (
            <div className="mb-4 bg-ink-2 rounded-lg p-4">
              <p className="text-sm text-bone-4 font-medium mb-2">{t('Deliverables summary', 'Synthèse des livrables')}</p>
              <div className="space-y-1">
                {deliverables.phase && (
                  <p className="text-sm text-bone-3">
                    <span className="text-bone-4">{t('Phase:', 'Phase :')}</span> {deliverables.phase}
                  </p>
                )}
                {deliverables.completed_experts && deliverables.completed_experts.length > 0 && (
                  <p className="text-sm text-bone-3">
                    <span className="text-bone-4">{t('Completed:', 'Terminés :')}</span>{' '}
                    {deliverables.completed_experts.join(', ')}
                  </p>
                )}
                {deliverables.failed_experts && deliverables.failed_experts.length > 0 && (
                  <p className="text-sm text-error">
                    <span className="text-bone-4">{t('Failed:', 'En échec :')}</span>{' '}
                    {deliverables.failed_experts.join(', ')}
                  </p>
                )}
                {deliverables.sds_length && (
                  <p className="text-sm text-bone-3">
                    <span className="text-bone-4">{t('SDS document:', 'Document SDS :')}</span>{' '}
                    {t(`${Math.round(deliverables.sds_length / 1000)}K characters`, `${Math.round(deliverables.sds_length / 1000)} K caractères`)}
                    {deliverables.has_annexe && t(' (with Appendix A)', ' (avec l’annexe A)')}
                  </p>
                )}
              </div>
            </div>
          )}

          {parElement && (
            <div className="mb-4 space-y-2" data-revue-experts>
              <p className="text-sm text-bone-3">
                {t('Review each specification: "OK", or "To change" with a comment.', 'Relisez chaque spécification : « OK » ou « À modifier » avec un commentaire.')}{' '}
                {LECTEURS[pending.gate] ? t(...LECTEURS[pending.gate]!) : null}
              </p>
              <p className="text-xs text-bone-4">{nb.ok} OK · {nb.aModifier} {t('to change', 'à modifier')}</p>
              <ReviewProvider state={review}>
                {EXPERTS.map((e) => <SpecExpert key={e.id} expert={e} livrable={livrableDe(e.id)} />)}
              </ReviewProvider>
            </div>
          )}

          {SANS_LECTEUR[pending.gate] && (
            <p className="mb-4 text-xs text-ochre flex items-start gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" /> {t(...SANS_LECTEUR[pending.gate])}
            </p>
          )}

          {/* Annotation area (shown when requesting changes) */}
          {mode === 'annotating' && (
            <div className="mb-4">
              <label className="block text-sm text-bone-4 mb-2">
                <MessageSquare className="w-4 h-4 inline mr-1" />
                {t('Comment for the agent', 'Commentaire pour l’agent')}
              </label>
              <textarea
                value={annotations}
                onChange={(e) => setAnnotations(e.target.value)}
                placeholder={SANS_LECTEUR[pending.gate]
                  ? t('Comment kept in the history (not read by an agent).', 'Commentaire conservé dans l’historique (non relu par un agent).')
                  : t('Describe what should change: the agents that run again will read this comment.', 'Décrivez ce qui doit changer : les agents relancés reliront ce commentaire.')}
                className="w-full h-32 bg-ink-2 border border-bone/15 rounded-lg p-3 text-bone-2 placeholder-bone-4 focus:border-plum focus:ring-1 focus:ring-plum outline-none resize-y"
              />
            </div>
          )}

          {error && (
            <div className="mb-4 text-sm text-error">{error}</div>
          )}

          {/* Action buttons */}
          <div className="flex gap-3">
            {mode !== 'annotating' ? (
              <>
                <button
                  onClick={handleApprove}
                  disabled={(mode as string) === 'submitting'}
                  className="inline-flex items-center gap-2 px-5 py-2.5 bg-sage text-bone font-medium rounded-xl hover:bg-sage/80 transition-all shadow-lg shadow-sage/25 disabled:opacity-50"
                >
                  {(mode as string) === 'submitting' ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <CheckCircle className="w-4 h-4" />
                  )}
                  {(mode as string) === 'submitting' ? t('Processing…', 'Traitement…') : t('Approve & continue', 'Approuver et continuer')}
                </button>
                <button
                  onClick={() => setMode('annotating')}
                  disabled={(mode as string) === 'submitting'}
                  className="inline-flex items-center gap-2 px-5 py-2.5 bg-error text-bone font-medium rounded-xl hover:bg-error/80 transition-all shadow-lg shadow-error/25 disabled:opacity-50"
                >
                  <RotateCcw className="w-4 h-4" />
                  {t('Request changes', 'Demander des changements')}
                </button>
              </>
            ) : (
              <>
                <button
                  onClick={handleReject}
                  disabled={(mode as string) === 'submitting'}
                  className="inline-flex items-center gap-2 px-5 py-2.5 bg-error text-bone font-medium rounded-xl hover:bg-error/80 transition-all shadow-lg shadow-error/25 disabled:opacity-50"
                >
                  {(mode as string) === 'submitting' ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <RotateCcw className="w-4 h-4" />
                  )}
                  {(mode as string) === 'submitting' ? t('Sending…', 'Envoi…') : t('Send comments & rerun', 'Envoyer et relancer')}
                </button>
                <button
                  onClick={() => { setMode('idle'); setError(''); }}
                  className="inline-flex items-center gap-2 px-5 py-2.5 border border-bone/15 text-bone-3 font-medium rounded-xl hover:bg-ink-3/60 transition-all"
                >
                  {t('Cancel', 'Annuler')}
                </button>
              </>
            )}
          </div>

          <p className="text-xs text-bone-4 mt-3">
            {t('Paused at', 'En pause depuis le')} {new Date(pending.paused_at).toLocaleString()}
          </p>
        </div>
      </div>
    </div>
  );
}
