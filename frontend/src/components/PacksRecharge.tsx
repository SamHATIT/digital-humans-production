/**
 * Bloc d'achat des packs de recharge (14/12/2026, décisions de Sam). Affiché aux comptes connectés
 * Pro et Team dans la page Tarifs ; la logique (prix HT, disponibilité, refus) est dans
 * `lib/packsCredits.ts`. Un échec de chargement ou d'achat est montré, jamais avalé.
 */
import { useEffect, useState } from 'react';
import { useLang } from '../contexts/LangContext';
import { acheterPack, blocPacks, listerPacks, type ListePacks } from '../lib/packsCredits.ts';

export default function PacksRecharge() {
  const { t, lang } = useLang();
  const [liste, setListe] = useState<ListePacks | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [envoi, setEnvoi] = useState<string | null>(null);

  useEffect(() => {
    let annule = false;
    listerPacks()
      .then((l) => { if (!annule) setListe(l); })
      .catch((e: unknown) => { if (!annule) setErreur(e instanceof Error ? e.message : String(e)); });
    return () => { annule = true; };
  }, []);

  if (!liste && !erreur) return null;           // visiteur non connecté, ou chargement
  const bloc = liste ? blocPacks(liste, lang) : null;
  if (bloc && !bloc.visible) return null;      // Free : pas de packs

  const acheter = async (pack: string) => {
    setErreur(null);
    setEnvoi(pack);
    try {
      await acheterPack(pack);
    } catch (e) {
      setErreur(e instanceof Error ? e.message : String(e));
    } finally {
      setEnvoi(null);
    }
  };

  return (
    <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16 border-t border-bone/10" data-testid="packs-recharge">
      <p className="font-mono text-[11px] tracking-eyebrow uppercase text-bone-4 mb-3">
        № 09.3 · {t('Top-up packs', 'Packs de recharge')}
      </p>
      <h2 className="font-serif italic text-3xl text-bone mb-4">
        {t('More credits, when the month is not enough', 'Plus de crédits, quand le mois ne suffit pas')}
      </h2>
      {bloc && <p className="font-mono text-[12px] leading-relaxed text-bone-3 mb-8 max-w-3xl">{bloc.regles}</p>}
      {bloc && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {bloc.packs.map((p) => (
            <div key={p.pack} className="border border-bone/15 p-6 flex flex-col gap-3">
              <p className="font-serif italic text-2xl text-bone">{p.titre}</p>
              <p className="font-mono text-lg text-brass">{p.prix}</p>
              <p className="font-mono text-[11px] text-bone-4">{p.parCredit}</p>
              {p.note && <p className="font-mono text-[11px] text-error">{p.note}</p>}
              <button
                type="button"
                disabled={!p.achetable || envoi !== null}
                onClick={() => void acheter(p.pack)}
                className="mt-2 px-4 py-2 bg-brass text-ink font-mono text-[11px] tracking-cta uppercase disabled:opacity-40"
              >
                {envoi === p.pack ? t('Opening…', 'Ouverture…') : t('Buy', 'Acheter')}
              </button>
            </div>
          ))}
        </div>
      )}
      {bloc?.refus && (
        <p className="mt-6 font-mono text-[12px] text-bone-3">{bloc.refus}</p>
      )}
      {erreur && (
        <p className="mt-6 border border-error/40 bg-error/5 px-4 py-3 font-mono text-[12px] text-error">
          {t(`Purchase unavailable (${erreur}).`, `Achat indisponible (${erreur}).`)}
        </p>
      )}
    </section>
  );
}
