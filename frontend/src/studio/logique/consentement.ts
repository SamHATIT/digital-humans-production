/**
 * Mission UI-S, S7 — la carte de consentement de Sophie, dans le fil.
 * Construite seulement quand le serveur signale l'alerte
 * (`/api/studio/executions/{id}/consommation-opus`) ; les chiffres sont ceux
 * qu'il sert, jamais recalculés ici.
 */
import { libelleFamille } from './activite.ts';

export interface ConsommationOpus {
  /** G6 : `famille` servie par le routeur ; c'est elle que la carte affiche. */
  consentement: { decision: string; modele: string; famille?: { fr: string; en: string } | null } | null;
  plafond: number;
  consommes: number;
  reste: number;
  credits_par_appel: number;
  alerte: boolean;
  bascule_sonnet: boolean;
  supplement_propose: number;
  texte_version: string;
  /** Motif servi quand la table des compléments manque (migration non appliquée). */
  complements_indisponibles?: string | null;
  /** Correctifs Vauclerc, lot E : l'appel en pause qui attend la réponse (marque de l'exécution). */
  pause?: PauseOpus | null;
  /** Consentement en deux temps (15/12/2026) : où en est la suite (null : consentement d'avant). */
  second_temps?: SecondTempsServi | null;
  /** Mission porte des cas d'usage (§0.5) : agents qui passeraient sur Sonnet (« olivia », « juge »…). */
  agents_bascule?: string[] | null;
  agents_bascule_indisponible?: string | null;
}

/** Proposition du second temps telle que le serveur l'a faite dans le fil (`SecondTemps.as_dict()`). */
export interface PropositionSecondTemps {
  uc: number;
  agents: string[];
  parts_agents: Record<string, number>;
  credits_agents: number;
  credits_reserve_juge: number;
  credits: number;
  credits_repli: number;
}

export interface SecondTempsServi {
  statut: 'attendu' | 'propose' | 'accepte' | 'refuse';
  proposition: PropositionSecondTemps | null;
}

/** Ce que la carte montre du second temps. */
export interface SecondTempsCarte {
  uc: number;
  agents: string[];
  parts: Record<string, number>;
  creditsAgents: number;
  reserveJuge: number;
  credits: number;
  creditsRepli: number;
}

export interface PauseOpus {
  etat: 'en_attente' | 'relance';
  depuis: string | null;
  echeance: string | null;
  relance_le: string | null;
  agent: string | null;
  estimation_appel: number;
  plafond: number;
  consommes: number;
  manque: number;
  objet?: 'plafond' | 'second_temps';
}

export interface CarteConsentement {
  modele: string;
  famille: { fr: string; en: string } | null;
  consommes: number;
  plafond: number;
  reste: number;
  parAppel: number;
  supplement: number;
  pourcentage: number;
  texteVersion: string;
  indisponible: string | null;
  /** Lot E : un appel attend la réponse (sinon : simple approche du montant). */
  enPause: boolean;
  relancee: boolean;
  /** Fin de l'attente en cours (ISO), servie par le serveur. */
  echeance: string | null;
  /** Mission WBS reprise (16/12/2026) : prénom de l'agent dont l'appel attend (pause) ; null hors pause. */
  agent: string | null;
  /** Le second temps proposé (et sans réponse) : la carte le présente au lieu d'un supplément. */
  secondTemps: SecondTempsCarte | null;
  /** Mission porte des cas d'usage (§0.5) : qui passera sur Sonnet si le client bascule (null : illisible). */
  agentsBascule: string[] | null;
  agentsBasculeIndisponible: string | null;
}

/** `agent_type` → prénom (même table que `pause_opus.PRENOMS` côté serveur). */
const PRENOMS: Record<string, string> = {
  pm: 'Sophie', ba: 'Olivia', research_analyst: 'Emma', emma: 'Emma',
  architect: 'Marcus', solution_architect: 'Marcus', marcus: 'Marcus',
};

/** Texte de Sophie à l'approche ou au plafond. Mission WBS reprise (16/12/2026) : l'agent nommé est
 *  celui dont l'appel attend (exécution 200 : Olivia, alors que la carte disait « Marcus » en dur) ;
 *  hors pause, aucun appel n'attend et aucun agent n'est nommé. */
export function texteAlertePlafond(c: CarteConsentement, lang: 'fr' | 'en'): string {
  const nb = (n: number) => n.toLocaleString(lang === 'fr' ? 'fr-FR' : 'en-US');
  const fam = libelleFamille(c.famille, lang);
  if (lang === 'fr') {
    const qui = c.agent ? (/^[AEIOUÉaeioué]/.test(c.agent) ? `d’${c.agent}` : `de ${c.agent}`) : 'Opus';
    return `Le montant ${fam} que vous avez accepté est presque atteint : ${nb(c.consommes)} crédits sur ` +
      `${nb(c.plafond)} (${c.pourcentage} %). Le prochain appel ${qui} est estimé à ${nb(c.parAppel)} crédits.`;
  }
  return `The ${fam} amount you accepted is nearly used: ${nb(c.consommes)} of ${nb(c.plafond)} credits ` +
    `(${c.pourcentage} %). The next ${c.agent ?? 'Opus'} call is estimated at ${nb(c.parAppel)} credits.`;
}

export function carteConsentement(c: ConsommationOpus | null | undefined): CarteConsentement | null {
  if (!c || !c.alerte || !c.consentement) return null;
  return {
    modele: c.consentement.modele,
    famille: c.consentement.famille ?? null,
    consommes: c.consommes,
    plafond: c.plafond,
    reste: c.reste,
    // Lot E : pendant la pause, l'estimation de l'appel réellement en attente.
    parAppel: c.pause ? c.pause.estimation_appel : c.credits_par_appel,
    supplement: c.supplement_propose,
    pourcentage: c.plafond ? Math.round((c.consommes / c.plafond) * 100) : 0,
    texteVersion: c.texte_version,
    indisponible: c.complements_indisponibles ?? null,
    enPause: !!c.pause,
    relancee: c.pause?.etat === 'relance',
    echeance: c.pause?.echeance ?? null,
    agent: c.pause?.agent ? (PRENOMS[c.pause.agent] ?? c.pause.agent) : null,
    secondTemps: secondTempsCarte(c.second_temps),
    agentsBascule: c.agents_bascule ?? null,
    agentsBasculeIndisponible: c.agents_bascule_indisponible ?? (c.agents_bascule ? null : 'liste non servie'),
  };
}

function secondTempsCarte(st: SecondTempsServi | null | undefined): SecondTempsCarte | null {
  const p = st?.statut === 'propose' ? st.proposition : null;
  if (!p) return null;
  return { uc: p.uc, agents: p.agents, parts: p.parts_agents, creditsAgents: p.credits_agents,
    reserveJuge: p.credits_reserve_juge, credits: p.credits, creditsRepli: p.credits_repli };
}

function nom(id: string): string {
  return id.charAt(0).toUpperCase() + id.slice(1);
}

function liste(ids: string[], et: string): string {
  const n = ids.map(nom);
  return n.length <= 1 ? n.join('') : `${n.slice(0, -1).join(', ')} ${et} ${n[n.length - 1]}`;
}

/** Texte de Sophie pour le second temps (chiffres servis, jamais recalculés). Sa version est
 *  `TEXTE_VERSION_SECOND_TEMPS` du serveur, servie dans `texte_version` et tracée avec la réponse. */
export function texteSecondTemps(st: SecondTempsCarte, lang: 'fr' | 'en'): string {
  const fr = lang === 'fr';
  const nb = (n: number) => n.toLocaleString(fr ? 'fr-FR' : 'en-US');
  const parts = st.agents.map((a) => `${nom(a)} ${nb(st.parts[a] ?? 0)}`).join(', ');
  const agents = liste(st.agents, fr ? 'et' : 'and');
  if (fr) {
    return `Olivia a rédigé ${st.uc} cas d’usage. Voici la suite, que vous avez acceptée dans son principe au lancement : ` +
      (st.agents.length ? `${agents} sur Opus : ${nb(st.creditsAgents)} crédits au plus${st.agents.length > 1 ? ` (${parts})` : ''}` : '') +
      (st.reserveJuge > 0 ? `${st.agents.length ? ', et ' : ''}${nb(st.reserveJuge)} crédits réservés à la relecture du SDS par le juge de qualité` : '') +
      `. Total : ${nb(st.credits)} crédits, pour cette exécution.` +
      (st.agents.length ? ` Avec Sonnet : ${nb(st.creditsRepli)} crédits au plus pour ${agents}.` : '');
  }
  return `Olivia wrote ${st.uc} use cases. Here is the next step, which you accepted in principle at launch: ` +
    (st.agents.length ? `${agents} on Opus: up to ${nb(st.creditsAgents)} credits${st.agents.length > 1 ? ` (${parts})` : ''}` : '') +
    (st.reserveJuge > 0 ? `${st.agents.length ? ', and ' : ''}${nb(st.reserveJuge)} credits reserved for the quality judge's review of the SDS` : '') +
    `. Total: ${nb(st.credits)} credits, for this run.` +
    (st.agents.length ? ` With Sonnet: up to ${nb(st.creditsRepli)} credits for ${agents}.` : '');
}
