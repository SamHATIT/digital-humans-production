/**
 * C2 — Schéma de Marcus, cliquable (UI adaptative, lot C).
 *
 * L'ERD est celui du lot A (`erdDepuisJson`, `MermaidRenderer` lisible). Un
 * clic sur une entité (ou Entrée, les nœuds sont focalisables) ouvre un
 * panneau : champs, relations, automatisations qui touchent l'objet, UC
 * d'Olivia qui le citent (lien vers la carte filtrée sur l'objet).
 * Sécurité : voir MermaidRenderer (strict, pas de directive `click`,
 * délégation d'événements sur les nœuds `g.node` par identifiant).
 *
 * Arrivée depuis un écart d'Emma sur une section (`?section=`) : la section de
 * la conception est rendue dépliée sous le schéma.
 */
import { useCallback, useMemo } from 'react';
import { useLang } from '../../contexts/LangContext';
import MermaidRenderer from '../MermaidRenderer';
import { SolutionDesignView } from '../deliverables/ArchitectureView';
import ReadableValue from '../deliverables/ReadableValue';
import { erdDepuisJson, ident, relationsDe } from '../deliverables/erd';
import { asText, isObject, pickText, type JsonObject } from '../deliverables/json';
import {
  automationsDeObjet, cleObjet, objetsDuModele, relationsDeObjet, ucsCitantObjet,
  type UcLu,
} from './modele';
import { LienVue, Panneau, Rubrique, TexteLong } from './communs';
import { libelleSection } from './libelles';
import type { Navigation } from './navigation';

export default function SchemaInteractif({
  conception, ucs, objet, section, nav,
}: {
  conception: JsonObject;
  ucs: UcLu[];
  objet: string | null;
  section: string | null;
  nav: Navigation;
}) {
  const { t } = useLang();
  const dm = isObject(conception.data_model) ? conception.data_model : undefined;
  const ad = isObject(conception.automation_design) ? conception.automation_design : undefined;
  const objets = useMemo(() => objetsDuModele(dm), [dm]);
  const rels = useMemo(() => (dm ? relationsDe(dm) : []), [dm]);
  const erd = useMemo(() => (dm ? erdDepuisJson(dm) : null), [dm]);

  // Entités du schéma : objets du modèle + objets nommés seulement dans une relation.
  const parIdent = useMemo(() => {
    const m = new Map<string, string>();
    for (const o of objets) m.set(ident(o.api), o.api);
    for (const r of rels) for (const n of [r.parent, r.enfant]) if (!m.has(ident(n))) m.set(ident(n), n);
    return m;
  }, [objets, rels]);

  const choisi = objet ? [...parIdent.values()].find((n) => cleObjet(n) === cleObjet(objet)) ?? objet : null;
  const fiche = choisi ? objets.find((o) => o.cle === cleObjet(choisi)) : undefined;
  const relsChoisi = useMemo(() => (choisi ? relationsDeObjet(rels, choisi) : []), [rels, choisi]);
  const autos = useMemo(() => (choisi ? automationsDeObjet(ad, choisi) : []), [ad, choisi]);
  const citants = useMemo(() => (choisi ? ucsCitantObjet(ucs, choisi) : []), [ucs, choisi]);
  const liees = useMemo(() => relsChoisi.flatMap((r) => [ident(r.parent), ident(r.enfant)]), [relsChoisi]);

  const onEntite = useCallback((n: string) => nav.versSchema({ objet: parIdent.get(n) ?? n }), [nav, parIdent]);
  const interaction = useMemo(
    () => ({ entiteChoisie: choisi ? ident(choisi) : null, entitesLiees: liees, onEntite }),
    [choisi, liees, onEntite],
  );
  const dansSchema = choisi ? parIdent.has(ident(choisi)) : false;

  if (!dm) {
    return (
      <div className="space-y-3" data-vue="schema">
        <p className="text-sm text-bone-4 italic">{t("Marcus's design has no data model: nothing to draw.", "La conception de Marcus n'a pas de modèle de données : rien à dessiner.")}</p>
        {section && <SectionMarcus conception={conception} section={section} />}
      </div>
    );
  }

  return (
    <div className={`space-y-4 ${choisi ? 'xl:pr-[520px]' : ''}`} data-vue="schema">
      <p className="text-xs text-bone-4">
        {t(
          `${objets.length} objects described, ${rels.length} relationships. Click an object on the diagram or in the list.`,
          `${objets.length} objets décrits, ${rels.length} relations. Cliquez sur un objet du schéma ou de la liste.`,
        )}
      </p>
      {/* Liste : même accès sans le schéma (clavier, petits écrans, schéma absent). */}
      <div className="flex flex-wrap gap-1.5" role="list" aria-label={t('Objects of the data model', 'Objets du modèle de données')}>
        {[...parIdent.values()].sort((a, b) => a.localeCompare(b)).map((n) => (
          <button
            key={n}
            type="button"
            role="listitem"
            data-objet-liste={n}
            aria-pressed={choisi !== null && cleObjet(n) === cleObjet(choisi)}
            onClick={() => nav.versSchema({ objet: n })}
            className={`px-1.5 py-0.5 rounded border text-[11px] font-mono ${choisi !== null && cleObjet(n) === cleObjet(choisi) ? 'border-brass bg-brass/15 text-brass' : 'border-bone/15 text-bone-3 hover:border-bone/40'}`}
          >
            {n}
          </button>
        ))}
      </div>
      {erd ? (
        <div className="bg-ink rounded-lg" data-schema-erd>
          <MermaidRenderer content={'```mermaid\n' + erd + '\n```'} lisible interaction={interaction} />
        </div>
      ) : (
        <p className="text-sm text-bone-4 italic">
          {asText(dm.erd_mermaid)
            ? t("No structured relationship: Marcus's own diagram is not clickable, use the list above.", "Aucune relation structurée : le diagramme écrit par Marcus n'est pas cliquable, utilisez la liste ci-dessus.")
            : t('No relationship to draw: use the list above.', 'Aucune relation à dessiner : utilisez la liste ci-dessus.')}
        </p>
      )}
      {section && <SectionMarcus conception={conception} section={section} />}

      {choisi && (
        <Panneau
          etiquette={t(`Object ${choisi}`, `Objet ${choisi}`)}
          onFermer={() => nav.versSchema({ section: section || undefined })}
          titre={
            <span>
              <span className="font-mono text-brass mr-2">{choisi}</span>
              {fiche?.label && <span className="text-bone-2">{fiche.label}</span>}
              <span className="block text-[11px] text-bone-4">
                {fiche ? (fiche.standard ? t('standard object', 'objet standard') : t('custom object', 'objet personnalisé'))
                  : t('named in a relationship only, not described in the model', 'nommé seulement dans une relation, non décrit dans le modèle')}
                {!dansSchema && t(' — not on the diagram', ' — absent du schéma')}
              </span>
            </span>
          }
        >
          {fiche?.role && <TexteLong key={choisi} texte={fiche.role} />}
          <Rubrique titre={t(`Relationships (${relsChoisi.length})`, `Relations (${relsChoisi.length})`)}>
            {relsChoisi.length ? (
              <ul className="space-y-1 text-xs text-bone-2">
                {relsChoisi.map((r, i) => {
                  const autre = cleObjet(r.parent) === cleObjet(choisi) ? r.enfant : r.parent;
                  const sens = cleObjet(r.parent) === cleObjet(choisi) ? t('parent of', 'parent de') : t('child of', 'enfant de');
                  return (
                    <li key={i} className="flex flex-wrap items-center gap-1.5">
                      <span className="text-bone-4">{sens}</span>
                      <LienVue onClick={() => nav.versSchema({ objet: autre })}>{autre}</LienVue>
                      <span className="text-bone-4">{[r.type, r.champ, r.cardinalite].filter(Boolean).join(' · ')}</span>
                    </li>
                  );
                })}
              </ul>
            ) : <p className="text-xs text-bone-4 italic">{t('No relationship.', 'Aucune relation.')}</p>}
          </Rubrique>
          <Rubrique titre={t(`Automation touching it (${autos.length})`, `Automatisations qui le touchent (${autos.length})`)}>
            {autos.length ? (
              <ul className="space-y-1 text-xs">
                {autos.map((a, i) => (
                  <li key={i}>
                    <span className="font-mono text-sage mr-1.5">{a.nom}</span>
                    <span className="text-bone-4">{a.famille.replace(/_/g, ' ')}{a.detail ? ` — ${a.detail}` : ''}</span>
                  </li>
                ))}
              </ul>
            ) : <p className="text-xs text-bone-4 italic">{t('None declared on this object.', 'Aucune déclarée sur cet objet.')}</p>}
          </Rubrique>
          <Rubrique titre={t(`Olivia's use cases citing it (${citants.length})`, `Use cases d'Olivia qui le citent (${citants.length})`)}>
            {citants.length ? (
              <>
                <ul className="space-y-1 text-xs mb-2">
                  {citants.slice(0, 30).map((u) => (
                    <li key={u.id} className="flex items-baseline gap-1.5">
                      <LienVue onClick={() => nav.versCarte({ objet: choisi, uc: u.id })}>{u.id}</LienVue>
                      <span className="text-bone-2">{u.titre}</span>
                    </li>
                  ))}
                </ul>
                {citants.length > 30 && <p className="text-[11px] text-bone-4">{t(`…and ${citants.length - 30} more on the map.`, `…et ${citants.length - 30} autres sur la carte.`)}</p>}
                <LienVue onClick={() => nav.versCarte({ objet: choisi })}>{t('Open the map filtered on this object', 'Ouvrir la carte filtrée sur cet objet')}</LienVue>
              </>
            ) : <p className="text-xs text-bone-4 italic">{t('No use case cites this object.', 'Aucun use case ne cite cet objet.')}</p>}
          </Rubrique>
          <Rubrique titre={t(`Fields (${fiche?.champs.length ?? 0})`, `Champs (${fiche?.champs.length ?? 0})`)}>
            {fiche && fiche.champs.length > 0 ? (
              <ul className="text-xs divide-y divide-bone/10">
                {fiche.champs.map((f, i) => (
                  <li key={i} className="py-1.5">
                    <span className="font-mono text-brass [overflow-wrap:anywhere]">{pickText(f, 'api_name', 'name')}</span>
                    {pickText(f, 'type') && <span className="ml-2 text-bone-3">{pickText(f, 'type')}</span>}
                    {pickText(f, 'description', 'purpose', 'label') && (
                      <span className="block text-bone-4 line-clamp-3" title={pickText(f, 'description', 'purpose', 'label')}>{pickText(f, 'description', 'purpose', 'label')}</span>
                    )}
                  </li>
                ))}
              </ul>
            ) : <p className="text-xs text-bone-4 italic">{t('No field described.', 'Aucun champ décrit.')}</p>}
          </Rubrique>
        </Panneau>
      )}
    </div>
  );
}

/** Section de la conception, dépliée (arrivée depuis un écart d'Emma). */
function SectionMarcus({ conception, section }: { conception: JsonObject; section: string }) {
  const { t } = useLang();
  if (section === 'data_model') {
    return <p className="text-xs text-brass" data-section-cible="data_model">{t('Section concerned: the data model, drawn above.', 'Section concernée : le modèle de données, dessiné ci-dessus.')}</p>;
  }
  return (
    <div className="border border-brass/30 rounded-lg p-3 space-y-2" data-section-cible={section}>
      <p className="text-xs text-brass">{t(`Section of Marcus's design: ${libelleSection(section, t)}`, `Section de la conception de Marcus : ${libelleSection(section, t)}`)}</p>
      {conception[section] === undefined ? (
        <p className="text-xs text-bone-4 italic">{t('This section is absent from the design.', 'Cette section est absente de la conception.')}</p>
      ) : section === 'automation_design' || isObject(conception[section]) || Array.isArray(conception[section]) ? (
        <SolutionDesignView data={{ [section]: conception[section] }} sectionOuverte={section} />
      ) : (
        <ReadableValue value={conception[section]} />
      )}
    </div>
  );
}
