/**
 * État de la revue élément par élément (UI adaptative, lot A / A3).
 * Contrat des annotations : app/services/retour_client.py (backend).
 */
import { createContext, useCallback, useMemo, useState } from 'react';

export type TypeLivrable = 'business_requirement' | 'architecture' | 'expert_spec';
export type Statut = 'ok' | 'a_modifier';

export interface Annotation {
  element_id: string;
  type_livrable: TypeLivrable;
  statut: Statut;
  commentaire: string | null;
}

export interface ReviewState {
  annotations: Record<string, Annotation>;
  set: (a: Annotation) => void;
  clear: (elementId: string) => void;
}

export const ReviewContext = createContext<ReviewState | null>(null);

export function useReviewState() {
  const [annotations, setAnnotations] = useState<Record<string, Annotation>>({});
  const set = useCallback((a: Annotation) => setAnnotations((prev) => ({ ...prev, [a.element_id]: a })), []);
  const clear = useCallback((elementId: string) => {
    setAnnotations((prev) => {
      const next = { ...prev };
      delete next[elementId];
      return next;
    });
  }, []);
  return useMemo(() => ({ annotations, set, clear }), [annotations, set, clear]);
}

/** Annotations prêtes à l'envoi. Un « À modifier » sans commentaire est
 * signalé (le backend le refuserait) plutôt qu'envoyé. */
export function annotationsAEnvoyer(state: { annotations: Record<string, Annotation> }): {
  annotations: Annotation[];
  incompletes: string[];
} {
  const all = Object.values(state.annotations);
  const incompletes = all
    .filter((a) => a.statut === 'a_modifier' && !(a.commentaire || '').trim())
    .map((a) => a.element_id);
  return {
    annotations: all.map((a) => ({ ...a, commentaire: (a.commentaire || '').trim() || null })),
    incompletes,
  };
}

export function compter(state: { annotations: Record<string, Annotation> }) {
  const all = Object.values(state.annotations);
  return {
    ok: all.filter((a) => a.statut === 'ok').length,
    aModifier: all.filter((a) => a.statut === 'a_modifier').length,
  };
}

