/**
 * Mission UI-S, S4 — les livrables arrivent dans le fil, sous la forme qui
 * convient. Chaque écran est construit depuis le livrable réel
 * (`logique/ecrans.ts`) et porte les gestes de l'étape. La phrase d'en-tête est
 * un constat chiffré tiré du livrable, pas une parole prêtée à l'agent.
 * Types sans écran dédié : vue lisible existante (`ReadableValue`), dite comme repli.
 */
import { TEXTES_WORD, cheminWord, nomWord, wordEnPreparation } from '../lib/versionWord';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useLang } from '../contexts/LangContext';
import { executions, files } from '../services/api';
import { useLivrable, useRevueCas } from './donnees';
import PorteCasUsage from './PorteCasUsage';
import { TEXTES_PORTE } from './logique/revueCas';
import { ecranCouverture, ecranDecisions, ecranEcartsEmma, ecranExigences, phraseCouverture } from './logique/ecrans';
import { libelleLivrable } from './logique/activite';
import { Bouton, Carte, Pastille } from './ui';
import { libelleCategorie, useStudioCtx, useUcs } from './commun';

function Erreur({ texte }: { texte: string }) {
  const { t } = useLang();
  return <p className="m-0 text-[13px] text-error">{t('Could not read this deliverable', 'Lecture du livrable impossible')} : {texte}</p>;
}
function Chargement() {
  const { t } = useLang();
  return <p className="m-0 text-[13px] text-bone-4">{t('Reading the deliverable…', 'Lecture du livrable…')}</p>;
}
function Phrase({ children }: { children: React.ReactNode }) {
  return <p className="m-0 leading-relaxed text-bone-2">{children}</p>;
}

// ---------------------------------------------------------------- Sophie : exigences

function EcranExigences({ id }: { id: number }) {
  const { t, lang } = useLang();
  const ctx = useStudioCtx();
  const { data, erreur, charge } = useLivrable(id);
  const e = useMemo(() => ecranExigences(data), [data]);
  if (erreur) return <Erreur texte={erreur} />;
  if (!charge) return <Chargement />;
  return (
    <>
      <Phrase>{t(`${e.total} requirements extracted from the brief, in ${e.categories.length} categories.`,
        `${e.total} exigences extraites du brief, en ${e.categories.length} catégories.`)}</Phrase>
      <Carte>
        <div className="flex justify-between items-baseline gap-3 flex-wrap">
          <span className="font-semibold">{t('Business requirements', 'Exigences métier')}</span>
          <span className="font-mono text-[12px] text-bone-3">{e.total} BR</span>
        </div>
        <GrilleCategories categories={e.categories} />
        <div className="flex flex-col gap-2">
          {e.exigences.slice(0, 4).map((b) => (
            <button key={b.id} type="button" onClick={() => ctx.ouvrirDetail({ type: 'br', id: b.id })}
              className="text-left flex gap-3 items-baseline px-3 py-2.5 rounded-lg bg-[#1A1A1D] hover:bg-[#202024]">
              <span className="font-mono text-[12px] text-brass shrink-0">{b.id}</span>
              <span className="flex-1 leading-snug">{b.titre}</span>
              <span className="text-[12px] text-bone-3 shrink-0">{libelleCategorie(b.categorie, lang)}</span>
            </button>
          ))}
        </div>
        <div className="flex gap-2.5 flex-wrap">
          <Bouton variante="plein" onClick={() => ctx.ouvrirAtelier('exigences')}>
            {t(`Open the ${e.total} requirements`, `Ouvrir les ${e.total} exigences`)}
          </Bouton>
          <Bouton onClick={() => ctx.preparer('@Sophie ')}>{t('Correct a requirement', 'Corriger une exigence')}</Bouton>
        </div>
      </Carte>
    </>
  );
}

function GrilleCategories({ categories }: { categories: { cle: string; n: number }[] }) {
  const { lang } = useLang();
  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
      {categories.map((c) => (
        <div key={c.cle} className="border border-[#26262A] rounded-lg px-3 py-2.5 flex justify-between gap-2">
          <span className="text-bone-3 text-[13px]">{libelleCategorie(c.cle, lang)}</span>
          <span className="font-mono text-[13px]">{c.n}</span>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- Olivia : couverture et cas

/**
 * Mission porte des cas d'usage (20/12/2026) : « Valider les cas d'usage » n'envoie plus un message
 * au chat d'Olivia ; pendant la porte, l'écran porte la décision (`PorteCasUsage`) ; hors porte, il
 * n'y a plus rien à valider ici. Quand la revue a eu lieu, la couverture est celle des cas RETENUS
 * (exigences sans cas : celles que sert le serveur).
 */
function EcranCasUsage({ brLivrableId }: { brLivrableId: number | null }) {
  const { t, lang } = useLang();
  const ctx = useStudioCtx();
  const { ucs, erreur } = useUcs(ctx.executionId);
  const rc = useRevueCas(ctx.executionId, true, ctx.statut).revue;
  const br = useLivrable(brLivrableId);
  const exig = useMemo(() => ecranExigences(br.data), [br.data]);
  const retenus = useMemo(() => {
    if (!rc?.revue_ouverte) return ucs;
    const ids = new Set(rc.cas.filter((c) => c.statut === 'retenu').map((c) => c.id));
    return (ucs || []).filter((u) => ids.has(u.id));
  }, [ucs, rc]);
  const cov = useMemo(() => {
    const brIds = exig.exigences.map((x) => x.id);
    const c = ecranCouverture(retenus || [], brIds);
    if (!rc?.revue_ouverte) return c;
    // Un cas fusionné couvre toutes les exigences de ses sources : le serveur les compte.
    const trous = brIds.filter((b) => rc.brs_sans_cas.some((x) => x.id === b));
    return { ...c, totalCas: rc.uc_retenus, trous, couvertes: brIds.length - trous.length };
  }, [retenus, exig, rc]);
  if (erreur) return <Erreur texte={erreur} />;
  if (!ucs || !retenus || (brLivrableId !== null && !br.charge)) return <Chargement />;
  const dense = [...cov.parBr].sort((a, b) => b.cas - a.cas)[0];
  const exemples = dense ? retenus.filter((u) => u.br === dense.br).slice(0, 3) : [];
  const l = lang === 'fr' ? 'fr' : 'en';
  const titreBr = exig.exigences.find((x) => x.id === dense?.br)?.titre;
  return (
    <>
      {rc?.porte_ouverte && <PorteCasUsage />}
      {rc?.porte_franchie && rc.revue_ouverte && (
        <p className="m-0 text-[13px] text-bone-3" data-testid="porte-franchie">
          {TEXTES_PORTE.franchie[l]}{rc.uc_initiaux !== null && rc.uc_initiaux !== rc.uc_retenus
            ? t(` ${rc.uc_retenus} kept out of ${rc.uc_initiaux}.`, ` ${rc.uc_retenus} retenus sur ${rc.uc_initiaux}.`) : ''}
        </p>
      )}
      <Phrase>{t(
        `${cov.totalCas} use cases for ${cov.totalExigences} requirements; ${cov.trous.length ? `${cov.trous.length} without any use case.` : 'each requirement has at least one.'}`,
        `${cov.totalCas} cas d’usage pour ${cov.totalExigences} exigences ; ${cov.trous.length ? `${cov.trous.length} sans aucun cas.` : 'chaque exigence en a au moins un.'}`,
      )}</Phrase>
      <Carte>
        <div className="flex justify-between items-baseline gap-3 flex-wrap">
          <span className="font-semibold">{t('Requirement coverage', 'Couverture des exigences')}</span>
          <span className={`font-mono text-[12px] ${cov.trous.length ? 'text-warning' : 'text-[#7FA878]'}`}>
            {cov.couvertes} / {cov.totalExigences} {t('covered', 'couvertes')} · {cov.totalCas} {t('cases', 'cas')}
          </span>
        </div>
        <GrilleCategories categories={exig.categories} />
        {cov.trous.length > 0 && (
          <div className="flex flex-wrap gap-1.5 items-center">
            <span className="text-[12px] text-bone-3">{t('Gaps:', 'Trous :')}</span>
            {cov.trous.map((b) => <Pastille key={b} ton="rouge">{b}</Pastille>)}
          </div>
        )}
        {cov.sansExigence > 0 && (
          <p className="m-0 text-[12px] text-warning">
            {t(`${cov.sansExigence} use case(s) without a parent requirement.`, `${cov.sansExigence} cas sans exigence parente.`)}
          </p>
        )}
        {dense && (
          <>
            <p className="m-0 text-[12px] text-bone-3">
              {t('Densest requirement', 'Exigence la plus dense')} : {dense.br}{titreBr ? ` — ${titreBr}` : ''}
            </p>
            {exemples.map((u) => (
              <button key={u.id} type="button" onClick={() => ctx.ouvrirDetail({ type: 'uc', id: u.id })}
                className="text-left flex gap-3 items-baseline px-3 py-2.5 rounded-lg bg-[#1A1A1D] hover:bg-[#202024]">
                <span className="font-mono text-[12px] text-brass shrink-0">{u.id}</span>
                <span className="flex-1 leading-snug">{u.titre}</span>
                <span className="text-[12px] text-bone-3 shrink-0">{u.acteur}</span>
              </button>
            ))}
          </>
        )}
        <div className="flex gap-2.5 flex-wrap">
          <Bouton onClick={() => ctx.ouvrirAtelier('cas')}>{t(`Open the ${cov.totalCas} cases`, `Ouvrir les ${cov.totalCas} cas`)}</Bouton>
          <Bouton onClick={() => ctx.preparer('@Olivia ')}>{t('Comment on a case', 'Commenter un cas')}</Bouton>
        </div>
      </Carte>
    </>
  );
}

// ---------------------------------------------------------------- Marcus : décisions

function EcranConception({ id }: { id: number }) {
  const { t } = useLang();
  const ctx = useStudioCtx();
  const { data, erreur, charge } = useLivrable(id);
  const d = useMemo(() => ecranDecisions(data), [data]);
  if (erreur) return <Erreur texte={erreur} />;
  if (!charge) return <Chargement />;
  return (
    <>
      <Phrase>{t(`Design delivered: ${d.decisions.length} architecture decisions, ${d.risques.length} risks.`,
        `Conception remise : ${d.decisions.length} décisions d’architecture, ${d.risques.length} risques.`)}</Phrase>
      <Carte>
        <span className="font-semibold">{t('Architecture decisions to settle', 'Choix d’architecture à trancher')}</span>
        {d.decisions.length === 0 && <p className="m-0 text-[13px] text-bone-3">{t('The design states no decision.', 'La conception n’énonce aucune décision.')}</p>}
        {d.decisions.slice(0, 5).map((x) => (
          <div key={x.id || x.sujet} className="flex flex-col gap-1.5 px-3 py-2.5 rounded-lg bg-[#1A1A1D]">
            <div className="flex gap-3 items-baseline">
              <span className="font-mono text-[12px] text-brass shrink-0">{x.id}</span>
              <button type="button" onClick={() => ctx.ouvrirDetail({ type: 'decision', id: x.id })}
                className="flex-1 text-left font-medium hover:text-brass">{x.sujet}</button>
              <button type="button" onClick={() => ctx.preparer(`@Marcus ${t('about', 'à propos de')} ${x.id} : `)}
                className="text-[12px] text-bone-3 hover:text-bone shrink-0">{t('Discuss', 'Discuter')}</button>
            </div>
            <p className="m-0 text-[13px] text-bone-3 leading-snug line-clamp-2">{x.decision}</p>
          </div>
        ))}
        {d.decisions.length > 5 && (
          <p className="m-0 text-[12px] text-bone-3">{t(`+ ${d.decisions.length - 5} more in the design.`, `+ ${d.decisions.length - 5} autres dans la conception.`)}</p>
        )}
        <div className="flex gap-2.5 flex-wrap">
          <Bouton variante="plein" onClick={() => ctx.ouvrirAtelier('conception')}>{t('Open the design', 'Ouvrir la conception')}</Bouton>
          <Link to={`/execution/${ctx.executionId}/vues?vue=schema`}
            className="h-10 px-4 rounded-[10px] border border-[#3A3A40] text-bone hover:border-bone-3 inline-flex items-center text-[14px]">
            {t('See the schema', 'Voir le schéma')}
          </Link>
        </div>
      </Carte>
    </>
  );
}

// ---------------------------------------------------------------- Emma : écarts

const TON_SEVERITE: Record<string, 'rouge' | 'laiton' | 'neutre'> = { critical: 'rouge', high: 'rouge', medium: 'laiton', low: 'neutre' };

function EcranEcarts({ id }: { id: number }) {
  const { t, lang } = useLang();
  const ctx = useStudioCtx();
  const { data, erreur, charge } = useLivrable(id);
  const e = useMemo(() => ecranEcartsEmma(data), [data]);
  if (erreur) return <Erreur texte={erreur} />;
  if (!charge) return <Chargement />;
  return (
    <>
      <Phrase>{phraseCouverture(e, lang === 'fr' ? 'fr' : 'en')}</Phrase>
      <Carte>
        <div className="flex justify-between items-baseline gap-3 flex-wrap">
          <span className="font-semibold">{t('Confirmed gaps', 'Écarts confirmés')}</span>
          {e.verdict && <span className="font-mono text-[12px] text-warning">{e.verdict}</span>}
        </div>
        {e.ecarts.slice(0, 5).map((g) => (
          <div key={g.id} className="flex gap-3 items-start px-3 py-2.5 rounded-lg bg-[#1A1A1D]">
            <Pastille ton={TON_SEVERITE[g.severite] ?? 'neutre'}>{g.severite || '—'}</Pastille>
            <button type="button" onClick={() => ctx.ouvrirDetail({ type: 'ecart', id: g.id, source: 'emma' })}
              className="flex-1 text-left text-[13px] leading-snug hover:text-brass">
              <span className="font-mono text-[12px] text-brass mr-2">{g.id}</span>{g.manque}
            </button>
            <button type="button" onClick={() => ctx.preparer(`@Emma ${g.id} : `)}
              className="text-[12px] text-bone-3 hover:text-bone shrink-0">{t('Settle', 'Arbitrer')}</button>
          </div>
        ))}
        {e.leves.length > 0 && (
          // G4 : les écarts levés par citation, à part et repliés, avec la citation qui les lève.
          <details className="rounded-lg border border-[#2C2C31] px-3 py-2" data-testid="ecarts-leves">
            <summary className="cursor-pointer text-[13px] text-bone-3 hover:text-bone">
              {t(`${e.leves.length} cleared by a quote from the design`, `${e.leves.length} levé${e.leves.length > 1 ? 's' : ''} par une citation de la conception`)}
            </summary>
            <ul className="mt-2 flex flex-col gap-2 text-[13px]">
              {e.leves.map((l) => (
                <li key={`${l.source}-${l.id}-${l.element}`} className="leading-snug">
                  <span className="font-mono text-[12px] text-bone-2">{l.element}</span>
                  {l.source === 'marcus' && <span className="text-bone-4 text-[12px]"> · {t('answered by Marcus', 'répondu par Marcus')}</span>}
                  <span className="block text-bone-3">« {l.citation} »</span>
                </li>
              ))}
            </ul>
          </details>
        )}
        <div className="flex gap-2.5 flex-wrap">
          <Link to={`/execution/${ctx.executionId}/vues?vue=couverture`}
            className="h-10 px-4 rounded-[10px] border border-[#3A3A40] text-bone hover:border-bone-3 inline-flex items-center text-[14px]">
            {e.ecarts.length === 1 ? t('See the gap', "Voir l'écart") : t(`See all ${e.ecarts.length} gaps`, `Voir les ${e.ecarts.length} écarts`)}
          </Link>
        </div>
      </Carte>
    </>
  );
}

// ---------------------------------------------------------------- SDS

function EcranSds() {
  const { t, lang } = useLang();
  const ctx = useStudioCtx();
  const [word, setWord] = useState<'repos' | 'envoi' | 'echec'>('repos');
  const l = lang === 'fr' ? 'fr' : 'en';
  const enPreparation = wordEnPreparation({ execution_state: ctx.etat });
  const telechargerWord = async () => {
    setWord('envoi');
    try {
      await files.downloadAuthenticated(cheminWord(ctx.executionId), nomWord(ctx.executionId));
      setWord('repos');
    } catch {
      setWord('echec');
    }
  };
  return (
    <>
      <Phrase>{t('The SDS is assembled from all deliverables.', 'Le SDS est assemblé à partir de tous les livrables.')}</Phrase>
      <Carte>
        <span className="font-semibold">{t('Solution Design Specification', 'Spécification de conception (SDS)')}</span>
        <div className="flex gap-2.5 flex-wrap">
          <Bouton variante="plein" onClick={() => void executions.openSdsHtml(ctx.executionId)}>{t('Read', 'Lire')}</Bouton>
          <Bouton onClick={() => void executions.openSdsHtml(ctx.executionId)}>{t('Print (from the reader)', 'Imprimer (depuis la lecture)')}</Bouton>
          <Bouton onClick={() => void files.downloadAuthenticated(`/api/pm-orchestrator/execute/${ctx.executionId}/sds-html`, `SDS_execution_${ctx.executionId}.html`)}>
            {t('Download', 'Télécharger')}
          </Bouton>
          <Bouton disabled={word === 'envoi' || enPreparation} onClick={() => void telechargerWord()}>{TEXTES_WORD.bouton[l]}</Bouton>
        </div>
        <p className="m-0 text-[12px] text-bone-3">{enPreparation ? TEXTES_WORD.preparation[l] : TEXTES_WORD.note[l]}</p>
        {word === 'echec' && <p className="m-0 text-error text-[13px]" role="alert">{TEXTES_WORD.echec[l]}</p>}
      </Carte>
    </>
  );
}

// ---------------------------------------------------------------- repli

function EcranGenerique({ id, type }: { id: number; type: string }) {
  const { t, lang } = useLang();
  const ctx = useStudioCtx();
  return (
    <>
      <Phrase>{libelleLivrable(type, lang)}.</Phrase>
      {/* Pas d'écran construit pour ce livrable : bouton vers la vue de lecture (G6 : sans mention technique). */}
      <div className="flex gap-3 flex-wrap items-center">
        <Bouton onClick={() => ctx.ouvrirDetail({ type: 'livrable', id, livrableType: type })}>{t('Read', 'Lire')}</Bouton>
      </div>
    </>
  );
}

export default function EcranLivrable({ id, type, brLivrableId }: { id: number; type: string; brLivrableId: number | null }) {
  if (type === 'pm_br_extraction') return <EcranExigences id={id} />;
  if (type === 'ba_use_cases') return <EcranCasUsage brLivrableId={brLivrableId} />;
  if (/^architect_solution_design(_revised|_rev\d+)?$/.test(type)) return <EcranConception id={id} />;
  if (type === 'research_analyst_coverage_report') return <EcranEcarts id={id} />;
  if (type === 'research_analyst_sds_document') return <EcranSds />;
  return <EcranGenerique id={id} type={type} />;
}
