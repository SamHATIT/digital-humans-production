import { useLang } from '../contexts/LangContext';
import { aiMistakeNotice } from '../lib/aiDisclosure';

/**
 * « <Prénom> est une IA et peut se tromper. » — charte du 27/11 (§2),
 * décision de Sam du 19/12 : sous la zone de saisie, au prénom de l'agent à
 * qui l'on écrit ; formulation collective si `prenom` est absent. Toujours
 * affichée, non masquable. Texte : `lib/aiDisclosure.ts`.
 */
export default function AiMistakeNotice({ prenom, className = '' }: { prenom?: string | null; className?: string }) {
  const { lang } = useLang();
  return (
    <p data-testid="ai-mistake-notice" className={`m-0 text-[11px] leading-snug text-bone-3 ${className}`}>
      {aiMistakeNotice(prenom, lang)}
    </p>
  );
}
