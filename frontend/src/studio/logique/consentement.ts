/**
 * Mission UI-S, S7 — la carte de consentement de Sophie, dans le fil.
 * Construite seulement quand le serveur signale l'alerte
 * (`/api/studio/executions/{id}/consommation-opus`) ; les chiffres sont ceux
 * qu'il sert, jamais recalculés ici.
 */
export interface ConsommationOpus {
  consentement: { decision: string; modele: string } | null;
  plafond: number;
  consommes: number;
  reste: number;
  credits_par_appel: number;
  alerte: boolean;
  bascule_sonnet: boolean;
  supplement_propose: number;
  texte_version: string;
}

export interface CarteConsentement {
  modele: string;
  consommes: number;
  plafond: number;
  reste: number;
  parAppel: number;
  supplement: number;
  pourcentage: number;
  texteVersion: string;
}

export function carteConsentement(c: ConsommationOpus | null | undefined): CarteConsentement | null {
  if (!c || !c.alerte || !c.consentement) return null;
  return {
    modele: c.consentement.modele,
    consommes: c.consommes,
    plafond: c.plafond,
    reste: c.reste,
    parAppel: c.credits_par_appel,
    supplement: c.supplement_propose,
    pourcentage: c.plafond ? Math.round((c.consommes / c.plafond) * 100) : 0,
    texteVersion: c.texte_version,
  };
}
