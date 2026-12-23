// B3 (23/12/2026) — les deux états du BUILD d'un projet, et la relance d'un BUILD arrêté.

export const LIBELLES_BUILD: Record<string, { en: string; fr: string }> = {
  build_in_progress: { en: 'BUILD phase', fr: 'Phase BUILD' },
  build_completed: { en: 'BUILD complete', fr: 'BUILD terminé' },
};

const ARRETE = ['failed', 'cancelled'];

/** Même règle que le serveur (D2) : un projet en BUILD se relance si sa dernière exécution est arrêtée. */
export function peutRelancerBuild(statutProjet?: string | null, statutExecution?: string | null): boolean {
  return (statutProjet ?? '').toLowerCase() === 'build_in_progress'
    && ARRETE.includes((statutExecution ?? '').toLowerCase());
}
