// Résumé lisible d'une réponse donnée à une interface OpenUI (lot B2 UI adaptative, F3).
// Le contexte est celui que les composants envoient (composants.tsx) et que le serveur
// stocke puis relit (`reponse_ui.context`, `context` des messages `openui_action`).

export type Traduire = <T>(en: T, fr: T) => T;

export interface ReponseQuestion {
  id?: string;
  label?: string;
  value?: unknown;
}

export interface ContexteAction {
  kind?: string;
  decision?: string;
  option_id?: string;
  option_label?: string;
  form?: string;
  answers?: ReponseQuestion[];
}

export function lireContexte(brut: unknown): ContexteAction | null {
  return brut && typeof brut === 'object' && !Array.isArray(brut) ? (brut as ContexteAction) : null;
}

/** Valeur d'une réponse en texte : listes jointes, oui/non traduits, vide dit. */
export function valeurEnTexte(valeur: unknown, t: Traduire): string {
  if (valeur === null || valeur === undefined || valeur === '') return t('(no answer)', '(sans réponse)');
  if (typeof valeur === 'boolean') return valeur ? t('Yes', 'Oui') : t('No', 'Non');
  if (Array.isArray(valeur)) return valeur.length ? valeur.map(String).join(', ') : t('(no answer)', '(sans réponse)');
  return String(valeur);
}

/** Lignes du résumé : le choix retenu, ou une ligne « question : réponse » par question. */
export function resumerAction(brut: unknown, t: Traduire): string[] {
  const c = lireContexte(brut);
  if (!c) return [];
  if (c.kind === 'decision' && c.option_label) return [t(`Chosen: ${c.option_label}`, `Choix retenu : ${c.option_label}`)];
  if (c.kind === 'answers' && Array.isArray(c.answers)) {
    return c.answers.map((r) => `${r.label || r.id || '?'} — ${valeurEnTexte(r.value, t)}`);
  }
  return [];
}
