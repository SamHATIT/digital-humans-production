/**
 * Mission UI-S, S8 — le cadrage pré-rempli par Sophie depuis le brief.
 *
 * Chaque valeur pré-remplie cite l'extrait du brief qui la justifie ; ce que le
 * brief ne dit pas reste vide (à saisir), rien n'est deviné. Les contradictions
 * entre la saisie et le brief sont relevées avec leur extrait (cas du 05/12 :
 * brief « les comptes existent déjà dans l'org » saisi en greenfield).
 *
 * Extraction par règles écrites, pas par un modèle : déterministe, testable, et
 * sans appel réseau avant même que le projet existe. Une extraction par Sophie
 * (LLM) demanderait une route serveur hors projet : listée pour l'intégration.
 */

export type Depart = 'existante' | 'greenfield';

export interface Champ<T> { valeur: T | null; extrait: string | null }

export interface Cadrage {
  nom: Champ<string>;
  produit: Champ<string>;
  edition: Champ<string>;
  org: Champ<string>;
  depart: Champ<Depart>;
  objectif: Champ<'sds_only' | 'sds_and_build'>;
}

export interface Contradiction { champ: keyof Cadrage; saisi: string; proposition: string; extrait: string }

/** Produits reconnus, dans l'ordre de la liste du formulaire de création. */
export const PRODUITS = [
  'Sales Cloud', 'Service Cloud', 'Marketing Cloud', 'Experience Cloud', 'Commerce Cloud',
  'Field Service', 'Agentforce', 'Data Cloud', 'Platform',
];

const RE_EXISTANTE = [
  /exist\w*\s+d[ée]j[àa]\s+dans\s+l['’]\s*org/i,
  /org(?:anisation)?\s+(?:salesforce\s+)?existante/i,
  /sur\s+l['’]org\s+existante/i,
  /existing\s+(?:salesforce\s+)?org/i,
  /already\s+(?:exist\w*\s+)?in\s+(?:the|our)\s+org/i,
];
const RE_GREENFIELD = [
  /greenfield/i,
  /nouvelle\s+org(?:anisation)?/i,
  /partons\s+de\s+z[ée]ro/i,
  /from\s+scratch/i,
  /new\s+(?:salesforce\s+)?org\b/i,
];

/**
 * Phrase du brief qui contient la correspondance (bornée par la ligne et par
 * une fin de phrase suivie d'un blanc : « support@exemple.fr » ne coupe pas),
 * sans puce.
 */
function extraitAutour(brief: string, index: number, longueur = 0): string {
  let debut = brief.lastIndexOf('\n', index) + 1;
  const avant = /[.!?](?=\s)/g;
  for (let m = avant.exec(brief); m && m.index < index; m = avant.exec(brief)) {
    if (m.index + 1 > debut) debut = m.index + 1;
  }
  const finLigne = brief.indexOf('\n', index);
  const apres = /[.!?](?=\s|$)/g;
  apres.lastIndex = index + longueur;
  const m = apres.exec(brief);
  let fin = m ? m.index + 1 : brief.length;
  if (finLigne >= 0 && finLigne < fin) fin = finLigne;
  return brief.slice(debut, fin).replace(/^\s*[-*•]\s*/, '').trim();
}

function chercher(brief: string, motifs: RegExp[]): string | null {
  for (const re of motifs) {
    const m = re.exec(brief);
    if (m) return extraitAutour(brief, m.index, m[0].length);
  }
  return null;
}

function ligneEtiquetee(brief: string, etiquette: RegExp): { valeur: string; extrait: string } | null {
  const re = new RegExp(`^\\s*[-*•]?\\s*(?:${etiquette.source})\\s*:\\s*(.+)$`, 'im');
  const m = re.exec(brief);
  if (!m) return null;
  return { valeur: m[1].trim().replace(/[.;]$/, ''), extrait: m[0].replace(/^\s*[-*•]\s*/, '').trim() };
}

export function preremplirCadrage(brief: string): Cadrage {
  const vide = <T>(): Champ<T> => ({ valeur: null, extrait: null });
  const c: Cadrage = { nom: vide(), produit: vide(), edition: vide(), org: vide(), depart: vide(), objectif: vide() };

  const nom = ligneEtiquetee(brief, /nom\s+du\s+projet|project\s+name/);
  if (nom) c.nom = nom;
  else {
    const titre = /^\s*#\s+(.{3,80})$/m.exec(brief);
    if (titre) c.nom = { valeur: titre[1].trim(), extrait: titre[0].trim() };
  }

  const produit = ligneEtiquetee(brief, /produit\s+salesforce|salesforce\s+product/);
  if (produit) {
    const connu = PRODUITS.find((p) => produit.valeur.toLowerCase().includes(p.toLowerCase()));
    c.produit = { valeur: connu ?? produit.valeur, extrait: produit.extrait };
  }

  else {
    // Produit cité en clair : retenu seulement s'il est le seul cité (sinon,
    // au client de choisir). « Platform » est exclu : mot trop courant.
    const cites = PRODUITS.filter((p) => p !== 'Platform')
      .map((p) => ({ p, m: new RegExp(`\\b${p}\\b`).exec(brief) }))
      .filter((x): x is { p: string; m: RegExpExecArray } => x.m !== null);
    if (cites.length === 1) c.produit = { valeur: cites[0].p, extrait: extraitAutour(brief, cites[0].m.index, cites[0].m[0].length) };
  }

  const edition = ligneEtiquetee(brief, /[ée]dition\s+salesforce|salesforce\s+edition/);
  if (edition) c.edition = edition;

  const org = ligneEtiquetee(brief, /org\s+cible|target\s+org/);
  if (org) c.org = org;

  const existante = chercher(brief, RE_EXISTANTE);
  const greenfield = chercher(brief, RE_GREENFIELD);
  // Les deux à la fois : le brief se contredit lui-même, on ne tranche pas.
  if (existante && !greenfield) c.depart = { valeur: 'existante', extrait: existante };
  else if (greenfield && !existante) c.depart = { valeur: 'greenfield', extrait: greenfield };

  return c;
}

export function contradictionsCadrage(brief: string, saisie: Partial<Record<keyof Cadrage, string | null>>): Contradiction[] {
  const c = preremplirCadrage(brief);
  const out: Contradiction[] = [];
  for (const champ of ['depart', 'produit', 'edition', 'org'] as const) {
    const v = saisie[champ];
    const b = c[champ];
    if (!v || !b.valeur || !b.extrait) continue;
    if (v.trim().toLowerCase() !== String(b.valeur).trim().toLowerCase()) {
      out.push({ champ, saisi: v, proposition: String(b.valeur), extrait: b.extrait });
    }
  }
  return out;
}
