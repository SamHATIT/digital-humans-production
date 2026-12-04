/**
 * Relations et diagramme Mermaid du modèle de données de Marcus
 * (UI adaptative, lot A / A2). Séparé du composant pour le rechargement à chaud.
 */
import { asObjects, pickText, type JsonObject } from './json.ts';

export interface Relation { parent: string; enfant: string; type: string; champ: string; cardinalite: string }

export function relationsDe(dm: JsonObject): Relation[] {
  return asObjects(dm.relationships)
    .flatMap((r) => {
      // Deux conventions : {from: enfant, to: parent} et {parent, child}.
      // Un lien polymorphe s'écrit « Case / EmailMessage » : une relation par
      // parent, plutôt qu'un objet fictif dans le diagramme.
      const parents = pickText(r, 'parent', 'to').split(/\s*[/,|]\s*/).filter(Boolean);
      const enfant = pickText(r, 'child', 'from');
      return parents.map((parent) => ({
        parent, enfant,
        type: pickText(r, 'type'),
        champ: pickText(r, 'field', 'relationship_name'),
        cardinalite: pickText(r, 'cardinality'),
      }));
    })
    .filter((r) => r.parent && r.enfant);
}

/** Identifiant Mermaid d'un objet (le même sert à retrouver son nœud dans le SVG, lot C). */
export const ident = (s: string) => s.replace(/[^A-Za-z0-9_]/g, '_').replace(/^_+|_+$/g, '') || 'Objet';

/** erDiagram Mermaid généré depuis les relations du JSON de Marcus. */
export function erdDepuisJson(dm: JsonObject): string | null {
  const rels = relationsDe(dm);
  if (!rels.length) return null;
  const lignes = ['erDiagram'];
  const vus = new Set<string>();
  for (const r of rels.slice(0, 60)) {
    const md = /master/i.test(r.type);
    const lien = md ? '||--|{' : '|o--o{';
    const label = (r.champ || r.type || 'lien').replace(/"/g, "'");
    lignes.push(`  ${ident(r.parent)} ${lien} ${ident(r.enfant)} : "${label}"`);
    vus.add(ident(r.parent));
    vus.add(ident(r.enfant));
  }
  // Objets personnalisés sans relation : montrés quand même, avec 3 champs.
  for (const o of asObjects(dm.custom_objects)) {
    const nom = ident(pickText(o, 'api_name', 'name'));
    if (vus.has(nom)) continue;
    const champs = asObjects(o.fields).slice(0, 3);
    if (!champs.length) continue;
    lignes.push(`  ${nom} {`);
    for (const f of champs) {
      lignes.push(`    ${(pickText(f, 'type') || 'Text').replace(/[^A-Za-z]/g, '') || 'Text'} ${ident(pickText(f, 'api_name', 'name'))}`);
    }
    lignes.push('  }');
  }
  if (rels.length > 60) lignes.push(`  %% ${rels.length - 60} relations non dessinées`);
  return lignes.join('\n');
}
