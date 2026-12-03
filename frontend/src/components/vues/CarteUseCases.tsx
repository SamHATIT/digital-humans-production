/**
 * C1 — Carte des use cases d'Olivia (UI adaptative, lot C).
 *
 * Une ligne par BR, ses UC en cartes compactes ; filtres par acteur, par objet
 * Salesforce, par BR, recherche texte. Les filtres et l'UC ouverte vivent dans
 * l'URL (`?vue=carte&acteur=&objet=&br=&q=&uc=`) : les autres vues y mènent
 * par un simple lien, et le retour arrière du navigateur fonctionne.
 * Clic sur une UC : le rendu complet du lot A (`UseCaseCard`) dans un panneau.
 */
import { useMemo } from 'react';
import { AlertTriangle, Search, User } from 'lucide-react';
import { useLang } from '../../contexts/LangContext';
import { UseCaseCard } from '../deliverables/UseCasesView';
import {
  cleObjet, filtrerUcs, indicateursCarte, optionsCarte, SANS_BR,
  type FiltresCarte, type UcLu,
} from './modele';
import { LienVue, Panneau, Rubrique } from './communs';
import type { Navigation } from './navigation';

const champ = 'bg-ink border border-bone/20 text-bone text-xs px-2 py-1.5 rounded min-w-0';

export default function CarteUseCases({
  ucs, annonce, titresBr, filtres, ucOuvert, nav, objetsDuSchema,
}: {
  ucs: UcLu[];
  annonce: unknown;
  titresBr: Record<string, string>;
  filtres: FiltresCarte;
  ucOuvert: string | null;
  nav: Navigation;
  /** Clés (cleObjet) des objets présents dans le modèle de Marcus. */
  objetsDuSchema: Set<string>;
}) {
  const { t } = useLang();
  const options = useMemo(() => optionsCarte(ucs), [ucs]);
  const ind = useMemo(() => indicateursCarte(ucs, annonce), [ucs, annonce]);
  const visibles = useMemo(() => filtrerUcs(ucs, filtres), [ucs, filtres]);
  const parBr = useMemo(() => {
    const m = new Map<string, UcLu[]>();
    for (const u of visibles) { if (!m.has(u.br)) m.set(u.br, []); m.get(u.br)!.push(u); }
    return ind.parBr.filter((b) => m.has(b.br)).map((b) => ({ ...b, ucs: m.get(b.br)! }));
  }, [visibles, ind]);
  const filtre = Boolean(filtres.acteur || filtres.objet || filtres.br || filtres.texte);
  const ouvert = ucOuvert ? ucs.find((u) => u.id === ucOuvert) : undefined;
  const libelleBr = (br: string) => (br === SANS_BR ? t('No BR', 'Sans BR') : br);
  // L'URL peut porter « case » ou « Case (standard) » : la liste affiche l'option de même clé.
  const objetSel = filtres.objet ? options.objets.find((o) => cleObjet(o.valeur) === cleObjet(filtres.objet!))?.valeur ?? filtres.objet : '';
  const set = (f: Partial<FiltresCarte>) => nav.versCarte({ ...filtres, ...f, uc: ucOuvert || undefined });

  return (
    <div className={`space-y-4 ${ouvert ? 'xl:pr-[520px]' : ''}`} data-vue="carte">
      {/* Indicateurs */}
      <div className="flex flex-wrap gap-2 text-xs">
        <span className="px-2 py-1 border border-bone/20 rounded text-bone-2">
          {t(`${ind.total} use cases read`, `${ind.total} use cases lus`)} · {t(`${ind.parBr.length} BR`, `${ind.parBr.length} BR`)}
        </span>
        <span className={`px-2 py-1 border rounded ${ind.nonParses ? 'border-ochre/50 text-ochre' : 'border-bone/20 text-bone-4'}`} data-indicateur="non-parses">
          {t(`${ind.nonParses} not parsed`, `${ind.nonParses} non structuré${ind.nonParses > 1 ? 's' : ''}`)}
        </span>
        {ind.annonce !== null && (
          <span className={`px-2 py-1 border rounded ${ind.ecart ? 'border-ochre/50 text-ochre' : 'border-bone/20 text-bone-4'}`} data-indicateur="ecart">
            {ind.ecart
              ? t(`Deliverable announces ${ind.annonce} (gap: ${ind.ecart > 0 ? '+' : ''}${ind.ecart})`, `Le livrable en annonce ${ind.annonce} (écart : ${ind.ecart > 0 ? '+' : ''}${ind.ecart})`)
              : t(`Matches the ${ind.annonce} announced`, `Conforme aux ${ind.annonce} annoncés`)}
          </span>
        )}
        {filtre && (
          <span className="px-2 py-1 border border-brass/40 rounded text-brass" data-indicateur="filtre">
            {t(`${visibles.length} shown after filtering`, `${visibles.length} affiché${visibles.length > 1 ? 's' : ''} après filtrage`)}
          </span>
        )}
      </div>

      {/* Filtres */}
      <div className="grid grid-cols-2 lg:grid-cols-[1fr_1fr_1fr_1.4fr_auto] gap-2 items-center">
        <label className="flex flex-col gap-0.5 text-[11px] text-bone-4">
          {t('Actor', 'Acteur')}
          <select aria-label={t('Filter by actor', 'Filtrer par acteur')} className={champ} value={filtres.acteur || ''} onChange={(e) => set({ acteur: e.target.value || undefined })}>
            <option value="">{t('All actors', 'Tous les acteurs')}</option>
            {options.acteurs.map((o) => <option key={o.valeur} value={o.valeur}>{o.valeur} ({o.n})</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-0.5 text-[11px] text-bone-4">
          {t('Salesforce object', 'Objet Salesforce')}
          <select aria-label={t('Filter by object', 'Filtrer par objet')} className={champ} value={objetSel} onChange={(e) => set({ objet: e.target.value || undefined })}>
            <option value="">{t('All objects', 'Tous les objets')}</option>
            {/* Un objet passé par l'URL et absent des UC reste affiché : le filtre rendra 0 UC, et on le voit. */}
            {filtres.objet && !options.objets.some((o) => cleObjet(o.valeur) === cleObjet(filtres.objet!)) && (
              <option value={filtres.objet}>{filtres.objet} (0)</option>
            )}
            {options.objets.map((o) => <option key={o.valeur} value={o.valeur}>{o.valeur} ({o.n})</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-0.5 text-[11px] text-bone-4">
          BR
          <select aria-label={t('Filter by BR', 'Filtrer par BR')} className={champ} value={filtres.br ?? ''} onChange={(e) => set({ br: e.target.value || undefined })}>
            <option value="">{t('All BRs', 'Toutes les BR')}</option>
            {options.brs.filter((o) => o.valeur !== SANS_BR).map((o) => (
              <option key={o.valeur} value={o.valeur}>{o.valeur}{titresBr[o.valeur] ? ` — ${titresBr[o.valeur].slice(0, 50)}` : ''} ({o.n})</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-0.5 text-[11px] text-bone-4 col-span-2 lg:col-span-1">
          {t('Search', 'Recherche')}
          <span className="relative">
            <Search className="w-3.5 h-3.5 absolute left-2 top-1/2 -translate-y-1/2 text-bone-4" />
            <input
              type="search"
              aria-label={t('Search the use cases', 'Rechercher dans les use cases')}
              placeholder={t('Title, step, field…', 'Titre, étape, champ…')}
              className={`${champ} w-full pl-7`}
              value={filtres.texte || ''}
              onChange={(e) => set({ texte: e.target.value || undefined })}
            />
          </span>
        </label>
        <button
          type="button"
          disabled={!filtre}
          onClick={() => nav.versCarte({ uc: ucOuvert || undefined })}
          className="self-end px-2 py-1.5 text-xs border border-bone/20 text-bone-3 hover:text-bone disabled:opacity-40 col-span-2 lg:col-span-1"
        >
          {t('Clear filters', 'Effacer les filtres')}
        </button>
      </div>

      {/* Carte : une ligne par BR */}
      {ucs.length === 0 ? (
        <p className="text-sm text-bone-4 italic" data-carte-vide>
          {ind.annonce !== null
            ? t(`Olivia's deliverable holds no use case (${ind.annonce} announced).`, `Le livrable d'Olivia ne contient aucun use case (${ind.annonce} annoncé${ind.annonce > 1 ? 's' : ''}).`)
            : t("Olivia's deliverable holds no use case.", "Le livrable d'Olivia ne contient aucun use case.")}
        </p>
      ) : parBr.length === 0 ? (
        <p className="text-sm text-bone-4 italic">{t('No use case matches these filters.', 'Aucun use case ne correspond à ces filtres.')}</p>
      ) : (
        <div className="grid gap-3 grid-cols-1 md:grid-cols-2 xl:grid-cols-3 items-start">
          {parBr.map((b) => (
            <section key={b.br} data-br={b.br} className="border border-bone/10 rounded-lg p-3 min-w-0">
              <h3 className="flex flex-wrap items-baseline gap-x-2 gap-y-1 mb-2 text-sm">
                <span className="font-mono text-brass">{libelleBr(b.br)}</span>
                {titresBr[b.br] && <span className="text-bone-2">{titresBr[b.br]}</span>}
                <span className="text-xs text-bone-4">
                  {filtre && b.ucs.length !== b.n ? t(`${b.ucs.length} of ${b.n} UC`, `${b.ucs.length} sur ${b.n} UC`) : `${b.n} UC`}
                </span>
                {b.nonParses > 0 && (
                  <span className="text-[11px] text-ochre inline-flex items-center gap-1">
                    <AlertTriangle className="w-3 h-3" />{t(`${b.nonParses} not parsed`, `${b.nonParses} non structuré${b.nonParses > 1 ? 's' : ''}`)}
                  </span>
                )}
                {b.br !== SANS_BR && (
                  <LienVue onClick={() => nav.versCouverture({ br: b.br })} titre={t("Emma's coverage for this BR", "Couverture d'Emma pour cette BR")}>
                    {t('coverage', 'couverture')}
                  </LienVue>
                )}
              </h3>
              <div className="space-y-2">
                {b.ucs.map((u) => (
                  <button
                    key={u.id}
                    type="button"
                    data-uc-carte={u.id}
                    aria-pressed={u.id === ucOuvert}
                    onClick={() => nav.versCarte({ ...filtres, uc: u.id })}
                    className={`w-full text-left p-2.5 rounded border transition-colors ${u.id === ucOuvert ? 'border-brass bg-brass/10' : u.parse ? 'border-bone/15 bg-ink hover:border-bone/40' : 'border-ochre/40 bg-ochre/5 hover:border-ochre/70'}`}
                  >
                    <span className="flex items-baseline gap-2">
                      <span className="font-mono text-[11px] text-brass shrink-0">{u.id}</span>
                      <span className="text-xs text-bone line-clamp-2">
                        {u.parse ? (u.titre || <em className="text-bone-4">{t('untitled', 'sans titre')}</em>) : t('Not parsed — raw text', 'Non structuré — texte brut')}
                      </span>
                    </span>
                    {u.parse && (
                      <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[10px] text-bone-4">
                        <span className="inline-flex items-center gap-0.5"><User className="w-3 h-3" />{u.acteur || t('no actor', 'sans acteur')}</span>
                        {u.objets.slice(0, 3).map((o) => <span key={o} className="font-mono text-indigo">{o}</span>)}
                        {u.objets.length > 3 && <span>+{u.objets.length - 3}</span>}
                      </span>
                    )}
                  </button>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}

      {ouvert && (
        <Panneau
          etiquette={t(`Use case ${ouvert.id}`, `Use case ${ouvert.id}`)}
          onFermer={() => nav.versCarte({ ...filtres })}
          titre={<span><span className="font-mono text-brass mr-2">{ouvert.id}</span>{libelleBr(ouvert.br)}{titresBr[ouvert.br] ? ` — ${titresBr[ouvert.br]}` : ''}</span>}
        >
          {ouvert.parse && ouvert.contenu ? (
            <UseCaseCard key={ouvert.id} uc={ouvert.contenu} fallbackId={ouvert.id} defaultOpen />
          ) : (
            <div className="border border-ochre/30 bg-ochre/5 rounded-lg p-3">
              <p className="text-xs text-ochre flex items-center gap-1">
                <AlertTriangle className="w-3.5 h-3.5" />{t("Olivia's answer could not be parsed, raw text kept", "Réponse d'Olivia non structurée (parsing en échec), texte brut conservé")}
              </p>
              <pre className="mt-2 text-xs text-bone-3 whitespace-pre-wrap">{ouvert.brut}</pre>
            </div>
          )}
          {ouvert.objets.length > 0 && (
            <Rubrique titre={t("On Marcus's diagram", 'Sur le schéma de Marcus')}>
              <div className="flex flex-wrap gap-1.5">
                {ouvert.objets.map((o) => objetsDuSchema.has(cleObjet(o)) ? (
                  <LienVue key={o} onClick={() => nav.versSchema({ objet: o })}>{o}</LienVue>
                ) : (
                  <span key={o} className="px-1.5 py-0.5 text-[11px] font-mono text-bone-4 border border-bone/15 rounded" title={t("Not in Marcus's data model", 'Absent du modèle de données de Marcus')}>
                    {o} · {t('not modelled', 'non modélisé')}
                  </span>
                ))}
              </div>
            </Rubrique>
          )}
        </Panneau>
      )}
    </div>
  );
}
