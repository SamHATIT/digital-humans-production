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
}

export function carteConsentement(c: ConsommationOpus | null | undefined): CarteConsentement | null {
  if (!c || !c.alerte || !c.consentement) return null;
  return {
    modele: c.consentement.modele,
    famille: c.consentement.famille ?? null,
    consommes: c.consommes,
    plafond: c.plafond,
    reste: c.reste,
    parAppel: c.credits_par_appel,
    supplement: c.supplement_propose,
    pourcentage: c.plafond ? Math.round((c.consommes / c.plafond) * 100) : 0,
    texteVersion: c.texte_version,
    indisponible: c.complements_indisponibles ?? null,
  };
}
