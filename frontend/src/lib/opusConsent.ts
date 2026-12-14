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
export const OPUS_CONSENT_TEXT_VERSION = 'gl22-v3-20261214';

/** v3 (14/12/2026, soir) : estimation mesurée par agent servi par Opus selon le routage effectif
 *  (Sophie, Olivia, Emma, Marcus), au lieu de « 7 appels de Marcus ». */
export interface OpusEstimate {
  requis: boolean;
  modele: string | null;
  modele_repli: string | null;
  /** Identifiants des agents servis par Opus, dans l'ordre du parcours (`marcus`, …). */
  agents_opus: string[];
  /** Part de chaque agent, en crédits. */
  parts_agents: Record<string, number>;
  credits_agents_estimes: number;
  /** Part de `credits_estimes` réservée au juge de qualité (0 si la porte est coupée). */
  credits_reserve_juge: number;
  credits_estimes: number;
  credits_repli_estimes: number;
  /** Exécution sur laquelle les parts ont été mesurées. */
  execution_de_reference: number;
  texte_version: string;
  raison: string;
}

function nomAgent(id: string): string {
  return id.charAt(0).toUpperCase() + id.slice(1);
}

/** « Sophie, Olivia, Emma et Marcus » / « Sophie, Olivia, Emma and Marcus ». */
export function agentsOpusText(e: OpusEstimate, lang: 'fr' | 'en'): string {
  const noms = (e.agents_opus ?? []).map(nomAgent);
  if (noms.length <= 1) return noms.join('');
  return `${noms.slice(0, -1).join(', ')} ${lang === 'fr' ? 'et' : 'and'} ${noms[noms.length - 1]}`;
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
 *  v3 (14/12/2026, soir) : montant mesuré, agents servis par Opus nommés avec leur part. */
export function opusConsentText(e: OpusEstimate, lang: 'fr' | 'en') {
  const reserve = e.credits_reserve_juge ?? 0;
  const agents = agentsOpusText(e, lang);
  const plusieurs = (e.agents_opus ?? []).length > 1;
  const parts = (e.agents_opus ?? [])
    .map((a) => `${nomAgent(a)} ${credits(e.parts_agents?.[a] ?? 0, lang)}`)
    .join(', ');
  if (lang === 'fr') {
    return {
      title: 'Opus pour ce SDS ?',
      body:
        `Sur votre abonnement, ${agents} ${plusieurs ? 'peuvent être servis' : 'peut être servi'} par Opus, ` +
        `notre modèle le plus avancé, au prix de ${credits(e.credits_estimes, 'fr')} crédits au plus pour ` +
        `cette exécution (${parts}` +
        (reserve > 0
          ? `, dont ${credits(reserve, 'fr')} crédits réservés à la relecture du SDS par le juge de qualité, ` +
            `qui juge toujours avec Opus`
          : '') +
        `). Ce montant reprend la consommation mesurée sur un SDS réel de 76 cas d'usage ; un projet ` +
        `plus grand peut le dépasser. C'est un plafond : s'il est atteint, la suite passe sur Sonnet et ` +
        `l'exécution l'indique. Votre accord ne vaut que pour cette exécution.`,
      accept: `Accepter Opus — ${credits(e.credits_estimes, 'fr')} crédits au plus`,
      refuse: `Refuser — ${agents} ${plusieurs ? 'utiliseront' : 'utilisera'} Sonnet`,
      refuseNote: `Avec Sonnet : ${credits(e.credits_repli_estimes, 'fr')} crédits au plus. Le choix sera indiqué sur l'exécution.`,
      stale: 'L’estimation a changé depuis l’affichage : voici le nouveau montant.',
      cancel: 'Annuler',
    };
  }
  return {
    title: 'Opus for this SDS?',
    body:
      `On your plan, ${agents} can run on Opus, our most capable model, for at most ` +
      `${credits(e.credits_estimes, 'en')} credits for this run (${parts}` +
      (reserve > 0
        ? `, including ${credits(reserve, 'en')} credits reserved for the quality judge's review of the SDS, ` +
          `which always runs on Opus`
        : '') +
      `). This amount is the consumption measured on a real SDS of 76 use cases; a larger project ` +
      `may exceed it. It is a cap: once reached, the rest runs on Sonnet and the run says so. ` +
      `Your consent applies to this run only.`,
    accept: `Accept Opus — up to ${credits(e.credits_estimes, 'en')} credits`,
    refuse: `Decline — ${agents} will use Sonnet`,
    refuseNote: `With Sonnet: up to ${credits(e.credits_repli_estimes, 'en')} credits. The choice is shown on the run.`,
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
