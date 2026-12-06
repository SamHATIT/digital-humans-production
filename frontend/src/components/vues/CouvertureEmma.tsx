/**
 * C3 — Couverture d'Emma, lisible et navigable (UI adaptative, lot C).
 *
 * Sources : `research_analyst_coverage_report` (Emma) et
 * `architect_gap_analysis` (Marcus). Score global, scores par section, tableau
 * par BR (critiques en tête), liste des écarts triée par sévérité. Clic sur un
 * écart : la BR, les UC, l'objet ou la section concernés, en liens vers la
 * carte (C1) et le schéma (C2). Un lien n'existe que s'il est écrit dans
 * l'écart : sinon la vue le dit.
 */
import { useMemo } from 'react';
import { ecranEcartsEmma } from '../../studio/logique/ecrans';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { useLang } from '../../contexts/LangContext';
import ReadableValue from '../deliverables/ReadableValue';
import { asText, isObject, type JsonObject } from '../deliverables/json';
import {
  cleObjet, couvertureParBr, scoreGlobal, scoresParSection, SANS_BR, trierEcarts,
  type Ecart, type UcLu,
} from './modele';
import { BadgeSeverite, LienVue, Rubrique } from './communs';
import { libelleCategorie, libelleSection, libelleVerdict } from './libelles';
import type { Navigation } from './navigation';

/** Clés de l'écart déjà montrées ; le reste passe par le repli lisible. */
const MONTRES = new Set(['id', 'gap_id', 'severity', 'priority', 'category', 'what_is_missing', 'description', 'gap_description',
  'recommendation', 'uc_refs', 'uc_id', 'element_type', 'element_value']);

const cleEcart = (e: Ecart) => `${e.source}:${e.id}`;

function Barre({ score }: { score: number | null }) {
  if (score === null) return <span className="text-xs text-bone-4">—</span>;
  const ton = score >= 85 ? 'bg-sage' : score >= 60 ? 'bg-brass' : 'bg-error';
  return (
    <span className="flex items-center gap-2 min-w-[8rem]">
      <span className="flex-1 h-1.5 bg-bone/10 rounded overflow-hidden"><span className={`block h-full ${ton}`} style={{ width: `${Math.max(0, Math.min(100, score))}%` }} /></span>
      <span className="text-xs text-bone-2 tabular-nums w-10 text-right">{Math.round(score * 10) / 10}</span>
    </span>
  );
}

export default function CouvertureEmma({
  couverture, ecartsEmma, ecartsMarcus, ucs, titresBr, objetsDuSchema, ecartOuvert, brChoisie, source, nav, autresRapports,
}: {
  couverture: JsonObject | null;
  ecartsEmma: Ecart[];
  ecartsMarcus: Ecart[];
  ucs: UcLu[];
  titresBr: Record<string, string>;
  objetsDuSchema: Set<string>;
  ecartOuvert: string | null;
  brChoisie: string | null;
  source: 'emma' | 'marcus' | null;
  nav: Navigation;
  autresRapports: number;
}) {
  const { t } = useLang();
  const cov = useMemo(() => couverture || {}, [couverture]);
  const score = scoreGlobal(cov);
  const sections = useMemo(() => scoresParSection(cov), [cov]);
  const tous = useMemo(() => trierEcarts([...ecartsEmma, ...ecartsMarcus]), [ecartsEmma, ecartsMarcus]);
  const parBr = useMemo(() => couvertureParBr(tous, ucs, cov), [tous, ucs, cov]);
  const visibles = tous.filter((e) => (!source || e.source === source) && (!brChoisie || e.brs.includes(brChoisie)));
  const titreUc = useMemo(() => new Map(ucs.map((u) => [u.id, u.titre])), [ucs]);
  const sansLienBr = tous.filter((e) => e.brs.length === 0).length;
  // Part d'Emma dans les écarts d'une BR : pour ne pas laisser croire que ses écarts sont reliés quand seuls ceux de Marcus le sont.
  const emmaParBr = useMemo(() => {
    const m = new Map<string, number>();
    for (const e of ecartsEmma) for (const b of e.brs) m.set(b, (m.get(b) || 0) + 1);
    return m;
  }, [ecartsEmma]);
  const avecScoreUc = parBr.some((b) => b.score !== null);
  const verdict = asText(cov.verdict) || asText(isObject(cov.coverage_report) ? cov.coverage_report.status : undefined);
  const garder = { br: brChoisie || undefined, source: source || undefined };
  const leves = useMemo(() => ecranEcartsEmma(cov).leves, [cov]);

  if (!couverture && !ecartsMarcus.length) {
    return <p className="text-sm text-bone-4 italic" data-vue="couverture">{t('No coverage report and no gap analysis for this execution.', "Aucun rapport de couverture ni analyse d'écarts pour cette exécution.")}</p>;
  }

  return (
    <div className="space-y-5" data-vue="couverture">
      {/* Synthèse */}
      <div className="grid gap-3 lg:grid-cols-[minmax(14rem,1fr)_2fr]">
        <div className="border border-bone/10 rounded-lg p-3">
          <p className="text-[11px] uppercase tracking-wide text-bone-4">{t("Emma's coverage score", "Score de couverture d'Emma")}</p>
          <p className="text-3xl font-serif text-bone mt-1" data-score-global>{score !== null ? `${Math.round(score * 10) / 10} %` : '—'}</p>
          {verdict && <p className="text-xs text-bone-3 mt-1" data-verdict={verdict}>{libelleVerdict(verdict, t)}</p>}
          {!couverture && <p className="text-xs text-ochre mt-1">{t('No coverage report: only Marcus\'s gaps are shown.', "Aucun rapport de couverture : seuls les écarts de Marcus sont montrés.")}</p>}
          {autresRapports > 0 && (
            <p className="text-[11px] text-bone-4 mt-2">{t(`Latest of ${autresRapports + 1} reports for this execution.`, `Le plus récent des ${autresRapports + 1} rapports de cette exécution.`)}</p>
          )}
        </div>
        <div className="border border-bone/10 rounded-lg p-3">
          <p className="text-[11px] uppercase tracking-wide text-bone-4 mb-2">{t('By section', 'Par section')}</p>
          {sections.length ? (
            <ul className="space-y-1.5">
              {sections.map((s) => (
                <li key={s.categorie} className="grid grid-cols-[minmax(8rem,12rem)_1fr_auto] items-center gap-3 text-xs" data-section-score={s.categorie}>
                  <span className="text-bone-2">{libelleCategorie(s.categorie, t)}</span>
                  <Barre score={s.score} />
                  {s.section ? (
                    <LienVue onClick={() => nav.versSchema({ section: s.section! })} titre={t("Open this section of Marcus's design", 'Ouvrir cette section de la conception de Marcus')}>
                      {t('design', 'conception')}
                    </LienVue>
                  ) : <span />}
                </li>
              ))}
            </ul>
          ) : <p className="text-xs text-bone-4 italic">{t('This report gives no score by section.', 'Ce rapport ne donne pas de score par section.')}</p>}
        </div>
      </div>

      {/* Par BR */}
      <Rubrique titre={t('By business requirement (most severe first)', 'Par exigence métier (les plus graves en tête)')}>
        <div className="overflow-auto max-h-[460px] border border-bone/10 rounded">
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 z-10">
              <tr className="bg-ink-2 text-bone-4">
                <th className="text-left px-2 py-1.5 font-medium">BR</th>
                <th className="text-left px-2 py-1.5 font-medium">UC</th>
                <th className="text-left px-2 py-1.5 font-medium">{t('Gaps', 'Écarts')}</th>
                <th className="text-left px-2 py-1.5 font-medium">{t('Most severe', 'Plus grave')}</th>
                {avecScoreUc && <th className="text-left px-2 py-1.5 font-medium" title={t('Average of the use case scores given by Emma', "Moyenne des scores des use cases donnés par Emma")}>{t('UC score', 'Score UC')}</th>}
                <th className="text-left px-2 py-1.5 font-medium">{t('Uncovered UC', 'UC non couverts')}</th>
              </tr>
            </thead>
            <tbody>
              {parBr.length === 0 && (
                <tr><td colSpan={6} className="px-2 py-2 text-bone-4 italic">{t('No BR to show: no use case and no gap tied to a BR.', 'Aucune BR à montrer : ni use case, ni écart rattaché à une BR.')}</td></tr>
              )}
              {parBr.map((b) => (
                <tr key={b.br} data-br-ligne={b.br} className={`border-t border-bone/10 align-top ${brChoisie === b.br ? 'bg-brass/5' : ''}`}>
                  <td className="px-2 py-1.5">
                    {b.br === SANS_BR ? <span className="text-bone-4">{t('No BR', 'Sans BR')}</span> : (
                      <button type="button" onClick={() => nav.versCouverture({ ...garder, br: brChoisie === b.br ? undefined : b.br })} className="text-left">
                        <span className="font-mono text-brass">{b.br}</span>
                        {titresBr[b.br] && <span className="block text-bone-3 max-w-[22rem]">{titresBr[b.br]}</span>}
                      </button>
                    )}
                  </td>
                  <td className="px-2 py-1.5">
                    {b.ucs > 0 && b.br !== SANS_BR ? <LienVue onClick={() => nav.versCarte({ br: b.br })}>{b.ucs}</LienVue> : <span className="text-bone-3">{b.ucs}</span>}
                  </td>
                  <td className="px-2 py-1.5 text-bone-2 tabular-nums whitespace-nowrap">
                    {b.ecarts}
                    {b.ecarts > 0 && <span className="block text-[10px] text-bone-4">Emma {emmaParBr.get(b.br) || 0} · Marcus {b.ecarts - (emmaParBr.get(b.br) || 0)}</span>}
                  </td>
                  <td className="px-2 py-1.5">{b.ecarts ? <BadgeSeverite s={b.pire} /> : <span className="text-bone-4">—</span>}</td>
                  {avecScoreUc && <td className="px-2 py-1.5"><Barre score={b.score} /></td>}
                  <td className="px-2 py-1.5">
                    <span className="flex flex-wrap gap-1">
                      {b.nonCouverts.map((u) => <LienVue key={u} onClick={() => nav.versCarte({ uc: u })}>{u}</LienVue>)}
                      {!b.nonCouverts.length && <span className="text-bone-4">—</span>}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {sansLienBr > 0 && (
          <p className="text-[11px] text-bone-4 mt-1.5">
            {t(
              `${sansLienBr} of ${tous.length} gaps name no use case known to Olivia: they are listed below but counted under no BR.`,
              `${sansLienBr} écarts sur ${tous.length} ne nomment aucun use case connu d'Olivia : ils sont listés ci-dessous mais comptés sous aucune BR.`,
            )}
          </p>
        )}
      </Rubrique>

      {/* Écarts */}
      <Rubrique titre={t(`Gaps (${visibles.length})`, `Écarts (${visibles.length})`)}>
        <div className="flex flex-wrap items-center gap-2 mb-2 text-xs">
          {([null, 'emma', 'marcus'] as const).map((s) => (
            <button
              key={s ?? 'tous'}
              type="button"
              aria-pressed={source === s}
              onClick={() => nav.versCouverture({ br: brChoisie || undefined, source: s || undefined })}
              className={`px-2 py-1 border rounded ${source === s ? 'border-brass text-brass bg-brass/10' : 'border-bone/20 text-bone-3'}`}
            >
              {s === null ? t(`All (${tous.length})`, `Tous (${tous.length})`)
                : s === 'emma' ? t(`Emma — coverage (${ecartsEmma.length})`, `Emma — couverture (${ecartsEmma.length})`)
                : t(`Marcus — gap analysis (${ecartsMarcus.length})`, `Marcus — analyse d'écarts (${ecartsMarcus.length})`)}
            </button>
          ))}
          {brChoisie && (
            <span className="inline-flex items-center gap-1 px-2 py-1 border border-brass/40 rounded text-brass">
              {t(`BR ${brChoisie} only`, `BR ${brChoisie} seulement`)}
              <button type="button" className="ml-1 text-bone-3 hover:text-bone" aria-label={t('Remove the BR filter', 'Retirer le filtre de BR')} onClick={() => nav.versCouverture({ source: source || undefined })}>×</button>
            </span>
          )}
        </div>
        {visibles.length === 0 ? (
          <p className="text-xs text-bone-4 italic">{t('No gap for this selection.', 'Aucun écart pour cette sélection.')}</p>
        ) : (
          <ul className="space-y-1.5">
            {visibles.map((e) => {
              const ouvert = ecartOuvert === cleEcart(e);
              const extras = Object.fromEntries(Object.entries(e.brut).filter(([k]) => !MONTRES.has(k)));
              const aucunLien = !e.brs.length && !e.ucs.length && !e.objets.length && !e.section;
              return (
                <li key={cleEcart(e)} data-ecart={cleEcart(e)} className={`border rounded-lg ${ouvert ? 'border-brass/50 bg-ink-2' : 'border-bone/10'}`}>
                  <button
                    type="button"
                    aria-expanded={ouvert}
                    onClick={() => nav.versCouverture({ ...garder, ecart: ouvert ? undefined : cleEcart(e) })}
                    className="w-full text-left px-3 py-2 flex items-start gap-2"
                  >
                    {ouvert ? <ChevronDown className="w-4 h-4 mt-0.5 text-bone-4 shrink-0" /> : <ChevronRight className="w-4 h-4 mt-0.5 text-bone-4 shrink-0" />}
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-2">
                        <BadgeSeverite s={e.severite} />
                        <span className="font-mono text-[11px] text-brass">{e.id}</span>
                        <span className="text-[11px] text-bone-4">{e.source === 'emma' ? 'Emma' : 'Marcus'} · {libelleCategorie(e.categorie, t)}</span>
                        {e.brs.map((b) => <span key={b} className="text-[10px] font-mono text-bone-3 border border-bone/15 rounded px-1">{b}</span>)}
                      </span>
                      <span className={`block mt-1 text-xs text-bone-2 ${ouvert ? '' : 'line-clamp-2'}`}>{e.texte || <em className="text-bone-4">{t('no description', 'sans description')}</em>}</span>
                    </span>
                  </button>
                  {ouvert && (
                    <div className="px-9 pb-3 space-y-3">
                      {e.recommandation && (
                        <Rubrique titre={t('Recommendation', 'Recommandation')}><p className="text-xs text-bone-2 whitespace-pre-wrap">{e.recommandation}</p></Rubrique>
                      )}
                      {aucunLien ? (
                        <p className="text-xs text-bone-4 italic" data-sans-lien>
                          {t('This gap names no BR, use case, object or section: nothing to link to.', 'Cet écart ne nomme ni BR, ni use case, ni objet, ni section : rien à relier.')}
                        </p>
                      ) : (
                        <div className="grid gap-3 sm:grid-cols-2" data-navigation-ecart>
                          <Rubrique titre={t('Business requirements', 'Exigences métier')}>
                            {e.brs.length ? (
                              <div className="flex flex-wrap gap-1">{e.brs.map((b) => <LienVue key={b} onClick={() => nav.versCarte({ br: b })} titre={titresBr[b]}>{b}</LienVue>)}</div>
                            ) : <p className="text-[11px] text-bone-4 italic">{e.ucs.length ? t('Its use cases are unknown to Olivia’s list.', "Ses use cases sont absents de la liste d'Olivia.") : t('None named.', 'Aucune nommée.')}</p>}
                          </Rubrique>
                          <Rubrique titre={t(`Use cases (${e.ucs.length})`, `Use cases (${e.ucs.length})`)}>
                            {e.ucs.length ? (
                              <ul className="space-y-0.5">
                                {e.ucs.map((u) => (
                                  <li key={u} className="flex items-baseline gap-1.5 text-[11px]">
                                    <LienVue onClick={() => nav.versCarte({ uc: u })}>{u}</LienVue>
                                    <span className="text-bone-3">{titreUc.get(u) ?? t('not found among the use cases', 'introuvable parmi les use cases')}</span>
                                  </li>
                                ))}
                              </ul>
                            ) : <p className="text-[11px] text-bone-4 italic">{t('None named.', 'Aucun nommé.')}</p>}
                          </Rubrique>
                          <Rubrique titre={t('Salesforce objects', 'Objets Salesforce')}>
                            {e.objets.length ? (
                              <div className="flex flex-wrap gap-1">
                                {e.objets.map((o) => objetsDuSchema.has(cleObjet(o)) ? (
                                  <LienVue key={o} onClick={() => nav.versSchema({ objet: o })} titre={t("Show on Marcus's diagram", 'Voir sur le schéma de Marcus')}>{o}</LienVue>
                                ) : (
                                  <LienVue key={o} onClick={() => nav.versCarte({ objet: o })} titre={t("Not in Marcus's model: show the use cases citing it", "Absent du modèle de Marcus : voir les use cases qui le citent")}>
                                    {o} · {t('not modelled', 'non modélisé')}
                                  </LienVue>
                                ))}
                              </div>
                            ) : <p className="text-[11px] text-bone-4 italic">{t('None named.', 'Aucun nommé.')}</p>}
                          </Rubrique>
                          <Rubrique titre={t("Section of Marcus's design", 'Section de la conception de Marcus')}>
                            {e.section ? (
                              <LienVue onClick={() => nav.versSchema({ section: e.section! })}>{libelleSection(e.section, t)}</LienVue>
                            ) : <p className="text-[11px] text-bone-4 italic">{t('None stated.', 'Aucune indiquée.')}</p>}
                          </Rubrique>
                        </div>
                      )}
                      {Object.keys(extras).length > 0 && (
                        <details>
                          <summary className="text-[11px] text-bone-4 cursor-pointer">{t('Other information in the gap', "Autres informations de l'écart")}</summary>
                          <div className="mt-2"><ReadableValue value={extras} depth={1} /></div>
                        </details>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        {leves.length > 0 && (
          // G4 : écarts levés par une citation vérifiée, à part et repliés, avec la citation.
          <details className="mt-3 border border-bone/10 rounded-lg px-3 py-2" data-testid="ecarts-leves">
            <summary className="text-xs text-bone-3 cursor-pointer">
              {t(`Cleared by a quote from the design (${leves.length}) — not counted as gaps`,
                `Levés par une citation de la conception (${leves.length}) — non comptés comme écarts`)}
            </summary>
            <ul className="mt-2 space-y-1.5 text-xs">
              {leves.map((l) => (
                <li key={`${l.source}-${l.id}-${l.element}`}>
                  <span className="font-mono text-bone-2">{l.element}</span>
                  {l.ucs.length > 0 && <span className="text-bone-4"> · {l.ucs.join(', ')}</span>}
                  {l.source === 'marcus' && <span className="text-bone-4"> · {t('answered by Marcus', 'répondu par Marcus')}</span>}
                  <span className="block text-bone-3">« {l.citation} »</span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </Rubrique>
    </div>
  );
}
