/**
 * Mission porte des cas d'usage (20/12/2026) — la décision de la porte « Revue des cas d'usage ».
 *
 * En tête : « N cas d'usage → environ X crédits pour la suite (Emma, Marcus, Elena, juge) », servi
 * par le serveur et recalculé à chaque geste. Puis ce qui bloque ou demande une réponse avant de
 * valider : fusion rédigée par Olivia en attente, exigences sans cas retenu (confirmation explicite),
 * second temps du consentement Opus (montant sur la liste finale, agents nommés). « Valider les cas
 * d'usage » envoie la décision de la porte (`POST …/resume`, `approve_use_cases`) : Emma part.
 *
 * Avant (b56a100) : ce bouton envoyait « Je valide les N cas d'usage. » au chat d'Olivia, sans effet.
 */
import { useState } from 'react';
import { useLang } from '../contexts/LangContext';
import { api } from '../services/api';
import NoticeModele from '../components/NoticeModele';
import { useRevueCas } from './donnees';
import {
  TEXTES_PORTE, corpsValidation, phraseCout, phraseCoutRepli, refusValidation, texteSecondTempsPorte,
  type ChoixSecondTemps,
} from './logique/revueCas';
import { Bouton, Carte, Pastille } from './ui';
import { useStudioCtx } from './commun';

export default function PorteCasUsage({ dansAtelier = false }: { dansAtelier?: boolean }) {
  const { t, lang } = useLang();
  const l = lang === 'fr' ? 'fr' : 'en';
  const ctx = useStudioCtx();
  const rc = useRevueCas(ctx.executionId, true, ctx.statut);
  const [confirmerBrs, setConfirmerBrs] = useState(false);
  const [second, setSecond] = useState<ChoixSecondTemps>(null);
  const [compris, setCompris] = useState(false);
  const [envoi, setEnvoi] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const r = rc.revue;
  if (!r) return rc.erreur ? <p className="m-0 text-error text-[13px]" role="alert">{rc.erreur}</p> : null;
  if (!r.porte_ouverte) return null;
  const nb = (n: number) => n.toLocaleString(l === 'fr' ? 'fr-FR' : 'en-US');
  const repli = phraseCoutRepli(r, l);
  const f = r.fusion_en_attente;

  const valider = async () => {
    const v = corpsValidation(r, { confirmerBrs, secondTemps: second, compris });
    if ('erreur' in v) { setErreur(v.erreur[l]); return; }
    setEnvoi(true);
    setErreur(null);
    try {
      await api.post(`/api/pm-orchestrator/execute/${ctx.executionId}/resume`, v.corps);
      ctx.rafraichir?.();
      rc.relire();
    } catch (e) {
      const detail = ((e as { payload?: { detail?: unknown } }).payload?.detail ?? null) as { code?: string; message?: string } | null;
      setErreur(refusValidation(typeof detail === 'object' ? detail : null, l) ?? (e instanceof Error ? e.message : String(e)));
      rc.relire();
    } finally {
      setEnvoi(false);
    }
  };

  return (
    <Carte>
      <div className="flex flex-col gap-3" data-testid="porte-cas-usage">
        <p className="m-0 text-[12px] font-mono text-bone-3 uppercase tracking-[0.06em]">{TEXTES_PORTE.titre[l]}</p>
        <p className="m-0 text-[17px] text-bone" data-testid="cout-suite">{phraseCout(r, l)}</p>
        {repli && <p className="m-0 text-[13px] text-bone-2" data-testid="cout-suite-repli">{repli}</p>}
        <p className="m-0 text-[12px] text-bone-3 leading-normal">{TEXTES_PORTE.noteCout[l]}</p>
        {!dansAtelier && <p className="m-0 leading-relaxed text-bone-2">{TEXTES_PORTE.intro[l]}</p>}
        {r.uc_initiaux !== null && r.uc_initiaux !== r.uc_retenus && (
          <p className="m-0 text-[13px] text-bone-3" data-testid="compte-revue">
            {t(`${r.uc_retenus} kept out of the ${r.uc_initiaux} written by Olivia.`, `${r.uc_retenus} retenus sur les ${r.uc_initiaux} rédigés par Olivia.`)}
          </p>
        )}

        {f && (
          <div className="rounded-xl bg-[#1A1A1D] p-3 flex flex-col gap-2" data-testid="fusion-en-attente">
            <p className="m-0 text-[13px] text-bone-2">{TEXTES_PORTE.fusionEnAttente[l]}</p>
            <p className="m-0"><span className="font-mono text-[12px] text-brass">{f.id_prevu}</span> <span className="font-semibold">{String(f.cas?.title ?? '')}</span></p>
            <p className="m-0 text-[12px] font-mono text-bone-3">{t('Replaces', 'Remplace')} : {f.sources.join(' + ')}</p>
            {f.explication && <p className="m-0 text-[13px] text-bone-2">{f.explication}</p>}
            <div className="flex gap-2 flex-wrap">
              <Bouton variante="plein" disabled={rc.envoi} onClick={() => void rc.deciderFusion('accepter')}>{TEXTES_PORTE.accepterFusion[l]}</Bouton>
              <Bouton disabled={rc.envoi} onClick={() => void rc.deciderFusion('refuser')}>{TEXTES_PORTE.refuserFusion[l]}</Bouton>
              <Bouton variante="discret" onClick={() => ctx.ouvrirDetail({ type: 'uc', id: f.sources[0] })}>{t('See a source', 'Voir une source')}</Bouton>
            </div>
          </div>
        )}

        {r.brs_sans_cas.length > 0 && (
          <div className="flex flex-col gap-2" data-testid="brs-sans-cas">
            <p className="m-0 text-[13px] text-warning">{TEXTES_PORTE.brsSansCas[l]}</p>
            <div className="flex flex-wrap gap-1.5">{r.brs_sans_cas.map((b) => <Pastille key={b.id} ton="rouge">{b.id}</Pastille>)}</div>
            <label className="flex gap-2 items-start text-[13px] text-bone-2">
              <input type="checkbox" checked={confirmerBrs} onChange={(e) => setConfirmerBrs(e.target.checked)} className="mt-1" />
              <span>{TEXTES_PORTE.confirmerBrs[l]}</span>
            </label>
          </div>
        )}

        {r.second_temps && (
          <fieldset className="rounded-xl bg-[#1A1A1D] p-3 flex flex-col gap-2 border-0 m-0" data-testid="second-temps-porte">
            <legend className="text-[13px] font-semibold text-bone px-0 float-left w-full mb-1">{TEXTES_PORTE.secondTempsTitre[l]}</legend>
            <p className="m-0 text-[13px] leading-relaxed text-bone-2">{texteSecondTempsPorte(r.second_temps, l)}</p>
            <label className="flex gap-2 items-center text-[13px]">
              <input type="radio" name="second-temps" checked={second === 'opus'} onChange={() => setSecond('opus')} />
              {TEXTES_PORTE.choixOpus[l]} ({nb(r.second_temps.credits)} {t('credits', 'crédits')})
            </label>
            {/* 24/12/2026 : c'est ici que le second accord se donne, et la notice n'y était pas. */}
            {second !== 'sonnet' && <NoticeModele modele={r.second_temps.modele} compris={compris} onCompris={setCompris} />}
            <label className="flex gap-2 items-center text-[13px]">
              <input type="radio" name="second-temps" checked={second === 'sonnet'} onChange={() => setSecond('sonnet')} />
              {TEXTES_PORTE.choixSonnet[l]}
            </label>
          </fieldset>
        )}
        {r.second_temps_indisponible && (
          <p className="m-0 text-warning text-[12px]" role="status">{t('Opus second step unreadable', 'Second temps Opus illisible')} : {r.second_temps_indisponible}</p>
        )}

        {(erreur || rc.erreur) && <p className="m-0 text-error text-[13px]" role="alert">{erreur || rc.erreur}</p>}
        <div className="flex gap-2.5 flex-wrap">
          <Bouton variante="plein" disabled={envoi || rc.envoi} onClick={() => void valider()} data-testid="valider-cas">{TEXTES_PORTE.valider[l]}</Bouton>
          {!dansAtelier && <Bouton onClick={() => ctx.ouvrirAtelier('cas')}>{TEXTES_PORTE.ouvrir[l]}</Bouton>}
        </div>
      </div>
    </Carte>
  );
}
