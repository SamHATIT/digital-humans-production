/**
 * Mission porte des cas d'usage (20/12/2026) — la porte « Revue des cas d'usage », après Olivia.
 *
 * Avant (b56a100) : « Valider les cas d'usage » n'envoyait qu'un message au chat d'Olivia ; aucune
 * porte n'arrêtait l'exécution ; rien ne modifiait la liste enregistrée. Désormais l'exécution
 * attend (`waiting_use_case_validation`) ; le client retire, fusionne (Olivia rédige), commente ;
 * le coût estimé de la suite est recalculé par le serveur à chaque geste
 * (`GET /api/pm-orchestrator/execute/{id}/revue-cas-usage`) ; « Valider les cas d'usage » est la
 * décision de la porte (`POST …/resume`, `approve_use_cases`) et porte, s'il y a lieu, la réponse
 * au second temps du consentement Opus (montant calculé sur la liste finale).
 *
 * Rien n'est recalculé ici : chiffres, statuts et listes viennent du serveur.
 */
import { accordPossible } from '../../lib/noticesModeles.ts';
import type { PropositionSecondTemps } from './consentement.ts';

type Texte = { fr: string; en: string };
type Lang = 'fr' | 'en';

export type StatutCas = 'retenu' | 'retire' | 'fondu';

export interface CasRevue {
  id: string;
  br: string | null;
  brs: string[];
  titre: string;
  acteur: string | null;
  parse_success: boolean;
  statut: StatutCas;
  /** Cas fondu : l'identifiant du cas fusionné qui le remplace. */
  fusion: string | null;
  /** Cas fusionné : ses sources. */
  fusion_de: string[] | null;
  commentaires: { texte: string; geste?: number; at?: string }[];
}

export interface EstimationServie {
  uc: number;
  credits: number;
  parts: Record<string, number>;
  modeles: Record<string, string>;
  credits_par_uc: number;
  variante: 'opus' | 'repli';
}

export interface SecondTempsPorte extends PropositionSecondTemps {
  modele: string;
  modele_repli: string;
  texte_version: string;
  agents_concernes: string[];
}

export interface FusionEnAttente {
  sources: string[];
  cas: { title?: string; [k: string]: unknown };
  id_prevu: string;
  explication: string;
  modele: string | null;
  avis_repli?: string | null;
  at: string | null;
}

export interface RevueCasUsage {
  execution_id: number;
  porte_ouverte: boolean;
  porte_franchie: boolean;
  revue_ouverte: boolean;
  uc_initiaux: number | null;
  uc_retenus: number;
  cas: CasRevue[];
  estimation: { choix: 'opus' | 'repli' | 'a_decider'; retenue: EstimationServie; repli: EstimationServie | null } | null;
  estimation_indisponible: string | null;
  brs_sans_cas: { id: string; titre: string }[];
  fusion_en_attente: FusionEnAttente | null;
  second_temps: SecondTempsPorte | null;
  second_temps_indisponible: string | null;
  journal: { n: number; geste: string; ids: string[]; origine: string; at?: string }[];
}

const nb = (n: number, lang: Lang) => n.toLocaleString(lang === 'fr' ? 'fr-FR' : 'en-US');

/** En tête de l'écran : « N cas d'usage → environ X crédits pour la suite (Emma, Marcus, Elena, juge) ». */
export function phraseCout(r: RevueCasUsage, lang: Lang): string {
  const n = r.uc_retenus;
  const e = r.estimation?.retenue;
  if (!e) {
    return lang === 'fr'
      ? `${n} cas d’usage → coût de la suite indisponible : ${r.estimation_indisponible ?? 'non servi'}`
      : `${n} use cases → cost of the next steps unavailable: ${r.estimation_indisponible ?? 'not served'}`;
  }
  const juge = (e.parts.juge ?? 0) > 0;
  return lang === 'fr'
    ? `${n} cas d’usage → environ ${nb(e.credits, lang)} crédits pour la suite (Emma, Marcus, Elena${juge ? ', juge' : ''})`
    : `${n} use cases → about ${nb(e.credits, lang)} credits for the next steps (Emma, Marcus, Elena${juge ? ', judge' : ''})`;
}

/** Second temps à décider : la même suite avec Emma, Marcus et le juge sur Sonnet (sinon null). */
export function phraseCoutRepli(r: RevueCasUsage, lang: Lang): string | null {
  const p = r.estimation?.choix === 'a_decider' ? r.estimation.repli : null;
  if (!p) return null;
  return lang === 'fr'
    ? `Avec Sonnet pour Emma, Marcus et le juge : environ ${nb(p.credits, lang)} crédits.`
    : `With Sonnet for Emma, Marcus and the judge: about ${nb(p.credits, lang)} credits.`;
}

const NOMS: Record<string, Texte> = {
  juge: { fr: 'le juge de qualité', en: 'the quality judge' },
};
function nomAgent(id: string, lang: Lang): string {
  return NOMS[id]?.[lang] ?? id.charAt(0).toUpperCase() + id.slice(1);
}
function enumerer(ids: string[], lang: Lang): string {
  const n = ids.map((a) => nomAgent(a, lang));
  const et = lang === 'fr' ? 'et' : 'and';
  return n.length <= 1 ? n.join('') : `${n.slice(0, -1).join(', ')} ${et} ${n[n.length - 1]}`;
}

/** Second temps à la porte : agents nommés, montant servi (calculé sur les UC retenus). */
export function texteSecondTempsPorte(st: SecondTempsPorte, lang: Lang): string {
  const fr = lang === 'fr';
  const parts = st.agents.map((a) => `${nomAgent(a, lang)} ${nb(st.parts_agents[a] ?? 0, lang)}`).join(', ');
  const agents = enumerer(st.agents, lang);
  const bascule = enumerer(st.agents_concernes, lang);
  if (fr) {
    return `Pour les ${st.uc} cas d’usage retenus : ` +
      (st.agents.length ? `${agents} sur Opus, ${nb(st.credits_agents, lang)} crédits au plus${st.agents.length > 1 ? ` (${parts})` : ''}` : '') +
      (st.credits_reserve_juge > 0 ? `${st.agents.length ? ', et ' : ''}${nb(st.credits_reserve_juge, lang)} crédits réservés à la relecture du SDS par le juge de qualité` : '') +
      `. Total : ${nb(st.credits, lang)} crédits. Sinon, ${bascule} passent sur Sonnet, sans supplément Opus.`;
  }
  return `For the ${st.uc} use cases kept: ` +
    (st.agents.length ? `${agents} on Opus, up to ${nb(st.credits_agents, lang)} credits${st.agents.length > 1 ? ` (${parts})` : ''}` : '') +
    (st.credits_reserve_juge > 0 ? `${st.agents.length ? ', and ' : ''}${nb(st.credits_reserve_juge, lang)} credits reserved for the quality judge's review of the SDS` : '') +
    `. Total: ${nb(st.credits, lang)} credits. Otherwise, ${bascule} switch to Sonnet, with no Opus extra.`;
}

/** Carte de bascule (premier temps) : qui passera sur Sonnet. Constat de l'exécution 202 : la carte
 *  ne le disait pas, et Olivia, Emma et Marcus ont basculé sans que le client le sache. */
export function texteBascule(agents: string[] | null | undefined, indisponible: string | null | undefined, lang: Lang): string {
  if (!agents) {
    return lang === 'fr'
      ? `Les agents qui passeraient sur Sonnet ne peuvent pas être lus : ${indisponible ?? 'non servi'}.`
      : `The agents that would switch to Sonnet cannot be read: ${indisponible ?? 'not served'}.`;
  }
  if (!agents.length) {
    return lang === 'fr' ? 'Aucun agent restant n’est servi par Opus : rien ne change.'
      : 'No remaining agent is served by Opus: nothing changes.';
  }
  const premier = nomAgent(agents[0], lang);
  if (agents.length === 1) return lang === 'fr' ? `${premier} passera sur Sonnet.` : `${premier} will switch to Sonnet.`;
  const suite = enumerer(agents.slice(1), lang);
  return lang === 'fr' ? `${premier}, puis ${suite} passeront sur Sonnet.` : `${premier}, then ${suite} will switch to Sonnet.`;
}

export type ChoixSecondTemps = 'opus' | 'sonnet' | null;

export interface CorpsValidation {
  action: 'approve_use_cases';
  confirmer_brs_sans_cas?: true;
  second_temps?: { decision: 'supplement_accepte' | 'bascule_sonnet'; credits: number; texte_version: string };
}

/** Corps de `POST …/resume` pour « Valider les cas d'usage », ou ce qui manque (rien n'est envoyé).
 *  Mêmes refus que le serveur (qui les refait) : fusion en attente, aucun cas, BR sans UC non
 *  confirmées, second temps sans choix. */
export function corpsValidation(r: RevueCasUsage, o: { confirmerBrs: boolean; secondTemps: ChoixSecondTemps; compris?: boolean }):
  { corps: CorpsValidation } | { erreur: Texte } {
  if (r.fusion_en_attente) return { erreur: TEXTES_PORTE.refus.fusion_en_attente };
  if (r.uc_retenus <= 0) return { erreur: TEXTES_PORTE.refus.aucun_cas };
  if (r.brs_sans_cas.length && !o.confirmerBrs) {
    const ids = r.brs_sans_cas.map((b) => b.id).join(', ');
    return { erreur: {
      fr: `${r.brs_sans_cas.length} exigence(s) n’ont plus aucun cas d’usage retenu : ${ids}. Cochez la confirmation pour continuer sans elles.`,
      en: `${r.brs_sans_cas.length} requirement(s) no longer have any use case kept: ${ids}. Tick the confirmation to continue without them.`,
    } };
  }
  const corps: CorpsValidation = { action: 'approve_use_cases' };
  if (r.brs_sans_cas.length) corps.confirmer_brs_sans_cas = true;
  const st = r.second_temps;
  if (st) {
    if (!o.secondTemps) return { erreur: TEXTES_PORTE.refus.second_temps_requis };
    if (o.secondTemps === 'opus' && !accordPossible(st.modele, !!o.compris)) return { erreur: TEXTES_PORTE.refus.notice_non_lue };
    corps.second_temps = o.secondTemps === 'opus'
      ? { decision: 'supplement_accepte', credits: st.credits, texte_version: st.texte_version }
      : { decision: 'bascule_sonnet', credits: 0, texte_version: st.texte_version };
  }
  return { corps };
}

/** Refus du serveur à la validation (409, `detail.code`) : texte de l'interface, sinon son message. */
export function refusValidation(detail: { code?: string; message?: string } | null | undefined, lang: Lang): string | null {
  if (!detail) return null;
  const t = (TEXTES_PORTE.refus as Record<string, Texte>)[detail.code ?? ''];
  return t ? t[lang] : (detail.message ?? null);
}

// ---------------------------------------------------------------- proposition d'Olivia (chat)

export type StatutPropositionUc = 'a_valider' | 'acceptee' | 'refusee';
const STATUTS_UC: StatutPropositionUc[] = ['a_valider', 'acceptee', 'refusee'];

export interface PropositionUC {
  type?: string;
  message_id?: number;
  statut?: string;
  demande_client?: string;
  explication?: string;
  retraits?: { id: string; titre?: string; motif?: string }[];
  fusions?: { sources: string[]; titres?: string[]; cas?: { title?: string } }[];
  ecartees?: string[];
  gain?: { uc_avant?: number; uc_apres?: number; credits_avant?: number; credits_apres?: number;
    credits_economises?: number; indisponible?: string };
  modele?: string | null;
}

export interface CarteRevueCas {
  messageId: number;
  statut: StatutPropositionUc;
  decidable: boolean;
  explication: string;
  retraits: { id: string; titre: string; motif: string }[];
  fusions: { sources: string[]; titre: string }[];
  ecartees: string[];
  gain: { ucAvant: number | null; ucApres: number | null; creditsEconomises: number | null; indisponible: string | null };
}

export function carteRevueCas(p: PropositionUC | null | undefined): CarteRevueCas | null {
  if (!p || typeof p.message_id !== 'number') return null;
  const statut = (p.statut ?? 'a_valider') as StatutPropositionUc;
  if (!STATUTS_UC.includes(statut)) return null;
  const g = p.gain ?? {};
  return {
    messageId: p.message_id,
    statut,
    decidable: statut === 'a_valider',
    explication: p.explication ?? '',
    retraits: (p.retraits ?? []).map((r) => ({ id: r.id, titre: r.titre ?? '', motif: r.motif ?? '' })),
    fusions: (p.fusions ?? []).map((f) => ({ sources: f.sources, titre: f.cas?.title ?? '' })),
    ecartees: p.ecartees ?? [],
    gain: {
      ucAvant: g.uc_avant ?? null, ucApres: g.uc_apres ?? null,
      creditsEconomises: typeof g.credits_economises === 'number' ? g.credits_economises : null,
      indisponible: g.indisponible ?? null,
    },
  };
}

// ---------------------------------------------------------------- textes (repris au rapport)

export const TEXTES_PORTE = {
  titre: { fr: 'Revue des cas d’usage', en: 'Use case review' },
  intro: {
    fr: 'Olivia a rédigé les cas d’usage. Emma, Marcus et la suite ne partent qu’après votre validation : retirez, fusionnez ou commentez les cas, le coût de la suite est recalculé à chaque geste.',
    en: 'Olivia has written the use cases. Emma, Marcus and the next steps only start after your validation: remove, merge or comment on cases; the cost of the next steps is recalculated after each action.',
  },
  // Décisions de Sam du 21/12/2026 : l'en-tête est la moyenne mesurée (200 et 201, à moins de 5 % de
  // la suite réelle) ; le montant Opus proposé est un plafond au plus haut ratio mesuré, et la part
  // Opus n'est jamais facturée au-delà (CreditService.settle). Avant : « estimation prudente », +30 %.
  noteCout: {
    fr: 'Estimation d’après la moyenne de nos exécutions mesurées. Le montant Opus que vous acceptez est un plafond, un peu au-dessus : la part Opus ne vous est jamais facturée au-delà, et seuls les appels réellement faits sont facturés.',
    en: 'Estimate based on the average of our measured runs. The Opus amount you accept is a cap, slightly above it: the Opus share is never charged beyond it, and only the calls actually made are charged.',
  },
  valider: { fr: 'Valider les cas d’usage', en: 'Validate the use cases' },
  ouvrir: { fr: 'Revoir les cas un par un', en: 'Review the cases one by one' },
  brsSansCas: {
    fr: 'Ces exigences n’ont plus aucun cas d’usage retenu : la suite ne les analysera pas.',
    en: 'These requirements no longer have any use case kept: the next steps will not analyse them.',
  },
  confirmerBrs: {
    fr: 'Je confirme : continuer sans cas d’usage pour ces exigences.',
    en: 'I confirm: continue without use cases for these requirements.',
  },
  fusionEnAttente: {
    fr: 'Olivia propose ce cas fusionné. Rien n’est appliqué avant votre réponse.',
    en: 'Olivia proposes this merged case. Nothing is applied before your answer.',
  },
  accepterFusion: { fr: 'Accepter la fusion', en: 'Accept the merge' },
  refuserFusion: { fr: 'Refuser', en: 'Decline' },
  secondTempsTitre: { fr: 'La suite sur Opus ou sur Sonnet', en: 'Next steps on Opus or on Sonnet' },
  choixOpus: { fr: 'Suite sur Opus', en: 'Next steps on Opus' },
  choixSonnet: { fr: 'Suite sur Sonnet', en: 'Next steps on Sonnet' },
  franchie: { fr: 'Cas d’usage validés : Emma a la main.', en: 'Use cases validated: Emma takes over.' },
  // Atelier « cas » en mode décision.
  bandeauDecision: {
    fr: 'Revue des cas d’usage : vos gestes modifient la liste que lira la suite. « Retirer » est immédiat et gratuit ; « Fusionner avec… » demande à Olivia de rédiger le cas fusionné, que vous acceptez ou refusez ; « Commenter » laisse une remarque qu’Olivia lira si elle reprend ce cas.',
    en: 'Use case review: your actions change the list the next steps will read. “Remove” is immediate and free; “Merge with…” asks Olivia to write the merged case, which you accept or decline; “Comment” leaves a remark Olivia will read if she reworks this case.',
  },
  conversationDecision: {
    fr: 'Pour une demande large (« regroupe tous les cas de facturation »), écrivez-moi : je réponds par une proposition que vous acceptez ou refusez. Mon message seul ne change pas la liste.',
    en: 'For a broad request (“group all the invoicing cases”), write to me: I answer with a proposal you accept or decline. My message alone does not change the list.',
  },
  retirer: { fr: 'Retirer', en: 'Remove' },
  retablir: { fr: 'Rétablir', en: 'Restore' },
  fusionner: { fr: 'Fusionner avec…', en: 'Merge with…' },
  commenter: { fr: 'Commenter', en: 'Comment' },
  fusionSelection: {
    fr: (n: number) => `${n} cas choisis pour la fusion. Cochez les autres cas à fusionner, puis demandez la fusion à Olivia.`,
    en: (n: number) => `${n} case(s) chosen for the merge. Tick the other cases to merge, then ask Olivia to merge them.`,
  },
  demanderFusion: { fr: 'Demander la fusion à Olivia', en: 'Ask Olivia to merge' },
  annulerFusion: { fr: 'Annuler la sélection', en: 'Cancel the selection' },
  statut: {
    retenu: { fr: 'retenu', en: 'kept' },
    retire: { fr: 'retiré', en: 'removed' },
    fondu: { fr: 'fusionné', en: 'merged' },
  } as Record<StatutCas, Texte>,
  // Carte de la proposition d'Olivia (chat).
  carteTitre: { fr: 'Proposition d’Olivia sur la liste des cas d’usage', en: 'Olivia’s proposal on the use case list' },
  accepterProposition: { fr: 'Accepter la proposition', en: 'Accept the proposal' },
  refuserProposition: { fr: 'Refuser', en: 'Decline' },
  propositionAcceptee: { fr: 'Acceptée : la liste a changé.', en: 'Accepted: the list has changed.' },
  propositionRefusee: { fr: 'Refusée : la liste n’a pas changé.', en: 'Declined: the list has not changed.' },
  refus: {
    fusion_en_attente: {
      fr: 'Une fusion rédigée par Olivia attend votre réponse : acceptez-la ou refusez-la d’abord.',
      en: 'A merge written by Olivia awaits your answer: accept or decline it first.',
    },
    aucun_cas: {
      fr: 'Aucun cas d’usage retenu : la suite n’aurait rien à analyser.',
      en: 'No use case kept: the next steps would have nothing to analyse.',
    },
    brs_sans_cas: {
      fr: 'Des exigences n’ont plus aucun cas d’usage retenu : confirmez pour continuer sans elles.',
      en: 'Some requirements no longer have any use case kept: confirm to continue without them.',
    },
    notice_non_lue: { fr: 'Pour continuer sur Opus, cochez la case sur la conservation de vos échanges. Vous pouvez aussi choisir Sonnet.', en: 'To continue on Opus, tick the box about how long your exchanges are kept. You can also choose Sonnet.' },
    second_temps_requis: {
      fr: 'Choisissez la suite sur Opus ou sur Sonnet avant de valider.',
      en: 'Choose the next steps on Opus or on Sonnet before validating.',
    },
    second_temps_perime: {
      fr: 'Le montant a changé depuis l’affichage (la liste a bougé) : relisez-le, puis validez à nouveau.',
      en: 'The amount changed since it was shown (the list moved): read it again, then validate again.',
    },
  },
} as const;
