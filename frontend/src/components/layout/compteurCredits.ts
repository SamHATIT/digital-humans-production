/**
 * Compteur de crédits de l'en-tête (08/12/2026, demande de Sam) : on affiche le CONSOMMÉ sur
 * le quota (« 5 412 / 100 000 ») et la barre suit le consommé. Avant, le nombre affiché était
 * le restant (« 94 711 / 100 000 »), lu comme une consommation proche du plafond.
 *
 * - Palier payant : quota = crédits inclus + dépassement accordé ; consommé = used_credits.
 * - Palier Free (included = 0, plafond journalier) : quota = plafond du jour ; consommé = daily_used.
 * - Restant = quota − consommé, jamais négatif (donné au survol).
 */
export interface SoldeCredits {
  available: number;
  included_credits: number;
  used_credits: number;
  overage_credits: number;
  daily_cap: number | null;
  daily_used: number;
}

export interface Compteur {
  consomme: number;
  quota: number;
  restant: number;
  /** Part consommée du quota, bornée à [0, 1] ; 0 si pas de quota. */
  ratio: number;
}

export function compteurCredits(b: SoldeCredits): Compteur {
  const free = b.daily_cap != null && b.included_credits === 0;
  const quota = free ? b.daily_cap ?? 0 : b.included_credits + (b.overage_credits || 0);
  const consomme = free ? b.daily_used : b.used_credits;
  const restant = Math.max(0, quota - consomme);
  const ratio = quota > 0 ? Math.min(1, Math.max(0, consomme / quota)) : 0;
  return { consomme, quota, restant, ratio };
}

/** Packs de recharge (14/12/2026) : champs ajoutés au solde par `/api/billing/balance`. */
export interface SoldePacks {
  packs_credits?: number;
  packs_expiration_proche?: string | null;
}

/** Ligne « packs » du compteur, à part des inclus du mois : crédits restants et expiration la plus
 *  proche (AAAA-MM-JJ). Null sans pack. Depuis le 15/12/2026 (décision de Sam), les packs sont
 *  perdus quand la résiliation prend effet : un compte Free n'en a plus, il n'y a plus d'état « gelé ». */
export function lignePacks(b: SoldePacks): { credits: number; expiration: string | null } | null {
  const credits = b.packs_credits ?? 0;
  if (credits <= 0) return null;
  return {
    credits,
    expiration: b.packs_expiration_proche ? b.packs_expiration_proche.slice(0, 10) : null,
  };
}
