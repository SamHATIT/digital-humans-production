/** S9 — information propre au modèle proposé, affichée là où le client l'accepte (`lib/noticesModeles`).
 *  Avec `onCompris`, une case à cocher commande le bouton d'accord (`accordPossible`) ; refuser reste libre. */
import { useLang } from '../contexts/LangContext';
import { COMPRIS_NOTICE, noticeModele } from '../lib/noticesModeles';

export default function NoticeModele({ modele, compris = false, onCompris }: {
  modele: string | null | undefined;
  compris?: boolean;
  onCompris?: (v: boolean) => void;
}) {
  const { lang } = useLang();
  const l = lang === 'fr' ? 'fr' : 'en';
  const texte = noticeModele(modele, l);
  if (!texte) return null;
  if (!onCompris) {
    return <p className="m-0 text-[12px] text-bone-2 leading-normal border-l-2 border-brass/50 pl-3" data-testid="notice-modele">{texte}</p>;
  }
  return (
    <div className="border border-brass/60 bg-brass/10 rounded-xl p-3 flex flex-col gap-2.5" data-testid="notice-modele">
      <p className="m-0 text-[13px] text-bone leading-normal">{texte}</p>
      <label className="flex items-start gap-2.5 text-[13px] text-bone cursor-pointer leading-normal">
        <input type="checkbox" checked={compris} onChange={(e) => onCompris(e.target.checked)}
          className="mt-0.5 h-4 w-4 shrink-0 accent-brass" data-testid="notice-compris" />
        <span>{COMPRIS_NOTICE[l]}</span>
      </label>
    </div>
  );
}
