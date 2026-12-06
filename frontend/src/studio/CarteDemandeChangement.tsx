/**
 * Mission G / G1 — la demande de changement proposée dans le fil, à valider ou refuser
 * (décision 1 de Sam : « les intégrer et les faire valider dans la conversation »).
 * Aucune CR n'existe avant « Valider » ; validée, elle part dans le circuit existant
 * (régénération ciblée, nouvelle version du SDS) et entre dans le registre du projet.
 */
import { useState } from 'react';
import { useLang } from '../contexts/LangContext';
import { api } from '../services/api';
import { carteProposition, type PropositionCR } from './logique/propositions';
import { Bouton, Carte } from './ui';

export default function CarteDemandeChangement({ executionId, proposition, onDecision }: {
  executionId: number;
  proposition: PropositionCR | null | undefined;
  onDecision: () => void;
}) {
  const { t, lang } = useLang();
  const [envoi, setEnvoi] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const c = carteProposition(proposition);
  if (!c) return null;
  const nb = (n: number, d = 0) => n.toLocaleString(lang === 'fr' ? 'fr-FR' : 'en-US', { maximumFractionDigits: d, minimumFractionDigits: d });
  const decider = async (decision: 'valider' | 'refuser') => {
    setEnvoi(true);
    setErreur(null);
    try {
      await api.post(`/api/pm-orchestrator/executions/${executionId}/chat/propositions/${c.messageId}/decision`, { decision });
      onDecision();
    } catch (e) {
      setErreur(e instanceof Error ? e.message : String(e));
    } finally {
      setEnvoi(false);
    }
  };
  return (
    <Carte>
      <div data-testid="carte-demande-changement" data-statut={c.statut} className="flex flex-col gap-2">
        <p className="m-0 text-[12px] font-mono text-bone-3">{t('Change request — proposed', 'Demande de changement — proposée')}</p>
        <p className="m-0 font-semibold text-bone">{c.titre}</p>
        {c.description && <p className="m-0 leading-relaxed text-bone-2">{c.description}</p>}
        {c.resumeImpact && (
          <p className="m-0 text-[13px] text-bone-2"><span className="text-bone-3">{t('Impact', 'Impact')} · </span>{c.resumeImpact}
            {c.risque ? ` · ${t('risk', 'risque')} ${c.risque}` : ''}{c.effort ? ` · ${c.effort}` : ''}</p>
        )}
        {c.elementsTouches.length > 0 && (
          <p className="m-0 text-[12px] font-mono text-bone-3 break-words">{c.elementsTouches.join(' · ')}</p>
        )}
        <p className="m-0 text-[13px] text-bone-2">
          {t('Re-run', 'À relancer')} : {c.agents.length ? c.agents.join(', ') : t('none', 'aucun agent')}
          {c.coutEstimeUsd !== null && <> · {t('estimated cost', 'coût estimé')} <span className="font-mono text-brass">{nb(c.coutEstimeUsd, 2)} $</span></>}
        </p>
        <p className="m-0 text-[12px] text-bone-3 leading-normal">
          {t(
            `This analysis already used ${nb(c.jetonsAnalyse)} tokens${c.coutAnalyseUsd !== null ? ` (${nb(c.coutAnalyseUsd, 4)} $)` : ''}, charged to this run.`,
            `Cette analyse a déjà consommé ${nb(c.jetonsAnalyse)} jetons${c.coutAnalyseUsd !== null ? ` (${nb(c.coutAnalyseUsd, 4)} $)` : ''}, imputés à cette exécution.`,
          )}
        </p>
        {c.agentsIgnores.length > 0 && (
          <p className="m-0 text-warning text-[12px]">{t('Not re-runnable, left out', 'Non relançables, écartés')} : {c.agentsIgnores.join(', ')}</p>
        )}
        {erreur && <p className="m-0 text-error text-[13px]" role="alert">{erreur}</p>}
        {c.decidable ? (
          <div className="flex gap-2 flex-wrap">
            <Bouton variante="plein" disabled={envoi} onClick={() => void decider('valider')}>{t('Approve the change', 'Valider la demande')}</Bouton>
            <Bouton disabled={envoi} onClick={() => void decider('refuser')}>{t('Decline', 'Refuser')}</Bouton>
          </div>
        ) : (
          <p className="m-0 text-[13px] text-bone-2" role="status">
            {c.statut === 'validee'
              ? t(`Approved${c.crNumber ? ` — ${c.crNumber}` : ''}: the SDS will be updated.`, `Validée${c.crNumber ? ` — ${c.crNumber}` : ''} : le SDS va être mis à jour.`)
              : t('Declined: nothing was changed.', 'Refusée : rien n’a été modifié.')}
          </p>
        )}
      </div>
    </Carte>
  );
}
