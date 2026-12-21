/**
 * Gestes de l'atelier (valider, annoter, demander une reprise).
 *
 * Mission plateforme Fontanel (16/12/2026, §4). Avant : chaque geste partait
 * comme message au chat de l'agent et l'état d'une ligne était relu dans ces
 * messages ; la révision de Marcus ne lisait que la décision de la porte
 * (`validation_history`). Sur l'exécution 200, Sam a validé AD-01 à AD-10 dans
 * l'atelier : rien n'était enregistré (porte approuvée sans annotation).
 *
 * Désormais, deux modes, dits au client :
 * - `decision` : document « conception » ET porte d'architecture ouverte. Chaque
 *   geste est une annotation structurée rangée côté serveur
 *   (`/execute/{id}/revue-atelier/{AD-xx}`), portée par la décision de la porte
 *   (Approuver / Demander une révision) et relue par Marcus à la révision.
 * - `remarque` : tout le reste (exigences, cas d'usage hors de leur porte,
 *   conception hors porte).
 * Mission porte des cas d'usage (20/12/2026) : le document « cas » est en mode
 * `decision` pendant la porte des cas d'usage (gestes de `logique/revueCas.ts`). Le geste est un message à l'agent dans le fil ; l'atelier le dit et
 *   n'affiche aucun état « validé ».
 */
import type { DocumentAtelier } from './mode';

export type Geste = 'valider' | 'annoter' | 'reprendre';
export type EtatLigne = 'valide' | 'annote' | 'reprise';
export type ModeAtelier = 'decision' | 'remarque';

export interface AnnotationAtelier {
  element_id: string;
  statut: 'ok' | 'a_modifier';
  commentaire: string | null;
}

export interface RevueAtelier {
  porte_ouverte: boolean;
  decisions: string[];
  annotations: AnnotationAtelier[];
  compte: { valide: number; annote: number; reprise: number };
}

type Texte = { fr: string; en: string };

/** Portes ouvertes de l'exécution. Mission porte des cas d'usage (20/12/2026, §0.6) : chaque
 *  document a la sienne — « cas » pendant la revue des cas d'usage, « conception » pendant la porte
 *  d'architecture ; « exigences » n'a pas de mode décision dans l'atelier (salle de revue des BR). */
export interface PortesOuvertes { architecture: boolean; casUsage: boolean }

export function modeAtelier(document: DocumentAtelier, portes: PortesOuvertes): ModeAtelier {
  if (document === 'conception') return portes.architecture ? 'decision' : 'remarque';
  if (document === 'cas') return portes.casUsage ? 'decision' : 'remarque';
  return 'remarque';
}

/** État d'une ligne d'après l'annotation rangée côté serveur (seule source). */
export function etatsRevue(annotations: AnnotationAtelier[] | null | undefined): Map<string, EtatLigne> {
  const out = new Map<string, EtatLigne>();
  for (const a of annotations || []) {
    out.set(a.element_id, a.statut === 'a_modifier' ? 'reprise' : (a.commentaire || '').trim() ? 'annote' : 'valide');
  }
  return out;
}

/** Corps du geste pour le serveur, ou l'erreur à montrer (rien n'est envoyé). */
export function corpsGeste(g: Geste, commentaire: string): { statut: 'ok' | 'a_modifier'; commentaire: string | null } | { erreur: Texte } {
  const c = commentaire.trim();
  if (g === 'valider') return { statut: 'ok', commentaire: null };
  if (!c) {
    return {
      erreur: g === 'annoter'
        ? { fr: 'Écrivez votre annotation avant de l’enregistrer.', en: 'Write your note before saving it.' }
        : { fr: 'Dites ce qu’il faut reprendre : c’est ce que Marcus lira.', en: 'Say what must be reworked: that is what Marcus will read.' },
    };
  }
  return { statut: g === 'annoter' ? 'ok' : 'a_modifier', commentaire: c };
}

/** Décisions sans geste (pour « Valider la conception » : on ne touche pas à ce qui est déjà marqué). */
export function decisionsSansGeste(decisions: string[], annotations: AnnotationAtelier[]): string[] {
  const marquees = new Set(annotations.map((a) => a.element_id));
  return decisions.filter((d) => !marquees.has(d));
}

/** Phrase pré-remplie dans le fil en mode `remarque`. */
export function phraseRemarque(id: string, lang: 'fr' | 'en'): string {
  return lang === 'fr' ? `À propos de ${id} : ` : `About ${id}: `;
}

/** Textes montrés au client (repris tels quels dans le rapport de mission). */
export const TEXTES_ATELIER = {
  bandeauDecision: {
    fr: 'Vos gestes sur les décisions sont enregistrés pour la porte d’architecture. Ils partent avec votre décision dans la salle de revue : « Approuver » les garde comme validés ; « Demander une révision » envoie vos reprises et vos annotations à Marcus.',
    en: 'Your actions on the decisions are saved for the architecture gate. They go with your decision in the review room: “Approve” keeps them as validated; “Request a revision” sends your rework requests and notes to Marcus.',
  },
  bandeauRemarque: {
    fr: 'Ici, vos gestes sont des remarques envoyées à l’agent dans le fil : ils ne sont pas enregistrés comme décision et ne relancent aucune reprise.',
    en: 'Here, your actions are remarks sent to the agent in the thread: they are not saved as a decision and do not trigger any rework.',
  },
  bandeauConceptionHorsPorte: {
    fr: 'La porte d’architecture n’est pas ouverte : vos gestes seraient des remarques à Marcus dans le fil, pas des décisions enregistrées.',
    en: 'The architecture gate is not open: your actions would be remarks to Marcus in the thread, not saved decisions.',
  },
  conversationDecision: {
    fr: 'Vos gestes à droite sont enregistrés pour la porte d’architecture ; écrivez-moi ici pour en discuter.',
    en: 'Your actions on the right are saved for the architecture gate; write to me here to discuss them.',
  },
  conversationRemarque: {
    fr: 'Vos remarques à droite me parviennent comme messages ; elles ne sont pas enregistrées comme décision.',
    en: 'Your remarks on the right reach me as messages; they are not saved as a decision.',
  },
  salleResume: {
    fr: (c: { valide: number; annote: number; reprise: number }) =>
      `Atelier : ${c.valide} décision(s) validée(s), ${c.annote} annotée(s), ${c.reprise} reprise(s) demandée(s) — elles partent avec votre décision.`,
    en: (c: { valide: number; annote: number; reprise: number }) =>
      `Workshop: ${c.valide} decision(s) validated, ${c.annote} annotated, ${c.reprise} rework request(s) — they go with your decision.`,
  },
} as const;
