import { useState, useEffect } from 'react';
import {
  Database,
  GitBranch,
  Layout,
  Shield,
  ListTree,
  Loader2,
  CheckCircle,
  RotateCcw,
  MessageSquare,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import { api } from '../services/api';
import { useLang } from '../contexts/LangContext';
import MermaidRenderer from './MermaidRenderer';
import GanttChart from './GanttChart';
import { SolutionDesignView } from './deliverables/ArchitectureView';
import Coupable from './deliverables/Coupable';
import { erdDepuisJson } from './deliverables/erd';
import { ReviewProvider } from './deliverables/review';
import { annotationsAEnvoyer, compter, useReviewState, type Annotation } from './deliverables/reviewState';
import { libelleGravite, titreCouverture } from '../lib/couvertureConception.ts';

interface ArchitectureReviewPanelProps {
  executionId: number;
  /** UI lot A / A3 — les annotations « OK » éventuelles accompagnent l'approbation. */
  onApprove: (annotations?: Annotation[]) => void;
  /** Annotations structurées relues par Marcus à la révision. */
  onRevise: (annotations: Annotation[]) => void;
  isActioning?: boolean;
  coverageScore?: number | null;
  /** Essai 205 : « 17 besoins sur 19 » dit plus qu'un pourcentage pondéré. Absents : le score seul. */
  besoinsCouverts?: number | null;
  besoinsTotal?: number | null;
  criticalGaps?: Array<{ gap?: string; what_is_missing?: string; id?: string; severity: string; [key: string]: any }>;
  uncoveredUseCases?: Array<string | { id?: string; title?: string; [key: string]: any }>;
  revisionCount?: number;
  /** Mission plateforme Fontanel (§4) : gestes de l'atelier sur les décisions AD-xx, rangés
   * côté serveur ; le serveur les ajoute à la décision de cette porte. */
  gestesAtelier?: { valide: number; annote: number; reprise: number } | null;
}

// --- JSON types from Marcus ---
interface SFField {
  api_name: string;
  type: string;
  required?: boolean;
  description?: string;
}
interface SFObject {
  api_name: string;
  label?: string;
  purpose?: string;
  sharing_model?: string;
  fields?: SFField[];
  custom_fields?: SFField[];
}
interface Relationship {
  from: string;
  to: string;
  type: string;
  field: string;
  cardinality?: string;
}
interface FlowElement {
  type: string;
  object?: string;
  filter?: string;
  purpose?: string;
  condition?: string;
  [key: string]: any;
}
interface SFFlow {
  api_name: string;
  label?: string;
  type: string;
  trigger?: { object: string; event: string; condition?: string };
  uc_refs?: string[];
  elements?: FlowElement[];
}
interface DataModel {
  standard_objects?: SFObject[];
  custom_objects?: SFObject[];
  relationships?: Relationship[];
}
interface ArchContent {
  data_model?: DataModel;
  automation_design?: { flows?: SFFlow[] };
  security?: any;
  artifact_id?: string;
  title?: string;
}
interface WBSPhase {
  id: string;
  name: string;
  duration_weeks?: number;
  tasks?: WBSTask[];
}
interface WBSTask {
  id: string;
  name: string;
  effort_days?: number;
  dependencies?: string[];
  assigned_agent?: string;
  priority?: string;
  gap_refs?: string[];
}

// --- Mermaid generators ---

function generateFlowMermaid(flow: SFFlow): string {
  const lines: string[] = ['flowchart TD'];
  const elements = flow.elements || [];
  if (elements.length === 0) return '';

  const safeId = (i: number) => `n${i}`;

  for (let i = 0; i < Math.min(elements.length, 15); i++) {
    const el = elements[i];
    const label = (el.purpose || el.type || 'Step').replace(/"/g, "'").substring(0, 60);
    const shape = el.type === 'Decision'
      ? `${safeId(i)}{{"${label}"}}`
      : el.type?.includes('Get')
        ? `${safeId(i)}[("${label}")]`
        : `${safeId(i)}["${label}"]`;
    lines.push(`  ${shape}`);
    if (i > 0) lines.push(`  ${safeId(i - 1)} --> ${safeId(i)}`);
  }

  // Style
  lines.push('  classDef decision fill:#f59e0b,stroke:#d97706,color:#000');
  for (let i = 0; i < elements.length; i++) {
    if (elements[i].type === 'Decision') lines.push(`  class ${safeId(i)} decision`);
  }

  return lines.join('\n');
}

function wbsToGanttTasks(phases: WBSPhase[]): { id: string; name: string; duration: string; dependencies: string }[] {
  const tasks: { id: string; name: string; duration: string; dependencies: string }[] = [];
  for (const phase of phases) {
    for (const task of phase.tasks || []) {
      tasks.push({
        id: task.id,
        name: task.name?.substring(0, 50) || task.id,
        duration: `${task.effort_days || 3}d`,
        dependencies: (task.dependencies || []).join(', '),
      });
    }
  }
  return tasks;
}

// --- Tab types ---
const TABS = [
  { id: 'data_model', label: ['Data model', 'Modèle de données'], icon: Database },
  { id: 'flows', label: ['Flows', 'Flows'], icon: GitBranch },
  { id: 'lwc', label: ['Components', 'Composants'], icon: Layout },
  { id: 'security', label: ['Security', 'Sécurité'], icon: Shield },
  { id: 'wbs', label: ['WBS', 'WBS'], icon: ListTree },
] as const;
type TabId = (typeof TABS)[number]['id'];

// --- Main component ---
export default function ArchitectureReviewPanel({
  executionId,
  onApprove,
  onRevise,
  isActioning = false,
  coverageScore,
  besoinsCouverts,
  besoinsTotal,
  criticalGaps = [],
  uncoveredUseCases = [],
  revisionCount = 0,
  gestesAtelier = null,
}: ArchitectureReviewPanelProps) {
  const { t, lang } = useLang();
  const [activeTab, setActiveTab] = useState<TabId>('data_model');
  const [archContent, setArchContent] = useState<ArchContent | null>(null);
  const [wbsPhases, setWbsPhases] = useState<WBSPhase[]>([]);
  const [loading, setLoading] = useState(true);
  // null = pas d'erreur ; '' = erreur sans message (libellé traduit au rendu).
  const [error, setError] = useState<string | null>(null);
  const [showFeedback, setShowFeedback] = useState(false);
  const [feedback, setFeedback] = useState('');
  const [expandedFlows, setExpandedFlows] = useState<Set<number>>(new Set([0]));
  const review = useReviewState();
  const [reviewError, setReviewError] = useState('');

  // UI lot A / A3. Avant : `feedback` était saisi puis jamais envoyé
  // (`onRevise()` sans argument). Il devient une annotation sur
  // l'architecture entière, relue par Marcus comme les autres.
  const preparer = (): Annotation[] | null => {
    const { annotations, incompletes } = annotationsAEnvoyer(review);
    if (incompletes.length) {
      setReviewError(t(`Missing comment for: ${incompletes.join(', ')}`, `Commentaire manquant pour : ${incompletes.join(', ')}`));
      return null;
    }
    const general = feedback.trim();
    const sansGlobal = annotations.filter((a) => !(general && a.element_id === 'architecture'));
    if (general) {
      sansGlobal.push({ element_id: 'architecture', type_livrable: 'architecture', statut: 'a_modifier', commentaire: general });
    }
    setReviewError('');
    return sansGlobal;
  };
  const approuver = () => {
    const a = preparer();
    if (!a) return;
    if (a.some((x) => x.statut === 'a_modifier')) {
      setReviewError(t(
        'Some items are marked "to change": request a revision, or remove those marks to approve.',
        'Des éléments sont marqués « à modifier » : demandez une révision, ou retirez ces marques pour approuver.',
      ));
      return;
    }
    if (gestesAtelier?.reprise) {
      setReviewError(t(
        'Some design decisions are marked "rework asked" in the workshop: request a revision, or withdraw those actions in the workshop to approve.',
        'Des décisions sont marquées « reprise demandée » dans l’atelier : demandez une révision, ou retirez ces gestes dans l’atelier pour approuver.',
      ));
      return;
    }
    onApprove(a.length ? a : undefined);
  };
  const reviser = () => {
    const a = preparer();
    if (!a) return;
    if (!a.some((x) => x.statut === 'a_modifier') && !gestesAtelier?.reprise && !gestesAtelier?.annote) {
      setReviewError(t(
        'Mark at least one item to change (or write a general comment): that is what Marcus will read.',
        "Indiquez au moins un élément à modifier (ou un commentaire général) : c'est ce que Marcus relira.",
      ));
      return;
    }
    onRevise(a);
  };
  const nb = compter(review);

  useEffect(() => {
    const fetchData = async () => {
      setLoading(true);
      try {
        const data = await api.get(`/api/deliverables/executions/${executionId}/previews`);
        const deliverables = Array.isArray(data) ? data : data?.deliverables || [];

        // Fetch full content for architecture deliverables
        for (const d of deliverables) {
          try {
            const full = await api.get(`/api/deliverables/${d.id}/full`);
            const raw = full?.content || full;
            const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw;
            const inner = parsed?.content || parsed;

            if (d.deliverable_type === 'architect_solution_design') {
              setArchContent(typeof inner === 'object' ? inner : null);
            }
            if (d.deliverable_type === 'architect_wbs') {
              const wbs = typeof inner === 'object' ? inner : {};
              setWbsPhases(wbs.phases || []);
            }
          } catch {
            // skip unparseable deliverables
          }
        }
      } catch (err: any) {
        setError(err.message || '');
      } finally {
        setLoading(false);
      }
    };
    fetchData();
  }, [executionId]);

  const toggleFlow = (i: number) => {
    setExpandedFlows(prev => {
      const next = new Set(prev);
      next.has(i) ? next.delete(i) : next.add(i);
      return next;
    });
  };

  const getTabContent = () => {
    if (!archContent && activeTab !== 'wbs') {
      return <EmptyTab hint={t('No solution design data found.', 'Aucune conception trouvée.')} />;
    }

    switch (activeTab) {
      case 'data_model': {
        const dm = archContent?.data_model;
        if (!dm) return <EmptyTab />;
        const customObjs = dm.custom_objects || [];
        const stdObjs = dm.standard_objects || [];
        const rels = dm.relationships || [];
        // UI lot A : l'ancien générateur écrivait « Case / EmailMessage » tel
        // quel (lien polymorphe) et Mermaid refusait tout le diagramme.
        const erd = erdDepuisJson(dm as unknown as Record<string, unknown>) || '';

        return (
          <div className="space-y-4">
            {/* Stats */}
            <div className="flex gap-4 text-sm">
              <span className="px-3 py-1 bg-indigo/10 border border-indigo/30 rounded-lg text-indigo">
                {customObjs.length} {t('custom objects', 'objets personnalisés')}
              </span>
              <span className="px-3 py-1 bg-bone/5 border border-bone/20 rounded-lg text-bone-4">
                {stdObjs.length} {t('standard objects', 'objets standard')}
              </span>
              <span className="px-3 py-1 bg-plum/10 border border-plum/30 rounded-lg text-plum">
                {rels.length} {t('relationships', 'relations')}
              </span>
            </div>

            {/* ERD Diagram */}
            <div className="bg-ink border border-bone/10 rounded-lg p-4">
              <h4 className="text-sm font-medium text-bone-3 mb-3">{t('Entity relationship diagram', 'Diagramme entité-relation')}</h4>
              <MermaidRenderer content={'```mermaid\n' + erd + '\n```'} lisible />
            </div>

            {/* Objects table */}
            {/* D2 : défilement horizontal au lieu d'un overflow-hidden qui coupait. */}
            <div className="bg-ink border border-bone/10 rounded-lg overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-ink-2 text-bone-4">
                    <th className="text-left px-4 py-2 font-medium">{t('Object', 'Objet')}</th>
                    <th className="text-left px-4 py-2 font-medium">Type</th>
                    <th className="text-left px-4 py-2 font-medium">{t('Fields', 'Champs')}</th>
                    <th className="text-left px-4 py-2 font-medium">{t('Purpose', 'Rôle')}</th>
                  </tr>
                </thead>
                <tbody>
                  {customObjs.map((obj, i) => (
                    <tr key={i} className="border-t border-bone/10 hover:bg-ink-2/60">
                      <td className="px-4 py-2 text-brass font-mono text-xs"><Coupable texte={obj.api_name} /></td>
                      <td className="px-4 py-2 text-ochre text-xs">{t('Custom', 'Personnalisé')}</td>
                      <td className="px-4 py-2 text-bone-3">{(obj.fields || []).length}</td>
                      <td className="px-4 py-2 text-bone-4 text-xs min-w-[12rem] [overflow-wrap:anywhere]">{obj.purpose || '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        );
      }

      case 'flows': {
        const flows = archContent?.automation_design?.flows || [];
        if (flows.length === 0) return <EmptyTab />;

        return (
          <div className="space-y-3">
            <span className="text-sm px-3 py-1 bg-sage/10 border border-sage/30 rounded-lg text-sage">
              {flows.length} flows
            </span>
            {flows.map((flow, i) => {
              const isExpanded = expandedFlows.has(i);
              const mermaid = isExpanded ? generateFlowMermaid(flow) : '';
              return (
                <div key={i} className="bg-ink border border-bone/10 rounded-lg overflow-hidden">
                  <button
                    onClick={() => toggleFlow(i)}
                    className="w-full flex items-center justify-between px-4 py-3 hover:bg-ink-2/60 transition-colors"
                  >
                    <div className="flex items-center gap-3 text-left">
                      <span className="text-xs px-2 py-0.5 rounded bg-ink-3 text-bone-3">{flow.type}</span>
                      <span className="text-sm text-bone-2 font-medium">{flow.label || flow.api_name}</span>
                      {flow.uc_refs && flow.uc_refs.length > 0 && (
                        <span className="text-xs text-bone-4">{flow.uc_refs.length} UC</span>
                      )}
                    </div>
                    {isExpanded ? <ChevronUp className="w-4 h-4 text-bone-4" /> : <ChevronDown className="w-4 h-4 text-bone-4" />}
                  </button>
                  {isExpanded && (
                    <div className="px-4 pb-4 border-t border-bone/10">
                      {flow.trigger && (
                        <div className="text-xs text-bone-4 mt-2 mb-3">
                          {t('Trigger:', 'Déclencheur :')} <span className="text-bone-3">{flow.trigger.object}</span> {t('on', 'sur')} <span className="text-bone-3">{flow.trigger.event}</span>
                          {flow.trigger.condition && <span className="text-bone-4"> {t('when', 'quand')} {flow.trigger.condition}</span>}
                        </div>
                      )}
                      {mermaid && <MermaidRenderer content={'```mermaid\n' + mermaid + '\n```'} />}
                      {flow.uc_refs && (
                        <div className="mt-2 flex flex-wrap gap-1">
                          {flow.uc_refs.map((uc, j) => (
                            <span key={j} className="text-xs px-1.5 py-0.5 bg-indigo/10 text-indigo rounded">{uc}</span>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        );
      }

      case 'lwc': {
        // LWC data may be within flows or a separate section depending on Marcus output
        const flows = archContent?.automation_design?.flows || [];
        const lwcFlows = flows.filter(f => f.type?.toLowerCase().includes('lwc') || f.type?.toLowerCase().includes('screen'));
        const customObjs = archContent?.data_model?.custom_objects || [];

        return (
          <div className="space-y-4">
            <p className="text-sm text-bone-4">
              {t(
                "UI components are specified within the architecture's flow definitions and object page layouts.",
                "Les composants d'interface sont décrits dans les flows de l'architecture et dans les mises en page des objets.",
              )}
            </p>
            <div className="bg-ink border border-bone/10 rounded-lg p-4">
              <h4 className="text-sm font-medium text-bone-3 mb-2">{t('Objects with UI implications', "Objets qui touchent l'interface")}</h4>
              <div className="space-y-1">
                {customObjs.filter(o => o.fields && o.fields.length > 5).slice(0, 10).map((obj, i) => (
                  <div key={i} className="text-xs text-bone-4 flex items-center gap-2">
                    <Layout className="w-3 h-3 text-indigo" />
                    <span className="text-brass font-mono">{obj.api_name}</span>
                    <span>— {(obj.fields || []).length} {t('fields', 'champs')}, {obj.sharing_model || 'Private'}</span>
                  </div>
                ))}
              </div>
            </div>
            {lwcFlows.length > 0 && (
              <div className="bg-ink border border-bone/10 rounded-lg p-4">
                <h4 className="text-sm font-medium text-bone-3 mb-2">Screen flows</h4>
                {lwcFlows.map((f, i) => (
                  <div key={i} className="text-sm text-bone-3">{f.label || f.api_name}</div>
                ))}
              </div>
            )}
          </div>
        );
      }

      case 'security': {
        const dm = archContent?.data_model;
        if (!dm) return <EmptyTab />;
        const customObjs = dm.custom_objects || [];
        const sharingModels = new Map<string, string[]>();
        for (const obj of customObjs) {
          const sm = obj.sharing_model || 'Private';
          if (!sharingModels.has(sm)) sharingModels.set(sm, []);
          sharingModels.get(sm)!.push(obj.api_name);
        }

        const rels = dm.relationships || [];
        const masterDetail = rels.filter(r => r.type === 'MasterDetail');
        const lookups = rels.filter(r => r.type === 'Lookup');

        return (
          <div className="space-y-4">
            {/* Sharing Model Summary */}
            <div className="bg-ink border border-bone/10 rounded-lg p-4">
              <h4 className="text-sm font-medium text-bone-3 mb-3">{t('OWD / sharing model', 'OWD / modèle de partage')}</h4>
              <div className="space-y-2">
                {Array.from(sharingModels.entries()).map(([model, objects]) => (
                  <div key={model} className="flex items-start gap-2">
                    <span className={`text-xs px-2 py-0.5 rounded font-medium ${
                      model === 'Private' ? 'bg-error/10 text-error border border-error/30' :
                      model === 'ControlledByParent' ? 'bg-indigo/10 text-indigo border border-indigo/30' :
                      'bg-sage/10 text-sage border border-sage/30'
                    }`}>{model}</span>
                    <div className="flex flex-wrap gap-1">
                      {objects.map((o, i) => (
                        <span key={i} className="text-xs text-bone-4 font-mono">{o}</span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Relationships summary */}
            <div className="flex gap-4 text-sm">
              <span className="px-3 py-1 bg-error/10 border border-error/30 rounded-lg text-error">
                {masterDetail.length} Master-Detail
              </span>
              <span className="px-3 py-1 bg-indigo/10 border border-indigo/30 rounded-lg text-indigo">
                {lookups.length} Lookups
              </span>
            </div>
          </div>
        );
      }

      case 'wbs': {
        if (wbsPhases.length === 0) return <EmptyTab hint={t('WBS data not available or had parse errors.', 'WBS indisponible ou illisible (erreur de parsing).')} />;
        const ganttTasks = wbsToGanttTasks(wbsPhases);
        const totalTasks = wbsPhases.reduce((sum, p) => sum + (p.tasks?.length || 0), 0);

        return (
          <div className="space-y-4">
            <div className="flex gap-4 text-sm">
              <span className="px-3 py-1 bg-plum/10 border border-plum/30 rounded-lg text-plum">
                {wbsPhases.length} phases
              </span>
              <span className="px-3 py-1 bg-sage/10 border border-sage/30 rounded-lg text-sage">
                {totalTasks} {t('tasks', 'tâches')}
              </span>
            </div>
            {ganttTasks.length > 0 && (
              <GanttChart tasks={ganttTasks} title={t('Work breakdown structure', 'Découpage des travaux (WBS)')} />
            )}
            {/* Phase summary */}
            <div className="space-y-2">
              {wbsPhases.map((phase, i) => (
                <div key={i} className="bg-ink border border-bone/10 rounded-lg px-4 py-3">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-medium text-bone-2">{phase.name}</span>
                    <span className="text-xs text-bone-4">{(phase.tasks || []).length} {t('tasks', 'tâches')} · {phase.duration_weeks || '?'} {t('wk', 'sem.')}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        );
      }

      default:
        return null;
    }
  };

  return (
    <div className="mb-6 bg-indigo/10 border border-indigo/30 rounded-xl overflow-hidden">
      {/* Header */}
      <div className="p-6 border-b border-indigo/20">
        <div className="flex items-start gap-4">
          <div className="w-12 h-12 rounded-xl bg-indigo/20 flex items-center justify-center flex-shrink-0">
            <Shield className="w-6 h-6 text-indigo" />
          </div>
          <div className="flex-1">
            <h3 className="text-lg font-semibold text-indigo mb-1">{t('Architecture review', "Revue d'architecture")}</h3>
            <p className="text-bone-3 text-sm">
              {t(
                "Review Marcus's solution design across all dimensions before proceeding.",
                'Relisez la conception de Marcus sous tous ses angles avant de continuer.',
              )}
            </p>

            {coverageScore != null && (() => {
              const titre = titreCouverture(
                { score: coverageScore, couverts: besoinsCouverts, total: besoinsTotal, revisions: revisionCount },
                lang === 'fr' ? 'fr' : 'en',
              );
              return (
                <div className="mt-3" data-testid="titre-couverture">
                  <p className={`m-0 text-lg font-semibold ${titre.complet ? 'text-sage' : 'text-ochre'}`}>{titre.principal}</p>
                  {titre.detail && <p className="m-0 mt-0.5 text-[13px] text-bone-4">{titre.detail}</p>}
                </div>
              );
            })()}

            {criticalGaps.length > 0 && (
              <div className="mt-3">
                <p className="text-sm text-bone-4 font-medium mb-1">{t(`To check in the design (${criticalGaps.length}):`, `À vérifier dans la conception (${criticalGaps.length}) :`)}</p>
                <ul className="space-y-1 max-h-32 overflow-y-auto">
                  {criticalGaps.map((gap, i) => (
                    <li key={i} className="text-sm text-bone-3 flex items-start gap-2">
                      <span className={`mt-1.5 w-2 h-2 rounded-full flex-shrink-0 ${
                        gap.severity === 'high' ? 'bg-error' : gap.severity === 'medium' ? 'bg-ochre' : 'bg-warning'
                      }`} />
                      <span>
                        <span className={`font-medium ${
                          gap.severity === 'high' ? 'text-error' : gap.severity === 'medium' ? 'text-ochre' : 'text-ochre'
                        }`}>{libelleGravite(gap.severity, lang === 'fr' ? 'fr' : 'en')}</span>{' '}
                        {gap.what_is_missing || gap.gap || gap.id || t('Unknown gap', 'Écart non décrit')}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {uncoveredUseCases.length > 0 && (
              <div className="mt-3">
                <p className="text-sm text-bone-4 font-medium mb-1">{t(`Uncovered use cases (${uncoveredUseCases.length}):`, `Use cases non couverts (${uncoveredUseCases.length}) :`)}</p>
                <ul className="space-y-0.5 max-h-24 overflow-y-auto">
                  {uncoveredUseCases.map((uc, i) => (
                    <li key={i} className="text-sm text-bone-3">
                      &bull; {typeof uc === 'string' ? uc : `${uc.id || ''}: ${uc.title || uc}`}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex border-b border-bone/10 bg-ink-2/60 overflow-x-auto">
        {TABS.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`flex items-center gap-2 px-4 py-3 text-sm font-medium whitespace-nowrap transition-colors border-b-2 ${
                isActive
                  ? 'text-indigo border-indigo bg-indigo/10'
                  : 'text-bone-4 border-transparent hover:text-bone hover:bg-ink-3/30'
              }`}
            >
              <Icon className="w-4 h-4" />
              {t(tab.label[0], tab.label[1])}
            </button>
          );
        })}
      </div>

      {/* Tab content */}
      <div className="p-5 min-h-[200px] max-h-[600px] overflow-y-auto">
        {loading ? (
          <div className="flex items-center justify-center py-12">
            <Loader2 className="w-6 h-6 text-indigo animate-spin" />
            <span className="text-bone-4 ml-3">{t('Loading the architecture…', "Chargement de l'architecture…")}</span>
          </div>
        ) : error !== null ? (
          <div className="bg-error/10 border border-error/30 rounded-lg p-4 text-error text-sm">
            {error || t('Could not load the architecture.', "Échec du chargement de l'architecture.")}
          </div>
        ) : (
          getTabContent()
        )}
      </div>

      {/* Feedback area */}
      {showFeedback && (
        <div className="px-5 pb-3 space-y-3" data-revue-architecture>
          <div>
            <p className="text-sm text-bone-3 mb-1">
              {t(
                'Review section by section: "OK", or "To change" with a comment. Marcus will read each comment and revise the sections concerned.',
                'Relisez section par section : « OK » ou « À modifier » avec un commentaire. Marcus relira chaque commentaire et révisera les sections concernées.',
              )}
            </p>
            <p className="text-xs text-bone-4">{nb.ok} OK · {nb.aModifier} {t('to change', 'à modifier')}</p>
          </div>
          {archContent ? (
            <div className="max-h-[520px] overflow-y-auto border border-bone/10 rounded-lg p-3">
              <ReviewProvider state={review}>
                <SolutionDesignView data={archContent as unknown as Record<string, unknown>} />
              </ReviewProvider>
            </div>
          ) : (
            <p className="text-xs text-bone-4 italic">{t('Solution design not found: only a general comment is possible.', 'Conception introuvable : seul le commentaire général est possible.')}</p>
          )}
          <label className="block text-sm text-bone-4 mb-2">
            <MessageSquare className="w-4 h-4 inline mr-1" />
            {t('General comment on the architecture (read by Marcus)', "Commentaire général sur l'architecture (relu par Marcus)")}
          </label>
          <textarea
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            placeholder={t('Describe what needs to be revised in the architecture…', "Décrivez ce qui doit être révisé dans l'architecture…")}
            className="w-full h-24 bg-ink-2 border border-bone/15 rounded-lg p-3 text-bone-2 placeholder-bone-4 focus:border-indigo focus:ring-1 focus:ring-indigo outline-none resize-y text-sm"
          />
        </div>
      )}

      {reviewError && <div className="px-5 pb-2 text-sm text-error">{reviewError}</div>}

      {/* Action buttons */}
      <div className="px-5 py-4 border-t border-bone/10 flex items-center gap-3">
        <button
          onClick={approuver}
          disabled={isActioning}
          className="inline-flex items-center gap-2 px-5 py-2.5 bg-sage text-bone font-medium rounded-xl hover:bg-sage/80 transition-all shadow-lg shadow-sage/25 disabled:opacity-50"
        >
          {isActioning ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle className="w-4 h-4" />}
          {isActioning ? t('Processing…', 'Traitement…') : t('Approve architecture', "Approuver l'architecture")}
        </button>
        <button
          onClick={() => {
            if (showFeedback) { reviser(); } else { setShowFeedback(true); }
          }}
          disabled={isActioning}
          className="inline-flex items-center gap-2 px-5 py-2.5 bg-indigo text-bone font-medium rounded-xl hover:bg-indigo/80 transition-all shadow-lg shadow-indigo/25 disabled:opacity-50"
        >
          <RotateCcw className="w-4 h-4" />
          {isActioning
            ? t('Processing…', 'Traitement…')
            : showFeedback
              ? t('Send & revise', 'Envoyer et réviser')
              : t('Revise architecture', "Réviser l'architecture")}
        </button>
        {showFeedback && (
          <button
            onClick={() => { setShowFeedback(false); setFeedback(''); setReviewError(''); }}
            className="text-sm text-bone-4 hover:text-bone transition-colors"
          >
            {t('Cancel', 'Annuler')}
          </button>
        )}
      </div>
    </div>
  );
}

function EmptyTab({ hint }: { hint?: string }) {
  const { t } = useLang();
  return (
    <div className="flex flex-col items-center justify-center py-12 text-bone-4 text-sm">
      <p>{t('Nothing found for this tab in the architecture deliverables.', "Rien trouvé pour cet onglet dans les livrables d'architecture.")}</p>
      {hint && <p className="text-bone-4 text-xs mt-1">{hint}</p>}
    </div>
  );
}
