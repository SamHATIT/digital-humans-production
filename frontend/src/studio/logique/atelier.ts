/**
 * Mission UI-S, S5 — gestes de l'atelier (valider, annoter, demander une
 * reprise) : ils partent dans le fil comme messages à l'agent. L'état d'une
 * ligne est relu dans ces messages (historique du chat), pas dans un état
 * local qui se perdrait : aucune route ne stocke encore la validation d'un cas
 * d'usage (à ouvrir côté serveur, listé pour l'intégration).
 */
export type Geste = 'valider' | 'annoter' | 'reprendre';
export type EtatLigne = 'valide' | 'annote' | 'reprise';

const PHRASES: Record<Geste, { fr: (id: string) => string; en: (id: string) => string }> = {
  valider: { fr: (id) => `Je valide ${id}.`, en: (id) => `I validate ${id}.` },
  annoter: { fr: (id) => `Annotation sur ${id} :`, en: (id) => `Note on ${id}:` },
  reprendre: { fr: (id) => `Merci de reprendre ${id} :`, en: (id) => `Please rework ${id}:` },
};

const ETAT: Record<Geste, EtatLigne> = { valider: 'valide', annoter: 'annote', reprendre: 'reprise' };

export function phraseGeste(g: Geste, id: string, lang: 'fr' | 'en'): string {
  return PHRASES[g][lang](id);
}

const echapper = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** Motifs des deux langues : `Je valide X.`, `Annotation sur X :`, `Merci de reprendre X :`… */
const MOTIFS: [Geste, RegExp][] = (Object.keys(PHRASES) as Geste[]).flatMap((g) => (['fr', 'en'] as const).map((l) => {
  const gabarit = echapper(PHRASES[g][l]('§')).replace('§', '([A-Z]{2,4}-[\\w-]+)');
  return [g, new RegExp(`^\\s*${gabarit}`)] as [Geste, RegExp];
}));

export function etatsAtelier(
  messages: { role: string; agent: string; contenu: string; at: string | null }[],
  agent: string,
): Map<string, EtatLigne> {
  const out = new Map<string, EtatLigne>();
  const tries = messages.filter((m) => m.role === 'user' && m.agent === agent)
    .sort((a, b) => (a.at || '').localeCompare(b.at || ''));
  for (const m of tries) {
    for (const [g, re] of MOTIFS) {
      const x = re.exec(m.contenu);
      if (x) { out.set(x[1].replace(/[.:]$/, ''), ETAT[g]); break; }
    }
  }
  return out;
}
