/**
 * Mission UI-S, S7 — le consentement dans le fil, pas dans un bandeau : quand
 * le montant Opus accepté approche, Sophie le dit avec une carte à deux choix.
 * Chiffres servis par `/api/studio/executions/{id}/consommation-opus` ; la
 * décision est tracée par `/consentement-complementaire`.
 *
 * Mission G (G0) : le routeur lit désormais le supplément accepté et la bascule
 * (`consentement_opus_service.verifier_pour_appel`). Ce que la carte ne fait pas
 * encore : mettre l'exécution en pause en attendant la réponse ; le texte le dit.
 */
import { useState } from 'react';
import { useLang } from '../contexts/LangContext';
import { api } from '../services/api';
import { carteConsentement, type ConsommationOpus } from './logique/consentement';
import { libelleFamille } from './logique/activite';
import { Avatar, Bouton, Carte, NomAgent } from './ui';

export default function CarteConsentementOpus({ executionId, conso, onDecision }: {
  executionId: number;
  conso: ConsommationOpus | null;
  onDecision: () => void;
}) {
  const { t, lang } = useLang();
  const [envoi, setEnvoi] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const c = carteConsentement(conso);
  if (!c) return null;
  const nb = (n: number) => n.toLocaleString(lang === 'fr' ? 'fr-FR' : 'en-US');
  const decider = async (decision: 'supplement_accepte' | 'bascule_sonnet') => {
    setEnvoi(true);
    setErreur(null);
    try {
      await api.post(`/api/studio/executions/${executionId}/consentement-complementaire`, {
        decision, credits_supplementaires: decision === 'supplement_accepte' ? c.supplement : 0, texte_version: c.texteVersion,
      });
      onDecision();
    } catch (e) {
      setErreur(e instanceof Error ? e.message : String(e));
    } finally {
      setEnvoi(false);
    }
  };
  return (
    <div className="flex gap-3.5" data-testid="carte-consentement">
      <Avatar agent="pm" />
      <div className="flex flex-col gap-2.5 min-w-0 flex-1">
        <NomAgent agent="pm" />
        <p className="m-0 leading-relaxed text-bone-2">
          {t(
            `The ${libelleFamille(c.famille, 'en')} amount you accepted is nearly used: ${nb(c.consommes)} of ${nb(c.plafond)} credits (${c.pourcentage} %). The next Marcus call is estimated at ${nb(c.parAppel)} credits.`,
            `Le montant ${libelleFamille(c.famille, 'fr')} que vous avez accepté est presque atteint : ${nb(c.consommes)} crédits sur ${nb(c.plafond)} (${c.pourcentage} %). Le prochain appel de Marcus est estimé à ${nb(c.parAppel)} crédits.`,
          )}
        </p>
        <Carte>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('Consumed', 'Consommés')}</p><p className="m-0 mt-1 font-mono text-[16px]">{nb(c.consommes)}</p></div>
            <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('Accepted', 'Acceptés')}</p><p className="m-0 mt-1 font-mono text-[16px]">{nb(c.plafond)}</p></div>
            <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('Proposed extra', 'Supplément proposé')}</p><p className="m-0 mt-1 font-mono text-[16px] text-brass">+ {nb(c.supplement)}</p></div>
          </div>
          <p className="m-0 text-[12px] text-bone-3 leading-normal">
            {t(
              'The run keeps going meanwhile: without an answer, the call that would exceed the amount goes to Sonnet, and it is announced.',
              'L’exécution continue en attendant : sans réponse, l’appel qui dépasserait le montant passe sur Sonnet, et c’est annoncé.',
            )}
          </p>
          {c.indisponible && (
            <p className="m-0 text-warning text-[12px]" role="status" data-testid="consentement-indisponible">
              {t('Your answer cannot be recorded yet', 'Votre réponse ne peut pas encore être enregistrée')} : {c.indisponible}.
            </p>
          )}
          {erreur && <p className="m-0 text-error text-[13px]" role="alert">{erreur}</p>}
          <div className="flex gap-2 flex-wrap">
            <Bouton variante="plein" disabled={envoi || !!c.indisponible} onClick={() => void decider('supplement_accepte')}>
              {t(`Continue on Opus (+ ${nb(c.supplement)} credits)`, `Continuer sur Opus (+ ${nb(c.supplement)} crédits)`)}
            </Bouton>
            <Bouton disabled={envoi || !!c.indisponible} onClick={() => void decider('bascule_sonnet')}>{t('Switch to Sonnet', 'Passer sur Sonnet')}</Bouton>
          </div>
        </Carte>
      </div>
    </div>
  );
}
