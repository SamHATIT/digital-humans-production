/**
 * Accès typé aux livrables JSON des agents (UI adaptative, lot A).
 *
 * Les formes varient d'une exécution à l'autre (mesuré sur dh_ui_db le
 * 02/12/2026 : `key_actions` tantôt liste, tantôt texte ; `trigger` tantôt
 * objet, tantôt texte ; `alt_flows` ou `alternative_flows`...). Ces helpers
 * lisent sans jamais supposer le type : une valeur inattendue est rendue par
 * le repli lisible, jamais devinée.
 */
export type Json = unknown;
export type JsonObject = Record<string, unknown>;

export function isObject(v: Json): v is JsonObject {
  return typeof v === 'object' && v !== null && !Array.isArray(v);
}

export function asArray(v: Json): unknown[] {
  return Array.isArray(v) ? v : [];
}

export function asObjects(v: Json): JsonObject[] {
  return asArray(v).filter(isObject);
}

/** Texte affichable : chaîne, nombre, booléen ; sinon chaîne vide. */
export function asText(v: Json): string {
  if (typeof v === 'string') return v;
  if (typeof v === 'number' || typeof v === 'boolean') return String(v);
  return '';
}

/** Première clé présente et non vide parmi `keys`. */
export function pick(o: JsonObject | undefined, ...keys: string[]): Json {
  if (!o) return undefined;
  for (const k of keys) {
    const v = o[k];
    if (v !== undefined && v !== null && v !== '') return v;
  }
  return undefined;
}

export function pickText(o: JsonObject | undefined, ...keys: string[]): string {
  return asText(pick(o, ...keys));
}

/** Liste de textes : accepte une liste de chaînes, une chaîne, ou des objets
 * dont on lit `textKeys` (ex. `{type, purpose}` → "type — purpose"). */
export function asTextList(v: Json, ...textKeys: string[]): string[] {
  if (typeof v === 'string') return v.trim() ? [v] : [];
  return asArray(v)
    .map((item) => {
      if (isObject(item)) {
        const parts = (textKeys.length ? textKeys : Object.keys(item))
          .map((k) => asText(item[k]))
          .filter(Boolean);
        return parts.join(' — ');
      }
      return asText(item);
    })
    .filter(Boolean);
}

/**
 * Déballe un livrable : `{content: {...}}` (forme des agents) ou l'objet nu
 * (forme des sauvegardes directes). Rend aussi l'éventuelle erreur de parsing
 * signalée par l'agent (`{raw, parse_error}`).
 */
export function unwrap(parsed: Json): { data: JsonObject | null; parseError: string | null; raw: string | null } {
  if (!isObject(parsed)) return { data: null, parseError: null, raw: null };
  const inner = isObject(parsed.content) ? parsed.content : parsed;
  const parseError = asText(inner.parse_error) || null;
  const raw = asText(inner.raw) || null;
  return { data: inner, parseError, raw };
}

export function humanize(key: string): string {
  return key.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());
}
