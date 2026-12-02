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

/**
 * UI lot A / A3 — qui relit un rejet commenté, porte par porte (même table
 * que `app/services/retour_client.py`, PORTES). Afficher la vérité au client :
 * sur les portes sans lecteur, le commentaire est conservé mais aucun agent
 * ne le relira.
 */
const LECTEURS: Record<string, string | null> = {
  after_expert_specs: 'Elena, Jordan, Aisha et Lucas relisent chaque commentaire à la relance.',
  after_sds_generation: null,
  after_build_code: null,
};
const SANS_LECTEUR: Record<string, string> = {
  after_sds_generation:
    "Le SDS est rendu depuis la base, sans agent rédacteur : votre commentaire sera conservé, mais aucun agent ne le relira à la relance.",
  after_build_code:
    "Les agents BUILD ne relisent pas les commentaires de validation : votre commentaire sera conservé, mais pas relu à la relance.",
};
const EXPERTS: { id: string; nom: string }[] = [
  { id: 'qa', nom: 'Elena — tests (QA)' },
  { id: 'devops', nom: 'Jordan — déploiement (DevOps)' },
  { id: 'data', nom: 'Aisha — migration de données' },
  { id: 'trainer', nom: 'Lucas — formation' },
];

interface Apercu { id: number; deliverable_type: string }

function SpecExpert({ expert, livrable }: { expert: { id: string; nom: string }; livrable?: Apercu }) {
  const [open, setOpen] = useState(false);
  const [contenu, setContenu] = useState<string | null>(null);
  useEffect(() => {
    if (!open || contenu !== null || !livrable) return;
    api.get(`/api/deliverables/${livrable.id}`)
      .then((d: { content?: string }) => setContenu(typeof d === 'string' ? d : d?.content || ''))
      .catch((e: unknown) => setContenu(`Lecture impossible : ${e instanceof Error ? e.message : String(e)}`));
  }, [open, contenu, livrable]);
  return (
    <div className="bg-ink border border-bone/15 rounded-lg p-3" data-expert={expert.id}>
      <div className="flex items-start justify-between gap-3">
        <button type="button" disabled={!livrable} onClick={() => setOpen((o) => !o)} className="flex items-center gap-1.5 text-sm text-bone disabled:text-bone-4">
          {open ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
          {expert.nom}
          {!livrable && <span className="text-xs text-bone-4 ml-2">(aucune spécification produite)</span>}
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
      setError("Des spécifications sont marquées « à modifier » : demandez des changements, ou retirez ces marques.");
      return;
    }
    setMode('submitting');
    setError('');
    try {
      const { annotations: oks } = annotationsAEnvoyer(review);
      await executions.submitValidationGate(executionId, true, oks.length ? oks : undefined);
      onResume();
    } catch (err: any) {
      setError(err.message || 'Failed to approve');
      setMode('idle');
    }
  };

  const handleReject = async () => {
    // Revue élément par élément si des éléments sont marqués, sinon texte libre.
    const { annotations: structurees, incompletes } = annotationsAEnvoyer(review);
    if (incompletes.length) {
      setError(`Commentaire manquant pour : ${incompletes.join(', ')}`);
      return;
    }
    const parElements = structurees.some((a) => a.statut === 'a_modifier');
    if (!parElements && !annotations.trim()) {
      setError(parElement
        ? 'Marquez au moins une spécification « à modifier » avec un commentaire, ou écrivez un commentaire général.'
        : 'Please provide feedback for the agent before requesting changes.');
      return;
    }
    if (parElements && annotations.trim()) {
      setError("Commentaire général et commentaires par spécification ne peuvent pas partir ensemble : reportez le commentaire général sur les spécifications concernées.");
      return;
    }
    setMode('submitting');
    setError('');
    try {
      await executions.submitValidationGate(executionId, false, parElements ? structurees : annotations);
      onResume();
    } catch (err: any) {
      setError(err.message || 'Failed to submit feedback');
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
            {pending.gate_label || 'Validation Required'}
          </h3>
          <p className="text-bone-3 mb-4">
            The pipeline has paused for your review. Please examine the deliverables
            and either approve to continue or request changes with feedback.
          </p>

          {/* Deliverables summary */}
          {Object.keys(deliverables).length > 0 && (
            <div className="mb-4 bg-ink-2 rounded-lg p-4">
              <p className="text-sm text-bone-4 font-medium mb-2">Deliverables Summary</p>
              <div className="space-y-1">
                {deliverables.phase && (
                  <p className="text-sm text-bone-3">
                    <span className="text-bone-4">Phase:</span> {deliverables.phase}
                  </p>
                )}
                {deliverables.completed_experts && deliverables.completed_experts.length > 0 && (
                  <p className="text-sm text-bone-3">
                    <span className="text-bone-4">Completed:</span>{' '}
                    {deliverables.completed_experts.join(', ')}
                  </p>
                )}
                {deliverables.failed_experts && deliverables.failed_experts.length > 0 && (
                  <p className="text-sm text-error">
                    <span className="text-bone-4">Failed:</span>{' '}
                    {deliverables.failed_experts.join(', ')}
                  </p>
                )}
                {deliverables.sds_length && (
                  <p className="text-sm text-bone-3">
                    <span className="text-bone-4">SDS Document:</span>{' '}
                    {Math.round(deliverables.sds_length / 1000)}K characters
                    {deliverables.has_annexe && ' (with Annexe A)'}
                  </p>
                )}
              </div>
            </div>
          )}

          {parElement && (
            <div className="mb-4 space-y-2" data-revue-experts>
              <p className="text-sm text-bone-3">
                Relisez chaque spécification : « OK » ou « À modifier » avec un commentaire. {LECTEURS[pending.gate]}
              </p>
              <p className="text-xs text-bone-4">{nb.ok} OK · {nb.aModifier} à modifier</p>
              <ReviewProvider state={review}>
                {EXPERTS.map((e) => <SpecExpert key={e.id} expert={e} livrable={livrableDe(e.id)} />)}
              </ReviewProvider>
            </div>
          )}

          {SANS_LECTEUR[pending.gate] && (
            <p className="mb-4 text-xs text-ochre flex items-start gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" /> {SANS_LECTEUR[pending.gate]}
            </p>
          )}

          {/* Annotation area (shown when requesting changes) */}
          {mode === 'annotating' && (
            <div className="mb-4">
              <label className="block text-sm text-bone-4 mb-2">
                <MessageSquare className="w-4 h-4 inline mr-1" />
                Feedback for the agent
              </label>
              <textarea
                value={annotations}
                onChange={(e) => setAnnotations(e.target.value)}
                placeholder={SANS_LECTEUR[pending.gate] ? 'Commentaire conservé dans l’historique (non relu par un agent).' : 'Décrivez ce qui doit changer : les agents relancés reliront ce commentaire.'}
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
                  {(mode as string) === 'submitting' ? 'Processing...' : 'Approve & Continue'}
                </button>
                <button
                  onClick={() => setMode('annotating')}
                  disabled={(mode as string) === 'submitting'}
                  className="inline-flex items-center gap-2 px-5 py-2.5 bg-error text-bone font-medium rounded-xl hover:bg-error/80 transition-all shadow-lg shadow-error/25 disabled:opacity-50"
                >
                  <RotateCcw className="w-4 h-4" />
                  Request Changes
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
                  {(mode as string) === 'submitting' ? 'Submitting...' : 'Submit Feedback & Rerun'}
                </button>
                <button
                  onClick={() => { setMode('idle'); setError(''); }}
                  className="inline-flex items-center gap-2 px-5 py-2.5 border border-bone/15 text-bone-3 font-medium rounded-xl hover:bg-ink-3/60 transition-all"
                >
                  Cancel
                </button>
              </>
            )}
          </div>

          <p className="text-xs text-bone-4 mt-3">
            Paused at {new Date(pending.paused_at).toLocaleString()}
          </p>
        </div>
      </div>
    </div>
  );
}
