/**
 * Relancer un SDS terminé à partir du WBS (demande de Sam du 23/12/2026, exécution 204).
 * Deux temps : le bouton, puis la confirmation qui dit ce qui sera remplacé. Un refus du
 * serveur (409, raison dite) est affiché tel quel.
 */
import { useState } from 'react';
import { useLang } from '../contexts/LangContext';
import { TEXTES_RELANCE_WBS as T } from './logique/relanceWbs';
import { Avatar, Bouton, NomAgent } from './ui';

export default function RelanceWbs({ relancer, onLancee }: {
  relancer: () => Promise<unknown>;
  onLancee: () => void;
}) {
  const { t } = useLang();
  const [confirmer, setConfirmer] = useState(false);
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);

  const lancer = async () => {
    setEnCours(true);
    setErreur(null);
    try {
      await relancer();
      setConfirmer(false);
      onLancee();
    } catch (e) {
      setErreur(e instanceof Error ? e.message : String(e));
    } finally {
      setEnCours(false);
    }
  };

  return (
    <div className="flex gap-3.5" data-testid="relance-wbs">
      <Avatar agent="architect" />
      <div className="flex flex-col gap-2.5">
        <NomAgent agent="architect" />
        <p className="m-0 text-bone-2">{t(T.invite.en, T.invite.fr)}</p>
        {confirmer && <p className="m-0 text-bone-3 text-[13px]" data-testid="relance-wbs-avertissement">
          {t(T.avertissement.en, T.avertissement.fr)}</p>}
        <div className="flex gap-2 flex-wrap">
          {!confirmer
            ? <Bouton data-testid="relance-wbs-bouton" onClick={() => setConfirmer(true)}>{t(T.bouton.en, T.bouton.fr)}</Bouton>
            : <>
                <Bouton variante="plein" data-testid="relance-wbs-confirmer" disabled={enCours}
                  onClick={() => void lancer()}>{t(T.confirmer.en, T.confirmer.fr)}</Bouton>
                <Bouton variante="discret" disabled={enCours}
                  onClick={() => { setConfirmer(false); setErreur(null); }}>{t(T.annuler.en, T.annuler.fr)}</Bouton>
              </>}
        </div>
        {erreur && <p className="m-0 text-error text-[12px]" role="alert" data-testid="relance-wbs-erreur">{erreur}</p>}
      </div>
    </div>
  );
}
