/** S9 — information propre au modèle proposé, affichée là où le client l'accepte (`lib/noticesModeles`). */
import { useLang } from '../contexts/LangContext';
import { noticeModele } from '../lib/noticesModeles';

export default function NoticeModele({ modele }: { modele: string | null | undefined }) {
  const { lang } = useLang();
  const texte = noticeModele(modele, lang === 'fr' ? 'fr' : 'en');
  if (!texte) return null;
  return <p className="m-0 text-[12px] text-bone-2 leading-normal border-l-2 border-brass/50 pl-3" data-testid="notice-modele">{texte}</p>;
}
