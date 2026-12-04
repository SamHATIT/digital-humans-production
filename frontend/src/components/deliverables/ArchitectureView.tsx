/**
 * A2 — Architecture de Marcus (UI adaptative, lot A).
 *
 * Formes réelles (68 `architect_solution_design`, 22 `_revised`, 70
 * `architect_as_is`, 49 `architect_wbs` dans dh_ui_db, 02/12/2026) :
 * - conception : data_model {custom_objects[{api_name, label, fields[]}],
 *   standard_objects[{api_name, custom_fields[]}], relationships[{from, to |
 *   parent, child, type, field, cardinality}], erd_mermaid}, automation_design
 *   {flows, triggers | apex_triggers, apex_classes, scheduled_jobs,
 *   platform_events, validation_rules}, integration_points[], security_model,
 *   ui_components, reporting, queues, technical_considerations[], risks[],
 *   uc_traceability ;
 * - as-is : forme très variable (organization | org_context, *_summary,
 *   technical_debt, recommendations...) → sections lisibles génériques ;
 * - WBS : phases[{id, name, tasks[{id, name, assigned_agent, effort_days,
 *   dependencies}]}], milestones[], critical_path, resource_allocation.
 *
 * Le diagramme est généré depuis `relationships` ; à défaut, l'`erd_mermaid`
 * écrit par Marcus est affiché en le disant.
 */
import { useMemo, useState } from 'react';
import { useLang } from '../../contexts/LangContext';
import { ChevronDown, ChevronRight } from 'lucide-react';
import MermaidRenderer from '../MermaidRenderer';
import Coupable from './Coupable';
import ReadableValue from './ReadableValue';
import { ElementReview } from './review';
import { erdDepuisJson, relationsDe } from './erd';
import {
  asArray, asObjects, asText, asTextList, humanize, isObject, pick, pickText,
  type JsonObject,
} from './json';

// ---------------------------------------------------------------- outils

interface Colonne { titre: string; valeur: (o: JsonObject) => string; mono?: boolean; survol?: (o: JsonObject) => string }

function Tableau({ lignes, colonnes, vide }: { lignes: JsonObject[]; colonnes: Colonne[]; vide?: string }) {
  const { t } = useLang();
  if (!lignes.length) return <p className="text-xs text-bone-4 italic">{vide ?? t('none', 'aucun élément')}</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs border-collapse">
        <thead>
          <tr className="bg-ink-2 text-bone-4">
            {colonnes.map((c) => <th key={c.titre} className="text-left px-2 py-1.5 font-medium whitespace-nowrap">{c.titre}</th>)}
          </tr>
        </thead>
        <tbody>
          {lignes.map((l, i) => (
            <tr key={i} className="border-t border-bone/10 align-top">
              {colonnes.map((c) => (
                <td key={c.titre} title={c.survol?.(l) || (c.valeur(l).length > 160 ? c.valeur(l) : undefined)} className={`px-2 py-1.5 ${c.mono ? 'font-mono text-brass' : 'text-bone-2'} whitespace-pre-wrap max-w-[360px] [overflow-wrap:anywhere]`}>
                  <span className="line-clamp-4">{c.valeur(l) ? <Coupable texte={c.valeur(l)} /> : '—'}</span>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const champ = (...keys: string[]) => (o: JsonObject) => pickText(o, ...keys);
const liste = (...keys: string[]) => (o: JsonObject) => asTextList(pick(o, ...keys)).join(', ');
/** Colonne « UC » : un compteur, la liste complète au survol (une liste
 * d'identifiants se coupe aux tirets et étire toute la ligne). */
const colonneUc = (...keys: string[]): Colonne => ({
  // « UC » : sigle identique dans les deux langues.
  titre: 'UC',
  valeur: (o) => { const n = asTextList(pick(o, ...keys)).length; return n ? `${n} UC` : ''; },
  survol: liste(...keys),
});

function Section({
  titre, elementId, children, defaultOpen = false, compte,
}: { titre: string; elementId?: string; children: React.ReactNode; defaultOpen?: boolean; compte?: number }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="border border-bone/10 rounded-lg" data-section={elementId}>
      <div className="flex items-start justify-between gap-3 px-3 py-2">
        <button type="button" onClick={() => setOpen((o) => !o)} className="flex items-center gap-1.5 text-sm text-bone hover:text-brass">
          {open ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
          {titre}
          {compte !== undefined && <span className="text-xs text-bone-4">({compte})</span>}
        </button>
        {elementId && <ElementReview elementId={elementId} type="architecture" compact />}
      </div>
      {open && <div className="px-3 pb-3 space-y-3">{children}</div>}
    </section>
  );
}

function Sous({ titre, children }: { titre: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="text-[11px] uppercase tracking-wide text-bone-4 mb-1">{titre}</p>
      {children}
    </div>
  );
}

// ---------------------------------------------------------------- modèle de données

function ObjetLigne({ o, standard }: { o: JsonObject; standard: boolean }) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const api = pickText(o, 'api_name', 'object', 'name');
  const champs = asObjects(pick(o, 'fields', 'custom_fields'));
  return (
    <>
      <tr className="border-t border-bone/10 align-top" data-objet={api}>
        <td className="px-2 py-1.5">
          <button type="button" onClick={() => setOpen((x) => !x)} className="flex items-start gap-1 font-mono text-brass text-left">
            {champs.length > 0 ? (open ? <ChevronDown className="w-3 h-3 mt-0.5 shrink-0" /> : <ChevronRight className="w-3 h-3 mt-0.5 shrink-0" />) : <span className="w-3 shrink-0" />}
            <span><Coupable texte={api} /></span>
          </button>
        </td>
        {/* D2 : la nature passe sous le libellé (une colonne de moins). */}
        <td className="px-2 py-1.5 text-bone-2">
          {pickText(o, 'label') || '—'}
          <span className="block text-[10px] text-bone-4">{standard ? t('standard', 'standard') : t('custom', 'personnalisé')}</span>
        </td>
        {/* D2 : le rôle se lit en entier (plus de line-clamp), et un jeton long
            se coupe au lieu d'élargir la colonne. */}
        <td className="px-2 py-1.5 text-bone-3 min-w-[9rem] [overflow-wrap:anywhere]">
          {pickText(o, 'purpose', 'description') || '—'}
        </td>
        <td className="px-2 py-1.5 text-bone-3 text-right">{champs.length}</td>
        <td className="px-2 py-1.5"><ElementReview elementId={`data_model:${api}`} type="architecture" compact /></td>
      </tr>
      {open && champs.length > 0 && (
        <tr>
          <td colSpan={5} className="px-6 pb-3">
            <Tableau
              lignes={champs}
              colonnes={[
                { titre: t('Field', 'Champ'), valeur: champ('api_name', 'name'), mono: true },
                { titre: 'Type', valeur: champ('type') },
                { titre: t('Required', 'Requis'), valeur: (f) => (f.required === true ? t('yes', 'oui') : f.required === false ? t('no', 'non') : '') },
                { titre: 'Description', valeur: champ('description', 'purpose', 'label') },
                { titre: t('Values', 'Valeurs'), valeur: liste('values') },
              ]}
            />
          </td>
        </tr>
      )}
    </>
  );
}

function ModeleDeDonnees({ dm }: { dm: JsonObject }) {
  const { t } = useLang();
  const custom = asObjects(dm.custom_objects);
  const standard = asObjects(dm.standard_objects);
  const rels = relationsDe(dm);
  const erd = useMemo(() => erdDepuisJson(dm), [dm]);
  const erdMarcus = asText(dm.erd_mermaid);
  const connus = new Set(['custom_objects', 'standard_objects', 'relationships', 'erd_mermaid']);
  const extras = Object.fromEntries(Object.entries(dm).filter(([k]) => !connus.has(k)));
  return (
    <>
      <Sous titre={t(`Objects (${custom.length} custom, ${standard.length} standard)`, `Objets (${custom.length} personnalisés, ${standard.length} standard)`)}>
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead>
              <tr className="bg-ink-2 text-bone-4">
                {[t('Object', 'Objet'), t('Label', 'Libellé'), t('Purpose', 'Rôle'), t('Fields', 'Champs'), ''].map((h) => (
                  <th key={h} className="text-left px-2 py-1.5 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {custom.map((o, i) => <ObjetLigne key={`c${i}`} o={o} standard={false} />)}
              {standard.map((o, i) => <ObjetLigne key={`s${i}`} o={o} standard />)}
            </tbody>
          </table>
        </div>
      </Sous>
      <Sous titre={t(`Relationships (${rels.length})`, `Relations (${rels.length})`)}>
        <Tableau
          lignes={rels as unknown as JsonObject[]}
          colonnes={[
            { titre: 'Parent', valeur: champ('parent'), mono: true },
            { titre: t('Child', 'Enfant'), valeur: champ('enfant'), mono: true },
            { titre: 'Type', valeur: champ('type') },
            { titre: t('Field', 'Champ'), valeur: champ('champ') },
            { titre: t('Cardinality', 'Cardinalité'), valeur: champ('cardinalite') },
          ]}
          vide={t('no relationship described', 'aucune relation décrite')}
        />
      </Sous>
      {erd ? (
        <Sous titre={t('Diagram (generated from the relationships)', 'Diagramme (généré depuis les relations)')}>
          <div className="bg-ink rounded-lg p-2"><MermaidRenderer content={'```mermaid\n' + erd + '\n```'} lisible /></div>
        </Sous>
      ) : erdMarcus ? (
        <Sous titre={t('Diagram provided by Marcus (no structured relationship to draw)', 'Diagramme fourni par Marcus (aucune relation structurée à dessiner)')}>
          <div className="bg-ink rounded-lg p-2"><MermaidRenderer content={'```mermaid\n' + erdMarcus + '\n```'} lisible /></div>
        </Sous>
      ) : null}
      {Object.keys(extras).length > 0 && <Sous titre={t('Other items', 'Autres éléments')}><ReadableValue value={extras} depth={1} /></Sous>}
    </>
  );
}

// ---------------------------------------------------------------- automatisations

function Automatisations({ ad }: { ad: JsonObject }) {
  const { t } = useLang();
  const flows = asObjects(ad.flows);
  const triggers = [...asObjects(ad.apex_triggers), ...asObjects(ad.triggers)];
  const classes = asObjects(ad.apex_classes);
  const jobs = asObjects(ad.scheduled_jobs);
  const events = asObjects(ad.platform_events);
  const regles = asObjects(ad.validation_rules);
  const connus = new Set(['flows', 'apex_triggers', 'triggers', 'apex_classes', 'scheduled_jobs', 'platform_events', 'validation_rules']);
  const extras = Object.fromEntries(Object.entries(ad).filter(([k]) => !connus.has(k)));
  const declencheur = (f: JsonObject) => {
    const tr = f.trigger;
    if (isObject(tr)) return [pickText(tr, 'object'), pickText(tr, 'event', 'type'), pickText(tr, 'condition')].filter(Boolean).join(' · ');
    return asText(tr) || pickText(f, 'object', 'schedule');
  };
  return (
    <>
      <Sous titre={`Flows (${flows.length})`}>
        <Tableau lignes={flows} colonnes={[
          { titre: 'Flow', valeur: champ('api_name', 'name'), mono: true },
          { titre: 'Type', valeur: champ('type') },
          { titre: t('Trigger', 'Déclencheur'), valeur: declencheur },
          { titre: t('Purpose', 'Rôle'), valeur: champ('purpose', 'label', 'key_logic') },
          colonneUc('uc_refs', 'use_cases'),
        ]} />
      </Sous>
      {triggers.length > 0 && (
        <Sous titre={t(`Apex triggers (${triggers.length})`, `Triggers Apex (${triggers.length})`)}>
          <Tableau lignes={triggers} colonnes={[
            { titre: 'Trigger', valeur: champ('name'), mono: true },
            { titre: t('Object', 'Objet'), valeur: champ('object') },
            { titre: t('Events', 'Événements'), valeur: liste('events', 'operations') },
            { titre: 'Handler', valeur: champ('handler_class') },
            { titre: t('Logic', 'Logique'), valeur: (o) => pickText(o, 'logic_summary', 'purpose', 'justification') || asTextList(o.key_logic).join(' ; ') },
          ]} />
        </Sous>
      )}
      {classes.length > 0 && (
        <Sous titre={t(`Apex classes (${classes.length})`, `Classes Apex (${classes.length})`)}>
          <Tableau lignes={classes} colonnes={[
            { titre: t('Class', 'Classe'), valeur: champ('name'), mono: true },
            { titre: 'Type', valeur: champ('type') },
            { titre: t('Purpose', 'Rôle'), valeur: champ('purpose', 'description') },
            colonneUc('uc_refs'),
          ]} />
        </Sous>
      )}
      {jobs.length > 0 && (
        <Sous titre={t(`Scheduled jobs (${jobs.length})`, `Traitements planifiés (${jobs.length})`)}>
          <Tableau lignes={jobs} colonnes={[
            { titre: 'Job', valeur: champ('name'), mono: true },
            { titre: 'Type', valeur: champ('type') },
            { titre: t('Frequency', 'Fréquence'), valeur: champ('schedule', 'frequency') },
            { titre: t('Purpose', 'Rôle'), valeur: champ('purpose', 'logic', 'scope') },
          ]} />
        </Sous>
      )}
      {events.length > 0 && (
        <Sous titre={`Platform events (${events.length})`}>
          <Tableau lignes={events} colonnes={[
            { titre: t('Event', 'Événement'), valeur: champ('api_name', 'name'), mono: true },
            { titre: t('Purpose', 'Rôle'), valeur: champ('purpose') },
            { titre: t('Fields', 'Champs'), valeur: (o) => asTextList(o.fields, 'api_name', 'name').join(', ') },
          ]} />
        </Sous>
      )}
      {regles.length > 0 && (
        <Sous titre={t(`Validation rules (${regles.length})`, `Règles de validation (${regles.length})`)}>
          <Tableau lignes={regles} colonnes={[
            { titre: t('Object', 'Objet'), valeur: champ('object'), mono: true },
            { titre: t('Formula', 'Formule'), valeur: champ('formula') },
            { titre: 'Message', valeur: champ('error_message') },
          ]} />
        </Sous>
      )}
      {Object.keys(extras).length > 0 && <Sous titre={t('Other items', 'Autres éléments')}><ReadableValue value={extras} depth={1} /></Sous>}
    </>
  );
}

// ---------------------------------------------------------------- conception complète

/** Titres de section [anglais, français]. */
const TITRES: Record<string, [string, string]> = {
  data_model: ['Data model', 'Modèle de données'],
  automation_design: ['Automation', 'Automatisations'],
  integration_points: ['Integrations', 'Intégrations'],
  security_model: ['Security', 'Sécurité'],
  ui_components: ['User interface', 'Interface utilisateur'],
  technical_considerations: ['Architecture decisions', "Décisions d'architecture"],
  risks: ['Risks', 'Risques'],
  reporting: ['Reporting', 'Reporting'],
  queues: ['Queues', "Files d'attente"],
  uc_traceability: ['Use case traceability', 'Traçabilité des use cases'],
};
const ORDRE = Object.keys(TITRES);
const META = new Set(['artifact_id', 'title', 'parse_error', 'raw', 'revision_notes', 'generated_at']);

function compte(v: unknown): number | undefined {
  if (Array.isArray(v)) return v.length;
  if (isObject(v)) return Object.keys(v).length;
  return undefined;
}

/** `sectionOuverte` (lot C) : section dépliée d'office, quand on y arrive depuis un écart d'Emma. */
export function SolutionDesignView({ data, sectionOuverte }: { data: JsonObject; sectionOuverte?: string }) {
  const { t } = useLang();
  const dm = isObject(data.data_model) ? data.data_model : undefined;
  const ad = isObject(data.automation_design) ? data.automation_design : undefined;
  const autres = Object.keys(data).filter((k) => !META.has(k) && !ORDRE.includes(k));
  const notes = data.revision_notes;
  return (
    <div className="space-y-2">
      {asText(data.title) && <p className="text-sm text-bone-2">{asText(data.title)}</p>}
      {dm && (
        <div className="flex flex-wrap gap-2 text-xs">
          <span className="px-2 py-1 bg-indigo/10 border border-indigo/30 rounded text-indigo">{asArray(dm.custom_objects).length} {t('custom objects', 'objets personnalisés')}</span>
          <span className="px-2 py-1 bg-bone/5 border border-bone/20 rounded text-bone-4">{asArray(dm.standard_objects).length} {t('standard objects', 'objets standard')}</span>
          <span className="px-2 py-1 bg-plum/10 border border-plum/30 rounded text-plum">{relationsDe(dm).length} {t('relationships', 'relations')}</span>
          {ad && <span className="px-2 py-1 bg-sage/10 border border-sage/30 rounded text-sage">{asArray(ad.flows).length} flows</span>}
        </div>
      )}
      <ElementReview elementId="architecture" type="architecture" label={t('Architecture as a whole:', 'Architecture dans son ensemble :')} />
      {notes !== undefined && (
        <Section titre={t('Revision notes', 'Notes de révision')} defaultOpen><ReadableValue value={notes} depth={1} /></Section>
      )}
      {ORDRE.filter((k) => data[k] !== undefined).map((k) => (
        <Section key={k} titre={t(...TITRES[k])} elementId={k} compte={k === 'data_model' || k === 'automation_design' ? undefined : compte(data[k])} defaultOpen={k === 'data_model' || k === sectionOuverte}>
          {k === 'data_model' && dm ? <ModeleDeDonnees dm={dm} />
            : k === 'automation_design' && ad ? <Automatisations ad={ad} />
            : k === 'integration_points' ? (
              <Tableau lignes={asObjects(data[k])} colonnes={[
                { titre: t('Integration', 'Intégration'), valeur: champ('name', 'system'), mono: true },
                { titre: t('Direction', 'Sens'), valeur: champ('direction') },
                { titre: t('Method', 'Méthode'), valeur: champ('method', 'implementation') },
                { titre: t('Frequency', 'Fréquence'), valeur: champ('frequency') },
                { titre: 'Auth.', valeur: (o) => (isObject(o.auth) ? pickText(o.auth, 'type') : '') || pickText(o, 'authentication', 'named_credential') },
                { titre: t('Purpose', 'Rôle'), valeur: champ('purpose', 'data') },
              ]} />
            ) : k === 'technical_considerations' ? (
              <Tableau lignes={asObjects(data[k])} colonnes={[
                { titre: t('Topic', 'Sujet'), valeur: champ('topic', 'category') },
                { titre: t('Decision / finding', 'Décision / constat'), valeur: champ('decision', 'consideration') },
                { titre: t('Rationale', 'Justification'), valeur: champ('rationale', 'approach', 'solution', 'recommendation') },
                { titre: t('Mitigation / trade-offs', 'Atténuation / compromis'), valeur: (o) => [pickText(o, 'mitigation'), pickText(o, 'trade_offs')].filter(Boolean).join(' — ') },
              ]} />
            ) : k === 'risks' ? (
              <Tableau lignes={asObjects(data[k])} colonnes={[
                { titre: t('Risk', 'Risque'), valeur: champ('risk', 'description', 'risk_id') },
                { titre: t('Likelihood', 'Probabilité'), valeur: champ('probability') },
                { titre: 'Impact', valeur: champ('impact') },
                { titre: t('Mitigation', 'Atténuation'), valeur: champ('mitigation') },
              ]} />
            ) : <ReadableValue value={data[k]} depth={1} />}
        </Section>
      ))}
      {autres.map((k) => (
        <Section key={k} titre={humanize(k)}><ReadableValue value={data[k]} depth={1} /></Section>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- as-is

/** Titres de l'as-is [anglais, français]. */
const TITRES_ASIS: Record<string, [string, string]> = {
  executive_summary: ['Summary', 'Synthèse'], summary: ['Summary', 'Synthèse'],
  organization: ['Organization', 'Organisation'], org_context: ['Org context', "Contexte de l'org"],
  data_model_summary: ['Data model', 'Modèle de données'], automation_summary: ['Automation', 'Automatisations'],
  code_summary: ['Code', 'Code'], integration_summary: ['Integrations', 'Intégrations'], security_summary: ['Security', 'Sécurité'],
  ui_summary: ['Interface', 'Interface'], reporting_analytics_summary: ['Reporting', 'Reporting'], limits_summary: ['Limits', 'Limites'],
  standard_objects: ['Standard objects', 'Objets standard'], technical_debt: ['Technical debt', 'Dette technique'],
  recommendations: ['Recommendations', 'Recommandations'], opportunities: ['Opportunities', 'Opportunités'], risk_assessment: ['Risks', 'Risques'],
  next_steps: ['Next steps', 'Prochaines étapes'],
};

export function AsIsView({ data }: { data: JsonObject }) {
  const { t } = useLang();
  const titre = (k: string) => (TITRES_ASIS[k] ? t(...TITRES_ASIS[k]) : humanize(k));
  const cles = Object.keys(data).filter((k) => !META.has(k));
  const ordonnees = [...Object.keys(TITRES_ASIS).filter((k) => cles.includes(k)), ...cles.filter((k) => !(k in TITRES_ASIS))];
  return (
    <div className="space-y-2">
      {asText(data.title) && <p className="text-sm text-bone-2">{asText(data.title)}</p>}
      {ordonnees.map((k, i) => (
        typeof data[k] === 'string' ? (
          <div key={k}><Sous titre={titre(k)}><p className="text-sm text-bone-2 whitespace-pre-wrap">{asText(data[k])}</p></Sous></div>
        ) : (
          <Section key={k} titre={titre(k)} compte={Array.isArray(data[k]) ? compte(data[k]) : undefined} defaultOpen={i < 2}>
            <ReadableValue value={data[k]} depth={1} />
          </Section>
        )
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- WBS

export function WbsView({ data }: { data: JsonObject }) {
  const { t } = useLang();
  const phases = asObjects(data.phases);
  const effort = phases.flatMap((p) => asObjects(p.tasks)).reduce((s, tk) => s + (Number(tk.effort_days) || 0), 0);
  const nbTaches = phases.reduce((s, p) => s + asArray(p.tasks).length, 0);
  const connus = new Set(['phases', 'milestones', 'critical_path']);
  const autres = Object.keys(data).filter((k) => !META.has(k) && !connus.has(k));
  return (
    <div className="space-y-2">
      {asText(data.title) && <p className="text-sm text-bone-2">{asText(data.title)}</p>}
      <p className="text-xs text-bone-4">{t(`${phases.length} phases · ${nbTaches} tasks · ${effort} person-days estimated`, `${phases.length} phases · ${nbTaches} tâches · ${effort} jours-homme estimés`)}</p>
      {phases.map((p, i) => (
        <Section key={i} titre={`${pickText(p, 'id')} ${pickText(p, 'name')}`.trim()} compte={asArray(p.tasks).length} defaultOpen={i === 0}>
          <div className="text-xs text-bone-4 space-y-0.5">
            {asText(p.duration_weeks) && <p>{t('Duration:', 'Durée :')} {asText(p.duration_weeks)} {t('week(s)', 'semaine(s)')}</p>}
            {pickText(p, 'entry_criteria') && <p>{t('Entry:', 'Entrée :')} {pickText(p, 'entry_criteria')}</p>}
            {pickText(p, 'exit_criteria') && <p>{t('Exit:', 'Sortie :')} {pickText(p, 'exit_criteria')}</p>}
          </div>
          <Tableau lignes={asObjects(p.tasks)} colonnes={[
            { titre: t('Task', 'Tâche'), valeur: champ('id'), mono: true },
            { titre: t('Name', 'Intitulé'), valeur: champ('name') },
            { titre: 'Agent', valeur: champ('assigned_agent') },
            { titre: t('Days', 'Jours'), valeur: champ('effort_days') },
            { titre: t('Depends on', 'Dépend de'), valeur: liste('dependencies') },
            colonneUc('uc_refs'),
          ]} />
        </Section>
      ))}
      {asArray(data.milestones).length > 0 && (
        <Section titre={t('Milestones', 'Jalons')} compte={asArray(data.milestones).length}>
          <Tableau lignes={asObjects(data.milestones)} colonnes={[
            { titre: t('Milestone', 'Jalon'), valeur: champ('id'), mono: true },
            { titre: t('Name', 'Intitulé'), valeur: champ('name') },
            { titre: t('Due', 'Échéance'), valeur: (o) => pickText(o, 'target_date') || (asText(o.target_week) ? t(`week ${asText(o.target_week)}`, `semaine ${asText(o.target_week)}`) : '') },
            { titre: t('Criteria', 'Critères'), valeur: (o) => asTextList(pick(o, 'criteria', 'success_criteria')).join(' ; ') },
          ]} />
        </Section>
      )}
      {data.critical_path !== undefined && (
        <Section titre={t('Critical path', 'Chemin critique')}><ReadableValue value={data.critical_path} depth={1} /></Section>
      )}
      {autres.map((k) => <Section key={k} titre={humanize(k)}><ReadableValue value={data[k]} depth={1} /></Section>)}
    </div>
  );
}
