/**
 * Affiche un message d'agent qui porte une interface OpenUI (lot B UI adaptative).
 *
 * Le message est la réponse du modèle en mode « inline » : du texte, et un bloc
 * ```openui-lang. Le texte passe par le même rendu markdown sûr que les autres
 * messages ; le programme passe par le `Renderer` d'OpenUI avec le catalogue
 * Digital·Humans. Le programme a déjà été contrôlé par le serveur (un message
 * invalide n'arrive jamais ici avec le format « openui ») ; une erreur de rendu
 * résiduelle est tout de même dite, pas tue.
 */
import './sansDevtools';
import { useState } from 'react';
import { Renderer, type ActionEvent, type OpenUIError } from '@openuidev/react-lang';
import { dhLibrary } from './library';
import { EtatInterfaceContext } from './etat';
import { decouper } from './decoupage';
import { renderInlineMarkdown } from '../lib/safeMarkdown';
import { useLang } from '../contexts/LangContext';

export interface EvenementInterface {
  message: string;
  context: Record<string, unknown>;
}

interface Props {
  contenu: string;
  verrouille: boolean;
  reponse?: string | null;
  /** Lot B2 (F3) : contexte de la réponse déjà donnée, réaffiché en lecture seule. */
  contexteReponse?: unknown;
  classesMarkdown: Record<string, string>;
  onEvenement: (e: EvenementInterface) => void;
}

export default function MessageOpenUI({ contenu, verrouille, reponse, contexteReponse, classesMarkdown, onEvenement }: Props) {
  const { t } = useLang();
  const { programme, avant, apres } = decouper(contenu);
  const [erreurs, setErreurs] = useState<OpenUIError[]>([]);

  const surAction = (e: ActionEvent) => {
    const ctx = (e.params?.context ?? null) as Record<string, unknown> | null;
    if (e.type !== 'continue_conversation' || !ctx) return;
    onEvenement({ message: e.humanFriendlyMessage, context: ctx });
  };

  const paragraphe = 'font-serif text-bone-2 text-[14px] leading-relaxed whitespace-pre-wrap break-words';
  return (
    <div className="flex flex-col gap-2" data-testid="openui-message">
      {avant && <p className={paragraphe}>{renderInlineMarkdown(avant, classesMarkdown)}</p>}
      {programme && (
        <EtatInterfaceContext.Provider value={{ verrouille, reponse, contexte: contexteReponse }}>
          <Renderer
            library={dhLibrary}
            response={programme}
            isStreaming={false}
            publishObservability={false}
            onAction={surAction}
            onError={(liste) => setErreurs(liste.filter((x) => x.severity !== 'warning'))}
          />
        </EtatInterfaceContext.Provider>
      )}
      {erreurs.length > 0 && (
        <p className="font-mono text-[10px] text-warning" data-testid="openui-erreur-rendu">
          ⚠ {t('Part of this interface could not be displayed', "Une partie de l'interface n'a pas pu être affichée")} (
          {erreurs.map((x) => x.code).join(', ')}).
        </p>
      )}
      {apres && <p className={paragraphe}>{renderInlineMarkdown(apres, classesMarkdown)}</p>}
    </div>
  );
}
