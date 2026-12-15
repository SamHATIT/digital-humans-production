/**
 * Packs de recharge de crédits — décisions de Sam du 14/12/2026 (18 h 19).
 *
 * 1 500 crédits à 10 €, 5 000 à 30 €, 20 000 à 110 € (HT), pour Pro et Team ; les crédits inclus
 * du mois se consomment d'abord ; un pack vaut 12 mois. Le catalogue vient du serveur
 * (`GET /api/billing/packs`), jamais en dur ; un pack sans prix Stripe est montré indisponible avec
 * sa raison ; un refus d'achat est montré (règle 6). Testé par `tests/packsCredits.test.ts`.
 */

export interface PackServeur {
  pack: string;
  credits: number;
  prix_ht_centimes: number;
  devise: string;
  disponible: boolean;
  raison: string | null;
}

export interface ListePacks {
  packs: PackServeur[];
  validite_mois: number;
  paliers: string[];
  achetable: boolean;
  refus: { code: string; raison: string } | null;
}

export interface PackAffiche {
  pack: string;
  titre: string;
  prix: string;
  parCredit: string;
  achetable: boolean;
  note: string | null;
}

export function prixHT(centimes: number, lang: 'fr' | 'en'): string {
  const euros = centimes / 100;
  if (lang === 'fr') {
    return `${euros.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} € HT`;
  }
  return `€${euros.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} excl. VAT`;
}

function centimesParCredit(p: PackServeur, lang: 'fr' | 'en'): string {
  const c = p.prix_ht_centimes / p.credits;
  const n = c.toLocaleString(lang === 'fr' ? 'fr-FR' : 'en-US', { maximumFractionDigits: 3 });
  return lang === 'fr' ? `${n} c HT / crédit` : `${n}¢ excl. VAT / credit`;
}

export function blocPacks(liste: ListePacks, lang: 'fr' | 'en') {
  const fr = lang === 'fr';
  const visible = !(liste.refus && liste.refus.code === 'palier');
  const packs: PackAffiche[] = liste.packs.map((p) => ({
    pack: p.pack,
    titre: `${p.credits.toLocaleString(fr ? 'fr-FR' : 'en-US')} ${fr ? 'crédits' : 'credits'}`,
    prix: prixHT(p.prix_ht_centimes, lang),
    parCredit: centimesParCredit(p, lang),
    achetable: liste.achetable && p.disponible,
    note: p.disponible ? null : (fr ? `Indisponible : ${p.raison}` : `Unavailable: ${p.raison}`),
  }));
  const regles = fr
    ? `Valables ${liste.validite_mois} mois à compter de l’achat. Les crédits inclus du mois d’abord, puis ceux des packs, du plus ancien au plus récent. Réservés aux abonnements Pro et Team. Lorsque la résiliation de l’abonnement prend effet, les crédits non utilisés des packs sont perdus, sans remboursement.`
    : `Valid for ${liste.validite_mois} months from purchase. Your monthly included credits are used first, then pack credits, oldest first. Pro and Team plans only. When your subscription cancellation takes effect, unused pack credits are lost, with no refund.`;
  return { visible, packs, regles, refus: liste.refus ? liste.refus.raison : null };
}

/** Motif lisible d'un refus de `POST /api/billing/packs/{pack}/checkout`. */
export function motifRefusAchat(statut: number, corps: unknown): string {
  const detail = (corps as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string' && detail) return detail;
  const message = (detail as { message?: unknown } | undefined)?.message;
  if (typeof message === 'string' && message) return message;
  return `HTTP ${statut}`;
}

export async function listerPacks(): Promise<ListePacks | null> {
  const token = localStorage.getItem('token');
  if (!token) return null;
  const res = await fetch('/api/billing/packs', { headers: { Authorization: `Bearer ${token}` } });
  if (!res.ok) throw new Error(motifRefusAchat(res.status, await res.json().catch(() => null)));
  return res.json();
}

export async function acheterPack(pack: string): Promise<void> {
  const token = localStorage.getItem('token');
  if (!token) throw new Error('non connecté');
  const res = await fetch(`/api/billing/packs/${encodeURIComponent(pack)}/checkout`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({}),
  });
  if (!res.ok) throw new Error(motifRefusAchat(res.status, await res.json().catch(() => null)));
  const { url } = await res.json();
  if (!url) throw new Error('session sans url');
  window.location.href = url;
}
