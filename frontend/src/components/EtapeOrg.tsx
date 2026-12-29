/**
 * Étape « Org Salesforce (facultatif) » : choix, identifiants OAuth, test de connexion. Partagée par le
 * formulaire détaillé (`ProjectWizard`) et le parcours de Sophie (`CadragePage`). La clé et le secret ne
 * vivent que dans l'état de la page qui l'affiche (voir `lib/orgCreation`).
 */
import { Loader2 } from 'lucide-react';
import { useLang } from '../contexts/LangContext';
import { CONSIGNE_APPLICATION_OAUTH, LIBELLE_URL_MY_DOMAIN } from '../lib/connexionSalesforce';
import { TEXTES_ORG, erreurSaisieOrg, type ChoixOrg, type SaisieOrg } from '../lib/orgCreation';

export interface EtatTestOrg { enCours: boolean; ok?: boolean; message?: string; avertissement?: string }

export interface PropsEtapeOrg {
  lang: 'en' | 'fr';
  choix: ChoixOrg;
  onChoix: (c: ChoixOrg) => void;
  saisie: SaisieOrg;
  onSaisie: (s: SaisieOrg) => void;
  test: EtatTestOrg;
  onTester: () => void;
}

export default function EtapeOrg({ lang, choix, onChoix, saisie, onSaisie, test, onTester }: PropsEtapeOrg) {
  const { t } = useLang();
  const champ = 'w-full bg-ink-3 border border-bone/10 px-4 py-3 font-sans text-[14px] text-bone placeholder:text-bone-4 focus:border-brass focus:outline-none';
  const bouton = (actif: boolean) => `flex-1 px-4 py-3 border font-mono text-[11px] tracking-cta uppercase transition-colors ${
    actif ? 'border-brass bg-brass/15 text-brass' : 'border-bone/15 text-bone-3 hover:text-bone'}`;
  const incomplet = erreurSaisieOrg('avec', saisie, lang) !== null;
  return (
    <div className="space-y-6 max-w-2xl" data-testid="etape-org">
      <div className="flex gap-3" role="radiogroup" aria-label={TEXTES_ORG.titre[lang]}>
        <button type="button" role="radio" aria-checked={choix === 'avec'} className={bouton(choix === 'avec')}
          onClick={() => onChoix('avec')}>{TEXTES_ORG.avec[lang]}</button>
        <button type="button" role="radio" aria-checked={choix === 'sans'} className={bouton(choix === 'sans')}
          onClick={() => onChoix('sans')} data-testid="sans-org">{TEXTES_ORG.sans[lang]}</button>
      </div>

      {choix === 'avec' && (
        <div className="space-y-4">
          <div className="border border-warning/40 bg-warning/10 px-4 py-3">
            <p className="font-mono text-[10px] tracking-eyebrow uppercase text-warning mb-1.5">
              {t('OAuth application required', 'Application OAuth requise')}
            </p>
            <p className="font-mono text-[11px] leading-relaxed text-bone-3">{CONSIGNE_APPLICATION_OAUTH}</p>
          </div>
          <label className="block">
            <span className="block font-mono text-[11px] text-bone-3 mb-1.5">{LIBELLE_URL_MY_DOMAIN} *</span>
            <input type="url" data-testid="org-url" value={saisie.url} autoComplete="off"
              onChange={(e) => onSaisie({ ...saisie, url: e.target.value })}
              placeholder="https://votre-domaine.my.salesforce.com" className={champ} />
          </label>
          <label className="block">
            <span className="block font-mono text-[11px] text-bone-3 mb-1.5">Consumer Key (Client ID) *</span>
            <input type="text" data-testid="org-cle" value={saisie.cle} autoComplete="off" spellCheck={false}
              onChange={(e) => onSaisie({ ...saisie, cle: e.target.value })} placeholder="3MVG9d8..." className={champ} />
          </label>
          <label className="block">
            <span className="block font-mono text-[11px] text-bone-3 mb-1.5">Consumer Secret (Client Secret) *</span>
            <input type="password" data-testid="org-secret" value={saisie.secret} autoComplete="new-password"
              onChange={(e) => onSaisie({ ...saisie, secret: e.target.value })} className={champ} />
          </label>
          <div className="flex flex-wrap items-center gap-4">
            <button type="button" data-testid="tester-org" onClick={onTester} disabled={test.enCours || incomplet}
              className="inline-flex items-center gap-2 px-4 py-2.5 border border-brass text-brass font-mono text-[11px] tracking-cta uppercase hover:bg-brass/10 disabled:opacity-40 disabled:cursor-not-allowed">
              {test.enCours && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              {TEXTES_ORG.tester[lang]}
            </button>
            <p className="font-mono text-[10px] text-bone-4 flex-1 min-w-[220px]">{TEXTES_ORG.noteTest[lang]}</p>
          </div>
          {test.message && (
            <p data-testid="resultat-test-org" role={test.ok ? 'status' : 'alert'}
              className={`font-mono text-[11px] leading-relaxed ${test.ok ? 'text-sage' : 'text-error'}`}>
              {test.message}
            </p>
          )}
          {test.ok && test.avertissement && (
            <p data-testid="avertissement-org" role="status" className="font-mono text-[11px] leading-relaxed text-warning">
              {test.avertissement}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
