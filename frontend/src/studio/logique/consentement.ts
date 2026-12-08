/**
 * Mission UI-S, S7 — la carte de consentement de Sophie, dans le fil.
 * Construite seulement quand le serveur signale l'alerte
 * (`/api/studio/executions/{id}/consommation-opus`) ; les chiffres sont ceux
 * qu'il sert, jamais recalculés ici.
 */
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
  };
}
