/**
 * Mission UI-S, S7 — le consentement dans le fil, pas dans un bandeau : quand
 * le montant Opus accepté approche, Sophie le dit avec une carte à deux choix.
 * Chiffres servis par `/api/studio/executions/{id}/consommation-opus` ; la
 * décision est tracée par `/consentement-complementaire`.
 *
 * Mission G (G0) : le routeur lit désormais le supplément accepté et la bascule
 * (`consentement_opus_service.verifier_pour_appel`). Correctifs Vauclerc, lot E :
 * au plafond, l'appel d'un agent attend la réponse (relance dans le fil, puis
 * Sonnet sans réponse) ; la carte dit alors l'appel en attente et son échéance.
 *
 * Consentement en deux temps (15/12/2026) : après Olivia, la même carte présente le second temps
 * (cas d'usage, Emma et Marcus, réserve du juge) ; la réponse part par la même route, avec la
 * version du texte du second temps servie par le serveur.
 */
import { useState } from 'react';
import { useLang } from '../contexts/LangContext';
import { api } from '../services/api';
import { carteConsentement, texteAlertePlafond, texteSecondTemps, type ConsommationOpus } from './logique/consentement';
import NoticeModele from '../components/NoticeModele';
import { accordPossible } from '../lib/noticesModeles';
import { texteBascule } from './logique/revueCas';
import { Avatar, Bouton, Carte, NomAgent } from './ui';

export default function CarteConsentementOpus({ executionId, conso, onDecision }: {
  executionId: number;
  conso: ConsommationOpus | null;
  onDecision: () => void;
}) {
  const { t, lang } = useLang();
  const [envoi, setEnvoi] = useState(false);
  const [compris, setCompris] = useState(false);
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
        <p className="m-0 leading-relaxed text-bone-2" data-testid={c.secondTemps ? 'carte-second-temps' : undefined}>
          {c.secondTemps ? texteSecondTemps(c.secondTemps, lang === 'fr' ? 'fr' : 'en')
            : texteAlertePlafond(c, lang === 'fr' ? 'fr' : 'en')}
        </p>
        <Carte>
          {c.secondTemps ? (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('Use cases', 'Cas d’usage')}</p><p className="m-0 mt-1 font-mono text-[16px]">{nb(c.secondTemps.uc)}</p></div>
            <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('Quality judge (reserved)', 'Juge de qualité (réservé)')}</p><p className="m-0 mt-1 font-mono text-[16px]">{nb(c.secondTemps.reserveJuge)}</p></div>
            <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('Proposed', 'Proposé')}</p><p className="m-0 mt-1 font-mono text-[16px] text-brass">{nb(c.secondTemps.credits)}</p></div>
          </div>
          ) : (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('Consumed', 'Consommés')}</p><p className="m-0 mt-1 font-mono text-[16px]">{nb(c.consommes)}</p></div>
            <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('Accepted', 'Acceptés')}</p><p className="m-0 mt-1 font-mono text-[16px]">{nb(c.plafond)}</p></div>
            <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('Proposed extra', 'Supplément proposé')}</p><p className="m-0 mt-1 font-mono text-[16px] text-brass">+ {nb(c.supplement)}</p></div>
          </div>
          )}
          <p className="m-0 text-[12px] text-bone-3 leading-normal">
            {c.enPause ? t(
              `The call is waiting for your answer${c.echeance ? ` until ${new Date(c.echeance).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })}` : ''}. ${c.relancee ? 'Without an answer by then, it goes to Sonnet, and it is announced.' : 'Without an answer, I will remind you here, then it goes to Sonnet.'}`,
              `L’appel attend votre réponse${c.echeance ? ` jusqu’à ${new Date(c.echeance).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })}` : ''}. ${c.relancee ? 'Sans réponse d’ici là, il passe sur Sonnet, et c’est annoncé.' : 'Sans réponse, je vous relance ici, puis il passe sur Sonnet.'}`,
            ) : t(
              'When the amount is reached, the next call will wait for your answer: without one, a reminder here, then Sonnet, announced.',
              'Quand le montant sera atteint, l’appel suivant attendra votre réponse : sans réponse, une relance ici, puis Sonnet, et c’est annoncé.',
            )}
          </p>
          {c.indisponible && (
            <p className="m-0 text-warning text-[12px]" role="status" data-testid="consentement-indisponible">
              {t('Your answer cannot be recorded yet', 'Votre réponse ne peut pas encore être enregistrée')} : {c.indisponible}.
            </p>
          )}
          {!c.secondTemps && (
            // Mission porte des cas d'usage (§0.5) : qui passera sur Sonnet. Exécution 202 : la carte ne
            // le disait pas ; Olivia, Emma et Marcus ont basculé (et le second temps n'a pas été proposé).
            <p className="m-0 text-[13px] text-bone-2" data-testid="bascule-agents">
              {t('If you switch to Sonnet', 'Si vous passez sur Sonnet')} : {texteBascule(c.agentsBascule, c.agentsBasculeIndisponible, lang === 'fr' ? 'fr' : 'en')}
            </p>
          )}
          {/* La case accompagne l'accord du second temps. Un simple supplément suit un accord déjà donné. */}
          <NoticeModele modele={c.modele} compris={compris} onCompris={c.secondTemps ? setCompris : undefined} />
          {erreur && <p className="m-0 text-error text-[13px]" role="alert">{erreur}</p>}
          <div className="flex gap-2 flex-wrap">
            <Bouton variante="plein" disabled={envoi || !!c.indisponible || (!!c.secondTemps && !accordPossible(c.modele, compris))} onClick={() => void decider('supplement_accepte')}>
              {c.secondTemps
                ? t(`Continue on Opus (${nb(c.supplement)} credits)`, `Continuer sur Opus (${nb(c.supplement)} crédits)`)
                : t(`Continue on Opus (+ ${nb(c.supplement)} credits)`, `Continuer sur Opus (+ ${nb(c.supplement)} crédits)`)}
            </Bouton>
            <Bouton disabled={envoi || !!c.indisponible} onClick={() => void decider('bascule_sonnet')}>{t('Switch to Sonnet', 'Passer sur Sonnet')}</Bouton>
          </div>
        </Carte>
      </div>
    </div>
  );
}
