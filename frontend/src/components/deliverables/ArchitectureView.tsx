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

function Tableau({ lignes, colonnes, vide = 'aucun élément' }: { lignes: JsonObject[]; colonnes: Colonne[]; vide?: string }) {
  if (!lignes.length) return <p className="text-xs text-bone-4 italic">{vide}</p>;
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

const t = (...keys: string[]) => (o: JsonObject) => pickText(o, ...keys);
const liste = (...keys: string[]) => (o: JsonObject) => asTextList(pick(o, ...keys)).join(', ');
/** Colonne « UC » : un compteur, la liste complète au survol (une liste
 * d'identifiants se coupe aux tirets et étire toute la ligne). */
const colonneUc = (...keys: string[]): Colonne => ({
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
          <span className="block text-[10px] text-bone-4">{standard ? 'standard' : 'personnalisé'}</span>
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
                { titre: 'Champ', valeur: t('api_name', 'name'), mono: true },
                { titre: 'Type', valeur: t('type') },
                { titre: 'Requis', valeur: (f) => (f.required === true ? 'oui' : f.required === false ? 'non' : '') },
                { titre: 'Description', valeur: t('description', 'purpose', 'label') },
                { titre: 'Valeurs', valeur: liste('values') },
              ]}
            />
          </td>
        </tr>
      )}
    </>
  );
}

function ModeleDeDonnees({ dm }: { dm: JsonObject }) {
  const custom = asObjects(dm.custom_objects);
  const standard = asObjects(dm.standard_objects);
  const rels = relationsDe(dm);
  const erd = useMemo(() => erdDepuisJson(dm), [dm]);
  const erdMarcus = asText(dm.erd_mermaid);
  const connus = new Set(['custom_objects', 'standard_objects', 'relationships', 'erd_mermaid']);
  const extras = Object.fromEntries(Object.entries(dm).filter(([k]) => !connus.has(k)));
  return (
    <>
      <Sous titre={`Objets (${custom.length} personnalisés, ${standard.length} standard)`}>
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead>
              <tr className="bg-ink-2 text-bone-4">
                {['Objet', 'Libellé', 'Rôle', 'Champs', ''].map((h) => (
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
      <Sous titre={`Relations (${rels.length})`}>
        <Tableau
          lignes={rels as unknown as JsonObject[]}
          colonnes={[
            { titre: 'Parent', valeur: t('parent'), mono: true },
            { titre: 'Enfant', valeur: t('enfant'), mono: true },
            { titre: 'Type', valeur: t('type') },
            { titre: 'Champ', valeur: t('champ') },
            { titre: 'Cardinalité', valeur: t('cardinalite') },
          ]}
          vide="aucune relation décrite"
        />
      </Sous>
      {erd ? (
        <Sous titre="Diagramme (généré depuis les relations)">
          <div className="bg-ink rounded-lg p-2"><MermaidRenderer content={'```mermaid\n' + erd + '\n```'} lisible /></div>
        </Sous>
      ) : erdMarcus ? (
        <Sous titre="Diagramme fourni par Marcus (aucune relation structurée à dessiner)">
          <div className="bg-ink rounded-lg p-2"><MermaidRenderer content={'```mermaid\n' + erdMarcus + '\n```'} lisible /></div>
        </Sous>
      ) : null}
      {Object.keys(extras).length > 0 && <Sous titre="Autres éléments"><ReadableValue value={extras} depth={1} /></Sous>}
    </>
  );
}

// ---------------------------------------------------------------- automatisations

function Automatisations({ ad }: { ad: JsonObject }) {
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
          { titre: 'Flow', valeur: t('api_name', 'name'), mono: true },
          { titre: 'Type', valeur: t('type') },
          { titre: 'Déclencheur', valeur: declencheur },
          { titre: 'Rôle', valeur: t('purpose', 'label', 'key_logic') },
          colonneUc('uc_refs', 'use_cases'),
        ]} />
      </Sous>
      {triggers.length > 0 && (
        <Sous titre={`Triggers Apex (${triggers.length})`}>
          <Tableau lignes={triggers} colonnes={[
            { titre: 'Trigger', valeur: t('name'), mono: true },
            { titre: 'Objet', valeur: t('object') },
            { titre: 'Événements', valeur: liste('events', 'operations') },
            { titre: 'Handler', valeur: t('handler_class') },
            { titre: 'Logique', valeur: (o) => pickText(o, 'logic_summary', 'purpose', 'justification') || asTextList(o.key_logic).join(' ; ') },
          ]} />
        </Sous>
      )}
      {classes.length > 0 && (
        <Sous titre={`Classes Apex (${classes.length})`}>
          <Tableau lignes={classes} colonnes={[
            { titre: 'Classe', valeur: t('name'), mono: true },
            { titre: 'Type', valeur: t('type') },
            { titre: 'Rôle', valeur: t('purpose', 'description') },
            colonneUc('uc_refs'),
          ]} />
        </Sous>
      )}
      {jobs.length > 0 && (
        <Sous titre={`Traitements planifiés (${jobs.length})`}>
          <Tableau lignes={jobs} colonnes={[
            { titre: 'Job', valeur: t('name'), mono: true },
            { titre: 'Type', valeur: t('type') },
            { titre: 'Fréquence', valeur: t('schedule', 'frequency') },
            { titre: 'Rôle', valeur: t('purpose', 'logic', 'scope') },
          ]} />
        </Sous>
      )}
      {events.length > 0 && (
        <Sous titre={`Platform events (${events.length})`}>
          <Tableau lignes={events} colonnes={[
            { titre: 'Événement', valeur: t('api_name', 'name'), mono: true },
            { titre: 'Rôle', valeur: t('purpose') },
            { titre: 'Champs', valeur: (o) => asTextList(o.fields, 'api_name', 'name').join(', ') },
          ]} />
        </Sous>
      )}
      {regles.length > 0 && (
        <Sous titre={`Règles de validation (${regles.length})`}>
          <Tableau lignes={regles} colonnes={[
            { titre: 'Objet', valeur: t('object'), mono: true },
            { titre: 'Formule', valeur: t('formula') },
            { titre: 'Message', valeur: t('error_message') },
          ]} />
        </Sous>
      )}
      {Object.keys(extras).length > 0 && <Sous titre="Autres éléments"><ReadableValue value={extras} depth={1} /></Sous>}
    </>
  );
}

// ---------------------------------------------------------------- conception complète

const TITRES: Record<string, string> = {
  data_model: 'Modèle de données',
  automation_design: 'Automatisations',
  integration_points: 'Intégrations',
  security_model: 'Sécurité',
  ui_components: 'Interface utilisateur',
  technical_considerations: "Décisions d'architecture",
  risks: 'Risques',
  reporting: 'Reporting',
  queues: "Files d'attente",
  uc_traceability: 'Traçabilité des use cases',
};
const ORDRE = Object.keys(TITRES);
const META = new Set(['artifact_id', 'title', 'parse_error', 'raw', 'revision_notes', 'generated_at']);

function compte(v: unknown): number | undefined {
  if (Array.isArray(v)) return v.length;
  if (isObject(v)) return Object.keys(v).length;
  return undefined;
}

export function SolutionDesignView({ data }: { data: JsonObject }) {
  const dm = isObject(data.data_model) ? data.data_model : undefined;
  const ad = isObject(data.automation_design) ? data.automation_design : undefined;
  const autres = Object.keys(data).filter((k) => !META.has(k) && !ORDRE.includes(k));
  const notes = data.revision_notes;
  return (
    <div className="space-y-2">
      {asText(data.title) && <p className="text-sm text-bone-2">{asText(data.title)}</p>}
      {dm && (
        <div className="flex flex-wrap gap-2 text-xs">
          <span className="px-2 py-1 bg-indigo/10 border border-indigo/30 rounded text-indigo">{asArray(dm.custom_objects).length} objets personnalisés</span>
          <span className="px-2 py-1 bg-bone/5 border border-bone/20 rounded text-bone-4">{asArray(dm.standard_objects).length} objets standard</span>
          <span className="px-2 py-1 bg-plum/10 border border-plum/30 rounded text-plum">{relationsDe(dm).length} relations</span>
          {ad && <span className="px-2 py-1 bg-sage/10 border border-sage/30 rounded text-sage">{asArray(ad.flows).length} flows</span>}
        </div>
      )}
      <ElementReview elementId="architecture" type="architecture" label="Architecture dans son ensemble :" />
      {notes !== undefined && (
        <Section titre="Notes de révision" defaultOpen><ReadableValue value={notes} depth={1} /></Section>
      )}
      {ORDRE.filter((k) => data[k] !== undefined).map((k) => (
        <Section key={k} titre={TITRES[k]} elementId={k} compte={k === 'data_model' || k === 'automation_design' ? undefined : compte(data[k])} defaultOpen={k === 'data_model'}>
          {k === 'data_model' && dm ? <ModeleDeDonnees dm={dm} />
            : k === 'automation_design' && ad ? <Automatisations ad={ad} />
            : k === 'integration_points' ? (
              <Tableau lignes={asObjects(data[k])} colonnes={[
                { titre: 'Intégration', valeur: t('name', 'system'), mono: true },
                { titre: 'Sens', valeur: t('direction') },
                { titre: 'Méthode', valeur: t('method', 'implementation') },
                { titre: 'Fréquence', valeur: t('frequency') },
                { titre: 'Auth.', valeur: (o) => (isObject(o.auth) ? pickText(o.auth, 'type') : '') || pickText(o, 'authentication', 'named_credential') },
                { titre: 'Rôle', valeur: t('purpose', 'data') },
              ]} />
            ) : k === 'technical_considerations' ? (
              <Tableau lignes={asObjects(data[k])} colonnes={[
                { titre: 'Sujet', valeur: t('topic', 'category') },
                { titre: 'Décision / constat', valeur: t('decision', 'consideration') },
                { titre: 'Justification', valeur: t('rationale', 'approach', 'solution', 'recommendation') },
                { titre: 'Atténuation / compromis', valeur: (o) => [pickText(o, 'mitigation'), pickText(o, 'trade_offs')].filter(Boolean).join(' — ') },
              ]} />
            ) : k === 'risks' ? (
              <Tableau lignes={asObjects(data[k])} colonnes={[
                { titre: 'Risque', valeur: t('risk', 'description', 'risk_id') },
                { titre: 'Probabilité', valeur: t('probability') },
                { titre: 'Impact', valeur: t('impact') },
                { titre: 'Atténuation', valeur: t('mitigation') },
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

const TITRES_ASIS: Record<string, string> = {
  executive_summary: 'Synthèse', summary: 'Synthèse',
  organization: 'Organisation', org_context: "Contexte de l'org",
  data_model_summary: 'Modèle de données', automation_summary: 'Automatisations',
  code_summary: 'Code', integration_summary: 'Intégrations', security_summary: 'Sécurité',
  ui_summary: 'Interface', reporting_analytics_summary: 'Reporting', limits_summary: 'Limites',
  standard_objects: 'Objets standard', technical_debt: 'Dette technique',
  recommendations: 'Recommandations', opportunities: 'Opportunités', risk_assessment: 'Risques',
  next_steps: 'Prochaines étapes',
};

export function AsIsView({ data }: { data: JsonObject }) {
  const cles = Object.keys(data).filter((k) => !META.has(k));
  const ordonnees = [...Object.keys(TITRES_ASIS).filter((k) => cles.includes(k)), ...cles.filter((k) => !(k in TITRES_ASIS))];
  return (
    <div className="space-y-2">
      {asText(data.title) && <p className="text-sm text-bone-2">{asText(data.title)}</p>}
      {ordonnees.map((k, i) => (
        typeof data[k] === 'string' ? (
          <div key={k}><Sous titre={TITRES_ASIS[k] || humanize(k)}><p className="text-sm text-bone-2 whitespace-pre-wrap">{asText(data[k])}</p></Sous></div>
        ) : (
          <Section key={k} titre={TITRES_ASIS[k] || humanize(k)} compte={Array.isArray(data[k]) ? compte(data[k]) : undefined} defaultOpen={i < 2}>
            <ReadableValue value={data[k]} depth={1} />
          </Section>
        )
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- WBS

export function WbsView({ data }: { data: JsonObject }) {
  const phases = asObjects(data.phases);
  const effort = phases.flatMap((p) => asObjects(p.tasks)).reduce((s, tk) => s + (Number(tk.effort_days) || 0), 0);
  const nbTaches = phases.reduce((s, p) => s + asArray(p.tasks).length, 0);
  const connus = new Set(['phases', 'milestones', 'critical_path']);
  const autres = Object.keys(data).filter((k) => !META.has(k) && !connus.has(k));
  return (
    <div className="space-y-2">
      {asText(data.title) && <p className="text-sm text-bone-2">{asText(data.title)}</p>}
      <p className="text-xs text-bone-4">{phases.length} phases · {nbTaches} tâches · {effort} jours-homme estimés</p>
      {phases.map((p, i) => (
        <Section key={i} titre={`${pickText(p, 'id')} ${pickText(p, 'name')}`.trim()} compte={asArray(p.tasks).length} defaultOpen={i === 0}>
          <div className="text-xs text-bone-4 space-y-0.5">
            {asText(p.duration_weeks) && <p>Durée : {asText(p.duration_weeks)} semaine(s)</p>}
            {pickText(p, 'entry_criteria') && <p>Entrée : {pickText(p, 'entry_criteria')}</p>}
            {pickText(p, 'exit_criteria') && <p>Sortie : {pickText(p, 'exit_criteria')}</p>}
          </div>
          <Tableau lignes={asObjects(p.tasks)} colonnes={[
            { titre: 'Tâche', valeur: t('id'), mono: true },
            { titre: 'Intitulé', valeur: t('name') },
            { titre: 'Agent', valeur: t('assigned_agent') },
            { titre: 'Jours', valeur: t('effort_days') },
            { titre: 'Dépend de', valeur: liste('dependencies') },
            colonneUc('uc_refs'),
          ]} />
        </Section>
      ))}
      {asArray(data.milestones).length > 0 && (
        <Section titre="Jalons" compte={asArray(data.milestones).length}>
          <Tableau lignes={asObjects(data.milestones)} colonnes={[
            { titre: 'Jalon', valeur: t('id'), mono: true },
            { titre: 'Intitulé', valeur: t('name') },
            { titre: 'Échéance', valeur: (o) => pickText(o, 'target_date') || (asText(o.target_week) ? `semaine ${asText(o.target_week)}` : '') },
            { titre: 'Critères', valeur: (o) => asTextList(pick(o, 'criteria', 'success_criteria')).join(' ; ') },
          ]} />
        </Section>
      )}
      {data.critical_path !== undefined && (
        <Section titre="Chemin critique"><ReadableValue value={data.critical_path} depth={1} /></Section>
      )}
      {autres.map((k) => <Section key={k} titre={humanize(k)}><ReadableValue value={data[k]} depth={1} /></Section>)}
    </div>
  );
}
