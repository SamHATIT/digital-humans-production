/**
 * Revue élément par élément (UI adaptative, lot A / A3).
 *
 * Un `ReviewProvider` entoure un livrable soumis à validation. Chaque élément
 * (BR, section d'architecture, objet du modèle de données, spécification
 * d'expert) porte un `ElementReview` : « OK » ou « À modifier » + commentaire.
 * L'envoi produit des annotations structurées, au contrat du backend
 * (`app/services/retour_client.py`) :
 * `{element_id, type_livrable, statut, commentaire}`.
 *
 * Hors d'un `ReviewProvider`, `ElementReview` ne rend rien : les mêmes rendus
 * servent à la lecture simple.
 */
import { useContext } from 'react';
import { Check, PencilLine, X } from 'lucide-react';

import { useLang } from '../../contexts/LangContext';

import { ReviewContext, type ReviewState, type Statut, type TypeLivrable } from './reviewState';

export function ReviewProvider({ state, children }: { state: ReviewState; children: React.ReactNode }) {
  return <ReviewContext.Provider value={state}>{children}</ReviewContext.Provider>;
}

export function ElementReview({
  elementId,
  type,
  label,
  compact = false,
}: {
  elementId: string;
  type: TypeLivrable;
  label?: string;
  compact?: boolean;
}) {
  const ctx = useContext(ReviewContext);
  const { t } = useLang();
  if (!ctx) return null;
  const current = ctx.annotations[elementId];
  const choose = (statut: Statut) => {
    if (current?.statut === statut) {
      ctx.clear(elementId);
      return;
    }
    ctx.set({ element_id: elementId, type_livrable: type, statut, commentaire: current?.commentaire ?? null });
  };
  const base = 'inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[11px] font-medium transition-colors';
  return (
    <div
      className={compact ? 'inline-flex flex-col gap-1' : 'mt-2 flex flex-col gap-1.5'}
      data-review-element={elementId}
      onClick={(e) => e.stopPropagation()}
    >
      <div className="flex items-center gap-1.5 flex-wrap">
        {label && <span className="text-[11px] text-bone-4 mr-1">{label}</span>}
        <button
          type="button"
          aria-pressed={current?.statut === 'ok'}
          onClick={() => choose('ok')}
          className={`${base} ${current?.statut === 'ok' ? 'bg-sage/20 border-sage/60 text-sage' : 'border-bone/15 text-bone-4 hover:text-sage hover:border-sage/40'}`}
        >
          <Check className="w-3 h-3" /> OK
        </button>
        <button
          type="button"
          aria-pressed={current?.statut === 'a_modifier'}
          onClick={() => choose('a_modifier')}
          className={`${base} ${current?.statut === 'a_modifier' ? 'bg-error/15 border-error/50 text-error' : 'border-bone/15 text-bone-4 hover:text-error hover:border-error/40'}`}
        >
          <PencilLine className="w-3 h-3" /> {t('To change', 'À modifier')}
        </button>
        {current && (
          <button type="button" onClick={() => ctx.clear(elementId)} className="text-bone-4 hover:text-bone" title={t('Remove', 'Retirer')} aria-label={t('Remove', 'Retirer')}>
            <X className="w-3 h-3" />
          </button>
        )}
      </div>
      {current?.statut === 'a_modifier' && (
        <textarea
          value={current.commentaire || ''}
          onChange={(e) => ctx.set({ ...current, commentaire: e.target.value })}
          placeholder={t('What should change — the agent will read this comment when it runs again.', "Ce qui doit changer — l'agent relira ce commentaire à la relance.")}
          className="w-full min-w-[260px] h-16 bg-ink-2 border border-error/30 rounded p-2 text-xs text-bone-2 placeholder-bone-4 focus:border-error outline-none resize-y"
        />
      )}
    </div>
  );
}
