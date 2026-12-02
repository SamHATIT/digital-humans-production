// État qu'un message fournit à son interface OpenUI (lot B UI adaptative).
import { createContext } from 'react';

export interface EtatInterface {
  /** Interface ancienne ou déjà répondue : plus cliquable. */
  verrouille: boolean;
  /** Ce que le client a répondu (relu depuis l'historique), affiché à la place des boutons. */
  reponse?: string | null;
}
export const EtatInterfaceContext = createContext<EtatInterface>({ verrouille: false });
