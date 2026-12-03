/**
 * Libellés des vues interactives (lot C), en anglais et en français.
 * Fichier sans composant (règle react-refresh) ; utilisé avec `t(en, fr)`.
 */
import type { Severite } from './modele';

type T = <V>(en: V, fr: V) => V;

const SEVERITES: Record<Severite, [string, string]> = {
  critical: ['Critical', 'Critique'],
  high: ['High', 'Élevée'],
  medium: ['Medium', 'Moyenne'],
  low: ['Low', 'Faible'],
  '': ['Not stated', 'Non précisée'],
};

export const libelleSeverite = (s: Severite, t: T) => t(...SEVERITES[s]);

export const TON_SEVERITE: Record<Severite, string> = {
  critical: 'bg-error/15 border-error/50 text-error',
  high: 'bg-ochre/15 border-ochre/50 text-ochre',
  medium: 'bg-brass/10 border-brass/40 text-brass',
  low: 'bg-sage/10 border-sage/40 text-sage',
  '': 'bg-bone/5 border-bone/20 text-bone-4',
};

/** Sections de la conception de Marcus (mêmes clés que ArchitectureView). */
const SECTIONS: Record<string, [string, string]> = {
  data_model: ['Data model', 'Modèle de données'],
  automation_design: ['Automation', 'Automatisations'],
  security_model: ['Security model', 'Modèle de sécurité'],
  integration_points: ['Integrations', 'Intégrations'],
  ui_components: ['Interface components', "Composants d'interface"],
  technical_considerations: ['Technical considerations', 'Considérations techniques'],
  risks: ['Risks', 'Risques'],
  reporting: ['Reporting', 'Reporting'],
  queues: ['Queues', "Files d'attente"],
  uc_traceability: ['Use case traceability', 'Traçabilité des use cases'],
};

export const libelleSection = (k: string, t: T) => (SECTIONS[k] ? t(...SECTIONS[k]) : k.replace(/_/g, ' '));

/** Catégories d'Emma et de Marcus : celles qui ont une section reprennent son
 * libellé ; les autres sont rendues telles qu'écrites, en clair. */
const CATEGORIES: Record<string, [string, string]> = {
  data_model: SECTIONS.data_model,
  automation: SECTIONS.automation_design,
  security: SECTIONS.security_model,
  integration: SECTIONS.integration_points,
  ui: SECTIONS.ui_components,
  ui_components: SECTIONS.ui_components,
  ui_component: SECTIONS.ui_components,
  reporting: SECTIONS.reporting,
  uc_traceability: SECTIONS.uc_traceability,
  other: ['Other', 'Autre'],
  sf_object: ['Salesforce object', 'Objet Salesforce'],
  custom_object: ['Custom object', 'Objet personnalisé'],
  sf_field: ['Salesforce field', 'Champ Salesforce'],
  automation_rule: ['Automation rule', "Règle d'automatisation"],
};

export const libelleCategorie = (c: string, t: T) => {
  const k = c.toLowerCase();
  if (CATEGORIES[k]) return t(...CATEGORIES[k]);
  return k ? k.replace(/_/g, ' ').replace(/^\w/, (x) => x.toUpperCase()) : t('Uncategorised', 'Sans catégorie');
};

/** Verdicts d'Emma mesurés sur dh_ui_db (03/12/2026) : NEEDS_MINOR_REVISION 26,
 * NEEDS_REVISION 22, REJECTED 5, APPROVED 4. Un verdict inconnu est rendu tel quel. */
const VERDICTS: Record<string, [string, string]> = {
  APPROVED: ['Approved', 'Approuvée'],
  NEEDS_MINOR_REVISION: ['Needs minor revision', 'Révision mineure demandée'],
  NEEDS_REVISION: ['Needs revision', 'Révision demandée'],
  REJECTED: ['Rejected', 'Rejetée'],
};

export const libelleVerdict = (v: string, t: T) => (VERDICTS[v.toUpperCase()] ? t(...VERDICTS[v.toUpperCase()]) : v.replace(/_/g, ' '));
