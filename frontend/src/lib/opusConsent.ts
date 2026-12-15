/**
 * Consentement Opus — GL-22 (vague 2, file C).
 *
 * Le site promet « Opus on opt-in, cost shown before each call ». Avant un
 * lancement où un agent du SDS serait servi par Opus, le backend exige une décision :
 *
 *   - `GET  /api/pm-orchestrator/execute/opus-estimate` rend l'estimation ;
 *   - `POST /api/pm-orchestrator/execute` sans décision → 409
 *     `consentement_opus_requis` ; avec un montant qui n'est plus celui
 *     affiché → 409 `consentement_opus_montant_perime`.
 *
 * Ce module lit ces refus, construit le corps du lancement et porte le texte
 * de l'écran (`OPUS_CONSENT_TEXT_VERSION`, tracée par le backend avec la
 * décision). Testé par `frontend/tests/opusConsent.test.ts`.
 */
import { ApiError } from './apiContracts.ts';

/** Doit rester égale à `TEXTE_VERSION` de `consentement_opus_service.py`. */
export const OPUS_CONSENT_TEXT_VERSION = 'gl22-v4-20261215';

/** v4 (15/12/2026, décision de Sam) : consentement en deux temps. Au lancement, Sophie et Olivia
 *  (part fixe mesurée) et l'accord de principe pour la suite ; après Olivia, Emma, Marcus (crédits
 *  par cas d'usage × cas d'usage) et la réserve du juge, proposés dans le fil. */
export interface OpusEstimate {
  requis: boolean;
  modele: string | null;
  modele_repli: string | null;
  deux_temps: boolean;
  /** Identifiants des agents servis par Opus, dans l'ordre du parcours (`marcus`, …). */
  agents_opus: string[];
  /** Premier temps : Sophie et Olivia parmi eux, et la part de chacun, en crédits. */
  agents_premier_temps: string[];
  parts_agents: Record<string, number>;
  credits_agents_estimes: number;
  /** 0 au premier temps : la réserve du juge vient au second. */
  credits_reserve_juge: number;
  /** Montant du premier temps (0 en Pro : accord de principe seulement). */
  credits_estimes: number;
  credits_repli_estimes: number;
  /** Second temps, annoncé : Emma et Marcus parmi eux, crédits par cas d'usage, réserve du juge. */
  agents_second_temps: string[];
  credits_par_uc: number;
  credits_repli_par_uc: number;
  reserve_juge_second_temps: number;
  executions_mesurees: number[];
  texte_version: string;
  raison: string;
}

function nomAgent(id: string): string {
  return id.charAt(0).toUpperCase() + id.slice(1);
}

/** « Sophie, Olivia, Emma et Marcus » / « … and Marcus ». */
export function nommerAgents(ids: string[], lang: 'fr' | 'en'): string {
  const noms = (ids ?? []).map(nomAgent);
  if (noms.length <= 1) return noms.join('');
  return `${noms.slice(0, -1).join(', ')} ${lang === 'fr' ? 'et' : 'and'} ${noms[noms.length - 1]}`;
}

export function agentsOpusText(e: OpusEstimate, lang: 'fr' | 'en'): string {
  return nommerAgents(e.agents_opus, lang);
}

export type OpusDecision = 'accepte' | 'refuse';

export interface OpusChoice {
  decision: OpusDecision;
  estimation: OpusEstimate;
}

export interface OpusConsentRequest {
  motif: 'requis' | 'montant_perime';
  estimation: OpusEstimate;
}

const MOTIFS: Record<string, OpusConsentRequest['motif']> = {
  consentement_opus_requis: 'requis',
  consentement_opus_montant_perime: 'montant_perime',
};

/** Le refus du lancement demande-t-il l'écran de consentement ? */
export function readOpusConsentRequest(err: unknown): OpusConsentRequest | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const payload = err.payload as { detail?: Record<string, unknown> } | undefined;
  const detail = payload?.detail;
  if (!detail || typeof detail !== 'object') return null;
  const motif = MOTIFS[String(detail.code ?? detail.error ?? '')];
  const estimation = detail.estimation as OpusEstimate | undefined;
  if (!motif || !estimation || typeof estimation.credits_estimes !== 'number') return null;
  return { motif, estimation };
}

/** Corps de `POST /execute`. Accepter envoie le montant affiché. */
export function buildStartBody(
  projectId: number,
  selectedAgents: string[],
  choice?: OpusChoice,
): Record<string, unknown> {
  const body: Record<string, unknown> = { project_id: projectId, selected_agents: selectedAgents };
  if (!choice) return body;
  body.consentement_opus = choice.decision;
  // Reprise R3 : la version du texte affiché part avec la décision ; le
  // serveur la vérifie (409 consentement_opus_texte_perime) et la trace.
  body.texte_version_opus = OPUS_CONSENT_TEXT_VERSION;
  if (choice.decision === 'accepte') body.credits_opus_acceptes = choice.estimation.credits_estimes;
  return body;
}

function credits(n: number, lang: 'fr' | 'en'): string {
  return n.toLocaleString(lang === 'fr' ? 'fr-FR' : 'en-US');
}

/** Texte de l'écran. Toute modification change `OPUS_CONSENT_TEXT_VERSION`.
 *  v2 (14/12/2026) : le montant comprend la relecture du SDS par le juge de qualité, réservée.
 *  v3 (14/12/2026, soir) : montant mesuré, agents servis par Opus nommés avec leur part.
 *  v4 (15/12/2026) : deux temps — maintenant Sophie et Olivia (ou le seul principe, en Pro) ;
 *  après les cas d'usage, Emma, Marcus et le juge, proposés dans le fil. */
export function opusConsentText(e: OpusEstimate, lang: 'fr' | 'en') {
  const fr = lang === 'fr';
  const tous = agentsOpusText(e, lang);
  const plusieurs = (e.agents_opus ?? []).length > 1;
  const premier = e.agents_premier_temps ?? [];
  const second = e.agents_second_temps ?? [];
  const reserve = e.reserve_juge_second_temps ?? 0;
  const parts = premier.map((a) => `${nomAgent(a)} ${credits(e.parts_agents?.[a] ?? 0, lang)}`).join(', ');
  const nomsPremier = nommerAgents(premier, lang);
  const nomsSecond = nommerAgents(second, lang);
  const principe = e.credits_estimes <= 0;
  const suite = second.length > 0 || reserve > 0;
  if (fr) {
    const maintenant = principe
      ? `Rien n’est consommé sur Opus avant ${nomsSecond || 'la suite'} : vous acceptez maintenant le principe.`
      : `Votre accord se donne en deux temps. Maintenant : ${nomsPremier}, ${credits(e.credits_estimes, 'fr')} crédits au plus (${parts}).`;
    const ensuite = !suite ? '' :
      ` ${principe ? 'Quand' : 'Ensuite, quand'} Olivia aura rédigé les cas d’usage, je vous proposerai dans le fil le montant pour ` +
      (second.length ? `${nomsSecond} — environ ${credits(e.credits_par_uc, 'fr')} crédits par cas d’usage —` : 'la suite') +
      (reserve > 0
        ? ` plus ${credits(reserve, 'fr')} crédits réservés à la relecture du SDS par le juge de qualité, qui juge toujours avec Opus`
        : '') +
      `. ${second.length ? `${nomsSecond} ${second.length > 1 ? 'attendront' : 'attendra'} votre réponse ; sans réponse, ` +
        `${second.length > 1 ? 'ils passeront' : 'il passera'} sur Sonnet.` : ''}`;
    return {
      title: 'Opus pour ce SDS ?',
      body:
        `Sur votre abonnement, ${tous} ${plusieurs ? 'peuvent être servis' : 'peut être servi'} par Opus, ` +
        `notre modèle le plus avancé. ${maintenant}${ensuite} Ces montants reprennent la consommation mesurée ` +
        `sur cinq SDS réels. Ce sont des plafonds : s’ils sont atteints, la suite passe sur Sonnet et ` +
        `l’exécution l’indique. Votre accord ne vaut que pour cette exécution.`,
      accept: principe
        ? 'Accepter le principe — montant proposé après les cas d’usage'
        : `Accepter Opus — ${credits(e.credits_estimes, 'fr')} crédits au plus maintenant`,
      refuse: `Refuser — ${tous} ${plusieurs ? 'utiliseront' : 'utilisera'} Sonnet`,
      refuseNote:
        'Avec Sonnet : ' +
        [premier.length ? `${credits(e.credits_repli_estimes, 'fr')} crédits au plus pour ${nomsPremier}` : '',
         second.length ? `${premier.length ? 'puis ' : ''}environ ${credits(e.credits_repli_par_uc, 'fr')} crédits par cas d’usage` : '']
          .filter(Boolean).join(', ') +
        '. Le choix sera indiqué sur l’exécution.',
      stale: 'L’estimation a changé depuis l’affichage : voici le nouveau montant.',
      cancel: 'Annuler',
    };
  }
  const now = principe
    ? `Nothing runs on Opus before ${nomsSecond || 'the next step'}: you now accept in principle.`
    : `Your consent is given in two steps. Now: ${nomsPremier}, up to ${credits(e.credits_estimes, 'en')} credits (${parts}).`;
  const then = !suite ? '' :
    ` ${principe ? 'When' : 'Then, when'} Olivia has written the use cases, I will propose in the thread the amount for ` +
    (second.length ? `${nomsSecond} — about ${credits(e.credits_par_uc, 'en')} credits per use case —` : 'the next step') +
    (reserve > 0
      ? ` plus ${credits(reserve, 'en')} credits reserved for the quality judge's review of the SDS, which always runs on Opus`
      : '') +
    `. ${second.length ? `${nomsSecond} will wait for your answer; without one, they move to Sonnet.` : ''}`;
  return {
    title: 'Opus for this SDS?',
    body:
      `On your plan, ${tous} can run on Opus, our most capable model. ${now}${then} These amounts are the ` +
      `consumption measured on five real SDS. They are caps: once reached, the rest runs on Sonnet and the run ` +
      `says so. Your consent applies to this run only.`,
    accept: principe
      ? 'Accept in principle — amount proposed after the use cases'
      : `Accept Opus — up to ${credits(e.credits_estimes, 'en')} credits now`,
    refuse: `Decline — ${tous} will use Sonnet`,
    refuseNote:
      'With Sonnet: ' +
      [premier.length ? `up to ${credits(e.credits_repli_estimes, 'en')} credits for ${nomsPremier}` : '',
       second.length ? `${premier.length ? 'then ' : ''}about ${credits(e.credits_repli_par_uc, 'en')} credits per use case` : '']
        .filter(Boolean).join(', ') +
      '. The choice is shown on the run.',
    stale: 'The estimate changed since it was shown: here is the new amount.',
    cancel: 'Cancel',
  };
}

/**
 * Les replis annoncés sur l'exécution (`executions.degraded`, motif
 * `opus_repli_sonnet`) : refus au lancement, ou montant accepté atteint.
 * Rendus par `/execute/{id}/progress` ; la page de suivi les affiche.
 */
export function readOpusFallbackNotices(progress: unknown): string[] {
  if (!progress || typeof progress !== 'object') return [];
  const marques = (progress as { degraded?: unknown }).degraded;
  if (!Array.isArray(marques)) return [];
  return marques
    .filter((m) => m && typeof m === 'object' && (m as Record<string, unknown>).motif === 'opus_repli_sonnet')
    .map((m) => String((m as Record<string, unknown>).detail ?? ''))
    .filter(Boolean);
}

/**
 * Reprise R4 (revue 1) : les chats projet et d'exécution rendent
 * `avis_repli` quand un modèle à opt-in (Opus) n'a pas été servi. L'avis est
 * ajouté à la réponse affichée — un repli ne se tait pas.
 */
export function withFallbackNotice(text: string, body: unknown): string {
  const avis =
    body && typeof body === 'object' ? (body as Record<string, unknown>).avis_repli : undefined;
  return typeof avis === 'string' && avis.trim() ? `${text}\n\n— ${avis.trim()}` : text;
}
