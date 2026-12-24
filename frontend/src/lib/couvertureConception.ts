/** Essai 205 (24/12/2026) : « 95 % » en vert au-dessus de deux « Critical gaps » en rouge n'aidait pas à
 *  décider. Le titre compte les besoins ; la note pondérée passe en détail. Sans compte servi (ancien
 *  rapport), la note reste seule : rien n'est deviné. */
type Lang = 'fr' | 'en';

export function titreCouverture(
  c: { score: number; couverts?: number | null; total?: number | null; revisions?: number }, l: Lang,
): { principal: string; detail: string | null; complet: boolean } {
  const n = c.revisions ?? 0;
  const apres = n > 0 ? (l === 'fr' ? ` après ${n} révision${n > 1 ? 's' : ''}` : ` after ${n} revision${n > 1 ? 's' : ''}`) : '';
  // Arrondi vers le bas : 99,6 % avec un manque ne s'affiche pas « 100 % ».
  const note = Math.floor(c.score);
  if (c.couverts == null || !c.total) {
    return { principal: l === 'fr' ? `Couverture${apres} : ${note} %` : `Coverage${apres}: ${note}%`, detail: null, complet: c.score >= 100 };
  }
  const reste = c.total - c.couverts;
  const principal = l === 'fr'
    ? `${c.couverts} besoins sur ${c.total} trouvés dans la conception${apres}${reste > 0 ? `, ${reste} à vérifier` : ''}`
    : `${c.couverts} of ${c.total} needs found in the design${apres}${reste > 0 ? `, ${reste} to check` : ''}`;
  const detail = l === 'fr'
    ? `Note pondérée : ${note} %. Elle dit que chaque besoin a une réponse, pas que cette réponse est bonne : c'est l'objet de votre relecture.`
    : `Weighted score: ${note}%. It says each need has an answer, not that the answer is right: that is what your review is for.`;
  return { principal, detail, complet: reste <= 0 };
}

export function libelleGravite(g: string, l: Lang): string {
  const m: Record<string, { fr: string; en: string }> = {
    high: { fr: 'Important :', en: 'Important:' }, medium: { fr: 'Moyen :', en: 'Medium:' }, low: { fr: 'Mineur :', en: 'Minor:' },
  };
  return m[g]?.[l] ?? `${g} :`;
}
