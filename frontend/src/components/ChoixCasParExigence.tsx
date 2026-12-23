/** S7 — 1, 2 ou 3 cas d'usage par exigence, avec le coût estimé (voir `lib/casParExigence`). */
import { useEffect, useState } from 'react';
import { useLang } from '../contexts/LangContext';
import { api } from '../services/api';
import {
  TEXTES_CHOIX, choixAffiche, detailOption, libelleOption, type ChoixCasUsage, type NombreCas,
} from '../lib/casParExigence';

export default function ChoixCasParExigence({ executionId, nbExigences, choix, onChoix }: {
  executionId: number;
  /** Relit le coût quand le client ajoute ou supprime une exigence. */
  nbExigences: number;
  choix: NombreCas | null;
  onChoix: (n: NombreCas) => void;
}) {
  const { lang } = useLang();
  const [serveur, setServeur] = useState<ChoixCasUsage | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);

  useEffect(() => {
    let vivant = true;
    api.get(`/api/pm-orchestrator/execute/${executionId}/choix-cas-usage`)
      .then((d: ChoixCasUsage) => { if (vivant) { setServeur(d); setErreur(null); } })
      .catch((e: unknown) => { if (vivant) setErreur(e instanceof Error ? e.message : String(e)); });
    return () => { vivant = false; };
  }, [executionId, nbExigences]);

  if (erreur) return <p className="m-0 text-error text-[13px]" role="alert">{erreur}</p>;
  if (!serveur) return null;
  const coche = choixAffiche(choix, serveur);
  return (
    <fieldset className="border border-bone/10 bg-ink-2 p-5 m-0" data-testid="choix-cas-par-exigence">
      <legend className="px-2 font-serif italic text-xl text-bone">{TEXTES_CHOIX.titre[lang]}</legend>
      <p className="m-0 mb-4 text-[13px] text-bone-3">{TEXTES_CHOIX.aide[lang]}</p>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {serveur.options.map((o) => (
          <label key={o.cas_par_exigence}
            className={`flex gap-3 items-start border p-3.5 cursor-pointer transition-colors focus-within:border-brass ${
              coche === o.cas_par_exigence ? 'border-brass bg-brass/10' : 'border-bone/15 hover:border-brass/40'}`}>
            <input type="radio" name="cas-par-exigence" className="mt-1 accent-[#C8A97E]" value={o.cas_par_exigence}
              checked={coche === o.cas_par_exigence} onChange={() => onChoix(o.cas_par_exigence)} />
            <span className="flex flex-col gap-1">
              <span className="text-[14px] text-bone">{libelleOption(o, lang)}</span>
              <span className="text-[12px] text-bone-3">{detailOption(o, lang)}</span>
            </span>
          </label>
        ))}
      </div>
      {serveur.indisponible && <p className="m-0 mt-3 text-[13px] text-warning" role="status">{TEXTES_CHOIX.indisponible[lang]}</p>}
    </fieldset>
  );
}
