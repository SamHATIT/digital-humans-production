/**
 * Textes des cartes de lancement (`ExecutionPage`) — mission du 19/12/2026, §2.
 *
 * Avant : « ≈ $0.11 · 3 to 5 minutes » (SDS) et « ≈ $0.40 · 6 to 12 minutes »
 * (BUILD), écrits en dur. Mesuré : le SDS Fontanel (67 cas d'usage) a coûté
 * ≈ 12 700 crédits pour un passage propre et duré plus d'une heure.
 *
 * Aucun chiffre ici : le serveur ne calcule pas de coût total avant le
 * lancement (`GET /execute/opus-estimate` ne couvre que la part Opus, et le
 * second temps dépend du nombre de cas d'usage, connu après Olivia). Le texte
 * dit donc ce qui sera soumis, et quand. Testé par
 * `frontend/tests/lancementSansChiffresInventes.test.ts`.
 */
export const TEXTES_LANCEMENT = {
  sds: {
    fr: 'Coût en crédits, selon le nombre de cas d’usage : si un agent passe par Opus, le montant vous est soumis avant le lancement, puis après les cas d’usage. Durée selon le périmètre — plus d’une heure pour une soixantaine de cas d’usage.',
    en: 'Cost in credits, depending on the number of use cases: if an agent runs on Opus, the amount is submitted to you before the launch, then after the use cases. Duration depends on the scope — over an hour for about sixty use cases.',
  },
  build: {
    fr: 'Coût en crédits et durée selon le SDS validé.',
    en: 'Cost in credits and duration depend on the approved SDS.',
  },
} as const;
