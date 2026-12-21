/**
 * Mission porte des cas d'usage (20/12/2026) — la proposition d'Olivia dans le fil, pendant la
 * revue des cas d'usage (« regroupe tous les cas de facturation ») : retraits, fusions rédigées,
 * gain en crédits. Le client l'accepte ou la refuse d'un clic ; seule l'acceptation change la
 * liste (`POST …/revue-cas-usage/propositions/{message_id}/decision`).
 */
import { useState } from 'react';
import { useLang } from '../contexts/LangContext';
import { useRevueCas } from './donnees';
import { TEXTES_PORTE, carteRevueCas, type PropositionUC } from './logique/revueCas';
import { Bouton, Carte } from './ui';
import { useStudioCtx } from './commun';

export default function CarteRevueCas({ proposition, onDecision }: {
  proposition: PropositionUC | null | undefined;
  onDecision: () => void;
}) {
  const { t, lang } = useLang();
  const l = lang === 'fr' ? 'fr' : 'en';
  const ctx = useStudioCtx();
  // Pas de lecture au montage (`actif` faux) : la carte n'écrit que sur un clic.
  const rc = useRevueCas(ctx.executionId, false);
  const [decidee, setDecidee] = useState<'acceptee' | 'refusee' | null>(null);
  const c = carteRevueCas(proposition);
  if (!c) return null;
  const statut = decidee ?? c.statut;
  const nb = (n: number) => n.toLocaleString(l === 'fr' ? 'fr-FR' : 'en-US');
  const decider = async (d: 'accepter' | 'refuser') => {
    if (await rc.deciderProposition(c.messageId, d)) {
      setDecidee(d === 'accepter' ? 'acceptee' : 'refusee');
      onDecision();
    }
  };
  return (
    <Carte>
      <div data-testid="carte-revue-cas" data-statut={statut} className="flex flex-col gap-2">
        <p className="m-0 text-[12px] font-mono text-bone-3">{TEXTES_PORTE.carteTitre[l]}</p>
        {c.explication && <p className="m-0 leading-relaxed text-bone-2">{c.explication}</p>}
        {c.retraits.map((x) => (
          <p key={`r-${x.id}`} className="m-0 text-[13px] text-bone-2">
            <span className="text-bone-3">{t('Remove', 'Retirer')} · </span><span className="font-mono text-brass">{x.id}</span>
            {x.titre ? ` ${x.titre}` : ''}{x.motif ? ` — ${x.motif}` : ''}
          </p>
        ))}
        {c.fusions.map((x) => (
          <p key={`f-${x.sources.join('+')}`} className="m-0 text-[13px] text-bone-2">
            <span className="text-bone-3">{t('Merge', 'Fusionner')} · </span><span className="font-mono text-brass">{x.sources.join(' + ')}</span>
            {x.titre ? ` → « ${x.titre} »` : ''}
          </p>
        ))}
        {c.gain.ucAvant !== null && c.gain.ucApres !== null && (
          <p className="m-0 text-[13px] text-bone-2" data-testid="gain-proposition">
            {c.gain.creditsEconomises !== null
              ? t(`${c.gain.ucAvant} → ${c.gain.ucApres} use cases: about ${nb(c.gain.creditsEconomises)} credits less for the next steps.`,
                `${c.gain.ucAvant} → ${c.gain.ucApres} cas d’usage : environ ${nb(c.gain.creditsEconomises)} crédits de moins pour la suite.`)
              : t(`${c.gain.ucAvant} → ${c.gain.ucApres} use cases; gain unavailable: ${c.gain.indisponible ?? ''}`,
                `${c.gain.ucAvant} → ${c.gain.ucApres} cas d’usage ; gain indisponible : ${c.gain.indisponible ?? ''}`)}
          </p>
        )}
        {c.ecartees.length > 0 && (
          <p className="m-0 text-warning text-[12px]">{t('Left out', 'Écarté')} : {c.ecartees.join(' ; ')}</p>
        )}
        {rc.erreur && <p className="m-0 text-error text-[13px]" role="alert">{rc.erreur}</p>}
        {statut === 'a_valider' ? (
          <div className="flex gap-2 flex-wrap">
            <Bouton variante="plein" disabled={rc.envoi} onClick={() => void decider('accepter')}>{TEXTES_PORTE.accepterProposition[l]}</Bouton>
            <Bouton disabled={rc.envoi} onClick={() => void decider('refuser')}>{TEXTES_PORTE.refuserProposition[l]}</Bouton>
          </div>
        ) : (
          <p className="m-0 text-[13px] text-bone-2" role="status">
            {statut === 'acceptee' ? TEXTES_PORTE.propositionAcceptee[l] : TEXTES_PORTE.propositionRefusee[l]}
          </p>
        )}
      </div>
    </Carte>
  );
}
